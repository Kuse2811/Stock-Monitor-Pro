#!/usr/bin/with-contenv bash
set -eu

OPTIONS_FILE="/data/options.json"
mkdir -p /homeassistant/scripts /homeassistant/www /homeassistant/scripts/import /homeassistant/packages /config/scripts /config/www

if [ -f /app/stock_monitor_click.js ]; then
  cp /app/stock_monitor_click.js /homeassistant/www/stock_monitor_click.js
  cp /app/stock_monitor_click.js /config/www/stock_monitor_click.js
  echo "[OK] Frontend-Klick-Skript nach /homeassistant/www/stock_monitor_click.js kopiert"
fi

if [ -f /app/csv-upload-card.js ]; then
  cp /app/csv-upload-card.js /homeassistant/www/csv_upload_card.js
  cp /app/csv-upload-card.js /config/www/csv_upload_card.js
  echo "[OK] CSV-Upload-Karte nach /homeassistant/www/csv_upload_card.js kopiert"
elif [ -f /app/csv_upload_card.js ]; then
  cp /app/csv_upload_card.js /homeassistant/www/csv_upload_card.js
  cp /app/csv_upload_card.js /config/www/csv_upload_card.js
  echo "[OK] CSV-Upload-Karte nach /homeassistant/www/csv_upload_card.js kopiert"
fi

python3 - <<'PY'
import json, os, re, uuid

target_urls = [
    "/local/stock_monitor_click.js",
    "/local/csv_upload_card.js",
]
obsolete_paths = {
    "/local/csv-upload-card.js",
}


def bump_version(url: str) -> str:
    if not url:
        return url
    base = url.split("?", 1)[0]
    query = url.split("?", 1)[1] if "?" in url else ""
    match = re.search(r"(?:^|&)v=(\d+)(?:&|$)", query)
    next_ver = int(match.group(1)) + 1 if match else 1
    if match:
        new_query = re.sub(r"(^|&)v=\d+", rf"\g<1>v={next_ver}", query)
    elif query:
        new_query = f"{query}&v={next_ver}"
    else:
        new_query = f"v={next_ver}"
    return f"{base}?{new_query}"


for res_path in ("/homeassistant/.storage/lovelace_resources", "/config/.storage/lovelace_resources"):
    if not os.path.exists(res_path):
        continue
    try:
        with open(res_path, "r", encoding="utf-8") as f:
            store = json.load(f)
        data = store.get("data") if isinstance(store, dict) else None
        items = data.get("items") if isinstance(data, dict) else None
        if isinstance(items, list):
            cleaned_items = []
            seen_targets = set()
            bumped_count = 0

            for item in items:
                if not isinstance(item, dict):
                    cleaned_items.append(item)
                    continue
                url = str(item.get("url") or "").strip()
                if not url:
                    continue
                base_url = url.split("?", 1)[0]
                if base_url in obsolete_paths:
                    continue
                if base_url in target_urls:
                    if base_url in seen_targets:
                        continue
                    seen_targets.add(base_url)
                    item["type"] = "module"
                item["url"] = bump_version(url)
                bumped_count += 1
                cleaned_items.append(item)

            for target_url in target_urls:
                if target_url not in seen_targets:
                    cleaned_items.append({
                        "id": uuid.uuid4().hex,
                        "type": "module",
                        "url": f"{target_url}?v=1",
                    })
                    bumped_count += 1

            data["items"] = cleaned_items
            with open(res_path, "w", encoding="utf-8") as f:
                json.dump(store, f, indent=2, ensure_ascii=False)
            print(f"[OK] {bumped_count} Lovelace-Ressourcen in {res_path} hochgezählt")
    except Exception as e:
        print(f"[WARN] Aktualisierung in {res_path} fehlgeschlagen: {e}")
PY

echo "============================================================"
echo " StockMonitor Pro Add-on – Geführter Start"
echo "============================================================"

LICENSE_KEY="$(python3 -c 'import json, os; p="/data/options.json"; d=json.load(open(p)) if os.path.exists(p) else {}; print((d.get("license_key") or "").strip())')"
NTFY_TOPIC="$(python3 -c 'import json, os; p="/data/options.json"; d=json.load(open(p)) if os.path.exists(p) else {}; print((d.get("ntfy_topic") or "").strip())')"
SERVER_URL="$(python3 -c 'import json, os; p="/data/options.json"; d=json.load(open(p)) if os.path.exists(p) else {}; print((d.get("license_server_url") or "https://stockmonitor-licenses.duckdns.org").strip())')"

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

