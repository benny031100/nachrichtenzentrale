# Nachrichtenzentrale

Eigene Home-Assistant-Integration (Domain `nachrichtenzentrale`), die alle Benachrichtigungen
an einer Stelle verwaltet. Sprache in Code, Oberfläche, Commits und Antworten: Deutsch.

## Aufbau

- `custom_components/nachrichtenzentrale/zentrale.py`: Regeln, Versand (Bark, Home-Assistant-App), Verlauf
- `config_flow.py`: Einrichtung; Empfänger und Kategorien sind Config-Subentries
- `__init__.py`: Aktionen `senden` und `verlauf`, Neuladen
- `entity.py`: Basis und eindeutige IDs; `switch.py`, `sensor.py`, `notify.py`, `button.py`: Entitäten
- `translations/de.json` und `en.json`: immer beide pflegen
- `tests/`: Tests gegen eine Test-Instanz von Home Assistant

## Regeln, die nicht kaputtgehen dürfen

- `kuerzel` einer Kategorie oder eines Empfängers bleibt nach dem Anlegen gleich. Automationen,
  Schalter und eindeutige IDs hängen daran. Umbenennen ändert nur den Titel.
- Schalterstellungen stehen in den Daten der Kategorie (`empfaenger`) und lösen kein Neuladen aus.
- Ein fehlerhafter Empfänger darf die Zustellung an die anderen nicht verhindern.
- Ändert sich das Format gespeicherter Daten, `VERSION` im Config-Flow erhöhen und
  `async_migrate_entry` ergänzen. Bestehende Einrichtungen müssen weiterlaufen.

## Ablauf bei jeder Änderung

1. Umsetzen und Tests anpassen oder ergänzen.
2. Tests starten (Python 3.14):
   `python -m venv .venv && . .venv/bin/activate && pip install -r requirements_test.txt`
   danach `python scripts/test.py`
3. Bei Änderungen in `custom_components/` die `version` in `manifest.json` erhöhen
   (Fehlerbehebung 1.0.x, neue Funktion 1.x.0).
4. Sind die Tests grün: committen und ohne Rückfrage direkt auf `main` pushen.
   Bei roten Tests nicht pushen.
5. Mit `gh run watch --exit-status` prüfen, ob alles durchläuft, und das Ergebnis nennen.

Bei jedem Push testet GitHub. Ist die `version` neu, entsteht automatisch ein Release, das der
Marketplace in Home Assistant als Update anbietet. Ohne neue Version gibt es kein Update.

Das Repo ist öffentlich: keine Schlüssel, Tokens, echten Adressen, Namen oder Gerätelisten
in Code, Tests, Commits und Release-Texten.
