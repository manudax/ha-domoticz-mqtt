"""Intégration Domoticz MQTT : remplace Domoticz par Home Assistant via les topics domoticz/in et domoticz/out."""
from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.components import mqtt
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryNotReady, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import CONF_PENDING_IMPORT, DOMAIN, PLATFORMS, SERVICE_SEND_COMMAND, VERSION
from .hub import DomoticzHub
from .importer import ImportSpec

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type DomoticzConfigEntry = ConfigEntry[DomoticzHub]

SEND_COMMAND_SCHEMA = vol.Schema(
    {
        vol.Required("idx"): vol.All(vol.Coerce(int), vol.Range(min=1)),
        vol.Optional("nvalue", default=0): vol.Coerce(int),
        vol.Optional("svalue1"): cv.string,
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Enregistre le service d'envoi de trame brute sur domoticz/out."""

    async def _handle_send_command(call: ServiceCall) -> None:
        entries = [
            entry
            for entry in hass.config_entries.async_entries(DOMAIN)
            if entry.state is ConfigEntryState.LOADED
        ]
        if not entries:
            raise ServiceValidationError("L'intégration Domoticz MQTT n'est pas chargée")
        payload = {"idx": call.data["idx"], "nvalue": call.data["nvalue"]}
        if "svalue1" in call.data:
            payload["svalue1"] = call.data["svalue1"]
        await entries[0].runtime_data.async_publish(payload)

    hass.services.async_register(
        DOMAIN, SERVICE_SEND_COMMAND, _handle_send_command, schema=SEND_COMMAND_SCHEMA
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: DomoticzConfigEntry) -> bool:
    """Initialise l'intégration : registre, plateformes, puis abonnement MQTT."""
    if not await mqtt.async_wait_for_mqtt_client(hass):
        raise ConfigEntryNotReady("L'intégration MQTT n'est pas disponible")

    hub = DomoticzHub(hass, entry)
    await hub.async_load()
    entry.runtime_data = hub

    # Import préparé par l'assistant d'installation : appliqué avant les plateformes et avant
    # l'abonnement MQTT, donc avant toute trame. Les entités naissent avec nom, unité et classes
    # complets (aucune entité « brute » ne peut exister, donc aucune réparation d'unité).
    pending = entry.data.get(CONF_PENDING_IMPORT)
    if pending:
        await hub.async_import_specs([ImportSpec(**item) for item in pending], overwrite=False)
        hass.config_entries.async_update_entry(
            entry, data={k: v for k, v in entry.data.items() if k != CONF_PENDING_IMPORT}
        )

    # Les plateformes sont chargées avant l'abonnement pour ne perdre aucune découverte
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await hub.async_subscribe()
    _LOGGER.info("Domoticz MQTT %s démarré (%d entités)", VERSION, len(hub.entities))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DomoticzConfigEntry) -> bool:
    """Décharge l'intégration."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_stop()
    return unload_ok
