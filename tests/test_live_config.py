"""Live (no-restart) settings: config.DYNAMIC_CONFIG_VARS.

Guards: no module may `from config import` a live setting (that copies the
value at import time, so a reload would never reach it), and the web panel's
"applies live" badges (schema `dynamic` flags) must match the real list.
Plus reload_dynamic_vars() itself, run in a subprocess against a temp .env.
"""
import ast
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

import tests  # noqa: F401 (adds app/ to sys.path)
import config
from web_config_schema import CONFIG_SCHEMA

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
APP_DIR = os.path.join(REPO_ROOT, 'app')


def python_files():
    for folder in ('app', 'tools'):
        for root, _, files in os.walk(os.path.join(REPO_ROOT, folder)):
            for name in files:
                if name.endswith('.py'):
                    yield os.path.join(root, name)


class TestGuards(unittest.TestCase):
    def test_no_module_imports_a_live_setting_by_name(self):
        live = set(config.DYNAMIC_CONFIG_VARS)
        offenders = []
        for path in python_files():
            with open(path, encoding='utf-8') as f:
                tree = ast.parse(f.read(), path)
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module == 'config':
                    for alias in node.names:
                        if alias.name in live or alias.name == '*':
                            offenders.append(f"{os.path.relpath(path, REPO_ROOT)}:{node.lineno} {alias.name}")
        self.assertEqual(offenders, [], "read live settings as config.X, not `from config import X`")

    def test_schema_dynamic_flags_match_config(self):
        flagged = {name for fields in CONFIG_SCHEMA.values()
                   for name, field in fields.items() if field.get('dynamic')}
        self.assertEqual(flagged, set(config.DYNAMIC_CONFIG_VARS))

    def test_live_fields_do_not_say_restart(self):
        for fields in CONFIG_SCHEMA.values():
            for name, field in fields.items():
                if field.get('dynamic'):
                    self.assertNotIn('restart', field.get('note', '').lower(), name)


RELOAD_SCRIPT = textwrap.dedent('''
    import json, logging, os, sys
    sys.path.insert(0, {app!r})
    import defaults
    defaults.ENV_FILE_PATH = {env_path!r}
    import config
    from render import common
    import alerts
    out = {{'before': [config.WAKE_INTERVAL, config.DISPLAY_FONT, config.LOG_LEVEL,
                       config.FORCE_SCREEN, logging.getLogger().level,
                       alerts.monitor.alert_after_seconds]}}
    common.get_font(20)
    with open(config.ENV_FILE_PATH, 'w') as f:
        f.write({after!r})
    changed = config.reload_dynamic_vars()
    common.apply_live_font()
    alerts.apply_live_config()
    out['changed'] = sorted(changed)
    out['after'] = [config.WAKE_INTERVAL, config.DISPLAY_FONT, config.LOG_LEVEL,
                    config.FORCE_SCREEN, logging.getLogger().level,
                    alerts.monitor.alert_after_seconds]
    out['font_cache'] = common.get_font.cache_info().currsize
    out['font_path'] = os.path.basename(common.get_font(20).path)
    out['notify'] = alerts.build_messages({{'kind': 'recovered', 'name': 'bus', 'since': __import__('datetime').datetime(2026, 1, 1),
                                            'at': __import__('datetime').datetime(2026, 1, 1, 0, 5)}})[-1][0]
    print(json.dumps(out))
''')


def run_reload(before_env, after_env):
    import json
    with tempfile.TemporaryDirectory() as td:
        env_path = os.path.join(td, '.env')
        with open(env_path, 'w') as f:
            f.write(before_env)
        env = {k: v for k, v in os.environ.items() if k not in config.DYNAMIC_CONFIG_VARS}
        env['SECRETS_KEY_PATH'] = os.path.join(td, 'key')
        code = RELOAD_SCRIPT.format(app=APP_DIR, env_path=env_path, after=after_env)
        proc = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True)
        if proc.returncode:
            raise AssertionError(proc.stderr)
        return json.loads(proc.stdout.strip().splitlines()[-1])


class TestReload(unittest.TestCase):
    def test_reload_applies_new_values_and_side_effects(self):
        out = run_reload(
            'WAKE_INTERVAL=30\nLOG_LEVEL=INFO\nALERT_AFTER_MINUTES=10\n',
            'WAKE_INTERVAL=45\nLOG_LEVEL=DEBUG\nDISPLAY_FONT=Inter\nALERT_AFTER_MINUTES=3\n'
            'HA_NOTIFY_SERVICE=notify.mobile_app_x\nFORCE_SCREEN=sleep_screen\n')
        self.assertEqual(out['before'], [30, 'Atkinson Regular', 'INFO', None, 20, 600])
        self.assertEqual(out['after'], [45, 'Inter', 'DEBUG', 'sleep_screen', 10, 180])
        self.assertEqual(out['changed'], ['ALERT_AFTER_MINUTES', 'DISPLAY_FONT', 'FORCE_SCREEN',
                                          'HA_NOTIFY_SERVICE', 'LOG_LEVEL', 'WAKE_INTERVAL'])
        self.assertEqual(out['font_cache'], 0)   # cleared on the font change
        self.assertEqual(out['font_path'], 'Inter-Regular.ttf')
        self.assertEqual(out['notify'], 'notify/mobile_app_x')

    def test_setting_removed_from_env_reverts_to_default(self):
        # The web panel deletes a blanked field's line; load_dotenv alone
        # would leave the old value in os.environ
        out = run_reload('WAKE_INTERVAL=45\nFORCE_SCREEN=sleep_screen\n', '')
        self.assertEqual(out['before'][0], 45)
        self.assertEqual(out['after'][0], 30)
        self.assertIsNone(out['after'][3])

    def test_garbled_number_keeps_running_with_default(self):
        out = run_reload('', 'WAKE_INTERVAL=abc\n')
        self.assertEqual(out['after'][0], 30)


class TestWebSave(unittest.TestCase):
    """Saving only live fields pings the display to reload and says no
    restart is needed; anything else still asks for a restart."""

    def setUp(self):
        from unittest.mock import patch
        from tests.test_web_config_auth import web_config
        self.web_config = web_config
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.env_path = os.path.join(self.td.name, '.env')
        with open(self.env_path, 'w') as f:
            f.write('API_KEY=abc\nWAKE_INTERVAL=30\n')
        for p in (patch.object(web_config, 'ENV_FILE', self.env_path),
                  patch.object(web_config, 'publish_config_reload')):
            self.publish = p.start()
            self.addCleanup(p.stop)

    def save(self, form):
        from tests.test_web_config_auth import login, get_csrf_token
        from web_config_env import read_env_file
        with self.web_config.app.test_client() as client:
            login(client)
            # Start from exactly what's saved, so only `form` differs
            data = {'csrf_token': get_csrf_token(client), **read_env_file(self.env_path), **form}
            html = client.post('/save', data=data, follow_redirects=True).get_data(as_text=True)
        return html

    def test_live_change_pings_reload_without_restart(self):
        self.save({'WAKE_INTERVAL': '45'})
        self.publish.assert_called_once()

    def test_live_change_message(self):
        html = self.save({'WAKE_INTERVAL': '45', 'JOURNEY_DESTINATION': 'School'})
        self.assertIn('no restart needed', html)

    def test_restart_only_change_still_asks_for_restart(self):
        html = self.save({'BUS_STOP_CODE_A': '12345'})
        self.assertIn('Restart the service', html)


if __name__ == "__main__":
    unittest.main()
