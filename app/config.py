"""Environment configuration, layout constants, and startup validation.

Every other module imports from here rather than reading os.getenv()
directly, so there is exactly one place that owns the process's
configuration. Most values are loaded once at import time and need a process
restart to pick up changes (explicit ``from config import (...)`` lists).

The exception is DYNAMIC_CONFIG_VARS ("live" settings): all read in one
place, _read_dynamic(), which reload_dynamic_vars() re-runs when main.py's
loop sees the MQTT config_reload topic or a .env change. ``from config import
X`` copies a value at import time, so live settings must be read as a dotted
``config.X`` at the point of use — tests/test_live_config.py fails if any
module imports one by name. Credentials, URLs, the MQTT broker, the routing
provider and HOME_ASSISTANT_ENABLED stay restart-only (see design.md §15).
"""
import sys
import os
import threading
import logging
from datetime import datetime
from dotenv import dotenv_values, load_dotenv

import defaults
from scheduler import SCREEN_NAMES  # FORCE_SCREEN validation below; scheduler.py has
                                     # no imports of its own, so this can't create a cycle.
from secrets_vault import get_or_create_key, decrypt_value

# Explicit path (rather than load_dotenv()'s implicit cwd-upward search) so
# reload_dynamic_vars() can re-read the exact same file later.
ENV_FILE_PATH = defaults.ENV_FILE_PATH
load_dotenv(ENV_FILE_PATH)

# Setting up directories
picdir = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'pic')
libdir = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'lib')
if os.path.exists(libdir):
    sys.path.append(libdir)

# Logging format; the level is LOG_LEVEL, a live setting applied by
# _read_dynamic() below (and again on every reload).
logging.basicConfig(format='%(asctime)s - %(levelname)s - %(message)s')

# Secrets-at-rest encryption key. Protects .env values viewed/shared/committed
# in isolation — NOT a defense against full filesystem access to this device,
# since the key must live on the same disk to be usable at process start.
SECRETS_KEY_PATH = os.getenv('SECRETS_KEY_PATH', defaults.SECRETS_KEY_PATH)
_secrets_key = get_or_create_key(SECRETS_KEY_PATH)

# ============================================================================
# CONSTANTS
# ============================================================================
BUS_LOAD_MAP_SIZE = {'SEA': 10, 'SDA': 50, 'LSD': 90}
BUS_LOAD_MAP_TEXT = {'SEA': 'Seats', 'SDA': 'Standing', 'LSD': 'Limited'}

# Physical panel dimensions — must match EPD_WIDTH/EPD_HEIGHT in
# lib/waveshare_epd/epd7in5b_V2.py. Every other layout constant below is
# either a fixed offset from the edges/each other or derived from these
# two values, so resizing the panel only means changing these two lines
# (DisplayManager checks the real hardware against these at startup and
# refuses to run if they've drifted apart).
SCREEN_WIDTH = 800
SCREEN_HEIGHT = 480

# Display layout constants
COLUMN_WIDTH_RATIO = 0.5
COLUMN_OFFSET = int(SCREEN_WIDTH * COLUMN_WIDTH_RATIO)  # x boundary between the bus column and the train/weather column
BUS_BOX_HEIGHT = 60
BUS_BOX_WIDTH = 160
BUS_BOX_Y_OFFSET = 70  # y_start for draw_bus_section: 15px below the header divider at y=55
BUS_BOX_Y_SPACING = 105
BUS_NUMBER_FONT_SIZE = 32
LOAD_FONT_SIZE = 16
BOTTOM_FONT_SIZE = 14
DIVIDER_WIDTH = 2
WEATHER_SECTION_HEIGHT = 140  # px reserved at the bottom of the right column for weather

# Standard font sizes (consolidated)
FONT_SMALL = 12
FONT_MEDIUM = 16
FONT_LARGE = 24
FONT_TIMESTAMP = 18  # timestamp, journey-time line, boot "Booted:" text
FONT_SECTION = 20    # weather header (bold) / train body font size
FONT_HEADER = 28     # bold section title font size: bus/train headers, DEBUG MODE
FONT_CLOCK = 64      # daytime_screen word clock ("Quarter past eleven" must fit 800px)

