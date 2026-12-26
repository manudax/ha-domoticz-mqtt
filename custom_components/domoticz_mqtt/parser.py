"""Analyse des trames Domoticz (domoticz/in) et construction des trames domoticz/out.

Ce module est volontairement indépendant de Home Assistant afin de pouvoir
être testé seul (voir tests/test_parser.py).
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from typing import Any

KIND_BINARY = "binary"  # valeur 0/1 issue de nvalue -> binary_sensor
KIND_SENSOR = "sensor"  # valeur numérique ou texte -> sensor


@dataclass
class ParsedValue:
    """Une valeur extraite d'une trame : indice (0 = nvalue), nature et valeur."""

    sub: int
    kind: str
    value: int | float | str


@dataclass
class ParsedFrame:
    """Résultat de l'analyse d'une trame domoticz/in."""

    idx: int
    values: list[ParsedValue] = field(default_factory=list)
    battery: int | None = None
    rssi: int | None = None
    # indice de l'entité qui porte nvalue quand svalue contient des valeurs : si nvalue vaut 0, cette entité
    # (alerte, niveau...) est remise à 0 pour autant qu'elle existe déjà
    reset_sub: int | None = None
    # switchlight Toggle : inverse l'état déjà connu de l'indice 0 (ignoré si l'état est inconnu)
    toggle: bool = False


def make_key(idx: int, sub: int) -> str:
    """Clé interne d'une entité, ex. '10_1'."""
    return f"{idx}_{sub}"


def default_name(idx: int, sub: int) -> str:
    """Nom par défaut d'une entité, ex. 'IDX_10_1'."""
    return f"IDX_{idx}_{sub}"


def _to_int(value: Any) -> int | None:
    """Convertit une valeur en entier, None si impossible."""
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError, OverflowError):
        return None


def _to_number(text: str) -> int | float | None:
    """Convertit un texte en nombre (virgule décimale acceptée), None sinon."""
    try:
        number = float(text.strip().replace(",", "."))
    except (ValueError, OverflowError):
        return None
    if not math.isfinite(number):  # refuse 'nan' et 'inf'
        return None
    return int(number) if number.is_integer() else number


def _values_from_switchlight(frame: dict[str, Any]) -> tuple[list[ParsedValue], bool]:
    """Trame {"command":"switchlight","switchcmd":...} : retourne (valeurs, bascule Toggle)."""
    switchcmd = str(frame.get("switchcmd", "")).strip().lower()
    if switchcmd == "on":
        return [ParsedValue(0, KIND_BINARY, 1)], False
    if switchcmd == "off":
        return [ParsedValue(0, KIND_BINARY, 0)], False
    if switchcmd == "toggle":
        return [], True
    if switchcmd == "set level":
        level = _to_number(str(frame.get("level", "")))
        if level is not None:
            return [ParsedValue(1, KIND_SENSOR, level)], False
    return [], False  # Stop... : ignoré


def _color_text(frame: dict[str, Any]) -> str | None:
    """Couleur d'une trame setcolbrightnessvalue en texte : '#RRGGBB' ou 'hue 274'."""
    hex_value = str(frame.get("hex") or "").strip().lstrip("#")
    if re.fullmatch(r"[0-9A-Fa-f]{6}", hex_value):
        return "#" + hex_value.upper()
    color = frame.get("color")
    if isinstance(color, dict):
        try:
            red, green, blue = (max(0, min(255, int(color[key]))) for key in ("r", "g", "b"))
            return f"#{red:02X}{green:02X}{blue:02X}"
        except (KeyError, TypeError, ValueError):
            pass
    hue = _to_number(str(frame.get("hue", "")))
    return None if hue is None else f"hue {hue}"


def _values_from_color(frame: dict[str, Any]) -> list[ParsedValue]:
    """Trame setcolbrightnessvalue : luminosité -> indice 1 (comme Set Level), couleur -> indice 2 (texte)."""
    values: list[ParsedValue] = []
    brightness = _to_number(str(frame.get("brightness", "")))
    if brightness is not None:
        values.append(ParsedValue(1, KIND_SENSOR, brightness))
    color = _color_text(frame)
    if color is not None:
        values.append(ParsedValue(2, KIND_SENSOR, color))
    return values


def _values_from_udevice(frame: dict[str, Any]) -> tuple[list[ParsedValue], int | None]:
    """Trame standard {"idx":..,"nvalue":..,"svalue":..} : retourne (valeurs, indice de nvalue à remettre à 0).

    Règles de découverte, volontairement simples (tout est créé en capteur, le type se change ensuite
    dans l'interface) et sans changement d'indice d'une trame à l'autre :
    - svalue vide, ou « 0 » avec nvalue 0/1 (interrupteur On/Off de Domoticz : svalue sert de remplissage) :
      IDX_x_0 = nvalue ;
    - sinon les valeurs de svalue (séparées par ;) vont dans IDX_x_0, IDX_x_1... ; nvalue, quand il est non nul,
      va dans l'indice qui suit la dernière valeur de svalue (alerte, humidité de Domoticz...).
    """
    nvalue = _to_int(frame.get("nvalue"))
    raw_svalue = frame.get("svalue", frame.get("svalue1", ""))
    svalue = "" if raw_svalue is None else str(raw_svalue).strip()
    if nvalue is None and not svalue:
        return [], None
    nvalue = nvalue or 0

    parts = [part.strip() for part in svalue.split(";")]
    real = [part for part in parts if part]
    if not real or (nvalue in (0, 1) and len(real) == 1 and _to_number(real[0]) == 0):
        return [ParsedValue(0, KIND_SENSOR, nvalue)], None

    values: list[ParsedValue] = []
    for position, part in enumerate(parts):
        if part:
            number = _to_number(part)
            values.append(ParsedValue(position, KIND_SENSOR, part if number is None else number))
    nvalue_sub = len(parts)
    if nvalue != 0:
        values.append(ParsedValue(nvalue_sub, KIND_SENSOR, nvalue))
    return values, (nvalue_sub if nvalue == 0 else None)


