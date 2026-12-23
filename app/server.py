"""Server der App: liefert die Oberfläche und reicht Befehle an Home Assistant weiter."""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
import sys
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout, WSMsgType, web

_LOGGER = logging.getLogger("nachrichtenzentrale")

WWW = Path(__file__).parent / "www"
SUPERVISOR = "172.30.32.2"
DOMAIN = "nachrichtenzentrale"
ERLAUBT = ("lovelace/dashboards/list", "lovelace/config")
MAX_BYTES = 2 * 1024 * 1024
ZEITLIMIT = ClientTimeout(total=60)

API = web.AppKey("api", str)
WS = web.AppKey("ws", str)
TOKEN = web.AppKey("token", str)
QUELLEN = web.AppKey("quellen", frozenset)
SITZUNG = web.AppKey("sitzung", ClientSession)


class Fehler(Exception):
    """Fehlercode für die Oberfläche."""


@web.middleware
async def nur_home_assistant(request: web.Request, handler: Any) -> web.StreamResponse:
    """Nur Aufrufe über Home Assistant annehmen, dort ist man schon angemeldet."""
    if request.remote not in request.app[QUELLEN]:
        raise web.HTTPForbidden
    antwort = await handler(request)
    antwort.headers["Cache-Control"] = "no-cache"
    antwort.headers["X-Content-Type-Options"] = "nosniff"
    return antwort


async def ws_befehl(app: web.Application, befehl: dict[str, Any]) -> Any:
    """Einen Befehl an Home Assistant schicken."""
    async with app[SITZUNG].ws_connect(app[WS], max_msg_size=0) as ws:
        async with asyncio.timeout(ZEITLIMIT.total):
            await ws.receive_json()  # auth_required
            await ws.send_json({"type": "auth", "access_token": app[TOKEN]})
            if (await ws.receive_json())["type"] != "auth_ok":
                raise Fehler("anmeldung")
            await ws.send_json({**befehl, "id": 1})
            async for nachricht in ws:
                if nachricht.type is not WSMsgType.TEXT:
                    break
                daten = nachricht.json()
                if daten.get("id") != 1 or daten.get("type") != "result":
                    continue
                if daten["success"]:
                    return daten["result"]
                fehler = daten["error"]
                if fehler["code"] == "fehlgeschlagen":
                    raise Fehler(fehler["message"])
                raise Fehler(fehler["code"])
    raise Fehler("verbindung")


async def einrichten(app: web.Application, bark_url: str) -> None:
    """Integration in Home Assistant hinzufügen."""
    flows = f"{app[API]}/config/config_entries/flow"
    kopf = {"Authorization": f"Bearer {app[TOKEN]}"}
    async with app[SITZUNG].post(
        flows, json={"handler": DOMAIN}, headers=kopf
    ) as antwort:
        if antwort.status == 404:
            raise Fehler("integration_fehlt")
        antwort.raise_for_status()
        flow = await antwort.json()
    if flow["type"] == "abort":
        raise Fehler(flow["reason"])
    async with app[SITZUNG].post(
        f"{flows}/{flow['flow_id']}",
        json={"bark_url": bark_url} if bark_url else {},
        headers=kopf,
    ) as antwort:
        antwort.raise_for_status()
        ergebnis = await antwort.json()
    if ergebnis["type"] == "create_entry":
        return
    # Angefangene Einrichtung nicht liegen lassen.
    async with app[SITZUNG].delete(f"{flows}/{flow['flow_id']}", headers=kopf):
        pass
    fehler = ergebnis.get("errors") or {}
    raise Fehler(next(iter(fehler.values()), "unbekannt"))


async def befehl(request: web.Request) -> web.Response:
    """Befehl der Oberfläche ausführen."""
    # Fremde Webseiten können keinen JSON-Aufruf ohne Rückfrage schicken.
    if request.content_type != "application/json":
        raise web.HTTPUnsupportedMediaType
    try:
        daten = await request.json()
    except ValueError as err:
        raise web.HTTPBadRequest from err
    typ = daten.get("type") if isinstance(daten, dict) else None
    try:
        if typ == "einrichten":
            ergebnis = await einrichten(request.app, str(daten.get("bark_url", "")).strip())
        elif isinstance(typ, str) and (typ.startswith(f"{DOMAIN}/") or typ in ERLAUBT):
            ergebnis = await ws_befehl(request.app, daten)
        else:
            raise web.HTTPForbidden
    except Fehler as err:
        return web.json_response({"fehler": str(err)})
    except (ClientError, TimeoutError, OSError) as err:
        _LOGGER.warning("Home Assistant nicht erreichbar: %s", type(err).__name__)
        return web.json_response({"fehler": "verbindung"})
    return web.json_response({"ergebnis": ergebnis})


async def startseite(request: web.Request) -> web.FileResponse:
    """Oberfläche ausliefern."""
    return web.FileResponse(WWW / "index.html")


async def _sitzung(app: web.Application):
    app[SITZUNG] = ClientSession(timeout=ZEITLIMIT)
    yield
    await app[SITZUNG].close()


def baue_app(api: str, ws: str, token: str, quellen: set[str]) -> web.Application:
    """Server zusammensetzen."""
    app = web.Application(middlewares=[nur_home_assistant], client_max_size=MAX_BYTES)
    app[API], app[WS], app[TOKEN] = api, ws, token
    app[QUELLEN] = frozenset(quellen)
    app.cleanup_ctx.append(_sitzung)
    app.router.add_get("/", startseite)
    app.router.add_post("/befehl", befehl)
    app.router.add_static("/www/", WWW)
    return app


def main() -> None:
    """Server starten."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if not (token := os.environ.get("SUPERVISOR_TOKEN")):
        sys.exit("SUPERVISOR_TOKEN fehlt, die App läuft nur in Home Assistant.")
    app = baue_app(
        "http://supervisor/core/api",
        "http://supervisor/core/websocket",
        token,
        {SUPERVISOR},
    )
    _LOGGER.info("Nachrichtenzentrale läuft")
    web.run_app(app, port=8099, access_log=None, print=None)


if __name__ == "__main__":
    main()
