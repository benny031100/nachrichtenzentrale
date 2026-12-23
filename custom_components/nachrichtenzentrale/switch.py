"""Schalter für die Ruhezeit."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_RUHE_AKTIV, CONF_RUHE_BIS, CONF_RUHE_VON
from .entity import ZentraleEntity, id_zentrale
from .zentrale import Zentrale, ZentraleEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZentraleEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Schalter anlegen."""
    async_add_entities([RuhezeitSchalter(entry.runtime_data)])


class RuhezeitSchalter(ZentraleEntity, SwitchEntity):
    """Ruhezeit insgesamt ein- oder ausschalten."""

    _attr_translation_key = "ruhezeit"

    def __init__(self, zentrale: Zentrale) -> None:
        """Initialisieren."""
        super().__init__(zentrale)
        self._attr_unique_id = id_zentrale(zentrale, "ruhezeit")

    @property
    def is_on(self) -> bool:
        """Ist die Ruhezeit eingeschaltet?"""
        return bool(self.zentrale.option(CONF_RUHE_AKTIV))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Uhrzeiten anzeigen."""
        return {
            "von": self.zentrale.option(CONF_RUHE_VON)[:5],
            "bis": self.zentrale.option(CONF_RUHE_BIS)[:5],
        }

    def _setze(self, an: bool) -> None:
        self.zentrale.setze_optionen(**{CONF_RUHE_AKTIV: an})

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Einschalten."""
        self._setze(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Ausschalten."""
        self._setze(False)
