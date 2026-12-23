# Nachrichtenzentrale

Eigene Home-Assistant-Integration (Domain `nachrichtenzentrale`) mit zugehöriger App, die alle
Benachrichtigungen an einer Stelle verwaltet. Die Integration speichert und verschickt, die App ist
nur die Oberfläche: Nachrichten müssen auch ankommen, wenn die App nicht läuft. Sprache in Code, Oberfläche, Commits und Antworten: Deutsch.

## Aufbau

- `custom_components/nachrichtenzentrale/zentrale.py`: Regeln, Versand (Bark, Home-Assistant-App), Verlauf
- `ausloeser.py`: eigene Regeln ohne Automation
- `ansage.py`: Sprachausgabe auf Lautsprechern (Geräte mit `art: lautsprecher`)
- `warten.py`: aufgehobene Nachrichten, Zusammenfassung und Erinnerungen
- `quellen.py`: findet Automationen und Skripte mit der Aktion `senden` und ordnet Aufrufe ihnen zu
- `icons.py`: Icon-Ordner und Auslieferung ohne Anmeldung (die Bark-App lädt Icons selbst)
- `websocket_api.py`: Befehle für die App, nur für Administratoren
- `config_flow.py`: Einrichtung; Geräte sind Config-Subentries (`empfaenger`), User stehen in den Optionen (`user`)
- `__init__.py`: Aktionen `senden` und `verlauf`, Neuladen, Umstellung alter Daten
- `entity.py`: Basis und eindeutige IDs; `binary_sensor.py` (Bark-Status), `switch.py`, `sensor.py`, `button.py`: Entitäten
- `www/karte.js`: Dashboard-Karte, lädt die Integration selbst
- `translations/de.json` und `en.json`: immer beide pflegen
- `app/`: Home-Assistant-App; `server.py` reicht Befehle weiter, `www/` ist die Oberfläche ohne Build-Schritt
  (`www/jsqr/` ist fremder Code zum Lesen von QR-Codes, unverändert lassen)
- `repository.yaml`: macht das Repo zum App-Repository. Keine weitere Datei `config.yaml` anlegen,
  Home Assistant hält sie sonst für eine App.
- `tests/`: Tests gegen eine Test-Instanz von Home Assistant

## Regeln, die nicht kaputtgehen dürfen

- `kuerzel` eines Geräts oder Users bleibt nach dem Anlegen gleich. Einstellungen und eindeutige IDs
  hängen daran. Umbenennen ändert nur den Titel.
- Einstellungen pro Nachricht stehen in den Optionen (`meldungen`) unter `automation:<id>/<meldung>`
  und lösen kein Neuladen aus. Dieser Schlüssel darf sich nicht ändern.
- Empfängerlisten enthalten Gerätekürzel oder `user:<kürzel>`, `None` heißt Standardempfänger.
- Als Lautsprecher stehen nur Geräte aus Music Assistant und Echo-Geräte („Alexa Devices“) zur Auswahl.
- Lautsprecher gehören nie automatisch zu „alle“. Sie schweigen, wenn niemand zuhause ist, und in der
  Ruhezeit (außer Notfall), und ihre Ansagen werden nie aufgehoben oder nachgeholt.
- Eigene Regeln stehen in den Optionen (`ausloeser`), ihre Nachricht unter `regel:<id>/` in `meldungen`.
  Neustarts und Ausfälle (`unknown`, `unavailable`) dürfen keine Regel auslösen.
- Die Karte ist für alle Benutzer: Ihre Befehle (`karte`, `abo`, `schnell_senden`) geben keine Einstellungen aus.
- Aufgehobene Nachrichten und Erinnerungen liegen im Speicher neben dem Verlauf und überstehen Neustarts.
- Notfälle kommen auch in der Ruhezeit an. Unbekannter Standort heißt: im Zweifel senden.
- Einstellungen der App gehen vor, leere Felder übernehmen den Wert der Automation.
- Der Automations-Editor zeigt nur `meldung` und `werte`. Die übrigen Felder und das alte Feld
  `kategorie` müssen in bestehenden Automationen weiter funktionieren.
- Bark-Keys verlassen Home Assistant nicht, die App bekommt nur die letzten vier Zeichen.
- Ein fehlerhafter Empfänger darf die Zustellung an die anderen nicht verhindern.
- Ändert sich das Format gespeicherter Daten, `VERSION` im Config-Flow erhöhen und
  `async_migrate_entry` ergänzen. Bestehende Einrichtungen müssen weiterlaufen.

## Ablauf bei jeder Änderung

1. Umsetzen und Tests anpassen oder ergänzen.
2. Tests starten (Python 3.14):
   `python -m venv .venv && . .venv/bin/activate && pip install -r requirements_test.txt`
   danach `python scripts/test.py`
3. Bei Änderungen in `custom_components/` oder `app/` die `version` in `manifest.json` und in
   `app/config.yaml` und `app/www/app.js` auf denselben Wert erhöhen (Fehlerbehebung 1.0.x, neue Funktion 1.x.0).
4. Sind die Tests grün: committen und ohne Rückfrage direkt auf `main` pushen.
   Bei roten Tests nicht pushen.
5. Mit `gh run watch --exit-status` prüfen, ob alles durchläuft, und das Ergebnis nennen.

Bei jedem Push testet GitHub. Ist die `version` neu, entsteht automatisch ein Release, das der
Marketplace in Home Assistant als Update anbietet. Ohne neue Version gibt es kein Update.

Das Repo ist öffentlich: keine Schlüssel, Tokens, echten Adressen, Namen oder Gerätelisten
in Code, Tests, Commits und Release-Texten.
