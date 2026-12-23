"""Schnittstelle für die App (Oberfläche der Nachrichtenzentrale)."""

from __future__ import annotations

import asyncio
import base64
import binascii
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from types import MappingProxyType
from typing import Any
from uuid import uuid4

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState, ConfigSubentry
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.loader import async_get_integration

from .ansage import lautsprecher, stimmen
from .ausloeser import ART_REGEL, REGEL_SCHEMA, werte as regel_werte
from .config_flow import neues_kuerzel, pruefe_bark, pruefe_empfaenger
from .const import (
    ACTIVE,
    ANWESEND_EGAL,
    ANWESENHEITEN,
    ART_APP,
    ART_BARK,
    ART_LAUTSPRECHER,
    CONF_ANSAGE,
    CONF_ANWESENHEIT,
    CONF_ART,
    CONF_AUSLOESER,
    CONF_BARK_KEY,
    CONF_BARK_URL,
    CONF_DIENST,
    CONF_EMPFAENGER,
    CONF_ENTITY,
    CONF_ERINNERN,
    CONF_ERINNERN_MAX,
    CONF_ERLEDIGT_ENTITY,
    CONF_ERLEDIGT_IST,
    CONF_ERLEDIGT_ZUSTAND,
    CONF_ERSATZ,
    CONF_ERSETZEN,
    CONF_ICON,
    CONF_IM_BROWSER,
    CONF_KENNUNG,
    CONF_KUERZEL,
    CONF_LAUTSTAERKE,
    CONF_LINK,
    CONF_MELDUNGEN,
    CONF_NACHHOLEN,
    CONF_NACHRICHT,
    CONF_PERSON,
    CONF_PERSONEN,
    CONF_RUHE_AKTIV,
    CONF_RUHE_BIS,
    CONF_RUHE_VON,
    CONF_RUHEZEIT,
    CONF_SCHNELL,
    CONF_SIGNALTON,
    CONF_SPERRE,
    CONF_SPERRE_ART,
    CONF_STANDARD_EMPFAENGER,
    CONF_TITEL,
    CONF_TON,
    CONF_TTS_DIENST,
    CONF_TTS_STIMME,
    CONF_USER,
    CONF_VERLAUF_MAX,
    CONF_WICHTIGKEIT,
    DOMAIN,
    ERSETZEN_ARTEN,
    RUHE_MODI,
    RUHE_NORMAL,
    SIGNAL_GEAENDERT,
    SPERRE_ARTEN,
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
from .warten import Nachricht
from .zentrale import Zentrale, geladene_zentrale


def _uhrzeit(wert: Any) -> str:
    return cv.time(wert).isoformat()


ARTEN = [ART_BARK, ART_APP, ART_LAUTSPRECHER]
LAUT_FELDER = {
    vol.Optional(CONF_LAUTSTAERKE): vol.All(
        vol.Coerce(int), vol.Range(min=0, max=100)
    ),
    vol.Optional(CONF_SIGNALTON): cv.boolean,
}
ICON_FELD = vol.Any("", cv.matches_regex(DATEI_MUSTER.pattern + "$"))
MINUTEN = vol.All(vol.Coerce(int), vol.Range(min=0, max=10080))
MELDUNG_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_EMPFAENGER): vol.Any(None, [cv.string]),
        vol.Optional(CONF_WICHTIGKEIT): vol.Any(None, vol.In(WICHTIGKEITEN)),
        vol.Optional(CONF_TITEL): cv.string,
        vol.Optional(CONF_NACHRICHT): cv.string,
        vol.Optional(CONF_LINK): cv.string,
        vol.Optional(CONF_ICON): ICON_FELD,
        vol.Optional(CONF_TON): cv.string,
        vol.Optional(CONF_ANSAGE): cv.string,
        vol.Optional(CONF_RUHEZEIT): vol.In(RUHE_MODI),
        vol.Optional(CONF_ANWESENHEIT): vol.In(ANWESENHEITEN),
        vol.Optional(CONF_NACHHOLEN): cv.boolean,
        vol.Optional(CONF_SPERRE): MINUTEN,
        vol.Optional(CONF_SPERRE_ART): vol.In(SPERRE_ARTEN),
        vol.Optional(CONF_ERSETZEN): vol.In(ERSETZEN_ARTEN),
        vol.Optional(CONF_KENNUNG): cv.string,
        vol.Optional(CONF_ERINNERN): MINUTEN,
        vol.Optional(CONF_ERINNERN_MAX): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=50)
        ),
        vol.Optional(CONF_ERLEDIGT_ENTITY): vol.Any("", cv.entity_id),
        vol.Optional(CONF_ERLEDIGT_ZUSTAND): cv.string,
        vol.Optional(CONF_ERLEDIGT_IST): cv.boolean,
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
        vol.Optional(CONF_TTS_DIENST): vol.Any("", cv.entity_domain("tts")),
        vol.Optional(CONF_TTS_STIMME): cv.string,
    }
)

