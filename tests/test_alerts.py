"""Home Assistant connector alerts: when a failure streak becomes an alert,
one alert per outage, recovery messages, day-type alerting immediately, and
the dispatcher's delivery/queueing when Home Assistant is down. No network:
the dispatcher's HTTP POST is a fake."""
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import requests

import tests  # noqa: F401 (adds app/ to sys.path)
import alerts
import config
from alerts import AlertDispatcher, ConnectorMonitor, build_messages, ha_base_url

T0 = datetime(2026, 11, 30, 6, 31)


def at(minutes):
    return T0 + timedelta(minutes=minutes)


class TestConnectorMonitor(unittest.TestCase):
    def setUp(self):
        self.m = ConnectorMonitor(alert_after_seconds=600)

    def kinds(self, now):
        return [(e['kind'], e['name']) for e in self.m.pop_events(now)]

    def test_single_blip_never_alerts(self):
        self.m.record('bus', False, 'timeout', now=at(0))
        self.assertEqual(self.kinds(at(30)), [])

    def test_brief_failure_then_recovery_is_silent(self):
        self.m.record('bus', False, now=at(0))
        self.m.record('bus', False, now=at(1))
        self.m.record('bus', True, now=at(3))
        self.assertEqual(self.kinds(at(15)), [])

    def test_sustained_failure_alerts_once(self):
        self.m.record('bus', False, 'timeout', now=at(0))
        self.m.record('bus', False, 'timeout', now=at(1))
        self.assertEqual(self.kinds(at(9)), [])
        self.assertEqual(self.kinds(at(10)), [('alert', 'bus')])
        self.m.record('bus', False, now=at(15))
        self.assertEqual(self.kinds(at(20)), [])

    def test_alert_fires_on_tick_even_without_new_failures(self):
        # Backoff spaces retries out; the threshold is checked every tick
        self.m.record('train', False, now=at(0))
        self.m.record('train', False, now=at(1))
        self.assertEqual(self.kinds(at(10)), [('alert', 'train')])

    def test_recovered_after_alert(self):
        self.m.record('bus', False, now=at(0))
        self.m.record('bus', False, now=at(1))
        self.kinds(at(10))
        self.m.record('bus', True, now=at(23))
        events = self.m.pop_events(at(23))
        self.assertEqual([(e['kind'], e['name'], e['since'], e['at']) for e in events],
                         [('recovered', 'bus', at(0), at(23))])

    def test_new_outage_after_recovery_alerts_again(self):
        for start in (0, 60):
            self.m.record('bus', False, now=at(start))
            self.m.record('bus', False, now=at(start + 1))
            self.assertIn(('alert', 'bus'), self.kinds(at(start + 10)))
            self.m.record('bus', True, now=at(start + 20))
            self.assertEqual(self.kinds(at(start + 20)), [('recovered', 'bus')])

    def test_day_type_alerts_on_first_failure(self):
        self.m.record('day_type', False, 'HA unreachable', now=at(0))
        self.assertEqual(self.kinds(at(0)), [('alert', 'day_type')])

    def test_connectors_are_independent(self):
        for t in (0, 1):
            self.m.record('bus', False, now=at(t))
        self.m.record('train', True, now=at(1))
        self.assertEqual(self.kinds(at(10)), [('alert', 'bus')])
        self.assertEqual(self.m.failing(), ['bus'])

    def test_detail_is_the_latest_error(self):
        self.m.record('bus', False, 'first', now=at(0))
        self.m.record('bus', False, 'second', now=at(1))
        self.assertEqual(self.m.pop_events(at(10))[0]['detail'], 'second')


