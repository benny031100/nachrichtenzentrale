# Nachrichtenzentrale

Oberfläche für die Integration Nachrichtenzentrale. Die Integration verschickt die Nachrichten,
in der App stellst du sie ein. Nachrichten kommen auch an, wenn die App gerade nicht läuft.

## Einrichten

1. Integration Nachrichtenzentrale über den Marketplace installieren, Home Assistant neu starten.
2. App starten und in der Seitenleiste „Nachrichten“ öffnen.
3. Adresse des Bark-Servers eintragen, dann unter „User“ die User anlegen und ihre Geräte hinzufügen.

## Geräte per QR-Code hinzufügen

In der Bark-App beim ersten Beispiel das Kopieren-Symbol öffnen und „Show QR Code“ wählen. In der
Nachrichtenzentrale beim Gerät auf „QR-Code scannen“ tippen, dann öffnet sich die Kamera des Geräts, auf
dem du gerade bist. Das geht nur, wenn Home Assistant über HTTPS geöffnet ist, sonst wähl ein Foto des Codes
aus. Du kannst auch die ganze Adresse aus der Bark-App einfügen.

Der QR-Leser ist [jsQR](https://github.com/cozmo/jsQR) (Apache-Lizenz 2.0).

## Lautsprecher

Unter „User“ > „Lautsprecher“ fügst du Lautsprecher hinzu, die Nachrichten vorlesen. Danach wählst du sie
wie ein Gerät als Empfänger, auch für Schnellnachrichten wie „Essen ist fertig“.

- **HomePod und andere:** am besten über Music Assistant. Dann läuft Musik nach der Ansage weiter, und
  Lautstärke und Signalton sind einstellbar. Ohne Music Assistant endet laufende Musik.
- **Echo:** zuerst in Home Assistant die Integration „Alexa Devices“ einrichten. Jedes Echo bietet dann zwei
  Einträge: „Announce“ mit Alexa-Signalton und „Speak“ ohne.
- **Stimme:** unter „Einstellungen“ > „Sprachausgabe“. Echo-Geräte sprechen immer mit ihrer eigenen.
- **Gesprochener Text:** normal Titel und Text ohne Emojis und Links, pro Nachricht lässt sich ein eigener festlegen.

Lautsprecher schweigen, wenn niemand zuhause ist, und in der Ruhezeit, außer bei Notfällen. Selbst
geschriebene Nachrichten und Schnellnachrichten sprechen sie immer. Sie gehören nie automatisch zu „Alle“.

## Eigene Regeln

Unter „Nachrichten“ legst du mit „Neue Regel“ eine Nachricht ohne Automation an: Entität suchen,
Bedingung wählen (wird zu, ist nicht mehr, steigt über, fällt unter, ändert sich) und auf Wunsch eine
Dauer angeben. Im Text gibt es die Platzhalter `{name}`, `{zustand}`, `{vorher}` und `{uhrzeit}`.
Alle übrigen Einstellungen sind dieselben wie bei Automationen. Neustarts und kurze Ausfälle eines
Geräts lösen nichts aus. Eine laufende Dauer beginnt nach einem Neustart erst beim nächsten Wechsel.

## Schnellnachrichten und Dashboard-Karte

Unter „Schreiben“ speicherst du häufige Nachrichten als Schnellnachricht. Die Karte „Nachrichtenzentrale“
zeigt sie auf dem Dashboard, zusammen mit Bark-Status, ausstehenden Nachrichten und Verlauf: Dashboard
bearbeiten > Karte hinzufügen > „Nachrichtenzentrale“. Alle angemeldeten Benutzer von Home Assistant sehen
die Karte und können Schnellnachrichten senden, verwerfen können nur Administratoren.

## Nachrichten einstellen

Jede Automation und jedes Skript mit der Aktion „Nachricht senden“ erscheint von selbst.
Sendet eine Automation verschiedene Nachrichten, gib ihnen in der Automation unter `meldung`
eigene Namen, dann lassen sie sich einzeln einstellen.

Platzhalter wie `{geraet}` füllt die Automation über `werte`.

Als Empfänger wählst du User mit allen ihren Geräten oder einzelne Geräte.

Dashboards öffnen sich direkt in der Home-Assistant-App. Fehlt sie auf einem Gerät, schalte das beim
Gerät um, dann öffnet sich der Browser.

- **Anwesenheit:** an alle, nur wenn jemand zuhause ist, nur an User zuhause oder nur an User unterwegs.
  Dafür braucht der User eine Person in Home Assistant. Ohne bekannten Standort wird gesendet.
- **Beim Heimkommen nachholen:** hebt die Nachricht bis zu 48 Stunden auf.
- **Ruhezeit:** leise zustellen, normal senden, sammeln und danach zusammengefasst schicken oder nicht senden.
- **Erinnern:** wiederholt die Nachricht, bis eine Entität den gewünschten Zustand hat oder die
  Höchstzahl erreicht ist.
- **Doppelte:** schickt dieselbe Nachricht erst nach der eingestellten Zeit wieder.
- **Ersetzen:** Eine neue Nachricht ersetzt die alte auf dem Gerät. Mit einer Kennung wie `{sendung}`
  gilt das auch für verschiedene Nachrichten derselben Automation.

Was aufgehoben ist oder noch erinnert, steht im Verlauf und lässt sich dort verwerfen.

## Ersatzweg

Trägst du beim User einen Ersatzweg ein, geht eine Nachricht an die Home-Assistant-App, wenn Bark auf
keinem seiner Geräte klappt.

## Sicherung

Unter „Einstellungen“ speicherst du alles in eine Datei und spielst sie wieder ein. Bark-Keys sind nur
enthalten, wenn du es ankreuzt.

## Icons

Icons liegen im Ordner `config/nachrichtenzentrale/icons`. Die Bark-App lädt sie selbst herunter,
deshalb sind sie ohne Anmeldung abrufbar und Home Assistant muss vom Gerät aus erreichbar sein.
Geräte mit der Home-Assistant-App zeigen eigene Icons nur unter Android.
