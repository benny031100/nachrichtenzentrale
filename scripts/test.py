"""Tests starten: python scripts/test.py

homeassistant muss vor allem anderen importiert werden, sonst scheitert das Testpaket.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import homeassistant  # noqa: E402, F401
import pytest  # noqa: E402

sys.exit(pytest.main(["tests", "-q", "-o", "asyncio_mode=auto", *sys.argv[1:]]))
