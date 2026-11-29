# Design — home-eink-display

Design rationale: why the codebase is shaped the way it is, and the trade-offs behind each major decision. Read alongside [architecture.md](architecture.md) (the resulting structure) and [specifications.md](specifications.md) (the behavior it produces).

---

## 1. Guiding constraints

Every design decision in this codebase traces back to three hard constraints:

1. **A Raspberry Pi Zero W is weak** — single core, 512MB RAM. This rules out heavyweight frameworks, background job queues, databases, or anything that assumes headroom.
2. **The e-ink panel is slow and 3-color only** — full refreshes take seconds and visibly flash; there's no RGB, only black/white/red. This shapes both the rendering model and the refresh cadence (30s awake / 300s asleep, not real-time).
3. **This is a hobby project run unattended in someone's hallway** — it needs to keep working for weeks without intervention, degrade gracefully when an API is flaky, and be recoverable by "just restart the service" rather than requiring manual debugging. Simplicity and resilience were prioritized over architectural purity.

## 2. Monolithic single-file design (`main.py`)

**Decision**: nearly all logic — config, HTTP clients, caching, rendering, MQTT, the main loop — lives in one ~1580-line file rather than being split into modules/packages.

**Why**: on a Pi Zero W, process startup and import overhead matter, and there's exactly one entry point with no code reuse across other programs (aside from `web_config.py`, which is deliberately a separate, independent process). A single file also means no ambiguity about import order for the `sys.path` manipulation needed to reach the vendored `lib/waveshare_epd/` driver. The trade-off — a large file that's harder to navigate — is mitigated by consistent section grouping (constants → classes → fetchers → draw functions → main loop) and by this documentation set.

**When to reconsider**: if the file keeps growing (e.g. multi-bus-stop support, more integrations), splitting into `fetchers.py` / `render.py` / `mqtt.py` modules imported by `main.py` would be the natural next step — but only once there's enough surface area to justify the added import complexity.

## 3. Two-buffer rendering model

**Decision**: every draw function takes a `(draw, draw_r)` pair — two separate `PIL.ImageDraw.Draw` handles, one for the black image buffer, one for the red image buffer — rather than a single RGB canvas that gets quantized down to 3 colors at the end.

**Why**: this mirrors exactly how the Waveshare panel's controller works — it physically wants two 1-bit buffers, not one 24-bit image. Drawing directly into the two buffers avoids a color-quantization step and guarantees pixel-perfect output (no dithering artifacts, no ambiguity about which shade of a color the panel will render). The cost is that every draw call site has to know, explicitly, which buffer to target — there's no "just draw a red rectangle" abstraction. This is why [screen_layout.md](screen_layout.md) tracks color per element: it's not a style choice, it's a choice of *which physical buffer* the pixels land in.

**Implication for future layout changes**: any new element must be assigned to exactly one buffer (black or red) at design time — the panel doesn't support blending or a third mixed color.

## 4. Caching and backoff as two separate mechanisms

**Decision**: `DataCache` (TTL-based, "don't refetch if data is still fresh") and `BackoffManager` (failure-based, "don't retry if the endpoint is currently unhealthy") are deliberately kept as two independent, composable mechanisms rather than one combined "smart fetch" abstraction.

