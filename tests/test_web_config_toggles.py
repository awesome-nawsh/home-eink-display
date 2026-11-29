"""Integration on/off switches (CATEGORY_TOGGLES): switching an integration
off must never wipe its saved values, the page greys its fields out, and
HOME_ASSISTANT_ENABLED=false turns every Home Assistant call off."""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tests.test_web_config_auth import web_config, login, get_csrf_token
from web_config_env import build_env_updates, read_env_file
from web_config_schema import CONFIG_SCHEMA, CATEGORY_TOGGLES

APP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'app')


def fake_encrypt(value):
    return f"enc:{value}"


class TestSchemaToggles(unittest.TestCase):
    def test_each_switch_is_a_checkbox_in_its_own_card(self):
        for category, switch in CATEGORY_TOGGLES.items():
            self.assertIn(switch, CONFIG_SCHEMA[category])
            self.assertEqual(CONFIG_SCHEMA[category][switch]['type'], 'checkbox')

    def test_home_assistant_card_holds_every_ha_setting(self):
        ha_fields = set(CONFIG_SCHEMA['Home Assistant'])
        for fields in CONFIG_SCHEMA.values():
            for name in fields:
                if name.startswith(('HOME_ASSISTANT_', 'HA_SCREEN_', 'HA_NOTIFY', 'ALERT')):
                    self.assertIn(name, ha_fields, f"{name} is outside the Home Assistant card")

    def test_mqtt_card_holds_every_mqtt_setting(self):
        for category, fields in CONFIG_SCHEMA.items():
            for name in fields:
                if name.startswith('MQTT_'):
                    self.assertEqual(category, 'MQTT', name)


class TestBuildEnvUpdatesWithToggles(unittest.TestCase):
    def test_switched_off_card_leaves_its_fields_untouched(self):
        # Disabled fields aren't submitted; they must not land in to_unset
        to_set, to_unset = build_env_updates({}, CONFIG_SCHEMA, fake_encrypt, CATEGORY_TOGGLES)
        self.assertEqual(to_set['HOME_ASSISTANT_ENABLED'], 'false')
        self.assertEqual(to_set['MQTT_ENABLED'], 'false')
        for name in ('HOME_ASSISTANT_API_URL', 'HOME_ASSISTANT_WEATHER_ENTITY', 'MQTT_BROKER',
                     'JOURNEY_DESTINATION', 'ALERTS_ENABLED'):
            self.assertNotIn(name, to_set)
            self.assertNotIn(name, to_unset)

    def test_switched_on_card_saves_normally(self):
        form = {'HOME_ASSISTANT_ENABLED': 'true', 'HOME_ASSISTANT_API_URL': 'http://ha:8123'}
        to_set, to_unset = build_env_updates(form, CONFIG_SCHEMA, fake_encrypt, CATEGORY_TOGGLES)
        self.assertEqual(to_set['HOME_ASSISTANT_API_URL'], 'http://ha:8123')
        self.assertIn('HOME_ASSISTANT_WEATHER_ENTITY', to_unset)  # blank + on = cleared, as before
        self.assertEqual(to_set['ALERTS_ENABLED'], 'false')

    def test_cards_without_a_switch_are_unaffected(self):
        to_set, _ = build_env_updates({'BUS_STOP_CODE_A': '11331'}, CONFIG_SCHEMA, fake_encrypt, CATEGORY_TOGGLES)
        self.assertEqual(to_set['BUS_STOP_CODE_A'], '11331')


