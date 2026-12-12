#!/usr/bin/with-contenv bash
set -eu
OPTIONS_FILE="/data/options.json"
# Alle Pfade kommen zentral aus /app/sm_paths.py (einzige Stelle).
CONFIG_DIR="$(python3 /app/sm_paths.py)"
SCRIPTS_DIR="${CONFIG_DIR}/scripts"
WWW_DIR="${CONFIG_DIR}/www"
PACKAGES_DIR="${CONFIG_DIR}/packages"
echo "[OK] Home-Assistant-Konfigurationsordner im Container: ${CONFIG_DIR}"
mkdir -p "${SCRIPTS_DIR}" "${WWW_DIR}" "${SCRIPTS_DIR}/import" "${PACKAGES_DIR}"
if [ -f /app/stock_monitor_click.js ]; then
  cp /app/stock_monitor_click.js "${WWW_DIR}/stock_monitor_click.js"
  echo "[OK] Frontend-Klick-Skript nach ${WWW_DIR}/stock_monitor_click.js kopiert"
fi
if [ -f /app/csv-upload-card.js ]; then
  cp /app/csv-upload-card.js "${WWW_DIR}/csv_upload_card.js"
  echo "[OK] CSV-Upload-Karte nach ${WWW_DIR}/csv_upload_card.js kopiert"
fi
if [ -f /app/stock_monitor_dashboard_modern.yaml ]; then
  cp /app/stock_monitor_dashboard_modern.yaml "${CONFIG_DIR}/stock_monitor_dashboard_modern.yaml"
  echo "[OK] Dashboard-YAML nach ${CONFIG_DIR}/stock_monitor_dashboard_modern.yaml kopiert"
fi
# Lovelace-Ressourcen werden nach der WebSocket-Authentifizierung über die
# offizielle HA-API registriert; .storage wird niemals direkt verändert.
echo "============================================================"
echo " StockMonitor Pro Add-on – Geführter Start"
echo "============================================================"
LICENSE_KEY="$(python3 -c 'import json, os; p="/data/options.json"; d=json.load(open(p)) if os.path.exists(p) else {}; print((d.get("license_key") or "").strip())')"
NTFY_TOPIC="$(python3 -c 'import json, os; p="/data/options.json"; d=json.load(open(p)) if os.path.exists(p) else {}; print((d.get("ntfy_topic") or "").strip())')"
SERVER_URL="$(python3 -c 'import json, os; p="/data/options.json"; d=json.load(open(p)) if os.path.exists(p) else {}; print((d.get("license_server_url") or "https://stockmonitor-licenses.duckdns.org").strip())')"
if [ -z "$LICENSE_KEY" ]; then
  echo "[HINWEIS] Kein Lizenzschlüssel hinterlegt -> Startet im Demo-Modus (max. 2 Depot / 2 Watchlist)."
  echo "          Hinterlege den Schlüssel bei Bedarf ausschließlich in der Add-on-Konfiguration."
else
  echo "[OK] Lizenzschlüssel hinterlegt -> Prüfe gegen ${SERVER_URL}"
fi
if [ -n "$NTFY_TOPIC" ]; then
  echo "[OK] ntfy-Topic gesetzt: ${NTFY_TOPIC} (Vergiss nicht, das Topic in der ntfy-App zu abonnieren!)"
fi
python3 - <<'PY'
import json, os, sys, urllib.error, urllib.request
sys.path.insert(0, "/app")
import sm_paths
opts = {}
if os.path.exists("/data/options.json"):
    with open("/data/options.json", "r", encoding="utf-8") as f:
        opts = json.load(f) or {}

# ---------------------------------------------------------------------------
# Startwerte für neue Helfer. "initial:" wird NUR gesetzt, solange
# der Helfer in Home Assistant noch nicht existiert (Erstinstallation).
# Danach stellt HA die vom Nutzer eingestellten Werte selbst wieder her.
# ---------------------------------------------------------------------------
SUPERVISOR_TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
MARKER = "/data/sm_helper_defaults_applied.json"
HELPER_DEFAULTS = {
    "input_number.stock_position_risk_pct": "2.0",
    "input_select.stock_chart_period": "90 Tage",
    "input_boolean.stock_chart_show_sma": "true",
    "input_boolean.stock_chart_show_levels": "true",
    "input_boolean.stock_chart_show_stop": "true",
    "input_boolean.stock_chart_show_buy_in": "true",
    "input_boolean.stock_chart_show_volume": "true",
    "input_boolean.stock_chart_show_rsi": "true",
    "input_boolean.stock_show_fifo": "true",
}

