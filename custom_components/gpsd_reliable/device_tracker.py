"""Optional native GPS device tracker (unavailable without fix and accuracy)."""
import math
from homeassistant.components.device_tracker import SourceType, TrackerEntity

from .entity import GPSDEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([GPSDTracker(entry.runtime_data, entry, "tracker")])


class GPSDTracker(GPSDEntity, TrackerEntity):
    _attr_name = "Location"
    _attr_source_type = SourceType.GPS
    _attr_entity_registry_enabled_default = False

    @property
    def available(self):
        return super().available and all(
            key in self.coordinator.data for key in ("latitude", "longitude", "accuracy")
        )

    @property
    def latitude(self):
        return self.coordinator.data.get("latitude") if self.available else None

    @property
    def longitude(self):
        return self.coordinator.data.get("longitude") if self.available else None

    @property
    def location_accuracy(self):
        return math.ceil(self.coordinator.data.get("accuracy", 0))
