# Running headless

[← OpenCaster](../README.md) · [Documentation](README.md)

The wand link and spell assessment are separate packages, and each runs
without the GUI:

```bash
# Wand only (opencaster.wand, needs bleak)
python -m opencaster.wand scan                  # list nearby wands and boxes
python -m opencaster.wand monitor               # connect and print every event
python -m opencaster.wand record capture.csv    # raw IMU + pad state to CSV
python -m opencaster.wand effect success        # a built-in effect, or a #RRGGBB colour

# Spell assessment only (opencaster.casting, needs numpy + scipy)
python -m opencaster.casting list               # spell templates
python -m opencaster.casting evaluate           # score the matcher on labelled casts
python -m opencaster.casting replay capture.csv # replay a recorded capture through casting

# Everything together, in the terminal (every connected wand casts)
python -m opencaster [--target Lumos] [--duel | --clash | --club [N] [--random-order]] [--npc [LEVEL]]
```

`python -m opencaster` reads the same `settings.json` and
`wand_profiles.json` as the GUI, so passive mode and each wand's display
mode apply headless too.

`--address AA:BB:...` picks a wand for the wand commands; `replay --wand
ADDRESS` uses that wand's calibration.

## Docker

`docker-compose.yml` runs `python -m opencaster` with the
[control API](api.md) on port 8765.  It needs a Linux host with Bluetooth
(BlueZ), which the container reaches through D-Bus.

```bash
docker compose up -d
docker compose logs -f
curl http://127.0.0.1:8765/api/status
```

This uses the image GitHub Actions builds from `main`; add `--build` to build
your own.

- **Data:** settings, progress and wand profiles are kept in `data/`.  The
  first start creates `settings.json` there, with passive mode on.
- **API:** any device on your network can use it.  To require a token, set
  `token` under `api` in `data/settings.json` and run
  `docker compose restart`.  If you bring your own `settings.json`, set
  `host` there to `0.0.0.0`, or the API can't be reached.
- **Options** such as `--npc hard` go in `command: ["--npc", "hard"]`.
- **Ubuntu:** if scanning fails with an AppArmor error, uncomment
  `security_opt`.
