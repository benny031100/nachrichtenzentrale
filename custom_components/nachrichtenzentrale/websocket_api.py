"""Schnittstelle für die App (Oberfläche der Nachrichtenzentrale)."""

from __future__ import annotations

import base64
import binascii
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from types import MappingProxyType
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.loader import async_get_integration
from homeassistant.util import slugify

from .config_flow import pruefe_bark, pruefe_empfaenger
from .const import (
    ART_APP,
    ART_BARK,
    CONF_ART,
    CONF_BARK_KEY,
    CONF_BARK_URL,
    CONF_DIENST,
    CONF_EMPFAENGER,
    CONF_ICON,
    CONF_IM_BROWSER,
    CONF_KUERZEL,
    CONF_LINK,
    CONF_MELDUNGEN,
    CONF_NACHRICHT,
    CONF_NUR_ZUHAUSE,
    CONF_PERSONEN,
    CONF_RUHE_AKTIV,
    CONF_RUHE_BIS,
    CONF_RUHE_VON,
    CONF_RUHEZEIT,
    CONF_STANDARD_EMPFAENGER,
    CONF_TITEL,
    CONF_TON,
    CONF_VERLAUF_MAX,
    CONF_WICHTIGKEIT,
    DOMAIN,
    RUHE_MODI,
    RUHE_NORMAL,
    STANDARD_MELDUNG,
    SUB_EMPFAENGER,
    WICHTIGKEITEN,
)
from .icons import (
    DATEI_MUSTER,
    ICON_URL,
    MAX_BYTES,
    IconFehler,
    icon_ordner,
    liste,
    loesche,
    speichere,
)
from .quellen import Aufruf, schluessel
from .zentrale import Zentrale, geladene_zentrale


def _uhrzeit(wert: Any) -> str:
    return cv.time(wert).isoformat()


MELDUNG_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_EMPFAENGER): vol.Any(None, [cv.string]),
        vol.Optional(CONF_WICHTIGKEIT): vol.Any(None, vol.In(WICHTIGKEITEN)),
        vol.Optional(CONF_TITEL): cv.string,
        vol.Optional(CONF_NACHRICHT): cv.string,
        vol.Optional(CONF_LINK): cv.string,
        vol.Optional(CONF_ICON): vol.Any("", cv.matches_regex(DATEI_MUSTER.pattern + "$")),
        vol.Optional(CONF_TON): cv.string,
        vol.Optional(CONF_RUHEZEIT): vol.In(RUHE_MODI),
        vol.Optional(CONF_NUR_ZUHAUSE): cv.boolean,
        # Nur zur Anzeige, falls die Automation später gelöscht wird.
        vol.Optional("name"): cv.string,
        vol.Optional("meldung"): cv.string,
    }
)
OPTIONEN_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_RUHE_AKTIV): cv.boolean,
        vol.Optional(CONF_RUHE_VON): _uhrzeit,
        vol.Optional(CONF_RUHE_BIS): _uhrzeit,
        vol.Optional(CONF_PERSONEN): [cv.entity_domain("person")],
        vol.Optional(CONF_VERLAUF_MAX): vol.All(
            vol.Coerce(int), vol.Range(min=10, max=500)
        ),
        vol.Optional(CONF_STANDARD_EMPFAENGER): vol.Any(None, [cv.string]),
    }
)

type Handler = Callable[[HomeAssistant, Zentrale, dict[str, Any]], Awaitable[Any]]


class Abgelehnt(Exception):
    """Eine Eingabe ist ungültig, der Text ist ein Fehlercode."""


def _befehl(name: str, felder: dict[Any, Any], handler: Handler) -> tuple[Any, ...]:
    """Befehl mit gemeinsamer Fehlerbehandlung, nur für Administratoren."""

    @websocket_api.require_admin
    @websocket_api.async_response
    async def ausfuehren(
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg: dict[str, Any],
    ) -> None:
        if (zentrale := geladene_zentrale(hass)) is None:
            connection.send_error(msg["id"], "nicht_eingerichtet", "Nicht eingerichtet")
            return
        try:
            connection.send_result(msg["id"], await handler(hass, zentrale, msg))
        except (Abgelehnt, IconFehler) as err:
            connection.send_error(msg["id"], str(err), str(err))
        except HomeAssistantError as err:
            connection.send_error(msg["id"], "fehlgeschlagen", str(err))

    typ = f"{DOMAIN}/{name}"
    schema = websocket_api.BASE_COMMAND_MESSAGE_SCHEMA.extend(
        {vol.Required("type"): typ, **felder}
    )
    return typ, ausfuehren, schema


