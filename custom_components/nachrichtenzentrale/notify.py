"""Jede Kategorie auch als normale Benachrichtigungs-Entität."""

from __future__ import annotations

from homeassistant.components.notify import NotifyEntity, NotifyEntityFeature
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_KUERZEL
from .entity import ZentraleEntity, id_kategorie
from .zentrale import Zentrale, ZentraleEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZentraleEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Entitäten anlegen."""
    zentrale = entry.runtime_data
    for kat in zentrale.kategorien.values():
        async_add_entities(
            [KategorieNotify(zentrale, kat)], config_subentry_id=kat.subentry_id
        )


class KategorieNotify(ZentraleEntity, NotifyEntity):
    """Nachrichten an eine Kategorie über notify.send_message."""

    _attr_name = None
    _attr_supported_features = NotifyEntityFeature.TITLE

    def __init__(self, zentrale: Zentrale, kat: ConfigSubentry) -> None:
        """Initialisieren."""
        super().__init__(zentrale, kat)
        self._kategorie = kat.data[CONF_KUERZEL]
        self._attr_unique_id = id_kategorie(zentrale, self._kategorie)

    async def async_send_message(self, message: str, title: str | None = None) -> None:
        """Nachricht verschicken."""
        await self.zentrale.async_senden(self._kategorie, message, titel=title)
