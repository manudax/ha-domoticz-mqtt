"""Entité de base et ajout dynamique des entités par plateforme."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.util import slugify

from .const import DOMAIN, signal_new, signal_update
from .parser import default_name

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .hub import DomoticzHub


def wanted_object_id(idx: int, sub: int) -> str:
    """Partie droite de l'entity_id : toujours basée sur l'IDX, ex. 'idx_12_1'."""
    return slugify(default_name(idx, sub))


class DomoticzEntity(Entity):
    """Entité liée à une clé 'idx_indice' du registre du hub."""

    _attr_should_poll = False
    _attr_has_entity_name = False  # le nom est celui défini par l'utilisateur (IDX_10_1 par défaut)
    _domain: str  # domaine HA de la plateforme, fixé par chaque sous-classe

    def __init__(self, hub: DomoticzHub, key: str) -> None:
        cfg = hub.entities[key]
        self._hub = hub
        self._key = key
        self._attr_unique_id = f"{hub.entry.entry_id}_{key}"
        self._attr_name = cfg["name"]
        # L'entity_id est proposé explicitement (ex. sensor.idx_12_1) : il ne dépend ni du nom
        # affiché ni du nom de l'appareil, et reste stable si l'entité est renommée.
        self.entity_id = f"{self._domain}.{wanted_object_id(cfg['idx'], cfg['sub'])}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{hub.entry.entry_id}_{cfg['idx']}")},
            name=hub.device_name(cfg["idx"]),
            manufacturer="Domoticz",
            model=hub.device_model(cfg["idx"]),
        )

    @property
    def _cfg(self) -> dict[str, Any]:
        return self._hub.entities.get(self._key, {})

    @property
    def _value(self) -> Any:
        return self._cfg.get("value")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        cfg = self._cfg
        attrs: dict[str, Any] = {"idx": cfg.get("idx"), "indice": cfg.get("sub")}
        if cfg.get("battery") is not None:
            attrs["batterie"] = cfg["battery"]
        if cfg.get("rssi") is not None:
            attrs["rssi"] = cfg["rssi"]
        if cfg.get("description"):
            attrs["description"] = cfg["description"]
        return attrs

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                signal_update(self._hub.entry.entry_id, self._key),
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()


@callback
def migrate_legacy_entity_ids(hass: HomeAssistant, hub: DomoticzHub, entity_type: str) -> None:
    """Renomme les anciens entity_id générés par HA (ex. sensor.domoticz_idx_12_idx_12_1).

    Seuls les identifiants issus de la génération automatique (nom d'appareil + nom
    d'entité) sont migrés vers sensor.idx_12_1 ; un identifiant choisi par l'utilisateur
    n'est jamais modifié, ni renommé si l'identifiant cible est déjà pris.
    """
    ent_reg = er.async_get(hass)
    for key in hub.keys_of_type(entity_type):
        cfg = hub.entities[key]
        entity_id = ent_reg.async_get_entity_id(entity_type, DOMAIN, f"{hub.entry.entry_id}_{key}")
        if entity_id is None:
            continue
        wanted = f"{entity_type}.{wanted_object_id(cfg['idx'], cfg['sub'])}"
        if entity_id == wanted:
            continue
        names = {default_name(cfg["idx"], cfg["sub"]), cfg["name"]}
        legacy = {
            slugify(f"{device_name} {name}")
            for device_name in (f"Domoticz IDX {cfg['idx']}", f"IDX {cfg['idx']}")
            for name in names
        }
        if entity_id.split(".", 1)[1] in legacy and ent_reg.async_get(wanted) is None:
            ent_reg.async_update_entity(entity_id, new_entity_id=wanted)


def setup_platform_entities(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    entity_type: str,
    entity_class: type[DomoticzEntity],
) -> None:
    """Ajoute les entités existantes d'un type, puis écoute les nouvelles découvertes."""
    hub: DomoticzHub = entry.runtime_data
    migrate_legacy_entity_ids(hass, hub, entity_type)
    async_add_entities(entity_class(hub, key) for key in hub.keys_of_type(entity_type))

    @callback
    def _async_add_new(key: str) -> None:
        if hub.entities.get(key, {}).get("type") == entity_type:
            async_add_entities([entity_class(hub, key)])

    entry.async_on_unload(
        async_dispatcher_connect(hass, signal_new(entry.entry_id), _async_add_new)
    )
