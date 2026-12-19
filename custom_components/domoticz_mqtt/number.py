"""Plateforme number : niveau (0-100) commandé via domoticz/out."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode

from .const import TYPE_NUMBER
from .entity import DomoticzEntity, setup_platform_entities


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Initialise la plateforme number."""
    setup_platform_entities(hass, entry, async_add_entities, TYPE_NUMBER, DomoticzNumber)


class DomoticzNumber(DomoticzEntity, NumberEntity):
    """Niveau commandable (variateur, sélecteur : 0, 10, 20, ...)."""

    _domain = "number"

    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, hub, key) -> None:
        super().__init__(hub, key)
        self._attr_native_unit_of_measurement = hub.entities[key].get("unit")

    @property
    def native_value(self) -> float | None:
        value = self._value
        return float(value) if isinstance(value, (int, float)) else None

    async def async_set_native_value(self, value: float) -> None:
        await self._hub.async_command_level(self._key, int(round(value)))
