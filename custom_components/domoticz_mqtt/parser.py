"""Analyse des trames Domoticz (domoticz/in) et construction des trames domoticz/out.

Ce module est volontairement indépendant de Home Assistant afin de pouvoir
être testé seul (voir tests/test_parser.py).
"""
from __future__ import annotations

import json
import math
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
    # nvalue 0/1 avec un svalue « 0 » : interrupteur On/Off de Domoticz (svalue = remplissage) ou capteur
    # dont la valeur mesurée est 0 ; le hub tranche selon les entités déjà connues (voir DomoticzHub)
    switch_candidate: int | None = None
    # nvalue 0 accompagné d'un svalue : l'indice 0 (nvalue) est remis à 0 s'il existe déjà
    reset_sub0: bool = False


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


def _values_from_switchlight(frame: dict[str, Any]) -> list[ParsedValue]:
    """Trame {"command":"switchlight","switchcmd":...} (état d'un interrupteur)."""
    switchcmd = str(frame.get("switchcmd", "")).strip().lower()
    if switchcmd == "on":
        return [ParsedValue(0, KIND_BINARY, 1)]
    if switchcmd == "off":
        return [ParsedValue(0, KIND_BINARY, 0)]
    if switchcmd == "set level":
        level = _to_number(str(frame.get("level", "")))
        if level is not None:
            return [ParsedValue(1, KIND_SENSOR, level)]
    return []  # Toggle, Stop... : état inconnu, on ignore


def _values_from_udevice(frame: dict[str, Any]) -> list[ParsedValue]:
    """Trame standard {"idx":..,"nvalue":..,"svalue":..}."""
    nvalue = _to_int(frame.get("nvalue"))
    raw_svalue = frame.get("svalue", frame.get("svalue1", ""))
    svalue = "" if raw_svalue is None else str(raw_svalue).strip()
    if nvalue is None and not svalue:
        return []
    nvalue = nvalue or 0

    parts = [part.strip() for part in svalue.split(";")]
    if not any(parts):  # ex. "" ou ";;" -> pas de svalue exploitable
        svalue = ""

    values: list[ParsedValue] = []
    if not svalue:
        # nvalue seul : 0/1 -> binary_sensor, autre valeur -> sensor numérique
        if nvalue in (0, 1):
            values.append(ParsedValue(0, KIND_BINARY, nvalue))
        else:
            values.append(ParsedValue(0, KIND_SENSOR, nvalue))
        return values

    if nvalue != 0:
        # alerte : indice 0 = niveau numérique (nvalue), indices suivants = svalue
        values.append(ParsedValue(0, KIND_SENSOR, nvalue))
    for position, part in enumerate(parts, start=1):
        if not part:
            continue
        number = _to_number(part)
        values.append(ParsedValue(position, KIND_SENSOR, part if number is None else number))
    return values


def _switch_hints(frame: dict[str, Any]) -> tuple[int | None, bool]:
    """Indices pour les trames {"nvalue":..,"svalue":..} : (candidat interrupteur On/Off, remise à 0 de l'indice 0).

    - nvalue 0 ou 1 et un seul svalue numériquement nul ("0") : c'est le profil d'un interrupteur On/Off de
      Domoticz (svalue sert de remplissage) ; retourne nvalue.
    - nvalue 0 avec un autre svalue : l'indice 0 (alerte) doit repasser à 0 s'il existe.
    """
    nvalue = _to_int(frame.get("nvalue")) or 0
    raw = frame.get("svalue", frame.get("svalue1", ""))
    parts = [part.strip() for part in ("" if raw is None else str(raw)).split(";") if part.strip()]
    if not parts:
        return None, False
    if nvalue in (0, 1) and len(parts) == 1 and _to_number(parts[0]) == 0:
        return nvalue, False
    return None, nvalue == 0


def parse_frame(payload: str | bytes | dict[str, Any]) -> ParsedFrame | None:
    """Analyse une trame domoticz/in. Retourne None si elle est inexploitable."""
    if isinstance(payload, (bytes, bytearray)):
        payload = payload.decode("utf-8", "replace")
    if isinstance(payload, str):
        try:
            frame = json.loads(payload)
        except ValueError:
            return None
    else:
        frame = payload
    if not isinstance(frame, dict):
        return None

    idx = _to_int(frame.get("idx"))
    if idx is None or idx < 1:
        return None

    command = str(frame.get("command", "")).strip().lower()
    if command == "switchlight":
        values = _values_from_switchlight(frame)
    elif command in ("", "udevice"):
        values = _values_from_udevice(frame)
    else:
        return None  # getdeviceinfo, switchscene, addlogmessage... : non gérés
    if not values:
        return None

    battery = _to_int(frame.get("Battery", frame.get("battery")))
    if battery == 255:  # convention Domoticz : 255 = pas de batterie
        battery = None
    rssi = _to_int(frame.get("RSSI", frame.get("rssi")))
    switch_candidate, reset_sub0 = _switch_hints(frame) if command in ("", "udevice") else (None, False)
    return ParsedFrame(
        idx=idx, values=values, battery=battery, rssi=rssi,
        switch_candidate=switch_candidate, reset_sub0=reset_sub0,
    )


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
