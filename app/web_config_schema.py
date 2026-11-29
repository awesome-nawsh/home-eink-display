"""CONFIG_SCHEMA: drives both the .env-editing form and how submitted values
are read back (see web_config_env.py). Pure data, no logic — kept in its own
module so it's easy to review/diff independently of behavior changes.

Categories are ordered by how often their fields actually need touching:
day-to-day knobs first, install-time/rarely-touched last. Category names are
display-only — nothing keys on them (build_env_updates iterates fields).

Field dict keys: type (text|password|number|select|checkbox), label,
required, default (optional), options (for select), min/max (for number),
placeholder (optional), note (optional — extra helper text distinct from
placeholder, e.g. deprecation/legacy-fallback explanations), section
(optional — starts a sub-heading within the card at this field), dynamic
(optional — applies live, without a restart; must match
config.DYNAMIC_CONFIG_VARS exactly, which tests/test_live_config.py checks).
"""
from scheduler import SCREEN_NAMES, SCREEN_DISPLAY_NAMES

# Categories rendered collapsed by default on the Settings page (still just
# a click to open). Everything else renders expanded.
COLLAPSED_CATEGORIES = {'Advanced'}

# Integration cards with an on/off switch: the named checkbox field is shown
# at the top of the card, and while it's off the card's other fields are
# greyed out and left untouched on save (web_config_env.build_env_updates),
# so switching an integration off never wipes its token or entity IDs.
CATEGORY_TOGGLES = {
    'Journey Times': 'SHOW_JOURNEY_TIME',
    'Home Assistant': 'HOME_ASSISTANT_ENABLED',
    'MQTT': 'MQTT_ENABLED',
}

