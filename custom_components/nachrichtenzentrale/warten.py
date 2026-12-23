"""Aufgehobene Nachrichten und laufende Erinnerungen."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import State
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ERINNERN,
    CONF_ERINNERN_MAX,
    CONF_ERLEDIGT_ENTITY,
    CONF_ERLEDIGT_IST,
    CONF_ERLEDIGT_ZUSTAND,
)

# Worauf eine aufgehobene Nachricht wartet
RUHE = "ruhe"
HEIM = "heim"
JEMAND = "jemand"

HALTBAR = timedelta(hours=48)
MAX_WARTEND = 200
MAX_TEXT = 1500


@dataclass(slots=True)
class Nachricht:
    """Eine fertig aufbereitete Nachricht."""

    text: str
    titel: str
    gruppe: str
    stufe: str = "active"
    url: str | None = None
    ton: str | None = None
    anruf: bool = False
    tag: str | None = None
    icon: str | None = None
    ansage: str | None = None


def erledigt(regeln: dict[str, Any], state: State | None) -> bool:
    """Ist der Zustand erreicht, der eine Erinnerung beendet?"""
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return False
    gleich = state.state.casefold() == regeln[CONF_ERLEDIGT_ZUSTAND].strip().casefold()
    return gleich is bool(regeln[CONF_ERLEDIGT_IST])


def mit_zeit(text: str, erstellt: str) -> str:
    """Bei verspäteten Nachrichten den ursprünglichen Zeitpunkt nennen."""
    zeit = dt_util.as_local(datetime.fromisoformat(erstellt))
    muster = "%H:%M" if zeit.date() == dt_util.now().date() else "%d.%m. %H:%M"
    return f"{text} ({zeit.strftime(muster)} Uhr)"


def zusammenfassung(eintraege: list[dict[str, Any]]) -> Nachricht:
    """Mehrere aufgehobene Nachrichten zu einer verbinden."""
    if len(eintraege) == 1:
        einzeln = Nachricht(**eintraege[0]["nachricht"])
        einzeln.text = mit_zeit(einzeln.text, eintraege[0]["erstellt"])
        return einzeln
    zeilen: list[str] = []
    laenge = 0
    for i, eintrag in enumerate(eintraege):
        n = eintrag["nachricht"]
        inhalt = n["titel"] if n["text"] == n["titel"] else f"{n['titel']}: {n['text']}"
        zeile = "• " + mit_zeit(inhalt.replace("\n", ", "), eintrag["erstellt"])
        laenge += len(zeile) + 1
        # Zu lange Nachrichten lehnt Apple ab.
        if laenge > MAX_TEXT and zeilen:
            zeilen.append(f"… und {len(eintraege) - i} weitere")
            break
        zeilen.append(zeile[:MAX_TEXT])
    return Nachricht(
        text="\n".join(zeilen),
        titel=f"{len(eintraege)} Nachrichten aus der Ruhezeit",
        gruppe="Zusammenfassung",
    )


class Warteliste:
    """Speichert, was noch nicht zugestellt oder erledigt ist."""

    def __init__(self) -> None:
        """Initialisieren."""
        self.wartend: list[dict[str, Any]] = []
        self.erinnerungen: list[dict[str, Any]] = []

    def laden(self, daten: dict[str, Any]) -> None:
        """Gespeicherten Stand übernehmen."""
        self.wartend = daten.get("wartend", [])
        self.erinnerungen = daten.get("erinnerungen", [])

    def daten(self) -> dict[str, Any]:
        """Stand zum Speichern."""
        return {"wartend": self.wartend, "erinnerungen": self.erinnerungen}

    # ---- Aufgehobene Nachrichten ------------------------------------------

    def hebe_auf(
        self,
        auf: str,
        nachricht: Nachricht,
        ziele: Iterable[str],
        regeln: dict[str, Any],
        herkunft: dict[str, Any],
    ) -> None:
        """Nachricht für später merken, eine ältere gleiche wird ersetzt."""
        ziele = list(ziele)
        for alt in self.wartend:
            if (
                alt["auf"] == auf
                and alt["herkunft"].get("schluessel") == herkunft.get("schluessel")
                and (
                    alt["nachricht"]["tag"] == nachricht.tag
                    if nachricht.tag
                    else (alt["nachricht"]["titel"], alt["nachricht"]["text"])
                    == (nachricht.titel, nachricht.text)
                )
            ):
                alt["ziele"] = [z for z in alt["ziele"] if z not in ziele]
        self.wartend = [w for w in self.wartend if w["ziele"]]
        self.wartend.append(
            {
                "id": uuid4().hex,
                "auf": auf,
                "erstellt": dt_util.now().isoformat(timespec="seconds"),
                "nachricht": asdict(nachricht),
                "ziele": ziele,
                "regeln": regeln,
                "herkunft": herkunft,
            }
        )
        del self.wartend[:-MAX_WARTEND]

    def nimm(self, auf: str, ziele: set[str] | None = None) -> list[dict[str, Any]]:
        """Fällige Nachrichten entnehmen, auf Wunsch nur für bestimmte Geräte."""
        heraus, rest = [], []
        for eintrag in self.wartend:
            faellig = [
                z for z in eintrag["ziele"] if ziele is None or z in ziele
            ]
            if eintrag["auf"] != auf or not faellig:
                rest.append(eintrag)
                continue
            heraus.append({**eintrag, "ziele": faellig})
            if spaeter := [z for z in eintrag["ziele"] if z not in faellig]:
                rest.append({**eintrag, "ziele": spaeter})
        self.wartend = rest
        return heraus

    def verfallen(self) -> bool:
        """Zu alte Nachrichten entfernen, die auf das Heimkommen warten."""
        grenze = dt_util.now() - HALTBAR
        rest = [
            w
            for w in self.wartend
            if w["auf"] == RUHE or datetime.fromisoformat(w["erstellt"]) > grenze
        ]
        geaendert = len(rest) != len(self.wartend)
        self.wartend = rest
        return geaendert

    # ---- Erinnerungen -----------------------------------------------------

    def erinnere(
        self,
        nachricht: Nachricht,
        auswahl: list[str] | None,
        regeln: dict[str, Any],
        herkunft: dict[str, Any],
    ) -> None:
        """Erinnerung starten, eine laufende gleiche beginnt neu."""
        self.erinnerungen = [
            e for e in self.erinnerungen if e["nachricht"]["tag"] != nachricht.tag
        ]
        self.erinnerungen.append(
            {
                "id": uuid4().hex,
                "naechste": self._spaeter(regeln),
                "uebrig": regeln[CONF_ERINNERN_MAX],
                "nachricht": asdict(nachricht),
                "auswahl": auswahl,
                "regeln": regeln,
                "herkunft": herkunft,
            }
        )

    @staticmethod
    def _spaeter(regeln: dict[str, Any]) -> str:
        return (dt_util.now() + timedelta(minutes=regeln[CONF_ERINNERN])).isoformat()

    def verschiebe(self, eintrag: dict[str, Any]) -> None:
        """Nächsten Zeitpunkt setzen."""
        eintrag["naechste"] = self._spaeter(eintrag["regeln"])

    def faellige(self) -> list[dict[str, Any]]:
        """Erinnerungen, die jetzt dran sind."""
        jetzt = dt_util.now()
        return [
            e
            for e in self.erinnerungen
            if datetime.fromisoformat(e["naechste"]) <= jetzt
        ]

    def beobachtet(self, entity_id: str) -> bool:
        """Wartet eine Erinnerung auf diese Entität?"""
        return any(
            e["regeln"][CONF_ERLEDIGT_ENTITY] == entity_id for e in self.erinnerungen
        )

    def beende(self, eintrag: dict[str, Any]) -> None:
        """Erinnerung beenden und Aufgehobenes dazu verwerfen."""
        self.erinnerungen = [e for e in self.erinnerungen if e["id"] != eintrag["id"]]
        tag = eintrag["nachricht"]["tag"]
        self.wartend = [w for w in self.wartend if w["nachricht"]["tag"] != tag]

    def entferne(self, eintrag_id: str) -> bool:
        """Einen Eintrag von Hand verwerfen."""
        for eintrag in self.erinnerungen:
            if eintrag["id"] == eintrag_id:
                self.beende(eintrag)
                return True
        vorher = len(self.wartend)
        self.wartend = [w for w in self.wartend if w["id"] != eintrag_id]
        return len(self.wartend) != vorher

    def vergiss(self, schluessel: str) -> None:
        """Erinnerungen einer Nachricht beenden, deren Einstellung sich ändert."""
        self.erinnerungen = [
            e
            for e in self.erinnerungen
            if e["herkunft"].get("schluessel") != schluessel
        ]
