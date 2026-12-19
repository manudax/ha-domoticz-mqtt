"""Plateforme binary_sensor : état 0/1 (nvalue ou switchlight On/Off)."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .const import TYPE_BINARY_SENSOR
from .entity import DomoticzEntity, setup_platform_entities


def value_to_bool(value) -> bool | None:
    """Convertit la valeur stockée en booléen (None si inconnue)."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in ("1", "on", "true")


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Initialise la plateforme binary_sensor."""
    setup_platform_entities(
        hass, entry, async_add_entities, TYPE_BINARY_SENSOR, DomoticzBinarySensor
    )


class DomoticzBinarySensor(DomoticzEntity, BinarySensorEntity):
    """Capteur binaire Domoticz."""

    _domain = "binary_sensor"

    def __init__(self, hub, key) -> None:
        super().__init__(hub, key)
        # un enregistrement à chaque trame, même identique (utile aux automatisations)
        self._attr_force_update = bool(hub.entities[key].get("force_update", True))
        try:
            self._attr_device_class = (
                BinarySensorDeviceClass(hub.entities[key]["device_class"])
                if hub.entities[key].get("device_class")
                else None
            )
        except ValueError:
            self._attr_device_class = None  # classe inconnue pour un binary_sensor : ignorée

    @property
    def is_on(self) -> bool | None:
        return value_to_bool(self._value)
