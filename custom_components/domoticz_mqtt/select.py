"""Plateforme select : interrupteur sélecteur (niveaux nommés 0, 10, 20...) commandé via domoticz/out."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity

from .const import TYPE_SELECT
from .entity import DomoticzEntity, setup_platform_entities
from .parser import level_to_option, option_to_level


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Initialise la plateforme select."""
    setup_platform_entities(hass, entry, async_add_entities, TYPE_SELECT, DomoticzSelect)


class DomoticzSelect(DomoticzEntity, SelectEntity):
    """Sélecteur : niveau lu sur domoticz/in, commande {"idx":..,"nvalue":2,"svalue1":"20"} sur domoticz/out."""

    _domain = "select"

    def __init__(self, hub, key) -> None:
        super().__init__(hub, key)
        self._attr_options = list(hub.entities[key].get("levels") or [])

    @property
    def current_option(self) -> str | None:
        return level_to_option(self._attr_options, self._value)

    async def async_select_option(self, option: str) -> None:
        await self._hub.async_command_level(self._key, option_to_level(self._attr_options, option))