# The display typeface, DISPLAY_FONT, is a live setting — see _read_dynamic().

# Header layout (shared by the boot screen, main view, and debug screen)
HEADER_ICON_X = 15
HEADER_ICON_Y = 5
HEADER_ICON_SIZE = 50
HEADER_DIVIDER_Y = 55  # y of the divider line under both column headers
HEADER_TEXT_Y = 18     # y of both column header titles ("Bus Stop" / "Train Status")
COLUMN_DIVIDER_TOP_Y = 60  # y where the center vertical divider starts (below the header row)
TRAIN_COLUMN_INDENT = 20   # x indent of the train column from the center divider

# Bus section layout
BUS_SECTION_X = 20        # left x for the bus number box and journey divider
BUS_BOX_TOP_GAP = 10      # gap between a row's y and its box_top
BUS_TIMES_X = 200         # x for the arrival-times text (also the load-text fallback x)
BUS_LOAD_ICON_X = 195
BUS_LOAD_TEXT_X = 213
BUS_LOAD_BAR_X1 = 150
BUS_LOAD_BAR_X2 = 170
JOURNEY_ICON_X = 25       # x for journey-related MDI icons (map-marker, timer)
JOURNEY_HEADER_GAP = 35   # vertical space reserved for the optional journey destination header
LOAD_TEXT_Y_NUDGE = 8     # vertical centering correction for the load text/bar
JOURNEY_Y_GAP = 8         # gap below a bus box before its journey-time line
JOURNEY_LINE_HEIGHT = 22  # height of that journey-time line (18px icon/text + padding)
BUS_MORE_LINE_HEIGHT = 20 # "+N more" overflow line under the last bus row that fits
BUS_SECTION_BOTTOM = SCREEN_HEIGHT - 4  # lowest y the bus column may draw to

# Train section layout
TRAIN_SECTION_Y_OFFSET = 70      # y_offset start for train content, below HEADER_DIVIDER_Y
TRAIN_LINE_SPACING = 32          # vertical spacing between most train status lines
TRAIN_LINE_SPACING_SMALL = 28    # tighter spacing before "expected."/"Alert:" lines
TRAIN_WRAP_WIDTH = 22            # textwrap width for station lists and alert content
TRAIN_STATION_LINE_SPACING = 24
TRAIN_ALERT_LINE_SPACING = 22
TRAIN_DISRUPTION_GAP = 15        # gap after each disruption block
ALERT_SECTION_GAP = 10           # gap before the "Alert:" divider line
ALERT_POST_DIVIDER_GAP = 15      # gap after the "Alert:" divider, before the icon/label

# Weather section layout
WEATHER_POST_DIVIDER_GAP = 15  # gap after the weather divider before the header
WEATHER_HEADER_GAP = 28        # gap after "Weather" header before the icon/temp row

# Screen edges
SCREEN_MARGIN = 10       # standard left/right margin for divider lines
TEXT_RIGHT_MARGIN = 15   # margin subtracted for right-aligned text (timestamp/date)

# Resilience / timing
HTTP_TIMEOUT_DEFAULT = 10
HTTP_TIMEOUT_LONG = 15
# (Stuck-loop protection is systemd's WatchdogSec in bus_display.service,
# pinged via health.sd_notify() — no in-process timeout constant needed.)

# Environment variables with defaults
API_KEY = decrypt_value(os.getenv('API_KEY'), _secrets_key)
# LTA DataMall endpoints — the same defaults as .env.example and the web
# panel. The fetchers add BusStopCode as a query param themselves; a legacy
# value ending in `?BusStopCode=` still works (fetchers._lta_base_url).
BUS_API_URL = os.getenv('API_BUS_URL') or 'https://datamall2.mytransport.sg/ltaodataservice/v3/BusArrival'
TRAIN_API_URL = os.getenv('API_TRAIN_URL') or 'https://datamall2.mytransport.sg/ltaodataservice/TrainServiceAlerts'
API_BUS_STOP_INFO_URL = os.getenv('API_BUS_STOP_INFO_URL') or 'https://datamall2.mytransport.sg/ltaodataservice/BusStops'
HEADER_A = os.getenv('A_HEADER', 'Bus Stop')
BUS_STOP_CODE_A = os.getenv('BUS_STOP_CODE_A')

