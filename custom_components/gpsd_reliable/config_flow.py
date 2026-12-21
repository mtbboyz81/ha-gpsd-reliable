"""Configure a single GPSD receiver."""
from __future__ import annotations
import asyncio
import json

import probatio

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_NAME

from .const import DOMAIN, DEFAULT_HOST, DEFAULT_PORT


async def probe(host: str, port: int) -> bool:
    """Require an actual GPSD VERSION response rather than just an open port."""
    writer = None
    try:
        async with asyncio.timeout(5):
            reader, writer = await asyncio.open_connection(host, port)
            writer.write(b"?VERSION;\n")
            await writer.drain()
            for _ in range(10):
                line = await reader.readline()
                if not line:
                    return False
                try:
                    report = json.loads(line)
                except ValueError:
                    continue
                if isinstance(report, dict) and report.get("class") == "VERSION":
                    return True
    except (OSError, TimeoutError, ValueError):
        return False
    finally:
        if writer:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), 1)
            except (OSError, TimeoutError):
                pass
    return False


class GPSDConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input[CONF_PORT]
            name = user_input[CONF_NAME].strip()
            if not host or not name:
                errors["base"] = "invalid_input"
            else:
                await self.async_set_unique_id(f"{host.lower()}:{port}")
                self._abort_if_unique_id_configured()
                if await probe(host, port):
                    return self.async_create_entry(title=name, data={
                        CONF_HOST: host, CONF_PORT: port, CONF_NAME: name
                    })
                errors["base"] = "cannot_connect"

        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema({
                probatio.Required(CONF_NAME, default="GPSD Reliable"): str,
                probatio.Required(CONF_HOST, default=DEFAULT_HOST): str,
                probatio.Required(CONF_PORT, default=DEFAULT_PORT): probatio.Port(),
            }),
            errors=errors,
        )
