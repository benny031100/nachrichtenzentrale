"""Konstanten der Nachrichtenzentrale."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "nachrichtenzentrale"
PLATFORMS = [Platform.BUTTON, Platform.NOTIFY, Platform.SENSOR, Platform.SWITCH]

SUB_EMPFAENGER = "empfaenger"
SUB_KATEGORIE = "kategorie"

# Konfiguration
CONF_BARK_URL = "bark_url"
CONF_STARTKATEGORIEN = "startkategorien"
CONF_RUHE_AKTIV = "ruhe_aktiv"
CONF_RUHE_VON = "ruhe_von"
CONF_RUHE_BIS = "ruhe_bis"
CONF_PERSONEN = "personen"
CONF_VERLAUF_MAX = "verlauf_max"

# Empfänger
CONF_ART = "art"
CONF_BARK_KEY = "bark_key"
CONF_DIENST = "dienst"
CONF_KATEGORIEN = "kategorien"
ART_BARK = "bark"
ART_APP = "app"

# Kategorie (CONF_EMPFAENGER enthält die Kürzel der eingeschalteten Empfänger)
CONF_KUERZEL = "kuerzel"
CONF_EMPFAENGER = "empfaenger"
CONF_WICHTIGKEIT = "wichtigkeit"
CONF_NUR_ZUHAUSE = "nur_zuhause"
CONF_RUHEZEIT = "ruhezeit"
CONF_TON = "ton"

PASSIVE = "passive"
ACTIVE = "active"
TIME_SENSITIVE = "time_sensitive"
CRITICAL = "critical"
WICHTIGKEITEN = [PASSIVE, ACTIVE, TIME_SENSITIVE, CRITICAL]

RUHE_LEISE = "leise"
RUHE_NORMAL = "normal"
RUHE_VERWERFEN = "verwerfen"
RUHE_MODI = [RUHE_LEISE, RUHE_NORMAL, RUHE_VERWERFEN]

# Aktionen
SERVICE_SENDEN = "senden"
SERVICE_VERLAUF = "verlauf"
ATTR_KATEGORIE = "kategorie"
ATTR_TITEL = "titel"
ATTR_NACHRICHT = "nachricht"
ATTR_URL = "url"
ATTR_WICHTIGKEIT = "wichtigkeit"
ATTR_TON = "ton"
ATTR_ANRUF = "anruf"
ATTR_TAG = "tag"
ATTR_ANZAHL = "anzahl"

STANDARD_OPTIONEN = {
    CONF_RUHE_AKTIV: False,
    CONF_RUHE_VON: "22:00:00",
    CONF_RUHE_BIS: "07:00:00",
    CONF_PERSONEN: [],
    CONF_VERLAUF_MAX: 100,
}
STANDARD_KATEGORIE = {
    CONF_WICHTIGKEIT: ACTIVE,
    CONF_NUR_ZUHAUSE: False,
    CONF_RUHEZEIT: RUHE_LEISE,
    CONF_EMPFAENGER: [],
}
START_KATEGORIEN = ["Pakete", "Akku", "Klingel", "Waschtrockner", "Netzwerk"]
