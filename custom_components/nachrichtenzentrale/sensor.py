"""Sensor mit der letzten Nachricht und dem Verlauf."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .entity import ZentraleEntity, id_zentrale
from .zentrale import Zentrale, ZentraleEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZentraleEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Sensor anlegen."""
    async_add_entities([LetzteNachricht(entry.runtime_data)])


class LetzteNachricht(ZentraleEntity, SensorEntity):
    """Zeitpunkt der letzten Nachricht, Verlauf in den Attributen."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_translation_key = "letzte_nachricht"
    _unrecorded_attributes = frozenset({"verlauf"})

    def __init__(self, zentrale: Zentrale) -> None:
        """Initialisieren."""
        super().__init__(zentrale)
        self._attr_unique_id = id_zentrale(zentrale, "letzte_nachricht")

    @property
    def native_value(self) -> datetime | None:
        """Zeitpunkt der letzten Nachricht."""
        if not self.zentrale.verlauf:
            return None
        return dt_util.parse_datetime(self.zentrale.verlauf[0]["zeit"])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Letzte Nachricht und die 20 neuesten Einträge."""
        verlauf = self.zentrale.verlauf
        letzte = verlauf[0] if verlauf else {}
        return {
            "name": letzte.get("name"),
            "titel": letzte.get("titel"),
            "status": letzte.get("status"),
            "verlauf": [
                {k: v for k, v in eintrag.items() if k != "erneut"}
                for eintrag in verlauf[:20]
            ],
        }
