# home-eink-display — Claude Code Context

## What This Is
A Raspberry Pi e-ink display that shows Singapore bus arrival times, MRT disruption alerts, weather, and journey-time estimates during the day, an overnight sleep screen, and (optionally) a Home Assistant dashboard screenshot. Adapted from [awesomelionel's project](https://github.com/awesomelionel/singapore-bus-timing-edisplay).

**Current version:** v16.2 (v16: web panel settings grouped by integration with on/off switches incl. `HOME_ASSISTANT_ENABLED`; v16.1: layout editor covers every screen, drift-checked against `config.py`; v16.2: 24 settings apply live without a restart; v15: daytime word clock, Open-Meteo weather fallback, font chooser, web UI polish, on top of v14's module-split/scheduler/web-config rewrite; v15.3–v15.7: fetcher robustness, code cleanup, Home Assistant alerts for failing connectors, docs)
**Status:** Production, running as two systemd services on a Raspberry Pi Zero W

Setting this up from scratch? See [How-to.md](How-to.md) for the full step-by-step guide. For how the code is structured, why, and exact pixel layout, see [architecture.md](architecture.md), [design.md](design.md), and [screen_layout.md](screen_layout.md) respectively — this file is a quick-orientation doc, not the deep reference.

---

## Hardware
- Raspberry Pi Zero W (user: `pi`, home: `/home/pi/`)
- Waveshare 7.5" e-ink display, B/W/R — driver: `epd7in5b_V2`
- Connected via GPIO HAT (no soldering)
- Pi path: `/home/pi/home-eink-display/`

These are the **documented defaults**, not requirements. The code works from any folder, as any user. But the `systemd/` unit files, the sudoers example and the commands in these docs assume them, so an install elsewhere needs those adjusting. See `How-to.md` step 2. Wherever these docs say `/home/pi/home-eink-display` or `pi@`, substitute the real path and user.

---

## Directory Structure

```
home-eink-display/
├── app/
│   ├── main.py                 # Entry point / orchestration only — the scheduler loop
│   ├── config.py               # All env vars, layout constants, validate_configuration(),
│   │                           # dynamic-reload support (config.py's own docstring explains this)
│   ├── health.py                # sd_notify (systemd watchdog pings), SystemHealth
│   ├── fetchers.py               # All data-fetch functions, DataCache, BackoffManager, http_session
│   ├── mqtt_client.py             # MQTTClient
│   ├── scheduler.py                # Four-screen scheduling: schedule_config.json load/validate/resolve
│   ├── day_type.py                  # school_day/work_day/off_day resolution (once/calendar day)
│   ├── boot_checks.py                # Boot-time connectivity probes
│   ├── reload_watch.py                # Pure file-mtime-change detection (dynamic reload backstop)
│   ├── secrets_vault.py                # Encrypt/decrypt password-type .env values at rest
│   ├── defaults.py                      # Default paths/MQTT values shared by config.py and web_config.py
│   ├── alerts.py                         # Home Assistant notifications when a connector keeps failing
│   ├── render/                          # All screen-drawing code (one file per screen + shared helpers)
│   │   ├── common.py                     # DisplayManager, MDI icon table, font loaders
│   │   ├── bus_train.py                   # bus_train_screen
│   │   ├── sleep_screen.py                 # sleep_screen (true overnight screen)
│   │   ├── ha_screen.py                     # ha_screen (HA dashboard screenshot)
│   │   ├── daytime_screen.py                 # daytime_screen (word clock + date + weather)
│   │   ├── boot_screen.py                     # Boot connectivity checklist
│   │   └── debug_screen.py                     # Dev-only env-var dump
│   ├── web_config.py                    # Flask app: routes only
│   ├── web_config_schema.py              # CONFIG_SCHEMA (pure data)
│   ├── web_config_env.py                  # Pure .env read/build-updates/atomic-write
│   ├── web_config_schedule_forms.py        # Pure form<->schedule dict conversion + atomic JSON writer
│   ├── templates/, static/                  # Jinja templates + CSS/JS for the web panel
│   ├── schedule_config.json.example          # Template — real file is gitignored, per-deployment
│   ├── .env                                   # NOT in git — your real secrets
│   └── .encryption_key                         # NOT in git — auto-generated, encrypts .env secrets
├── lib/waveshare_epd/                     # Waveshare e-ink driver library (only epd7in5b_V2.py used)
├── pic/                                    # Fonts loaded by PIL at runtime; DISPLAY_FONT picks
│                                           # a family from render/common.py's FONT_REGISTRY
├── systemd/
│   ├── bus_display.service                 # Main display process
│   ├── web_config.service                    # Web config panel process
│   └── bus_display_restart.sudoers.example    # One-time sudoers setup for /api/restart
├── tools/
│   ├── preview_render.py                    # Render any screen to a PNG, no Pi/hardware needed
│   ├── layout_editor.html                    # Drag/resize layout mock-up of every screen (open from disk)
│   ├── sync_layout.py                         # Sync layout_editor.html's numbers from config.py (--check: drift)
│   └── migrate_env.py                          # Migrate an older .env to the current format
├── tests/                                   # stdlib unittest — run via `python -m unittest discover -s tests`
├── images/                                  # Photos of the physical display (docs only)
├── .env.example                             # Template — commit this
├── How-to.md                                 # Step-by-step setup guide for new installs
├── architecture.md, design.md,
│   specifications.md, screen_layout.md         # Deep reference docs
├── todo.md                                    # Running checklist of planned/deferred work
├── ChangeLog.md
└── CLAUDE.md                                   # This file
```

---

## The Four Screens

Since Phase 2, the display cycles through four screens on independent schedules (`app/schedule_config.json`), with a fixed precedence when windows overlap:

`sleep_screen` (overnight, "ultimate override") > `bus_train_screen` (bus/train/weather/journey view, only eligible on a `school_day`) > `daytime_screen` (word clock + date + weather; the fallback when no other window matches) > `ha_screen` (HA dashboard screenshot, only shows in an unclaimed gap).

Day-type (`school_day`/`work_day`/`off_day`) is resolved once per calendar day from two Home Assistant `binary_sensor` entities. See `specifications.md` §3.1 and `design.md` §13 for the full precedence/day-type rationale.

`FORCE_SCREEN=<screen_name>` in `.env` forces any one screen regardless of schedule/day-type — useful for testing, and (since Phase 4) applies live without a restart.

---

## Configuration
All configuration is via `.env` (loaded by `python-dotenv`) plus `app/schedule_config.json` (the four screens' time windows). See `.env.example` and `app/schedule_config.json.example` for every variable/field with descriptions.

Key `.env` variables:
- `API_KEY` — LTA DataMall API key (required)
- `BUS_STOP_CODE_A` — 5-digit bus stop code
- `HOME_ASSISTANT_API_URL` / `HOME_ASSISTANT_TOKEN` — HA integration (weather, day-type sensors, `ha_screen`)
- `HOME_ASSISTANT_ENABLED` — master HA switch (default on); `false` stops every HA call but keeps the settings
- `SHOW_JOURNEY_TIME` — enable/disable commute time estimates
- `WAKE_HOUR` / `SLEEP_HOUR` — **legacy fallback only**, used solely to derive a default schedule if `schedule_config.json` is missing/invalid
- `MQTT_ENABLED` — allow HA to trigger display refreshes and config reloads
- `WEB_CONFIG_SECRET_KEY` / `WEB_CONFIG_PASSWORD_HASH` — **required**, no insecure fallback; `web_config.py` refuses to start without real values here

Many `.env` changes need a restart to apply (`/api/restart` in the web UI, or `sudo systemctl restart bus_display`). The exceptions apply live, with no restart needed: the schedule (`schedule_config.json`) and the settings listed in `config.DYNAMIC_CONFIG_VARS`. These are the font and log level, the update intervals and cache durations, the HA alert settings, the entity IDs, the weather location, the journey settings, and `FORCE_SCREEN`. They're marked "applies live" in the web panel and `(live)` in `.env.example`. Day-type changes take effect from the next day. In code, read a live setting as `config.X`, never `from config import X`; a test enforces this. See `design.md` §15.

---

## Deploy Workflow (Mac → Pi)

```bash
# 1. Make changes locally and commit
git add .
git commit -m "your message"
git push

# 2. SSH to Pi and pull
ssh pi@<pi-ip>
cd /home/pi/home-eink-display   # or wherever you cloned it
git pull

# 3. Restart the service(s)
sudo systemctl restart bus_display
sudo systemctl restart web_config   # only if web_config.py changed

# 4. Check it's running
sudo systemctl status bus_display
journalctl -u bus_display -f   # live logs
```

Upgrading an existing deployment's `.env` from an older phase? Run `python3 tools/migrate_env.py` first (backs up `.env`, encrypts plaintext secrets, adds any new required vars).

---

## Every Change: Check All the Docs

**Any update — code, config or docs, however small — must check every file below for anything it makes out of date, and fix it in the same PR.** Don't update only the obvious file: the docs have repeatedly drifted (e.g. the README still said v14 and called the daytime screen a placeholder long after v15 shipped).

Before opening a PR, search the repo for the names, settings, behaviours and version numbers the change touches (`grep -rn` across `*.md`, `.env.example`, `app/`, `tools/`, `systemd/`), then go through each of these:

- `README.md`: feature descriptions, screenshots, "Future Enhancement Ideas" ticks, current version
- `CLAUDE.md` (this file): directory structure, current version, screen descriptions, known issues
- `How-to.md`: setup steps, settings, troubleshooting
- `specifications.md`: purpose, feature table, functional requirements, configuration reference, known limitations
- `architecture.md`: module table and data flow
- `design.md`: add or adjust a numbered section when a design decision is made or changed
- `screen_layout.md`: any change to what's drawn, or where
- `todo.md`: tick what's done, add what's deferred
- `.env.example` and `app/web_config_schema.py`: every new or changed setting appears in both
- `systemd/` files and the sudoers example: paths, users, commands
- `ChangeLog.md`: after merge, per the Release Workflow below

`ChangeLog.md`'s older entries and `Dev Log.md` are historical records; don't rewrite them.

In the PR description, list which of these files were updated, and say "checked, no change needed" for the rest.

---

## Release Workflow

**Every merge to `main` gets a release — no batching, no skipping.** After merging a PR (any size, fix or feature):

1. Add/extend a `ChangeLog.md` entry for it (new `## [VX]` section for a themed batch of work like v15's four features; append a bullet to the current version's section for a single follow-up fix/feature, matching how the v15 entry absorbed later PRs).
2. Tag and release immediately — don't wait to batch multiple merges into one release:
   ```bash
   git tag -a v15.1 -m "V15.1: <short summary>"
   git push origin v15.1
   gh release create v15.1 --title "V15.1 — <short summary>" --notes-file notes.md
   ```
3. Version scheme: `vX.Y` — `Y` bumps for individual PRs (fixes, small features, one-off additions); `X` bumps only for the next big themed batch of work (the kind that gets its own multi-step plan, like v14's rewrite or v15's four bundled features). Start each new `X` at `.0` isn't used — the first release of a themed batch is just `vX` (e.g. `v15`), then follow-ups are `vX.1`, `vX.2`, etc.
4. Release notes: pull straight from the `ChangeLog.md` entry via `--notes-file` (cut the relevant section to a temp file first) — never write notes from scratch, so the changelog and the GitHub release never drift apart.

---

## Service Management (on Pi)

```bash
sudo systemctl start bus_display      # start
sudo systemctl stop bus_display       # stop
sudo systemctl restart bus_display    # restart
sudo systemctl status bus_display     # status + recent logs
journalctl -u bus_display -n 50       # last 50 log lines
journalctl -u bus_display -f          # follow live logs
```

Same commands apply to `web_config` (the web config panel service). Both service files live at `/etc/systemd/system/`. After editing a service file on the Pi, run `sudo systemctl daemon-reload`.

---

## Pi Dependencies (apt, not pip)

```bash
sudo apt-get install python3-pigpio pigpiod
sudo systemctl enable pigpiod
sudo systemctl start pigpiod
```

Python packages (pip, PEP 668 requires `--break-system-packages` on Bookworm+):
```bash
pip3 install -r requirements.txt --break-system-packages
```

---

## Where the Code Actually Lives

`app/main.py` is thin orchestration only (~250 lines) — the scheduler loop, boot sequence, cleanup/signal handling. Everything else is in focused sibling modules; see the Directory Structure above for what's where, or `architecture.md` §3 for the full module-by-module breakdown with responsibilities.

Local, hardware-free testing: `python3 tools/preview_render.py --screen <combined|debug|daytime|sleep|boot>` renders any of the local screens to a PNG (can't preview `ha_screen`, which needs a live HA fetch).

---

## Known Issues / Notes
- The `lib/waveshare_epd/` directory contains drivers for all Waveshare models. Only `epd7in5b_V2.py` is used. The others are kept for reference.
- `.so` compiled binary files (ARM) are gitignored — they only work on the Pi and are installed via apt.
- The web config panel (`web_config.py`) runs on port 5000, deployed as its own systemd unit: `sudo cp systemd/web_config.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now web_config`.
- `web_config.py` refuses to start unless `WEB_CONFIG_SECRET_KEY` and `WEB_CONFIG_PASSWORD_HASH` are set to real (non-placeholder) values in `.env` — see `.env.example` for the generation commands.
- The web UI's "Restart Service" button (`/api/restart`) needs a one-time passwordless-sudo entry on the Pi: `sudo cp systemd/bus_display_restart.sudoers.example /etc/sudoers.d/bus_display_restart && sudo chmod 440 /etc/sudoers.d/bus_display_restart && sudo visudo -c`. `/api/restart` uses `systemctl restart --no-block` (returns as soon as the restart is queued, not once bus_display is fully back up — sudoers matches the command line exactly, so a deployment set up before this line was added needs to re-run the copy step to pick up `--no-block`).
- Secrets-at-rest: `app/.encryption_key` (gitignored, auto-generated on first run) encrypts password-type `.env` values saved through the web UI. Back this file up — losing it makes previously-encrypted secrets unrecoverable and they'd need to be re-entered.
- `.env` files don't support inline `#` comments after a value (e.g. `FORCE_SCREEN=# bus_train_screen` sets the literal string `"# bus_train_screen"`, not "unset"). Use `FORCE_SCREEN=` or comment out the whole line.
- `tests/` is harmless to leave deployed on the Pi (no runtime imports, no extra dependencies), but can optionally be excluded from the checked-out working tree via `git sparse-checkout` — see `How-to.md` step 2. A plain `rm -rf tests/` won't stick across a future `git pull`.
- See `todo.md` for everything planned but not yet built (`work_day`/`off_day` distinction, a calendar fallback for non-HA users, a pluggable screen architecture, etc.).
