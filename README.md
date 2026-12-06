# Flexit Bodø Supreme — Home Assistant Integration

<img src="icon.png" width="96" align="right" alt="Flexit Bodø Supreme integration icon">

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A [Home Assistant](https://www.home-assistant.io/) custom integration for the **Flexit Bodø Supreme** bathroom extractor fan, reverse-engineered from real packet captures of the official "Flexit Fans" app — there is no official or documented API for this device.

It talks directly to the fan over your LAN (local UDP, port 4000) — nothing goes through Flexit's servers.

## Why this exists

The Bodø Supreme has no official Home Assistant integration. This integration was built by capturing and reverse-engineering the local UDP protocol the "Flexit Fans" app uses to talk to the fan — every field and command has been verified either against the app's own displayed sensor values, or by round-tripping a command and observing the fan's state change accordingly.

## Features

- **Sensors**: temperature, humidity, air quality (relative index), fan speed, boost time remaining
- **Switches**: Boost, 24-hour mode, humidity sensor, air quality sensor, scheduled silent mode, interval ventilation, motion sensor, light sensor, allow cloud (turn off to keep the fan off Flexit's servers)
- **Quiet bath**: turns humidity control off and stops a running boost for a set time (default 120 min), then restores the previous mode. There is a switch, a duration number, and the action `flexit_bodo_supreme.start_quiet_bath` (optional `minutes`) for automations. The end time is stored, so a restart of Home Assistant still restores it.
- **Humidity control**: off / auto / manual threshold, threshold 40–80 % (manual mode only), airflow when humidity triggers (60 / 90 / 115 m³/h; 60 is the quiet one), run-on time, excess-humidity sensor
- **Air quality and temperature control**: mode, threshold and airflow
- **Airflow** for motion/light, 24-hour mode and interval ventilation; silent mode start and end time
- Options flow for the polling interval (30–600 s, default 90 s) and a reconfigure flow to change IP, port or PIN
- Settings the fan does not support (it answers `FD`) are skipped, so no dead entities. Some units have no temperature control, for example.
- Device is placed in the "Bad" (bathroom) area by default when first added

## Installation

### HACS (recommended)

1. HACS → the three-dot menu (top right) → **Custom repositories**
2. Add this repository URL, category **Integration**
3. Search for "Flexit Bodø Supreme" in HACS and install it
4. Restart Home Assistant

### Manual

1. Copy `custom_components/flexit_bodo_supreme` into your Home Assistant `custom_components` folder
2. Restart Home Assistant

## Configuration

Settings → Devices & Services → Add Integration → search for **Flexit Bodø Supreme**.

You'll need:
- **Name**: what to call this fan in Home Assistant
- **IP address**: the fan's local IP (easiest if you set a static/reserved IP for it in your router)
- **Port**: default `4000`
- **Device ID**: 16 characters, same as used in the Flexit Fans app
- **PIN**: 4 digits, same as used in the Flexit Fans app

The integration polls the fan for real during setup to verify the device ID/PIN before creating the entry.

## Entities

The original entities keep their unique ids, so updating from 0.1.0 keeps history and automations. Main ones:

| Entity | Type | Parameter | Notes |
|---|---|---|---|
| Temperature / Humidity / Air quality / Speed | Sensor | 0x0021 / 0x0025 / 0x0320 / 0x004B | Air quality is a relative index |
| Boost, 24-hour mode | Switch | 0x0006, 0x030D | |
| Quiet bath | Switch | (0x000F, 0x0006) | Timed, handled in Home Assistant |
| Humidity control | Select | 0x000F | off / auto / manual |
| Humidity threshold | Number | 0x0019 | 40–80 %, used in manual mode |
| Airflow on humidity | Select | 0x031A | 60 / 90 / 115 m³/h |
| High humidity | Binary sensor | 0x0304 | Fan is running because of humidity |
| Run-on time | Number | 0x0066 | 0–60 min |

See `protocol.py` for every parameter.

## Technical background

The fan is controlled locally over UDP on port 4000 — no cloud involved. This was reverse engineered from real packet captures of the official "Flexit Fans" app talking to a real Bodø Supreme unit.

Packet framing:

```
fdfd 02 10 <16-byte ASCII device ID> <1-byte PIN length> <ASCII PIN> <payload> <2-byte checksum, little-endian>
```

Checksum: `(sum(all bytes from 'fdfd' through the end of payload) - 506) mod 65536` — verified against 20+ real captured packets (both directions, many shapes), no exceptions found.

The status response is a fixed 53-byte payload (after the checksum is stripped) starting with `0x06`, decoded into temperature, humidity, air quality, speed, boost state, 24h-mode state, and a countdown value. Commands (boost on/off, 24h mode on/off) are short fixed byte sequences sent the same way, with the fan replying with an ack rather than a fresh status packet.

The integration polls every 90 seconds by default — the Homey community found that polling this fan faster than ~30s makes the air quality reading drift/misbehave, so 90s was picked as a safe default.

None of this is a secret extracted from Flexit's servers — it's all observed from the local network traffic between the official app and the fan on your own LAN. This integration doesn't bypass any authentication; it talks to the fan with the device ID and PIN you provide, the same way the app does.

The protocol turns out to be the Blauberg "Smart House" UDP protocol: the Bodø Supreme uses the same controller as the Blauberg O2 Supreme (also sold as Duka S8 Wi-Fi and Vents Arc Smart). Blauberg documents it and the full parameter table in the O2 Supreme manual. The checksum above is the same as Blauberg's (16-bit sum from the `02` type byte). The payload is a function byte (`01` read, `03` write and reply, `06` reply) followed by parameter numbers and values, with `FF` switching the parameter page, `FE` marking a multi-byte value and `FD` marking an unsupported parameter. `protocol.py` encodes and decodes that generally, so new fields need only a parameter number.

## Known limitations

- Parameters beyond those confirmed on real Bodø Supreme units are taken from the Blauberg O2 Supreme table.
- No cloud/away-from-home support — this is local-network-only, same as the protocol it's built on.

## Development

```
pip install pytest-homeassistant-custom-component
pytest
```

The tests run the protocol and the whole integration in Home Assistant against a simulated fan on localhost UDP.

Version 0.2.0 (quiet bath, humidity control and the extra settings) was written with Claude (Anthropic's AI) and tested against real fans by @ludoergosum.

## Disclaimer

Not affiliated with or endorsed by Flexit. Provided as-is; use at your own risk. This integration was built by observing the official app's own local network traffic — no data leaves your LAN except to the fan itself.

## Contributing

Issues and PRs welcome — especially for decoding more of the status payload.

## License

MIT — see [LICENSE](LICENSE).
