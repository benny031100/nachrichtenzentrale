"""Kern der Nachrichtenzentrale: Regeln, Versand und Verlauf."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import time
import logging
import re
from typing import Any

from aiohttp import ClientError, ClientTimeout

from homeassistant.config_entries import ConfigEntry, ConfigEntryState, ConfigSubentry
from homeassistant.const import STATE_HOME, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    ACTIVE,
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
    CRITICAL,
    DOMAIN,
    PASSIVE,
    RUHE_LEISE,
    RUHE_VERWERFEN,
    STANDARD_MELDUNG,
    STANDARD_OPTIONEN,
    SUB_EMPFAENGER,
    TIME_SENSITIVE,
)
from .icons import ICON_URL
from .quellen import ALLGEMEIN, Quelle, Quellen, schluessel

_LOGGER = logging.getLogger(__name__)

VERSUCHE = 3
PAUSE = 2
ZEITLIMIT = 10
APP_LINK = "homeassistant://navigate"
KEINE_SEITE = ("/api/", "/local/", "/hacsfiles/")
PLATZHALTER = re.compile(r"\{(\w+)\}")

BARK_LEVEL = {TIME_SENSITIVE: "timeSensitive"}
APP_LEVEL = {TIME_SENSITIVE: "time-sensitive"}

type ZentraleEntry = ConfigEntry[Zentrale]


class VersandFehler(Exception):
    """Eine Nachricht konnte einem Empfänger nicht zugestellt werden."""


@dataclass(slots=True)
class Nachricht:
    """Eine fertig aufbereitete Nachricht."""

    text: str
    titel: str
    gruppe: str
    stufe: str = ACTIVE
    url: str | None = None
    ton: str | None = None
    anruf: bool = False
    tag: str | None = None
    icon: str | None = None


def verlauf_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Speicher für den Verlauf."""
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


