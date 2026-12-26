"""Constantes de l'intégration Domoticz MQTT."""
from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "domoticz_mqtt"
VERSION = "V0.1.14"  # à incrémenter à chaque nouvelle proposition de code

CONF_TOPIC_IN = "topic_in"
CONF_TOPIC_OUT = "topic_out"
DEFAULT_TOPIC_IN = "domoticz/in"
DEFAULT_TOPIC_OUT = "domoticz/out"

# Types d'entités possibles (valeur = domaine HA) et libellés affichés
TYPE_SENSOR = "sensor"
TYPE_BINARY_SENSOR = "binary_sensor"
TYPE_SWITCH = "switch"
TYPE_NUMBER = "number"
TYPE_SELECT = "select"
ENTITY_TYPES = {
    TYPE_SENSOR: "Capteur (sensor)",
    TYPE_BINARY_SENSOR: "Capteur binaire (binary_sensor)",
    TYPE_SWITCH: "Interrupteur commandable (switch)",
    TYPE_NUMBER: "Niveau commandable (number)",
    TYPE_SELECT: "Interrupteur sélecteur (select)",
}

# Types proposables lors de l'ajout manuel d'une entité
MANUAL_TYPES = [TYPE_SWITCH, TYPE_SELECT]

CONF_IDX = "idx"
CONF_DEVICE_NAME = "device_name"  # nom de l'appareil (ligne du tableau de l'intégration)
# actions HTTP (reprise des actions de Domoticz), publication sur domoticz/out et description
CONF_ACTION_ON = "action_on"
CONF_ACTION_OFF = "action_off"
CONF_ACTION_LEVELS = "action_levels"
CONF_PUBLISH_OUT = "publish_out"
CONF_DESCRIPTION = "description"

# Import depuis Domoticz
CONF_IMPORT = "import"  # dans les options : URL / utilisateur / mot de passe de Domoticz mémorisés
CONF_AUTO_DISCOVERY = "auto_discovery"  # option : créer les entités à la réception d'une trame (défaut : oui)
CONF_PENDING_IMPORT = "pending_import"  # données de l'entrée : import préparé à l'installation, appliqué au démarrage
CONF_IMPORT_MODE = "import_mode"  # aucune / tout / sélection
CONF_OVERWRITE = "overwrite"
CONF_DEVICES = "devices"
MODE_NONE = "aucune"
MODE_ALL = "tout"
MODE_SELECTION = "selection"
CONF_LEVELS = "levels"  # noms des niveaux d'un sélecteur, séparés par |

PLATFORMS = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.SELECT,
]

STORAGE_VERSION = 1
SAVE_DELAY = 10  # secondes entre deux sauvegardes groupées du registre

# Classes d'appareil proposées dans l'interface (validées à l'usage selon la plateforme)
DEVICE_CLASS_NONE = "none"
DEVICE_CLASSES = [
    DEVICE_CLASS_NONE,
    "temperature", "humidity", "pressure", "power", "energy", "voltage",
    "current", "battery", "illuminance", "carbon_dioxide", "frequency",
    "motion", "door", "window", "opening", "smoke", "moisture", "presence",
    "problem", "occupancy", "connectivity",
]

# Unités proposées (la saisie libre reste possible) : une unité fait tracer une courbe par HA
UNITS = [
    "°C", "°F", "%", "hPa", "W", "kW", "kWh", "V", "A", "VA", "Hz",
    "lx", "ppm", "dB", "m³", "L", "mm", "km/h", "m/s",
]

# Réglages d'une courbe, comme la déclaration d'un capteur Tasmota dans HA : unité, classe d'appareil,
# classe d'état (statistiques) et force_update (un enregistrement à chaque mesure, même identique)
CONF_STATE_CLASS = "state_class"
CONF_FORCE_UPDATE = "force_update"
CONF_PRESET = "preset"
STATE_CLASS_AUTO = "auto"
STATE_CLASSES = {
    STATE_CLASS_AUTO: "Automatique (mesure si une unité ou une classe est définie)",
    "measurement": "Mesure (measurement)",
    "total": "Total (total)",
    "total_increasing": "Total croissant (compteur)",
    "none": "Aucune",
}
# Modèles « type de mesure » : (libellé, unité, classe d'appareil, classe d'état)
CURVE_PRESETS = {
    "temperature": ("Température (°C · temperature · mesure)", "°C", "temperature", "measurement"),
    "humidity": ("Humidité (% · humidity · mesure)", "%", "humidity", "measurement"),
    "pressure": ("Pression (hPa · pressure · mesure)", "hPa", "pressure", "measurement"),
    "power": ("Puissance (W · power · mesure)", "W", "power", "measurement"),
    "energy": ("Énergie (kWh · energy · total croissant)", "kWh", "energy", "total_increasing"),
    "voltage": ("Tension (V · voltage · mesure)", "V", "voltage", "measurement"),
    "current": ("Courant (A · current · mesure)", "A", "current", "measurement"),
    "illuminance": ("Éclairement (lx · illuminance · mesure)", "lx", "illuminance", "measurement"),
}

# Événement Home Assistant déclenché par les commandes Domoticz qui n'ont pas d'entité (scènes, variables...)
EVENT_COMMAND = "domoticz_mqtt_command"

SERVICE_SEND_COMMAND = "send_command"


def signal_new(entry_id: str) -> str:
    """Signal envoyé quand une nouvelle entité est découverte."""
    return f"{DOMAIN}_new_{entry_id}"


def signal_update(entry_id: str, key: str) -> str:
    """Signal envoyé quand la valeur d'une entité change."""
    return f"{DOMAIN}_update_{entry_id}_{key}"
