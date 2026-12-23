"""Konstanten der Nachrichtenzentrale."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "nachrichtenzentrale"
PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SENSOR,
    Platform.SWITCH,
]
SIGNAL_GEAENDERT = f"{DOMAIN}_geaendert"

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
CONF_USER = "user"
CONF_AUSLOESER = "ausloeser"  # eigene Regeln, nach ID
CONF_SCHNELL = "schnell"  # Schnellnachrichten, nach ID
CONF_TTS_DIENST = "tts_dienst"  # leer: automatisch
CONF_TTS_STIMME = "tts_stimme"

# Eigene Regel
CONF_ENTITY = "entity"
CONF_BEDINGUNG = "bedingung"
CONF_WERT = "wert"
CONF_DAUER = "dauer"  # Minuten
CONF_AKTIV = "aktiv"

# User (in den Optionen, nach Kürzel)
CONF_PERSON = "person"
CONF_ERSATZ = "ersatz"  # App-Dienst, falls Bark ausfällt
USER_VORSATZ = "user:"  # kennzeichnet User in einer Empfängerliste

# Empfänger
CONF_ART = "art"
CONF_BARK_KEY = "bark_key"
CONF_DIENST = "dienst"
CONF_IM_BROWSER = "im_browser"  # Dashboards im Browser statt in der App öffnen
CONF_KUERZEL = "kuerzel"
ART_BARK = "bark"
ART_APP = "app"
ART_LAUTSPRECHER = "lautsprecher"  # CONF_DIENST ist hier die Entität
CONF_LAUTSTAERKE = "lautstaerke"  # Prozent, 0 lässt sie unverändert
CONF_SIGNALTON = "signalton"

# Einstellungen einer Nachricht (CONF_EMPFAENGER enthält
# Kürzel von Geräten und „user:“ mit dem Kürzel eines Users)
CONF_EMPFAENGER = "empfaenger"
CONF_WICHTIGKEIT = "wichtigkeit"
CONF_NUR_ZUHAUSE = "nur_zuhause"  # bis Version 2, jetzt CONF_ANWESENHEIT
CONF_ANWESENHEIT = "anwesenheit"
CONF_NACHHOLEN = "nachholen"
CONF_SPERRE = "sperre"
CONF_SPERRE_ART = "sperre_art"
CONF_ERSETZEN = "ersetzen"
CONF_KENNUNG = "kennung"
CONF_ERINNERN = "erinnern"
CONF_ERINNERN_MAX = "erinnern_max"
CONF_ERLEDIGT_ENTITY = "erledigt_entity"
CONF_ERLEDIGT_ZUSTAND = "erledigt_zustand"
CONF_ERLEDIGT_IST = "erledigt_ist"
CONF_RUHEZEIT = "ruhezeit"
CONF_TON = "ton"
CONF_TITEL = "titel"
CONF_NACHRICHT = "nachricht"
CONF_LINK = "url"
CONF_ICON = "icon"
CONF_ANSAGE = "ansage"  # gesprochener Text, leer: Titel und Text

PASSIVE = "passive"
ACTIVE = "active"
TIME_SENSITIVE = "time_sensitive"
CRITICAL = "critical"
WICHTIGKEITEN = [PASSIVE, ACTIVE, TIME_SENSITIVE, CRITICAL]

RUHE_LEISE = "leise"
RUHE_NORMAL = "normal"
RUHE_VERWERFEN = "verwerfen"
RUHE_SAMMELN = "sammeln"
RUHE_MODI = [RUHE_LEISE, RUHE_NORMAL, RUHE_SAMMELN, RUHE_VERWERFEN]

ANWESEND_EGAL = "egal"
ANWESEND_JEMAND = "jemand"
ANWESEND_ZUHAUSE = "zuhause"
ANWESEND_UNTERWEGS = "unterwegs"
ANWESENHEITEN = [ANWESEND_EGAL, ANWESEND_JEMAND, ANWESEND_ZUHAUSE, ANWESEND_UNTERWEGS]

SPERRE_INHALT = "inhalt"
SPERRE_ALLE = "alle"
SPERRE_ARTEN = [SPERRE_INHALT, SPERRE_ALLE]

ERSETZEN_NEIN = "nein"
ERSETZEN_NACHRICHT = "nachricht"
ERSETZEN_KENNUNG = "kennung"
ERSETZEN_ARTEN = [ERSETZEN_NEIN, ERSETZEN_NACHRICHT, ERSETZEN_KENNUNG]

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
    CONF_USER: {},
    CONF_AUSLOESER: {},
    CONF_SCHNELL: {},
    CONF_TTS_DIENST: "",
    CONF_TTS_STIMME: "",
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
    CONF_ANSAGE: "",
    CONF_RUHEZEIT: RUHE_LEISE,
    CONF_ANWESENHEIT: ANWESEND_EGAL,
    CONF_NACHHOLEN: False,
    CONF_SPERRE: 0,
    CONF_SPERRE_ART: SPERRE_INHALT,
    CONF_ERSETZEN: ERSETZEN_NEIN,
    CONF_KENNUNG: "",
    CONF_ERINNERN: 0,
    CONF_ERINNERN_MAX: 3,
    CONF_ERLEDIGT_ENTITY: "",
    CONF_ERLEDIGT_ZUSTAND: "",
    CONF_ERLEDIGT_IST: True,
}
