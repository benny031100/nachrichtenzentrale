"""Kern der Nachrichtenzentrale: Regeln, Versand und Verlauf."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import datetime, time, timedelta
import hashlib
import logging
import re
from time import monotonic
from typing import Any
from uuid import uuid4

from aiohttp import ClientError, ClientTimeout

from homeassistant.config_entries import ConfigEntry, ConfigEntryState, ConfigSubentry
from homeassistant.const import (
    EVENT_STATE_CHANGED,
    STATE_HOME,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    ACTIVE,
    ANWESEND_EGAL,
    ANWESEND_JEMAND,
    ANWESEND_UNTERWEGS,
    ANWESEND_ZUHAUSE,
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
    CONF_ERINNERN,
    CONF_ERLEDIGT_ENTITY,
    CONF_ERSATZ,
    CONF_ERSETZEN,
    CONF_ICON,
    CONF_IM_BROWSER,
    CONF_KENNUNG,
    CONF_KUERZEL,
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
    CRITICAL,
    DOMAIN,
    ERSETZEN_KENNUNG,
    ERSETZEN_NEIN,
    PASSIVE,
    RUHE_LEISE,
    RUHE_SAMMELN,
    RUHE_VERWERFEN,
    SIGNAL_GEAENDERT,
    SPERRE_INHALT,
    STANDARD_MELDUNG,
    STANDARD_OPTIONEN,
    SUB_EMPFAENGER,
    TIME_SENSITIVE,
    USER_VORSATZ,
)
from .ansage import Ansager, sprechtext
from .ausloeser import Ausloeser, quelle as regel_quelle, werte as regel_werte
from .icons import ICON_URL
from .quellen import ALLGEMEIN, Quelle, Quellen, schluessel
from .warten import (
    HEIM,
    JEMAND,
    RUHE,
    Nachricht,
    Warteliste,
    erledigt,
    mit_zeit,
    zusammenfassung,
)

_LOGGER = logging.getLogger(__name__)

VERSUCHE = 3
PAUSE = 2
ZEITLIMIT = 10
TAKT = timedelta(seconds=30)
BARK_TAKT = timedelta(minutes=5)
APP_LINK = "homeassistant://navigate"
KEINE_SEITE = ("/api/", "/local/", "/hacsfiles/")
PLATZHALTER = re.compile(r"\{(\w+)\}")

BARK_LEVEL = {TIME_SENSITIVE: "timeSensitive"}
APP_LEVEL = {TIME_SENSITIVE: "time-sensitive"}

def ist_lautsprecher(geraet: ConfigSubentry) -> bool:
    """Spricht dieses Gerät die Nachricht aus?"""
    return geraet.data[CONF_ART] == ART_LAUTSPRECHER


type ZentraleEntry = ConfigEntry[Zentrale]


class VersandFehler(Exception):
    """Eine Nachricht konnte einem Empfänger nicht zugestellt werden."""


def verlauf_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Speicher für Verlauf, aufgehobene Nachrichten und Erinnerungen."""
    return Store(hass, 1, f"{DOMAIN}.{entry_id}", private=True)


def subentries(entry: ConfigEntry, art: str) -> dict[str, ConfigSubentry]:
    """Untereinträge einer Art, nach Kürzel."""
    return {
        sub.data[CONF_KUERZEL]: sub
        for sub in entry.subentries.values()
        if sub.subentry_type == art
    }


def fuelle(vorlage: str, werte: dict[str, Any]) -> str:
    """Platzhalter wie {geraet} ersetzen, unbekannte bleiben sichtbar stehen."""
    return PLATZHALTER.sub(
        lambda treffer: str(werte.get(treffer[1], treffer[0])), vorlage
    )


def _tag(*teile: str) -> str:
    """Kurze Kennung, unter der ein Gerät eine Nachricht ersetzt."""
    return hashlib.sha256("/".join(teile).encode()).hexdigest()[:32]


