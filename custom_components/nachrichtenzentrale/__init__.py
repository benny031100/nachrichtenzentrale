"""Nachrichtenzentrale: ein Ort für alle Benachrichtigungen."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components.http import StaticPathConfig
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration
from homeassistant.util import slugify

from .const import (
    ACTIVE,
    ANWESEND_JEMAND,
    ATTR_ANRUF,
    ATTR_ANZAHL,
    ATTR_KATEGORIE,
    ATTR_MELDUNG,
    ATTR_NACHRICHT,
    ATTR_TAG,
    ATTR_TITEL,
    ATTR_TON,
    ATTR_URL,
    ATTR_WERTE,
    ATTR_WICHTIGKEIT,
    CONF_ANWESENHEIT,
    CONF_AUSLOESER,
    CONF_ERSATZ,
    CONF_KUERZEL,
    CONF_MELDUNGEN,
    CONF_NUR_ZUHAUSE,
    CONF_PERSON,
    CONF_RUHE_AKTIV,
    CONF_SCHNELL,
    CONF_STANDARD_EMPFAENGER,
    CONF_USER,
    CONF_WICHTIGKEIT,
    DOMAIN,
    PLATFORMS,
    SERVICE_SENDEN,
    SERVICE_VERLAUF,
    STANDARD_MELDUNG,
    SUB_EMPFAENGER,
    SUB_KATEGORIE,
    WICHTIGKEITEN,
)
from .entity import erwartete_ids
from .icons import IconView
from .quellen import ALLGEMEIN, schluessel
from .websocket_api import async_registrieren
from .zentrale import (
    Zentrale,
    ZentraleEntry,
    geladene_zentrale,
    subentries,
    verlauf_store,
)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SENDEN_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_MELDUNG): cv.string,
        vol.Optional(ATTR_KATEGORIE): cv.string,
        vol.Optional(ATTR_NACHRICHT, default=""): cv.string,
        vol.Optional(ATTR_TITEL): cv.string,
        vol.Optional(ATTR_WERTE): dict,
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
        vol.Optional(ATTR_MELDUNG): cv.string,
        vol.Optional(ATTR_KATEGORIE): cv.string,
    }
)


OHNE_NEULADEN = (
    CONF_RUHE_AKTIV,
    CONF_MELDUNGEN,
    CONF_STANDARD_EMPFAENGER,
    CONF_AUSLOESER,
    CONF_SCHNELL,
)
KARTE_URL = f"/{DOMAIN}/karte.js"


def _zentrale(hass: HomeAssistant) -> Zentrale:
    if zentrale := geladene_zentrale(hass):
        return zentrale
    raise ServiceValidationError(
        translation_domain=DOMAIN, translation_key="nicht_eingerichtet"
    )


async def _karte_anmelden(hass: HomeAssistant) -> None:
    """Dashboard-Karte ausliefern und in der Oberfläche laden."""
    await hass.http.async_register_static_paths(
        [StaticPathConfig(KARTE_URL, str(Path(__file__).parent / "www/karte.js"), True)]
    )
    if "frontend" in hass.config.components:
        from homeassistant.components.frontend import add_extra_js_url  # noqa: PLC0415

        # Die Version in der Adresse umgeht alte Stände im Zwischenspeicher.
        version = (await async_get_integration(hass, DOMAIN)).version
        add_extra_js_url(hass, f"{KARTE_URL}?v={version}")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Aktionen registrieren."""

    async def senden(call: ServiceCall) -> ServiceResponse:
        daten = call.data
        zentrale = _zentrale(hass)
        # Löst eine Zustandsänderung die Automation aus, stellt Home Assistant das
        # Ereignis „Automation gestartet“ hinten an. Ohne diese Pause käme der Aufruf
        # davor an und ließe sich keiner Automation zuordnen.
        await asyncio.sleep(0)
        meldung = daten.get(ATTR_MELDUNG) or daten.get(ATTR_KATEGORIE)
        ergebnis = await zentrale.async_senden(
            daten[ATTR_NACHRICHT],
            meldung=meldung,
            quelle=zentrale.quellen.zu_kontext(call.context, meldung),
            titel=daten.get(ATTR_TITEL),
            werte=daten.get(ATTR_WERTE),
            url=daten.get(ATTR_URL),
            wichtigkeit=daten.get(ATTR_WICHTIGKEIT),
            ton=daten.get(ATTR_TON),
            anruf=daten[ATTR_ANRUF],
            tag=daten.get(ATTR_TAG),
        )
        return ergebnis if call.return_response else None

    async def verlauf(call: ServiceCall) -> ServiceResponse:
        eintraege: list[Any] = _zentrale(hass).verlauf
        if name := call.data.get(ATTR_MELDUNG) or call.data.get(ATTR_KATEGORIE):
            gesucht = slugify(name)
            eintraege = [
                e
                for e in eintraege
                if gesucht in (slugify(e.get("meldung") or ""), slugify(e["name"]))
            ]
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
    hass.http.register_view(IconView())
    async_registrieren(hass)
    await _karte_anmelden(hass)
    return True