# A field's optional 'section' key starts a sub-heading within its card.
CONFIG_SCHEMA = {
    'Core Settings': {
        'API_KEY': {'type': 'password', 'label': 'LTA DataMall API Key', 'required': True},
        'BUS_STOP_CODE_A': {'type': 'text', 'label': 'Bus Stop Code', 'required': True},
        'A_HEADER': {'type': 'text', 'label': 'Bus Stop Display Name', 'required': False},
        'LOG_LEVEL': {'type': 'select', 'label': 'Log Level', 'options': ['DEBUG', 'INFO', 'WARNING', 'ERROR'], 'required': False, 'dynamic': True},
    },
    'Display & Fonts': {
        # Options mirror render/common.py's FONT_REGISTRY keys — kept as a
        # literal so this pure-data module never imports PIL; a test asserts
        # the two stay in sync.
        'DISPLAY_FONT': {
            'type': 'select', 'label': 'Display Typeface',
            'options': ['Atkinson Regular', 'Atkinson Medium', 'Atkinson SemiBold',
                        'Inter', 'IBM Plex Sans', 'Noto Sans',
                        'Bitter', 'Literata', 'Lexend', 'Fira Sans'],
            'required': False, 'default': 'Atkinson Regular',
            'dynamic': True,
            'font_sample': True,  # renders a live /api/font_sample preview below the select
        },
    },
    'Journey Times': {
        'SHOW_JOURNEY_TIME': {'type': 'checkbox', 'label': 'Show journey times', 'required': False, 'dynamic': True},
        'BUS_SERVICES_TO_TRACK': {'type': 'text', 'label': 'Bus Services to Track (comma-separated)', 'required': False, 'placeholder': '67,969,75', 'dynamic': True},
        'JOURNEY_DESTINATION': {'type': 'text', 'label': 'Journey Destination', 'required': False, 'placeholder': 'School Name, Singapore', 'dynamic': True},
        'JOURNEY_DESTINATION_SHORT': {'type': 'text', 'label': 'Short Display Name (optional)', 'required': False, 'placeholder': 'School', 'dynamic': True},
        'ROUTING_API_PROVIDER': {'type': 'select', 'label': 'Routing API Provider', 'options': ['onemap', 'google'], 'required': False},
        'GOOGLE_MAPS_API_KEY': {'type': 'password', 'label': 'Google Maps API Key', 'required': False},
        'ONEMAP_API_KEY': {'type': 'password', 'label': 'OneMap API Key (optional)', 'required': False},
        'JOURNEY_TIME_CACHE_DURATION': {'type': 'number', 'label': 'Journey Cache Duration (seconds)', 'required': False, 'default': '1800', 'dynamic': True},
    },
    'Weather': {
        'WEATHER_LAT': {'type': 'text', 'label': 'Weather Latitude (optional)', 'required': False, 'placeholder': '1.3521',
                        'note': 'Used by Open-Meteo, the weather source when Home Assistant is off or unavailable. Leave blank to use the bus stop’s own coordinates.', 'dynamic': True},
        'WEATHER_LON': {'type': 'text', 'label': 'Weather Longitude (optional)', 'required': False, 'placeholder': '103.8198', 'dynamic': True},
        'WEATHER_CACHE_DURATION': {'type': 'number', 'label': 'Weather Cache Duration (seconds)', 'required': False, 'default': '1800', 'dynamic': True},
    },
    'Home Assistant': {
        'HOME_ASSISTANT_ENABLED': {'type': 'checkbox', 'label': 'Use Home Assistant', 'required': False, 'default': 'true',
                                   'note': 'Off: no Home Assistant calls at all. Weather comes from Open-Meteo, day-type uses the fallback, and alerts and the dashboard screen are off. Your settings below are kept. Requires a service restart to apply.'},
        'HOME_ASSISTANT_API_URL': {'type': 'text', 'label': 'Home Assistant URL', 'required': False, 'placeholder': 'http://homeassistant.local:8123',
                                   'section': 'Connection'},
        'HOME_ASSISTANT_TOKEN': {'type': 'password', 'label': 'Home Assistant Long-Lived Token', 'required': False},
        'HOME_ASSISTANT_WEATHER_ENTITY': {'type': 'text', 'label': 'Weather Entity ID', 'required': False, 'default': 'weather.home',
                                          'section': 'Weather & air quality', 'dynamic': True},
        'HOME_ASSISTANT_AQI_ENTITY': {'type': 'text', 'label': 'Air Quality Entity (optional)', 'required': False, 'default': 'sensor.aqi_hourly_average',
                                      'note': 'Air quality shown next to the weather. Falls back to NEA’s public 24h PSI (worst region) when this sensor is unavailable; clear it to always use the PSI.', 'dynamic': True},
        'HOME_ASSISTANT_AQI_CATEGORY_ENTITY': {'type': 'text', 'label': 'Air Quality Category Entity (optional)', 'required': False, 'default': 'sensor.aqi_category', 'dynamic': True},
        'HOME_ASSISTANT_SCHOOL_DAY_ENTITY': {'type': 'text', 'label': 'School Day Sensor Entity', 'required': False, 'default': 'binary_sensor.school_day',
                                             'section': 'Day-type sensors', 'dynamic': True,
                                             'note': 'Day-type is checked once a day, so a change here applies from tomorrow.'},
        'HOME_ASSISTANT_WORKDAY_ENTITY': {'type': 'text', 'label': 'Workday Sensor Entity', 'required': False, 'default': 'binary_sensor.workday_sensor', 'dynamic': True},
        'HOME_ASSISTANT_DASHBOARD_URL': {'type': 'text', 'label': 'Dashboard/Screenshot URL', 'required': False,
                                         'section': 'Dashboard screen (ha_screen)',
                                         'note': 'Renamed from HOME_ASSISTANT_SLEEP_URL, which is still read as a fallback if this is unset, but no longer written by this UI.'},
        # Renamed from the legacy SLEEP_SCREEN_* prefix — config.py still
        # reads the old names as fallbacks, but this UI writes the new ones.
        'HA_SCREEN_DASHBOARD': {'type': 'text', 'label': 'Dashboard to Screenshot', 'required': False, 'placeholder': 'http://homeassistant.local:8123/lovelace/eink'},
        'HA_SCREEN_EINK_MODE': {'type': 'select', 'label': 'Puppeteer E-ink Mode', 'options': ['1', '2'], 'required': False,
                                'note': '1 = black/white, 2 = black/white/red'},
        'HA_SCREEN_ZOOM': {'type': 'text', 'label': 'Zoom Level', 'required': False, 'default': '1'},
        'HA_SCREEN_FORMAT': {'type': 'text', 'label': 'Output Format (optional)', 'required': False, 'placeholder': 'png'},
        'HA_SCREEN_WAIT': {'type': 'number', 'label': 'Wait Before Screenshot (ms)', 'required': False, 'default': '5000'},
        'HA_SCREEN_THEME': {'type': 'text', 'label': 'HA Theme', 'required': False, 'default': 'Graphite E-ink Light'},
        'ALERTS_ENABLED': {'type': 'checkbox', 'label': 'Alert in Home Assistant when a connector keeps failing', 'required': False, 'default': 'true',
                           'section': 'Alerts', 'dynamic': True},
        'ALERT_AFTER_MINUTES': {'type': 'number', 'label': 'Alert after failing for (minutes)', 'required': False, 'default': '10', 'min': 1,
                                'note': 'Day-type sensors alert on the first failure, since they are only checked once a day.', 'dynamic': True},
        'HA_NOTIFY_SERVICE': {'type': 'text', 'label': 'Also push via notify service (optional)', 'required': False, 'placeholder': 'mobile_app_my_phone',
                              'note': 'Leave blank for the Home Assistant notification bell only.', 'dynamic': True},
    },
    'MQTT': {
        'MQTT_ENABLED': {'type': 'checkbox', 'label': 'Use MQTT', 'required': False},
        'MQTT_BROKER': {'type': 'text', 'label': 'MQTT Broker Address', 'required': False, 'default': 'localhost'},
        'MQTT_PORT': {'type': 'number', 'label': 'MQTT Port', 'required': False, 'default': '1883'},
        'MQTT_USERNAME': {'type': 'text', 'label': 'MQTT Username', 'required': False},
        'MQTT_PASSWORD': {'type': 'password', 'label': 'MQTT Password', 'required': False},
        'MQTT_TOPIC_REFRESH': {'type': 'text', 'label': 'Refresh Topic', 'required': False, 'default': 'eink/display/refresh'},
        'MQTT_TOPIC_STATUS': {'type': 'text', 'label': 'Status Topic', 'required': False, 'default': 'eink/display/status'},
    },
    'Schedule & Testing': {
        'DAY_TYPE_FALLBACK': {'type': 'select', 'label': 'Day-Type Fallback', 'options': ['school_day', 'work_day', 'off_day'], 'required': False,
                              'dynamic': True,
                              'note': 'Used when the Home Assistant day-type sensors are off or unavailable. Day-type is checked once a day, so a change applies from tomorrow.'},
        'FORCE_SCREEN': {
            # No blank entry here — the select macro renders its own
            # "-- Select --" empty option as the "normal operation" choice.
            # option_labels shows scheduler.SCREEN_DISPLAY_NAMES in the
            # dropdown while the submitted/stored value stays the raw
            # screen_name — config.py compares FORCE_SCREEN against
            # scheduler.SCREEN_NAMES exactly, so the value can never change.
            'type': 'select', 'label': 'Force Screen (testing only — leave blank for normal operation)',
            'options': list(SCREEN_NAMES), 'option_labels': SCREEN_DISPLAY_NAMES,
            'required': False, 'dynamic': True,
        },
        'WAKE_INTERVAL': {'type': 'number', 'label': 'Wake Update Interval (seconds)', 'required': False, 'default': '30', 'dynamic': True},
        'SLEEP_INTERVAL': {'type': 'number', 'label': 'Sleep Update Interval (seconds)', 'required': False, 'default': '300', 'dynamic': True},
        'DEBUG_SKIP_TIME_CHECK': {'type': 'checkbox', 'label': 'Debug Mode (Always Awake)', 'required': False},
        'WAKE_HOUR': {'type': 'number', 'label': 'Wake Hour (24hr format)', 'required': False, 'default': '7', 'min': '0', 'max': '23',
                      'section': 'Legacy schedule fallback',
                      'note': 'Only used if schedule_config.json is missing or invalid. Edit the schedule directly on the Schedule page.'},
        'SLEEP_HOUR': {'type': 'number', 'label': 'Sleep Hour (24hr format)', 'required': False, 'default': '22', 'min': '0', 'max': '23',
                       'note': 'Legacy fallback — see Schedule page.'},
    },
    'Advanced': {
        # Rarely-touched knobs: the LTA endpoints only change if LTA changes
        # their API; the boot-check settings only matter for unusual networks.
        'CACHE_DURATION': {'type': 'number', 'label': 'Bus/Train Cache Duration (seconds)', 'required': False, 'default': '20', 'dynamic': True},
        'STALE_DATA_MAX_AGE': {'type': 'number', 'label': 'Keep Showing Old Bus/Train Data For (seconds)', 'required': False, 'default': '600', 'dynamic': True,
                               'note': 'While the LTA API is failing, the last good data stays on screen this long before an error is shown.'},
        'API_BUS_URL': {'type': 'text', 'label': 'Bus Arrival API URL', 'required': False, 'default': 'https://datamall2.mytransport.sg/ltaodataservice/v3/BusArrival'},
        'API_TRAIN_URL': {'type': 'text', 'label': 'Train Service Alerts API URL', 'required': False, 'default': 'https://datamall2.mytransport.sg/ltaodataservice/TrainServiceAlerts'},
        'API_BUS_STOP_INFO_URL': {'type': 'text', 'label': 'Bus Stop Info API URL', 'required': False, 'default': 'https://datamall2.mytransport.sg/ltaodataservice/BusStops'},
        'BOOT_CHECK_TIMEOUT': {'type': 'number', 'label': 'Boot Connectivity Check Timeout (seconds)', 'required': False, 'default': '3'},
        'INTERNET_CHECK_URL': {'type': 'text', 'label': 'Internet Reachability Check URL', 'required': False, 'default': 'https://www.google.com/generate_204'},
    },
}