entities_yaml = """input_text:
  stock_license_key:
    name: Lizenzschlüssel
    initial: ""
    mode: text
  stock_ntfy_topic:
    name: ntfy.sh Topic
    initial: ""
    mode: text
  stock_gemini_prompt:
    name: KI-Frage
    initial: ""
    mode: text
  stock_ticker_input:
    name: Ticker
    initial: ""
    mode: text
  stock_name_input:
    name: Name
    initial: ""
    mode: text
  stock_push_devices:
    name: Aktive Push-Geräte
    initial: ""
    mode: text
  stock_notify_email:
    name: Empfänger-E-Mails
    initial: ""
    mode: text
  stock_ui_action:
    name: UI-Aktion
    initial: ""
    mode: text

input_number:
  stock_available_budget:
    name: Verfügbares Budget (€)
    min: 0
    max: 10000000
    step: 100
    initial: 0
    mode: box
  stock_buy_tranche:
    name: Max. Kauftranche (€)
    min: 0
    max: 1000000
    step: 50
    initial: 0
    mode: box
  stock_cash_reserve_pct:
    name: Cash-Reserve (%)
    min: 0
    max: 90
    step: 1
    initial: 25
    mode: slider
  stock_buy_in_input:
    name: Buy-In (€)
    min: 0
    max: 1000000
    step: 0.01
    initial: 0
    mode: box
  stock_shares_input:
    name: Stückzahl / Coins
    min: 0
    max: 1000000
    step: 0.001
    initial: 0
    mode: box
  stock_min_price_input:
    name: Min.-Preisalarm (€)
    min: 0
    max: 1000000
    step: 0.01
    initial: 0
    mode: box
  stock_max_price_input:
    name: Max.-Preisalarm (€)
    min: 0
    max: 1000000
    step: 0.01
    initial: 0
    mode: box

input_select:
  stock_strategy_input:
    name: Strategie
    options:
      - Auto
      - Core
      - Swing
    initial: Auto
  stock_chart_period:
    name: Chart-Zeitraum
    options:
      - 1 Tag
      - 30 Tage
      - 90 Tage
      - 1 Jahr
    initial: 90 Tage
  stock_push_device:
    name: Push-Gerät
    options:
      - Alle Mobilgeräte
      - Aus
    initial: Alle Mobilgeräte

input_datetime:
  stock_briefing_time:
    name: Briefing-Zeit
    has_date: false
    has_time: true
    initial: "08:05:00"

input_boolean:
  stock_depot_only_actionable:
    name: Nur Depot-Titel mit Signal
    initial: false
  stock_only_actionable:
    name: Nur Watchlist-Titel mit Signal
    initial: false
  stock_show_briefing:
    name: Morgen-Briefing einblenden
    initial: false
  stock_show_scanner_core_rank:
    name: Core-Rangliste einblenden
    initial: false
  stock_show_scanner_swing_rank:
    name: Swing-Rangliste ein-/ausblenden
    initial: false
  stock_show_push_settings:
    name: Push-Einstellungen anzeigen
    initial: false
  stock_show_email_settings:
    name: E-Mail-Einstellungen anzeigen
    initial: false
  stock_push_briefing:
    name: Push · Tagesbriefing
    initial: true
  stock_push_buy:
    name: Push · Kaufzonen & RSI
    initial: true
  stock_push_sell:
    name: Push · Verkaufszonen & Stop-Loss
    initial: true
  stock_push_general:
    name: Push · System & CSV-Import
    initial: true
  stock_email_briefing:
    name: E-Mail · Tagesbriefing
    initial: true
  stock_email_buy:
    name: E-Mail · Kaufzonen & RSI
    initial: true
  stock_email_sell:
    name: E-Mail · Verkaufszonen & Stop-Loss
    initial: true
  stock_email_general:
    name: E-Mail · System & CSV-Import
    initial: true
  stock_setup_assistent_ausgeblendet:
    name: Setup-Assistent ausgeblendet
    icon: mdi:check-circle-outline
    initial: false

script:
  stock_refresh_license:
    alias: Lizenz & Abo prüfen
    sequence:
      - event: stock_monitor_refresh_license
  stock_test_ntfy:
    alias: ntfy.sh Test-Push senden
    sequence:
      - event: stock_monitor_test_ntfy
  stock_ask_gemini:
    alias: Frage an Gemini absenden
    sequence:
      - event: stock_monitor_ask_gemini
        event_data:
          question: "{{ states('input_text.stock_gemini_prompt') }}"
  stock_clear_gemini_qa:
    alias: KI-Antwort ausblenden
    sequence:
      - event: stock_monitor_clear_qa
  stock_briefing_close:
    alias: Briefing schließen
    sequence:
      - action: input_boolean.turn_off
        target:
          entity_id: input_boolean.stock_show_briefing
      - event: stock_monitor_ui_action
        event_data:
          action: briefing-CLOSE
  stock_scanner_core_toggle:
    alias: Core-Rangliste ein-/ausblenden
    sequence:
      - action: input_boolean.toggle
        target:
          entity_id: input_boolean.stock_show_scanner_core_rank
      - event: stock_monitor_ui_action
        event_data:
          action: scanner-core-TOGGLE
  stock_scanner_swing_toggle:
    alias: Swing-Rangliste ein-/ausblenden
    sequence:
      - action: input_boolean.toggle
        target:
          entity_id: input_boolean.stock_show_scanner_swing_rank
      - event: stock_monitor_ui_action
        event_data:
          action: scanner-swing-TOGGLE
  stock_watchlist_add:
    alias: Position speichern
    sequence:
      - event: stock_monitor_add
        event_data:
          ticker: "{{ states('input_text.stock_ticker_input') }}"
          name: "{{ states('input_text.stock_name_input') }}"
          buy_in: "{{ states('input_number.stock_buy_in_input') | float(0) }}"
          shares: "{{ states('input_number.stock_shares_input') | float(0) }}"
          strategy: "{{ states('input_select.stock_strategy_input') }}"
          min_price: "{{ states('input_number.stock_min_price_input') | float(0) }}"
          max_price: "{{ states('input_number.stock_max_price_input') | float(0) }}"
  stock_watchlist_info:
    alias: Detailansicht für Ticker öffnen
    sequence:
      - event: stock_monitor_info
        event_data:
          ticker: "{{ ticker | default(states('input_text.stock_ticker_input')) }}"
  stock_opportunity_scan:
    alias: Scanner jetzt starten
    sequence:
      - event: stock_monitor_scan
  stock_send_briefing_now:
    alias: Morgen-Briefing jetzt erstellen
    sequence:
      - event: stock_monitor_briefing
  stock_watchlist_edit:
    alias: Position zum Bearbeiten laden
    sequence:
      - event: stock_monitor_edit
        event_data:
          ticker: "{{ ticker | default('') }}"
          name: "{{ name | default('') }}"
          buy_in: "{{ buy_in | default(0) | float(0) }}"
          shares: "{{ shares | default(0) | float(0) }}"
          strategy: "{{ strategy | default('Auto') }}"
      - event: stock_monitor_ui_action
        event_data:
          action: "edit-{{ ticker | default('') }}"
  stock_watchlist_remove:
    alias: Position löschen
    sequence:
      - event: stock_monitor_remove
        event_data:
          ticker: "{{ ticker | default('') }}"
      - event: stock_monitor_ui_action
        event_data:
          action: "remove-{{ ticker | default('') }}"
"""

