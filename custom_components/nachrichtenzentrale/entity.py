"""Gemeinsame Basis der Entitäten."""

from __future__ import annotations

from homeassistant.config_entries import ConfigSubentry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import (
    ART_BARK,
    ART_LAUTSPRECHER,
    CONF_ART,
    CONF_BARK_URL,
    CONF_KUERZEL,
    DOMAIN,
)
from .zentrale import Zentrale


def id_zentrale(zentrale: Zentrale, was: str) -> str:
    """Eindeutige ID einer Entität der Zentrale."""
    return f"{zentrale.entry.entry_id}-{was}"


def id_test(zentrale: Zentrale, empfaenger: str) -> str:
    """Eindeutige ID des Test-Knopfs."""
    return f"{zentrale.entry.entry_id}-test-{empfaenger}"


def erwartete_ids(zentrale: Zentrale) -> set[str]:
    """IDs aller Entitäten, die es gerade geben soll."""
    return {
        id_zentrale(zentrale, "ruhezeit"),
        id_zentrale(zentrale, "letzte_nachricht"),
        *(
            [id_zentrale(zentrale, "bark_server")]
            if zentrale.entry.data.get(CONF_BARK_URL)
            else []
        ),
        *(id_test(zentrale, e) for e in zentrale.empfaenger),
    }


class ZentraleEntity(Entity):
    """Entität der Nachrichtenzentrale."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, zentrale: Zentrale, sub: ConfigSubentry | None = None) -> None:
        """Gerät zuordnen: Zentrale oder Empfänger."""
        self.zentrale = zentrale
        entry_id = zentrale.entry.entry_id
        if sub is None:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, entry_id)},
                name="Nachrichtenzentrale",
                entry_type=DeviceEntryType.SERVICE,
            )
            return
        modell = {ART_BARK: "Bark", ART_LAUTSPRECHER: "Lautsprecher"}.get(
            sub.data[CONF_ART], "Home-Assistant-App"
        )
        self._attr_device_info = DeviceInfo(
            identifiers={
                (DOMAIN, f"{entry_id}-{sub.subentry_type}-{sub.data[CONF_KUERZEL]}")
            },
            name=zentrale.anzeige(sub),
            model=modell,
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Bei Änderungen aktualisieren."""
        self.async_on_remove(self.zentrale.listen(self.async_write_ha_state))
