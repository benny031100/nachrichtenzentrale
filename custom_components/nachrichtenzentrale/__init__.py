"""Nachrichtenzentrale: ein Ort für alle Benachrichtigungen."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.const import CONF_URL
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.service import async_set_service_schema
from homeassistant.helpers.typing import ConfigType

from .const import (
    ATTR_ANRUF,
    ATTR_ANZAHL,
    ATTR_KATEGORIE,
    ATTR_NACHRICHT,
    ATTR_TAG,
    ATTR_TITEL,
    ATTR_TON,
    ATTR_URL,
    ATTR_WICHTIGKEIT,
    CONF_EMPFAENGER,
    CONF_RUHE_AKTIV,
    DOMAIN,
    PLATFORMS,
    SERVICE_SENDEN,
    SERVICE_VERLAUF,
    WICHTIGKEITEN,
)
from .entity import erwartete_ids
from .zentrale import Zentrale, ZentraleEntry, verlauf_store

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SENDEN_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_KATEGORIE): cv.string,
        vol.Required(ATTR_NACHRICHT): cv.string,
        vol.Optional(ATTR_TITEL): cv.string,
        vol.Optional(ATTR_URL): cv.string,
        vol.Optional(ATTR_WICHTIGKEIT): vol.In(WICHTIGKEITEN),
        vol.Optional(ATTR_TON): cv.string,
        vol.Optional(ATTR_ANRUF, default=False): cv.boolean,
        vol.Optional(ATTR_TAG): cv.string,
    }
)
VERLAUF_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_ANZAHL, default=20): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=500)
        ),
        vol.Optional(ATTR_KATEGORIE): cv.string,
    }
)


def _zentrale(hass: HomeAssistant) -> Zentrale:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    raise ServiceValidationError(
        translation_domain=DOMAIN, translation_key="nicht_eingerichtet"
    )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Aktionen registrieren."""

    async def senden(call: ServiceCall) -> ServiceResponse:
        daten = call.data
        ergebnis = await _zentrale(hass).async_senden(
            daten[ATTR_KATEGORIE],
            daten[ATTR_NACHRICHT],
            titel=daten.get(ATTR_TITEL),
            url=daten.get(ATTR_URL),
            wichtigkeit=daten.get(ATTR_WICHTIGKEIT),
            ton=daten.get(ATTR_TON),
            anruf=daten[ATTR_ANRUF],
            tag=daten.get(ATTR_TAG),
        )
        return ergebnis if call.return_response else None

    async def verlauf(call: ServiceCall) -> ServiceResponse:
        zentrale = _zentrale(hass)
        eintraege: list[Any] = zentrale.verlauf
        if name := call.data.get(ATTR_KATEGORIE):
            titel = zentrale.finde_kategorie(name).title
            eintraege = [e for e in eintraege if e["kategorie"] == titel]
        return {"verlauf": eintraege[: call.data[ATTR_ANZAHL]]}

    hass.services.async_register(
        DOMAIN,
        SERVICE_SENDEN,
        senden,
        schema=SENDEN_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_VERLAUF,
        verlauf,
        schema=VERLAUF_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    return True


@callback
def _aktion_beschreiben(hass: HomeAssistant, zentrale: Zentrale) -> None:
    """Auswahlliste der Kategorien im Automations-Editor aktuell halten."""
    auswahl = {
        "select": {
            "mode": "dropdown",
            "options": [
                {"value": kuerzel, "label": kat.title}
                for kuerzel, kat in sorted(
                    zentrale.kategorien.items(), key=lambda k: k[1].title.casefold()
                )
            ],
        }
    }
    async_set_service_schema(
        hass,
        DOMAIN,
        SERVICE_SENDEN,
        {
            "fields": {
                ATTR_KATEGORIE: {"required": True, "selector": auswahl},
                ATTR_NACHRICHT: {
                    "required": True,
                    "selector": {"text": {"multiline": True}},
                },
                ATTR_TITEL: {"selector": {"text": {}}},
                CONF_URL: {"selector": {"text": {}}},
                ATTR_WICHTIGKEIT: {
                    "selector": {
                        "select": {
                            "options": WICHTIGKEITEN,
                            "translation_key": "wichtigkeit",
                        }
                    }
                },
                ATTR_TON: {"advanced": True, "selector": {"text": {}}},
                ATTR_ANRUF: {"advanced": True, "selector": {"boolean": {}}},
                ATTR_TAG: {"advanced": True, "selector": {"text": {}}},
            }
        },
    )


def _aufbau(entry: ZentraleEntry) -> tuple[Any, ...]:
    """Alles, was ein Neuladen nötig macht. Schalterstellungen gehören nicht dazu."""
    return (
        dict(entry.data),
        {k: v for k, v in entry.options.items() if k != CONF_RUHE_AKTIV},
        {
            sub.subentry_id: (
                sub.title,
                {k: v for k, v in sub.data.items() if k != CONF_EMPFAENGER},
            )
            for sub in entry.subentries.values()
        },
    )


async def async_setup_entry(hass: HomeAssistant, entry: ZentraleEntry) -> bool:
    """Zentrale starten."""
    zentrale = Zentrale(hass, entry)
    await zentrale.async_laden()
    entry.runtime_data = zentrale

    # Schalter von gelöschten Empfängern aufräumen
    registry = er.async_get(hass)
    erwartet = erwartete_ids(zentrale)
    for eintrag in er.async_entries_for_config_entry(registry, entry.entry_id):
        if eintrag.unique_id not in erwartet:
            registry.async_remove(eintrag.entity_id)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _aktion_beschreiben(hass, zentrale)

    aufbau = _aufbau(entry)

    async def geaendert(hass: HomeAssistant, entry: ZentraleEntry) -> None:
        if _aufbau(entry) != aufbau:
            hass.config_entries.async_schedule_reload(entry.entry_id)
        else:
            zentrale.melden()

    entry.async_on_unload(entry.add_update_listener(geaendert))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ZentraleEntry) -> bool:
    """Zentrale beenden."""
    if ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_speichern()
    return ok


async def async_remove_entry(hass: HomeAssistant, entry: ZentraleEntry) -> None:
    """Verlauf mit der Integration löschen."""
    await verlauf_store(hass, entry.entry_id).async_remove()