class TestSettingsPage(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.env_path = os.path.join(self.td.name, '.env')
        with open(self.env_path, 'w') as f:
            f.write('HOME_ASSISTANT_ENABLED=false\nHOME_ASSISTANT_API_URL=http://ha:8123\n'
                    'HOME_ASSISTANT_TOKEN=secret\nMQTT_ENABLED=true\nMQTT_BROKER=broker.local\n')
        p = patch.object(web_config, 'ENV_FILE', self.env_path)
        p.start()
        self.addCleanup(p.stop)

    def test_switched_off_card_renders_greyed_out(self):
        with web_config.app.test_client() as client:
            login(client)
            html = client.get('/').get_data(as_text=True)
        self.assertRegex(html, r'<fieldset class="integration-fields" data-switch="HOME_ASSISTANT_ENABLED"\s+disabled>')
        self.assertRegex(html, r'<fieldset class="integration-fields" data-switch="MQTT_ENABLED"\s+>')
        self.assertIn('<h3 class="card-section">Day-type sensors</h3>', html)

    def test_saving_with_ha_off_keeps_ha_settings(self):
        with web_config.app.test_client() as client:
            login(client)
            token = get_csrf_token(client)
            # What the browser sends: HA fields disabled (absent), MQTT on
            client.post('/save', data={'csrf_token': token, 'MQTT_ENABLED': 'true',
                                       'MQTT_BROKER': 'broker2.local', 'API_KEY': ''})
        saved = read_env_file(self.env_path)
        self.assertEqual(saved['HOME_ASSISTANT_ENABLED'], 'false')
        self.assertEqual(saved['HOME_ASSISTANT_API_URL'], 'http://ha:8123')
        self.assertEqual(saved['HOME_ASSISTANT_TOKEN'], 'secret')
        self.assertEqual(saved['MQTT_BROKER'], 'broker2.local')


def config_values(env, *names):
    """Import config.py fresh in a subprocess with `env` overrides (config
    reads the environment once, at import)."""
    code = ("import sys; sys.path.insert(0, %r); import config; "
            "print('|'.join(repr(getattr(config, n)) for n in %r))" % (APP_DIR, names))
    with tempfile.TemporaryDirectory() as td:
        full_env = {**os.environ, 'SECRETS_KEY_PATH': os.path.join(td, 'key'), **env}
        full_env = {k: v for k, v in full_env.items() if v is not None}  # None = unset
        out = subprocess.run([sys.executable, '-c', code], env=full_env,
                             capture_output=True, text=True, check=True).stdout.strip()
    return out.split('|')


class TestHomeAssistantSwitch(unittest.TestCase):
    HA = {'HOME_ASSISTANT_API_URL': 'http://ha:8123', 'HOME_ASSISTANT_TOKEN': 'tok',
          'HOME_ASSISTANT_DASHBOARD_URL': 'http://ha/dash'}

    def test_off_clears_every_ha_connection_setting(self):
        self.assertEqual(config_values({**self.HA, 'HOME_ASSISTANT_ENABLED': 'false'},
                                       'HOME_ASSISTANT_API_URL', 'HOME_ASSISTANT_TOKEN',
                                       'HOME_ASSISTANT_DASHBOARD_URL'),
                         ['None', 'None', 'None'])

    def test_on_when_unset_or_blank(self):
        for value in (None, ''):
            with self.subTest(value=value):
                self.assertEqual(config_values({**self.HA, 'HOME_ASSISTANT_ENABLED': value},
                                               'HOME_ASSISTANT_ENABLED', 'HOME_ASSISTANT_API_URL'),
                                 ['True', "'http://ha:8123'"])

    def test_boot_checklist_skips_ha_when_off(self):
        import boot_checks
        with patch.object(boot_checks, 'check_network', return_value=True), \
             patch.object(boot_checks, 'check_internet', return_value=True), \
             patch.object(boot_checks, 'check_lta_api', return_value=True), \
             patch.object(boot_checks, 'check_home_assistant', return_value=False):
            with patch.object(boot_checks, 'HOME_ASSISTANT_ENABLED', False):
                self.assertEqual([r[0] for r in boot_checks.run_all_checks()],
                                 ['Network', 'Internet', 'LTA API'])
            with patch.object(boot_checks, 'HOME_ASSISTANT_ENABLED', True):
                self.assertEqual(boot_checks.run_all_checks()[-1], ('Home Assistant', False))


if __name__ == "__main__":
    unittest.main()
