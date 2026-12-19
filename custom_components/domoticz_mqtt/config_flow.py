"""Configuration (topics MQTT) et options (ajouter / renommer / reconfigurer / supprimer des entités)."""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

import voluptuous as vol

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import (
    CONF_DEVICE_CLASS,
    CONF_NAME,
    CONF_PASSWORD,
    CONF_TYPE,
    CONF_UNIT_OF_MEASUREMENT,
    CONF_URL,
    CONF_USERNAME,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_ACTION_LEVELS,
    CONF_ACTION_OFF,
    CONF_ACTION_ON,
    CONF_AUTO_DISCOVERY,
    CONF_DESCRIPTION,
    CONF_PENDING_IMPORT,
    CONF_PUBLISH_OUT,
    CONF_DEVICE_NAME,
    CONF_DEVICES,
    CONF_IDX,
    CONF_IMPORT,
    CONF_LEVELS,
    CONF_IMPORT_MODE,
    CONF_OVERWRITE,
    CONF_TOPIC_IN,
    CONF_TOPIC_OUT,
    DEFAULT_TOPIC_IN,
    DEFAULT_TOPIC_OUT,
    CONF_FORCE_UPDATE,
    CONF_PRESET,
    CONF_STATE_CLASS,
    CURVE_PRESETS,
    DEVICE_CLASS_NONE,
    DOMAIN,
    ENTITY_TYPES,
    MANUAL_TYPES,
    MODE_ALL,
    MODE_NONE,
    MODE_SELECTION,
    STATE_CLASS_AUTO,
    STATE_CLASSES,
    TYPE_NUMBER,
    TYPE_SELECT,
    TYPE_SENSOR,
    TYPE_SWITCH,
    UNITS,
)
from .actions import count_actions, parse_action_lines, valid_action_url
from .domoticz_api import (
    DomoticzAuthError,
    DomoticzConnectionError,
    DomoticzResponseError,
    async_fetch_devices,
)
from .importer import device_label, map_device
from .parser import parse_levels

CONF_ENTITY = "entity"
CONF_ENTITIES = "entities"
CONF_ALL = "all"  # case « supprimer toutes les entités »
LEVELS_EXAMPLE = "Off|Niveau 1|Niveau 2|Niveau 3"  # format Domoticz : un nom par niveau 0, 10, 20...


def _topic_valid(topic: str) -> bool:
    """Un topic de publication/abonnement exact : non vide, sans joker MQTT."""
    return bool(topic) and "+" not in topic and "#" not in topic


def _text_selector(multiline: bool = False) -> TextSelector:
    """Zone de texte libre (une URL, ou plusieurs lignes) : pas de contrôle de format côté navigateur."""
    return TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT, multiline=multiline))


def _import_mode_selector() -> SelectSelector:
    """Importation depuis Domoticz : aucune, tout, ou choix des dispositifs."""
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value=MODE_NONE, label="Aucun import"),
                SelectOptionDict(value=MODE_ALL, label="Tout importer"),
                SelectOptionDict(value=MODE_SELECTION, label="Choisir les dispositifs"),
            ],
            mode=SelectSelectorMode.LIST,
        )
    )


def _unit_selector() -> SelectSelector:
    """Liste déroulante d'unités courantes ; une unité libre (ex. « mbar ») peut aussi être saisie."""
    return SelectSelector(
        SelectSelectorConfig(options=UNITS, custom_value=True, mode=SelectSelectorMode.DROPDOWN)
    )


def _device_class_selector() -> SelectSelector:
    """Toutes les classes d'appareil de HA (sensor et binary_sensor), dont « temperature »."""
    values = sorted({c.value for c in SensorDeviceClass} | {c.value for c in BinarySensorDeviceClass})
    options = [SelectOptionDict(value=DEVICE_CLASS_NONE, label="Aucune / automatique (déduite de l'unité)")]
    options += [SelectOptionDict(value=v, label=v) for v in values]
    return SelectSelector(SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN))


