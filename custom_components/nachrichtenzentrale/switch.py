"""Schalter: welche Kategorie geht an welchen Empfänger."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_KUERZEL, CONF_RUHE_AKTIV, CONF_RUHE_BIS, CONF_RUHE_VON
from .entity import ZentraleEntity, id_schalter, id_zentrale
from .zentrale import Zentrale, ZentraleEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZentraleEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Schalter anlegen."""
    zentrale = entry.runtime_data
    async_add_entities([RuhezeitSchalter(zentrale)])
    for kat in zentrale.kategorien.values():
        async_add_entities(
            [
                KategorieSchalter(zentrale, kat, empf)
                for empf in zentrale.empfaenger.values()
            ],
            config_subentry_id=kat.subentry_id,
        )


class KategorieSchalter(ZentraleEntity, SwitchEntity):
    """Eine Kategorie für einen Empfänger."""

    _attr_translation_key = "empfaenger"

    def __init__(
        self, zentrale: Zentrale, kat: ConfigSubentry, empf: ConfigSubentry
    ) -> None:
        """Initialisieren."""
        super().__init__(zentrale, kat)
        self._kategorie = kat.data[CONF_KUERZEL]
        self._empfaenger = empf.data[CONF_KUERZEL]
        self._attr_name = empf.title
        self._attr_unique_id = id_schalter(zentrale, self._kategorie, self._empfaenger)

    @property
    def is_on(self) -> bool:
        """Bekommt der Empfänger diese Kategorie?"""
        return self.zentrale.ist_aktiv(self._kategorie, self._empfaenger)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Einschalten."""
        self.zentrale.setze(self._kategorie, self._empfaenger, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Ausschalten."""
        self.zentrale.setze(self._kategorie, self._empfaenger, False)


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
        entry = self.zentrale.entry
        self.hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_RUHE_AKTIV: an}
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Einschalten."""
        self._setze(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Ausschalten."""
        self._setze(False)