class Zentrale:
    """Entscheidet, welche Nachricht wohin geht, und verschickt sie."""

    def __init__(self, hass: HomeAssistant, entry: ZentraleEntry) -> None:
        """Initialisieren."""
        self.hass = hass
        self.entry = entry
        self.quellen = Quellen(hass)
        self.warteliste = Warteliste()
        self.ansager = Ansager(hass)
        self.ausloeser = Ausloeser(hass, self._async_regel)
        self.bark: dict[str, Any] = {
            "erreichbar": None,
            "seit": None,
            "geprueft": None,
            "antwortzeit": None,
            "fehler": None,
        }
        self.verlauf: list[dict[str, Any]] = []
        self._gesperrt: dict[str, datetime] = {}
        self._store = verlauf_store(hass, entry.entry_id)
        self._listener: set[Callable[[], None]] = set()

    async def async_laden(self) -> None:
        """Gespeicherten Stand laden."""
        if daten := await self._store.async_load():
            # Einträge aus Version 1 nennen noch die Kategorie.
            self.verlauf = [
                {"name": e.get("kategorie", ""), **e}
                for e in daten["verlauf"][: self._verlauf_max]
            ]
            self.warteliste.laden(daten)

    async def async_speichern(self) -> None:
        """Stand sofort sichern."""
        await self._store.async_save(self._daten())

    @callback
    def _daten(self) -> dict[str, Any]:
        return {"verlauf": self.verlauf, **self.warteliste.daten()}

    @callback
    def _geaendert(self) -> None:
        self._store.async_delay_save(self._daten, 2)
        self.melden()

    @callback
    def async_start(self) -> list[CALLBACK_TYPE]:
        """Uhr, Anwesenheit und Zustände beobachten."""

        @callback
        def wichtig(daten: Any) -> bool:
            entity_id = daten["entity_id"]
            return (
                entity_id.startswith("person.")
                or self.warteliste.beobachtet(entity_id)
                or self.ausloeser.beobachtet(entity_id)
            )

        self.ausloeser.setze(self.option(CONF_AUSLOESER))
        self.entry.async_create_background_task(
            self.hass, self.async_pruefe_bark(), "nachrichtenzentrale bark"
        )
        return [
            self.ausloeser.stoppe,
            *self.quellen.async_start(),
            async_track_time_interval(self.hass, self._async_takt, TAKT),
            self.hass.bus.async_listen(
                EVENT_STATE_CHANGED, self._async_zustand, event_filter=wichtig
            ),
        ]

    @property
    def empfaenger(self) -> dict[str, ConfigSubentry]:
        """Alle Geräte nach Kürzel."""
        return subentries(self.entry, SUB_EMPFAENGER)

    @property
    def user(self) -> dict[str, dict[str, Any]]:
        """Alle User nach Kürzel."""
        return self.option(CONF_USER)

    def user_von(self, geraet: ConfigSubentry) -> str | None:
        """Kürzel des Users, dem ein Gerät gehört."""
        kuerzel = geraet.data.get(CONF_USER)
        return kuerzel if kuerzel in self.user else None

    def anzeige(self, geraet: ConfigSubentry) -> str:
        """Name eines Geräts, wenn nötig mit dem User davor."""
        user = self.user.get(self.user_von(geraet) or "")
        if user is None or user["name"].casefold() in geraet.title.casefold():
            return geraet.title
        return f"{user['name']} {geraet.title}"

    @property
    def _verlauf_max(self) -> int:
        return int(self.option(CONF_VERLAUF_MAX))

    def option(self, name: str) -> Any:
        """Option mit Standardwert lesen."""
        return self.entry.options.get(name, STANDARD_OPTIONEN[name])

    @callback
    def listen(self, melden: Callable[[], None]) -> Callable[[], None]:
        """Über Änderungen informieren."""
        self._listener.add(melden)
        return lambda: self._listener.discard(melden)

    @callback
    def melden(self) -> None:
        """Alle Entitäten und die Dashboard-Karte aktualisieren."""
        for listener in list(self._listener):
            listener()
        async_dispatcher_send(self.hass, SIGNAL_GEAENDERT)

    # ---- Bark-Status ------------------------------------------------------

    async def async_pruefe_bark(self) -> None:
        """Nachsehen, ob der Bark-Server antwortet."""
        if not (basis := self.entry.data.get(CONF_BARK_URL)):
            return
        beginn = monotonic()
        try:
            async with async_get_clientsession(self.hass).get(
                f"{basis}/ping", timeout=ClientTimeout(total=ZEITLIMIT)
            ) as antwort:
                await antwort.read()
                status = antwort.status
        except TimeoutError:
            self._bark_status("Antwortet nicht")
        except Exception as err:  # Die Prüfung darf nie etwas anderes stören.
            self._bark_status(f"Nicht erreichbar ({type(err).__name__})")
        else:
            self.bark["antwortzeit"] = round((monotonic() - beginn) * 1000)
            self._bark_status(None if status < 400 else f"HTTP {status}")

    @callback
    def _bark_status(self, fehler: str | None) -> None:
        jetzt = dt_util.now().isoformat(timespec="seconds")
        if self.bark["erreichbar"] is not (fehler is None):
            self.bark["seit"] = jetzt
        if fehler:
            self.bark["antwortzeit"] = None
        self.bark |= {
            "erreichbar": fehler is None,
            "geprueft": jetzt,
            "fehler": fehler,
        }
        self.melden()

    # ---- Eigene Regeln ----------------------------------------------------

    @callback
    def alle_quellen(self) -> list[Quelle]:
        """Automationen, Skripte und eigene Regeln."""
        eigene = [
            regel_quelle(k, r) for k, r in self.option(CONF_AUSLOESER).items()
        ]
        return self.quellen.alle() + sorted(eigene, key=lambda q: q.name.casefold())

    async def _async_regel(
        self, regel_id: str, state: State, vorher: str | None
    ) -> None:
        """Eine eigene Regel hat ausgelöst."""
        if (regel := self.option(CONF_AUSLOESER).get(regel_id)) is None:
            return
        await self._async_still(
            self.async_senden(
                quelle=regel_quelle(regel_id, regel),
                werte=regel_werte(self.hass, state, vorher),
            )
        )

    # ---- Einstellungen pro Nachricht -------------------------------------

    @property
    def meldungen(self) -> dict[str, dict[str, Any]]:
        """Gespeicherte Einstellungen nach Schlüssel."""
        return self.option(CONF_MELDUNGEN)

    @callback
    def setze_optionen(self, **neu: Any) -> None:
        """Optionen ändern, der Rest bleibt."""
        self.hass.config_entries.async_update_entry(
            self.entry, options={**self.entry.options, **neu}
        )

    @callback
    def setze_meldung(self, key: str, daten: dict[str, Any] | None) -> None:
        """Einstellungen einer Nachricht speichern oder mit None entfernen."""
        meldungen = {k: v for k, v in self.meldungen.items() if k != key}
        if daten is not None:
            meldungen[key] = daten
        self.warteliste.vergiss(key)
        self.setze_optionen(**{CONF_MELDUNGEN: meldungen})
        self._geaendert()

    def regeln(self, quelle: Quelle | None, meldung: str | None) -> dict[str, Any]:
        """Was für diese Nachricht gilt."""
        eigene = self.meldungen.get(schluessel(quelle.id, meldung)) if quelle else None
        if eigene is None and (meldung or not quelle):
            eigene = self.meldungen.get(schluessel(ALLGEMEIN, meldung))
        return {**STANDARD_MELDUNG, **(eigene or {})}

    @callback
    def raeume_auf(self) -> None:
        """Gelöschte Geräte und User aus allen Einstellungen entfernen."""
        da = {*self.empfaenger, *(f"{USER_VORSATZ}{u}" for u in self.user)}

        def rest(liste: list[str] | None) -> list[str] | None:
            return None if liste is None else [e for e in liste if e in da]

        neu = {
            CONF_STANDARD_EMPFAENGER: rest(self.option(CONF_STANDARD_EMPFAENGER)),
            CONF_MELDUNGEN: {
                key: {**m, CONF_EMPFAENGER: rest(m.get(CONF_EMPFAENGER))}
                for key, m in self.meldungen.items()
            },
        }
        if any(self.option(name) != wert for name, wert in neu.items()):
            self.setze_optionen(**neu)

    # ---- Regeln ---------------------------------------------------------

    def ruhezeit_jetzt(self) -> bool:
        """Läuft gerade die Ruhezeit?"""
        if not self.option(CONF_RUHE_AKTIV):
            return False
        von = time.fromisoformat(self.option(CONF_RUHE_VON))
        bis = time.fromisoformat(self.option(CONF_RUHE_BIS))
        jetzt = dt_util.now().time()
        if von <= bis:
            return von <= jetzt < bis
        return jetzt >= von or jetzt < bis

    def _ist_da(self, person: str | None) -> bool | None:
        """Ist die Person zuhause? None, wenn das niemand weiß."""
        state = self.hass.states.get(person) if person else None
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        return state.state == STATE_HOME

    def jemand_zuhause(self) -> bool:
        """Ist jemand zuhause? Im Zweifel ja, damit nichts verloren geht."""
        personen = self.option(CONF_PERSONEN) or self.hass.states.async_entity_ids(
            "person"
        )
        bekannt = [da for p in personen if (da := self._ist_da(p)) is not None]
        return not bekannt or any(bekannt)

    def user_zuhause(self, user: str | None) -> bool | None:
        """Ist dieser User zuhause? None, wenn das niemand weiß."""
        return self._ist_da(self.user.get(user or "", {}).get(CONF_PERSON))

    def ziele(self, auswahl: list[str] | None) -> list[ConfigSubentry]:
        """Geräte zu einer Auswahl aus Usern und Geräten.

        None heißt alle, aber Lautsprecher nur, wenn sie ausdrücklich gewählt sind.
        """
        return [
            sub
            for kuerzel, sub in self.empfaenger.items()
            if (not ist_lautsprecher(sub) if auswahl is None else kuerzel in auswahl)
            or f"{USER_VORSATZ}{self.user_von(sub)}" in (auswahl or [])
        ]

    def _nach_anwesenheit(
        self, ziele: list[ConfigSubentry], anwesenheit: str
    ) -> list[ConfigSubentry]:
        """Geräte, deren User gerade passend da oder weg ist."""
        jemand = self.jemand_zuhause()

        def passt(ziel: ConfigSubentry) -> bool:
            if ist_lautsprecher(ziel):
                # In ein leeres Zuhause spricht niemand.
                return jemand and anwesenheit != ANWESEND_UNTERWEGS
            if anwesenheit == ANWESEND_EGAL:
                return True
            if anwesenheit == ANWESEND_JEMAND:
                return jemand
            falsch = anwesenheit != ANWESEND_ZUHAUSE
            # Ohne bekannten Standort wird im Zweifel gesendet.
            return self.user_zuhause(self.user_von(ziel)) is not falsch

        return [ziel for ziel in ziele if passt(ziel)]

    def _doppelt(self, key: str, nachricht: Nachricht, regeln: dict[str, Any]) -> str:
        """Kennung der Sperre, unter der gleiche Nachrichten zählen."""
        if regeln[CONF_SPERRE_ART] == SPERRE_INHALT:
            return _tag(key, nachricht.titel, nachricht.text)
        return key

    # ---- Versand --------------------------------------------------------

    async def async_senden(
        self,
        text: str = "",
        *,
        meldung: str | None = None,
        quelle: Quelle | None = None,
        titel: str | None = None,
        werte: dict[str, Any] | None = None,
        url: str | None = None,
        wichtigkeit: str | None = None,
        ton: str | None = None,
        anruf: bool = False,
        tag: str | None = None,
        regeln: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Nachricht nach ihren Einstellungen verschicken.

        Eigene Einstellungen gehen vor, sonst gilt, was die Automation mitgibt.
        """
        if regeln is None:
            regeln = self.regeln(quelle, meldung)
        name = quelle.name if quelle else meldung or "Nachrichtenzentrale"
        quelle_id = quelle.id if quelle else ALLGEMEIN
        key = schluessel(quelle_id, meldung)
        alle = {**(werte or {}), "titel": titel or "", "nachricht": text}
        fertiger_titel = fuelle(regeln[CONF_TITEL], alle) or titel or name
        nachricht = Nachricht(
            # Nie leer: Bark verwirft Nachrichten ohne Text.
            text=fuelle(regeln[CONF_NACHRICHT], alle) or text or fertiger_titel,
            titel=fertiger_titel,
            gruppe=name,
            stufe=regeln[CONF_WICHTIGKEIT] or wichtigkeit or ACTIVE,
            url=fuelle(regeln[CONF_LINK], alle) or url or None,
            ton=regeln[CONF_TON] or ton or None,
            anruf=anruf,
            tag=tag or None,
            icon=regeln[CONF_ICON] or None,
            ansage=fuelle(regeln[CONF_ANSAGE], alle) or None,
        )
        if regeln[CONF_ERSETZEN] == ERSETZEN_KENNUNG and regeln[CONF_KENNUNG]:
            # Gilt für alle Nachrichten einer Automation mit derselben Kennung.
            nachricht.tag = _tag(quelle_id, fuelle(regeln[CONF_KENNUNG], alle))
        elif regeln[CONF_ERSETZEN] != ERSETZEN_NEIN:
            nachricht.tag = _tag(key)
        herkunft = {"schluessel": key, "meldung": meldung}

        sperre = self._doppelt(key, nachricht, regeln) if regeln[CONF_SPERRE] else None
        jetzt = dt_util.utcnow()
        self._gesperrt = {k: bis for k, bis in self._gesperrt.items() if bis > jetzt}
        if sperre in self._gesperrt:
            return self._merke(
                nachricht, "unterdrueckt", grund="doppelt", herkunft=herkunft
            )

        auswahl = regeln[CONF_EMPFAENGER]
        if auswahl is None:
            auswahl = self.option(CONF_STANDARD_EMPFAENGER)
        if not (ziele := self.ziele(auswahl)):
            return self._merke(
                nachricht, "unterdrueckt", grund="kein_empfaenger", herkunft=herkunft
            )
        if regeln[CONF_ERINNERN] and not self._erledigt(regeln):
            # Ohne Kennung ließe sich die Erinnerung nicht zuordnen.
            nachricht.tag = nachricht.tag or _tag(key, nachricht.titel, nachricht.text)
            self.warteliste.erinnere(nachricht, auswahl, regeln, herkunft)
        if sperre:
            self._gesperrt[sperre] = jetzt + timedelta(minutes=regeln[CONF_SPERRE])
        try:
            return await self._async_nach_regeln(nachricht, ziele, regeln, herkunft)
        except HomeAssistantError:
            # Nicht angekommen: Der nächste Versuch darf durch.
            self._gesperrt.pop(sperre or "", None)
            raise

    async def _async_nach_regeln(
        self,
        nachricht: Nachricht,
        ziele: list[ConfigSubentry],
        regeln: dict[str, Any],
        herkunft: dict[str, Any],
    ) -> dict[str, Any]:
        """Anwesenheit und Ruhezeit anwenden, dann verteilen oder aufheben."""
        anwesenheit = regeln[CONF_ANWESENHEIT]
        jetzt = self._nach_anwesenheit(ziele, anwesenheit)
        weg = [z for z in ziele if z not in jetzt]
        grund = None
        wartet: list[ConfigSubentry] = []

        def hebe_auf(auf: str, geraete: list[ConfigSubentry]) -> None:
            # Eine Ansage Stunden später hilft niemandem.
            geraete = [g for g in geraete if not ist_lautsprecher(g)]
            if not geraete:
                return
            self.warteliste.hebe_auf(
                auf,
                nachricht,
                [g.data[CONF_KUERZEL] for g in geraete],
                regeln,
                herkunft,
            )
            wartet.extend(geraete)

        if weg:
            unterwegs = anwesenheit == ANWESEND_UNTERWEGS
            grund = "niemand_unterwegs" if unterwegs else "niemand_zuhause"
            if regeln[CONF_NACHHOLEN] and not unterwegs:
                hebe_auf(JEMAND if anwesenheit == ANWESEND_JEMAND else HEIM, weg)

        # Notfälle kommen immer durch, auch in der Ruhezeit.
        if jetzt and nachricht.stufe != CRITICAL and self.ruhezeit_jetzt():
            modus = regeln[CONF_RUHEZEIT]
            if modus in (RUHE_VERWERFEN, RUHE_SAMMELN):
                grund = "ruhezeit"
                if modus == RUHE_SAMMELN:
                    hebe_auf(RUHE, jetzt)
                jetzt = []
            else:
                if modus == RUHE_LEISE:
                    nachricht = replace(nachricht, stufe=PASSIVE, anruf=False)
                # Lautsprecher bleiben in der Ruhezeit immer still.
                if not (jetzt := [z for z in jetzt if not ist_lautsprecher(z)]):
                    grund = "ruhezeit"

        if jetzt:
            return await self._async_verteilen(nachricht, jetzt, herkunft, wartet)
        return self._merke(
            nachricht,
            "wartet" if wartet else "unterdrueckt",
            grund=grund,
            herkunft=herkunft,
            wartet=wartet,
        )

    async def async_direkt(
        self, nachricht: Nachricht, auswahl: list[str]
    ) -> dict[str, Any]:
        """Selbst geschriebene Nachricht ohne Regeln verschicken."""
        if not (ziele := self.ziele(auswahl)):
            return self._merke(nachricht, "unterdrueckt", grund="kein_empfaenger")
        return await self._async_verteilen(nachricht, ziele)

    async def async_erneut(self, eintrag_id: str) -> dict[str, Any] | None:
        """Nachricht aus dem Verlauf noch einmal verschicken."""
        for eintrag in self.verlauf:
            if eintrag.get("id") == eintrag_id and (alt := eintrag.get("erneut")):
                return await self.async_direkt(
                    Nachricht(**alt["nachricht"]), alt["ziele"]
                )
        return None

    async def async_test(self, empfaenger: str) -> dict[str, Any]:
        """Testnachricht an ein Gerät, ohne Regeln."""
        sub = self.empfaenger[empfaenger]
        return await self._async_verteilen(
            Nachricht(
                text=f"{self.anzeige(sub)} ist richtig eingerichtet.",
                titel="Testnachricht",
                gruppe="Test",
            ),
            [sub],
        )

    async def _async_verteilen(
        self,
        nachricht: Nachricht,
        ziele: list[ConfigSubentry],
        herkunft: dict[str, Any] | None = None,
        wartet: list[ConfigSubentry] | None = None,
    ) -> dict[str, Any]:
        ergebnisse = await asyncio.gather(
            *(self._async_zustellen(nachricht, ziel) for ziel in ziele)
        )
        fehler = {
            self.anzeige(ziel): err
            for ziel, err in zip(ziele, ergebnisse, strict=True)
            if err is not None
        }
        angekommen = [
            ziel
            for ziel, err in zip(ziele, ergebnisse, strict=True)
            if err is None
        ]
        gesendet = [self.anzeige(ziel) for ziel in angekommen]
        gesendet += await self._async_ersatz(nachricht, ziele, angekommen)
        status = "gesendet" if not fehler else "teilweise" if gesendet else "fehler"
        eintrag = self._merke(
            nachricht,
            status,
            gesendet=gesendet,
            fehler=fehler,
            herkunft=herkunft,
            ziele=ziele,
            wartet=wartet,
        )
        for name, err in fehler.items():
            _LOGGER.warning("Zustellung an %s fehlgeschlagen: %s", name, err)
        if not gesendet:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="versand_fehlgeschlagen",
                translation_placeholders={
                    "fehler": "; ".join(f"{n}: {e}" for n, e in fehler.items())
                },
            )
        return eintrag

    async def _async_ersatz(
        self,
        nachricht: Nachricht,
        ziele: list[ConfigSubentry],
        angekommen: list[ConfigSubentry],
    ) -> list[str]:
        """User, bei denen Bark ganz ausfiel, über die App erreichen."""
        erreicht = {self.user_von(z) for z in angekommen if not ist_lautsprecher(z)}
        gesendet = []
        for kuerzel in dict.fromkeys(
            self.user_von(z) for z in ziele if z.data[CONF_ART] == ART_BARK
        ):
            user = self.user.get(kuerzel or "")
            if user is None or kuerzel in erreicht or not user.get(CONF_ERSATZ):
                continue
            # Diesen Weg gerade schon vergeblich versucht?
            if any(z.data.get(CONF_DIENST) == user[CONF_ERSATZ] for z in ziele):
                continue
            try:
                await self._async_app(nachricht, user[CONF_ERSATZ])
            except Exception as err:  # Darf die anderen nie blockieren.
                _LOGGER.warning("Ersatzweg für %s fehlgeschlagen: %s", user["name"], err)
            else:
                gesendet.append(f"{user['name']} (Ersatzweg)")
        return gesendet

    async def _async_zustellen(
        self, nachricht: Nachricht, ziel: ConfigSubentry
    ) -> str | None:
        """An einen Empfänger zustellen, liefert den Fehlertext oder None."""
        try:
            if ziel.data[CONF_ART] == ART_BARK:
                await self._async_bark(nachricht, ziel)
            elif ist_lautsprecher(ziel):
                await self._async_ansage(nachricht, ziel)
            else:
                await self._async_app(nachricht, ziel.data[CONF_DIENST])
        except VersandFehler as err:
            return str(err)
        except Exception as err:  # Ein Empfänger darf die anderen nie blockieren.
            _LOGGER.exception("Unerwarteter Fehler bei der Zustellung")
            return type(err).__name__
        return None

    async def _async_bark(self, nachricht: Nachricht, ziel: ConfigSubentry) -> None:
        if not (basis := self.entry.data.get(CONF_BARK_URL)):
            raise VersandFehler("Kein Bark-Server eingetragen")
        daten: dict[str, Any] = {
            "device_key": ziel.data[CONF_BARK_KEY],
            "title": nachricht.titel,
            "body": nachricht.text,
            "group": nachricht.gruppe,
            "level": BARK_LEVEL.get(nachricht.stufe, nachricht.stufe),
        }
        if nachricht.url:
            daten["url"] = self._link(
                nachricht.url, bool(ziel.data.get(CONF_IM_BROWSER))
            )
        if nachricht.ton:
            daten["sound"] = nachricht.ton
        if nachricht.anruf:
            daten["call"] = "1"
        if nachricht.tag:
            daten["id"] = nachricht.tag
        if icon := self._icon_url(nachricht):
            daten["icon"] = icon

        session = async_get_clientsession(self.hass)
        grund = ""
        for versuch in range(VERSUCHE):
            if versuch:
                await asyncio.sleep(PAUSE)
            try:
                async with session.post(
                    f"{basis}/push", json=daten, timeout=ClientTimeout(total=ZEITLIMIT)
                ) as antwort:
                    # Auch eine Ablehnung zeigt, dass der Server läuft.
                    self._bark_status(
                        f"HTTP {antwort.status}" if antwort.status >= 500 else None
                    )
                    if antwort.status < 400:
                        return
                    grund = f"Bark-Server antwortet mit HTTP {antwort.status}"
                    # Falscher Key o. Ä.: Wiederholen hilft nicht.
                    if antwort.status < 500 and antwort.status != 429:
                        break
            except TimeoutError:
                self._bark_status("Antwortet nicht")
                # Kann schon angekommen sein, daher nicht doppelt senden.
                raise VersandFehler("Bark-Server antwortet nicht") from None
            except ClientError as err:
                grund = f"Bark-Server nicht erreichbar ({type(err).__name__})"
                self._bark_status(f"Nicht erreichbar ({type(err).__name__})")
        raise VersandFehler(grund)

    def _link(self, url: str, im_browser: bool) -> str:
        """Link für Bark: Seiten von Home Assistant öffnen dessen App."""
        basis = self.basis()
        # Auch die volle Adresse der eigenen Instanz führt in die App.
        pfad = url.removeprefix(basis) if basis else url
        if not pfad.startswith("/"):
            return url
        if im_browser or pfad.startswith(KEINE_SEITE):
            return f"{basis}{pfad}" if basis else url
        return f"{APP_LINK}{pfad}"

    def basis(self) -> str | None:
        """Adresse von Home Assistant, möglichst von unterwegs erreichbar."""
        try:
            return get_url(self.hass, prefer_external=True).rstrip("/")
        except NoURLAvailableError:
            return None

    def _icon_url(self, nachricht: Nachricht) -> str | None:
        if not nachricht.icon or not (basis := self.basis()):
            return None
        return f"{basis}{ICON_URL}/{nachricht.icon}"

    async def _async_ansage(self, nachricht: Nachricht, ziel: ConfigSubentry) -> None:
        text = sprechtext(
            nachricht.ansage or nachricht.titel, nachricht.ansage or nachricht.text
        )
        if not text:
            raise VersandFehler("Kein Text zum Vorlesen")
        try:
            await self.ansager.async_sprich(
                text,
                dict(ziel.data),
                self.option(CONF_TTS_DIENST),
                self.option(CONF_TTS_STIMME),
            )
        except HomeAssistantError as err:
            raise VersandFehler(str(err) or type(err).__name__) from err

    async def _async_app(self, nachricht: Nachricht, dienst: str) -> None:
        push: dict[str, Any] = {
            "interruption-level": APP_LEVEL.get(nachricht.stufe, nachricht.stufe)
        }
        daten: dict[str, Any] = {"push": push, "group": nachricht.gruppe}
        if nachricht.stufe == CRITICAL:
            push["sound"] = {"name": "default", "critical": 1, "volume": 1.0}
        elif nachricht.stufe == PASSIVE:
            push["sound"] = "none"
        if nachricht.stufe in (TIME_SENSITIVE, CRITICAL):  # Android
            daten |= {"ttl": 0, "priority": "high"}
        if nachricht.url:
            daten |= {"url": nachricht.url, "clickAction": nachricht.url}
        if nachricht.tag:
            daten["tag"] = nachricht.tag
        if icon := self._icon_url(nachricht):
            daten["icon_url"] = icon  # nur Android
        try:
            async with asyncio.timeout(ZEITLIMIT * 2):
                await self.hass.services.async_call(
                    "notify",
                    dienst.removeprefix("notify."),
                    {
                        "title": nachricht.titel,
                        "message": nachricht.text,
                        "data": daten,
                    },
                    blocking=True,
                )
        except TimeoutError:
            raise VersandFehler("Home-Assistant-App antwortet nicht") from None
        except HomeAssistantError as err:
            raise VersandFehler(str(err) or type(err).__name__) from err

    # ---- Aufgehobenes und Erinnerungen ----------------------------------

    def _erledigt(self, regeln: dict[str, Any]) -> bool:
        entity_id = regeln[CONF_ERLEDIGT_ENTITY]
        return bool(entity_id) and erledigt(regeln, self.hass.states.get(entity_id))

    async def _async_zustand(self, event: Event) -> None:
        """Jemand kommt heim, etwas ist erledigt oder eine Regel trifft zu."""
        entity_id = event.data["entity_id"]
        self.ausloeser.geaendert(entity_id, event.data["new_state"])
        for eintrag in list(self.warteliste.erinnerungen):
            if eintrag["regeln"][CONF_ERLEDIGT_ENTITY] == entity_id and erledigt(
                eintrag["regeln"], event.data["new_state"]
            ):
                self.warteliste.beende(eintrag)
                self._geaendert()
        if entity_id.startswith("person."):
            await self._async_heimgekommen()

    async def _async_takt(self, jetzt: datetime | None = None) -> None:
        """Regelmäßig nachsehen, was fällig ist. Übersteht so auch Neustarts."""
        geprueft = self.bark["geprueft"]
        if (
            geprueft
            and dt_util.now() - datetime.fromisoformat(geprueft) >= BARK_TAKT
        ):
            self.entry.async_create_background_task(
                self.hass, self.async_pruefe_bark(), "nachrichtenzentrale bark"
            )
        if self.warteliste.verfallen():
            self._geaendert()
        await self._async_heimgekommen()
        if self.warteliste.wartend and not self.ruhezeit_jetzt():
            await self._async_zusammenfassen()
        for eintrag in self.warteliste.faellige():
            await self._async_erinnern(eintrag)

    async def _async_heimgekommen(self) -> None:
        """Nachrichten nachholen, auf die zuhause gewartet wurde."""
        if not self.warteliste.wartend:
            return
        da = {
            kuerzel
            for kuerzel, sub in self.empfaenger.items()
            if self.user_zuhause(self.user_von(sub))
        }
        faellig = self.warteliste.nimm(HEIM, da)
        # Kurz nach einem Neustart sind Standorte unbekannt, das zählt hier nicht.
        personen = self.option(CONF_PERSONEN) or self.hass.states.async_entity_ids(
            "person"
        )
        if any(self._ist_da(person) for person in personen):
            faellig += self.warteliste.nimm(JEMAND)
        for eintrag in faellig:
            nachricht = Nachricht(**eintrag["nachricht"])
            nachricht.text = mit_zeit(nachricht.text, eintrag["erstellt"])
            if ziele := self.ziele(eintrag["ziele"]):
                await self._async_still(
                    self._async_nach_regeln(
                        nachricht,
                        ziele,
                        {**eintrag["regeln"], CONF_ANWESENHEIT: ANWESEND_EGAL},
                        eintrag["herkunft"],
                    )
                )

    async def _async_zusammenfassen(self) -> None:
        """Gesammelte Nachrichten nach der Ruhezeit gebündelt schicken."""
        eintraege = self.warteliste.nimm(RUHE)
        # Geräte mit denselben Nachrichten bekommen dieselbe Zusammenfassung.
        gruppen: dict[tuple[int, ...], list[str]] = {}
        for kuerzel in self.empfaenger:
            if nummern := tuple(
                i for i, e in enumerate(eintraege) if kuerzel in e["ziele"]
            ):
                gruppen.setdefault(nummern, []).append(kuerzel)
        for nummern, geraete in gruppen.items():
            teile = [eintraege[i] for i in nummern]
            await self._async_still(
                self._async_verteilen(
                    zusammenfassung(teile),
                    self.ziele(geraete),
                    teile[0]["herkunft"] if len(teile) == 1 else None,
                )
            )

    async def _async_erinnern(self, eintrag: dict[str, Any]) -> None:
        """Noch einmal senden, wenn die Sache nicht erledigt ist."""
        regeln = eintrag["regeln"]
        if self._erledigt(regeln):
            self.warteliste.beende(eintrag)
            self._geaendert()
            return
        self.warteliste.verschiebe(eintrag)
        nachricht = Nachricht(**eintrag["nachricht"])
        nachricht.titel = f"Erinnerung: {nachricht.titel}"
        ziele = self._nach_anwesenheit(
            self.ziele(eintrag["auswahl"]), regeln[CONF_ANWESENHEIT]
        )
        stumm = (
            nachricht.stufe != CRITICAL
            and self.ruhezeit_jetzt()
            and (
                regeln[CONF_RUHEZEIT] in (RUHE_VERWERFEN, RUHE_SAMMELN)
                or all(ist_lautsprecher(z) for z in ziele)
            )
        )
        if stumm or not ziele:
            return  # Zählt nicht mit, später neuer Versuch.
        eintrag["uebrig"] -= 1
        if eintrag["uebrig"] <= 0:
            self.warteliste.erinnerungen.remove(eintrag)
        await self._async_still(
            self._async_nach_regeln(
                nachricht,
                ziele,
                {**regeln, CONF_ANWESENHEIT: ANWESEND_EGAL},
                eintrag["herkunft"],
            )
        )

    @staticmethod
    async def _async_still(versand: Any) -> None:
        """Im Hintergrund senden. Fehler stehen im Verlauf und im Protokoll."""
        try:
            await versand
        except HomeAssistantError:
            pass

    @callback
    def verwirf(self, eintrag_id: str) -> bool:
        """Aufgehobene Nachricht oder Erinnerung von Hand entfernen."""
        if gefunden := self.warteliste.entferne(eintrag_id):
            self._geaendert()
        return gefunden

    # ---- Verlauf --------------------------------------------------------

    @callback
    def _merke(
        self,
        nachricht: Nachricht,
        status: str,
        *,
        grund: str | None = None,
        gesendet: list[str] | None = None,
        fehler: dict[str, str] | None = None,
        herkunft: dict[str, Any] | None = None,
        ziele: list[ConfigSubentry] | None = None,
        wartet: list[ConfigSubentry] | None = None,
    ) -> dict[str, Any]:
        alle = [*(ziele or []), *(wartet or [])]
        eintrag = {
            "id": uuid4().hex,
            "zeit": dt_util.now().isoformat(timespec="seconds"),
            "name": nachricht.gruppe,
            **(herkunft or {}),
            "titel": nachricht.titel,
            "nachricht": nachricht.text,
            "wichtigkeit": nachricht.stufe,
            "status": status,
            "grund": grund,
            "empfaenger": gesendet or [],
            "wartet": [self.anzeige(z) for z in wartet or []],
            "fehler": fehler or {},
            "user": list(dict.fromkeys(u for z in alle if (u := self.user_von(z)))),
        }
        if alle:
            eintrag["erneut"] = {
                "nachricht": asdict(nachricht),
                "ziele": [z.data[CONF_KUERZEL] for z in alle],
            }
        self.verlauf.insert(0, eintrag)
        del self.verlauf[self._verlauf_max :]
        self._geaendert()
        return eintrag


def geladene_zentrale(hass: HomeAssistant) -> Zentrale | None:
    """Die laufende Zentrale, falls eingerichtet."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    return None