def _state_class_selector() -> SelectSelector:
    """Classe d'état : active les statistiques (courbe agrégée) quand elle est définie."""
    return SelectSelector(
        SelectSelectorConfig(
            options=[SelectOptionDict(value=k, label=v) for k, v in STATE_CLASSES.items()],
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


def _type_selector(types: list[str]) -> SelectSelector:
    """Liste déroulante des types d'entité (libellés français)."""
    return SelectSelector(
        SelectSelectorConfig(
            options=[SelectOptionDict(value=t, label=ENTITY_TYPES[t]) for t in types],
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


class DomoticzMqttConfigFlow(ConfigFlow, domain=DOMAIN):
    """Configuration initiale : topics MQTT, mode de récupération des entités, import éventuel.

    La récupération automatique est sur OFF par défaut : l'import Domoticz est appliqué au
    démarrage de l'intégration, AVANT l'abonnement MQTT, donc avant toute trame. Les entités
    naissent avec nom, unité et classes complets ; la récupération automatique s'active ensuite.
    """

    VERSION = 1

    def __init__(self) -> None:
        self._topics: dict[str, str] = {}
        self._auto = False  # récupération automatique depuis les trames MQTT
        self._import_mode = MODE_NONE
        self._devices: list[dict[str, Any]] = []  # dispositifs lus sur Domoticz
        self._credentials: dict[str, str] = {}  # URL / utilisateur / mot de passe, mémorisés dans les options

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return DomoticzOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            topic_in = user_input[CONF_TOPIC_IN].strip()
            topic_out = user_input[CONF_TOPIC_OUT].strip()
            if not (_topic_valid(topic_in) and _topic_valid(topic_out)) or topic_in == topic_out:
                errors["base"] = "topic_invalide"
            else:
                self._topics = {CONF_TOPIC_IN: topic_in, CONF_TOPIC_OUT: topic_out}
                return await self.async_step_mode()
        defaults = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_TOPIC_IN, default=defaults.get(CONF_TOPIC_IN, DEFAULT_TOPIC_IN)): str,
                vol.Required(CONF_TOPIC_OUT, default=defaults.get(CONF_TOPIC_OUT, DEFAULT_TOPIC_OUT)): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    # --- Récupération des entités -------------------------------
    async def async_step_mode(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Récupération automatique (ON/OFF) et importation depuis Domoticz (aucune / tout / sélection)."""
        if user_input is not None:
            self._auto = user_input[CONF_AUTO_DISCOVERY]
            self._import_mode = user_input[CONF_IMPORT_MODE]
            if self._import_mode != MODE_NONE:
                return await self.async_step_domoticz()
            if not self._auto:
                return await self.async_step_avertissement()
            return self._async_create()
        schema = vol.Schema(
            {
                # OFF par défaut : le temps d'importer les dispositifs avant toute trame
                vol.Required(CONF_AUTO_DISCOVERY, default=False): BooleanSelector(),
                vol.Required(CONF_IMPORT_MODE, default=MODE_ALL): _import_mode_selector(),
            }
        )
        return self.async_show_form(step_id="mode", data_schema=schema)

    async def async_step_avertissement(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Avertissement sans blocage : ni récupération automatique ni import (aucune entité créée)."""
        return self.async_show_menu(step_id="avertissement", menu_options=["continuer", "mode"])

    async def async_step_continuer(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Continue malgré l'avertissement (ex. import manuel ultérieur)."""
        return self._async_create()

    # --- Import des dispositifs Domoticz --------------------------------
    async def async_step_domoticz(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Connexion à Domoticz et lecture de la liste des dispositifs."""
        errors: dict[str, str] = {}
        if user_input is not None:
            url = (user_input.get(CONF_URL) or "").strip()
            username = user_input.get(CONF_USERNAME, "")
            password = user_input.get(CONF_PASSWORD, "")
            if url.lower() in ("", "http://", "https://"):
                errors["base"] = "url_requise"
            else:
                try:
                    self._devices = await async_fetch_devices(
                        async_get_clientsession(self.hass), url, username, password
                    )
                except DomoticzAuthError:
                    errors["base"] = "auth_failed"
                except DomoticzConnectionError:
                    errors["base"] = "cannot_connect"
                except DomoticzResponseError:
                    errors["base"] = "invalid_response"
                else:
                    if not self._devices:
                        errors["base"] = "aucun_dispositif"
                    else:
                        self._credentials = {CONF_URL: url, CONF_USERNAME: username, CONF_PASSWORD: password}
                        if self._import_mode == MODE_ALL:
                            return self._async_create(self._devices)
                        return await self.async_step_domoticz_selection()
        defaults = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_URL, default=defaults.get(CONF_URL, "http://")): str,
                vol.Optional(
                    CONF_USERNAME, description={"suggested_value": defaults.get(CONF_USERNAME, "")}
                ): str,
                vol.Optional(
                    CONF_PASSWORD, description={"suggested_value": defaults.get(CONF_PASSWORD, "")}
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            }
        )
        return self.async_show_form(step_id="domoticz", data_schema=schema, errors=errors)

    async def async_step_domoticz_selection(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choix des dispositifs à importer (aucun présélectionné)."""
        errors: dict[str, str] = {}
        by_idx = {str(device.get("idx")): device for device in self._devices}
        if user_input is not None:
            chosen = [by_idx[idx] for idx in user_input.get(CONF_DEVICES, []) if idx in by_idx]
            if chosen:
                return self._async_create(chosen)
            errors["base"] = "aucune_selection"
        options = [
            SelectOptionDict(value=idx, label=device_label(device))
            for idx, device in sorted(by_idx.items(), key=lambda item: int(item[0]) if item[0].isdigit() else 0)
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_DEVICES, default=[]): SelectSelector(
                    SelectSelectorConfig(options=options, multiple=True, mode=SelectSelectorMode.DROPDOWN)
                )
            }
        )
        return self.async_show_form(
            step_id="domoticz_selection",
            data_schema=schema,
            errors=errors,
            description_placeholders={"nombre": str(len(self._devices))},
        )

    @callback
    def _async_create(self, devices: list[dict[str, Any]] | None = None) -> ConfigFlowResult:
        """Crée l'entrée : topics, import préparé (appliqué au démarrage), mode et identifiants mémorisés."""
        data: dict[str, Any] = dict(self._topics)
        if devices:
            data[CONF_PENDING_IMPORT] = [asdict(spec) for device in devices for spec in map_device(device)]
        options: dict[str, Any] = {CONF_AUTO_DISCOVERY: self._auto}
        if self._credentials:
            options[CONF_IMPORT] = self._credentials
        return self.async_create_entry(title="Domoticz MQTT", data=data, options=options)


class DomoticzOptionsFlow(OptionsFlow):
    """Gestion des entités découvertes ou ajoutées (config_entry est fourni par HA)."""

    def __init__(self) -> None:
        self._key: str | None = None
        self._devices: list[dict[str, Any]] = []  # dispositifs lus sur Domoticz (import)
        self._overwrite = False
        self._auto = True
        self._import_mode = MODE_NONE

    @property
    def _hub(self):
        return self.config_entry.runtime_data

    def _entity_options(self, keys: list[str] | None = None) -> list[SelectOptionDict]:
        hub = self._hub
        return [
            SelectOptionDict(
                value=key,
                label=f"{hub.entities[key]['name']}  [IDX_{hub.entities[key]['idx']}_{hub.entities[key]['sub']}"
                f" · {hub.entities[key]['type']}]",
            )
            for key in (keys if keys is not None else hub.sorted_keys())
        ]

    @callback
    def _finish(self) -> ConfigFlowResult:
        """Recharge l'intégration (nom, type, unité, niveaux...) et ferme le flux."""
        self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
        return self.async_create_entry(title="", data=dict(self.config_entry.options))

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=["ajouter", "mode", "modifier", "unite", "supprimer"])

    # --- Ajout manuel d'un interrupteur / sélecteur ---------------------
    async def async_step_ajouter(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            entity_type = user_input[CONF_TYPE]
            levels = parse_levels(user_input.get(CONF_LEVELS))
            if entity_type == TYPE_SELECT and levels is None:
                errors["base"] = "niveaux_invalides"
            else:
                await self._hub.async_add_manual_entity(
                    int(user_input[CONF_IDX]), entity_type, user_input.get(CONF_NAME), levels
                )
                return self._finish()
        defaults = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_IDX, default=defaults.get(CONF_IDX, 1)): NumberSelector(
                    NumberSelectorConfig(min=1, max=99999, step=1, mode=NumberSelectorMode.BOX)
                ),
                vol.Required(CONF_TYPE, default=defaults.get(CONF_TYPE, MANUAL_TYPES[0])): _type_selector(
                    MANUAL_TYPES
                ),
                vol.Optional(
                    CONF_NAME, description={"suggested_value": defaults.get(CONF_NAME, "")}
                ): str,
                vol.Optional(
                    CONF_LEVELS,
                    description={"suggested_value": defaults.get(CONF_LEVELS, LEVELS_EXAMPLE)},
                ): str,
            }
        )
        return self.async_show_form(step_id="ajouter", data_schema=schema, errors=errors)

    # --- Récupération des entités -------------------------------
    async def async_step_mode(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Récupération automatique (ON/OFF) et importation depuis Domoticz (aucune / tout / sélection)."""
        if user_input is not None:
            self._auto = user_input[CONF_AUTO_DISCOVERY]
            self._import_mode = user_input[CONF_IMPORT_MODE]
            self._overwrite = user_input.get(CONF_OVERWRITE, False)
            # la récupération automatique s'applique tout de suite (le hub relit l'option à chaque trame)
            self.hass.config_entries.async_update_entry(
                self.config_entry, options={**self.config_entry.options, CONF_AUTO_DISCOVERY: self._auto}
            )
            if self._import_mode != MODE_NONE:
                return await self.async_step_importer()
            if not self._auto and not self._hub.entities:
                return await self.async_step_avertissement()
            return self.async_create_entry(title="", data=dict(self.config_entry.options))
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_AUTO_DISCOVERY, default=self.config_entry.options.get(CONF_AUTO_DISCOVERY, True)
                ): BooleanSelector(),
                vol.Required(CONF_IMPORT_MODE, default=MODE_NONE): _import_mode_selector(),
                vol.Required(CONF_OVERWRITE, default=False): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="mode", data_schema=schema)

    async def async_step_avertissement(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Avertissement sans blocage : ni récupération automatique ni import, et aucune entité existante."""
        return self.async_show_menu(step_id="avertissement", menu_options=["continuer", "mode"])

    async def async_step_continuer(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Continue malgré l'avertissement (ex. import manuel ultérieur)."""
        return self.async_create_entry(title="", data=dict(self.config_entry.options))

    # --- Import depuis Domoticz (API HTTP) -----------------------------
    async def async_step_importer(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Connexion à Domoticz et lecture de la liste des dispositifs."""
        errors: dict[str, str] = {}
        if user_input is not None:
            url = (user_input.get(CONF_URL) or "").strip()
            if url.lower() in ("", "http://", "https://"):
                errors["base"] = "url_requise"
            else:
                try:
                    self._devices = await async_fetch_devices(
                        async_get_clientsession(self.hass),
                        url,
                        user_input.get(CONF_USERNAME),
                        user_input.get(CONF_PASSWORD),
                    )
                except DomoticzAuthError:
                    errors["base"] = "auth_failed"
                except DomoticzConnectionError:
                    errors["base"] = "cannot_connect"
                except DomoticzResponseError:
                    errors["base"] = "invalid_response"
                else:
                    # connexion réussie : URL, utilisateur et mot de passe sont mémorisés
                    # (dans la configuration de l'intégration) pour être proposés au prochain import
                    self.hass.config_entries.async_update_entry(
                        self.config_entry,
                        options={
                            **self.config_entry.options,
                            CONF_IMPORT: {
                                CONF_URL: url,
                                CONF_USERNAME: user_input.get(CONF_USERNAME, ""),
                                CONF_PASSWORD: user_input.get(CONF_PASSWORD, ""),
                            },
                        },
                    )
                    if not self._devices:
                        return self.async_abort(reason="aucun_dispositif")
                    if self._import_mode == MODE_ALL:
                        return await self._async_apply_import(self._devices)
                    return await self.async_step_importer_selection()
        defaults = user_input or self.config_entry.options.get(CONF_IMPORT, {})
        schema = vol.Schema(
            {
                vol.Required(CONF_URL, default=defaults.get(CONF_URL, "http://")): str,
                vol.Optional(
                    CONF_USERNAME, description={"suggested_value": defaults.get(CONF_USERNAME, "")}
                ): str,
                vol.Optional(
                    CONF_PASSWORD, description={"suggested_value": defaults.get(CONF_PASSWORD, "")}
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            }
        )
        return self.async_show_form(step_id="importer", data_schema=schema, errors=errors)

    async def async_step_importer_selection(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choix des dispositifs à importer."""
        errors: dict[str, str] = {}
        by_idx = {str(device.get("idx")): device for device in self._devices}
        if user_input is not None:
            chosen = [by_idx[idx] for idx in user_input.get(CONF_DEVICES, []) if idx in by_idx]
            if chosen:
                return await self._async_apply_import(chosen)
            errors["base"] = "aucune_selection"
        options = [
            SelectOptionDict(value=idx, label=device_label(device))
            for idx, device in sorted(by_idx.items(), key=lambda item: int(item[0]) if item[0].isdigit() else 0)
        ]
        schema = vol.Schema(
            {
                # liste vide par défaut : aucun dispositif n'est présélectionné
                vol.Required(CONF_DEVICES, default=[]): SelectSelector(
                    SelectSelectorConfig(options=options, multiple=True, mode=SelectSelectorMode.DROPDOWN)
                )
            }
        )
        return self.async_show_form(
            step_id="importer_selection",
            data_schema=schema,
            errors=errors,
            description_placeholders={"nombre": str(len(self._devices))},
        )

    async def _async_apply_import(self, devices: list[dict[str, Any]]) -> ConfigFlowResult:
        """Crée les entités des dispositifs choisis puis recharge l'intégration."""
        specs = [spec for device in devices for spec in map_device(device)]
        n_actions = sum(count_actions(spec.actions) for spec in specs)
        n_scripts = sum(spec.skipped_actions for spec in specs)
        created, updated, skipped, kept = await self._hub.async_import_specs(specs, self._overwrite)
        self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
        return self.async_abort(
            reason="import_termine",
            description_placeholders={
                "creees": str(created),
                "mises_a_jour": str(updated),
                "ignorees": str(skipped),
                "conservees": str(kept),
                "actions": str(n_actions),
                "scripts": str(n_scripts),
            },
        )

    # --- Renommer / reconfigurer ---------------------------------------
    async def async_step_modifier(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if not self._hub.entities:
            return self.async_abort(reason="aucune_entite")
        if user_input is not None:
            self._key = user_input[CONF_ENTITY]
            return await self.async_step_detail()
        schema = vol.Schema(
            {
                vol.Required(CONF_ENTITY): SelectSelector(
                    SelectSelectorConfig(options=self._entity_options(), mode=SelectSelectorMode.DROPDOWN)
                )
            }
        )
        return self.async_show_form(step_id="modifier", data_schema=schema)

    @staticmethod
    def _read_actions(
        cfg: dict[str, Any], user_input: dict[str, Any], levels: list[str] | None
    ) -> tuple[dict | None, str | None]:
        """Actions HTTP saisies : retourne (actions, code d'erreur). Seules les adresses http(s) sont acceptées."""
        actions: dict[str, Any] = {}
        for key, field in (("on", CONF_ACTION_ON), ("off", CONF_ACTION_OFF)):
            url = (user_input.get(field) or "").strip()
            if url:
                if not valid_action_url(url):
                    return None, "action_invalide"
                actions[key] = url
        lines = parse_action_lines(user_input.get(CONF_ACTION_LEVELS))
        if lines:
            if any(line and not valid_action_url(line) for line in lines):
                return None, "action_invalide"
            if len(lines) > len(levels or cfg.get("levels") or []):
                return None, "actions_trop_nombreuses"
            actions["levels"] = lines
        return (actions or None), None

    async def async_step_detail(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        hub = self._hub
        cfg = hub.entities[self._key]
        errors: dict[str, str] = {}
        # champs d'actions HTTP : interrupteur (On/Off) ou sélecteur (une action par niveau)
        has_actions = cfg["type"] in (TYPE_SWITCH, TYPE_SELECT)
        if user_input is not None:
            device_class = user_input.get(CONF_DEVICE_CLASS, DEVICE_CLASS_NONE)
            levels = parse_levels(user_input.get(CONF_LEVELS))
            actions = cfg.get("actions")
            if user_input[CONF_TYPE] == TYPE_SELECT and levels is None:
                errors["base"] = "niveaux_invalides"
            elif has_actions:
                actions, error = self._read_actions(cfg, user_input, levels)
                if error:
                    errors["base"] = error
            if not errors:
                await hub.async_update_entity(
                    self._key,
                    name=user_input[CONF_NAME],
                    entity_type=user_input[CONF_TYPE],
                    unit=user_input.get(CONF_UNIT_OF_MEASUREMENT),
                    device_class=None if device_class == DEVICE_CLASS_NONE else device_class,
                    levels=levels,
                    device_name=user_input.get(CONF_DEVICE_NAME),
                    state_class=user_input.get(CONF_STATE_CLASS, STATE_CLASS_AUTO),
                    force_update=user_input.get(CONF_FORCE_UPDATE, True),
                )
                await hub.async_set_extras(
                    self._key,
                    actions=actions,
                    publish_out=user_input.get(CONF_PUBLISH_OUT, cfg.get("publish_out", True)),
                    description=user_input.get(CONF_DESCRIPTION),
                )
                return self._finish()

        saved = cfg.get("actions") or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=cfg["name"]): str,
                vol.Required(CONF_TYPE, default=cfg["type"]): _type_selector(list(ENTITY_TYPES)),
                vol.Optional(
                    CONF_UNIT_OF_MEASUREMENT,
                    description={"suggested_value": cfg["unit"]} if cfg.get("unit") else None,
                ): _unit_selector(),
                vol.Optional(
                    CONF_DEVICE_CLASS, default=cfg.get("device_class") or DEVICE_CLASS_NONE
                ): _device_class_selector(),
                vol.Optional(
                    CONF_STATE_CLASS, default=cfg.get("state_class") or STATE_CLASS_AUTO
                ): _state_class_selector(),
                vol.Optional(
                    CONF_FORCE_UPDATE, default=cfg.get("force_update", True)
                ): BooleanSelector(),
                vol.Optional(
                    CONF_LEVELS,
                    description={"suggested_value": "|".join(cfg.get("levels") or [])},
                ): str,
            }
        )
        if has_actions:
            if cfg["type"] == TYPE_SWITCH:
                schema = schema.extend(
                    {
                        vol.Optional(
                            CONF_ACTION_ON, description={"suggested_value": saved.get("on", "")}
                        ): _text_selector(),
                        vol.Optional(
                            CONF_ACTION_OFF, description={"suggested_value": saved.get("off", "")}
                        ): _text_selector(),
                    }
                )
            else:
                schema = schema.extend(
                    {
                        vol.Optional(
                            CONF_ACTION_LEVELS,
                            description={"suggested_value": "\n".join(saved.get("levels") or [])},
                        ): _text_selector(multiline=True)
                    }
                )
            schema = schema.extend(
                {vol.Optional(CONF_PUBLISH_OUT, default=cfg.get("publish_out", True)): BooleanSelector()}
            )
        schema = schema.extend(
            {
                vol.Optional(
                    CONF_DESCRIPTION, description={"suggested_value": cfg.get("description") or ""}
                ): _text_selector(multiline=True)
            }
        )
        if hub.entity_count(cfg["idx"]) > 1:
            # appareil à plusieurs entités : son nom (tableau de l'intégration) se règle ici
            schema = schema.extend(
                {vol.Optional(CONF_DEVICE_NAME, default=hub.device_name(cfg["idx"])): str}
            )
        names = cfg.get("levels") or []
        return self.async_show_form(
            step_id="detail",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "cle": f"IDX_{cfg['idx']}_{cfg['sub']}",
                "niveaux": ("Niveaux, dans l'ordre : " + " | ".join(names)) if cfg["type"] == TYPE_SELECT and names else "",
            },
        )

    # --- Courbe : unité, classe d'appareil, classe d'état (plusieurs entités) ---
    async def async_step_unite(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Règle l'unité, la classe d'appareil et la classe d'état de capteurs numériques.

        Un « type de mesure » (ex. Température) applique d'un coup unité, classe d'appareil
        et classe d'état ; les champs suivants, s'ils sont renseignés, les remplacent.
        """
        hub = self._hub
        candidates = [k for k in hub.sorted_keys() if hub.entities[k]["type"] in (TYPE_SENSOR, TYPE_NUMBER)]
        if not candidates:
            return self.async_abort(reason="aucune_entite")
        errors: dict[str, str] = {}
        if user_input is not None:
            keys = [k for k in user_input.get(CONF_ENTITIES, []) if k in candidates]
            changes: dict[str, Any] = {}
            preset = CURVE_PRESETS.get(user_input.get(CONF_PRESET, ""))
            if preset:
                changes.update(unit=preset[1], device_class=preset[2], state_class=preset[3])
            unit = (user_input.get(CONF_UNIT_OF_MEASUREMENT) or "").strip()
            if unit:
                changes["unit"] = unit
            if CONF_DEVICE_CLASS in user_input:
                device_class = user_input[CONF_DEVICE_CLASS]
                changes["device_class"] = None if device_class == DEVICE_CLASS_NONE else device_class
            if CONF_STATE_CLASS in user_input:
                state_class = user_input[CONF_STATE_CLASS]
                changes["state_class"] = None if state_class == STATE_CLASS_AUTO else state_class
            if keys and changes:
                await hub.async_set_curve(keys, changes)
                return self._finish()
            errors["base"] = "unite_selection"
        schema = vol.Schema(
            {
                # liste vide par défaut : aucune entité n'est présélectionnée
                vol.Required(CONF_ENTITIES, default=[]): SelectSelector(
                    SelectSelectorConfig(
                        options=self._entity_options(candidates),
                        multiple=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(CONF_PRESET): SelectSelector(
                    SelectSelectorConfig(
                        options=[SelectOptionDict(value=k, label=v[0]) for k, v in CURVE_PRESETS.items()],
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(CONF_UNIT_OF_MEASUREMENT): _unit_selector(),
                vol.Optional(CONF_DEVICE_CLASS): _device_class_selector(),
                vol.Optional(CONF_STATE_CLASS): _state_class_selector(),
            }
        )
        return self.async_show_form(step_id="unite", data_schema=schema, errors=errors)

    # --- Suppression ---------------------------------------------------
    async def async_step_supprimer(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Supprime des entités choisies ou toutes ; elles sont recréées à la prochaine trame valide."""
        if not self._hub.entities:
            return self.async_abort(reason="aucune_entite")
        errors: dict[str, str] = {}
        if user_input is not None:
            keys = list(self._hub.entities) if user_input.get(CONF_ALL) else list(user_input.get(CONF_ENTITIES, []))
            if keys:
                await self._hub.async_remove_entities(keys)
                self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
                return self.async_abort(
                    reason="suppression_terminee", description_placeholders={"nombre": str(len(keys))}
                )
            errors["base"] = "aucune_entite_selectionnee"
        schema = vol.Schema(
            {
                # liste vide et case décochée par défaut : rien n'est présélectionné
                vol.Required(CONF_ENTITIES, default=[]): SelectSelector(
                    SelectSelectorConfig(
                        options=self._entity_options(), multiple=True, mode=SelectSelectorMode.DROPDOWN
                    )
                ),
                vol.Required(CONF_ALL, default=False): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="supprimer", data_schema=schema, errors=errors)
