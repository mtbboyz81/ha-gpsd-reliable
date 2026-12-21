"""Dependency-free GPSD JSON stream client. No Home Assistant imports."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import logging
import math
import time
from typing import Any

from .const import FIX_MAX_AGE, SAT_MAX_AGE, READ_TIMEOUT, RECONNECT_DELAY

_LOGGER = logging.getLogger(__name__)
WATCH = b'?WATCH={"enable":true,"json":true};\n'
MAX_LINE = 256 * 1024
FIX_FIELDS = ("lat", "lon", "altMSL", "alt", "speed", "climb", "track", "eph", "epx", "epy")


def number(value: Any) -> float | None:
    """Accept finite JSON numbers only."""
    if type(value) not in (int, float):
        return None
    try:
        return float(value) if math.isfinite(value) else None
    except OverflowError:
        return None


def timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result.astimezone(timezone.utc) if result.tzinfo else None
    except (ValueError, OverflowError):
        return None


class ReportCache:
    """Keep fix and sky reports separate, never manufacture a fresh fix."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.device: str | None = None
        self.mode: int | None = None
        self.mode_received: float | None = None
        self.fix_time: datetime | None = None
        self.fix_received: float | None = None
        self.fix: dict[str, float] = {}
        self.sky: dict[str, tuple[float, float]] = {}

    def ingest(self, report: dict[str, Any], received: float) -> None:
        kind = report.get("class")
        if kind not in ("TPV", "SKY"):
            return
        device = report.get("device")
        if not isinstance(device, str) or not device:
            return  # avoid mixing unnamed receivers
        if self.device is None:
            self.device = device
        if device != self.device:
            return  # one receiver per entry
        if kind == "SKY":
            for key in ("nSat", "uSat", "hdop"):
                val = number(report.get(key))
                if val is not None and val >= 0 and (key == "hdop" or val.is_integer()):
                    self.sky[key] = (val, received)
            sats = report.get("satellites")
            if isinstance(sats, list) and all(isinstance(s, dict) for s in sats):
                if "nSat" not in report:
                    self.sky["nSat"] = (len(sats), received)
                if "uSat" not in report and all(type(s.get("used")) is bool for s in sats):
                    self.sky["uSat"] = (sum(s["used"] for s in sats), received)
            return

        mode = report.get("mode")
        if type(mode) is not int or mode not in (0, 1, 2, 3):
            return
        self.mode = mode
        self.mode_received = received
        if mode < 2:
            self.fix.clear()
            self.fix_time = self.fix_received = None
            return
        epoch = timestamp(report.get("time"))
        if epoch is None:
            return  # cannot establish freshness of an untimed position
        if self.fix_time is not None and epoch < self.fix_time:
            return  # do not regress to an older report
        if epoch != self.fix_time:
            self.fix.clear()
            self.fix_time, self.fix_received = epoch, received
        for key in FIX_FIELDS:
            if key not in report:
                continue
            val = number(report[key])
            valid = val is not None
            if valid and key == "lat":
                valid = -90 <= val <= 90
            if valid and key == "lon":
                valid = -180 <= val <= 180
            if valid and key in ("speed", "eph", "epx", "epy"):
                valid = val >= 0
            if valid and key == "track":
                valid = 0 <= val < 360
            if valid:
                self.fix[key] = val
            else:
                self.fix.pop(key, None)
        if mode == 2:
            for key in ("altMSL", "alt", "climb"):
                self.fix.pop(key, None)

    def snapshot(self, now: float, utc: datetime) -> dict[str, Any]:
        data: dict[str, Any] = {}
        if self.mode_received is not None and 0 <= now - self.mode_received <= FIX_MAX_AGE:
            data["mode"] = {0: "no_fix", 1: "no_fix", 2: "2d_fix", 3: "3d_fix"}[self.mode]
        if (self.mode in (2, 3) and self.fix_time is not None
            and self.fix_received is not None
            and 0 <= now - self.fix_received <= FIX_MAX_AGE
            and -5 <= (utc - self.fix_time).total_seconds() <= FIX_MAX_AGE
            and "lat" in self.fix and "lon" in self.fix):
            data.update(latitude=self.fix["lat"], longitude=self.fix["lon"], time=self.fix_time)
            for source, target in (("speed", "speed"), ("climb", "climb"), ("track", "heading"), ("eph", "accuracy")):
                if source in self.fix:
                    data[target] = self.fix[source]
            if "accuracy" not in data and "epx" in self.fix and "epy" in self.fix:
                data["accuracy"] = math.hypot(self.fix["epx"], self.fix["epy"])
            if self.mode == 3:
                altitude = self.fix.get("altMSL", self.fix.get("alt"))
                if altitude is not None:
                    data["elevation"] = altitude
        elif data.get("mode") in ("2d_fix", "3d_fix"):
            data.pop("mode")  # do not advertise a valid fix without timely coordinates
        for source, target in (("nSat", "total_satellites"), ("uSat", "used_satellites"), ("hdop", "hdop")):
            if source in self.sky:
                value, received = self.sky[source]
                if 0 <= now - received <= SAT_MAX_AGE:
                    data[target] = int(value) if source != "hdop" else value
        return data


class GPSDClient:
    """One asyncio stream; reconnects automatically and invalidates on disconnect."""

    def __init__(self, host: str, port: int, reconnect_delay: float = RECONNECT_DELAY) -> None:
        self.host, self.port = host, port
        self.reconnect_delay = reconnect_delay
        self.cache = ReportCache()
        self.connected = False
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self.run(), name="gpsd_reliable_reader")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            finally:
                self._task = None
        self.connected = False
        self.cache.reset()

    def snapshot(self) -> dict[str, Any]:
        return self.cache.snapshot(time.monotonic(), datetime.now(timezone.utc)) if self.connected else {}

    async def run(self) -> None:
        while True:
            writer = None
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(self.host, self.port, limit=MAX_LINE), READ_TIMEOUT
                )
                writer.write(WATCH)
                await asyncio.wait_for(writer.drain(), READ_TIMEOUT)
                self.connected = True
                while True:
                    line = await asyncio.wait_for(reader.readline(), READ_TIMEOUT)
                    if not line:
                        raise ConnectionError("GPSD closed the connection")
                    try:
                        report = json.loads(line)
                    except (ValueError, UnicodeError):
                        continue
                    if isinstance(report, dict):
                        self.cache.ingest(report, time.monotonic())
            except (OSError, TimeoutError, ValueError) as err:
                _LOGGER.debug("GPSD stream interrupted (%s); retrying", type(err).__name__)
            finally:
                self.connected = False
                self.cache.reset()
                if writer is not None:
                    writer.close()
                    try:
                        await asyncio.wait_for(writer.wait_closed(), 2)
                    except (OSError, TimeoutError):
                        pass
            await asyncio.sleep(self.reconnect_delay)
