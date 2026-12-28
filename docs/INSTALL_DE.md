# SCC BETA installieren

**Version 0.0.8b16 ist eine experimentelle Testversion.** Automatisierte und isolierte Home-Assistant-Tests sind vorhanden; ein echter vollständiger Ladezyklus und die physische Phasenumschaltung müssen noch auf einer separaten Anlage geprüft werden.

1. In HACS die benutzerdefinierten Repositorys öffnen. `https://github.com/Docter77/ha-soc-carcharge` hinzufügen, Kategorie **Integration**.
2. Beta-/Vorabversionen anzeigen lassen und **v0.0.8b16** herunterladen. Den erforderlichen HA-Neustart selbst ausführen.
3. Unter Einstellungen → Geräte & Dienste die Integration **SCC – SOC CarCharge** hinzufügen.
4. PV-, Netz-, Hausbatterie- und Wallboxquellen auswählen. Einheiten, Vorzeichen und Leistungsgrenzen anhand der eigenen Anlage einstellen. Ein RCT-Wechselrichter ist nicht erforderlich.
5. Zunächst den voreingestellten Beobachtungsmodus nutzen und die Werte kontrollieren. Fahrzeuge mit Namen, optionalem Fahrzeug-SOC und optionaler eindeutiger Zuordnung zu dieser Wallbox anlegen.

## Ladestrom ab 6 A auswählen

1. Prüfe bei einer go-e den Wert „Min. Ladestrom“ (`mca`). Bei einer kompatiblen Wallbox lässt er sich auf 6 A setzen. Der Sollstrom (`amp`) und die Obergrenze (`ama`) bleiben getrennt einstellbar.
2. Warte, bis die Strom-Entität der Wallbox in Home Assistant das Attribut `min: 6` meldet und die SCC-Ladesitzung beendet ist.
3. Setze in den SCC-Optionen „Mindestladestrom (A)“ auf 6. Prüfe die Untergrenze am Schieberegler. Der Mindestwert gilt auch für die Vorklimatisierung und den Mindeststrom in AUTO.

## Bedienseite

In den Dashboard-Ressourcen als JavaScript-Modul eintragen:

`/carcharge_observer_static/carcharge-debug-card-v34.js`

Dann eine manuelle Karte hinzufügen:

```yaml
type: custom:smart-car-charge-dashboard
```

Optional kannst du in der Karte `pv_display_entity: sensor.pv_total` mit deinem Summensensor in W oder kW setzen. Er dient nur der Anzeige. Ersetze die bisherige Ressource durch v28 und lade die Seite neu.

Die Reiter enthalten Bedienung, getrenntes Ladelabor, Diagnose, Einrichtung und Informationen. Im Beobachtungsmodus zeigt die Bedienung echte Messwerte und speichert Vorgaben, sendet aber keine Wallboxbefehle. Das Ladelabor ist standardmäßig ausgeblendet und nur mit `show_laboratory: true` sichtbar. Erst bei ausdrücklich aktivierter Steuerung bedient sie die SCC-Entitäten. Die Einrichtung erfolgt über die nativen HA-Optionen.

## Erster echter MAN-Test

Den bisherigen Laderegler für diese Wallbox vorher deaktivieren. **Nie zwei Regler gleichzeitig schreiben lassen.** Vorhandene unabhängige Schutzfunktionen erhalten.

In den Optionen die tatsächlichen Ausgänge für Ladefreigabe, Strom und Phasen sowie deren Bestätigungsquellen zuordnen. Exklusive Zuständigkeit bestätigen und Steuerung aktivieren. Das startet noch keine Ladung.

Das richtige Fahrzeug wählen, MAN und zunächst 1 PH mit dem erlaubten Mindeststrom einstellen. Start auslösen, den realen Ladevorgang prüfen und anschließend Stopp mit bestätigter Stromfreiheit prüfen. Erst danach weitere Funktionen testen. Ohne Fahrzeug-SOC erfolgt MAN über Phase, Strom und Start/Stopp; bei konfiguriertem SOC wird nur der ausgewählte Fahrzeugwert verwendet.

Automatische Phasenwechsel liegen mindestens sechs Minuten auseinander. Manuelle Wechsel umgehen diese Frist, aber nie Stopp, Stromfreiheit und Bestätigung. Phasenwechsel nur mit dafür geeigneter Hardware testen.

Bei kurzen Aussetzern der PV-/Batterieleistungswerte hält SCC die letzte gültige Regelung und meldet längere Lücken. Fehlende Leistungsdaten erzeugen keine zusätzliche Ladepause. Fehlerhafte Wallboxrückmeldungen oder ein fehlender konfigurierter Fahrzeug-SOC sind davon getrennt.

Vor Entfernen, Umkonfigurieren oder Neuladen eine von SCC gesteuerte Ladung stoppen und die Bestätigung abwarten. Nach einem unterbrochenen eigenen Ladevorgang versucht SCC einen bestätigten Stopp, keinen automatischen Neustart.