def _entity_exists(entity_id):
    if not SUPERVISOR_TOKEN:
        return None
    req = urllib.request.Request(
        f"http://supervisor/core/api/states/{entity_id}",
        headers={"Authorization": f"Bearer {SUPERVISOR_TOKEN}"})
    try:
        with urllib.request.urlopen(req, timeout=5):
            return True
    except urllib.error.HTTPError as e:
        return False if e.code == 404 else None
    except Exception:
        return None  # HA noch nicht erreichbar

try:
    with open(MARKER, "r", encoding="utf-8") as f:
        applied = set(json.load(f))
except Exception:
    applied = set()

init = {}
for ent_id, default in HELPER_DEFAULTS.items():
    if ent_id not in applied and _entity_exists(ent_id):
        applied.add(ent_id)
    init[ent_id] = "" if ent_id in applied else f"\n    initial: {default}"

try:
    with open(MARKER, "w", encoding="utf-8") as f:
        json.dump(sorted(applied), f)
except Exception:
    pass

entities_yaml = """input_text:
  stock_ntfy_topic:
    name: ntfy.sh Topic
    mode: text
  stock_gemini_prompt:
    name: KI-Frage
    mode: text
    max: 255
  stock_ticker_input:
    name: Ticker
    mode: text
  stock_name_input:
    name: Name
    mode: text
  stock_push_devices:
    name: Aktive Push-Geräte
    mode: text
  stock_notify_email:
    name: Empfänger-E-Mails
    mode: text
  stock_ui_action:
    name: UI-Aktion
    mode: text
input_number:
  stock_available_budget:
    name: Verfügbares Budget (€)
    min: 0
    max: 10000000
    step: 100
    mode: box
  stock_buy_tranche:
    name: Max. Kauftranche (€)
    min: 0
    max: 1000000
    step: 50
    mode: box
  stock_cash_reserve_pct:
    name: Cash-Reserve (%)
    min: 0
    max: 90
    step: 1
    mode: slider
  stock_position_risk_pct:
    name: Max. Risiko pro Position (%)
    icon: mdi:shield-percent
    min: 0.5
    max: 5
    step: 0.1
    unit_of_measurement: "%"
    mode: box__INIT_RISK__
  stock_buy_in_input:
    name: Buy-In (€)
    min: 0
    max: 1000000
    step: 0.01
    mode: box
  stock_shares_input:
    name: Stückzahl / Coins
    min: 0
    max: 1000000
    step: 0.001
    mode: box
  stock_min_price_input:
    name: Min.-Preisalarm (€)
    min: 0
    max: 1000000
    step: 0.01
    mode: box
  stock_max_price_input:
    name: Max.-Preisalarm (€)
    min: 0
    max: 1000000
    step: 0.01
    mode: box
input_select:
  stock_strategy_input:
    name: Strategie
    options:
      - Auto
      - Core
      - Swing
  stock_chart_period:
    name: Chart-Zeitraum
    icon: mdi:calendar-range
    options:
      - 1 Tag
      - 30 Tage
      - 90 Tage
      - 6 Monate
      - 1 Jahr
      - 3 Jahre__INIT_PERIOD__
  stock_push_device:
    name: Push-Gerät
    options:
      - Alle Mobilgeräte
      - Aus
input_button:
  stock_opportunity_scan:
    name: Marktchancen jetzt scannen
    icon: mdi:radar
  stock_send_briefing_now:
    name: Tagesbriefing erstellen
    icon: mdi:newspaper-check
  stock_test_ntfy:
    name: ntfy-Test senden
    icon: mdi:send-check
  stock_refresh_license:
    name: Lizenzstatus neu prüfen
    icon: mdi:license
  stock_ask_gemini:
    name: Frage an Gemini absenden
    icon: mdi:send
  stock_watchlist_add:
    name: Position speichern
    icon: mdi:content-save
input_datetime:
  stock_briefing_time:
    name: Briefing-Zeit
    has_date: false
    has_time: true
input_boolean:
  stock_depot_only_actionable:
    name: Nur Depot-Titel mit Signal
  stock_only_actionable:
    name: Nur Watchlist-Titel mit Signal
  stock_show_fifo:
    name: FIFO & Steuern anzeigen
    icon: mdi:receipt-text-check__INIT_FIFO__
  stock_show_briefing:
    name: Morgen-Briefing einblenden
  stock_show_scanner_core_rank:
    name: Core-Rangliste einblenden
  stock_show_scanner_swing_rank:
    name: Swing-Rangliste ein-/ausblenden
  stock_show_push_settings:
    name: Push-Einstellungen anzeigen
  stock_show_email_settings:
    name: E-Mail-Einstellungen anzeigen
  stock_push_briefing:
    name: Push · Tagesbriefing
  stock_push_buy:
    name: Push · Kaufzonen & RSI
  stock_push_sell:
    name: Push · Verkaufszonen & Stop-Loss
  stock_push_general:
    name: Push · System & CSV-Import
  stock_email_briefing:
    name: E-Mail · Tagesbriefing
  stock_email_buy:
    name: E-Mail · Kaufzonen & RSI
  stock_email_sell:
    name: E-Mail · Verkaufszonen & Stop-Loss
  stock_email_general:
    name: E-Mail · System & CSV-Import
  stock_setup_assistent_ausgeblendet:
    name: Setup-Assistent ausgeblendet
    icon: mdi:check-circle-outline
  stock_chart_show_sma:
    name: Chart · SMA 50/200
    icon: mdi:chart-bell-curve__INIT_SMA__
  stock_chart_show_levels:
    name: Chart · Kaufzonen & Ziele
    icon: mdi:target__INIT_LEVELS__
  stock_chart_show_stop:
    name: Chart · Stopp-Loss
    icon: mdi:shield-alert__INIT_STOP__
  stock_chart_show_buy_in:
    name: Chart · Buy-In
    icon: mdi:cash-marker__INIT_BUYIN__
  stock_chart_show_volume:
    name: Chart · Volumen
    icon: mdi:chart-bar__INIT_VOLUME__
  stock_chart_show_rsi:
    name: Chart · RSI
    icon: mdi:chart-line-variant__INIT_RSI__
recorder:
  exclude:
    entities:
      - sensor.stock_watchlist_summary
    entity_globs:
      - sensor.stock_monitor_*
    event_types:
      - stock_monitor_csv_upload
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
  stock_scanner_core_toggle:
    alias: Core-Rangliste ein-/ausblenden
    sequence:
      - action: input_boolean.toggle
        target:
          entity_id: input_boolean.stock_show_scanner_core_rank
  stock_scanner_swing_toggle:
    alias: Swing-Rangliste ein-/ausblenden
    sequence:
      - action: input_boolean.toggle
        target:
          entity_id: input_boolean.stock_show_scanner_swing_rank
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
  stock_scanner_watchlist_add:
    alias: Scanner-Treffer zur Watchlist hinzufügen
    sequence:
      - event: stock_monitor_scanner_add
        event_data:
          ticker: "{{ ticker | default('') }}"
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
  stock_watchlist_remove:
    alias: Position löschen
    sequence:
      - event: stock_monitor_remove
        event_data:
          ticker: "{{ ticker | default('') }}"
"""