# Journey settings (SHOW_JOURNEY_TIME, BUS_SERVICES_TO_TRACK,
# JOURNEY_DESTINATION[_SHORT], JOURNEY_TIME_CACHE_DURATION) are live — see
# _read_dynamic(). The routing provider and its keys stay restart-only.

# Routing API Configuration
ROUTING_API_PROVIDER = os.getenv('ROUTING_API_PROVIDER', 'onemap').lower()  # 'onemap' or 'google'
GOOGLE_MAPS_API_KEY = decrypt_value(os.getenv('GOOGLE_MAPS_API_KEY'), _secrets_key)  # Required if using Google
ONEMAP_API_KEY = decrypt_value(os.getenv('ONEMAP_API_KEY'), _secrets_key)  # Optional for OneMap

# Legacy wake/sleep hours — no longer read directly by main.py's loop (see
# scheduler.py), kept only as the migration-fallback input to
# default_schedule_from_env() when schedule_config.json is absent.
WAKE_HOUR = int(os.getenv('WAKE_HOUR', defaults.WAKE_HOUR))
SLEEP_HOUR = int(os.getenv('SLEEP_HOUR', defaults.SLEEP_HOUR))
DEBUG_SKIP_TIME_CHECK = os.getenv('DEBUG_SKIP_TIME_CHECK', 'false').lower() == 'true'

# Four-screen scheduler (schedule_config.json). The day-type entities and
# DAY_TYPE_FALLBACK are live settings — see _read_dynamic().
SCHEDULE_CONFIG_PATH = os.getenv('SCHEDULE_CONFIG_PATH', defaults.SCHEDULE_CONFIG_PATH)

# Testing override: force a specific screen regardless of schedule/day-type
# (one of scheduler.SCREEN_NAMES, or unset/empty for normal resolution).
# Intended for verifying a screen renders correctly on real hardware without
# waiting for its schedule window or day-type to naturally occur — not meant
# to be left set in production. A live setting (see _read_dynamic()).
def _resolve_force_screen(raw_value):
    """Pure. Validates a raw FORCE_SCREEN string against scheduler.SCREEN_NAMES.
    Returns the valid screen name, or None (unset/empty/invalid). Invalid
    values are logged and treated as unset rather than raising, so a typo
    in .env degrades to normal schedule resolution instead of crashing."""
    raw_value = (raw_value or '').strip()
    if not raw_value:
        return None
    if raw_value not in SCREEN_NAMES:
        logging.warning(
            f"FORCE_SCREEN={raw_value!r} is not a valid screen name "
            f"({', '.join(SCREEN_NAMES)}) - ignoring, using normal schedule resolution"
        )
        return None
    return raw_value


# Where main.py drops its per-tick health/status JSON for web_config.py's
# /api/status to read (separate processes — a small file is the shared
# channel). Default under /tmp: rewritten every loop tick, so keeping it off
# the SD card matters more than surviving a reboot.
STATUS_FILE_PATH = os.getenv('STATUS_FILE_PATH', defaults.STATUS_FILE_PATH)

# Boot-screen connectivity checklist
BOOT_CHECK_TIMEOUT = float(os.getenv('BOOT_CHECK_TIMEOUT', '3'))
INTERNET_CHECK_URL = os.getenv('INTERNET_CHECK_URL', 'https://www.google.com/generate_204')

# Home Assistant Configuration
# Base URL, e.g. http://homeassistant.local:8123. A trailing '/api' (as
# .env.example used to show) is stripped — the code appends /api/... itself.
HOME_ASSISTANT_API_URL = (os.getenv('HOME_ASSISTANT_API_URL') or '').rstrip('/').removesuffix('/api') or None
HOME_ASSISTANT_TOKEN = decrypt_value(os.getenv('HOME_ASSISTANT_TOKEN'), _secrets_key)


