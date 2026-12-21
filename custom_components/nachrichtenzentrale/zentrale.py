"""Kern der Nachrichtenzentrale: Regeln, Versand und Verlauf."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import time
import logging
from typing import Any

from aiohttp import ClientError, ClientTimeout

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import STATE_HOME, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util, slugify

from .const import (
    ACTIVE,
    ART_BARK,
    CONF_ART,
    CONF_BARK_KEY,
    CONF_BARK_URL,
    CONF_DIENST,
    CONF_EMPFAENGER,
    CONF_KUERZEL,
    CONF_NUR_ZUHAUSE,
    CONF_PERSONEN,
    CONF_RUHE_AKTIV,
    CONF_RUHE_BIS,
    CONF_RUHE_VON,
    CONF_RUHEZEIT,
    CONF_TON,
    CONF_VERLAUF_MAX,
    CONF_WICHTIGKEIT,
    CRITICAL,
    DOMAIN,
    PASSIVE,
    RUHE_LEISE,
    RUHE_VERWERFEN,
    STANDARD_KATEGORIE,
    STANDARD_OPTIONEN,
    SUB_EMPFAENGER,
    SUB_KATEGORIE,
    TIME_SENSITIVE,
)

_LOGGER = logging.getLogger(__name__)

VERSUCHE = 3
PAUSE = 2
ZEITLIMIT = 10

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


class Zentrale:
    """Entscheidet, welche Nachricht wohin geht, und verschickt sie."""

    def __init__(self, hass: HomeAssistant, entry: ZentraleEntry) -> None:
        """Initialisieren."""
        self.hass = hass
        self.entry = entry
        self.verlauf: list[dict[str, Any]] = []
        self._store = verlauf_store(hass, entry.entry_id)
        self._listener: set[Callable[[], None]] = set()

    async def async_laden(self) -> None:
        """Verlauf laden."""
        if daten := await self._store.async_load():
            self.verlauf = daten["verlauf"][: self._verlauf_max]

    async def async_speichern(self) -> None:
        """Verlauf sofort sichern."""
        await self._store.async_save(self._daten())

    @callback
    def _daten(self) -> dict[str, Any]:
        return {"verlauf": self.verlauf}

    @property
    def kategorien(self) -> dict[str, ConfigSubentry]:
        """Alle Kategorien nach Kürzel."""
        return subentries(self.entry, SUB_KATEGORIE)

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

    # ---- Schalter -------------------------------------------------------

    def ist_aktiv(self, kategorie: str, empfaenger: str) -> bool:
        """Bekommt dieser Empfänger diese Kategorie?"""
        kat = self.kategorien.get(kategorie)
        return kat is not None and empfaenger in kat.data[CONF_EMPFAENGER]

    @callback
    def setze(self, kategorie: str, empfaenger: str, an: bool) -> None:
        """Kategorie für einen Empfänger ein- oder ausschalten."""
        kat = self.kategorien[kategorie]
        liste = [e for e in kat.data[CONF_EMPFAENGER] if e != empfaenger]
        if an:
            liste.append(empfaenger)
        self.hass.config_entries.async_update_subentry(
            self.entry, kat, data={**kat.data, CONF_EMPFAENGER: liste}
        )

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

    def finde_kategorie(self, name: str) -> ConfigSubentry:
        """Kategorie über Kürzel oder Namen finden."""
        kategorien = self.kategorien
        if kat := kategorien.get(name) or kategorien.get(slugify(name)):
            return kat
        for kat in kategorien.values():
            if kat.title.casefold() == name.strip().casefold():
                return kat
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="kategorie_unbekannt",
            translation_placeholders={
                "kategorie": name,
                "vorhanden": ", ".join(k.title for k in kategorien.values()) or "–",
            },
        )

    # ---- Versand --------------------------------------------------------

    async def async_senden(
        self,
        kategorie: str,
        text: str,
        *,
        titel: str | None = None,
        url: str | None = None,
        wichtigkeit: str | None = None,
        ton: str | None = None,
        anruf: bool = False,
        tag: str | None = None,
    ) -> dict[str, Any]:
        """Nachricht nach den Regeln der Kategorie verschicken."""
        kat = self.finde_kategorie(kategorie)
        regeln = {**STANDARD_KATEGORIE, **kat.data}
        nachricht = Nachricht(
            text=text,
            titel=titel or kat.title,
            gruppe=kat.title,
            stufe=wichtigkeit or regeln[CONF_WICHTIGKEIT],
            url=url or None,
            ton=ton or regeln.get(CONF_TON),
            anruf=anruf,
            tag=tag or None,
        )

        if regeln[CONF_NUR_ZUHAUSE] and not self.jemand_zuhause():
            return self._merke(nachricht, "unterdrueckt", grund="niemand_zuhause")

        # Notfälle kommen immer durch, auch in der Ruhezeit.
        if nachricht.stufe != CRITICAL and self.ruhezeit_jetzt():
            if regeln[CONF_RUHEZEIT] == RUHE_VERWERFEN:
                return self._merke(nachricht, "unterdrueckt", grund="ruhezeit")
            if regeln[CONF_RUHEZEIT] == RUHE_LEISE:
                nachricht.stufe = PASSIVE
                nachricht.anruf = False

        ziele = [
            sub
            for kuerzel, sub in self.empfaenger.items()
            if kuerzel in regeln[CONF_EMPFAENGER]
        ]
        if not ziele:
            return self._merke(nachricht, "unterdrueckt", grund="kein_empfaenger")
        return await self._async_verteilen(nachricht, ziele)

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
        self, nachricht: Nachricht, ziele: list[ConfigSubentry]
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
        eintrag = self._merke(nachricht, status, gesendet=gesendet, fehler=fehler)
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
                await self._async_bark(nachricht, ziel.data[CONF_BARK_KEY])
            else:
                await self._async_app(nachricht, ziel.data[CONF_DIENST])
        except VersandFehler as err:
            return str(err)
        except Exception as err:  # Ein Empfänger darf die anderen nie blockieren.
            _LOGGER.exception("Unerwarteter Fehler bei der Zustellung")
            return type(err).__name__
        return None

    async def _async_bark(self, nachricht: Nachricht, key: str) -> None:
        if not (basis := self.entry.data.get(CONF_BARK_URL)):
            raise VersandFehler("Kein Bark-Server eingetragen")
        daten: dict[str, Any] = {
            "device_key": key,
            "title": nachricht.titel,
            "body": nachricht.text,
            "group": nachricht.gruppe,
            "level": BARK_LEVEL.get(nachricht.stufe, nachricht.stufe),
        }
        if nachricht.url:
            daten["url"] = self._absolute_url(nachricht.url)
        if nachricht.ton:
            daten["sound"] = nachricht.ton
        if nachricht.anruf:
            daten["call"] = "1"
        if nachricht.tag:
            daten["id"] = nachricht.tag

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

    def _absolute_url(self, url: str) -> str:
        """Dashboard-Pfade für Bark zur vollen Adresse ergänzen."""
        if not url.startswith("/"):
            return url
        basis = self.hass.config.external_url or self.hass.config.internal_url
        return f"{basis.rstrip('/')}{url}" if basis else url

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
    ) -> dict[str, Any]:
        eintrag = {
            "zeit": dt_util.now().isoformat(timespec="seconds"),
            "kategorie": nachricht.gruppe,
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
