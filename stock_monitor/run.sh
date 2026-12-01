#!/usr/bin/with-contenv bash
set -eu

OPTIONS_FILE="/data/options.json"
mkdir -p /config/scripts /config/www /config/scripts/import

echo "============================================================"
echo " StockMonitor Pro Add-on – Geführter Start"
echo "============================================================"

LICENSE_KEY="$(python3 -c 'import json; d=json.load(open("/data/options.json")); print((d.get("license_key") or "").strip())')"
NTFY_TOPIC="$(python3 -c 'import json; d=json.load(open("/data/options.json")); print((d.get("ntfy_topic") or "").strip())')"
SERVER_URL="$(python3 -c 'import json; d=json.load(open("/data/options.json")); print((d.get("license_server_url") or "https://stockmonitor-licenses.duckdns.org").strip())')"

if [ -z "$LICENSE_KEY" ]; then
  echo "[HINWEIS] Kein Lizenzschlüssel hinterlegt -> Startet im Demo-Modus (max. 2 Depot / 2 Watchlist)."
  echo "          Du kannst den Schlüssel später in der Add-on-Konfiguration oder im Setup-Assistenten eintragen."
else
  echo "[OK] Lizenzschlüssel hinterlegt -> Prüfe gegen ${SERVER_URL}"
fi

if [ -n "$NTFY_TOPIC" ]; then
  echo "[OK] ntfy-Topic gesetzt: ${NTFY_TOPIC} (Vergiss nicht, das Topic in der ntfy-App zu abonnieren!)"
fi

if [ -n "${SUPERVISOR_TOKEN:-}" ]; then
  python3 - <<'PY'
import json, os, urllib.error, urllib.request

token = os.environ["SUPERVISOR_TOKEN"]
headers = {
    "Authorization": f"Bearer {token}",
    "Content-Type": "application/json",
}

def ha_post(path: str, payload: dict):
    req = urllib.request.Request(
        f"http://supervisor/core/api{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8):
            return True
    except urllib.error.HTTPError as e:
        if e.code not in (400, 409):
            print(f"[WARN] Helfer-API {path}: HTTP {e.code}")
        return False
    except Exception as e:
        print(f"[WARN] Helfer-API {path}: {e}")
        return False

helpers = [
    ("/config/input_text/item", {"name": "Lizenzschlüssel", "initial": "", "mode": "text"}),
    ("/config/input_text/item", {"name": "ntfy.sh Topic", "initial": "", "mode": "text"}),
    ("/config/input_text/item", {"name": "KI-Frage", "initial": "", "mode": "text"}),
    ("/config/input_text/item", {"name": "Ticker", "initial": "", "mode": "text"}),
    ("/config/input_text/item", {"name": "Name", "initial": "", "mode": "text"}),
    ("/config/input_text/item", {"name": "Aktive Push-Geräte", "initial": "", "mode": "text"}),
    ("/config/input_text/item", {"name": "Empfänger-E-Mails", "initial": "", "mode": "text"}),
    ("/config/input_text/item", {"name": "UI-Aktion", "initial": "", "mode": "text"}),
    ("/config/input_number/item", {"name": "Verfügbares Budget (€)", "min": 0, "max": 10000000, "step": 100, "mode": "box"}),
    ("/config/input_number/item", {"name": "Max. Kauftranche (€)", "min": 0, "max": 1000000, "step": 50, "mode": "box"}),
    ("/config/input_number/item", {"name": "Cash-Reserve (%)", "min": 0, "max": 90, "step": 1, "initial": 25, "mode": "slider"}),
    ("/config/input_number/item", {"name": "Buy-In (€)", "min": 0, "max": 1000000, "step": 0.01, "initial": 0, "mode": "box"}),
    ("/config/input_number/item", {"name": "Stückzahl / Coins", "min": 0, "max": 1000000, "step": 0.001, "initial": 0, "mode": "box"}),
    ("/config/input_select/item", {"name": "Strategie", "options": ["Auto", "Core", "Swing"], "initial": "Auto"}),
    ("/config/input_select/item", {"name": "Chart-Zeitraum", "options": ["1 Tag", "30 Tage", "90 Tage", "1 Jahr"], "initial": "90 Tage"}),
    ("/config/input_select/item", {"name": "Push-Gerät", "options": ["Alle Mobilgeräte", "Aus"], "initial": "Alle Mobilgeräte"}),
    ("/config/input_datetime/item", {"name": "Briefing-Zeit", "has_date": False, "has_time": True, "initial": "08:05:00"}),
    ("/config/input_boolean/item", {"name": "Nur Depot-Titel mit Signal", "initial": False}),
    ("/config/input_boolean/item", {"name": "Nur Watchlist-Titel mit Signal", "initial": False}),
    ("/config/input_boolean/item", {"name": "Morgen-Briefing einblenden", "initial": False}),
    ("/config/input_boolean/item", {"name": "Core-Rangliste einblenden", "initial": False}),
    ("/config/input_boolean/item", {"name": "Swing-Rangliste einblenden", "initial": False}),
    ("/config/input_boolean/item", {"name": "Push-Einstellungen anzeigen", "initial": False}),
    ("/config/input_boolean/item", {"name": "E-Mail-Einstellungen anzeigen", "initial": False}),
    ("/config/input_boolean/item", {"name": "Push · Tagesbriefing", "initial": True}),
    ("/config/input_boolean/item", {"name": "Push · Kaufzonen & RSI", "initial": True}),
    ("/config/input_boolean/item", {"name": "Push · Verkaufszonen & Stop-Loss", "initial": True}),
    ("/config/input_boolean/item", {"name": "Push · System & CSV-Import", "initial": True}),
    ("/config/input_boolean/item", {"name": "E-Mail · Tagesbriefing", "initial": True}),
    ("/config/input_boolean/item", {"name": "E-Mail · Kaufzonen & RSI", "initial": True}),
    ("/config/input_boolean/item", {"name": "E-Mail · Verkaufszonen & Stop-Loss", "initial": True}),
    ("/config/input_boolean/item", {"name": "E-Mail · System & CSV-Import", "initial": True}),
    ("/config/input_boolean/item", {"id": "stock_setup_assistent_ausgeblendet", "name": "Setup-Assistent ausgeblendet", "initial": False}),
]

for path, body in helpers:
    ha_post(path, body)
PY
fi

exec python3 /app/ha_runtime.py