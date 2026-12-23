# Nachrichtenzentrale

Verwaltet alle Benachrichtigungen von Home Assistant an einer Stelle. In einer App mit eigener
Oberfläche legst du für jede Automation fest, welche Geräte die Nachricht bekommen, mit welcher
Priorität, welchem Icon, welchem Text und was sich beim Antippen öffnet.
Zustellung über einen eigenen Bark-Server oder die Home-Assistant-App.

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
2. Unter „Empfänger“ jedes Gerät anlegen und „Testen“ drücken.

Ohne App geht das auch unter Einstellungen > Geräte & Dienste > Nachrichtenzentrale.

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
- Nachrichten ohne eigene Geräteauswahl gehen an die Standardgeräte, anfangs an alle.
- Dashboards öffnen sich in der Home-Assistant-App, pro Bark-Gerät auf den Browser umstellbar.
- "Notfall" ignoriert die Ruhezeit, aber nicht "nur wenn jemand zuhause ist".
- Personen ohne bekannten Standort zählen bei "zuhause" nicht mit.
  Hat keine Person einen bekannten Standort, wird gesendet.
- Automationen dürfen umbenannt werden, die Einstellungen bleiben. Ändert sich `meldung`, gilt sie als neu.
- Icons liegen in `config/nachrichtenzentrale/icons` und sind ohne Anmeldung abrufbar,
  weil die Bark-App sie selbst lädt.

## Umstieg von 1.0

Kategorien, ihre Schalter und die Entitäten `notify.<kategorie>` gibt es nicht mehr. Aufrufe mit
`kategorie:` laufen weiter und behalten ihre Einstellungen, in der App unter „Ohne feste Automation“.

## Verlauf

`sensor.nachrichtenzentrale_letzte_nachricht` enthält die letzten 20 Nachrichten.
Karte für das Dashboard:

```yaml
type: markdown
title: Letzte Nachrichten
content: >-
  {% for n in state_attr('sensor.nachrichtenzentrale_letzte_nachricht', 'verlauf') or [] %}

  **{{ n.titel }}** · {{ as_datetime(n.zeit).strftime('%d.%m. %H:%M') }} · {{ n.name }}

  {{ n.nachricht }}

  _{{ n.status }}{{ ': ' ~ n.empfaenger | join(', ') if n.empfaenger }}{{ ' (' ~ n.grund ~ ')' if n.grund }}_

  {% endfor %}
```

Alle gespeicherten Nachrichten liefert die Aktion `nachrichtenzentrale.verlauf`.
