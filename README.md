# GPSD Reliable

A local Home Assistant custom integration for an existing GPSD server. Designed for mobile installations and other single-receiver systems. This is an independent integration, not an override of the built-in GPSD integration.

**0.1.0 — initial candidate.** Targets Home Assistant Core 2026.12+. Protocol regression tests passed locally; full Home Assistant runtime and vehicle validation have not yet been performed.

## Why this exists

Home Assistant Core 2026.12.3 pins gps3 0.33.3. In that exact library, a fresh buffered reader is created on each socket read, potentially discarding additional JSON lines already received. Partial SKY reports also overwrite fields absent from the current message. Synthetic regression tests reproduced both behaviors.

GPSD Reliable uses one persistent asyncio reader, no third-party Python requirements and no new add-ons or services. Position and satellite messages are cached independently. It uses GPS receiver time, monotonic receipt times and explicit fix status to prevent stale positions being presented as current.

## Install via Marketplace (formerly HACS)

Prerequisites: Home Assistant 2026.12 or newer, a running GPSD server with one named receiver and a reachable TCP port (default 2947).

1. In Home Assistant, open Marketplace, locate its custom repositories option, and add `https://github.com/mtbboyz81/ha-gpsd-reliable` as an **Integration**. (Older installations call this HACS; this release targets the newer HA API.)
2. Download GPSD Reliable. Confirm files exist under `/config/custom_components/gpsd_reliable/`.
3. Create a current Home Assistant backup and confirm recovery access. Restart Home Assistant Core at a safe, parked time after approving the restart.
4. Settings → Devices & services → Add integration → **GPSD Reliable**.
5. Enter a receiver name (default GPSD Reliable), the same GPSD host used by your existing integration (often `127.0.0.1` on HAOS), and port 2947. The setup checks the server speaks GPSD; a fix is not required during setup.

Do not expose the unauthenticated GPSD port to the public internet. Leave your receiver, GPSD app and serial configuration unchanged.

### Manual install

Copy the directory `custom_components/gpsd_reliable` into your HA configuration directory's `custom_components`. Follow steps 3–5 above. Do not overwrite the built-in integration or edit its managed Python dependencies.

## Entities

The receiver name is used to derive initial entity IDs. All measurements are enabled by default; disable any unused diagnostic sensors to reduce Recorder activity. Registry IDs are independent of the built-in GPSD integration. Numeric measurements use native SI units and HA performs preferred-unit conversion.

| Entity suffix | Description |
| --- | --- |
| mode | no_fix, 2d_fix or 3d_fix; unavailable when there is no timely report |
| latitude, longitude | Decimal degrees; coherent position from same receiver and epoch |
| time | Actual receiver UTC fix timestamp |
| elevation | Mean sea-level altitude (altMSL, with legacy alt fallback) in meters; 3D only |
| speed, climb | m/s, including valid zero; climb 3D only |
| course_over_ground | Degrees true; may be unavailable when stationary |
| horizontal_accuracy_estimate | GPSD eph, or vector magnitude of epx/epy, in meters; an estimate, not a guaranteed error bound |
| total_satellites, used_satellites | GPSD explicit counts, or derived from full satellite array |
| hdop | Horizontal geometry dilution, dimensionless |
| location (device_tracker) | Optional native map/zone tracker; enable in entity settings. Requires a valid fix and a reported or derived accuracy estimate. |

## Freshness and behavior

- Stream reads continuously, with HA entities refreshed every 5 seconds (not a navigation display or speedometer).
- Coordinates require a valid 2D/3D fix, a complete coordinate pair, a receiver timestamp no older than 15 s and no more than 5 s in the future, and receipt within 15 s. Late/repeated fix timestamps cannot renew stale data. Explicit no-fix immediately clears the internal location; published state follows on the next update (up to 5 s).
- TPV fragments with the same timestamp are merged. New epochs clear old fields. Untimed fragments cannot establish a fresh fix.
- SKY fields expire individually after 30 s; partial reports do not refresh absent fields. Missing data stays unavailable, not zero.
- Disconnect clears the cache; the client retries every 5 s after connection failure or 15 s read timeout. No previous position is restored at startup.
- One receiver per endpoint: uses first named TPV/SKY device after connection and ignores other device names to avoid mixing fixes. Do not use a multi-receiver server without separate GPSD endpoints. Reports without a device identifier are ignored. Device identity selection is reset on reconnect.
- No control services or automation authority. Do not use GPS as sole evidence of engine running or as safety-critical input.

## Migration and acceptance

Run the new integration alongside native GPSD until validated. The GPSD server can support both clients. The integrations have distinct domains, unique IDs and entity IDs; no registry or history migration is performed automatically.

1. Verify latitude, longitude, time, mode, speed, elevation and satellite counts simultaneously for at least 15 minutes parked. Confirm speed near zero and receiver time advancing.
2. Enable the native tracker only if desired. If you already have a template tracker (e.g. for a vehicle), keep it and test new sensor references rather than creating a duplicate. Update its latitude/longitude, mode and time sources and any location context templates only after validating the new feed. Preserve the existing public tracker ID and other consumption contracts where possible. Inspect automations, weather follow-entity settings and dashboard references.
3. While parked and with approval, restart the GPSD app to test unavailable behavior and recovery. Then confirm Core restart recovery. On a drive, observe zone changes and speed/route behavior without interacting with the UI while driving. Validate no-fix and loss of signal in a safe, stationary test. Keep automation actions advisory during commissioning.
4. Disable the native GPSD integration only after acceptance and reference reconciliation; do not delete it prematurely. Keep historical entities/history intact.

Rollback: revert consumers to native GPSD, re-enable that integration, disable GPSD Reliable, then remove it from Marketplace and restart Core at the next approved safe opportunity. Restore the pre-install backup only if needed. No GPSD server/config changes required.

## Development and release

Repository layout is standard Marketplace/HACS format. Create a GitHub repository named `ha-gpsd-reliable` under the intended owner (manifest URLs/codeowner currently assume `mtbboyz81`); if using another name/owner, update manifest documentation, issue tracker, codeowners and this README before release. Upload the extracted repository files to its root, including hidden `.github` and `.gitignore`; do not upload only the ZIP. The ZIP contains all source, tests and metadata.

Run:
```sh
python -m unittest discover -s tests -v
python -m compileall -q custom_components
```

CI includes protocol regression tests (Python 3.14), HACS category validation and Hassfest. Brand validation is ignored for an unlisted custom repository. These workflows have not yet run on GitHub. Once validated, create GitHub release `v0.1.0` on the uploaded commit (a normal release, not a source ZIP asset). Marketplace can use a custom repository without default-catalog listing; public visibility may be required for discovery/download under your Marketplace configuration. Review repository visibility before publishing. All test data is synthetic; no actual locations or private endpoints are included.

Sources: [GPSD JSON protocol](https://gpsd.io/gpsd_json.html), [GPSD integration in HA Core 2026.12.3](https://github.com/home-assistant/core/tree/2026.12.3/homeassistant/components/gpsd), [gps3 0.33.3](https://pypi.org/project/gps3/0.33.3/). Implementation is independent and does not vendor the gps3 code.
