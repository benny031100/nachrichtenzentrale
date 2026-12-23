"""Sprachausgabe auf Lautsprechern: über Music Assistant und auf Echo-Geräten."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import language as sprachen

from .const import (
    ART_LAUTSPRECHER,
    CONF_ART,
    CONF_DIENST,
    CONF_LAUTSTAERKE,
    CONF_SIGNALTON,
)

_LOGGER = logging.getLogger(__name__)

CLOUD = "tts.home_assistant_cloud"
KANN_ANSAGEN = 1048576  # MediaPlayerEntityFeature.MEDIA_ANNOUNCE
MUSIC_ASSISTANT = "music_assistant"
# Integration, aus der die Lautsprecher einer Domain kommen.
HERKUNFT = {"media_player": MUSIC_ASSISTANT, "notify": "alexa_devices"}

MAX_TEXT = 600
# So lange auf einen Fehler warten. Die Ansage selbst darf länger dauern.
WARTEN = 8

SYMBOLE = re.compile(
    "[\U0001f000-\U0001faff\u2190-\u21ff\u2300-\u23ff\u2600-\u27bf\u2b00-\u2bff\ufe0f\u200d\u20e3]"
)
LINKS = re.compile(r"\w+://\S+")


def sprechtext(titel: str, text: str) -> str:
    """Titel und Text so aufbereiten, dass sie sich gut anhören."""
    # „Nachricht“ ist nur der Ersatztitel selbst geschriebener Nachrichten.
    teile = [text] if titel in (text, "Nachricht") else [titel, text]
    saetze = []
    for zeile in "\n".join(teile).splitlines():
        zeile = " ".join(LINKS.sub("", SYMBOLE.sub("", zeile)).split()).lstrip("•- ")
        if zeile:
            saetze.append(zeile if zeile[-1] in ".!?:,;" else f"{zeile}.")
    return " ".join(saetze)[:MAX_TEXT]


@callback
def lautsprecher(hass: HomeAssistant, entry: ConfigEntry) -> list[dict[str, Any]]:
    """Lautsprecher aus Music Assistant und Echo-Geräte.

    Schon eingetragene andere Lautsprecher bleiben wählbar.
    """
    registry = er.async_get(hass)
    eingetragen = {
        sub.data.get(CONF_DIENST)
        for sub in entry.subentries.values()
        if sub.data.get(CONF_ART) == ART_LAUTSPRECHER
    }

    def passt(state: State) -> bool:
        reg = registry.async_get(state.entity_id)
        return state.entity_id in eingetragen or (
            reg is not None and reg.platform == HERKUNFT[state.domain]
        )

    def eintrag(state: State) -> dict[str, Any]:
        reg = registry.async_get(state.entity_id)
        merkmale = state.attributes.get("supported_features", 0)
        return {
            "entity_id": state.entity_id,
            "name": state.name,
            "erreichbar": state.state != STATE_UNAVAILABLE,
            # Unterbricht Musik nur und spielt sie danach weiter.
            "ansage": state.domain == "notify" or bool(merkmale & KANN_ANSAGEN),
            "lautstaerke": reg is not None and reg.platform == MUSIC_ASSISTANT,
        }

    return sorted(
        (eintrag(s) for s in hass.states.async_all(HERKUNFT) if passt(s)),
        key=lambda e: (not e["erreichbar"], not e["ansage"], e["name"].casefold()),
    )


def _sprache(hass: HomeAssistant, dienst: str) -> str | None:
    """Passende Sprache des Dienstes, None, wenn er unsere nicht spricht."""
    from homeassistant.components.tts.helper import get_engine_instance  # noqa: PLC0415

    if (instanz := get_engine_instance(hass, dienst)) is None:
        return None
    passend = sprachen.matches(
        hass.config.language, instanz.supported_languages, country=hass.config.country
    )
    return passend[0] if passend else None


@callback
def waehle_dienst(hass: HomeAssistant, gewuenscht: str) -> tuple[str, str]:
    """Sprachdienst und Sprache bestimmen."""
    alle = [s.entity_id for s in hass.states.async_all("tts")]
    alle.sort(key=lambda d: (d != gewuenscht, d != CLOUD))
    for dienst in alle:
        if sprache := _sprache(hass, dienst):
            return dienst, sprache
    raise HomeAssistantError("Kein passender Sprachdienst eingerichtet")


@callback
def stimmen(hass: HomeAssistant, dienst: str) -> list[dict[str, str]]:
    """Stimmen eines Sprachdienstes in der eingestellten Sprache."""
    from homeassistant.components.tts.helper import get_engine_instance  # noqa: PLC0415

    dienst, sprache = waehle_dienst(hass, dienst)
    instanz = get_engine_instance(hass, dienst)
    return [
        {"id": s.voice_id, "name": s.name}
        for s in instanz.async_get_supported_voices(sprache) or []
    ]


def _tts_adresse(hass: HomeAssistant, text: str, dienst: str, stimme: str) -> str:
    from homeassistant.components.tts.media_source import (  # noqa: PLC0415
        generate_media_source_id,
    )

    dienst_id, sprache = waehle_dienst(hass, dienst)
    # Eine Stimme gehört immer zu ihrem Dienst.
    optionen = {"voice": stimme} if stimme and dienst_id == dienst else {}
    return generate_media_source_id(
        hass, text, engine=dienst_id, language=sprache, options=optionen
    )


class Ansager:
    """Spricht Nachrichten, pro Lautsprecher immer nur eine zur Zeit."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialisieren."""
        self.hass = hass
        self._sperren: dict[str, asyncio.Lock] = {}

    async def async_sprich(
        self, text: str, geraet: dict[str, Any], dienst: str, stimme: str
    ) -> None:
        """Ansage starten und kurz auf Fehler warten."""
        entity_id = geraet[CONF_DIENST]
        state = self.hass.states.get(entity_id)
        if state is None or state.state == STATE_UNAVAILABLE:
            raise HomeAssistantError("Lautsprecher nicht erreichbar")
        if entity_id.startswith("notify."):
            aktion = ("notify", "send_message", {"message": text})
        else:
            daten: dict[str, Any] = {
                "media_content_id": _tts_adresse(self.hass, text, dienst, stimme),
                "media_content_type": "music",
                "announce": True,
            }
            reg = er.async_get(self.hass).async_get(entity_id)
            if reg is not None and reg.platform == MUSIC_ASSISTANT:
                extra: dict[str, Any] = {
                    "use_pre_announce": bool(geraet.get(CONF_SIGNALTON))
                }
                if laut := geraet.get(CONF_LAUTSTAERKE):
                    extra["announce_volume"] = laut
                daten["extra"] = extra
            aktion = ("media_player", "play_media", daten)

        async def sprechen() -> None:
            async with self._sperren.setdefault(entity_id, asyncio.Lock()):
                domain, name, daten = aktion
                await self.hass.services.async_call(
                    domain, name, {"entity_id": entity_id, **daten}, blocking=True
                )

        aufgabe = self.hass.async_create_background_task(
            sprechen(), f"nachrichtenzentrale ansage {entity_id}"
        )
        fertig, _ = await asyncio.wait({aufgabe}, timeout=WARTEN)
        if fertig:
            aufgabe.result()
            return

        def nachgereicht(spaet: asyncio.Task[None]) -> None:
            if not spaet.cancelled() and (err := spaet.exception()):
                _LOGGER.warning("Ansage auf %s fehlgeschlagen: %s", entity_id, err)

        aufgabe.add_done_callback(nachgereicht)
