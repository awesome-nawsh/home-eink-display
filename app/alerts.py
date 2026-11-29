"""Home Assistant alerts when a data connector (LTA, weather, day-type,
routing, MQTT, the HA dashboard screenshot) keeps failing.

Two halves:

- ConnectorMonitor: pure state. Fetchers report each success/failure via
  health.SystemHealth.record_api_call() (or record() directly); pop_events()
  turns a sustained failure into one 'alert' event per outage, and the first
  success after an alert into one 'recovered' event. No network, injectable
  clock — unit-tested.
- AlertDispatcher: delivers those events to Home Assistant as a persistent
  notification (the bell; one per connector, replaced on recovery) plus an
  optional push via a notify service. Runs on main.py's loop thread only, so
  a slow HA never stalls the fetch threads. Undelivered messages wait and are
  retried each tick; if HA itself was unreachable for a sustained period, a
  "Home Assistant was unreachable from X to Y" note follows once it's back.

ALERTS_ENABLED, ALERT_AFTER_MINUTES and HA_NOTIFY_SERVICE are live settings
(apply_live_config(), called by main.py after a reload).

"Sustained" means failing for ALERT_AFTER_MINUTES with at least two
consecutive failures, so a single slow response (or one failure right before
the screen stops polling that connector) never alerts. Day-type is checked
once a day and a failure silently falls back for the whole day, so it alerts
on its first failure.
"""
import logging
import threading
from collections import deque
from datetime import datetime

import requests

import config
from config import HOME_ASSISTANT_API_URL, HOME_ASSISTANT_TOKEN

CONNECTOR_LABELS = {
    'bus': 'LTA bus arrivals',
    'train': 'LTA train alerts',
    'weather': 'Weather',
    'day_type': 'Day-type sensors',
    'routing': 'Journey routing',
    'mqtt': 'MQTT broker',
    'ha_screen': 'HA dashboard screenshot',
}

# Checked once per calendar day; a failure means the wrong day-type all day.
IMMEDIATE_CONNECTORS = frozenset({'day_type'})
MIN_FAILURES = 2
NOTIFICATION_PREFIX = 'eink_display_'
HA_TIMEOUT = 5
MAX_PENDING = 50


def _fmt_duration(seconds):
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{max(minutes, 1)} min"
    return f"{minutes // 60} h {minutes % 60} min"


class ConnectorMonitor:
    """Thread-safe: fetchers record from the fetch thread pool, main.py pops
    events on the loop thread."""

    def __init__(self, alert_after_seconds, immediate=IMMEDIATE_CONNECTORS):
        self.alert_after_seconds = alert_after_seconds
        self.immediate = immediate
        self._lock = threading.Lock()
        self._failing = {}   # name -> {'since', 'count', 'detail', 'alerted'}
        self._events = []

    def record(self, name, ok, detail=None, now=None):
        now = now or datetime.now()
        with self._lock:
            state = self._failing.get(name)
            if ok:
                if state is not None:
                    del self._failing[name]
                    if state['alerted']:
                        self._events.append({'kind': 'recovered', 'name': name,
                                             'since': state['since'], 'at': now})
                return
            if state is None:
                state = self._failing[name] = {'since': now, 'count': 0, 'detail': None, 'alerted': False}
            state['count'] += 1
            if detail:
                state['detail'] = detail

    def pop_events(self, now=None):
        """Promote sustained failures to alerts, then return and clear all
        pending events. Called every loop tick, so an alert fires on time
        even while the connector's backoff is spacing out retries."""
        now = now or datetime.now()
        with self._lock:
            for name, state in self._failing.items():
                if state['alerted']:
                    continue
                if name in self.immediate:
                    due = True
                else:
                    due = (state['count'] >= MIN_FAILURES and
                           (now - state['since']).total_seconds() >= self.alert_after_seconds)
                if due:
                    state['alerted'] = True
                    self._events.append({'kind': 'alert', 'name': name, 'since': state['since'],
                                         'detail': state['detail'], 'at': now})
            events, self._events = self._events, []
            return events

    def failing(self):
        """Names currently in a failure streak (for logs/status)."""
        with self._lock:
            return sorted(self._failing)


def ha_base_url(url):
    """HA base URL without a trailing '/' or '/api' — .env.example has long
    shown the '/api' form while the code appends '/api/...' itself, so accept
    both."""
    url = (url or '').rstrip('/')
    return url[:-4] if url.endswith('/api') else url


