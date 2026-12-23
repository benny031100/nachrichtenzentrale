"""Ordner mit wiederverwendbaren Icons."""

from __future__ import annotations

import hashlib
from pathlib import Path
import re

from aiohttp import web

from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.util import slugify

from .const import DOMAIN

ICON_URL = f"/api/{DOMAIN}/icon"
MAX_BYTES = 1024 * 1024
DATEI_MUSTER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\.(png|jpg|jpeg|gif|webp)")
TYPEN = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
}


class IconFehler(Exception):
    """Ein Icon ist ungültig."""


def icon_ordner(hass: HomeAssistant) -> Path:
    """Ordner der Icons im Konfigurationsverzeichnis."""
    return Path(hass.config.path(DOMAIN, "icons"))


def _endung(daten: bytes) -> str | None:
    if daten.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if daten.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if daten.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if daten[:4] == b"RIFF" and daten[8:12] == b"WEBP":
        return "webp"
    return None


def liste(ordner: Path) -> list[str]:
    """Alle Icons im Ordner."""
    if not ordner.is_dir():
        return []
    return sorted(
        d.name for d in ordner.iterdir() if DATEI_MUSTER.fullmatch(d.name) and d.is_file()
    )


def speichere(ordner: Path, name: str, daten: bytes) -> str:
    """Icon ablegen, liefert den Dateinamen."""
    if len(daten) > MAX_BYTES:
        raise IconFehler("zu_gross")
    if (endung := _endung(daten)) is None:
        raise IconFehler("kein_bild")
    # Die Prüfsumme macht die Adresse schwer zu erraten und umgeht alte Bilder
    # im Zwischenspeicher der Geräte.
    summe = hashlib.sha256(daten).hexdigest()[:16]
    datei = f"{slugify(name)[:40] or 'icon'}-{summe}.{endung}"
    ordner.mkdir(parents=True, exist_ok=True)
    (ordner / datei).write_bytes(daten)
    return datei


def loesche(ordner: Path, datei: str) -> None:
    """Icon löschen."""
    if not DATEI_MUSTER.fullmatch(datei):
        raise IconFehler("ungueltig")
    (ordner / datei).unlink(missing_ok=True)


def _lese(ordner: Path, datei: str) -> bytes | None:
    try:
        return (ordner / datei).read_bytes()
    except OSError:
        return None


class IconView(HomeAssistantView):
    """Liefert Icons ohne Anmeldung aus, weil die Bark-App sie selbst abruft."""

    url = ICON_URL + "/{datei}"
    name = f"api:{DOMAIN}:icon"
    requires_auth = False

    async def get(self, request: web.Request, datei: str) -> web.Response:
        """Icon ausliefern."""
        hass = request.app[KEY_HASS]
        if not DATEI_MUSTER.fullmatch(datei):
            return web.Response(status=404)
        daten = await hass.async_add_executor_job(_lese, icon_ordner(hass), datei)
        if daten is None:
            return web.Response(status=404)
        return web.Response(
            body=daten,
            content_type=TYPEN[datei.rpartition(".")[2]],
            headers={
                "Cache-Control": "public, max-age=604800",
                "X-Content-Type-Options": "nosniff",
            },
        )