target_dirs = [d for d in ("/homeassistant/packages", "/config/packages") if os.path.isdir(d)]
for pkg_dir in target_dirs:
    entities_path = os.path.join(pkg_dir, "stockmonitor_pro_entities.yaml")
    with open(entities_path, "w", encoding="utf-8") as f:
        f.write(entities_yaml)
        f.flush()
        os.fsync(f.fileno())
    print(f"[OK] Helfer- & Skript-Package {entities_path} aktualisiert")

server = str(opts.get("smtp_server") or "").strip()
port = int(opts.get("smtp_port") or 587)
sender = str(opts.get("smtp_sender") or "").strip()
username = str(opts.get("smtp_username") or "").strip()
password = str(opts.get("smtp_password") or "").strip()
encryption = str(opts.get("smtp_encryption") or "starttls").strip().lower()
sender_name = str(opts.get("smtp_sender_name") or "Home Assistant Aktien-Cockpit").strip()
recipient = str(opts.get("smtp_recipient") or "").strip()

for pkg_dir in target_dirs:
    mail_path = os.path.join(pkg_dir, "stockmonitor_pro_mail.yaml")
    if server and sender and username and password and recipient:
        tls_line = "  tls: true" if encryption == "starttls" else "  tls: false"
        mail_yaml = (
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
        with open(mail_path, "w", encoding="utf-8") as f:
            f.write(mail_yaml)
            f.flush()
            os.fsync(f.fileno())
        print(f"[OK] SMTP-Package {mail_path} aktualisiert")
    else:
        if os.path.exists(mail_path):
            os.remove(mail_path)
        print(f"[INFO] SMTP-Konfiguration unvollständig – {mail_path} nicht geschrieben/entfernt")
PY

exec python3 /app/ha_runtime.py