for placeholder, ent_id in (
    ("__INIT_RISK__", "input_number.stock_position_risk_pct"),
    ("__INIT_PERIOD__", "input_select.stock_chart_period"),
    ("__INIT_SMA__", "input_boolean.stock_chart_show_sma"),
    ("__INIT_LEVELS__", "input_boolean.stock_chart_show_levels"),
    ("__INIT_STOP__", "input_boolean.stock_chart_show_stop"),
    ("__INIT_BUYIN__", "input_boolean.stock_chart_show_buy_in"),
    ("__INIT_VOLUME__", "input_boolean.stock_chart_show_volume"),
    ("__INIT_RSI__", "input_boolean.stock_chart_show_rsi"),
    ("__INIT_FIFO__", "input_boolean.stock_show_fifo"),
):
    entities_yaml = entities_yaml.replace(placeholder, init[ent_id])

target_dirs = [sm_paths.PACKAGES_DIR]
for pkg_dir in target_dirs:
    entities_path = os.path.join(pkg_dir, "stockmonitor_pro_entities.yaml")
    with open(entities_path, "w", encoding="utf-8") as f:
        f.write(entities_yaml)
        f.flush()
        os.fsync(f.fileno())
    print(f"[OK] Helfer- & Skript-Package {entities_path} aktualisiert")

# Alte separate Helfer-Datei aus 4.2.0 entfernen (sonst doppelte Definitionen).
for pkg_dir in target_dirs:
    legacy_helpers = os.path.join(pkg_dir, "stock_monitor_helpers_v4_2.yaml")
    if os.path.exists(legacy_helpers):
        os.remove(legacy_helpers)
        print(f"[OK] Separate Helfer-Datei entfernt: {legacy_helpers}")

# SMTP-Zugangsdaten bleiben ausschließlich in /data/options.json. Ältere
# Versionen legten das Passwort im Klartext im packages-Ordner ab.
for pkg_dir in target_dirs:
    legacy_mail_path = os.path.join(pkg_dir, "stockmonitor_pro_mail.yaml")
    if os.path.exists(legacy_mail_path):
        os.remove(legacy_mail_path)
        print(f"[OK] Unsicheres Legacy-SMTP-Package entfernt: {legacy_mail_path}")
PY
exec python3 /app/ha_runtime.py
