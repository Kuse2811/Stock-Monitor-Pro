It is not working at the moment

# Stock-Monitor-Pro

1. Repo-URL hinzufügen → 2. Add-on installieren & starten → 3. Dashboard-YAML einfügen

Demo Version

Basis version 

Full Version mit KI Funktionen zusätzlich

Für die automatische Anlage aller Helfer & Skripte, sowie den Emaildienst muss packages in configuration.yaml unter Homeassistant eingebunden werden:

    homeassistant:
      packages: !include_dir_named packages
