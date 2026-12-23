"""Sensor: Ist der Bark-Server erreichbar?"""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_BARK_URL
from .entity import ZentraleEntity, id_zentrale
from .zentrale import Zentrale, ZentraleEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZentraleEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Sensor nur anlegen, wenn ein Bark-Server eingetragen ist."""
    if entry.data.get(CONF_BARK_URL):
        async_add_entities([BarkServer(entry.runtime_data)])


class BarkServer(ZentraleEntity, BinarySensorEntity):
    """Verbindung zum Bark-Server."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "bark_server"
    _unrecorded_attributes = frozenset({"geprueft", "antwortzeit"})

    def __init__(self, zentrale: Zentrale) -> None:
        """Initialisieren."""
        super().__init__(zentrale)
        self._attr_unique_id = id_zentrale(zentrale, "bark_server")

    @property
    def is_on(self) -> bool | None:
        """Hat der Server zuletzt geantwortet?"""
        return self.zentrale.bark["erreichbar"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Wann geprüft, wie schnell und welcher Fehler."""
        return {k: v for k, v in self.zentrale.bark.items() if k != "erreichbar"}
