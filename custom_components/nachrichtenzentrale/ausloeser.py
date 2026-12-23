"""Eigene Regeln: Nachrichten ohne Automation, ausgelöst durch einen Zustand."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import voluptuous as vol

from homeassistant.const import CONF_NAME, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, State, callback
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.translation import async_translate_state
from homeassistant.util import dt as dt_util

from .const import CONF_AKTIV, CONF_BEDINGUNG, CONF_DAUER, CONF_ENTITY, CONF_WERT
from .quellen import Aufruf, Quelle

IST = "ist"
NICHT = "nicht"
UEBER = "ueber"
UNTER = "unter"
AENDERT = "aendert"
BEDINGUNGEN = [IST, NICHT, UEBER, UNTER, AENDERT]

ART_REGEL = "regel"
WERTE = ["name", "zustand", "vorher", "uhrzeit"]


def _zahl(wert: str) -> float | None:
    try:
        return float(wert.replace(",", "."))
    except ValueError:
        return None


def _pruefe_wert(regel: dict[str, Any]) -> dict[str, Any]:
    """Über und unter brauchen eine Zahl, ist und ist nicht mehr einen Zustand."""
    if regel[CONF_BEDINGUNG] in (UEBER, UNTER):
        if _zahl(regel[CONF_WERT]) is None:
            raise vol.Invalid("wert_keine_zahl")
    elif regel[CONF_BEDINGUNG] != AENDERT and not regel[CONF_WERT]:
        raise vol.Invalid("wert_leer")
    return regel


REGEL_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Required(CONF_NAME): vol.All(
                cv.string, vol.Strip, vol.Length(min=1, max=100)
            ),
            vol.Required(CONF_ENTITY): cv.entity_id,
            vol.Required(CONF_BEDINGUNG): vol.In(BEDINGUNGEN),
            vol.Optional(CONF_WERT, default=""): vol.All(cv.string, vol.Strip),
            vol.Optional(CONF_DAUER, default=0): vol.All(
                vol.Coerce(int), vol.Range(min=0, max=1440)
            ),
            vol.Optional(CONF_AKTIV, default=True): cv.boolean,
        }
    ),
    _pruefe_wert,
)


def quelle(regel_id: str, regel: dict[str, Any]) -> Quelle:
    """Regel wie eine Automation mit genau einer Nachricht darstellen."""
    return Quelle(
        id=f"{ART_REGEL}:{regel_id}",
        art=ART_REGEL,
        entity_id=regel[CONF_ENTITY],
        name=regel[CONF_NAME],
        aktiv=regel[CONF_AKTIV],
        aufrufe=[Aufruf("", werte=list(WERTE))],
    )


def bekannt(state: State | None) -> bool:
    """Hat die Entität gerade einen brauchbaren Zustand?"""
    return state is not None and state.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE)


def erfuellt(regel: dict[str, Any], zustand: str) -> bool | None:
    """Trifft die Bedingung zu? None, wenn sich das nicht sagen lässt."""
    wert = regel[CONF_WERT]
    match regel[CONF_BEDINGUNG]:
        case "ist":
            return zustand.casefold() == wert.casefold()
        case "nicht":
            return zustand.casefold() != wert.casefold()
        case "ueber" | "unter":
            ist, grenze = _zahl(zustand), _zahl(wert)
            if ist is None or grenze is None:
                return None
            return ist > grenze if regel[CONF_BEDINGUNG] == UEBER else ist < grenze
    return None


def werte(hass: HomeAssistant, state: State | None, vorher: str | None) -> dict[str, str]:
    """Platzhalter für den Text."""
    if state is None:
        return dict.fromkeys(WERTE, "–")
    eintrag = er.async_get(hass).async_get(state.entity_id)

    def lesbar(zustand: str) -> str:
        text = async_translate_state(
            hass,
            zustand,
            state.domain,
            eintrag.platform if eintrag else None,
            eintrag.translation_key if eintrag else None,
            state.attributes.get("device_class"),
        )
        einheit = state.attributes.get("unit_of_measurement")
        if einheit and _zahl(zustand) is not None:
            return f"{zustand.replace('.', ',')} {einheit}"
        return text

    return {
        "name": state.name,
        "zustand": lesbar(state.state),
        "vorher": lesbar(vorher) if vorher is not None else "–",
        "uhrzeit": dt_util.now().strftime("%H:%M"),
    }


type Melden = Callable[[str, State, str | None], Awaitable[None]]


class Ausloeser:
    """Beobachtet die Entitäten aller eingeschalteten Regeln."""

    def __init__(self, hass: HomeAssistant, melden: Melden) -> None:
        """Initialisieren."""
        self.hass = hass
        self._melden = melden
        self._regeln: dict[str, dict[str, Any]] = {}
        self._zuletzt: dict[str, str] = {}
        self._warten: dict[str, CALLBACK_TYPE] = {}

    @callback
    def setze(self, regeln: dict[str, dict[str, Any]]) -> None:
        """Regeln übernehmen, unveränderte laufen einfach weiter."""
        aktiv = {k: r for k, r in regeln.items() if r[CONF_AKTIV]}
        for regel_id in list(self._regeln):
            if aktiv.get(regel_id) != self._regeln[regel_id]:
                self._abbrechen(regel_id)
                self._zuletzt.pop(regel_id, None)
                del self._regeln[regel_id]
        for regel_id, regel in aktiv.items():
            if regel_id in self._regeln:
                continue
            self._regeln[regel_id] = regel
            state = self.hass.states.get(regel[CONF_ENTITY])
            if bekannt(state):
                self._zuletzt[regel_id] = state.state

    @callback
    def stoppe(self) -> None:
        """Alles anhalten."""
        self.setze({})

    def beobachtet(self, entity_id: str) -> bool:
        """Gehört die Entität zu einer Regel?"""
        return any(r[CONF_ENTITY] == entity_id for r in self._regeln.values())

    @callback
    def _abbrechen(self, regel_id: str) -> None:
        if abbrechen := self._warten.pop(regel_id, None):
            abbrechen()

    @callback
    def geaendert(self, entity_id: str, state: State | None) -> None:
        """Neuen Zustand auswerten.

        Verglichen wird mit dem letzten bekannten Zustand. Ein Neustart oder ein
        kurzer Ausfall löst deshalb nichts aus.
        """
        if not bekannt(state):
            return
        for regel_id, regel in list(self._regeln.items()):
            if regel[CONF_ENTITY] != entity_id:
                continue
            vorher = self._zuletzt.get(regel_id)
            self._zuletzt[regel_id] = state.state
            if vorher is None or vorher == state.state:
                continue
            if regel[CONF_BEDINGUNG] == AENDERT:
                self._abbrechen(regel_id)
                self._starte(regel_id, regel, state, vorher)
                continue
            jetzt = erfuellt(regel, state.state)
            if jetzt is False:
                self._abbrechen(regel_id)
            elif jetzt and erfuellt(regel, vorher) is False:
                self._starte(regel_id, regel, state, vorher)

    @callback
    def _starte(
        self, regel_id: str, regel: dict[str, Any], state: State, vorher: str
    ) -> None:
        if not regel[CONF_DAUER]:
            self.hass.async_create_task(self._melden(regel_id, state, vorher))
            return

        async def abgelaufen(_: Any) -> None:
            self._warten.pop(regel_id, None)
            jetzt = self.hass.states.get(regel[CONF_ENTITY])
            await self._melden(regel_id, jetzt if bekannt(jetzt) else state, vorher)

        self._warten[regel_id] = async_call_later(
            self.hass, regel[CONF_DAUER] * 60, abgelaufen
        )
