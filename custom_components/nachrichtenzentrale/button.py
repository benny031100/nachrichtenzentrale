"""Test-Knopf pro Empfänger."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_KUERZEL
from .entity import ZentraleEntity, id_test
from .zentrale import Zentrale, ZentraleEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZentraleEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Knöpfe anlegen."""
    zentrale = entry.runtime_data
    for empf in zentrale.empfaenger.values():
        async_add_entities(
            [TestKnopf(zentrale, empf)], config_subentry_id=empf.subentry_id
        )


class TestKnopf(ZentraleEntity, ButtonEntity):
    """Schickt eine Testnachricht."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "test"

    def __init__(self, zentrale: Zentrale, empf: ConfigSubentry) -> None:
        """Initialisieren."""
        super().__init__(zentrale, empf)
        self._empfaenger = empf.data[CONF_KUERZEL]
        self._attr_unique_id = id_test(zentrale, self._empfaenger)

    async def async_press(self) -> None:
        """Testnachricht verschicken."""
        await self.zentrale.async_test(self._empfaenger)