**Why**: they answer different questions and fail differently. Cache TTL protects the upstream API (and the Pi's limited bandwidth/CPU) from unnecessary polling under normal conditions. Backoff protects against wasting a refresh cycle retrying an API that's *currently down* — without it, every 20-30s loop iteration would re-attempt a failing call and add latency/log noise. Keeping them separate means each has a single, simple responsibility (`should_retry(key)` / `get(key, duration)`), and either can be reasoned about or changed independently. A manual (MQTT-triggered) refresh deliberately bypasses *both* — the user asked for fresh data now, so both the "don't bother yet" (cache) and "don't retry yet" (backoff) rationales are overridden.

**Trade-off accepted**: stale-cache fallback means the display can silently show data that's minutes old during an outage, with only a debug-level log line noting it. This was a deliberate choice — for a hallway display, "slightly stale bus times" is far less disruptive than "blank section" or a crash, and there was no requirement to surface staleness visually. If that trade-off changes (e.g. a future request to show a "data may be stale" indicator), that's a `screen_layout.md`-level addition, not a caching-layer change.

## 5. Stale-cache-first error handling philosophy

**Decision**: fetchers never propagate exceptions up to the render layer. Every failure path returns *something renderable*: the last good cached value (served past its normal TTL for up to `STALE_DATA_MAX_AGE` during an API outage), or — once even stale data is too old to trust — `None` as an explicit "the API is failing" sentinel that the bus/train draw functions render as a visible "data unavailable" error section. `None` is deliberately distinct from a successful-but-empty response (no buses running is real data and renders blank, not as an error). Weather is the exception to the age limit: a weather reading ages gracefully, so last-known-good weather is served indefinitely during an HA outage.

**Why**: a crashed render loop means a frozen display until systemd notices and restarts the process (and even then, the panel would need a fresh full render). Given the panel's slow refresh and the "just works in a hallway" requirement, availability of *some* output beats correctness of *fresh* output. This is the same philosophy behind the watchdog (§7) — the system is designed to degrade and keep going, not to halt on the first sign of trouble.

## 6. Provider-agnostic routing abstraction

**Decision**: `calculate_journey_time_onemap()` and `calculate_journey_time_google()` are separate functions with completely different request/response handling, but both normalize to the same `{'duration_mins', 'arrival_time'}` shape, and `calculate_journey_times_with_api()` dispatches between them via a single `ROUTING_API_PROVIDER` env var.

**Why**: OneMap is free and Singapore-specific (good default, no API key friction) but Google Maps may give better transit routing quality in edge cases and is worth supporting as a drop-in swap. Normalizing the return shape means `draw_bus_section()` and the caching layer above it don't need to know or care which provider answered — the abstraction boundary sits exactly at "provider-specific request/response parsing" and nowhere else. This avoids over-engineering a generic "routing provider interface" class hierarchy for what is, in practice, exactly two providers with no plans for more.

## 7. Reliability model: systemd watchdog, not in-process self-healing

**Decision**: hang detection and recovery both belong to systemd. The unit runs with `Type=notify` + `WatchdogSec=900`; the main loop pings `sd_notify('WATCHDOG=1')` every tick, and if the pings stop systemd kills and restarts the process. The app does **not** attempt to reset internal state, restart threads, or recover in-process.

**History**: the original design used an in-process `Watchdog` class, but it was structurally inert — the loop fed it and checked it from the same thread, so elapsed time was always ~0, and a genuinely hung loop never reached the check at all. The v14 review pass replaced it with the systemd mechanism, which watches the process from outside and can actually kill a wedged one. `WatchdogSec` (900s) must comfortably exceed the longest legitimate gap between ticks: `SLEEP_INTERVAL` (default 300s) plus a full e-ink refresh.

**Why**: attempting in-process recovery from an unknown-cause hang (e.g. a wedged GPIO call, a thread deadlock) is unreliable — you can't safely "reset" state you don't understand the corruption of. Exiting cleanly and letting the OS supervisor restart the whole process guarantees a known-good state (all singletons freshly constructed, all threads freshly started, GPIO cleanly reinitialized). This is a deliberate "let it crash" philosophy, borrowed from supervisor-tree designs, chosen because it's simple to reason about and matches what a solo hobbyist can debug via `journalctl` rather than in-process diagnostics.

**Known gap**: the CLAUDE.md "Known Issues" note about a `Restart=alwayson-falure` typo (now fixed to `Restart=on-failure`) is exactly the failure mode this model is vulnerable to — if the systemd unit's restart policy is ever misconfigured, a fatal error's clean exit becomes a permanent outage instead of a recovery. The correctness of this entire reliability model depends on the deployed unit file matching the one in `systemd/bus_display.service`.

This model previously had a second, code-level version of the same gap: `main()`'s `finally` block used to unconditionally `return 0`, and the watchdog-triggered exit path fell through to an implicit `None` return with no explicit exit code — both of which produced exit code `0` (success) regardless of *why* the process was exiting. Since `Restart=on-failure` only restarts on a non-zero exit, this meant a fatal error or a watchdog-detected hang would exit "successfully" and never trigger a restart at all — the process would just silently stay dead. Fixed by removing the `finally`-block `return 0` (so the `try`/`except` return values propagate) and making the watchdog path `return 1` explicitly instead of `break`ing into the same swallowed-exit-code trap.

## 8. MQTT as a non-blocking side channel

**Decision**: `MQTTClient` runs its network loop (`client.loop_start()`) on its own background thread, communicating with the main render loop only through a single `threading.Event` (`refresh_requested`) and one-way status publishes. It's constructed to no-op entirely if `MQTT_ENABLED=false`.

**Why**: the render loop's timing (30s/300s cadence, plus the multi-second e-ink refresh itself) must never be blocked by network I/O to a broker that might be slow, unreachable, or misconfigured. A single `Event` is the minimal-surface-area primitive for "signal that something happened" across threads — no queue, no lock contention beyond what `threading.Event` already provides internally. Making MQTT fully optional (rather than a required integration) matches this project's audience: someone running a bare Pi with no MQTT broker should get full core functionality (bus/train/weather) with zero configuration burden.

## 9. Config-as-environment, validated once at startup

**Decision**: all configuration is read from `.env` via `python-dotenv` at import time into module-level constants (not passed as parameters, not re-read at runtime), with a single `validate_configuration()` gate at startup that can hard-fail the process before any hardware or network I/O happens.

**Why**: fail-fast at startup is far cheaper to debug than failing three hours into unattended operation because a required key was missing. Treating config as static for the process lifetime (no hot-reload) is intentional — the systemd `Restart=on-failure` policy already means "change `.env`, restart the service" is the supported workflow, and Phase 3's `/api/restart` makes that a one-click action. Runtime hot-reloading of *every* variable was considered unnecessary complexity for a single-operator hobby deployment — Phase 4 (§14) adds a narrow, deliberate exception for exactly two things (the schedule and `FORCE_SCREEN`), not a general hot-reload system.

## 10. Font and icon strategy

**Decision**: text uses a single accessible font family (Atkinson Hyperlegible Next, Regular + Bold only) at a small fixed set of sizes; icons are drawn as glyphs from a bundled Material Design Icons webfont via the same PIL text-drawing path, not as separate bitmap/vector image assets.

**Why**: Atkinson Hyperlegible Next was chosen specifically for legibility at e-ink's screen-door-effect resolution and viewing distance across a hallway — this was a deliberate accessibility choice (see README credits), not a default. Drawing icons as font glyphs (rather than loading and blitting bitmap icons) keeps the rendering code uniform — every visual element on screen goes through the same `draw.text()`-shaped code path with a font object and a fill color, which is simpler to reason about and cheaper on a Pi Zero than image compositing. The cost is a fixed icon set (whatever MDI v7.4.47 ships) and coarser control over icon appearance than a custom-drawn vector would allow — acceptable given the icons used are all simple, common glyphs (bus, train, weather conditions, alerts).

## 11. Design tooling: `tools/layout_editor.html`

**Decision**: the exact pixel layout (positions, sizes, fonts, colors) is maintained as named constants in `app/config.py`'s layout block (plus a few literals in the draw functions), consumed by the screen renderers in `app/render/*.py` — there is no layout config file the app reads or parses at runtime. To make that layout reasonable to iterate on, a standalone, dependency-free HTML tool (`tools/layout_editor.html`) reproduces each drawn screen visually (one tab per screen, plus an image-preview tab for the HA dashboard), lets you drag/resize/re-simulate it, and exports coordinates back in a form that can be hand-copied into the code.

**Keeping the tool honest — the drift check**: the editor used to hold hand-typed numbers, and drifted badly as the code moved on (a missing screen, a mislabelled tab, line references into a `main.py` that no longer had the code). Its element data is now a JSON block in the HTML in which each number names the `config.py` expression it derives from, or is marked as a literal in the render code or an editor-only estimate. `tools/sync_layout.py` re-evaluates the expressions against `config.py` and rewrites the numbers; `--check` (also run by `tests/test_layout_editor.py`) fails on any mismatch, broken expression, unclassified number, or `source` function that no longer exists. The JSON stays embedded rather than a separate file so the page still opens from `file://` with no `fetch()`. What it can't see — a changed literal, a moved line range — still needs a human; see `screen_layout.md` §5.

**Why not a data-driven layout engine in the app itself**: on a Pi Zero W, an extra layer of layout-config parsing and generic draw dispatch is pure overhead for a screen that has exactly one layout, changed rarely, by one person. Keeping coordinates as constants in the draw functions is the simplest thing that works for the deployed app; the editor tool exists purely to make *designing* those values easier without needing to flash the Pi to see a change. This is a deliberate split: runtime code stays maximally simple, and design-time tooling absorbs the complexity of visualization/iteration.

## 12. Screen dimensions as a single source of truth

**Decision**: `SCREEN_WIDTH`/`SCREEN_HEIGHT` (`app/config.py:64-65`, currently `800`/`480`) are the one place the panel's pixel dimensions are defined. Every layout constant that depends on the screen size — `COLUMN_OFFSET`, screen-edge margins, the weather section's y-anchor, the timestamp's right-alignment — is either a fixed literal or an expression derived from these two constants at module load, computed once, not re-derived per render call. `DisplayManager.__init__` checks the real hardware's reported `epd.width`/`epd.height` against these constants at startup and raises immediately on a mismatch.

**Why**: earlier, several draw functions (`draw_timestamp`, `draw_weather_section_right`, `draw_train_section`) took `epd_width`/`epd_height` as parameters threaded down from `display_combined_view()`, which read them fresh from the hardware object (`epd.width`, `epd.height`) on every render call. This created two problems in practice: (1) it was easy to pass the wrong one — `draw_train_section`'s "leave room for weather" guard compared a *vertical* `y_offset` against an `epd_width`-derived threshold, a mistake that went unnoticed because the value (600) was simply too large to ever matter on a 480px-tall canvas, so the guard silently never fired; (2) `draw_bus_section` never received the panel width at all, so its journey-header divider line hardcoded `400` — correct only by coincidence, since `400` happens to equal `COLUMN_OFFSET` at the current panel size, with no code-level connection between the two. Neither bug crashed anything or was visible in normal operation, which is exactly why they survived undetected — they only would have surfaced as silent layout corruption if the panel size ever changed.

Collapsing to two constants read directly by every draw function (rather than threaded through call signatures) removes both failure modes at the source: there is now exactly one place to get the axis wrong (there's only one `SCREEN_WIDTH` and one `SCREEN_HEIGHT`, not an `epd_width` parameter that might silently be a height by mistake), and every dependent value is either a named constant or a derivation from these two, not a raw literal that happens to match by coincidence. The startup consistency check in `DisplayManager` exists because this refactor traded a self-correcting design (always re-read from hardware) for a faster, simpler one (trust two constants) — the check is what makes that trade safe: if this code is ever pointed at a different panel, it fails loudly at startup instead of silently drawing a corrupted layout.

**Retargeting to a different panel size**: change `SCREEN_WIDTH`/`SCREEN_HEIGHT` in `main.py` (two lines), matching the driver's `EPD_WIDTH`/`EPD_HEIGHT`. `COLUMN_OFFSET` and every other size-derived constant follow automatically; fixed pixel offsets (margins, gaps, icon sizes) do not scale and would need re-tuning by eye, same as any other layout change — see [screen_layout.md](screen_layout.md) §1 for the full list.

## 13. Four-screen scheduling: fixed precedence over configurable priority, day-type cached once per day

**Decision**: `sleep_screen`, `bus_train_screen`, `daytime_screen`, and `ha_screen` each get an independent daily time window in `schedule_config.json`, but the *order* in which overlapping windows resolve (`sleep_screen` > `bus_train_screen` > `daytime_screen` > `ha_screen`) is fixed in code, not a configurable field. Overlaps aren't validation errors — they're expected and resolved at runtime, with a logged warning naming which screen got overridden.

**Why**: the four screens aren't peers — `sleep_screen` genuinely needs to always win (it's the true "we're overnight, stop polling APIs entirely" state, the "ultimate override" that a misconfigured or overlapping schedule must never be able to suppress), `bus_train_screen` needs to beat `daytime_screen` (the general-purpose clock should never suppress real bus times), and `ha_screen` is deliberately lowest — it's an opportunistic "show the HA dashboard if nothing more important is scheduled" screen, not one that should ever bump real bus times or the daytime clock. Making precedence configurable would let a user create a genuinely nonsensical schedule (e.g. `ha_screen` overriding `sleep_screen`) for no real benefit — the four screens have a real hierarchy of importance, not an arbitrary one a config file should be free to invert. Logging the overlap (rather than treating it as a hard validation error) keeps the common case cheap: overlapping windows are actually the expected shape (e.g. `bus_train_screen`'s narrow morning window is deliberately nested inside `daytime_screen`'s broader one), so erroring on every overlap would force awkward non-overlapping schedules just to satisfy the validator. One practical consequence worth noting: `ha_screen`'s default schedule window sits entirely inside `daytime_screen`'s default window, so out of the box `ha_screen` never actually shows — the user needs to carve out a gap in `schedule_config.json` (e.g. narrow `daytime_screen`'s window) if they want it to appear.

