"""Cœur de l'intégration : abonnement MQTT, registre des entités, publication des commandes."""
from __future__ import annotations

import json
import logging
from typing import Any

from homeassistant.components import mqtt
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .const import (
    CONF_AUTO_DISCOVERY,
    CONF_TOPIC_IN,
    CONF_TOPIC_OUT,
    DOMAIN,
    SAVE_DELAY,
    STORAGE_VERSION,
    TYPE_BINARY_SENSOR,
    TYPE_SELECT,
    TYPE_SENSOR,
    signal_new,
    signal_update,
)
from .actions import ActionError, async_run_http_action
from .parser import (
    LEVEL_STEP,
    KIND_BINARY,
    KIND_SENSOR,
    ParsedValue,
    ParsedFrame,
    build_level_frame,
    build_switch_frame,
    default_name,
    make_key,
    parse_frame,
)

_LOGGER = logging.getLogger(__name__)


class DomoticzHub:
    """Registre des entités Domoticz et pont MQTT (domoticz/in -> HA, HA -> domoticz/out)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.topic_in: str = entry.data[CONF_TOPIC_IN]
        self.topic_out: str = entry.data[CONF_TOPIC_OUT]
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        # clé "idx_indice" -> configuration + dernière valeur de l'entité
        self.entities: dict[str, dict[str, Any]] = {}
        # IDX (texte) -> nom d'appareil issu d'un import Domoticz (sinon « IDX n »)
        self.device_names: dict[str, str] = {}
        self._unsubscribe = None

    # ------------------------------------------------------------------
    # Cycle de vie
    # ------------------------------------------------------------------
    async def async_load(self) -> None:
        """Recharge le registre des entités sauvegardé."""
        data = await self._store.async_load()
        if data:
            self.entities = data.get("entities", {})
            self.device_names = data.get("devices", {})

    async def async_subscribe(self) -> None:
        """S'abonne au topic domoticz/in (après le chargement des plateformes)."""
        self._unsubscribe = await mqtt.async_subscribe(
            self.hass, self.topic_in, self._async_message_received, 0
        )
        _LOGGER.debug("Abonné au topic %s", self.topic_in)

    async def async_stop(self) -> None:
        """Se désabonne et sauvegarde immédiatement le registre."""
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        await self._store.async_save(self._data_to_save())

    @callback
    def _data_to_save(self) -> dict[str, Any]:
        return {"entities": self.entities, "devices": self.device_names}

    @staticmethod
    def _new_cfg(idx: int, sub: int, entity_type: str) -> dict[str, Any]:
        """Configuration par défaut d'une entité."""
        return {
            "idx": idx,
            "sub": sub,
            "type": entity_type,
            "name": default_name(idx, sub),
            "unit": None,
            "device_class": None,
            "state_class": None,  # None = automatique
            "force_update": True,  # comme Tasmota : un enregistrement à chaque trame
            "levels": None,  # noms des niveaux (type select uniquement)
            "description": None,  # champ Description de Domoticz
            "actions": None,  # actions HTTP : {"on": url, "off": url} ou {"levels": [url, ...]}
            "publish_out": True,  # publier aussi la commande sur domoticz/out
            "value": None,
            "battery": None,
            "rssi": None,
        }

    # ------------------------------------------------------------------
    # Réception des trames
    # ------------------------------------------------------------------
    @callback
    def _async_message_received(self, msg: Any) -> None:
        """Callback MQTT : analyse la trame et met à jour / crée les entités."""
        frame = parse_frame(msg.payload)
        if frame is None:
            _LOGGER.debug("Trame ignorée sur %s : %s", msg.topic, msg.payload)
            return
        self._apply_frame(frame)

    @callback
    def _apply_frame(self, frame: ParsedFrame) -> None:
        values = list(frame.values)
        key0 = make_key(frame.idx, 0)
        if frame.switch_candidate is not None:
            # nvalue 0/1 avec svalue « 0 » : interrupteur On/Off (svalue = remplissage) dès que nvalue vaut 1,
            # ou si l'état (indice 0) est déjà connu ; sinon capteur dont la valeur mesurée est 0 (règle historique)
            if frame.switch_candidate == 1 or key0 in self.entities:
                values = [ParsedValue(0, KIND_BINARY, frame.switch_candidate)]
                if key0 in self.entities or self.entry.options.get(CONF_AUTO_DISCOVERY, True):
                    self._drop_zero_reading(frame.idx)
        elif frame.reset_sub0 and key0 in self.entities:
            values.append(ParsedValue(0, KIND_SENSOR, 0))  # nvalue repasse à 0 : l'alerte est terminée
        for parsed in values:
            key = make_key(frame.idx, parsed.sub)
            cfg = self.entities.get(key)
            is_new = cfg is None
            if cfg is None:
                if not self.entry.options.get(CONF_AUTO_DISCOVERY, True):
                    # découverte désactivée : une trame d'un IDX inconnu ne crée aucune entité
                    continue
                # Le type est fixé à la première réception (modifiable ensuite dans les options)
                cfg = self._new_cfg(
                    frame.idx,
                    parsed.sub,
                    TYPE_BINARY_SENSOR if parsed.kind == KIND_BINARY else TYPE_SENSOR,
                )
                self.entities[key] = cfg
            cfg["value"] = parsed.value
            if frame.battery is not None:
                cfg["battery"] = frame.battery
            if frame.rssi is not None:
                cfg["rssi"] = frame.rssi

            if is_new:
                _LOGGER.info("Nouvelle entité Domoticz découverte : %s", cfg["name"])
                async_dispatcher_send(self.hass, signal_new(self.entry.entry_id), key)
            else:
                async_dispatcher_send(self.hass, signal_update(self.entry.entry_id, key))
        self._store.async_delay_save(self._data_to_save, SAVE_DELAY)

    @callback
    def _drop_zero_reading(self, idx: int) -> None:
        """Retire le capteur « valeur 0 » créé avant que l'appareil se révèle être un interrupteur On/Off.

        Seule une entité jamais personnalisée est retirée : nom par défaut, aucun réglage, valeur 0.
        """
        key = make_key(idx, 1)
        cfg = self.entities.get(key)
        if cfg is None or cfg["type"] != TYPE_SENSOR:
            return
        pristine = (
            cfg["name"] == default_name(idx, 1)
            and not cfg.get("unit")
            and not cfg.get("device_class")
            and not cfg.get("state_class")
            and not cfg.get("actions")
            and not cfg.get("description")
            and cfg.get("value") in (0, 0.0)
        )
        if pristine:
            _LOGGER.info("IDX %s est un interrupteur On/Off : retrait du capteur parasite %s", idx, cfg["name"])
            self.hass.async_create_task(self.async_remove_entities([key]))

    # ------------------------------------------------------------------
    # Envoi des commandes (simulation de domoticz/out)
    # ------------------------------------------------------------------
    async def async_publish(self, payload: dict[str, Any]) -> None:
        """Publie une trame JSON compacte sur le topic domoticz/out."""
        await mqtt.async_publish(
            self.hass, self.topic_out, json.dumps(payload, separators=(",", ":")), 0, False
        )

    async def async_command_switch(self, key: str, on: bool) -> None:
        """Commande tout/rien : {"idx":106,"nvalue":1}."""
        cfg = self.entities[key]
        if cfg.get("publish_out", True):
            await self.async_publish(build_switch_frame(cfg["idx"], on))
        self._set_local_value(key, 1 if on else 0)
        await self._async_run_action((cfg.get("actions") or {}).get("on" if on else "off"))

    async def async_command_level(self, key: str, level: int) -> None:
        """Commande de niveau : {"idx":435,"nvalue":2,"svalue1":"20"}."""
        cfg = self.entities[key]
        level = max(0, int(level))
        if cfg.get("publish_out", True):
            await self.async_publish(build_level_frame(cfg["idx"], level))
        self._set_local_value(key, level)
        # sélecteur : l'action du niveau choisi (ligne n = niveau n x 10), comme dans Domoticz
        levels = (cfg.get("actions") or {}).get("levels") or []
        index = level // LEVEL_STEP
        if cfg["type"] == TYPE_SELECT and level % LEVEL_STEP == 0 and index < len(levels):
            await self._async_run_action(levels[index])

    async def _async_run_action(self, url: str | None) -> None:
        """Appelle l'action HTTP d'une commande venant de HA (jamais lors de la réception d'une trame)."""
        if not url:
            return
        try:
            await async_run_http_action(async_get_clientsession(self.hass), url)
        except ActionError as err:
            _LOGGER.warning("Échec d'une action HTTP : %s", err)
            raise HomeAssistantError(f"Échec de l'action HTTP : {err}") from err

    @callback
    def _set_local_value(self, key: str, value: int) -> None:
        """Mise à jour optimiste ; le firmware confirmera ensuite via domoticz/in."""
        self.entities[key]["value"] = value
        async_dispatcher_send(self.hass, signal_update(self.entry.entry_id, key))
        self._store.async_delay_save(self._data_to_save, SAVE_DELAY)

    # ------------------------------------------------------------------
    # Gestion du registre (utilisée par le flux d'options)
    # ------------------------------------------------------------------
    def keys_of_type(self, entity_type: str) -> list[str]:
        """Clés des entités d'un type donné."""
        return [k for k, cfg in self.entities.items() if cfg["type"] == entity_type]

    def sorted_keys(self) -> list[str]:
        """Clés triées par IDX puis par indice."""
        return sorted(self.entities, key=lambda k: (self.entities[k]["idx"], self.entities[k]["sub"]))

    @callback
    def _remove_registry_entry(self, key: str, entity_type: str) -> None:
        """Supprime l'entrée du registre d'entités HA (évite les entités orphelines)."""
        ent_reg = er.async_get(self.hass)
        entity_id = ent_reg.async_get_entity_id(
            entity_type, DOMAIN, f"{self.entry.entry_id}_{key}"
        )
        if entity_id:
            ent_reg.async_remove(entity_id)

    async def async_update_entity(
        self,
        key: str,
        name: str,
        entity_type: str,
        unit: str | None,
        device_class: str | None,
        levels: list[str] | None = None,
        device_name: str | None = None,
        state_class: str | None = None,
        force_update: bool = True,
    ) -> None:
        """Renomme / reconfigure une entité (un rechargement de l'intégration suit).

        Appareil à entité unique : s'il est renommé, l'entité donne son nouveau nom à l'appareil
        (ligne du tableau de l'intégration). Appareil à plusieurs entités : son nom ne change que
        si device_name est fourni.
        """
        cfg = self.entities[key]
        old_type = cfg["type"]
        old_name = cfg["name"]
        cfg["name"] = name.strip() or default_name(cfg["idx"], cfg["sub"])
        cfg["type"] = entity_type
        cfg["unit"] = (unit or "").strip() or None
        cfg["device_class"] = device_class
        cfg["state_class"] = None if state_class in (None, "auto") else state_class
        cfg["force_update"] = bool(force_update)
        cfg["levels"] = levels if entity_type == TYPE_SELECT else None
        if old_type != entity_type:
            self._remove_registry_entry(key, old_type)
        if self.entity_count(cfg["idx"]) == 1:
            if cfg["name"] != old_name:
                self.device_names[str(cfg["idx"])] = cfg["name"]
        elif device_name and device_name.strip():
            self.device_names[str(cfg["idx"])] = device_name.strip()
        self._sync_device(cfg["idx"])
        await self._store.async_save(self._data_to_save())

    async def async_add_manual_entity(
        self,
        idx: int,
        entity_type: str,
        name: str | None,
        levels: list[str] | None = None,
    ) -> str:
        """Ajoute (ou convertit) une entité commandable sans attendre une trame du capteur.

        Un interrupteur utilise l'indice 0 (état On/Off, nvalue) et un sélecteur
        l'indice 1 (niveau 0, 10, 20... reçu via Set Level / svalue).
        """
        sub = 1 if entity_type == TYPE_SELECT else 0
        key = make_key(idx, sub)
        cfg = self.entities.get(key)
        if cfg is None:
            cfg = self._new_cfg(idx, sub, entity_type)
            self.entities[key] = cfg
        elif cfg["type"] != entity_type:
            self._remove_registry_entry(key, cfg["type"])  # l'entité change de plateforme
        cfg["type"] = entity_type
        cfg["name"] = (name or "").strip() or default_name(idx, sub)
        cfg["levels"] = levels if entity_type == TYPE_SELECT else None
        await self._store.async_save(self._data_to_save())
        return key

    def device_name(self, idx: int) -> str:
        """Nom d'appareil : nom du dispositif Domoticz importé, sinon « IDX n »."""
        return self.device_names.get(str(idx)) or f"IDX {idx}"

    def device_model(self, idx: int) -> str:
        """Types d'entités de l'appareil (ex. « sensor » ou « sensor, switch »), affichés sous son nom."""
        types = {cfg["type"] for cfg in self.entities.values() if cfg["idx"] == idx}
        return ", ".join(sorted(types)) or "sensor"

    def entity_count(self, idx: int) -> int:
        """Nombre d'entités d'un appareil (IDX)."""
        return sum(1 for cfg in self.entities.values() if cfg["idx"] == idx)

    @callback
    def _sync_device(self, idx: int) -> None:
        """Applique nom et modèle (types d'entités) au registre d'appareils HA, s'il existe déjà."""
        dev_reg = dr.async_get(self.hass)
        device = dev_reg.async_get_device(identifiers={(DOMAIN, f"{self.entry.entry_id}_{idx}")})
        if device is None:
            return
        if device.name != self.device_name(idx) or device.model != self.device_model(idx):
            dev_reg.async_update_device(
                device.id, name=self.device_name(idx), model=self.device_model(idx)
            )

    async def async_import_specs(self, specs: list[Any], overwrite: bool) -> tuple[int, int, int, int]:
        """Crée les entités issues d'un import Domoticz ; retourne (créées, mises à jour, ignorées, unités conservées).

        Une entité déjà présente est conservée telle quelle, sauf si overwrite est vrai : son nom et
        son type sont alors remplacés. Si elle a déjà une unité, celle-ci n'est jamais modifiée
        (ni la classe d'appareil) : HA réclamerait sinon une réparation « l'unité a changé » dès
        que des statistiques existent. La dernière valeur est gardée.
        """
        created = updated = skipped = units_kept = 0
        for spec in specs:
            # le nom du dispositif Domoticz remplace « IDX n » à chaque import (un nom donné
            # à la main dans l'interface HA reste prioritaire : HA le garde à part)
            if getattr(spec, "device_name", None):
                self.device_names[str(spec.idx)] = spec.device_name
            key = make_key(spec.idx, spec.sub)
            cfg = self.entities.get(key)
            keep_unit = False
            if cfg is None:
                cfg = self._new_cfg(spec.idx, spec.sub, spec.type)
                self.entities[key] = cfg
                created += 1
            elif overwrite:
                if cfg["type"] != spec.type:
                    self._remove_registry_entry(key, cfg["type"])  # l'entité change de plateforme
                keep_unit = bool(cfg.get("unit"))
                units_kept += 1 if keep_unit else 0
                updated += 1
            else:
                skipped += 1
                continue
            if keep_unit:
                cfg.update(
                    type=spec.type,
                    name=spec.name,
                    levels=spec.levels if spec.type == TYPE_SELECT else None,
                )
            else:
                cfg.update(
                    type=spec.type,
                    name=spec.name,
                    unit=spec.unit,
                    device_class=spec.device_class,
                    levels=spec.levels if spec.type == TYPE_SELECT else None,
                )
            # description, actions HTTP et publication sur domoticz/out repris de Domoticz
            if spec.description:
                cfg["description"] = spec.description
            if spec.actions:
                cfg["actions"] = spec.actions
                cfg["publish_out"] = spec.publish_out
            if cfg["value"] is None and spec.value is not None:
                cfg["value"] = spec.value  # état initial connu de Domoticz
        for idx in {spec.idx for spec in specs}:
            self._sync_device(idx)
        await self._store.async_save(self._data_to_save())
        return created, updated, skipped, units_kept

    async def async_set_extras(
        self, key: str, actions: dict | None, publish_out: bool, description: str | None
    ) -> None:
        """Actions HTTP, publication sur domoticz/out et description d'une entité."""
        cfg = self.entities[key]
        cfg["actions"] = actions or None
        cfg["publish_out"] = bool(publish_out)
        cfg["description"] = (description or "").strip() or None
        await self._store.async_save(self._data_to_save())

    async def async_set_curve(self, keys: list[str], changes: dict[str, Any]) -> int:
        """Applique unité / classe d'appareil / classe d'état à plusieurs entités (seuls les champs fournis changent)."""
        allowed = {k: v for k, v in changes.items() if k in ("unit", "device_class", "state_class")}
        changed = 0
        for key in keys:
            cfg = self.entities.get(key)
            if cfg is not None:
                cfg.update(allowed)
                changed += 1
        await self._store.async_save(self._data_to_save())
        return changed

    async def async_remove_entities(self, keys: list[str]) -> None:
        """Supprime des entités (elles seront redécouvertes si le capteur réémet)."""
        dev_reg = dr.async_get(self.hass)
        for key in keys:
            cfg = self.entities.pop(key, None)
            if cfg is None:
                continue
            self._remove_registry_entry(key, cfg["type"])
            # supprime l'appareil si plus aucune entité ne porte cet IDX
            if not any(c["idx"] == cfg["idx"] for c in self.entities.values()):
                device = dev_reg.async_get_device(
                    identifiers={(DOMAIN, f"{self.entry.entry_id}_{cfg['idx']}")}
                )
                if device:
                    dev_reg.async_remove_device(device.id)
                self.device_names.pop(str(cfg["idx"]), None)
        await self._store.async_save(self._data_to_save())
