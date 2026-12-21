"""Regression tests with synthetic data only, including a real TCP stream."""
from datetime import datetime, timedelta, timezone
import asyncio
import importlib
import json
from pathlib import Path
import sys
import types
import unittest

# Load the pure protocol modules without importing the HA platform wrapper.
package = types.ModuleType("gpsd_reliable")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/gpsd_reliable")]
sys.modules["gpsd_reliable"] = package
client = importlib.import_module("gpsd_reliable.client")
ReportCache, GPSDClient = client.ReportCache, client.GPSDClient
UTC = datetime(2026, 1, 1, tzinfo=timezone.utc)


def tpv(utc=UTC, **overrides):
    return {"class": "TPV", "device": "test", "mode": 3, "time": utc.isoformat(),
            "lat": 45.0, "lon": -110.0, "altMSL": 800, "speed": 0, "eph": 4, **overrides}


def sky(**overrides):
    return {"class": "SKY", "device": "test", "nSat": 15, "uSat": 12, "hdop": 0.9, **overrides}


class CacheTests(unittest.TestCase):
    def test_message_orders(self):
        for reports in ((tpv(), sky()), (sky(), tpv())):
            cache = ReportCache()
            for report in reports:
                cache.ingest(report, 1)
            snap = cache.snapshot(2, UTC)
            self.assertEqual(snap["latitude"], 45)
            self.assertEqual(snap["used_satellites"], 12)
            self.assertEqual(snap["speed"], 0)

    def test_partial_sky_is_not_destructive(self):
        cache = ReportCache()
        cache.ingest(sky(), 1)
        cache.ingest({"class": "SKY", "device": "test", "hdop": 1.1}, 2)
        snap = cache.snapshot(3, UTC)
        self.assertEqual(snap["total_satellites"], 15)
        self.assertEqual(snap["hdop"], 1.1)

    def test_partial_sky_does_not_refresh_old_counts(self):
        cache = ReportCache()
        cache.ingest(sky(), 1)
        cache.ingest({"class": "SKY", "device": "test", "hdop": 1.1}, 31)
        snap = cache.snapshot(32, UTC)
        self.assertNotIn("total_satellites", snap)
        self.assertEqual(snap["hdop"], 1.1)

    def test_nofix_clears_coordinates(self):
        cache = ReportCache()
        cache.ingest(tpv(), 1)
        cache.ingest(sky(), 1)
        cache.ingest({"class": "TPV", "device": "test", "mode": 1}, 2)
        snap = cache.snapshot(2, UTC)
        self.assertNotIn("latitude", snap)
        self.assertEqual(snap["mode"], "no_fix")
        self.assertEqual(snap["used_satellites"], 12)

    def test_old_and_future_times(self):
        for t in (UTC - timedelta(seconds=20), UTC + timedelta(seconds=6)):
            cache = ReportCache()
            cache.ingest(tpv(t), 1)
            self.assertNotIn("latitude", cache.snapshot(2, UTC))

    def test_repeated_old_fix_does_not_refresh(self):
        cache = ReportCache()
        cache.ingest(tpv(), 1)
        cache.ingest(tpv(), 20)
        self.assertNotIn("latitude", cache.snapshot(21, UTC))

    def test_merge_only_same_epoch(self):
        cache = ReportCache()
        report = tpv()
        report.pop("lon")
        cache.ingest(report, 1)
        cache.ingest({"class": "TPV", "device": "test", "mode": 3, "time": UTC.isoformat(), "lon": -110}, 2)
        self.assertEqual(cache.snapshot(2, UTC)["latitude"], 45)
        cache.ingest({"class": "TPV", "device": "test", "mode": 3, "time": (UTC + timedelta(seconds=1)).isoformat(), "lon": -111}, 3)
        self.assertNotIn("latitude", cache.snapshot(3, UTC))

    def test_2d_no_altitude(self):
        cache = ReportCache()
        cache.ingest(tpv(mode=2), 1)
        self.assertNotIn("elevation", cache.snapshot(2, UTC))

    def test_bad_coordinate(self):
        for v in (float("nan"), True, 91, "45"):
            cache = ReportCache()
            cache.ingest(tpv(lat=v), 1)
            self.assertNotIn("latitude", cache.snapshot(2, UTC))

    def test_no_device_mixing(self):
        cache = ReportCache()
        cache.ingest(tpv(), 1)
        cache.ingest(tpv(device="other", lat=0), 2)
        self.assertEqual(cache.snapshot(3, UTC)["latitude"], 45)

    def test_satellite_list_fallback(self):
        cache = ReportCache()
        cache.ingest({"class": "SKY", "device": "test", "satellites": [{"used": True}, {"used": False}]}, 1)
        snap = cache.snapshot(2, UTC)
        self.assertEqual((snap["total_satellites"], snap["used_satellites"]), (2, 1))


class TCPTests(unittest.IsolatedAsyncioTestCase):
    async def wait_for(self, predicate):
        async with asyncio.timeout(3):
            while not predicate():
                await asyncio.sleep(.01)

    async def test_multi_message_fragmentation_reconnect_and_stop(self):
        sessions = 0
        release_first = asyncio.Event()
        release_second = asyncio.Event()
        finished = asyncio.Event()

        async def handler(reader, writer):
            nonlocal sessions
            sessions += 1
            current = sessions
            try:
                await reader.readline()
                if current == 1:
                    now = datetime.now(timezone.utc)
                    packets = [sky(), tpv(now), {"class":"SKY","device":"test","hdop":1.2}]
                    raw = b"".join((json.dumps(p) + "\r\n").encode() for p in packets)
                    writer.write(raw[:17])
                    await writer.drain()
                    await asyncio.sleep(.02)
                    writer.write(raw[17:])
                    await writer.drain()
                    await release_first.wait()
                else:
                    writer.write((json.dumps(tpv(datetime.now(timezone.utc), lat=46)) + "\n").encode())
                    await writer.drain()
                    await release_second.wait()
            finally:
                writer.close()
                await writer.wait_closed()
                if current > 1:
                    finished.set()

        server = await asyncio.start_server(handler, "127.0.0.1", 0)
        gps = GPSDClient("127.0.0.1", server.sockets[0].getsockname()[1], reconnect_delay=.15)
        gps.start()
        try:
            await self.wait_for(lambda: gps.snapshot().get("latitude") == 45 and gps.snapshot().get("hdop") == 1.2)
            self.assertEqual(gps.snapshot()["used_satellites"], 12)
            release_first.set()
            await self.wait_for(lambda: not gps.connected)
            self.assertEqual(gps.snapshot(), {})
            await self.wait_for(lambda: gps.snapshot().get("latitude") == 46)
            self.assertNotIn("used_satellites", gps.snapshot())
        finally:
            release_first.set()
            release_second.set()
            await gps.stop()
            server.close()
            await server.wait_closed()
            if sessions > 1:
                await asyncio.wait_for(finished.wait(), 2)
        self.assertFalse(gps.connected)
        self.assertEqual(gps.snapshot(), {})


if __name__ == "__main__":
    unittest.main()