SCHREIBEN_FELDER = {
    vol.Required(CONF_EMPFAENGER): [cv.string],
    vol.Optional("titel", default=""): cv.string,
    vol.Optional("nachricht", default=""): cv.string,
    vol.Optional(CONF_WICHTIGKEIT, default=ACTIVE): vol.In(WICHTIGKEITEN),
    vol.Optional(CONF_LINK, default=""): cv.string,
    vol.Optional(CONF_ICON, default=""): ICON_FELD,
}
SCHNELL_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_NAME): vol.All(
            cv.string, vol.Strip, vol.Length(min=1, max=60)
        ),
        **SCHREIBEN_FELDER,
    }
)
USER_FELDER = {
    vol.Required(CONF_NAME): vol.All(cv.string, vol.Strip, vol.Length(min=1, max=60)),
    vol.Optional(CONF_PERSON, default=""): vol.Any("", cv.entity_domain("person")),
    vol.Optional(CONF_ERSATZ, default=""): vol.Any(
        "", cv.matches_regex(r"^notify\.mobile_app_\w+$")
    ),
}
SICHERUNG_SCHEMA = vol.Schema(
    {
        vol.Required("format"): 1,
        vol.Required("version"): cv.string,
        vol.Required(CONF_BARK_URL): vol.Any("", cv.url),
        vol.Required("optionen"): OPTIONEN_SCHEMA,
        vol.Required(CONF_MELDUNGEN): {
            vol.All(cv.string, vol.Length(min=2, max=300)): MELDUNG_SCHEMA
        },
        vol.Required(CONF_USER): {cv.slug: USER_FELDER},
        # Erst ab Version 3 enthalten
        vol.Optional(CONF_AUSLOESER): {cv.slug: REGEL_SCHEMA},
        vol.Optional(CONF_SCHNELL): {cv.slug: SCHNELL_SCHEMA},
        vol.Required("geraete"): [
            {
                vol.Required(CONF_KUERZEL): cv.slug,
                vol.Required(CONF_NAME): vol.All(cv.string, vol.Length(min=1)),
                vol.Required(CONF_ART): vol.In(ARTEN),
                vol.Optional(CONF_USER): vol.Any(None, cv.slug),
                vol.Optional(CONF_IM_BROWSER): cv.boolean,
                **LAUT_FELDER,
                vol.Optional(CONF_DIENST): cv.string,
                vol.Optional(CONF_BARK_KEY): cv.string,
            }
        ],
    }
)

type Handler = Callable[[HomeAssistant, Zentrale, dict[str, Any]], Awaitable[Any]]


class Abgelehnt(Exception):
    """Eine Eingabe ist ungültig, der Text ist ein Fehlercode."""


async def _warte_auf_zentrale(hass: HomeAssistant) -> Zentrale | None:
    """Nach dem Anlegen eines Geräts lädt die Integration kurz neu."""
    for _ in range(100):
        if zentrale := geladene_zentrale(hass):
            return zentrale
        if not any(
            entry.disabled_by is None
            and entry.state
            in (
                ConfigEntryState.NOT_LOADED,
                ConfigEntryState.SETUP_IN_PROGRESS,
                ConfigEntryState.UNLOAD_IN_PROGRESS,
            )
            for entry in hass.config_entries.async_entries(DOMAIN)
        ):
            return None
        await asyncio.sleep(0.1)
    return None


