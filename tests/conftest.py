"""Gemeinsame Test-Einstellungen."""

from pathlib import Path

import habluetooth.util
import pytest
from pytest_homeassistant_custom_component.plugins import aiohttp_client  # noqa: F401

# aiohttp_client gibt es auch in pytest-aiohttp. Welches gewinnt, hängt von der Reihenfolge
# der installierten Pakete ab. Nur das aus dem Testpaket erlaubt neue Adressen nach dem Start,
# so wie Home Assistant selbst. Der Import oben legt es fest.

# Das Testpaket erwartet eine Funktion, die in neueren habluetooth-Versionen fehlt.
if not hasattr(habluetooth.util, "recover_adapter"):
    habluetooth.util.recover_adapter = None


@pytest.fixture
def hass_config_dir():
    """Home Assistant im Repo-Ordner starten, damit es die Integration findet."""
    return str(Path(__file__).parent.parent)


@pytest.fixture(autouse=True)
def _eigene_integrationen(enable_custom_integrations):
    return
