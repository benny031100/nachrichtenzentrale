"""Tests der App gegen eine Test-Instanz von Home Assistant."""

import importlib.util
import json
from pathlib import Path

import pytest

ORDNER = Path(__file__).parent.parent
D = "nachrichtenzentrale"
BARK = "http://bark.local"

spec = importlib.util.spec_from_file_location("app_server", ORDNER / "app/server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


@pytest.fixture
async def app(hass, hass_client, hass_access_token, aiohttp_client, tmp_path):
    """App, die mit Home Assistant verbunden ist."""
    from homeassistant.setup import async_setup_component

    hass.config.config_dir = str(tmp_path)
    assert await async_setup_component(hass, "websocket_api", {})
    assert await async_setup_component(hass, "config", {})
    basis = str((await hass_client()).make_url("/api"))
    client = await aiohttp_client(
        server.baue_app(basis, f"{basis}/websocket", hass_access_token, {"127.0.0.1"})
    )

    async def rufe(typ, **daten):
        antwort = await client.post("/befehl", json={"type": typ, **daten})
        assert antwort.status == 200
        return await antwort.json()

    client.rufe = rufe
    return client


async def test_einrichten_und_befehle(hass, app, monkeypatch):
    async def pruefe(hass, eingabe):
        return eingabe, None if eingabe == BARK else "kein_bark"

    assert await app.rufe(f"{D}/stand") == {"fehler": "unknown_command"}
    # Beim Laden der Einrichtung wird auch die Integration importiert.
    from custom_components.nachrichtenzentrale import config_flow

    monkeypatch.setattr(config_flow, "pruefe_bark", pruefe)
    assert await app.rufe("einrichten", bark_url="http://falsch") == {"fehler": "kein_bark"}
    assert not hass.config_entries.flow.async_progress()  # nichts bleibt offen
    assert await app.rufe("einrichten", bark_url=BARK) == {"ergebnis": None}
    await hass.async_block_till_done()
    assert await app.rufe("einrichten", bark_url=BARK) == {"fehler": "single_instance_allowed"}

    assert await app.rufe(f"{D}/empfaenger_speichern", name="Max", wert="KEY") == {"ergebnis": None}
    await hass.async_block_till_done()
    stand = (await app.rufe(f"{D}/stand"))["ergebnis"]
    assert stand["bark_url"] == BARK and stand["empfaenger"][0]["name"] == "Max"
    assert await app.rufe(f"{D}/empfaenger_loeschen", kuerzel="x") == {"fehler": "unbekannt"}


async def test_zugriff(app, aiohttp_client):
    seite = await app.get("/")
    assert seite.status == 200 and "Nachrichtenzentrale" in await seite.text()
    for datei in ("app.js", "style.css", "icon.png", "jsqr/jsQR.js"):
        assert (await app.get(f"/www/{datei}")).status == 200
    # Nur freigegebene Befehle, nur JSON
    assert (await app.post("/befehl", json={"type": "config/auth/list"})).status == 403
    assert (await app.post("/befehl", data='{"type":"x"}')).status == 415
    fremd = await aiohttp_client(server.baue_app("http://x", "http://x", "t", {server.SUPERVISOR}))
    assert (await fremd.get("/")).status == 403


async def test_ohne_home_assistant(socket_enabled, aiohttp_client):
    client = await aiohttp_client(
        server.baue_app("http://127.0.0.1:1", "http://127.0.0.1:1", "t", {"127.0.0.1"})
    )
    antwort = await client.post("/befehl", json={"type": f"{D}/stand"})
    assert await antwort.json() == {"fehler": "verbindung"}


def test_versionen_passen_zusammen():
    """App und Integration werden gemeinsam veröffentlicht."""
    manifest = json.loads((ORDNER / f"custom_components/{D}/manifest.json").read_text())
    assert f'version: "{manifest["version"]}"' in (ORDNER / "app/config.yaml").read_text()
    assert f'VERSION = "{manifest["version"]}"' in (ORDNER / "app/www/app.js").read_text("utf-8")