def _parse_lat_lon(lat_raw, lon_raw):
    """Both must be set and parse as floats, else (None, None) — a half-set
    or garbled pair silently falling back to bus-stop coordinates is better
    than crashing config import."""
    try:
        return float(lat_raw), float(lon_raw)
    except (TypeError, ValueError):
        if lat_raw or lon_raw:
            logging.warning(
                f"WEATHER_LAT/WEATHER_LON not a valid pair ({lat_raw!r}, {lon_raw!r}) - "
                "falling back to bus stop coordinates for the weather location"
            )
        return None, None


# HOME_ASSISTANT_DASHBOARD_URL is the ha_screen image source (renamed from
# "sleep screen" now that it's shown per its own schedule entry, not tied to
# WAKE_HOUR/SLEEP_HOUR). HOME_ASSISTANT_SLEEP_URL is read as a fallback so
# existing .env files deployed before this rename keep working.
HOME_ASSISTANT_DASHBOARD_URL = os.getenv('HOME_ASSISTANT_DASHBOARD_URL') or os.getenv('HOME_ASSISTANT_SLEEP_URL')

# Master switch for every Home Assistant call (web panel: the Home Assistant
# card's "Use Home Assistant"). Off = treat HA as unconfigured everywhere —
# every HA call site already skips when the URL/token are unset — while the
# saved URL/token/entities stay in .env for switching back on.
HOME_ASSISTANT_ENABLED = (os.getenv('HOME_ASSISTANT_ENABLED') or 'true').lower() == 'true'  # blank = default on
if not HOME_ASSISTANT_ENABLED:
    HOME_ASSISTANT_API_URL = HOME_ASSISTANT_TOKEN = HOME_ASSISTANT_DASHBOARD_URL = None


def _env_with_legacy(new_name, legacy_name, default=None):
    """Read `new_name` from the environment, falling back to `legacy_name`
    (pre-rename .env files), then `default`. Empty string counts as unset."""
    return os.getenv(new_name) or os.getenv(legacy_name) or default


# ha_screen screenshot parameters (Puppeteer add-on query params). These
# configure ha_screen — the HA dashboard screenshot — NOT the true overnight
# sleep screen (render/sleep_screen.py, which takes no config at all).
# Renamed from the legacy SLEEP_SCREEN_* prefix, which dated from when the
# dashboard screenshot WAS the sleep screen; the old names are still read as
# fallbacks so existing .env files keep working, and tools/migrate_env.py
# copies them forward.
HA_SCREEN_DASHBOARD = _env_with_legacy('HA_SCREEN_DASHBOARD', 'SLEEP_SCREEN_DASHBOARD')
HA_SCREEN_EINK_MODE = _env_with_legacy('HA_SCREEN_EINK_MODE', 'SLEEP_SCREEN_EINK_MODE', '2')
HA_SCREEN_ZOOM = _env_with_legacy('HA_SCREEN_ZOOM', 'SLEEP_SCREEN_ZOOM', '1')
HA_SCREEN_FORMAT = _env_with_legacy('HA_SCREEN_FORMAT', 'SLEEP_SCREEN_FORMAT')
HA_SCREEN_WAIT = _env_with_legacy('HA_SCREEN_WAIT', 'SLEEP_SCREEN_WAIT', '5000')
HA_SCREEN_THEME = _env_with_legacy('HA_SCREEN_THEME', 'SLEEP_SCREEN_THEME', 'Graphite E-ink Light')

