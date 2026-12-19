"""Plateforme sensor : valeurs numériques ou texte issues de svalue / nvalue."""
from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)

from .const import TYPE_SENSOR
from .entity import DomoticzEntity, setup_platform_entities

# Classes dont la valeur est un compteur cumulatif
_TOTAL_CLASSES = {SensorDeviceClass.ENERGY, SensorDeviceClass.GAS, SensorDeviceClass.WATER}

# Classe d'appareil déduite d'une unité sans ambiguïté (« % » est volontairement absent : humidité, batterie...)
_UNIT_TO_CLASS = {
    "°C": "temperature", "°F": "temperature", "hPa": "pressure", "W": "power", "kW": "power",
    "kWh": "energy", "V": "voltage", "A": "current", "lx": "illuminance", "Hz": "frequency",
}
# Unité par défaut d'une classe d'appareil quand aucune unité n'est définie (HA l'exige pour ces classes)
_CLASS_TO_UNIT = {
    "temperature": "°C", "humidity": "%", "pressure": "hPa", "power": "W", "energy": "kWh",
    "voltage": "V", "current": "A", "illuminance": "lx", "frequency": "Hz", "battery": "%",
    "carbon_dioxide": "ppm",
}
_STATE_CLASSES = {
    "measurement": SensorStateClass.MEASUREMENT,
    "total": SensorStateClass.TOTAL,
    "total_increasing": SensorStateClass.TOTAL_INCREASING,
}


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Initialise la plateforme sensor."""
    setup_platform_entities(hass, entry, async_add_entities, TYPE_SENSOR, DomoticzSensor)


class DomoticzSensor(DomoticzEntity, SensorEntity):
    """Capteur Domoticz (une valeur d'une trame)."""

    _domain = "sensor"

    def __init__(self, hub, key) -> None:
        super().__init__(hub, key)
        cfg = hub.entities[key]
        unit = cfg.get("unit") or None
        try:
            device_class = SensorDeviceClass(cfg["device_class"]) if cfg.get("device_class") else None
        except ValueError:
            device_class = None  # classe inconnue pour un sensor : ignorée
        if device_class is None and unit in _UNIT_TO_CLASS:
            device_class = SensorDeviceClass(_UNIT_TO_CLASS[unit])  # ex. °C -> temperature
        if device_class is not None and unit is None:
            unit = _CLASS_TO_UNIT.get(device_class.value)
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        # comme un capteur Tasmota : un enregistrement à chaque trame, même si la valeur est identique
        self._attr_force_update = bool(cfg.get("force_update", True))

        # classe d'état : choix explicite, « none » pour aucune, sinon automatique
        choice = cfg.get("state_class")
        if choice == "none":
            pass
        elif choice in _STATE_CLASSES:
            self._attr_state_class = _STATE_CLASSES[choice]
        elif device_class or unit:
            self._attr_state_class = (
                SensorStateClass.TOTAL_INCREASING
                if device_class in _TOTAL_CLASSES
                else SensorStateClass.MEASUREMENT
            )

    @property
    def native_value(self):
        value = self._value
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return value
        # un texte est refusé par HA dès qu'une unité ou une classe est définie
        if self._attr_native_unit_of_measurement or self._attr_device_class:
            return None
        return str(value)[:255]  # limite d'un état HA : 255 caractères
