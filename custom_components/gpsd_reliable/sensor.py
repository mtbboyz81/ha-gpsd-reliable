"""GPSD measurements, with explicit unavailable state for missing/stale data."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.const import UnitOfLength, UnitOfSpeed, DEGREE, EntityCategory

from .entity import GPSDEntity


def desc(key, name, **kwargs):
    return SensorEntityDescription(key=key, name=name, **kwargs)


SENSORS = (
    desc("mode", "Mode", device_class=SensorDeviceClass.ENUM, options=["no_fix", "2d_fix", "3d_fix"]),
    desc("latitude", "Latitude"),
    desc("longitude", "Longitude"),
    desc("elevation", "Elevation", device_class=SensorDeviceClass.DISTANCE, native_unit_of_measurement=UnitOfLength.METERS),
    desc("time", "Time", device_class=SensorDeviceClass.TIMESTAMP),
    desc("speed", "Speed", device_class=SensorDeviceClass.SPEED, native_unit_of_measurement=UnitOfSpeed.METERS_PER_SECOND),
    desc("climb", "Climb", device_class=SensorDeviceClass.SPEED, native_unit_of_measurement=UnitOfSpeed.METERS_PER_SECOND),
    desc("heading", "Course over ground", native_unit_of_measurement=DEGREE),
    desc("accuracy", "Horizontal accuracy estimate", device_class=SensorDeviceClass.DISTANCE, native_unit_of_measurement=UnitOfLength.METERS, entity_category=EntityCategory.DIAGNOSTIC),
    desc("total_satellites", "Total satellites", native_unit_of_measurement="satellites", entity_category=EntityCategory.DIAGNOSTIC),
    desc("used_satellites", "Used satellites", native_unit_of_measurement="satellites", entity_category=EntityCategory.DIAGNOSTIC),
    desc("hdop", "HDOP", entity_category=EntityCategory.DIAGNOSTIC),
)


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(GPSDSensor(entry.runtime_data, entry, description) for description in SENSORS)


class GPSDSensor(GPSDEntity, SensorEntity):
    def __init__(self, coordinator, entry, description):
        super().__init__(coordinator, entry, description.key)
        self.entity_description = description

    @property
    def available(self):
        return super().available and self.entity_description.key in self.coordinator.data

    @property
    def native_value(self):
        return self.coordinator.data.get(self.entity_description.key)
