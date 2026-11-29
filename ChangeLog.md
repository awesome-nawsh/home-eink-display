# Changelog - Bus Arrival Display

## [V16.2] - More settings apply without a restart

- **24 settings are now live.** Saving one in the web panel, or editing `.env` over SSH, applies it within moments, with no restart:
  - **Display & logging:** `DISPLAY_FONT`, `LOG_LEVEL`.
  - **Timing & caching:** `WAKE_INTERVAL`, `SLEEP_INTERVAL`, `CACHE_DURATION`, `WEATHER_CACHE_DURATION`, `JOURNEY_TIME_CACHE_DURATION`, `STALE_DATA_MAX_AGE`.
  - **HA alerts:** `ALERTS_ENABLED`, `ALERT_AFTER_MINUTES`, `HA_NOTIFY_SERVICE`.
  - **Entities & journey:** the weather and AQI entities, `WEATHER_LAT`/`WEATHER_LON`, the day-type entities and `DAY_TYPE_FALLBACK` (these four take effect from the next day), `SHOW_JOURNEY_TIME`, `BUS_SERVICES_TO_TRACK`, `JOURNEY_DESTINATION[_SHORT]`.
  - **Testing:** `FORCE_SCREEN`, as before.
- **Live fields are marked.** They show an "applies live" badge in the web panel and a `(live)` line in `.env.example`. `CACHE_DURATION` and `STALE_DATA_MAX_AGE` are now on the web panel's Advanced card.
- **Still restart-only:** credentials, URLs, the MQTT broker, the routing provider, `HOME_ASSISTANT_ENABLED`, the bus stop code and header, and the legacy wake/sleep hours.
- **What a reload does:** it re-resolves the font and clears the font caches, updates the alert threshold and on/off switch, clears cached weather and journey data when their entity or destination changes, and redraws the screen only when something drawn changed.
- **Fix: removing a live setting from `.env` reverts it to its default.** Before, blanking `FORCE_SCREEN` in the web panel left the old screen forced until a restart.
- **Bad numbers no longer crash.** A typo like `WAKE_INTERVAL=abc` logs a warning and uses the default.
- `design.md` §15 rewritten. Guard tests check that no module imports a live setting by name and that the web panel's live flags match `config.DYNAMIC_CONFIG_VARS`. 9 new tests (223 total).

## [V16.1] - Layout editor covers every screen and stays in step with the code

- **`tools/layout_editor.html` rebuilt.** It now has one tab per screen: Bus & Train, Boot checklist, Daytime clock, Sleep screen, and HA dashboard (image upload). The old "Sleep screen" tab, which actually showed the HA dashboard behaviour, is gone. Bus & Train now includes the load bars, journey-time line, `+N more` line and AQI.
- **Coordinates come from `app/config.py`.** Each number in the editor's embedded JSON is either a `config.py` expression, a literal in the render code, or an editor-only estimate. The inspector shows where each value comes from.
- **New `tools/sync_layout.py`** rewrites the editor's numbers from `config.py`. `--check` exits 1 on any of: drift, an expression that no longer evaluates, an unclassified number, or a missing `source` function. `tests/test_layout_editor.py` runs it, so the tests fail when the editor falls behind the code.
- The preview uses the repo's own fonts from `pic/`, with a CDN fallback, so it matches the Pi's glyphs and works offline.
- `screen_layout.md` §5 rewritten. Stale `main.py` references and several wrong rows fixed: the bus number x position, the load-bar fill widths, the train icons.
- Limits: `--check` can't see a changed literal in the render code or a moved line range. 6 new tests (214 total).

## [V16] - Web panel: settings grouped by integration, with on/off switches

First release of the v16 batch (layout previewer, integration switches, more live settings).

- **Settings grouped by integration.** The web panel's **Journey Times**, **Home Assistant** and **MQTT** cards each have an on/off switch. Switching a card off greys out its fields; they stay visible but can't be edited.
- **Switching off never wipes settings.** Saving with a card switched off keeps that card's saved values in `.env`. Without this, the browser's habit of not sending disabled fields would have cleared them.
- **New `HOME_ASSISTANT_ENABLED`** (default on; blank or unset also means on, so existing `.env` files are unchanged). Setting it to `false` stops every Home Assistant call without deleting the HA settings:
  - weather comes from Open-Meteo
  - day-type uses `DAY_TYPE_FALLBACK`
  - `ha_screen` falls back to `daytime_screen`
  - the boot checklist skips its HA row
  - no alerts are sent

  It needs a restart.
