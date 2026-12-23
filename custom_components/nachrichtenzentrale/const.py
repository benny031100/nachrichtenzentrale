"""Konstanten der Nachrichtenzentrale."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "nachrichtenzentrale"
PLATFORMS = [Platform.BUTTON, Platform.SENSOR, Platform.SWITCH]

SUB_EMPFAENGER = "empfaenger"
SUB_KATEGORIE = "kategorie"  # nur noch für die Umstellung von Version 1

# Konfiguration
CONF_BARK_URL = "bark_url"
CONF_RUHE_AKTIV = "ruhe_aktiv"
CONF_RUHE_VON = "ruhe_von"
CONF_RUHE_BIS = "ruhe_bis"
CONF_PERSONEN = "personen"
CONF_VERLAUF_MAX = "verlauf_max"
CONF_STANDARD_EMPFAENGER = "standard_empfaenger"
CONF_MELDUNGEN = "meldungen"

# Empfänger
CONF_ART = "art"
CONF_BARK_KEY = "bark_key"
CONF_DIENST = "dienst"
CONF_IM_BROWSER = "im_browser"  # Dashboards im Browser statt in der App öffnen
CONF_KUERZEL = "kuerzel"
ART_BARK = "bark"
ART_APP = "app"

# Einstellungen einer Nachricht (CONF_EMPFAENGER enthält Kürzel)
CONF_EMPFAENGER = "empfaenger"
CONF_WICHTIGKEIT = "wichtigkeit"
CONF_NUR_ZUHAUSE = "nur_zuhause"
CONF_RUHEZEIT = "ruhezeit"
CONF_TON = "ton"
CONF_TITEL = "titel"
CONF_NACHRICHT = "nachricht"
CONF_LINK = "url"
CONF_ICON = "icon"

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
ATTR_MELDUNG = "meldung"
ATTR_KATEGORIE = "kategorie"  # alter Name von ATTR_MELDUNG
ATTR_WERTE = "werte"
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
    # None: Nachrichten ohne eigene Einstellung gehen an alle.
    CONF_STANDARD_EMPFAENGER: None,
    CONF_MELDUNGEN: {},
}
# None oder leer: Es gilt, was die Automation mitgibt.
STANDARD_MELDUNG = {
    CONF_EMPFAENGER: None,
    CONF_WICHTIGKEIT: None,
    CONF_TITEL: "",
    CONF_NACHRICHT: "",
    CONF_LINK: "",
    CONF_ICON: "",
    CONF_TON: "",
    CONF_RUHEZEIT: RUHE_LEISE,
    CONF_NUR_ZUHAUSE: False,
}