def _load_frame(payload: str | bytes | dict[str, Any]) -> dict[str, Any] | None:
    """Décode une trame JSON (texte, octets ou dictionnaire) ; None si ce n'est pas un objet JSON."""
    if isinstance(payload, (bytes, bytearray)):
        payload = payload.decode("utf-8", "replace")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            return None
    return payload if isinstance(payload, dict) else None


def parse_frame(payload: str | bytes | dict[str, Any]) -> ParsedFrame | None:
    """Analyse une trame domoticz/in. Retourne None si elle ne concerne aucune entité."""
    frame = _load_frame(payload)
    if frame is None:
        return None
    idx = _to_int(frame.get("idx"))
    if idx is None or idx < 1:
        return None

    command = str(frame.get("command", "")).strip().lower()
    toggle = False
    reset_sub: int | None = None
    if command == "switchlight":
        values, toggle = _values_from_switchlight(frame)
    elif command == "setcolbrightnessvalue":
        values = _values_from_color(frame)
    elif command in ("", "udevice"):
        values, reset_sub = _values_from_udevice(frame)
    else:
        return None  # scènes, variables, notifications... : voir parse_command
    if not values and not toggle:
        return None

    battery = _to_int(frame.get("Battery", frame.get("battery")))
    if battery == 255:  # convention Domoticz : 255 = pas de batterie
        battery = None
    rssi = _to_int(frame.get("RSSI", frame.get("rssi")))
    return ParsedFrame(
        idx=idx, values=values, battery=battery, rssi=rssi, reset_sub=reset_sub, toggle=toggle,
    )


# Commandes Domoticz sans entité : transmises à Home Assistant comme événement (champs conservés par commande)
_EVENT_FIELDS: dict[str, tuple[str, ...]] = {
    "switchscene": ("idx", "switchcmd"),
    "setuservariable": ("idx", "value"),
    "customevent": ("event", "data"),
    "sendnotification": (
        "idx", "name", "subject", "body", "subsystem", "subsystems", "extradata", "priority", "sound",
    ),
    "addlogmessage": ("message",),
}


def parse_command(payload: str | bytes | dict[str, Any]) -> dict[str, Any] | None:
    """Commande Domoticz sans entité (scène, variable, événement, notification, journal) -> données d'événement."""
    frame = _load_frame(payload)
    if frame is None:
        return None
    command = str(frame.get("command", "")).strip().lower()
    fields = _EVENT_FIELDS.get(command)
    if fields is None:
        return None
    data: dict[str, Any] = {"command": command}
    for key in fields:
        value = frame.get(key)
        if isinstance(value, (str, int, float, bool)):
            data[key] = value
    return data


def build_switch_frame(idx: int, on: bool) -> dict[str, Any]:
    """Trame domoticz/out pour un interrupteur : {"idx":106,"nvalue":1}."""
    return {"idx": idx, "nvalue": 1 if on else 0}


def build_level_frame(idx: int, level: int) -> dict[str, Any]:
    """Trame domoticz/out pour un niveau : {"idx":435,"nvalue":2,"svalue1":"20"}."""
    level = max(0, int(level))
    return {"idx": idx, "nvalue": 2 if level > 0 else 0, "svalue1": str(level)}


# ----------------------------------------------------------------------
# Interrupteur sélecteur : niveaux Domoticz 0, 10, 20, ... (pas de 10)
# ----------------------------------------------------------------------
LEVEL_STEP = 10
MAX_LEVEL_NAMES = 100  # Domoticz n'impose pas de nombre fixe de niveaux : simple limite de sécurité


def parse_levels(text: Any) -> list[str] | None:
    """Analyse 'Off|Niveau1|Niveau2' -> liste de noms ; None si invalide (au moins 2 noms uniques non vides, 100 au plus)."""
    if not text:
        return None
    names = [name.strip() for name in str(text).split("|")]
    if not 2 <= len(names) <= MAX_LEVEL_NAMES or any(not n for n in names) or len(set(names)) != len(names):
        return None
    return names


def level_to_option(levels: list[str], value: Any) -> str | None:
    """Niveau numérique reçu (0, 10, 20...) -> nom du niveau, None si hors liste."""
    if not isinstance(value, (int, float)) or value < 0 or value % LEVEL_STEP != 0:
        return None
    position = int(value) // LEVEL_STEP
    return levels[position] if position < len(levels) else None


def option_to_level(levels: list[str], option: str) -> int:
    """Nom du niveau -> niveau numérique Domoticz (0, 10, 20...)."""
    return levels.index(option) * LEVEL_STEP
