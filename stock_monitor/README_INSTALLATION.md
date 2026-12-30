# StockMonitor Pro 0.8.2 – Home Assistant Add-on

Vollständige korrigierte Version auf Basis des Pakets „StockMonitor_Quellcode 2.txt“ (0.8.1). Enthält alle bestehenden Python-, JS-, YAML-, Übersetzungs- und Installationsdateien.

## Installation als lokales Add-on

1. Sicherung von Home Assistant sowie der bisherigen Add-on- und Dashboard-Konfiguration erstellen. Die vorhandenen Einstellungen/Daten werden durch diese Installation nicht absichtlich zurückgesetzt.
2. Den kompletten Ordner `StockMonitor` aus diesem ZIP in das lokale Home-Assistant-Add-on-Verzeichnis `/addons/StockMonitor` kopieren (nicht nur `stock_monitor.py`).
3. Unter **Einstellungen → Add-ons → Add-on-Store** den Add-on-Store neu laden und das lokale Add-on „StockMonitor Pro“ aktualisieren bzw. installieren. Bei vorhandener Installation mit anderer Paketquelle muss die Zuordnung vor Ort geprüft werden; nicht unbesehen ein zweites Add-on parallel starten.
4. Add-on neu bauen/aktualisieren und starten. Im Add-on-Protokoll die Einrichtung der Frontend-Dateien, `stock_monitor_dashboard_modern.yaml`, der Lovelace-Ressourcen und die Meldung `StockMonitor v0.8.2 gestartet` prüfen.
5. Das Dashboard ggf. neu laden (Browser/App neu starten), damit das geänderte Klickskript und Dashboard sichtbar werden. Tagesbriefing und Scanner über „🔄 Neu bewerten“ neu erstellen; gespeicherte alte KI-Texte werden nicht rückwirkend umgeschrieben.

## Änderungen

- Arbeitsstatus erscheint ausschließlich bei laufenden Aufgaben sowie 45 Sekunden nach Erfolg / 90 Sekunden nach Fehler; danach verschwindet er. KI-Neubewertung wird im Analysebereich unter der aktiven Investmentanalyse angezeigt.
- Neubewertung für Tagesbriefing und Chancen-Scanner steht jeweils direkt in der betreffenden Markdown-Box; keine separate Link-Karte.
- Tagesbriefing: Depot-/G&V-Zeile ohne Cash/Reserve; Depot-Tagesveränderung nur Betrag und Prozentwert. Budget-, Reserve- und Kaufplanlogik unverändert.
- Neun feste Kapitelüberschriften, stabil nummeriert; Umschichtung und Steueroptimierung sprachlich/formal bereinigt.
- KI-Zweitmeinung: kurze Überschriften ohne Zusätze; redundante Modellvorspänne entfernt, Kaufbarkeit getrennt von Potenzial. Risikowahl mit Gewicht, plausibler Kursbewegung, Fundamentaldaten, Bewertung, Verwässerung, Finanzierung, Terminen und belegten Nachrichten; Handlung bei Verlustrisiko durch tatsächliches Regelwerk-Signal begrenzt.
- Scanner-Listen: `Swing-CRV` sichtbar in `CRV` umbenannt, Berechnung und Kennzahlen nicht verändert.

## Prüfstatus

Offline erfolgreich: Python-Compile, JavaScript-Syntaxprüfung (Node), Bash-Syntaxprüfung, YAML-Parsing, simulierte Arbeitsstatus-Zustände und Regressionen für Kapitelüberschriften, Sperrhinweise, Kartenaufbau und Texte. **Nicht live getestet:** Home Assistant, Add-on-Build auf x86_64/aarch64, Lovelace-Klickverhalten im Browser, KI-Proxy-Antworten, Broker-/Marktdaten und Push-Dienste. Reale Anlageentscheidungen erfordern weiterhin gültige Kurse, Daten und Regelwerk-Signale.