Weitere Einzelheiten: [englische Installation](INSTALL.md), [Eingangswerte](INPUTS.md), [Regelverhalten](BEHAVIOR.md). Keine Aufnahme in den HACS-Standardkatalog und keine Hardwareabnahme behauptet.

## Nachtabschaltung

In den Integrationsoptionen unter „PV-Quellen mit Nachtabschaltung“ nur die betroffenen PV-Quellen auswählen. Bei `sun.sun = below_horizon` zählt ein ausgewählter Generator mit Status `unavailable` als 0 W. Die Diagnose zeigt „Nachtabschaltung“. Messwerte haben Vorrang. Tagsüber gelten die üblichen Datenprüfungen.

### PreCond aus dem Netz erlauben

Den Klimastatus im Fahrzeugprofil und eine eindeutige Ansteckerkennung für diesen Standort einrichten. Der Haken in der Bedienung ist ab Werk aus. Er erlaubt bei einem neuen Klimastart Netzbezug mit Mindeststrom, auch oberhalb des Autoziels. Die Energiequelle hängt von PV und Speicher ab. Der Haken allein startet keine Klimaanlage. Mit bestätigtem Entladelimit und frischem Speicher-SOC darf die Netzfreigabe für die Klima auch unter der Hausreserve erfolgen. Das reduzierte Entladelimit kann einen kleinen Batterieanteil zulassen. Bei bereits laufender Klima nach einem Neustart kann die fahrzeuggebundene Taste „PreCond Netzfreigabe“ verwendet werden. Nach spätestens 30 Minuten endet die Sonderfreigabe. Stop sperrt den laufenden Klimazyklus.


Bei MAN mit eingerichtetem Entladelimit begrenzt die Hausreserve die Batterieentladung. Netzladen ist auch unter der Reserve nach Bestätigung der Begrenzung möglich. AUTO und das Fahrzeugziel bleiben wirksam. Ohne steuerbare Entladegrenze gilt die bisherige Reserve.

### PreCond starten
Unter MAN/AUTO sendet die Taste einmalig den Startbefehl an das eindeutig an dieser Wallbox angeschlossene Fahrzeug. Die Rückmeldung kommt vom Auto. Der separate Netz-Haken erlaubt bei einem neuen Klimasignal die Mindeststromfreigabe. Ohne Haken kann die Klima die Fahrzeugbatterie nutzen. Der Ladestopp beendet keine Fahrzeugklima.

Pro Fahrzeug sind ein eindeutiges standortbezogenes Stecksignal und eine aktuelle Aus/Ein-Klimameldung erforderlich. Bei MBAPI2020 nutzt SCC die Starttaste desselben Geräts mit passender Fahrzeugkennung. Sonst die HA-Starttaste desselben Geräts im Profil auswählen. Der Beobachter bleibt ohne Startfunktion. Dashboard nach Ressourcenwechsel neu laden.

## PreCond für Mercedes

- **Sofort** startet die Klimatisierung des eindeutig angeschlossenen Mercedes.
- Unter **Abfahrt** wählst du Wochentag, Datum, Uhrzeit und Vorlauf. HA merkt sich pro Auto 5 bis 30 Minuten, voreingestellt sind 10 Minuten. Erst **Planen** oder **Ändern** speichert einen einmaligen Termin. Bei Abfahrt um 00:05 Uhr löst HA um 23:55 Uhr am Vorabend den Sofortbefehl aus. Um 00:05 Uhr fordert HA den Klimastopp nur für den selbst gestarteten und bestätigten Vorgang an.
- **In HA geplant** zeigt Start und Abfahrt. Nach **Klimastart angefordert** wartet HA auf die Fahrzeugmeldung. **Klima läuft** bestätigt den Start. Bei ausbleibender Bestätigung prüfe die Mercedes-App. SCC wiederholt keine fehlgeschlagenen Befehle.
- **Löschen** entfernt einen geplanten HA-Termin. Für laufende Klimatisierung gibt es **Stop**. Eine bereits anderweitig gestartete Klimatisierung lässt SCC in Ruhe.
- **PreCond aus dem Netz erlauben** versorgt das Auto bei gemeldeter Vorklimatisierung mit Mindeststrom. Der große **STOP** steuert die Wallbox.

HA muss zum Start und zur Abfahrt laufen. Der Browser darf geschlossen sein. Der Mercedes muss angeschlossen und am Standort eindeutig erkennbar sein. Beide Klimatasten, der Klimastatus sowie Abfahrtsmodus und Uhrzeit von MBAPI2020 müssen zum selben Fahrzeug und Konto gehören. Aktive oder unklare Fahrzeugpläne sperren die lokale Planung. SCC ändert keine Mercedes-Pläne. Bei unklarer Zuordnung kann auch ein automatischer Stopp entfallen.

