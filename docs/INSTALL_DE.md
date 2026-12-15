# SCC BETA installieren

**Version 0.0.8b12 ist eine experimentelle Testversion.** Automatisierte und isolierte Home-Assistant-Tests sind vorhanden; ein echter vollständiger Ladezyklus und die physische Phasenumschaltung müssen noch auf einer separaten Anlage geprüft werden.

1. In HACS die benutzerdefinierten Repositorys öffnen. `https://github.com/Docter77/ha-soc-carcharge` hinzufügen, Kategorie **Integration**.
2. Beta-/Vorabversionen anzeigen lassen und **v0.0.8b12** herunterladen. Den erforderlichen HA-Neustart selbst ausführen.
3. Unter Einstellungen → Geräte & Dienste die Integration **SCC – SOC CarCharge** hinzufügen.
4. PV-, Netz-, Hausbatterie- und Wallboxquellen auswählen. Einheiten, Vorzeichen und Leistungsgrenzen anhand der eigenen Anlage einstellen. Ein RCT-Wechselrichter ist nicht erforderlich.
5. Zunächst den voreingestellten Beobachtungsmodus nutzen und die Werte kontrollieren. Fahrzeuge mit Namen, optionalem Fahrzeug-SOC und optionaler eindeutiger Zuordnung zu dieser Wallbox anlegen.

## Ladestrom ab 6 A auswählen

1. Prüfe bei einer go-e den Wert „Min. Ladestrom“ (`mca`). Bei einer kompatiblen Wallbox lässt er sich auf 6 A setzen. Der Sollstrom (`amp`) und die Obergrenze (`ama`) bleiben getrennt einstellbar.
2. Warte, bis die Strom-Entität der Wallbox in Home Assistant das Attribut `min: 6` meldet und die SCC-Ladesitzung beendet ist.
3. Setze in den SCC-Optionen „Mindestladestrom (A)“ auf 6. Prüfe die Untergrenze am Schieberegler. Der Mindestwert gilt auch für die Vorklimatisierung und den Mindeststrom in AUTO.

## Bedienseite

In den Dashboard-Ressourcen als JavaScript-Modul eintragen:

`/carcharge_observer_static/carcharge-debug-card-v30.js`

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

- **Sofort** fordert die Vorklimatisierung für den eindeutig angeschlossenen Mercedes an.
- **Abfahrt** öffnet die Auswahl von Wochentag, Datum und Uhrzeit. Der Kalender reicht von heute bis zum gleichen Wochentag der nächsten Woche. Eine frühere Uhrzeit wählt automatisch morgen vor. Mit **Planen** bestätigst du einen einmaligen Termin. Die Zeitzone des HA-Standorts sollte der Fahrzeugzeit entsprechen. Mercedes berechnet den Heizbeginn.
- **Vorgemerkt in HA** bedeutet, dass HA den Termin bis zur Übertragung speichert, auch über einen Neustart. Das Auto muss zum Übertragen am Ladepunkt erkannt werden. Die Übertragung erfolgt, sobald die eingestellte Uhrzeit als Nächstes auf den gewählten Tag fällt. Beim Vormerken muss der bisherige Fahrzeugplan ausgeschaltet sein.
- **Gesendet** wartet auf Rückmeldung. Nach zwei Minuten ohne Bestätigung erscheint **Nicht bestätigt**. Prüfe dann die Mercedes-App. SCC wiederholt keine fehlgeschlagenen Befehle.
- **Uhrzeit bestätigt** bedeutet, dass Mercedes den passenden aktiven Modus und die Uhrzeit meldet. Bei **Von Mercedes bestätigt** liegt zusätzlich eine Datumsrückmeldung vor. **Abfahrt aktiv** zeigt die gemeldete Uhrzeit ohne gesichertes Datum.
- Bei einer gemeldeten Einzelabfahrt erscheinen **Ändern** und **Löschen**. Wochenpläne bleiben geschützt. Eine alte Uhrzeit bei ausgeschaltetem Abfahrtsmodus wird ignoriert. Prüfe, ob das Auto die gewünschte Zeit zurückmeldet.
- **PreCond aus dem Netz erlauben** gilt separat. Erst die bestätigte Vorklimatisierung kann die Mindeststromversorgung auslösen. Wallbox-STOP löscht keinen Fahrzeugplan.

Voraussetzung ist MBAPI2020 mit dem Dienst `preconditioning_configure` und passenden Sensoren für Abfahrtsmodus und Uhrzeit. Der Anschluss an dieser Wallbox und der Klimastatus müssen eindeutig sein. Das Setzen der SCC-Zeitentität in HA sendet unmittelbar eine Planungsanforderung an Mercedes.

### Klimatisierung beenden

Bei bestätigter aktiver Vorklimatisierung drücke neben **Sofort** auf **Klima stoppen**. Der Mercedes muss an diesem Ladepunkt eindeutig erkannt sein. Warte auf die Rückmeldung des Fahrzeugs. Eine gespeicherte Abfahrt bleibt erhalten. Der große **STOP** betrifft weiter die Wallbox. Eine reine Vorheizladung endet mit dem gemeldeten Klima-Aus. Eine unabhängige Ladesitzung folgt wieder ihrer eigenen Regelung.