class TestMessages(unittest.TestCase):
    def test_alert_message(self):
        with patch.object(config, 'HA_NOTIFY_SERVICE', ''):
            calls = build_messages({'kind': 'alert', 'name': 'bus', 'since': at(0),
                                    'detail': 'read timeout', 'at': at(10)})
        self.assertEqual(len(calls), 1)
        service, payload = calls[0]
        self.assertEqual(service, 'persistent_notification/create')
        self.assertEqual(payload['notification_id'], 'eink_display_bus')
        self.assertIn('LTA bus arrivals failing', payload['title'])
        self.assertIn('06:31', payload['message'])
        self.assertIn('read timeout', payload['message'])

    def test_recovered_replaces_same_notification_and_gives_duration(self):
        with patch.object(config, 'HA_NOTIFY_SERVICE', ''):
            (_, payload), = build_messages({'kind': 'recovered', 'name': 'bus',
                                            'since': at(0), 'at': at(23)})
        self.assertEqual(payload['notification_id'], 'eink_display_bus')
        self.assertIn('recovered', payload['title'])
        self.assertIn('23 min', payload['message'])

    def test_push_added_when_notify_service_set(self):
        with patch.object(config, 'HA_NOTIFY_SERVICE', 'mobile_app_phone'):
            calls = build_messages({'kind': 'alert', 'name': 'mqtt', 'since': at(0), 'at': at(10)})
        self.assertEqual([c[0] for c in calls],
                         ['persistent_notification/create', 'notify/mobile_app_phone'])

    def test_ha_base_url_accepts_api_suffix(self):
        for url in ('http://ha:8123', 'http://ha:8123/', 'http://ha:8123/api', 'http://ha:8123/api/'):
            self.assertEqual(ha_base_url(url), 'http://ha:8123')


def ok_response(status=200):
    r = MagicMock()
    r.status_code = status
    r.raise_for_status.side_effect = (requests.HTTPError(f"{status}") if status >= 500 else None)
    return r


class TestDispatcher(unittest.TestCase):
    def setUp(self):
        p = patch.object(config, 'HA_NOTIFY_SERVICE', '')
        p.start()
        self.addCleanup(p.stop)
        self.monitor = ConnectorMonitor(alert_after_seconds=600)
        self.post = MagicMock(return_value=ok_response())
        self.d = AlertDispatcher(self.monitor, api_url='http://ha:8123/api', token='tok',
                                 enabled=True, post=self.post)
        self.d._cleared_stale = True  # startup clean-up has its own test

    def fail_bus(self):
        self.monitor.record('bus', False, 'timeout', now=at(0))
        self.monitor.record('bus', False, 'timeout', now=at(1))

    def test_sends_alert_to_ha(self):
        self.fail_bus()
        self.d.process(now=at(10))
        url = self.post.call_args.args[0]
        self.assertEqual(url, 'http://ha:8123/api/services/persistent_notification/create')
        self.assertEqual(self.post.call_args.kwargs['headers']['Authorization'], 'Bearer tok')

    def test_disabled_without_ha_config(self):
        d = AlertDispatcher(self.monitor, api_url=None, token=None, enabled=True, post=self.post)
        self.fail_bus()
        d.process(now=at(10))
        self.post.assert_not_called()

    def test_queues_while_ha_down_then_delivers_with_unreachable_note(self):
        self.fail_bus()
        self.post.side_effect = requests.ConnectionError('down')
        self.d.process(now=at(10))
        self.d.process(now=at(15))
        self.post.side_effect = None
        self.post.return_value = ok_response()
        self.post.reset_mock()
        self.d.process(now=at(25))
        titles = [c.kwargs['json']['title'] for c in self.post.call_args_list]
        self.assertEqual(len(titles), 2)
        self.assertIn('LTA bus arrivals failing', titles[0])
        self.assertIn('Home Assistant was unreachable', titles[1])

    def test_short_ha_blip_has_no_unreachable_note(self):
        self.fail_bus()
        self.post.side_effect = requests.Timeout('slow')
        self.d.process(now=at(10))
        self.post.side_effect = None
        self.post.reset_mock()
        self.d.process(now=at(11))
        self.assertEqual(self.post.call_count, 1)

    def test_rejected_call_does_not_block_later_alerts(self):
        self.post.return_value = ok_response(400)
        self.fail_bus()
        self.d.process(now=at(10))
        self.post.return_value = ok_response()
        self.post.reset_mock()
        self.monitor.record('bus', True, now=at(12))
        self.d.process(now=at(12))
        self.assertEqual(self.post.call_count, 1)
        self.assertIn('recovered', self.post.call_args.kwargs['json']['title'])

    def test_server_error_is_retried(self):
        self.fail_bus()
        self.post.return_value = ok_response(503)
        self.d.process(now=at(10))
        self.post.return_value = ok_response()
        self.post.reset_mock()
        self.d.process(now=at(11))
        self.assertEqual(self.post.call_count, 1)
        self.assertIn('failing', self.post.call_args.kwargs['json']['title'])