# MQTT Configuration
MQTT_ENABLED = os.getenv('MQTT_ENABLED', 'false').lower() == 'true'
MQTT_BROKER = os.getenv('MQTT_BROKER', defaults.MQTT_BROKER)
MQTT_PORT = int(os.getenv('MQTT_PORT', defaults.MQTT_PORT))
MQTT_USERNAME = os.getenv('MQTT_USERNAME', '')
MQTT_PASSWORD = decrypt_value(os.getenv('MQTT_PASSWORD', ''), _secrets_key)
MQTT_TOPIC_REFRESH = os.getenv('MQTT_TOPIC_REFRESH', defaults.MQTT_TOPIC_REFRESH)
MQTT_TOPIC_STATUS = os.getenv('MQTT_TOPIC_STATUS', defaults.MQTT_TOPIC_STATUS)
MQTT_TOPIC_CONFIG_RELOAD = os.getenv('MQTT_TOPIC_CONFIG_RELOAD', defaults.MQTT_TOPIC_CONFIG_RELOAD)

# ============================================================================
# LIVE SETTINGS (applied without a restart)
# ============================================================================
def _int_env(name, default):
    """An int from the environment; a blank or garbled value logs a warning
    and uses the default, so a typo saved from the web panel can't crash a
    live reload (or startup)."""
    raw = (os.getenv(name) or '').strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        logging.warning(f"{name}={raw!r} is not a whole number - using {default}")
        return default


DYNAMIC_CONFIG_VARS = (
    # Display & logging
    'LOG_LEVEL', 'DISPLAY_FONT',
    # Timing & caching
    'WAKE_INTERVAL', 'SLEEP_INTERVAL', 'CACHE_DURATION', 'WEATHER_CACHE_DURATION',
    'JOURNEY_TIME_CACHE_DURATION', 'STALE_DATA_MAX_AGE',
    # Home Assistant alerts
    'ALERTS_ENABLED', 'ALERT_AFTER_MINUTES', 'HA_NOTIFY_SERVICE',
    # Entities & journey (the day-type ones apply from the next day: day-type
    # is resolved once per calendar day, see day_type.py)
    'HOME_ASSISTANT_WEATHER_ENTITY', 'HOME_ASSISTANT_AQI_ENTITY',
    'HOME_ASSISTANT_AQI_CATEGORY_ENTITY', 'WEATHER_LAT', 'WEATHER_LON',
    'HOME_ASSISTANT_SCHOOL_DAY_ENTITY', 'HOME_ASSISTANT_WORKDAY_ENTITY', 'DAY_TYPE_FALLBACK',
    'SHOW_JOURNEY_TIME', 'BUS_SERVICES_TO_TRACK', 'JOURNEY_DESTINATION',
    'JOURNEY_DESTINATION_SHORT',
    # Testing
    'FORCE_SCREEN',
)
config_reload_requested = threading.Event()