def _befehl(
    name: str, felder: dict[Any, Any], handler: Handler, *, fuer_alle: bool = False
) -> tuple[Any, ...]:
    """Befehl mit gemeinsamer Fehlerbehandlung, normal nur für Administratoren."""

    @websocket_api.async_response
    async def ausfuehren(
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg: dict[str, Any],
    ) -> None:
        if (zentrale := await _warte_auf_zentrale(hass)) is None:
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
    if not fuer_alle:
        ausfuehren = websocket_api.require_admin(ausfuehren)
    return typ, ausfuehren, schema


def _ausstehend(zentrale: Zentrale) -> dict[str, Any]:
    """Aufgehobene Nachrichten und laufende Erinnerungen."""
    return {
        "wartend": [
            {
                "id": w["id"],
                "auf": w["auf"],
                "zeit": w["erstellt"],
                "titel": w["nachricht"]["titel"],
                "nachricht": w["nachricht"]["text"],
                "geraete": [zentrale.anzeige(z) for z in zentrale.ziele(w["ziele"])],
            }
            for w in zentrale.warteliste.wartend
        ],
        "erinnerungen": [
            {
                "id": e["id"],
                "zeit": e["naechste"],
                "uebrig": e["uebrig"],
                "titel": e["nachricht"]["titel"],
                "nachricht": e["nachricht"]["text"],
            }
            for e in zentrale.warteliste.erinnerungen
        ],
    }


def _verlauf(zentrale: Zentrale, anzahl: int | None = None) -> list[dict[str, Any]]:
    return [
        {k: v for k, v in e.items() if k != "erneut"} | {"erneut": "erneut" in e}
        for e in zentrale.verlauf[:anzahl]
    ]