async def _stand(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> dict[str, Any]:
    """Alles, was die Oberfläche anzeigt."""
    optionen = {
        name: zentrale.option(name)
        for name in (
            CONF_RUHE_AKTIV,
            CONF_RUHE_VON,
            CONF_RUHE_BIS,
            CONF_PERSONEN,
            CONF_VERLAUF_MAX,
            CONF_STANDARD_EMPFAENGER,
        )
    }
    gespeichert = zentrale.meldungen
    meldungen: dict[str, dict[str, Any]] = {}
    for quelle in zentrale.quellen.alle():
        aufrufe = [a for a in quelle.aufrufe if not a.dynamisch]
        if len(aufrufe) < len(quelle.aufrufe):
            # Berechnete Namen kennen wir erst, wenn sie einmal gesendet wurden.
            namen = {
                e["meldung"]
                for e in zentrale.verlauf
                if e.get("meldung") and e["schluessel"].startswith(f"{quelle.id}/")
            }
            aufrufe += [Aufruf(name) for name in sorted(namen)]
        for aufruf in aufrufe:
            key = schluessel(quelle.id, aufruf.meldung)
            eintrag = meldungen.setdefault(
                key,
                {
                    "schluessel": key,
                    "quelle": quelle.id,
                    "art": quelle.art,
                    "entity_id": quelle.entity_id,
                    "name": quelle.name,
                    "aktiv": quelle.aktiv,
                    "meldung": aufruf.meldung,
                    "gefunden": True,
                    "eingestellt": key in gespeichert,
                    "einstellungen": zentrale.regeln(quelle, aufruf.meldung),
                    "aufrufe": [],
                },
            )
            eintrag["aufrufe"].append(asdict(aufruf))
    for key, daten in gespeichert.items():
        if key not in meldungen:
            quelle_id = key.rpartition("/")[0]
            meldungen[key] = {
                "schluessel": key,
                "quelle": quelle_id,
                "art": quelle_id.partition(":")[0],
                "entity_id": None,
                "name": daten.get("name") or daten.get("meldung") or key,
                "aktiv": False,
                "meldung": daten.get("meldung", ""),
                "gefunden": False,
                "eingestellt": True,
                "einstellungen": {**STANDARD_MELDUNG, **daten},
                "aufrufe": [],
            }
    return {
        "version": str((await async_get_integration(hass, DOMAIN)).version),
        "bark_url": zentrale.entry.data.get(CONF_BARK_URL, ""),
        "optionen": optionen,
        "empfaenger": [
            {
                "kuerzel": kuerzel,
                "name": sub.title,
                "art": sub.data[CONF_ART],
                "dienst": sub.data.get(CONF_DIENST),
                # Der ganze Key verlässt Home Assistant nicht.
                "im_browser": bool(sub.data.get(CONF_IM_BROWSER)),
                "key_ende": sub.data.get(CONF_BARK_KEY, "")[-4:],
            }
            for kuerzel, sub in zentrale.empfaenger.items()
        ],
        "meldungen": list(meldungen.values()),
        "icons": await hass.async_add_executor_job(liste, icon_ordner(hass)),
        "icon_url": ICON_URL,
        "icon_adresse": zentrale.basis() is not None,
        "verlauf": zentrale.verlauf,
        "dienste": sorted(
            f"notify.{name}"
            for name in hass.services.async_services_for_domain("notify")
            if name.startswith("mobile_app_")
        ),
        "personen": [
            {"entity_id": state.entity_id, "name": state.name}
            for state in hass.states.async_all("person")
        ],
    }


async def _server(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> None:
    daten = {}
    if msg[CONF_BARK_URL].strip():
        daten[CONF_BARK_URL], fehler = await pruefe_bark(hass, msg[CONF_BARK_URL])
        if fehler:
            raise Abgelehnt(fehler)
    hass.config_entries.async_update_entry(zentrale.entry, data=daten)


async def _empfaenger_speichern(
    hass: HomeAssistant, zentrale: Zentrale, msg: dict
) -> None:
    entry = zentrale.entry
    sub = None
    if (kuerzel := msg.get(CONF_KUERZEL)) is not None:
        if (sub := zentrale.empfaenger.get(kuerzel)) is None:
            raise Abgelehnt("unbekannt")
    art = sub.data[CONF_ART] if sub else msg[CONF_ART]
    feld = CONF_BARK_KEY if art == ART_BARK else CONF_DIENST
    name = msg[CONF_NAME].strip()
    # Beim Bearbeiten heißt leer: unverändert.
    wert = msg["wert"].strip() or (sub.data[feld] if sub else "")
    if art == ART_BARK and not entry.data.get(CONF_BARK_URL):
        raise Abgelehnt("kein_bark_server")
    if fehler := pruefe_empfaenger(hass, entry, art, name, wert, sub and sub.subentry_id):
        raise Abgelehnt(next(iter(fehler.values())))
    zusatz = {k: msg[k] for k in (CONF_IM_BROWSER,) if k in msg}
    if sub:
        hass.config_entries.async_update_subentry(
            entry, sub, title=name, data={**sub.data, feld: wert, **zusatz}
        )
        return
    kuerzel = slugify(name)
    hass.config_entries.async_add_subentry(
        entry,
        ConfigSubentry(
            data=MappingProxyType(
                {CONF_KUERZEL: kuerzel, CONF_ART: art, feld: wert, **zusatz}
            ),
            subentry_type=SUB_EMPFAENGER,
            title=name,
            unique_id=f"{SUB_EMPFAENGER}-{kuerzel}",
        ),
    )


def _empfaenger(zentrale: Zentrale, kuerzel: str) -> ConfigSubentry:
    if (sub := zentrale.empfaenger.get(kuerzel)) is None:
        raise Abgelehnt("unbekannt")
    return sub


async def _empfaenger_loeschen(
    hass: HomeAssistant, zentrale: Zentrale, msg: dict
) -> None:
    sub = _empfaenger(zentrale, msg[CONF_KUERZEL])
    hass.config_entries.async_remove_subentry(zentrale.entry, sub.subentry_id)


async def _empfaenger_testen(
    hass: HomeAssistant, zentrale: Zentrale, msg: dict
) -> dict[str, Any]:
    _empfaenger(zentrale, msg[CONF_KUERZEL])
    return await zentrale.async_test(msg[CONF_KUERZEL])


async def _meldung_speichern(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> None:
    zentrale.setze_meldung(msg["schluessel"], {**STANDARD_MELDUNG, **msg["daten"]})


async def _meldung_loeschen(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> None:
    zentrale.setze_meldung(msg["schluessel"], None)


async def _meldung_testen(
    hass: HomeAssistant, zentrale: Zentrale, msg: dict
) -> dict[str, Any]:
    """Probe mit den Einstellungen aus dem Formular, ohne sie zu speichern."""
    daten = msg["daten"]
    regeln = {
        **STANDARD_MELDUNG,
        **daten,
        CONF_NUR_ZUHAUSE: False,
        CONF_RUHEZEIT: RUHE_NORMAL,
    }
    return await zentrale.async_senden(
        meldung=daten.get("name") or "Probe",
        titel=msg.get("titel"),
        text=msg.get("nachricht", ""),
        url=msg.get("url"),
        wichtigkeit=msg.get("wichtigkeit"),
        regeln=regeln,
    )


async def _optionen(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> None:
    zentrale.setze_optionen(**msg["daten"])


async def _icon_hochladen(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> str:
    try:
        daten = base64.b64decode(msg["daten"], validate=True)
    except binascii.Error as err:
        raise Abgelehnt("kein_bild") from err
    return await hass.async_add_executor_job(
        speichere, icon_ordner(hass), msg["name"], daten
    )


async def _icon_loeschen(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> None:
    datei = msg["datei"]
    await hass.async_add_executor_job(loesche, icon_ordner(hass), datei)
    if any(m.get(CONF_ICON) == datei for m in zentrale.meldungen.values()):
        zentrale.setze_optionen(
            **{
                CONF_MELDUNGEN: {
                    key: {**m, CONF_ICON: ""} if m.get(CONF_ICON) == datei else m
                    for key, m in zentrale.meldungen.items()
                }
            }
        )


@callback
def async_registrieren(hass: HomeAssistant) -> None:
    """Alle Befehle anmelden."""
    text = cv.string
    for befehl in (
        _befehl("stand", {}, _stand),
        _befehl("server", {vol.Required(CONF_BARK_URL): text}, _server),
        _befehl(
            "empfaenger_speichern",
            {
                vol.Optional(CONF_KUERZEL): text,
                vol.Optional(CONF_ART, default=ART_BARK): vol.In([ART_BARK, ART_APP]),
                vol.Required(CONF_NAME): text,
                vol.Optional("wert", default=""): text,
                vol.Optional(CONF_IM_BROWSER): cv.boolean,
            },
            _empfaenger_speichern,
        ),
        _befehl(
            "empfaenger_loeschen", {vol.Required(CONF_KUERZEL): text}, _empfaenger_loeschen
        ),
        _befehl(
            "empfaenger_testen", {vol.Required(CONF_KUERZEL): text}, _empfaenger_testen
        ),
        _befehl(
            "meldung_speichern",
            {
                vol.Required("schluessel"): vol.All(text, vol.Length(min=2, max=300)),
                vol.Required("daten"): MELDUNG_SCHEMA,
            },
            _meldung_speichern,
        ),
        _befehl("meldung_loeschen", {vol.Required("schluessel"): text}, _meldung_loeschen),
        _befehl(
            "meldung_testen",
            {
                vol.Required("daten"): MELDUNG_SCHEMA,
                vol.Optional("titel"): text,
                vol.Optional("nachricht"): text,
                vol.Optional("url"): text,
                vol.Optional("wichtigkeit"): vol.In(WICHTIGKEITEN),
            },
            _meldung_testen,
        ),
        _befehl("optionen", {vol.Required("daten"): OPTIONEN_SCHEMA}, _optionen),
        _befehl(
            "icon_hochladen",
            {
                vol.Required("name"): text,
                vol.Required("daten"): vol.All(text, vol.Length(max=MAX_BYTES * 3 // 2)),
            },
            _icon_hochladen,
        ),
        _befehl("icon_loeschen", {vol.Required("datei"): text}, _icon_loeschen),
    ):
        websocket_api.async_register_command(hass, *befehl)