**`sleep_screen` is deliberately minimal and local, unlike `ha_screen`**: `sleep_screen` draws directly with PIL (a `MDI.WEATHER_NIGHT` icon + next-wake-time text) rather than fetching anything over the network, whereas `ha_screen` fetches a full HA dashboard screenshot. This is intentional, not an oversight — the "ultimate override" screen must be able to render reliably even if the network, HA, or the Puppeteer add-on it depends on is down; a screen whose entire job is "we're definitely asleep, definitely not polling anything" shouldn't itself depend on the same network it's promising not to poll.

**Day-type resolved once per calendar day, not every loop iteration**: `day_type.DayTypeCache` only re-queries Home Assistant's `binary_sensor.school_day`/`binary_sensor.workday_sensor` when `date.today()` changes from the last resolution, not on every ~30s loop tick. This mirrors the philosophy in §5 (stale-cache-first) but for a different reason: day-type is inherently a once-a-day fact (a day doesn't become "less of a school day" at 10am), so re-querying it every loop iteration would be wasted API calls with no behavioral upside — and worse, if a `binary_sensor.school_day` helper ever flips state mid-morning for any reason, continuously re-resolving it would yank `bus_train_screen` away mid-commute, which is exactly the surprising behavior a display like this must avoid.

## 14. Web config auth: signed session over a bare cookie, hand-rolled CSRF over a new dependency