def _read_dynamic():
    """The one place every DYNAMIC_CONFIG_VARS value is read from the
    environment, into this module's globals (so dotted config.X lookups
    elsewhere see a new value at once). Run at import and by
    reload_dynamic_vars(). Returns the names whose value changed."""
    global LOG_LEVEL, DISPLAY_FONT
    global WAKE_INTERVAL, SLEEP_INTERVAL, CACHE_DURATION, WEATHER_CACHE_DURATION
    global JOURNEY_TIME_CACHE_DURATION, STALE_DATA_MAX_AGE
    global ALERTS_ENABLED, ALERT_AFTER_MINUTES, HA_NOTIFY_SERVICE
    global HOME_ASSISTANT_WEATHER_ENTITY, HOME_ASSISTANT_AQI_ENTITY
    global HOME_ASSISTANT_AQI_CATEGORY_ENTITY, WEATHER_LAT, WEATHER_LON
    global HOME_ASSISTANT_SCHOOL_DAY_ENTITY, HOME_ASSISTANT_WORKDAY_ENTITY, DAY_TYPE_FALLBACK
    global SHOW_JOURNEY_TIME, BUS_SERVICES_TO_TRACK, JOURNEY_DESTINATION
    global JOURNEY_DESTINATION_SHORT, FORCE_SCREEN
    before = {name: globals().get(name) for name in DYNAMIC_CONFIG_VARS}

    LOG_LEVEL = (os.getenv('LOG_LEVEL') or 'INFO').upper()
    logging.getLogger().setLevel(getattr(logging, LOG_LEVEL, logging.INFO))
    # A friendly name from render/common.py's FONT_REGISTRY; unknown names
    # fall back to Atkinson Regular with a logged warning.
    DISPLAY_FONT = os.getenv('DISPLAY_FONT') or 'Atkinson Regular'

    WAKE_INTERVAL = _int_env('WAKE_INTERVAL', 30)
    SLEEP_INTERVAL = _int_env('SLEEP_INTERVAL', 300)
    CACHE_DURATION = _int_env('CACHE_DURATION', 20)
    WEATHER_CACHE_DURATION = _int_env('WEATHER_CACHE_DURATION', 1800)
    # Longer than the others, since routes don't change often
    JOURNEY_TIME_CACHE_DURATION = _int_env('JOURNEY_TIME_CACHE_DURATION', 1800)
    # How long the bus/train fetchers may keep serving last-known-good data
    # past its normal TTL while the LTA API is failing, before showing an
    # explicit "data unavailable" error. A genuinely empty API response (no
    # buses running) is NOT an error and renders as blank.
    STALE_DATA_MAX_AGE = _int_env('STALE_DATA_MAX_AGE', 600)

    # Home Assistant alerts (alerts.py): a notification in HA when a
    # connector keeps failing, and again when it recovers. Needs
    # HOME_ASSISTANT_API_URL/TOKEN. HA_NOTIFY_SERVICE optionally also pushes
    # via a notify service, e.g. mobile_app_my_phone (a leading 'notify.' is
    # accepted and dropped).
    ALERTS_ENABLED = (os.getenv('ALERTS_ENABLED') or 'true').lower() == 'true'
    ALERT_AFTER_MINUTES = max(_int_env('ALERT_AFTER_MINUTES', 10), 1)
    HA_NOTIFY_SERVICE = (os.getenv('HA_NOTIFY_SERVICE') or '').strip().removeprefix('notify.')

    HOME_ASSISTANT_WEATHER_ENTITY = os.getenv('HOME_ASSISTANT_WEATHER_ENTITY', 'weather.home')
    # Air quality: HA sensors first (hourly AQI value + optional category),
    # then NEA's public 24h PSI as the no-HA fallback. Set the AQI entity to
    # empty to skip straight to the PSI.
    HOME_ASSISTANT_AQI_ENTITY = os.getenv('HOME_ASSISTANT_AQI_ENTITY', 'sensor.aqi_hourly_average')
    HOME_ASSISTANT_AQI_CATEGORY_ENTITY = os.getenv('HOME_ASSISTANT_AQI_CATEGORY_ENTITY', 'sensor.aqi_category')
    # Optional explicit location for the Open-Meteo weather fallback; when
    # unset, the bus stop's own coordinates are used.
    WEATHER_LAT, WEATHER_LON = _parse_lat_lon(os.getenv('WEATHER_LAT'), os.getenv('WEATHER_LON'))
    HOME_ASSISTANT_SCHOOL_DAY_ENTITY = os.getenv('HOME_ASSISTANT_SCHOOL_DAY_ENTITY', 'binary_sensor.school_day')
    HOME_ASSISTANT_WORKDAY_ENTITY = os.getenv('HOME_ASSISTANT_WORKDAY_ENTITY', 'binary_sensor.workday_sensor')
    DAY_TYPE_FALLBACK = os.getenv('DAY_TYPE_FALLBACK') or 'work_day'

    SHOW_JOURNEY_TIME = (os.getenv('SHOW_JOURNEY_TIME') or 'false').lower() == 'true'
    BUS_SERVICES_TO_TRACK = [s.strip() for s in os.getenv('BUS_SERVICES_TO_TRACK', '').split(',') if s.strip()]
    JOURNEY_DESTINATION = os.getenv('JOURNEY_DESTINATION', '')  # e.g. "School Name, Singapore"
    JOURNEY_DESTINATION_SHORT = os.getenv('JOURNEY_DESTINATION_SHORT')  # short display name (optional)

    FORCE_SCREEN = _resolve_force_screen(os.getenv('FORCE_SCREEN', ''))

    return {name for name in DYNAMIC_CONFIG_VARS if globals()[name] != before[name]}


