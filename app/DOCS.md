# Nachrichtenzentrale

Oberfläche für die Integration Nachrichtenzentrale. Die Integration verschickt die Nachrichten,
in der App stellst du sie ein. Nachrichten kommen auch an, wenn die App gerade nicht läuft.

## Einrichten

1. Integration Nachrichtenzentrale über den Marketplace installieren, Home Assistant neu starten.
2. App starten und in der Seitenleiste „Nachrichten“ öffnen.
3. Adresse des Bark-Servers eintragen, dann unter „Empfänger“ die Geräte anlegen und testen.

## Nachrichten einstellen

Jede Automation und jedes Skript mit der Aktion „Nachricht senden“ erscheint von selbst.
Sendet eine Automation verschiedene Nachrichten, gib ihnen in der Automation unter `meldung`
eigene Namen, dann lassen sie sich einzeln einstellen.

Platzhalter wie `{geraet}` füllt die Automation über `werte`.

Dashboards öffnen sich direkt in der Home-Assistant-App. Fehlt sie auf einem Gerät, schalte das beim
Empfänger um, dann öffnet sich der Browser.

## Icons

Icons liegen im Ordner `config/nachrichtenzentrale/icons`. Die Bark-App lädt sie selbst herunter,
deshalb sind sie ohne Anmeldung abrufbar und Home Assistant muss vom Gerät aus erreichbar sein.
Geräte mit der Home-Assistant-App zeigen eigene Icons nur unter Android.
