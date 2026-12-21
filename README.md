# Nachrichtenzentrale

Integration für Home Assistant, die alle Benachrichtigungen an einer Stelle verwaltet.
Automationen nennen nur eine Kategorie, wer sie bekommt, steht in der Integration.
Zustellung über einen eigenen Bark-Server oder die Home-Assistant-App.

## Installieren

1. Einstellungen > Marketplace > Aus Link hinzufügen: `https://github.com/benny031100/nachrichtenzentrale`
2. Installieren und Home Assistant neu starten.

## Einrichten

1. Einstellungen > Geräte & Dienste > Integration hinzufügen > "Nachrichtenzentrale".
2. Adresse des Bark-Servers eintragen.
3. Jedes Gerät über "Empfänger hinzufügen" anlegen und "Testnachricht" drücken.

## In Automationen benutzen

```yaml
action: nachrichtenzentrale.senden
data:
  kategorie: pakete
  titel: Zugestellt
  nachricht: Dein Paket ist da.
```

Optional: `url`, `wichtigkeit` (passive, active, time_sensitive, critical), `ton`, `anruf`, `tag`.
Jede Kategorie gibt es auch als Entität, z. B. `notify.pakete`, für die Aktion `notify.send_message`.

## Regeln

- Wer eine Kategorie bekommt, steht in den Schaltern, z. B. `switch.pakete_max_iphone`.
- Ruhezeit und Personen: Zahnrad der Integration. Verhalten in der Ruhezeit: Zahnrad der Kategorie.
- "Notfall" ignoriert die Ruhezeit, aber nicht "nur wenn jemand zuhause ist".
- Personen ohne bekannten Standort zählen bei "zuhause" nicht mit.
  Hat keine Person einen bekannten Standort, wird gesendet.
- Der Name einer Kategorie darf sich ändern, Automationen laufen weiter.

## Verlauf

`sensor.nachrichtenzentrale_letzte_nachricht` enthält die letzten 20 Nachrichten.
Karte für das Dashboard:

```yaml
type: markdown
title: Letzte Nachrichten
content: >-
  {% for n in state_attr('sensor.nachrichtenzentrale_letzte_nachricht', 'verlauf') or [] %}

  **{{ n.titel }}** · {{ as_datetime(n.zeit).strftime('%d.%m. %H:%M') }} · {{ n.kategorie }}

  {{ n.nachricht }}

  _{{ n.status }}{{ ': ' ~ n.empfaenger | join(', ') if n.empfaenger }}{{ ' (' ~ n.grund ~ ')' if n.grund }}_

  {% endfor %}
```

Alle gespeicherten Nachrichten liefert die Aktion `nachrichtenzentrale.verlauf`.
