"""GPSD Reliable integration."""
from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .client import GPSDClient
from .const import DOMAIN, PUBLISH_INTERVAL

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR, Platform.DEVICE_TRACKER]


class GPSDCoordinator(DataUpdateCoordinator):
    """Publish a coherent snapshot at a bounded rate."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass, _LOGGER, name=DOMAIN, config_entry=entry,
            update_interval=timedelta(seconds=PUBLISH_INTERVAL),
        )
        self.client = GPSDClient(entry.data[CONF_HOST], entry.data[CONF_PORT])

    async def _async_update_data(self):
        return self.client.snapshot()


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = GPSDCoordinator(hass, entry)
    entry.runtime_data = coordinator
    coordinator.client.start()
    try:
        await coordinator.async_config_entry_first_refresh()
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except BaseException:
        await coordinator.client.stop()
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.client.stop()
    return True
