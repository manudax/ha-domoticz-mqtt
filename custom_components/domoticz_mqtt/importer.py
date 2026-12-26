"""Association des dispositifs Domoticz (API JSON) vers des entités Home Assistant.

Module indépendant de Home Assistant (testable seul, voir tests/test_importer.py).
"""
from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from typing import Any

from .actions import valid_action_url
from .parser import parse_levels

# Types d'entité HA (valeurs identiques à celles de const.py, répétées ici pour rester autonome)
SENSOR = "sensor"
BINARY_SENSOR = "binary_sensor"
SWITCH = "switch"
NUMBER = "number"
SELECT = "select"


@dataclass
class ImportSpec:
    """Entité à créer pour un dispositif Domoticz."""

    idx: int
    sub: int
    type: str
    name: str
    unit: str | None = None
    device_class: str | None = None
    levels: list[str] | None = None
    value: int | float | None = None  # état initial connu (interrupteurs et niveaux)
    device_name: str | None = None  # nom du dispositif Domoticz, repris comme nom d'appareil HA
    description: str | None = None  # champ Description de Domoticz
    actions: dict | None = None  # {"on": url, "off": url} ou {"levels": [url, ...]} (actions HTTP)
    publish_out: bool = True  # publier aussi la commande sur domoticz/out
    skipped_actions: int = 0  # actions non reprises (ex. script://)


# Disposition des valeurs (svalue) des capteurs multi-valeurs courants : (suffixe, unité, classe)
_LAYOUTS: dict[str, list[tuple[str, str | None, str | None]]] = {
    "Temp": [("", "°C", "temperature")],
    "Temp + Humidity": [
        ("température", "°C", "temperature"),
        ("humidité", "%", "humidity"),
        ("état humidité", None, None),
    ],
    # Humidity : svalue = état (indice 0), nvalue = humidité (indice 1)
    "Humidity": [
        ("état", None, None),
        ("", "%", "humidity"),
    ],
    "Temp + Humidity + Baro": [
        ("température", "°C", "temperature"),
        ("humidité", "%", "humidity"),
        ("état humidité", None, None),
        ("pression", "hPa", "pressure"),
        ("prévision", None, None),
    ],
}

# Unités reconnues dans le champ Data de Domoticz (clé en minuscules) -> (unité HA, classe)
_UNITS: dict[str, tuple[str, str | None]] = {
    "c": ("°C", "temperature"), "°c": ("°C", "temperature"),
    "f": ("°F", "temperature"), "°f": ("°F", "temperature"),
    "%": ("%", None),
    "hpa": ("hPa", "pressure"),
    "w": ("W", "power"), "watt": ("W", "power"),
    "kwh": ("kWh", "energy"),
    "v": ("V", "voltage"),
    "a": ("A", "current"),
    "lux": ("lx", "illuminance"), "lx": ("lx", "illuminance"),
    "hz": ("Hz", "frequency"),
    "m3": ("m³", None), "m³": ("m³", None),
    "mm": ("mm", None), "km/h": ("km/h", None), "m/s": ("m/s", None),
    "db": ("dB", None), "ppm": ("ppm", None), "va": ("VA", None), "l": ("L", None),
}

# Interrupteurs de type capteur : SwitchType (minuscules) -> classe d'appareil binary_sensor
_BINARY_SWITCH_TYPES: dict[str, str | None] = {
    "contact": "opening",
    "door contact": "door",
    "motion sensor": "motion",
    "smoke detector": "smoke",
    "dusk sensor": None,
}
# Interrupteurs commandables
_SWITCH_TYPES = {"on/off", "doorbell", "push on button", "push off button", "x10 siren"}
# États Domoticz considérés comme « arrêt » / « fermé »
_OFF_STATUS = ("off", "closed", "normal")

_DATA_NUMBER = re.compile(r"^\s*-?\d+(?:[.,]\d+)?\s*([^\d\s,;][^,;]*?)?\s*(?:[,;]|$)")


def _unit_from_data(data: Any, humidity_hint: bool = False) -> tuple[str | None, str | None]:
    """Déduit (unité, classe d'appareil) du premier élément du champ Data, ex. '21.5 C, 45 %'."""
    match = _DATA_NUMBER.match(str(data or ""))
    if not match or not match.group(1):
        return None, None
    unit, device_class = _UNITS.get(match.group(1).strip().lower(), (None, None))
    if unit == "%" and humidity_hint:
        device_class = "humidity"
    return unit, device_class


def _decode_levels(device: dict[str, Any]) -> list[str] | None:
    """Noms des niveaux d'un sélecteur (LevelNames est encodé en base64 par Domoticz)."""
    raw = device.get("LevelNames")
    if not raw:
        return None
    try:
        text = base64.b64decode(str(raw), validate=False).decode("utf-8", "replace")
    except (ValueError, TypeError):
        return None
    return parse_levels(text)


def _b64_text(value: Any) -> str:
    """Texte d'un champ encodé en base64 par Domoticz ('' si absent ou illisible)."""
    if not value:
        return ""
    try:
        return base64.b64decode(str(value), validate=False).decode("utf-8", "replace").strip()
    except (ValueError, TypeError):
        return ""