**Decision**: `web_config.py`'s login state is a real Flask `session` (an itsdangerous-signed cookie, keyed by `app.secret_key`), not the bare `response.set_cookie('logged_in', 'true', ...)` it used before Phase 3 — which any client could forge by setting that literal cookie value themselves, with zero cryptographic check. CSRF protection is a minimal hand-rolled session-stored token rather than pulling in a library like Flask-WTF.

**Why signed session, not a custom scheme**: Flask ships this for free (itsdangerous is a core dependency, not new), it's the standard, well-understood mechanism, and it directly closes the actual vulnerability — a tampered or forged cookie now fails signature verification and Flask treats it as an empty session, so `login_required` correctly denies access. There was no reason to build anything more elaborate (e.g. a server-side session store) for a single-admin hobby panel.

**Why hand-rolled CSRF, not a library**: the state-changing surface is small (five POST routes), and a session-stored nonce compared with `secrets.compare_digest` is the entire mechanism — maybe 20 lines. Pulling in Flask-WTF for this would add a dependency and its own template/form-object conventions for a project that otherwise renders plain Jinja forms. This is a case where "just enough" beats a general-purpose library.

**Startup guard, not a runtime fallback**: `WEB_CONFIG_SECRET_KEY`/`WEB_CONFIG_PASSWORD_HASH` used to fall back to a hardcoded secret and a hash of `"admin123"` respectively if unset — meaning a forgotten `.env` entry silently ran with a known-insecure default rather than failing loudly. `validate_web_config()` now refuses to start at all in that case (same "fail fast at startup" philosophy as `config.py`'s `validate_configuration()`, §9) — a misconfigured web panel exposed to the LAN is worse than a web panel that simply won't start until configured correctly.

**Secrets-at-rest encryption — stated scope, not oversold**: `secrets_vault.py` encrypts password-type `.env` values (Fernet, via the `cryptography` package) so a `.env` file viewed, shared, or accidentally committed *in isolation* doesn't expose API keys/tokens in plaintext. This is explicitly **not** a defense against someone with full filesystem access to the Pi itself — the decryption key (`app/.encryption_key`) has to live on the same disk for the running app to use it, so a fully compromised device defeats it trivially. The value is narrower and real: it protects against the class of accidents this project has already had close calls with in this rewrite (nearly showing secret values in a chat transcript, a `.env` that could be screen-shared or backed up carelessly) — not against a determined attacker with root on the device.

## 15. Dynamic config reload: a named allowlist, read with dotted access

**Decision**: the schedule (`schedule_config.json`) and a named list of "live" `.env` settings, `config.DYNAMIC_CONFIG_VARS`, reload without a process restart. Two things trigger a reload: an MQTT `config_reload` message (the web panel publishes one after saving a live field or the schedule) and an `.env`/schedule-file mtime poll in `main.py`'s loop. Phase 4 started this with just the schedule and `FORCE_SCREEN`. v16.2 widened the list to:

- **Display & logging:** `DISPLAY_FONT` and `LOG_LEVEL`.
- **Timing & caching:** `WAKE_INTERVAL`, `SLEEP_INTERVAL`, `CACHE_DURATION`, `WEATHER_CACHE_DURATION`, `JOURNEY_TIME_CACHE_DURATION` and `STALE_DATA_MAX_AGE`.
- **Home Assistant alerts:** `ALERTS_ENABLED`, `ALERT_AFTER_MINUTES` and `HA_NOTIFY_SERVICE`.
- **Entities & journey:** the weather, AQI and day-type entity IDs, `WEATHER_LAT`/`WEATHER_LON`, `DAY_TYPE_FALLBACK`, `SHOW_JOURNEY_TIME`, `BUS_SERVICES_TO_TRACK` and `JOURNEY_DESTINATION[_SHORT]`.

Everything else needs a restart (one click, via `/api/restart`).

**How it works**:
- **One reader:** `config._read_dynamic()` reads every live setting from the environment into `config`'s own globals. It runs at import and again from `reload_dynamic_vars()`, and returns the names that changed.
- **Reload reads `.env`:** `reload_dynamic_vars()` takes the live settings from the `.env` file itself. A live setting that has been removed from the file (the web panel deletes a blanked field's line) goes back to its default. With plain `load_dotenv(override=True)`, the old value would have stayed in `os.environ`.
- **Dotted reads:** `from config import X` copies the value at import time, so every consumer reads a live setting as `config.X` at the point of use. `tests/test_live_config.py` fails if any module under `app/` or `tools/` imports one by name.
- **Side effects in `main.py`:** after a reload, `main.py` applies what a new value alone can't change:
  - `render.common.apply_live_font()` re-resolves the font files and clears the font `lru_cache`s.
  - `alerts.apply_live_config()` updates the alert threshold and the on/off switch. Switching alerts off drops anything queued.
  - The fetch cache is cleared when an entity, the weather location or a journey setting changes, since cached results came from the old one.
  - The current screen redraws when something it draws changed: the font, an entity, the weather location or a journey setting. A log-level or interval change doesn't flash the panel.
  - The log level is set inside `_read_dynamic()` itself, because `config.py` owns logging.
- **One list, two copies:** the web panel's "applies live" badges come from the schema's `dynamic` flags, and `web_config.py` uses the same flags to decide whether a save pings a reload or asks for a restart. A test keeps the flags equal to `DYNAMIC_CONFIG_VARS`. `web_config.py` deliberately doesn't import `config.py`.

**What stays restart-only, and why**:
- **Credentials and API keys:** they're decrypted once at import.
- **URLs:** the LTA endpoints, the HA URL, the dashboard URL and the `HA_SCREEN_*` screenshot parameters, which build a URL. These are tied to the shared HTTP session and to the alert dispatcher's base URL.
- **The MQTT broker settings:** changing them would mean reconnecting the client.
- **The routing provider and its keys.**
- **`HOME_ASSISTANT_ENABLED`:** it blanks the HA connection settings at import, so it belongs with them.
- **`BUS_STOP_CODE_A` and `A_HEADER`:** core identity, rarely changed. `A_HEADER` is also stored under a different name (`HEADER_A`), which the one-name-for-both list doesn't fit.
- **`DEBUG_SKIP_TIME_CHECK`:** it changes the boot sequence and loop mode.
- **`WAKE_HOUR`/`SLEEP_HOUR`:** they only feed the fallback schedule.
- **The boot-check settings:** they're only used at boot.

**Day-type settings apply from the next day**: day-type is resolved once per calendar day (`day_type.py`, §13), so a changed day-type entity or `DAY_TYPE_FALLBACK` is picked up at the next date change. Re-resolving mid-day would defeat the point of resolving once a day. The web panel says so next to those fields.

**Two trigger paths, not one**: the MQTT `config_reload` topic is the fast path, near-instant. The mtime poll is the backstop for files edited directly (e.g. over SSH), which never go through `web_config.py` and so never trigger the MQTT publish. Neither alone covers both workflows.

**Trade-offs**: a live setting needs one extra test-guarded rule: dotted reads, never named imports. A typo in a live number (e.g. `WAKE_INTERVAL=abc`) logs a warning and uses the default rather than raising, since a reload must never take the running display down.

## 16. Home Assistant alerts: sustained-failure threshold, sent from the main loop

**Decision**: `alerts.py` alerts on a connector only after it has failed for `ALERT_AFTER_MINUTES` (default 10) *and* at least two consecutive times, sends one alert per outage plus a "recovered" message, and delivers them via HA's REST API (a persistent notification, optional `notify.<service>` push) from the main loop thread. Day-type is the one exception: it alerts on its first failure.

**Why**:
- **Threshold, not every failure:** LTA and HA blip often enough (slow first responses, single timeouts) that alerting per failure would be noise. Ten minutes also lines up with `STALE_DATA_MAX_AGE`, the point at which the display itself gives up on cached bus/train data.
- **Two failures as well as the time:** a connector can fail once right before its screen stops polling it (e.g. the bus window ends). Requiring a second failure stops that lone blip turning into an alert ten minutes later.
- **Checked every tick, not only on a new failure:** backoff spaces retries out to 1, 3, 7 and 15 minutes, so waiting for the next failure would make alerts late.
- **Day-type alerts immediately:** it's resolved once per calendar day and a failure silently uses the fallback day-type all day, so waiting would mean the alert arrives after the damage is done, if ever.
- **REST notifications rather than MQTT problem sensors:** works with just the HA URL and token the display already has, and needs no HA automation to be written. Per-connector MQTT sensors (for dashboards/automations) were considered and parked in `todo.md`.
- **Sent from the main loop, not the fetch threads:** a slow or unreachable HA must never stall the data fetches. Messages queue while HA is down. A 4xx is logged and skipped so a bad token or mistyped notify service can't block later alerts. Dispatch never raises into the loop.
- **Stale notifications dismissed at startup:** outage state is in memory, so after a restart an old "failing" notification would never get its "recovered". Dismissing on startup and letting a still-broken connector re-alert is simpler than persisting state.

**Trade-offs**: a connector is only checked while its screen polls it, so an outage that starts outside its window isn't noticed until the next window, and its "recovered" can arrive the next morning. If HA itself is what's down, alerts can't reach you until it's back; you then get the queued alerts plus an "HA was unreachable from … to …" note.

## 17. Integration on/off switches: grey out, never wipe

**Decision**: the settings page groups fields into one card per integration (`CATEGORY_TOGGLES` in `web_config_schema.py`: Journey Times → `SHOW_JOURNEY_TIME`, Home Assistant → `HOME_ASSISTANT_ENABLED`, MQTT → `MQTT_ENABLED`). Switching a card off disables its `<fieldset>` (greyed out, still visible), and on save `build_env_updates` skips that card's fields entirely, so their saved values stay in `.env`. `HOME_ASSISTANT_ENABLED` is new; `false` makes `config.py` blank the HA URL, token and dashboard URL at import, so every existing "HA not configured" path (Open-Meteo weather, `DAY_TYPE_FALLBACK`, no alerts) applies without touching each caller. `main.py` swaps a scheduled `ha_screen` for `daytime_screen`, and the boot checklist drops its HA row.

**Why**:
- **Skip on save, not just grey out:** browsers don't submit disabled fields, and a missing field normally means "cleared". Without the skip, switching HA off and saving would delete the URL and token.
- **One master switch rather than per-feature flags:** turning HA off for a while (HA down for maintenance, testing the Open-Meteo fallback) is the use case; per-feature switches would be more settings for little gain.
- **Blank = on:** existing `.env` files don't have the variable, and they must keep working unchanged.

**Trade-offs**: `HOME_ASSISTANT_ENABLED` needs a restart, like the connection settings it gates. Sub-sections inside a card are headings only; they have no switch of their own.

## 18. Related documents

- [specifications.md](specifications.md) — what the system does
- [architecture.md](architecture.md) — how it's structured
- [screen_layout.md](screen_layout.md) — the concrete output of the rendering design described in §3, §10, §11