- **One card for everything Home Assistant.** The Home Assistant card holds every HA setting under sub-headings: Connection, Weather & air quality, Day-type sensors, Dashboard screen, Alerts. The separate Home Assistant Alerts card is gone. The legacy `WAKE_HOUR`/`SLEEP_HOUR` now sit under a "Legacy schedule fallback" heading.
- `design.md` §17 explains the decision. 11 new tests in `test_web_config_toggles.py` (208 at the time).

## [V15.7] - Docs brought up to date, plus a "check all the docs" rule

Docs only, no code changes.

- `README.md` caught up with v15–v15.6. It still said v14.0 and described the daytime screen as a blank placeholder. It now covers the word clock (with a rendered `images/screen_daytime.png`), the Open-Meteo weather fallback, air quality, Home Assistant alerts, the robustness fixes, the Preview tab and the any-folder install note. Shipped items are ticked off the future-ideas list.
- `specifications.md`: feature table (HA alerts, bus "+N more", ten fonts), stale-data and no-HA behaviour, and the configuration reference (four-screen; alert, weather-location/AQI and `STALE_DATA_MAX_AGE` settings).
- `design.md` §16: why the alerts work the way they do, and their trade-offs.
- `CLAUDE.md`, `How-to.md`: the daytime screen is no longer called a placeholder, and the version line is current. `todo.md` marks alerts done and parks MQTT problem sensors.
- **New rule in `CLAUDE.md`, "Every Change: Check All the Docs":** every change must check each listed doc file for anything it makes out of date, fix it in the same PR, and list what was checked in the PR description.

## [V15.6] - Home Assistant alerts when a connector keeps failing

- **New: alerts in Home Assistant** (`app/alerts.py`). When a connector keeps failing, the display sends a notification to HA's bell, and optionally a push via `HA_NOTIFY_SERVICE`. Covered: LTA bus/train, weather, day-type sensors, journey routing, the MQTT broker and the `ha_screen` screenshot.
  - Alerts after `ALERT_AFTER_MINUTES` (default 10) with at least two consecutive failures, so one slow response never alerts. Day-type alerts on its first failure, since it's checked once a day.
  - One alert per outage, replaced by "recovered after N min" when it comes back.
  - Messages queue while HA itself is down and are sent once it's back, with an "HA was unreachable" note.
  - On startup the display clears its own old notifications, so one left over from before a restart can't linger forever.
  - Settings are on the web panel's new **Home Assistant Alerts** card. Setup and a 5-minute test are in `How-to.md` step 9.
- **Readable errors:** fetch errors are summarised for alerts ("can't connect to datamall2.mytransport.sg", "timed out", "HTTP 503").
- **Fix: HA URL format.** `HOME_ASSISTANT_API_URL` now accepts a trailing `/api`. `.env.example` showed that form while the code appends `/api/...` itself, so copying the example broke every HA call. The example now shows the base URL.
- **Fix: web panel checkboxes** now honour a field default, so an unset `ALERTS_ENABLED` shows ticked rather than being saved as off.
- New tests: `test_alerts.py` (197 total). Tested end to end on the Pi with a real LTA outage, which raised alerts and then recovered messages in HA.

## [V15.5] - Docs: installing as a different user or into a different folder

Docs only, no code changes.

- `How-to.md` step 2 explains that the app runs from any folder as any user, and lists what assumes the default `pi` user and `/home/pi/home-eink-display`: both systemd unit files, the sudoers example, and the commands in the docs. Each comes with the symptom if it's left wrong.
- Steps 6 and 7: the unit-file fix-up now uses `$(pwd)` instead of assuming the folder is named `home-eink-display`, is shown for `web_config.service` too, and there's a sudoers install variant for users other than `pi`.
- Troubleshooting covers `status=217/USER` / `status=200/CHDIR`, and the `/api/restart` permission entry mentions a sudoers user mismatch.
- `CLAUDE.md` marks the `pi` user/path as documented defaults, not requirements.

## [V15.4] - Code cleanup: shared helpers, explicit config imports, shared defaults

No change to what the display shows — all screens render pixel-identically before and after.