def _switch_actions(device: dict[str, Any]) -> tuple[dict | None, int]:
    """Actions On (StrParam1) et Off (StrParam2) d'un interrupteur ; retourne (actions, non reprises)."""
    actions: dict[str, str] = {}
    skipped = 0
    for key, field in (("on", "StrParam1"), ("off", "StrParam2")):
        url = _b64_text(device.get(field))
        if not url:
            continue
        if valid_action_url(url):
            actions[key] = url
        else:
            skipped += 1  # script:// ou autre : propre à la machine de Domoticz
    return (actions or None), skipped


def _level_actions(device: dict[str, Any], count: int) -> tuple[dict | None, int]:
    """Actions d'un sélecteur (LevelActions) : une par niveau, alignées sur les noms ; pas de limite de nombre."""
    urls: list[str] = []
    skipped = 0
    for part in _b64_text(device.get("LevelActions")).split("|")[:count]:
        part = part.strip()
        if part and not valid_action_url(part):
            skipped += 1
            part = ""
        urls.append(part)
    while urls and not urls[-1]:
        urls.pop()
    return ({"levels": urls} if urls else None), skipped


def _to_level(value: Any) -> int | None:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return None


def device_label(device: dict[str, Any]) -> str:
    """Libellé d'un dispositif pour la liste de sélection."""
    kind = str(device.get("Type", "")).strip()
    sub_type = str(device.get("SubType", "")).strip()
    detail = f"{kind} / {sub_type}" if sub_type and sub_type != kind else kind
    return f"IDX {device.get('idx')} · {str(device.get('Name', '')).strip()} ({detail})"


def map_device(device: dict[str, Any]) -> list[ImportSpec]:
    """Entités à créer pour un dispositif Domoticz (liste vide si le dispositif est inexploitable).

    Chaque entité porte le nom du dispositif Domoticz (device_name), utilisé comme nom d'appareil HA
    à la place de « IDX n ».
    """
    specs = _map_specs(device)
    device_name = str(device.get("Name") or "").strip() or None
    description = str(device.get("Description") or "").strip() or None
    # matériel « Dummy » (interrupteur virtuel) : Domoticz ne fait rien d'autre que l'action
    virtual = device.get("HardwareTypeVal") == 15
    for spec in specs:
        spec.device_name = device_name
        spec.description = description
        if virtual and spec.actions:
            spec.publish_out = False  # inutile de publier sur domoticz/out
    return specs


def _map_specs(device: dict[str, Any]) -> list[ImportSpec]:
    """Association dispositif -> entités (sans le nom d'appareil)."""
    try:
        idx = int(device["idx"])
    except (KeyError, TypeError, ValueError):
        return []
    if idx < 1:
        return []
    name = str(device.get("Name") or "").strip() or f"IDX_{idx}"
    switch_type = str(device.get("SwitchType") or "").strip().lower()
    kind = str(device.get("Type") or "").strip()
    sub_type = str(device.get("SubType") or "").strip()
    status = str(device.get("Status") or "").strip().lower()
    level = _to_level(device.get("LevelInt", device.get("Level")))

    # --- Interrupteurs (Domoticz fournit alors un champ SwitchType) ---------
    if switch_type:
        state = 0 if status.startswith(_OFF_STATUS) else 1
        if switch_type == "selector":
            levels = _decode_levels(device)
            if levels:
                actions, skipped = _level_actions(device, len(levels))
                return [
                    ImportSpec(
                        idx, 1, SELECT, name, levels=levels, value=level,
                        actions=actions, skipped_actions=skipped,
                    )
                ]
            # niveaux illisibles ou hors limites : repli sur un niveau numérique
            return [ImportSpec(idx, 1, NUMBER, name, value=level)]
        if switch_type == "dimmer":
            actions, skipped = _switch_actions(device)
            return [
                ImportSpec(idx, 0, SWITCH, name, value=state, actions=actions, skipped_actions=skipped),
                ImportSpec(idx, 1, NUMBER, f"{name} niveau", value=level),
            ]
        if switch_type in _SWITCH_TYPES:
            actions, skipped = _switch_actions(device)
            return [ImportSpec(idx, 0, SWITCH, name, value=state, actions=actions, skipped_actions=skipped)]
        # contact, détecteurs, volets... : lecture seule par prudence
        return [
            ImportSpec(
                idx, 0, BINARY_SENSOR, name,
                device_class=_BINARY_SWITCH_TYPES.get(switch_type), value=state,
            )
        ]

    # --- Capteurs multi-valeurs connus --------------------------------------
    if kind in _LAYOUTS:
        layout = _LAYOUTS[kind]
        return [
            ImportSpec(
                idx, position, SENSOR,
                f"{name} {suffix}".strip() if suffix else name,
                unit=unit, device_class=device_class,
            )
            for position, (suffix, unit, device_class) in enumerate(layout, start=0)
        ]

    # --- Alerte : indice 0 = texte (svalue), indice 1 = niveau (nvalue) -------
    if sub_type.lower() == "alert":
        return [
            ImportSpec(idx, 0, SENSOR, name),  # texte (svalue)
            ImportSpec(idx, 1, SENSOR, f"{name} niveau"),  # niveau (nvalue)
        ]

    # --- Autres capteurs : une valeur (svalue) à l'indice 0 --------------------
    unit, device_class = _unit_from_data(device.get("Data"), humidity_hint="humid" in kind.lower())
    return [ImportSpec(idx, 0, SENSOR, name, unit=unit, device_class=device_class)]
