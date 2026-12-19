"""Plateforme switch : interrupteur commandé via domoticz/out."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity

from .binary_sensor import value_to_bool
from .const import TYPE_SWITCH
from .entity import DomoticzEntity, setup_platform_entities


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Initialise la plateforme switch."""
    setup_platform_entities(hass, entry, async_add_entities, TYPE_SWITCH, DomoticzSwitch)


class DomoticzSwitch(DomoticzEntity, SwitchEntity):
    """Interrupteur : état lu sur domoticz/in, commande publiée sur domoticz/out."""

    _domain = "switch"

    @property
    def is_on(self) -> bool | None:
        return value_to_bool(self._value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._hub.async_command_switch(self._key, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._hub.async_command_switch(self._key, False)
