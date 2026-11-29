"""tools/layout_editor.html's element coordinates must match app/config.py
(tools/sync_layout.py --check). If this fails after changing a layout
constant, run `python3 tools/sync_layout.py` and commit the result."""
import copy
import json
import os
import sys
import unittest
from unittest import mock

import tests  # noqa: F401 (adds app/ to sys.path)
import config

sys.path.insert(0, os.path.join(os.path.dirname(tests.APP_DIR), 'tools'))
import sync_layout  # noqa: E402


class TestLayoutEditorDrift(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.data = sync_layout.read_layout()

    def test_no_drift(self):
        problems = sync_layout.check_layout(self.data, sync_layout.config_namespace(config))
        self.assertEqual(problems, [], "run: python3 tools/sync_layout.py\n" + "\n".join(problems))

    def test_check_catches_a_changed_constant(self):
        with mock.patch.object(config, 'BUS_SECTION_X', config.BUS_SECTION_X + 5):
            problems = sync_layout.check_layout(self.data, sync_layout.config_namespace(config))
        self.assertTrue(any('bus_train/bus_box_1: x' in p and 'BUS_SECTION_X' in p for p in problems), problems)

    def test_sync_fixes_what_check_reports(self):
        data = copy.deepcopy(self.data)
        with mock.patch.object(config, 'FONT_CLOCK', 70):
            namespace = sync_layout.config_namespace(config)
            changes, problems = sync_layout.sync_layout(data, namespace)
            self.assertIn('daytime/clock_text: size 64 -> 70', changes)
            self.assertIn('daytime/day_weather_temp: size 32 -> 35', changes)
            self.assertEqual(problems, [])
            self.assertEqual(sync_layout.check_layout(data, namespace), [])

    def test_renamed_constant_and_unclassified_number_are_reported(self):
        data = copy.deepcopy(self.data)
        el = data['screens'][0]['elements'][0]
        el['expr']['x'] = 'NO_SUCH_CONSTANT'
        el['expr'].pop('y')
        problems = sync_layout.check_layout(data, sync_layout.config_namespace(config))
        self.assertTrue(any('NO_SUCH_CONSTANT' in p for p in problems), problems)
        self.assertTrue(any(p.endswith('y is not classified as expr, literal or approx') for p in problems), problems)

    def test_screens_and_tabs(self):
        self.assertEqual([s['id'] for s in self.data['screens']],
                         ['bus_train', 'boot', 'daytime', 'sleep', 'ha'])
        self.assertEqual(self.data['screens'][-1]['kind'], 'image')

    def test_format_round_trips(self):
        text = sync_layout.format_layout(self.data)
        self.assertNotIn('</', text)
        self.assertEqual(json.loads(text), self.data)


if __name__ == "__main__":
    unittest.main()
