"""Gemeinsame Test-Einstellungen."""

from pathlib import Path

import habluetooth.util
import pytest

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
