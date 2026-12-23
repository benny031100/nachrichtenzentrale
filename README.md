# Nachrichtenzentrale

Verwaltet alle Benachrichtigungen von Home Assistant an einer Stelle. In einer App mit eigener
Oberfläche legst du User mit ihren Geräten an und bestimmst für jede Automation, wer die Nachricht bekommt, mit welcher
Priorität, welchem Icon, welchem Text und was sich beim Antippen öffnet.
Zustellung über einen eigenen Bark-Server oder die Home-Assistant-App, dazu Ansagen auf Lautsprechern
aus Music Assistant und auf Echo-Geräten.

Es gibt zwei Teile: Die Integration verschickt die Nachrichten, die App ist die Oberfläche dazu.

## Installieren

Integration:

1. Einstellungen > Marketplace > Aus Link hinzufügen: `https://github.com/benny031100/nachrichtenzentrale`
2. Installieren und Home Assistant neu starten.

App (braucht Home Assistant OS):

1. Einstellungen > Apps > App-Store > Drei-Punkte-Menü > Repositorys: dieselbe Adresse hinzufügen.
2. „Nachrichtenzentrale“ installieren und starten, „In Seitenleiste anzeigen“ einschalten.

App und Integration haben immer dieselbe Version. Aktualisiere beide zusammen.

## Einrichten

1. In der Seitenleiste „Nachrichten“ öffnen und die Adresse des Bark-Servers eintragen.
2. Unter „User“ die User anlegen, ihre Geräte hinzufügen und „Testen“ drücken.

Geräte lassen sich auch unter Einstellungen > Geräte & Dienste > Nachrichtenzentrale anlegen.

## In Automationen benutzen

```yaml
action: nachrichtenzentrale.senden
data:
  meldung: zugestellt
  werte:
    absender: "{{ name }}"
```

Danach erscheint die Automation in der App, dort stellst du alles Weitere ein. Beide Felder sind optional:

- `meldung`: fester Name. Nur nötig, wenn eine Automation verschiedene Nachrichten sendet.
- `werte`: Platzhalter für den Text in der App, hier `{absender}`.

In YAML nimmt die Aktion zusätzlich `titel`, `nachricht`, `url`, `wichtigkeit` (passive, active,
time_sensitive, critical) und `ton` an. Sie gelten, solange in der App nichts anderes eingestellt ist.
`anruf` klingelt wie ein Anruf, `tag` ersetzt eine ältere Nachricht mit gleicher Kennung.

## Regeln

- Einstellungen in der App gehen vor. Leere Felder übernehmen, was die Automation mitgibt.
- Empfänger sind User mit allen ihren Geräten oder einzelne Geräte. Nachrichten ohne eigene Auswahl
  gehen an die Standardempfänger, anfangs an alle.
- Pro Nachricht einstellbar: Anwesenheit der User, Nachholen beim Heimkommen, Verhalten in der Ruhezeit
  (auch gesammelt danach), Erinnern bis erledigt, Doppelte verhindern, ältere Nachricht ersetzen.
- Klappt Bark bei einem User auf keinem Gerät, geht die Nachricht an seinen Ersatzweg.
- Dashboards öffnen sich in der Home-Assistant-App, pro Bark-Gerät auf den Browser umstellbar.
- "Notfall" ignoriert die Ruhezeit, aber nicht die Anwesenheit.
- Ist nicht bekannt, ob jemand zuhause ist, wird gesendet.
- Automationen dürfen umbenannt werden, die Einstellungen bleiben. Ändert sich `meldung`, gilt sie als neu.
- Icons liegen in `config/nachrichtenzentrale/icons` und sind ohne Anmeldung abrufbar,
  weil die Bark-App sie selbst lädt.

## Umstieg auf 2.0

Geräte mit dem Namen einer Person, zum Beispiel „Max iPhone“, bekommen automatisch einen User.
Alle Einstellungen bleiben erhalten. App und Integration müssen beide Version 2 haben.

## Umstieg von 1.0

Kategorien, ihre Schalter und die Entitäten `notify.<kategorie>` gibt es nicht mehr. Aufrufe mit
`kategorie:` laufen weiter und behalten ihre Einstellungen, in der App unter „Ohne feste Automation“.

## Ohne Automation

In der App unter „Nachrichten“ > „Neue Regel“: Nachricht senden, sobald eine Entität einen Zustand
annimmt oder verlässt, einen Wert über- oder unterschreitet oder sich ändert, auf Wunsch erst nach einer Dauer.

## Dashboard-Karte

Dashboard bearbeiten > Karte hinzufügen > „Nachrichtenzentrale“. Die Karte bringt die Integration selbst mit:

```yaml
type: custom:nachrichtenzentrale-karte
titel: Nachrichten
anzahl: 5          # Einträge aus dem Verlauf, 0 blendet ihn aus
bark: true         # Bark-Status
schnell: true      # Schnellnachrichten aus der App
ausstehend: true   # aufgehobene Nachrichten und Erinnerungen
```

## Bark-Status

`binary_sensor.nachrichtenzentrale_bark_server` zeigt, ob der Bark-Server antwortet. Geprüft wird alle fünf
Minuten und bei jeder Nachricht.

## Verlauf

`sensor.nachrichtenzentrale_letzte_nachricht` enthält die letzten 20 Nachrichten.
Alle gespeicherten Nachrichten liefert die Aktion `nachrichtenzentrale.verlauf`.
