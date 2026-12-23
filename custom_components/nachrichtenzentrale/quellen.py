"""Findet Automationen und Skripte, die die Nachrichtenzentrale aufrufen."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import CALLBACK_TYPE, Context, Event, HomeAssistant, callback
from homeassistant.util import slugify

from .const import (
    ATTR_KATEGORIE,
    ATTR_MELDUNG,
    ATTR_NACHRICHT,
    ATTR_TITEL,
    ATTR_URL,
    ATTR_WERTE,
    ATTR_WICHTIGKEIT,
    DOMAIN,
    SERVICE_SENDEN,
)

AKTION = f"{DOMAIN}.{SERVICE_SENDEN}"
ALLGEMEIN = "allgemein"
ARTEN = ("automation", "script")
EVENT_AUTOMATION_TRIGGERED = "automation_triggered"
EVENT_SCRIPT_STARTED = "script_started"
MAX_KONTEXTE = 1000


def schluessel(quelle: str, meldung: str | None) -> str:
    """Fester Schlüssel einer Nachricht."""
    return f"{quelle}/{slugify(meldung or '')}"


@dataclass(slots=True)
class Aufruf:
    """Ein Aufruf von „Nachricht senden“ in einer Automation."""

    meldung: str
    titel: str = ""
    nachricht: str = ""
    url: str = ""
    wichtigkeit: str = ""
    werte: list[str] = field(default_factory=list)
    # Name ist eine Vorlage und steht erst beim Senden fest.
    dynamisch: bool = False


@dataclass(slots=True)
class Quelle:
    """Eine Automation oder ein Skript mit mindestens einem Aufruf."""

    id: str
    art: str
    entity_id: str
    name: str
    aktiv: bool
    aufrufe: list[Aufruf]


def finde_aufrufe(config: Any) -> Iterator[Aufruf]:
    """Alle Aufrufe in einer Konfiguration finden, auch verschachtelte."""
    if isinstance(config, list | tuple):
        for teil in config:
            yield from finde_aufrufe(teil)
        return
    if not isinstance(config, dict) or config.get("enabled") is False:
        return
    if AKTION in (config.get("action"), config.get("service")):
        daten = config.get("data")
        daten = daten if isinstance(daten, dict) else {}
        meldung = str(daten.get(ATTR_MELDUNG) or daten.get(ATTR_KATEGORIE) or "")
        werte = daten.get(ATTR_WERTE)
        yield Aufruf(
            meldung=meldung,
            titel=str(daten.get(ATTR_TITEL) or ""),
            nachricht=str(daten.get(ATTR_NACHRICHT) or ""),
            url=str(daten.get(ATTR_URL) or ""),
            wichtigkeit=str(daten.get(ATTR_WICHTIGKEIT) or ""),
            werte=[str(w) for w in werte] if isinstance(werte, dict) else [],
            dynamisch="{{" in meldung or "{%" in meldung,
        )
        return
    for teil in config.values():
        if isinstance(teil, dict | list | tuple):
            yield from finde_aufrufe(teil)


class Quellen:
    """Kennt alle Aufrufer und ordnet laufende Aufrufe ihnen zu."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialisieren."""
        self.hass = hass
        self._gelesen: dict[str, tuple[Any, list[Aufruf]]] = {}
        self._kontexte: OrderedDict[str, list[str]] = OrderedDict()

    @callback
    def async_start(self) -> list[CALLBACK_TYPE]:
        """Starts von Automationen und Skripten beobachten."""
        return [
            self.hass.bus.async_listen(EVENT_AUTOMATION_TRIGGERED, self._gestartet),
            self.hass.bus.async_listen(EVENT_SCRIPT_STARTED, self._gestartet),
        ]

    def _entitaet(self, entity_id: str) -> Any:
        komponente = self.hass.data.get(entity_id.partition(".")[0])
        return komponente.get_entity(entity_id) if komponente else None

    def _lese(self, entity: Any) -> list[Aufruf]:
        config = getattr(entity, "raw_config", None)
        alt = self._gelesen.get(entity.entity_id)
        if alt is None or alt[0] is not config:
            alt = (config, list(finde_aufrufe(config)))
            self._gelesen[entity.entity_id] = alt
        return alt[1]

    def _quelle(self, entity: Any) -> Quelle | None:
        if not (aufrufe := self._lese(entity)):
            return None
        art = entity.entity_id.partition(".")[0]
        state = self.hass.states.get(entity.entity_id)
        return Quelle(
            id=f"{art}:{entity.unique_id or entity.entity_id}",
            art=art,
            entity_id=entity.entity_id,
            name=state.name if state else entity.entity_id,
            aktiv=art == "script" or (state is not None and state.state == "on"),
            aufrufe=aufrufe,
        )

    @callback
    def alle(self) -> list[Quelle]:
        """Alle Automationen und Skripte, die Nachrichten senden."""
        gefunden = [
            quelle
            for art in ARTEN
            if (komponente := self.hass.data.get(art))
            for entity in list(komponente.entities)
            if (quelle := self._quelle(entity))
        ]
        return sorted(gefunden, key=lambda q: q.name.casefold())

    @callback
    def _gestartet(self, event: Event) -> None:
        entity = self._entitaet(event.data.get(ATTR_ENTITY_ID, ""))
        if entity is None or not self._lese(entity):
            return
        self._kontexte.setdefault(event.context.id, []).append(entity.entity_id)
        while len(self._kontexte) > MAX_KONTEXTE:
            self._kontexte.popitem(last=False)

    @callback
    def zu_kontext(self, context: Context, meldung: str | None) -> Quelle | None:
        """Welche Automation hat diesen Aufruf ausgelöst?"""
        quellen = [
            quelle
            for entity_id in reversed(self._kontexte.get(context.id, []))
            if (entity := self._entitaet(entity_id))
            # Ein schon beendetes Skript kann nicht der Aufrufer sein.
            and (not entity_id.startswith("script.") or entity.is_on)
            and (quelle := self._quelle(entity))
        ]
        # Ruft eine Automation ein Skript auf, teilen sich beide den Kontext.
        name = slugify(meldung or "")
        for quelle in quellen:
            if any(not a.dynamisch and slugify(a.meldung) == name for a in quelle.aufrufe):
                return quelle
        return quellen[0] if quellen else None
