# Changelog

## 0.1.0 — 2026-12-20 (candidate)
- Introduce independent GPSD streaming client and native sensors.
- Preserve message framing, cache SKY and TPV separately, expire stale values and reconnect.
- Publish receiver UTC timestamp, fix mode, coordinates, altitude, speed, climb, course, horizontal accuracy estimate, satellite counts and HDOP.
- Optional native GPS tracker, disabled by default to avoid duplicate tracking.
- Config flow, Marketplace metadata, CI and migration/rollback documentation.
- Twelve synthetic protocol tests passed on Python 3.12.16, including loopback TCP fragmentation and reconnect. Not installed on Home Assistant; CI and host acceptance pending.