_read_dynamic()


def reload_dynamic_vars():
    """Re-reads .env and refreshes DYNAMIC_CONFIG_VARS in place. Triggered by
    main.py on the MQTT config_reload topic or a .env mtime change; main.py
    then applies the side effects (fonts, alert monitor, caches). A live
    setting removed from .env (the web panel deletes blanked fields) reverts
    to its default, rather than keeping the value load_dotenv set earlier.
    Returns the names whose value changed."""
    file_values = dotenv_values(ENV_FILE_PATH)
    for name in DYNAMIC_CONFIG_VARS:
        if file_values.get(name) is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = file_values[name]
    changed = _read_dynamic()
    logging.info(f"Dynamic config reloaded: {', '.join(sorted(changed)) or 'no live setting changed'}")
    return changed

# Global flag for manual refresh
refresh_requested = threading.Event()

# Boot timestamp
boot_timestamp = datetime.now()

# ============================================================================
# CONFIGURATION VALIDATION
# ============================================================================
def validate_configuration():
    """Validate critical environment variables on startup."""
    errors = []
    warnings = []

    # Critical configuration
    if not API_KEY:
        errors.append("API_KEY is required for bus/train APIs")
    if not BUS_STOP_CODE_A:
        errors.append("BUS_STOP_CODE_A is required")

    # Journey time configuration
    if SHOW_JOURNEY_TIME:
        if not JOURNEY_DESTINATION:
            warnings.append("SHOW_JOURNEY_TIME enabled but JOURNEY_DESTINATION not set")
        if not BUS_SERVICES_TO_TRACK:
            warnings.append("SHOW_JOURNEY_TIME enabled but BUS_SERVICES_TO_TRACK not set")
        if ROUTING_API_PROVIDER == 'google' and not GOOGLE_MAPS_API_KEY:
            errors.append("Google Maps selected but GOOGLE_MAPS_API_KEY not set")

    # Optional but recommended
    if MQTT_ENABLED and not MQTT_BROKER:
        warnings.append("MQTT enabled but MQTT_BROKER not set")
    if HOME_ASSISTANT_ENABLED and not HOME_ASSISTANT_DASHBOARD_URL:
        warnings.append("HOME_ASSISTANT_DASHBOARD_URL not set - ha_screen disabled")
    if not os.path.exists(SCHEDULE_CONFIG_PATH):
        warnings.append(
            f"schedule_config.json not found at {SCHEDULE_CONFIG_PATH} - "
            f"falling back to a schedule derived from WAKE_HOUR/SLEEP_HOUR"
        )
    if HOME_ASSISTANT_ENABLED and (not HOME_ASSISTANT_API_URL or not HOME_ASSISTANT_TOKEN):
        warnings.append(
            "HOME_ASSISTANT_API_URL/HOME_ASSISTANT_TOKEN not set - weather falls back to "
            "Open-Meteo, day-type resolution always uses DAY_TYPE_FALLBACK, and "
            "connector alerts are off"
        )

    # Log results
    if errors:
        logging.error("=" * 50)
        logging.error("CONFIGURATION ERRORS FOUND:")
        for error in errors:
            logging.error(f"  ✗ {error}")
        logging.error("=" * 50)
        return False

    if warnings:
        logging.warning("Configuration warnings:")
        for warning in warnings:
            logging.warning(f"  ⚠ {warning}")

    if not HOME_ASSISTANT_ENABLED:
        logging.info("Home Assistant off (HOME_ASSISTANT_ENABLED=false): weather from Open-Meteo, "
                     "day-type from DAY_TYPE_FALLBACK, no alerts or ha_screen")
    if ALERTS_ENABLED and HOME_ASSISTANT_API_URL and HOME_ASSISTANT_TOKEN:
        push = f", also pushed via notify.{HA_NOTIFY_SERVICE}" if HA_NOTIFY_SERVICE else ""
        logging.info(f"Home Assistant alerts on: after {ALERT_AFTER_MINUTES} min of failures{push}")

    logging.info("✓ Configuration validated successfully")
    return True