def _regel(
    hass: HomeAssistant, zentrale: Zentrale, quelle_id: str
) -> dict[str, Any] | None:
    """Eigene Regel mit dem lesbaren Namen ihrer Entität."""
    regel = zentrale.option(CONF_AUSLOESER).get(quelle_id.removeprefix(f"{ART_REGEL}:"))
    if regel is None:
        return None
    state = hass.states.get(regel[CONF_ENTITY])
    return {**regel, "entity_name": state.name if state else None}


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
            CONF_TTS_DIENST,
            CONF_TTS_STIMME,
        )
    }
    gespeichert = zentrale.meldungen
    meldungen: dict[str, dict[str, Any]] = {}
    for quelle in zentrale.alle_quellen():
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
                    "regel": _regel(hass, zentrale, quelle.id),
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
        "bark": zentrale.bark,
        "regeln": zentrale.option(CONF_AUSLOESER),
        "schnell": zentrale.option(CONF_SCHNELL),
        "optionen": optionen,
        "empfaenger": [
            {
                "kuerzel": kuerzel,
                "name": sub.title,
                "anzeige": zentrale.anzeige(sub),
                "user": zentrale.user_von(sub),
                "art": sub.data[CONF_ART],
                "dienst": sub.data.get(CONF_DIENST),
                "lautstaerke": sub.data.get(CONF_LAUTSTAERKE, 0),
                "signalton": bool(sub.data.get(CONF_SIGNALTON)),
                # Der ganze Key verlässt Home Assistant nicht.
                "im_browser": bool(sub.data.get(CONF_IM_BROWSER)),
                "key_ende": sub.data.get(CONF_BARK_KEY, "")[-4:],
            }
            for kuerzel, sub in zentrale.empfaenger.items()
        ],
        "user": [
            {"kuerzel": k, **daten, "zuhause": zentrale.user_zuhause(k)}
            for k, daten in zentrale.user.items()
        ],
        "meldungen": list(meldungen.values()),
        **_ausstehend(zentrale),
        "icons": await hass.async_add_executor_job(liste, icon_ordner(hass)),
        "icon_url": ICON_URL,
        "icon_adresse": zentrale.basis() is not None,
        "verlauf": _verlauf(zentrale),
        "dienste": sorted(
            f"notify.{name}"
            for name in hass.services.async_services_for_domain("notify")
            if name.startswith("mobile_app_")
        ),
        "lautsprecher": lautsprecher(hass, zentrale.entry),
        "tts_dienste": [
            {"entity_id": s.entity_id, "name": s.name}
            for s in hass.states.async_all("tts")
        ],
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
    user = msg[CONF_USER] if CONF_USER in msg else sub and sub.data.get(CONF_USER)
    if art == ART_LAUTSPRECHER:
        user = None  # Ein Lautsprecher gehört zum Zuhause, nicht zu einer Person.
    if user is not None and user not in zentrale.user:
        raise Abgelehnt("unbekannt")
    if fehler := pruefe_empfaenger(
        hass, entry, art, name, wert, sub and sub.subentry_id, user
    ):
        raise Abgelehnt(next(iter(fehler.values())))
    zusatz = {
        k: msg[k]
        for k in (CONF_IM_BROWSER, CONF_LAUTSTAERKE, CONF_SIGNALTON)
        if k in msg
    } | {CONF_USER: user}
    if sub:
        hass.config_entries.async_update_subentry(
            entry, sub, title=name, data={**sub.data, feld: wert, **zusatz}
        )
        return
    besitzer = zentrale.user[user]["name"] if user else ""
    if besitzer.casefold() in name.casefold():
        besitzer = ""
    kuerzel = neues_kuerzel(zentrale.empfaenger, besitzer, name)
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
    werte = None
    if entity_id := msg.get(CONF_ENTITY):
        werte = regel_werte(hass, hass.states.get(entity_id), None)
    # Eine Probe soll immer sofort ankommen.
    regeln = {
        **STANDARD_MELDUNG,
        **daten,
        CONF_ANWESENHEIT: ANWESEND_EGAL,
        CONF_RUHEZEIT: RUHE_NORMAL,
        CONF_SPERRE: 0,
        CONF_ERINNERN: 0,
    }
    return await zentrale.async_senden(
        meldung=daten.get("name") or "Probe",
        titel=msg.get("titel"),
        text=msg.get("nachricht", ""),
        url=msg.get("url"),
        wichtigkeit=msg.get("wichtigkeit"),
        werte=werte,
        regeln=regeln,
    )


