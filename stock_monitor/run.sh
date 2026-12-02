#!/usr/bin/with-contenv bash
set -eu

OPTIONS_FILE="/data/options.json"
mkdir -p /config/scripts /config/www /config/scripts/import /config/packages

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

python3 - <<'PY'
import json, os

opts = {}
if os.path.exists("/data/options.json"):
    with open("/data/options.json", "r", encoding="utf-8") as f:
        opts = json.load(f) or {}

server = str(opts.get("smtp_server") or "").strip()
port = int(opts.get("smtp_port") or 587)
sender = str(opts.get("smtp_sender") or "").strip()
username = str(opts.get("smtp_username") or "").strip()
password = str(opts.get("smtp_password") or "").strip()
encryption = str(opts.get("smtp_encryption") or "starttls").strip().lower()
sender_name = str(opts.get("smtp_sender_name") or "Home Assistant Aktien-Cockpit").strip()
recipient = str(opts.get("smtp_recipient") or "").strip()

pkg_path = "/config/packages/stockmonitor_pro_mail.yaml"

if server and sender and username and password and recipient:
    tls_line = "  tls: true" if encryption == "starttls" else "  tls: false"
    content = (
        "notify:\n"
        "  - name: stock_email_service\n"
        "    platform: smtp\n"
        f"    server: {json.dumps(server)}\n"
        f"    port: {port}\n"
        "    timeout: 15\n"
        f"    sender: {json.dumps(sender)}\n"
        f"{tls_line}\n"
        f"    username: {json.dumps(username)}\n"
        f"    password: {json.dumps(password)}\n"
        f"    sender_name: {json.dumps(sender_name)}\n"
        "    recipient:\n"
        f"      - {json.dumps(recipient)}\n"
    )
    with open(pkg_path, "w", encoding="utf-8") as f:
        f.write(content)
    print("[OK] SMTP-Package /config/packages/stockmonitor_pro_mail.yaml aktualisiert")
else:
    if os.path.exists(pkg_path):
        os.remove(pkg_path)
    print("[INFO] SMTP-Konfiguration unvollständig – kein SMTP-Package geschrieben")
PY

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
            print(f"[WARN] API {path}: HTTP {e.code}")
        return False
    except Exception as e:
        print(f"[WARN] API {path}: {e}")
        return False

helpers = [
    # input_text
    ("/config/input_text/item", {"name": "Lizenzschlüssel", "initial": "", "mode": "text"}),
    ("/config/input_text/item", {"name": "ntfy.sh Topic", "initial": "", "mode": "text"}),
    ("/config/input_text/item", {"name": "KI-Frage", "initial": "", "mode": "text"}),
    ("/config/input_text/item", {"name": "Ticker", "initial": "", "mode": "text"}),
    ("/config/input_text/item", {"name": "Name", "initial": "", "mode": "text"}),
    ("/config/input_text/item", {"name": "Aktive Push-Geräte", "initial": "", "mode": "text"}),
    ("/config/input_text/item", {"name": "Empfänger-E-Mails", "initial": "", "mode": "text"}),
    ("/config/input_text/item", {"name": "UI-Aktion", "initial": "", "mode": "text"}),
    # input_number
    ("/config/input_number/item", {"name": "Verfügbares Budget (€)", "min": 0, "max": 10000000, "step": 100, "mode": "box"}),
    ("/config/input_number/item", {"name": "Max. Kauftranche (€)", "min": 0, "max": 1000000, "step": 50, "mode": "box"}),
    ("/config/input_number/item", {"name": "Cash-Reserve (%)", "min": 0, "max": 90, "step": 1, "initial": 25, "mode": "slider"}),
    ("/config/input_number/item", {"name": "Buy-In (€)", "min": 0, "max": 1000000, "step": 0.01, "initial": 0, "mode": "box"}),
    ("/config/input_number/item", {"name": "Stückzahl / Coins", "min": 0, "max": 1000000, "step": 0.001, "initial": 0, "mode": "box"}),
    # input_select
    ("/config/input_select/item", {"name": "Strategie", "options": ["Auto", "Core", "Swing"], "initial": "Auto"}),
    ("/config/input_select/item", {"name": "Chart-Zeitraum", "options": ["1 Tag", "30 Tage", "90 Tage", "1 Jahr"], "initial": "90 Tage"}),
    ("/config/input_select/item", {"name": "Push-Gerät", "options": ["Alle Mobilgeräte", "Aus"], "initial": "Alle Mobilgeräte"}),
    # input_datetime
    ("/config/input_datetime/item", {"name": "Briefing-Zeit", "has_date": False, "has_time": True, "initial": "08:05:00"}),
    # input_boolean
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
    ("/config/input_boolean/item", {
        "id": "stock_setup_assistent_ausgeblendet",
        "name": "Setup-Assistent ausgeblendet",
        "icon": "mdi:check-circle-outline",
        "initial": False,
    }),
]

for path, body in helpers:
    ha_post(path, body)

scripts = [
    ("stock_refresh_license", {"alias": "Lizenz & Abo prüfen", "sequence": [{"event": "stock_monitor_refresh_license"}]}),
    ("stock_test_ntfy", {"alias": "ntfy.sh Test-Push senden", "sequence": [{"event": "stock_monitor_test_ntfy"}]}),
    ("stock_ask_gemini", {
        "alias": "Frage an Gemini absenden",
        "sequence": [{
            "event": "stock_monitor_ask_gemini",
            "event_data": {"question": "{{ states('input_text.stock_gemini_prompt') }}"},
        }],
    }),
    ("stock_clear_gemini_qa", {"alias": "KI-Antwort ausblenden", "sequence": [{"event": "stock_monitor_clear_qa"}]}),
    ("stock_watchlist_add", {
        "alias": "Position speichern",
        "sequence": [{
            "event": "stock_monitor_add",
            "event_data": {
                "ticker": "{{ states('input_text.stock_ticker_input') }}",
                "name": "{{ states('input_text.stock_name_input') }}",
                "buy_in": "{{ states('input_number.stock_buy_in_input') | float(0) }}",
                "shares": "{{ states('input_number.stock_shares_input') | float(0) }}",
                "strategy": "{{ states('input_select.stock_strategy_input') }}",
            },
        }],
    }),
    ("stock_opportunity_scan", {"alias": "Scanner jetzt starten", "sequence": [{"event": "stock_monitor_scan"}]}),
    ("stock_send_briefing_now", {"alias": "Morgen-Briefing jetzt erstellen", "sequence": [{"event": "stock_monitor_briefing"}]}),
]

for script_id, cfg in scripts:
    ha_post(f"/config/script/config/{script_id}", cfg)
PY
fi

exec python3 /app/ha_runtime.py