class TestStartupCleanup(unittest.TestCase):
    def test_dismisses_old_notifications_once(self):
        post = MagicMock(return_value=ok_response())
        d = AlertDispatcher(ConnectorMonitor(600), api_url='http://ha', token='t', enabled=True, post=post)
        d.process(now=at(0))
        d.process(now=at(1))
        urls = [c.args[0] for c in post.call_args_list]
        self.assertEqual(len(urls), len(alerts.CONNECTOR_LABELS))
        self.assertTrue(all(u.endswith('persistent_notification/dismiss') for u in urls))

    def test_retried_until_ha_reachable(self):
        post = MagicMock(side_effect=requests.ConnectionError('down'))
        d = AlertDispatcher(ConnectorMonitor(600), api_url='http://ha', token='t', enabled=True, post=post)
        d.process(now=at(0))
        self.assertFalse(d._cleared_stale)
        post.side_effect = None
        post.return_value = ok_response()
        d.process(now=at(1))
        self.assertTrue(d._cleared_stale)


class TestDispatcherNeverRaises(unittest.TestCase):
    def test_unexpected_error_is_contained(self):
        monitor = MagicMock()
        monitor.pop_events.side_effect = RuntimeError('boom')
        AlertDispatcher(monitor, api_url='http://ha', token='t', enabled=True).process()


class TestShortError(unittest.TestCase):
    def test_messages(self):
        from fetchers import _short_error
        req = requests.Request('GET', 'https://datamall2.mytransport.sg/x').prepare()
        resp = MagicMock(status_code=503)
        cases = [
            (requests.ConnectionError('long urllib3 text', request=req), "can't connect to datamall2.mytransport.sg"),
            (requests.ReadTimeout('read timed out', request=req), 'timed out (datamall2.mytransport.sg)'),
            (requests.HTTPError('503', request=req, response=resp), 'HTTP 503 (datamall2.mytransport.sg)'),
            (KeyError('Load'), "unexpected response (KeyError: 'Load')"),
        ]
        for exc, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(_short_error(exc), expected)


class TestFetcherIntegration(unittest.TestCase):
    """record_api_call feeds the shared monitor with the fetch error text."""

    def test_bus_failure_reaches_monitor(self):
        import fetchers
        fresh = ConnectorMonitor(alert_after_seconds=600)
        with patch.object(alerts, 'monitor', fresh), \
             patch.object(fetchers, 'cache', fetchers.DataCache()), \
             patch.object(fetchers, 'backoff_manager', fetchers.BackoffManager()), \
             patch.object(fetchers.http_session, 'get', side_effect=requests.ConnectionError('no route to host')):
            fetchers.get_bus_arrival('12345', force_refresh=True)
            fetchers.get_bus_arrival('12345', force_refresh=True)
            events = fresh.pop_events(datetime.now() + timedelta(minutes=11))
        self.assertEqual([(e['kind'], e['name']) for e in events], [('alert', 'bus')])
        self.assertIn("can't connect", events[0]['detail'])


if __name__ == "__main__":
    unittest.main()