def build_messages(event):
    """Pure: the HA service calls for one event, as (service, payload) pairs.
    The bell notification reuses one id per connector, so 'recovered'
    replaces the alert rather than piling up."""
    name = event['name']
    label = CONNECTOR_LABELS.get(name, name)
    if event['kind'] == 'alert':
        title = f"E-ink display: {label} failing"
        message = f"Failing since {event['since']:%H:%M}"
        if event.get('detail'):
            message += f" ({event['detail']})"
        message += ". The display shows cached data or an error until it recovers."
    elif event['kind'] == 'recovered':
        title = f"E-ink display: {label} recovered"
        message = (f"Working again at {event['at']:%H:%M}, after "
                   f"{_fmt_duration((event['at'] - event['since']).total_seconds())}.")
    else:  # 'ha_unreachable'
        title = "E-ink display: Home Assistant was unreachable"
        message = (f"The display couldn't reach Home Assistant from {event['since']:%H:%M} "
                   f"to {event['at']:%H:%M}, so any alerts in that time were delayed.")
    calls = [('persistent_notification/create',
              {'notification_id': NOTIFICATION_PREFIX + name, 'title': title, 'message': message})]
    if config.HA_NOTIFY_SERVICE:  # live setting
        calls.append((f"notify/{config.HA_NOTIFY_SERVICE}", {'title': title, 'message': message}))
    return calls


class AlertDispatcher:
    def __init__(self, monitor, api_url=HOME_ASSISTANT_API_URL, token=HOME_ASSISTANT_TOKEN,
                 enabled=None, post=requests.post):
        self.monitor = monitor
        self.base_url = ha_base_url(api_url)
        self.token = token
        self._post = post
        self._pending = deque(maxlen=MAX_PENDING)
        self.set_enabled(config.ALERTS_ENABLED if enabled is None else enabled)
        self._ha_down_since = None
        self._cleared_stale = False

    def set_enabled(self, enabled):
        """ALERTS_ENABLED is a live setting. Turning alerts off drops
        anything still queued, so switching them back on later doesn't
        deliver stale alerts."""
        self.enabled = bool(enabled and self.base_url and self.token)
        if not self.enabled:
            self._pending.clear()

    def _call(self, service, payload):
        """Raises RequestException if HA is unreachable or erroring (5xx).
        A 4xx means HA rejected this call (bad token, unknown notify
        service) — retrying won't help, so it's logged and skipped rather
        than blocking every later alert behind it."""
        response = self._post(f"{self.base_url}/api/services/{service}", json=payload,
                              headers={'Authorization': f'Bearer {self.token}'},
                              timeout=HA_TIMEOUT)
        if 400 <= response.status_code < 500:
            logging.error(f"Home Assistant rejected {service} (HTTP {response.status_code}) - "
                          f"check HOME_ASSISTANT_TOKEN and HA_NOTIFY_SERVICE")
            return
        response.raise_for_status()

    def process(self, now=None):
        """Called once per main-loop tick. Never raises: alerting must not be
        able to take the display down."""
        try:
            self._process(now or datetime.now())
        except Exception as e:
            logging.error(f"Alert dispatch failed: {e!r}")

    def _clear_stale_notifications(self):
        """Outage state lives in memory, so after a restart an old 'failing'
        notification would never get its 'recovered'. Dismiss them all once
        at startup; anything still broken alerts again after the threshold."""
        for name in CONNECTOR_LABELS:
            self._call('persistent_notification/dismiss',
                       {'notification_id': NOTIFICATION_PREFIX + name})
        self._cleared_stale = True

    def _process(self, now):
        for event in self.monitor.pop_events(now):
            label = CONNECTOR_LABELS.get(event['name'], event['name'])
            if event['kind'] == 'alert':
                logging.warning(f"ALERT: {label} failing since {event['since']:%H:%M} ({event.get('detail')})")
            else:
                logging.info(f"RECOVERED: {label}")
            if self.enabled:
                self._pending.append(event)
        if not self.enabled:
            return
        if not self._cleared_stale:
            try:
                self._clear_stale_notifications()
            except requests.RequestException:
                pass  # HA not reachable yet; try again next tick
        if not self._pending:
            return

        while self._pending:
            event = self._pending[0]
            try:
                for service, payload in build_messages(event):
                    self._call(service, payload)
            except requests.RequestException as e:
                if self._ha_down_since is None:
                    self._ha_down_since = now
                    logging.warning(f"Could not send alert to Home Assistant, will retry: {e!r}")
                return
            self._pending.popleft()

        if self._ha_down_since is not None:
            down_for = (now - self._ha_down_since).total_seconds()
            if down_for >= self.monitor.alert_after_seconds:
                # Best effort; if this one fails it's dropped, not re-queued
                try:
                    for service, payload in build_messages(
                            {'kind': 'ha_unreachable', 'name': 'home_assistant',
                             'since': self._ha_down_since, 'at': now}):
                        self._call(service, payload)
                except requests.RequestException:
                    pass
            self._ha_down_since = None


monitor = ConnectorMonitor(config.ALERT_AFTER_MINUTES * 60)
dispatcher = AlertDispatcher(monitor)


def apply_live_config():
    """Called by main.py after a config reload: the alert threshold and the
    on/off switch are live settings (HA_NOTIFY_SERVICE is read per message)."""
    monitor.alert_after_seconds = config.ALERT_AFTER_MINUTES * 60
    dispatcher.set_enabled(config.ALERTS_ENABLED)