async def _optionen(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> None:
    zentrale.setze_optionen(**msg["daten"])


async def _user_speichern(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> str:
    alle = zentrale.user
    kuerzel = msg.get(CONF_KUERZEL)
    if kuerzel is not None and kuerzel not in alle:
        raise Abgelehnt("unbekannt")
    name = msg[CONF_NAME]
    if any(
        k != kuerzel and u["name"].casefold() == name.casefold()
        for k, u in alle.items()
    ):
        raise Abgelehnt("name_vorhanden")
    kuerzel = kuerzel or neues_kuerzel(alle, name)
    daten = {"name": name, CONF_PERSON: msg[CONF_PERSON], CONF_ERSATZ: msg[CONF_ERSATZ]}
    zentrale.setze_optionen(**{CONF_USER: {**alle, kuerzel: daten}})
    return kuerzel


async def _user_loeschen(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> None:
    """User löschen, seine Geräte bleiben ohne User erhalten."""
    kuerzel = msg[CONF_KUERZEL]
    if kuerzel not in zentrale.user:
        raise Abgelehnt("unbekannt")
    for sub in zentrale.empfaenger.values():
        if sub.data.get(CONF_USER) == kuerzel:
            hass.config_entries.async_update_subentry(
                zentrale.entry, sub, data={**sub.data, CONF_USER: None}
            )
    zentrale.setze_optionen(
        **{CONF_USER: {k: u for k, u in zentrale.user.items() if k != kuerzel}}
    )
    zentrale.raeume_auf()


async def _async_schicke(zentrale: Zentrale, daten: dict[str, Any]) -> dict[str, Any]:
    titel, text = daten["titel"].strip(), daten["nachricht"].strip()
    if not titel and not text:
        raise Abgelehnt("text_leer")
    return await zentrale.async_direkt(
        Nachricht(
            text=text or titel,
            titel=titel or "Nachricht",
            gruppe="Selbst geschrieben",
            stufe=daten[CONF_WICHTIGKEIT],
            url=daten[CONF_LINK].strip() or None,
            icon=daten[CONF_ICON] or None,
        ),
        daten[CONF_EMPFAENGER],
    )


async def _schreiben(
    hass: HomeAssistant, zentrale: Zentrale, msg: dict
) -> dict[str, Any]:
    """Selbst geschriebene Nachricht verschicken."""
    return await _async_schicke(zentrale, msg)


async def _schnell_speichern(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> str:
    daten = msg["daten"]
    if not daten["titel"].strip() and not daten["nachricht"].strip():
        raise Abgelehnt("text_leer")
    schnell_id = msg.get("schnell") or uuid4().hex[:12]
    zentrale.setze_optionen(
        **{CONF_SCHNELL: {**zentrale.option(CONF_SCHNELL), schnell_id: daten}}
    )
    return schnell_id


async def _schnell_loeschen(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> None:
    alle = zentrale.option(CONF_SCHNELL)
    zentrale.setze_optionen(
        **{CONF_SCHNELL: {k: s for k, s in alle.items() if k != msg["schnell"]}}
    )


async def _schnell_senden(
    hass: HomeAssistant, zentrale: Zentrale, msg: dict
) -> dict[str, Any]:
    if (daten := zentrale.option(CONF_SCHNELL).get(msg["schnell"])) is None:
        raise Abgelehnt("unbekannt")
    return await _async_schicke(zentrale, daten)


async def _regel_speichern(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> str:
    """Regel und Einstellungen ihrer Nachricht zusammen speichern."""
    alle = zentrale.option(CONF_AUSLOESER)
    if (regel_id := msg.get("regel")) is not None and regel_id not in alle:
        raise Abgelehnt("unbekannt")
    try:
        regel = REGEL_SCHEMA(msg["ausloeser"])
    except vol.MultipleInvalid as err:
        raise Abgelehnt(_fehlercode(err)) from err
    except vol.Invalid as err:
        raise Abgelehnt(_fehlercode(err)) from err
    regel_id = regel_id or uuid4().hex[:12]
    key = schluessel(f"{ART_REGEL}:{regel_id}", None)
    zentrale.setze_optionen(**{CONF_AUSLOESER: {**alle, regel_id: regel}})
    zentrale.setze_meldung(
        key, {**STANDARD_MELDUNG, **msg["daten"], "name": regel[CONF_NAME]}
    )
    return regel_id


def _fehlercode(err: vol.Invalid) -> str:
    """Verständlicher Fehler für das Feld, das nicht stimmt."""
    text = str(getattr(err, "errors", [err])[0])
    if "wert_keine_zahl" in text:
        return "wert_keine_zahl"
    if "wert_leer" in text:
        return "wert_leer"
    if CONF_ENTITY in text:
        return "entity_fehlt"
    return "name_leer" if CONF_NAME in text else "invalid_format"


async def _regel_loeschen(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> None:
    alle = zentrale.option(CONF_AUSLOESER)
    if msg["regel"] not in alle:
        raise Abgelehnt("unbekannt")
    zentrale.setze_optionen(
        **{CONF_AUSLOESER: {k: r for k, r in alle.items() if k != msg["regel"]}}
    )
    zentrale.setze_meldung(schluessel(f"{ART_REGEL}:{msg['regel']}", None), None)


async def _bark_pruefen(
    hass: HomeAssistant, zentrale: Zentrale, msg: dict
) -> dict[str, Any]:
    await zentrale.async_pruefe_bark()
    return zentrale.bark


async def _stimmen(
    hass: HomeAssistant, zentrale: Zentrale, msg: dict
) -> list[dict[str, str]]:
    return stimmen(hass, msg["dienst"])


async def _karte(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> dict[str, Any]:
    """Alles für die Dashboard-Karte, ohne Einstellungen."""
    return {
        "bark": zentrale.bark if zentrale.entry.data.get(CONF_BARK_URL) else None,
        "schnell": [
            {"id": k, CONF_NAME: s[CONF_NAME], CONF_ICON: s[CONF_ICON]}
            for k, s in zentrale.option(CONF_SCHNELL).items()
        ],
        **_ausstehend(zentrale),
        "verlauf": _verlauf(zentrale, msg["anzahl"]),
        "icon_url": ICON_URL,
    }


@callback
def _abo(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Der Dashboard-Karte melden, wenn sich etwas ändert."""

    @callback
    def geaendert() -> None:
        connection.send_event(msg["id"])

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_GEAENDERT, geaendert
    )
    connection.send_result(msg["id"])


async def _erneut(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> dict[str, Any]:
    if (ergebnis := await zentrale.async_erneut(msg["eintrag"])) is None:
        raise Abgelehnt("unbekannt")
    return ergebnis


async def _verwerfen(hass: HomeAssistant, zentrale: Zentrale, msg: dict) -> None:
    if not zentrale.verwirf(msg["eintrag"]):
        raise Abgelehnt("unbekannt")


async def _entitaeten(
    hass: HomeAssistant, zentrale: Zentrale, msg: dict
) -> list[dict[str, Any]]:
    """Entitäten für „erledigt, wenn“ suchen."""
    worte = msg["suche"].casefold().split()
    treffer = [
        state
        for state in hass.states.async_all()
        if all(w in f"{state.entity_id} {state.name}".casefold() for w in worte)
    ]
    treffer.sort(key=lambda s: (s.entity_id != msg["suche"], s.name.casefold()))
    return [
        {
            "entity_id": s.entity_id,
            "name": s.name,
            "zustand": s.state,
            "zustaende": [str(o) for o in s.attributes.get("options", [])]
            or (["on", "off"] if s.state in ("on", "off") else []),
        }
        for s in treffer[:25]
    ]


async def _sichern(
    hass: HomeAssistant, zentrale: Zentrale, msg: dict
) -> dict[str, Any]:
    """Alle Einstellungen, Bark-Keys nur auf ausdrücklichen Wunsch."""
    felder = [
        CONF_ART,
        CONF_USER,
        CONF_IM_BROWSER,
        CONF_DIENST,
        CONF_LAUTSTAERKE,
        CONF_SIGNALTON,
    ]
    if msg["mit_keys"]:
        felder.append(CONF_BARK_KEY)
    return {
        "format": 1,
        "version": str((await async_get_integration(hass, DOMAIN)).version),
        CONF_BARK_URL: zentrale.entry.data.get(CONF_BARK_URL, ""),
        "optionen": {str(k): zentrale.option(str(k)) for k in OPTIONEN_SCHEMA.schema},
        CONF_MELDUNGEN: zentrale.meldungen,
        CONF_USER: zentrale.user,
        CONF_AUSLOESER: zentrale.option(CONF_AUSLOESER),
        CONF_SCHNELL: zentrale.option(CONF_SCHNELL),
        "geraete": [
            {
                CONF_KUERZEL: kuerzel,
                CONF_NAME: sub.title,
                **{f: sub.data[f] for f in felder if f in sub.data},
            }
            for kuerzel, sub in zentrale.empfaenger.items()
        ],
    }


async def _einspielen(
    hass: HomeAssistant, zentrale: Zentrale, msg: dict
) -> dict[str, Any]:
    """Sicherung übernehmen. Zusätzlich vorhandene Geräte und User bleiben."""
    daten = msg["daten"]
    entry = zentrale.entry
    ohne_key = []
    # Kein await ab hier, damit nie ein halber Stand geladen wird.
    for geraet in daten["geraete"]:
        kuerzel, name = geraet[CONF_KUERZEL], geraet[CONF_NAME]
        sub = zentrale.empfaenger.get(kuerzel)
        neu = {k: v for k, v in geraet.items() if k != CONF_NAME}
        feld = CONF_BARK_KEY if geraet[CONF_ART] == ART_BARK else CONF_DIENST
        if not neu.get(feld):
            if sub is None or not sub.data.get(feld):
                besitzer = daten[CONF_USER].get(geraet.get(CONF_USER), {})
                ohne_key.append(f"{besitzer.get(CONF_NAME, '')} {name}".strip())
                continue
            neu[feld] = sub.data[feld]
        if sub:
            hass.config_entries.async_update_subentry(entry, sub, title=name, data=neu)
        else:
            hass.config_entries.async_add_subentry(
                entry,
                ConfigSubentry(
                    data=MappingProxyType(neu),
                    subentry_type=SUB_EMPFAENGER,
                    title=name,
                    unique_id=f"{SUB_EMPFAENGER}-{kuerzel}",
                ),
            )
    hass.config_entries.async_update_entry(
        entry,
        data={CONF_BARK_URL: daten[CONF_BARK_URL]} if daten[CONF_BARK_URL] else {},
        options={
            **entry.options,
            **daten["optionen"],
            CONF_USER: {**zentrale.user, **daten[CONF_USER]},
            **{k: daten[k] for k in (CONF_AUSLOESER, CONF_SCHNELL) if k in daten},
            CONF_MELDUNGEN: {
                key: {**STANDARD_MELDUNG, **m}
                for key, m in daten[CONF_MELDUNGEN].items()
            },
        },
    )
    zentrale.raeume_auf()
    return {"ohne_key": ohne_key}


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
                vol.Optional(CONF_ART, default=ART_BARK): vol.In(ARTEN),
                vol.Required(CONF_NAME): text,
                vol.Optional("wert", default=""): text,
                vol.Optional(CONF_IM_BROWSER): cv.boolean,
                vol.Optional(CONF_USER): vol.Any(None, text),
                **LAUT_FELDER,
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
                vol.Optional(CONF_ENTITY): cv.entity_id,
            },
            _meldung_testen,
        ),
        _befehl(
            "user_speichern",
            {vol.Optional(CONF_KUERZEL): text, **USER_FELDER},
            _user_speichern,
        ),
        _befehl("user_loeschen", {vol.Required(CONF_KUERZEL): text}, _user_loeschen),
        _befehl("schreiben", SCHREIBEN_FELDER, _schreiben),
        _befehl(
            "schnell_speichern",
            {vol.Optional("schnell"): cv.slug, vol.Required("daten"): SCHNELL_SCHEMA},
            _schnell_speichern,
        ),
        _befehl("schnell_loeschen", {vol.Required("schnell"): text}, _schnell_loeschen),
        _befehl(
            "schnell_senden",
            {vol.Required("schnell"): text},
            _schnell_senden,
            fuer_alle=True,
        ),
        _befehl(
            "regel_speichern",
            {
                vol.Optional("regel"): text,
                vol.Required("ausloeser"): dict,
                vol.Required("daten"): MELDUNG_SCHEMA,
            },
            _regel_speichern,
        ),
        _befehl("regel_loeschen", {vol.Required("regel"): text}, _regel_loeschen),
        _befehl("bark_pruefen", {}, _bark_pruefen),
        _befehl("stimmen", {vol.Required("dienst"): text}, _stimmen),
        _befehl(
            "karte",
            {
                vol.Optional("anzahl", default=5): vol.All(
                    vol.Coerce(int), vol.Range(min=0, max=50)
                )
            },
            _karte,
            fuer_alle=True,
        ),
        (
            f"{DOMAIN}/abo",
            _abo,
            websocket_api.BASE_COMMAND_MESSAGE_SCHEMA.extend(
                {vol.Required("type"): f"{DOMAIN}/abo"}
            ),
        ),
        _befehl("erneut", {vol.Required("eintrag"): text}, _erneut),
        _befehl("verwerfen", {vol.Required("eintrag"): text}, _verwerfen),
        _befehl("entitaeten", {vol.Required("suche"): text}, _entitaeten),
        _befehl("sichern", {vol.Optional("mit_keys", default=False): bool}, _sichern),
        _befehl("einspielen", {vol.Required("daten"): SICHERUNG_SCHEMA}, _einspielen),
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