class Zentrale:
    """Entscheidet, welche Nachricht wohin geht, und verschickt sie."""

    def __init__(self, hass: HomeAssistant, entry: ZentraleEntry) -> None:
        """Initialisieren."""
        self.hass = hass
        self.entry = entry
        self.quellen = Quellen(hass)
        self.verlauf: list[dict[str, Any]] = []
        self._store = verlauf_store(hass, entry.entry_id)
        self._listener: set[Callable[[], None]] = set()

    async def async_laden(self) -> None:
        """Verlauf laden."""
        if daten := await self._store.async_load():
            # Einträge aus Version 1 nennen noch die Kategorie.
            self.verlauf = [
                {"name": e.get("kategorie", ""), **e}
                for e in daten["verlauf"][: self._verlauf_max]
            ]

    async def async_speichern(self) -> None:
        """Verlauf sofort sichern."""
        await self._store.async_save(self._daten())

    @callback
    def _daten(self) -> dict[str, Any]:
        return {"verlauf": self.verlauf}

    @property
    def empfaenger(self) -> dict[str, ConfigSubentry]:
        """Alle Empfänger nach Kürzel."""
        return subentries(self.entry, SUB_EMPFAENGER)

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
        """Alle Entitäten aktualisieren."""
        for listener in list(self._listener):
            listener()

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
        self.setze_optionen(**{CONF_MELDUNGEN: meldungen})

    def regeln(self, quelle: Quelle | None, meldung: str | None) -> dict[str, Any]:
        """Was für diese Nachricht gilt."""
        eigene = self.meldungen.get(schluessel(quelle.id, meldung)) if quelle else None
        if eigene is None and (meldung or not quelle):
            eigene = self.meldungen.get(schluessel(ALLGEMEIN, meldung))
        return {**STANDARD_MELDUNG, **(eigene or {})}

    @callback
    def raeume_auf(self) -> None:
        """Gelöschte Empfänger aus allen Einstellungen entfernen."""
        da = self.empfaenger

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

    def jemand_zuhause(self) -> bool:
        """Ist jemand zuhause? Im Zweifel ja, damit nichts verloren geht."""
        personen = self.option(CONF_PERSONEN) or self.hass.states.async_entity_ids(
            "person"
        )
        bekannt = [
            state.state
            for person in personen
            if (state := self.hass.states.get(person))
            and state.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE)
        ]
        return not bekannt or STATE_HOME in bekannt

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
        )
        herkunft = {
            "schluessel": schluessel(quelle.id if quelle else ALLGEMEIN, meldung),
            "meldung": meldung,
        }

        if regeln[CONF_NUR_ZUHAUSE] and not self.jemand_zuhause():
            return self._merke(
                nachricht, "unterdrueckt", grund="niemand_zuhause", herkunft=herkunft
            )

        # Notfälle kommen immer durch, auch in der Ruhezeit.
        if nachricht.stufe != CRITICAL and self.ruhezeit_jetzt():
            if regeln[CONF_RUHEZEIT] == RUHE_VERWERFEN:
                return self._merke(
                    nachricht, "unterdrueckt", grund="ruhezeit", herkunft=herkunft
                )
            if regeln[CONF_RUHEZEIT] == RUHE_LEISE:
                nachricht.stufe = PASSIVE
                nachricht.anruf = False

        gewaehlt = regeln[CONF_EMPFAENGER]
        if gewaehlt is None:
            gewaehlt = self.option(CONF_STANDARD_EMPFAENGER)
        ziele = [
            sub
            for kuerzel, sub in self.empfaenger.items()
            if gewaehlt is None or kuerzel in gewaehlt
        ]
        if not ziele:
            return self._merke(
                nachricht, "unterdrueckt", grund="kein_empfaenger", herkunft=herkunft
            )
        return await self._async_verteilen(nachricht, ziele, herkunft)

    async def async_test(self, empfaenger: str) -> dict[str, Any]:
        """Testnachricht an einen Empfänger, ohne Regeln."""
        sub = self.empfaenger[empfaenger]
        return await self._async_verteilen(
            Nachricht(
                text=f"{sub.title} ist richtig eingerichtet.",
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
    ) -> dict[str, Any]:
        ergebnisse = await asyncio.gather(
            *(self._async_zustellen(nachricht, ziel) for ziel in ziele)
        )
        fehler = {
            ziel.title: err
            for ziel, err in zip(ziele, ergebnisse, strict=True)
            if err is not None
        }
        gesendet = [ziel.title for ziel in ziele if ziel.title not in fehler]
        status = "gesendet" if not fehler else "teilweise" if gesendet else "fehler"
        eintrag = self._merke(
            nachricht, status, gesendet=gesendet, fehler=fehler, herkunft=herkunft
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

    async def _async_zustellen(
        self, nachricht: Nachricht, ziel: ConfigSubentry
    ) -> str | None:
        """An einen Empfänger zustellen, liefert den Fehlertext oder None."""
        try:
            if ziel.data[CONF_ART] == ART_BARK:
                await self._async_bark(nachricht, ziel)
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
                    if antwort.status < 400:
                        return
                    grund = f"Bark-Server antwortet mit HTTP {antwort.status}"
                    # Falscher Key o. Ä.: Wiederholen hilft nicht.
                    if antwort.status < 500 and antwort.status != 429:
                        break
            except TimeoutError:
                # Kann schon angekommen sein, daher nicht doppelt senden.
                raise VersandFehler("Bark-Server antwortet nicht") from None
            except ClientError as err:
                grund = f"Bark-Server nicht erreichbar ({type(err).__name__})"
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
    ) -> dict[str, Any]:
        eintrag = {
            "zeit": dt_util.now().isoformat(timespec="seconds"),
            "name": nachricht.gruppe,
            **(herkunft or {}),
            "titel": nachricht.titel,
            "nachricht": nachricht.text,
            "wichtigkeit": nachricht.stufe,
            "status": status,
            "grund": grund,
            "empfaenger": gesendet or [],
            "fehler": fehler or {},
        }
        self.verlauf.insert(0, eintrag)
        del self.verlauf[self._verlauf_max :]
        self._store.async_delay_save(self._daten, 10)
        self.melden()
        return eintrag


def geladene_zentrale(hass: HomeAssistant) -> Zentrale | None:
    """Die laufende Zentrale, falls eingerichtet."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    return None