Der Kalender reicht von heute bis zum gleichen Wochentag der nächsten Woche in HA-Ortszeit. Die volle Vorlaufzeit muss noch verfügbar sein. HA behält künftige Termine nach einem Neustart und holt verpasste Starts nicht nach. Alte Aufträge werden nicht übernommen. Prüfe vor dem Neuplanen die Mercedes-App.

### Klimatisierung beenden

Bei bestätigter aktiver Vorklimatisierung drücke neben **Sofort** auf **Stop**. Der Mercedes muss an diesem Ladepunkt eindeutig erkannt sein. Warte auf die Rückmeldung des Fahrzeugs. Eine gespeicherte Abfahrt bleibt erhalten. Der große **STOP** betrifft weiter die Wallbox. Eine reine Vorheizladung endet mit dem gemeldeten Klima-Aus. Eine unabhängige Ladesitzung folgt wieder ihrer eigenen Regelung.

## Optionale go-e-Sperre nach dem Abstecken

Die go-e kann beim Abstecken auf Neutral zurückfallen. Beim nächsten Anstecken kann sie dadurch schon Strom freigeben, bevor SCC eingreift. Der [HA-Blueprint](https://github.com/Docter77/ha-soc-carcharge/blob/main/blueprints/automation/scc/goe_unplug_lock.yaml) setzt die leere Wallbox auf Stop. Ein SCC-Update allein aktiviert die Sperre nicht.

1. Ab SCC 0.0.8b14 die exklusive Steuerung mit go-e-Messpaket verwenden. Für den manuellen Lademodus müssen 0 für Neutral, 1 für Stop und 2 für Freigabe gelten. Nur eine Abstecksperre je Wallbox verwenden. Eine vorhandene gleichwertige Sperre kann aktiv bleiben, wenn du den Blueprint nicht zusätzlich einrichtest.
2. Unter Einstellungen → Automationen & Szenen → Blaupausen den Link importieren. Eine Automation erstellen. Den Sensor für den SCC-Entscheidungsgrund, das zugehörige Messpaket mit Unix-Zeitstempel, den Binärsensor für das angeschlossene Fahrzeug und denselben manuellen Lademodus wie im SCC-Setup auswählen. Der Binärsensor muss am leeren Anschluss aus sein. Zusätzliche Umschalter für andere Regler auswählen. Alle müssen aus sein.
3. Nach dem Abstecken vor dem erneuten Anschließen auf die Bestätigung warten. Der manuelle Lademodus muss 1 melden, die Freigabe muss aus sein und die Leistung bei 0 W liegen. Bei schnellem Wiederanstecken, fehlenden Messwerten oder ausgefallenem HA kann die Standardfreigabe der Wallbox weiter gelten.

Die Sperre prüft den leeren Anschluss, 0 W, den Fehlerstatus, das Alter des Messpakets (maximal 15 Sekunden), die Regler und die Klimaunterstützung. Nach einer Sekunde prüft sie erneut. Sie sendet ausschließlich Stop und wartet bis zu einer Minute auf die Rückmeldung. In MAN und AUTO bleiben die Startregeln unverändert. Abstecken und erneutes Anstecken wurden mit der lokalen Variante in MAN am Fahrzeug bestätigt. AUTO wurde bislang nur simuliert.

### Hausziel und PV-Schwellen

Bei eingerichteter externer Zielquelle im Kurvenmodus lässt sich unter Bedienung im AUTO-Lademodus die Quelle des Hausziels wählen. **Auto** übernimmt das berechnete Ziel. **Fix** verwendet den gespeicherten Festwert. Der Festwert lässt sich vorab speichern und muss mindestens fünf Prozentpunkte über der Reserve liegen. Die bisherige Automatik bleibt beim Update aktiv. Beide Varianten verwenden die SOC-Kurven und den Offset. Fehlt das automatische Ziel, wechselt SCC nicht selbst auf Fix. Die Wahl bleibt nach dem Neustart erhalten und startet keine gestoppte Sitzung.

**Fast** regelt den Strom. **Slow** wird mit **PV On** und **PV Off** verglichen. Die Anzeige nennt alle vier Werte in Watt. Die Demo verwendet ein fiktives Auto-Ziel der Hausbatterie von 60 %.

## MAN immer 3 Phasen

Bei dreiphasigem Anschluss und aktivierter Steuerung kann der gleichnamige Schalter an der Integration im Stillstand eingeschaltet werden. Er ist zunächst aus. Die Vorgabe gilt für reguläre manuelle Starts. Die gespeicherte Phasenwahl für AUTO bleibt erhalten. Bei der Übernahme einer laufenden Sitzung nach einem Neustart und beim Vorheizen bleiben die tatsächlichen Phasen maßgeblich. Der Schalter startet keine Ladung.

Fällt beim Phasenwechsel die Fahrzeugkennung aus, wartet SCC bei verbundenem Kabel und gesperrter Wallbox bis zu 30 Sekunden auf dieselbe Kennung. Eine widersprüchliche Kennung bleibt ein Fehler. In der Demo lässt sich die Option mit simulierten Fahrzeugen ausprobieren.