def _user_anlegen(hass: HomeAssistant, entry: ZentraleEntry) -> None:
    """Geräte einem User zuordnen, wenn sie den Namen einer Person tragen."""
    personen = {
        (e.name or e.original_name or "").strip(): e.entity_id
        for e in er.async_get(hass).entities.values()
        if e.platform == "person"
    }
    user = dict(entry.options.get(CONF_USER, {}))
    for sub in list(subentries(entry, SUB_EMPFAENGER).values()):
        for name, person in personen.items():
            if len(name) >= 3 and name.casefold() in sub.title.casefold():
                kuerzel = slugify(name)
                user[kuerzel] = {"name": name, CONF_PERSON: person, CONF_ERSATZ: ""}
                hass.config_entries.async_update_subentry(
                    entry, sub, data={**sub.data, CONF_USER: kuerzel}
                )
                break
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_USER: user}
    )


async def async_migrate_entry(hass: HomeAssistant, entry: ZentraleEntry) -> bool:
    """Alte Einrichtungen umstellen."""
    if entry.version > 3:
        return False
    if entry.version == 1:
        # Aus Kategorien werden Nachrichten ohne feste Automation. Aufrufe mit
        # „kategorie“ finden sie weiterhin über ihr Kürzel.
        kategorien = subentries(entry, SUB_KATEGORIE)
        meldungen = {}
        for kuerzel, sub in kategorien.items():
            daten = {
                k: v for k, v in {**STANDARD_MELDUNG, **sub.data}.items() if k != CONF_KUERZEL
            }
            if daten[CONF_WICHTIGKEIT] == ACTIVE:
                daten[CONF_WICHTIGKEIT] = None
            meldungen[schluessel(ALLGEMEIN, kuerzel)] = {
                **daten,
                "name": sub.title,
                "meldung": kuerzel,
            }
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_MELDUNGEN: meldungen}
        )
        for sub in kategorien.values():
            hass.config_entries.async_remove_subentry(entry, sub.subentry_id)
        hass.config_entries.async_update_entry(entry, version=2)
    if entry.version == 2:
        _user_anlegen(hass, entry)
        meldungen = {}
        for key, alt in entry.options.get(CONF_MELDUNGEN, {}).items():
            daten = dict(alt)
            if daten.pop(CONF_NUR_ZUHAUSE, False):
                daten[CONF_ANWESENHEIT] = ANWESEND_JEMAND
            meldungen[key] = {**STANDARD_MELDUNG, **daten}
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_MELDUNGEN: meldungen}, version=3
        )
    return True


def _aufbau(entry: ZentraleEntry) -> tuple[Any, ...]:
    """Alles, was ein Neuladen nötig macht. Einstellungen pro Nachricht nicht."""
    return (
        dict(entry.data),
        {k: v for k, v in entry.options.items() if k not in OHNE_NEULADEN},
        {
            sub.subentry_id: (sub.title, dict(sub.data))
            for sub in entry.subentries.values()
        },
    )


async def async_setup_entry(hass: HomeAssistant, entry: ZentraleEntry) -> bool:
    """Zentrale starten."""
    zentrale = Zentrale(hass, entry)
    await zentrale.async_laden()
    entry.runtime_data = zentrale
    zentrale.raeume_auf()
    for abmelden in zentrale.async_start():
        entry.async_on_unload(abmelden)

    # Entitäten von gelöschten Empfängern aufräumen
    registry = er.async_get(hass)
    erwartet = erwartete_ids(zentrale)
    for eintrag in er.async_entries_for_config_entry(registry, entry.entry_id):
        if eintrag.unique_id not in erwartet:
            registry.async_remove(eintrag.entity_id)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    aufbau = _aufbau(entry)

    async def geaendert(hass: HomeAssistant, entry: ZentraleEntry) -> None:
        if _aufbau(entry) != aufbau:
            hass.config_entries.async_schedule_reload(entry.entry_id)
        else:
            zentrale.ausloeser.setze(zentrale.option(CONF_AUSLOESER))
            zentrale.melden()

    entry.async_on_unload(entry.add_update_listener(geaendert))
    zentrale.melden()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ZentraleEntry) -> bool:
    """Zentrale beenden."""
    if ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_speichern()
    return ok


async def async_remove_entry(hass: HomeAssistant, entry: ZentraleEntry) -> None:
    """Verlauf mit der Integration löschen."""
    await verlauf_store(hass, entry.entry_id).async_remove()