- **Shared request helpers** in `fetchers.py` (`_lta_headers()`, `_ha_headers()`, `_ha_state()`) replace several copy-pasted header blocks and two nested `fetch_state()` functions.
- **Train status shape**: the train fetcher always returns `{'disruptions': [...], 'content': '...'}`; an empty result is the "all clear", replacing the `"No Disruptions Today!"` magic string the renderer compared against.
- **OneMap destination geocode memoized** after the first success, instead of looked up on every journey calculation.
- **Shutdown cleanup runs once** (it was reached up to three times: signal handler, `finally`, `atexit`).
- **Explicit config imports**: `main.py`, `fetchers.py`, `render/bus_train.py` and `render/debug_screen.py` now import named values instead of `from config import *`, so pyflakes can check them; the live-reloadable `FORCE_SCREEN` is only ever read as `config.FORCE_SCREEN`.
- **New `app/defaults.py`**: default paths, legacy wake/sleep hours and MQTT broker/port/topics shared by `config.py` and `web_config.py`, replacing `web_config`'s duplicated copies.
- Leftovers removed: dead locals, unused `TOP_MARGIN`/`BOTTOM_MARGIN`/`FONT_XLARGE`, placeholder-less f-strings, `sys.path` growth on every `/api/preview_image` request.
- Fixed a ~3% flake in `test_tampered_session_cookie_denied` (it flipped the cookie's final base64 character, whose low bits are ignored).
- New tests: `test_main_cleanup.py`, `test_defaults.py`, plus expanded `test_fetchers.py` (173 total).

## [V15.3] - Fetcher robustness, LTA URL handling, bus row overflow

- **Malformed API responses no longer restart the display**: a 200 response with a missing field or unexpected JSON shape (bus, train, HA weather, HA day-type sensors, bus-stop lookup) now takes the same path as a network failure — backoff plus last-known-good data — instead of raising out of the fetch thread and taking the whole `bus_display` process down with it.
- **Backoff timer fix**: `BackoffManager` used `timedelta.seconds`, which wraps every 24h, so a day-old failure (e.g. across the overnight sleep screen) looked seconds old and stayed in backoff. Now `total_seconds()`.
- **LTA URL handling**: `BusStopCode` is now sent as a proper query parameter, and any legacy `?BusStopCode=` suffix in `.env` is stripped — so both older deployments and the plain endpoints documented in `.env.example`/the web panel work (the latter previously produced `…/BusArrival83139`). The `'Not Found - …'` placeholder defaults are replaced with the real LTA endpoints.
- **Bus stop location lookup** checks each returned record's `BusStopCode` instead of trusting the first result, paging with `$skip` if LTA ignores the filter — previously this could put journey times and the Open-Meteo weather on the wrong stop. A definitive "not found" is memoized; network failures are not.
- `JOURNEY_DESTINATION` no longer defaults to the literal string `"Destination"` (journey times are now off, with a startup warning, when unset). Startup warnings no longer claim weather is disabled without Home Assistant (Open-Meteo is the fallback).
- **Bus column overflow**: rows are capped at what fits (4 without journey lines, 3 with) and any remaining services are listed on a `+N more: 151, 154` line, instead of being drawn off the bottom of the panel. See `screen_layout.md`.
- **Web panel MQTT settings** (broker, credentials, topics) are now read from `.env` on each publish, so changes saved in the UI apply to the Refresh button and schedule-reload ping without restarting `web_config`.
- New tests: `test_fetchers.py`, `test_bus_rows.py`, plus expanded `test_web_config_auth.py` (164 total).

## [V15.2] - Screen Preview tab in the web panel

- New **Preview** tab (`/preview`) renders any of `combined`/`daytime`/`sleep`/`boot`/`debug` to a PNG directly in the browser — the same hardware-free code path as `tools/preview_render.py` (real `render.*` draw functions against a fake in-memory display, no e-ink hardware or SSH access needed). Scenario toggles mirror the CLI tool's flags: simulate a train disruption, weather unavailable, omit journey time, simulate a manual refresh — greyed out for screens that don't use them. Not offered for `ha_screen`, which fetches a live HA dashboard screenshot rather than drawing anything locally.
- `tools/preview_render.py`'s screen→renderer mapping is now a module-level `SCREEN_RENDERERS` dict, shared by the CLI and the new `/api/preview_image` route — one source of truth for which screens are previewable and how, rather than two copies drifting apart.
- New tests: `TestScreenPreview` in `test_web_config_auth.py` (143 total).

## [V15.1] - Web panel status bar shows its own uptime

- The status bar's "Web Panel" cell now shows how long `web_config.py` itself has been running, alongside the existing "Display Service" cell for `bus_display`. `/api/status` gained a `web_config` key (`uptime_seconds`/`uptime_formatted`) computed from a module-level start timestamp recorded at import — no shared file needed, since the process serving the request *is* the thing being reported on. New test: 138 total.

## [V15] - Daytime word clock, weather fallback, font chooser, web UI polish

- **Real `daytime_screen` content** (was a "Day time screen" placeholder): a word clock ("Quarter past two"), the date, and current weather. Deliberately quarter-hour-granular — a full e-ink refresh is slow and flashes the panel, so it redraws only when the quarter-hour bucket or the weather changes: 4 refreshes/hour, aligned to :00/:15/:30/:45 (each lands within one ~30s loop tick of the boundary). The pure model half (`build_daytime_model()`/`time_in_words()`) is unit-tested; `tools/preview_render.py --screen daytime` previews it.
- **Open-Meteo weather fallback** (free, no API key): weather no longer silently disappears when Home Assistant is unconfigured or down. New `get_weather()` chains HA → Open-Meteo → stale cache behind the same single cache key and backoff (a failure is recorded only when *both* sources fail). Location comes from new optional `WEATHER_LAT`/`WEATHER_LON`, else the bus stop's own coordinates. A pure WMO-code→condition mapping keeps both sources speaking HA's condition vocabulary.
- **Font chooser**: `DISPLAY_FONT` in `.env` (or the web panel's "Display & Fonts" section) picks the display typeface from `render/common.py`'s `FONT_REGISTRY` — three Atkinson weight pairings, general-purpose OFL statics of **Inter**, **IBM Plex Sans**, and **Noto Sans**, plus four e-ink-oriented faces: **Bitter** (slab serif designed for e-readers), **Literata** (Google Play Books' e-reading serif), **Lexend** (legibility-research sans), and **Fira Sans** (designed for low-resolution screens) — ten options total, each in `pic/<family>/` with its `OFL.txt`. Unknown names/missing files fall back to Atkinson Regular with a warning. Restart-required, like most `.env` values. The MDI icon font is untouched. The dropdown shows a live, server-rendered sample (`/api/font_sample/<name>`) underneath — drawn with the exact pipeline the panel uses, not a browser webfont approximation — so you can see a typeface before committing to a restart.
- **Web UI polish**: Settings categories reordered by how often they're actually touched — day-to-day knobs first, and a new **Advanced** card (LTA API URLs, boot-check knobs) that renders collapsed by default. All cards are now collapsible (`<details>`/`<summary>`, no JS). Fixed the `FORCE_SCREEN` dropdown showing two blank options ("-- Select --" and "(none)"). Screen identifiers (`sleep_screen`, `bus_train_screen`, ...) are now shown as friendly labels ("Overnight (Sleep Screen)", "Bus & Train", ...) on the Schedule page and in the `FORCE_SCREEN` dropdown — purely cosmetic, the stored/submitted values are unchanged.
- **Air quality**: shown next to humidity on the `bus_train_screen` weather section and in the `daytime_screen` detail line (with its category there, e.g. "AQI 57 (Moderate)"). Same two-source shape as weather: the household's own HA sensors first (`HOME_ASSISTANT_AQI_ENTITY` + optional `HOME_ASSISTANT_AQI_CATEGORY_ENTITY`), falling back to NEA's public 24-hour PSI (data.gov.sg, free, no key — worst of the five regional readings). The reading rides along inside the weather dict (fetched/cached with it); an air-quality fetch failure just hides it, never breaks weather. A reading change also triggers a daytime redraw.
- **ha_screen can now be disabled**: a new "Enabled" checkbox on the Schedule page switches `ha_screen` off entirely without losing its configured start/end times. A disabled `ha_screen` is treated as if its window never matched — any gap it would have claimed falls through to `daytime_screen`. The other three screens don't get this toggle; each is load-bearing (`daytime_screen` in particular is the scheduler's final fallback for any uncovered moment).
- **Bug fixes**: the web panel's "Refresh" and schedule-save MQTT publishes now decrypt a vault-encrypted `MQTT_PASSWORD` before handing it to the broker (previously sent the `enc:...` ciphertext straight through, which the broker rejected as "Not authorized"). `/api/restart` now uses `systemctl restart --no-block`, which queues the restart and returns immediately instead of blocking the HTTP request on `bus_display`'s full stop+start cycle — the old blocking call could exceed a short HTTP timeout even when nothing was actually wrong (existing deployments need to re-run the sudoers install step to pick up the new command).
- New tests: `test_weather.py`, `test_daytime_model.py`, `test_fonts.py`, `test_web_config_schema.py`, plus expanded coverage in `test_scheduler.py`, `test_web_config_schedule_forms.py`, and `test_web_config_auth.py` (137 total).

## [V14] - Rewrite in progress (branch `v14-rewrite`)

### Post-Phase-4 review pass (branch `v14-review-fixes`)

A three-reviewer code audit of the whole codebase (comments/readability, Pi-Zero efficiency, stale/redundant code), with each fix individually approved before implementation.

**Bug fixes:**
- A failed `ha_screen` dashboard fetch now genuinely retries on the next tick — previously the screen was marked active anyway, so the "will retry" log message was a lie and the panel kept the previous image until the window ended.
- `get_bus_stop_coordinates()` no longer memoizes a failed lookup — a transient network blip during the first journey calculation used to disable journey times until a service restart (`lru_cache` cached the `None`).
- The web UI's "applies live — no restart needed" flash message can now actually appear: `save_config` diffs submitted values against the current `.env` instead of counting every field as changed on every save.
- `paho-mqtt` pinned `>=2.0` and `mqtt_client.py` migrated to the v2 callback API — fresh installs get paho 2.x, where the old v1 constructor call crashed at startup. Also `connect_async()` so a broker that's down at boot self-heals when it returns (previously MQTT stayed dead for the life of the process).

**Resilience:**
- **Stale-data policy** (new `STALE_DATA_MAX_AGE`, default 600s): during an LTA outage, bus/train keep showing last-known-good data up to that age, then the display shows an explicit "data unavailable" error for that section — previously it silently went blank after 20 seconds. A genuinely empty response (no buses running) still renders blank; it's data, not an error. Weather serves stale readings indefinitely (ages gracefully) via the same new `DataCache.get_stale()` API instead of poking cache internals.
- **Real watchdog**: the in-process `Watchdog` class was structurally inert (fed and checked itself from the same thread — could never detect a hang) and is replaced by systemd's `Type=notify` + `WatchdogSec=900` with `sd_notify('WATCHDOG=1')` pings from the loop. Deploying this needs `sudo systemctl daemon-reload` after pulling the new unit file.
- The journey-time cache no longer grows unboundedly (timestamped keys are pruned each cycle), and `fetch_data_parallel()` reuses one thread pool instead of creating one per tick.

**New: live service status in the web panel** — `main.py` writes a per-tick health snapshot (uptime, active screen, day-type, MQTT state, API counters) to `STATUS_FILE_PATH` (default `/tmp/bus_display_status.json`); `/api/status` serves it and the Settings page status bar shows it (replacing a hardcoded "✓ Loaded").

**Renames/config:**
- `SLEEP_SCREEN_*` → `HA_SCREEN_*` (these six vars configure `ha_screen`, not the true sleep screen). Old names still read as fallbacks; `tools/migrate_env.py` copies them forward; the web UI gains an "ha_screen (Dashboard Screenshot)" section. The previously-dead `SLEEP_SCREEN_FORMAT` is now actually used (as `HA_SCREEN_FORMAT`).
- The debug screen shows the real `schedule_config.json` windows and today's resolved day-type instead of legacy `WAKE_HOUR`/`SLEEP_HOUR` and hardcoded "APIs configured"/"Routing ready" filler.

**Web hardening:** CSRF is now default-deny (every POST checked unless explicitly exempted); `/logout` is a CSRF-protected POST instead of a GET a cross-site image tag could trigger.

**Cleanups:** overlap warnings computed once per schedule load instead of every 30s tick (`resolve_active_screen()` now returns just the screen name); the duplicated debug/bus-train fetch-render block in `main.py` extracted to one helper; assorted stale comments fixed (ha_screen precedence docstring, pre-Phase-4 restart claims, leftover truncation marker); bare `except:` → `except OSError` in font loaders; `KNOWN_BAD_SECRET_KEYS` shared from one module; a tautological scheduler test now asserts a real value.

### Phase 4 — Dynamic (no-restart) config reload for the schedule and `FORCE_SCREEN`

Since Phase 1, config is loaded once at process start; changing anything meant a restart (a one-click action since Phase 3's `/api/restart`, but still a restart). This phase makes exactly two things reloadable live, without one — deliberately not "everything," since retrofitting dotted `config.SOMEVAR` lookups across every module for variables nobody's asked to change without a restart would be a large, invasive rewrite for no real benefit. See `design.md` §15 for the full rationale.

- `app/reload_watch.py` (new) — pure `get_mtime()`/`has_changed()` file-change detection, used as the mtime-poll backstop.
- `config.py` — `DYNAMIC_CONFIG_VARS = ('FORCE_SCREEN',)`, `reload_dynamic_vars()` (re-reads `.env`, refreshes `FORCE_SCREEN` in place), `config_reload_requested` event, new `MQTT_TOPIC_CONFIG_RELOAD` var, explicit `ENV_FILE_PATH` constant (replacing the implicit `load_dotenv()` search).
- `mqtt_client.py` — subscribes to `MQTT_TOPIC_CONFIG_RELOAD`; any message sets `config_reload_requested`.
- `main.py` — each loop tick, checks `config_reload_requested` and the `.env`/`schedule_config.json` mtimes; reloads the schedule and/or `config.FORCE_SCREEN` (now read via dotted access, not a bare imported name, so it actually sees live updates) as needed.
- `web_config.py` — saving the schedule now auto-publishes an MQTT `config_reload` message (no more "restart to apply" for schedule changes); saving only `FORCE_SCREEN` via the Settings page does the same. Everything else still needs a restart.
- `web_config_schema.py`/`_field_macros.html` — `FORCE_SCREEN` is marked `'dynamic': True`, rendered with an "applies live" badge in the Settings UI.
- New tests: `test_reload_watch.py`, `test_config_force_screen.py`.
- Explicitly deferred (see `todo.md`): expanding `DYNAMIC_CONFIG_VARS` to more variables.

### Phase 3 — `web_config.py` rewrite: session auth, scheduler UI, `/api/restart`, secrets at rest

Fixes a real auth bypass and closes out the last major file from before this rewrite. See `todo.md` for the full checklist.

- **Auth bypass fixed**: the previous "auth" was a bare unsigned cookie (`logged_in=true`) any client could forge to skip login entirely. Replaced with a real signed Flask `session` (itsdangerous, keyed by `app.secret_key`) — a tampered/forged cookie now fails signature verification. `WEB_CONFIG_SECRET_KEY`/`WEB_CONFIG_PASSWORD_HASH` no longer have insecure fallbacks; `web_config.py` refuses to start (`validate_web_config()`) if either is unset or a known placeholder.
- Minimal hand-rolled CSRF protection (session-stored token, checked on `/login`, `/save`, `/save_schedule`, `/api/restart`, `/api/refresh`) — no new dependency.
- **New `/schedule` + `/save_schedule`** — edits `schedule_config.json`'s four screen windows directly (`<input type="time">`), reusing `scheduler.validate_schedule()`/`detect_overlaps()` (never reimplemented). Surfaces schedule-conflict warnings in the UI — closes that `todo.md` item. Writes atomically (temp file + `os.replace()`).
- **New `/api/restart`** — actually restarts `bus_display` via `systemctl` (the old `/api/refresh` only ever triggered an MQTT data refresh, never a real restart despite the UI implying one). Requires a one-time sudoers entry — see `systemd/bus_display_restart.sudoers.example`, not auto-installed.
- **Secrets encryption at rest** (`app/secrets_vault.py`, new `cryptography` dependency): password-type `.env` fields (`API_KEY`, `GOOGLE_MAPS_API_KEY`, `ONEMAP_API_KEY`, `HOME_ASSISTANT_TOKEN`, `MQTT_PASSWORD`) are encrypted (`enc:` prefix) when saved through the web UI, decrypted transparently by `config.py` on read. Protects a leaked/shared/committed `.env` file in isolation — not a defense against full filesystem access to the device, since the key file (`app/.encryption_key`, gitignored) lives on the same disk. Existing plaintext values keep working untouched until re-saved once.
- `CONFIG_SCHEMA` updated for Phase 2: fixed stale `http://` API URL defaults, renamed `HOME_ASSISTANT_SLEEP_URL` field to `HOME_ASSISTANT_DASHBOARD_URL`, added a "Day-Type & Scheduler" category (including `FORCE_SCREEN` as a dropdown for quick testing), relabeled legacy `WAKE_HOUR`/`SLEEP_HOUR`/etc. as fallback-only.
- Rewrote as multiple small modules (`web_config_schema.py`, `web_config_env.py`, `web_config_schedule_forms.py`, `secrets_vault.py`) plus real Jinja templates (`app/templates/`) and static assets (`app/static/`), replacing the single inline-HTML-string file.
- New `systemd/web_config.service` — the panel now has its own persistent systemd unit instead of "run it separately."
- 39 new tests (`test_secrets_vault.py`, `test_web_config_env.py`, `test_web_config_schedule_forms.py`, `test_web_config_auth.py`) — the last of these includes the actual regression test for the fixed auth bug (a forged `logged_in=true` cookie, and a session cookie signed with the wrong secret, both correctly denied).
- Explicitly deferred: login rate-limiting/lockout (single-admin LAN app, low risk — conscious skip, see `todo.md`).
- New `tools/migrate_env.py` — migrates an existing `.env` to this phase's format (encrypts plaintext secrets, adds `HOME_ASSISTANT_DASHBOARD_URL`, generates `WEB_CONFIG_SECRET_KEY`/`WEB_CONFIG_PASSWORD_HASH` if missing, creates `schedule_config.json` from the template). Backs up `.env` first; never prints secret values.
- New [How-to.md](How-to.md) — step-by-step setup guide for running this project from scratch.

### Phase 2 — Four-screen scheduler, day-type gating, boot connectivity checklist

Replaces the single fixed `WAKE_HOUR`/`SLEEP_HOUR` pair and static "System Starting..." boot message. See `todo.md` for the full checklist and explicitly deferred items.

- `app/scheduler.py` — pure schedule logic (`load_schedule_config`, `validate_schedule`, `default_schedule_from_env`, `detect_overlaps`, `get_next_wake_time`, `resolve_active_screen`) driving four independently-scheduled screens defined in a new `schedule_config.json` (see `schedule_config.json.example`). Fixed precedence: `sleep_screen` > `bus_train_screen` > `daytime_screen` > `ha_screen`; overlaps are logged, not errors. Falls back to a schedule derived from the legacy `WAKE_HOUR`/`SLEEP_HOUR` if `schedule_config.json` is absent/invalid.
- `app/render/sleep_screen.py` (new) — the true overnight screen: minimal, locally-PIL-drawn (`MDI.WEATHER_NIGHT` icon + "Next wake: HH:MM"), no network fetch. Highest precedence of all four screens — the "ultimate override," never gated by day-type. While active, the main loop skips `fetch_data_parallel()` entirely, same as `ha_screen`.
- `app/day_type.py` + `fetchers.get_day_type_sensors()` — resolves `school_day`/`work_day`/`off_day` once per calendar day from `binary_sensor.school_day`/`binary_sensor.workday_sensor`, with a fallback if Home Assistant is unreachable. `bus_train_screen` is only eligible on `school_day`.
- `app/render/sleep_screen.py` (original) → renamed to `app/render/ha_screen.py` (`display_sleep_screen` → `display_ha_screen`) — same HA-dashboard-screenshot behavior, now driven by its own schedule entry. Moved to **lowest** precedence of the four — only shows in a genuine gap the other three don't claim. While `ha_screen` is active, the main loop skips `fetch_data_parallel()` entirely (no LTA/weather polling).
- `app/render/daytime_screen.py` (new) — placeholder screen ("Day time screen" centered); real content deferred.
- `app/boot_checks.py` + `app/render/boot_screen.py` (new) — boot-time connectivity checklist (Network/Internet/LTA API/Home Assistant), all four checks run before a single render+display() call.
- `config.py` — new vars: `HOME_ASSISTANT_SCHOOL_DAY_ENTITY`, `HOME_ASSISTANT_WORKDAY_ENTITY`, `DAY_TYPE_FALLBACK`, `SCHEDULE_CONFIG_PATH`, `BOOT_CHECK_TIMEOUT`, `INTERNET_CHECK_URL`, `HOME_ASSISTANT_DASHBOARD_URL` (falls back to legacy `HOME_ASSISTANT_SLEEP_URL`), `FORCE_SCREEN` (testing override — forces one screen regardless of schedule/day-type, invalid values logged and ignored). `WAKE_HOUR`/`SLEEP_HOUR` kept as the migration-fallback input to `default_schedule_from_env()`.
- `tests/` (new) — stdlib `unittest` coverage for `scheduler.py`, `day_type.py`, and `boot_checks.py`'s pure formatting function. Run via `python -m unittest discover -s tests`.
- `tools/preview_render.py` — added `--screen daytime`, `--screen sleep`, and `--screen boot` (fixed fake connectivity results, no network).
- **Known gaps carried into Phase 3**: `app/web_config.py`'s Schedule Settings section still references the legacy `WAKE_HOUR`/`SLEEP_HOUR`/`HOME_ASSISTANT_SLEEP_URL` vars, and schedule-conflict warnings are only logged (not shown in any UI) — both need the Phase 3 `web_config.py` rewrite. `tools/layout_editor.html` still uses the pre-rename `sleep_screen` naming (now ambiguous with the new true sleep screen — needs updating to disambiguate).

### Phase 1 — Module split (pure refactor, no behavior change)

`app/main.py` (~1600 lines, monolithic) is split into focused modules. Every function/class keeps its current name, signature, and logic — this phase changes only where code lives, not what it does.

- `app/config.py` — all environment variable loading, layout constants (`SCREEN_WIDTH`/`SCREEN_HEIGHT`/`COLUMN_OFFSET` and everything derived from them), `validate_configuration()`.
- `app/health.py` — `Watchdog`, `SystemHealth`.
- `app/fetchers.py` — `DataCache`, `BackoffManager`, the shared `http_session`, and every bus/train/weather/journey-time fetch function, `fetch_data_parallel()`.
- `app/mqtt_client.py` — `MQTTClient`.
- `app/render/common.py` — `MDI` icon table, font loaders, `DisplayManager`, `draw_mdi_icon`, `get_weather_icon`.
- `app/render/bus_train.py` — the awake-screen draw functions and `display_combined_view()`.
- `app/render/sleep_screen.py` — `display_sleep_screen()` (HA dashboard screenshot), name unchanged for this phase.
- `app/render/debug_screen.py` — `display_debug_screen()`.
- `app/main.py` — now orchestration only: startup validation, hardware init, boot screen, and the main loop, importing everything above.

`app/web_config.py` and `systemd/bus_display.service` are untouched by this phase.

This is Phase 1 of a larger, multi-phase rewrite (new screen types, a day-type-aware scheduler, `web_config.py` security/feature rewrite, dynamic config reload) — see `architecture.md`, `design.md` for the updated module layout, and later `[V14]` entries here as subsequent phases land.

## [V13] - 2025-01-XX

### 🎯 Major Features

#### API-Based Journey Time Calculation
- **NEW**: Integrated routing APIs to calculate real journey times to destination
- Supports two routing providers:
  - OneMap API (free, Singapore-based)
  - Google Maps Directions API (requires API key)
- Calculates total journey time including:
  - Wait time for bus arrival
  - Transit time from bus stop to destination
  - Estimated arrival time at destination

#### Journey Time Configuration
- Added `SHOW_JOURNEY_TIME` feature flag
- `BUS_SERVICES_TO_TRACK` - specify which bus services to track
- `JOURNEY_DESTINATION` - set destination address/location
- `JOURNEY_DESTINATION_SHORT` - optional short display name
- `ROUTING_API_PROVIDER` - choose between 'onemap' or 'google'
- `GOOGLE_MAPS_API_KEY` - for Google Maps integration
- `ONEMAP_API_KEY` - optional OneMap API token
- `JOURNEY_TIME_CACHE_DURATION` - cache routing results (default 30min)

### 🔧 Technical Improvements

#### API Integration
- `get_bus_stop_coordinates()` - fetch lat/lon from LTA DataMall
- `calculate_journey_time_onemap()` - OneMap routing integration
- `calculate_journey_time_google()` - Google Maps routing integration
- `calculate_journey_times_with_api()` - orchestrates journey calculations
- Intelligent caching for routing results (30min default vs 20s for bus data)

#### System Health & Monitoring
- Enhanced `SystemHealth` class with routing API metrics
- Track API calls for: bus, train, weather, and routing
- Separate error counters per API type
- `system_health.record_api_call()` tracks success/failure rates

#### Display Enhancements
- `draw_bus_section()` now displays journey times below bus boxes
- Shows destination, total time, and arrival time estimate
- Uses Material Design Icons for journey indicators
- Red text for journey info (better visibility on e-ink)
- Simplified journey display format

#### Code Organization
- Added MDI icons: `MAP_MARKER_DISTANCE`, `TIMER`, `NAVIGATION`
- Better separation of concerns between data fetching and journey calculation
- `fetch_data_parallel()` now returns journey_times as 4th value
- Journey calculations run after bus data is fetched (more efficient)

### 🐛 Bug Fixes & Improvements
- Fixed parallel data fetching to handle journey time dependencies
- Improved error handling for routing API failures
- Better backoff management for routing API calls
- Enhanced logging for journey time calculations

### 📝 Configuration
- Added validation for journey time configuration
- Warns if journey tracking enabled without proper setup
- Validates Google Maps API key when Google provider selected
- Better .env documentation with examples

### 🔄 API Changes
- `display_combined_view()` now accepts `journey_times` parameter
- `draw_bus_section()` signature updated with journey_times
- `fetch_data_parallel()` returns 4-tuple instead of 3-tuple

---

## [V12] - Previous Version

### Features from V12 (for reference)
- MQTT integration for Home Assistant
- Parallel API data fetching
- Weather integration from Home Assistant
- Sleep screen with dashboard screenshots
- System health monitoring
- Watchdog for hung processes
- Backoff manager for failed API calls
- Debug mode with configuration display
- Material Design Icons integration
- Two-column layout (buses + trains)
- Cache management with configurable durations

---

## Migration from V12 to V13

### Required Changes
1. Update `.env` file with new journey time variables:
```env
   SHOW_JOURNEY_TIME=true
   BUS_SERVICES_TO_TRACK="970,156,77"
   JOURNEY_DESTINATION="Your Destination"
   ROUTING_API_PROVIDER="onemap"
   JOURNEY_TIME_CACHE_DURATION=1800
