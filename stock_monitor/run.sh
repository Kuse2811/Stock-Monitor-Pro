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
    "input_number.stock_default_order_fee": "1.0",
    "input_number.stock_max_order_fee_pct": "1.0",
    "input_select.stock_investment_style": "Ausgewogen",
    "input_select.stock_tax_church": "Keine",
    "input_number.stock_tax_allowance": "1000",
    "input_number.stock_max_position_weight": "25",
    "input_number.stock_sector_limit": "30",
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
  stock_tax_stock_loss:
    name: Verlusttopf Aktien (€)
    min: 0
    max: 10000000
    step: 0.01
    mode: box
  stock_tax_other_loss:
    name: Verlusttopf Sonstige (€)
    min: 0
    max: 10000000
    step: 0.01
    mode: box
  stock_tax_allowance:
    name: Sparerpauschbetrag (€)
    min: 0
    max: 1000000
    step: 1
    mode: box__INIT_ALLOWANCE__
  stock_max_position_weight:
    name: Max. Positionsgewicht (%)
    min: 5
    max: 100
    step: 1
    mode: box__INIT_MAX_WEIGHT__
  stock_sector_limit:
    name: Sektor-Limit (%)
    min: 5
    max: 100
    step: 1
    mode: box__INIT_SECTOR_LIMIT__
  stock_default_order_fee:
    name: Standard-Ordergebühr (€)
    min: 0
    max: 1000
    step: 0.01
    mode: box__INIT_DEFAULT_FEE__
  stock_max_order_fee_pct:
    name: Max. Gebühren für Kauf und Verkauf (% der Ordersumme)
    min: 0.1
    max: 10
    step: 0.1
    mode: box__INIT_FEE_PCT__
  stock_order_fee_input:
    name: Ordergebühr (0 = auto)
    min: 0
    max: 10000
    step: 0.01
    mode: box
  stock_tax_manual_pnl:
    name: Korrektur G&V (€)
    min: -10000000
    max: 10000000
    step: 0.01
    mode: box
  stock_tax_manual_fees:
    name: Korrektur Gebühren (€)
    min: 0
    max: 1000000
    step: 0.01
    mode: box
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
  stock_tax_church:
    name: Kirchensteuer
    options:
      - Keine
      - 8 %
      - 9 %__INIT_CHURCH__
  stock_investment_style:
    name: Anlagestil
    # Nur sichtbare Stilnamen. Ältere Zustände mit Prozent-Suffix werden im
    # StockMonitor-UI-Prefs-Restore auf diese Optionen abgebildet; die
    # zugehörigen Risiko-Prozentsätze stehen unverändert in sm_v040.py.
    options:
      - Defensiv
      - Ausgewogen
      - Offensiv__INIT_STYLE__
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
  stock_clear_gemini_qa:
    name: KI-Antwort ausblenden
    icon: mdi:eye-off-outline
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
    name: Steuern anzeigen
    icon: mdi:receipt-text-check__INIT_FIFO__
  stock_show_briefing:
    name: Morgen-Briefing einblenden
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
    ("__INIT_DEFAULT_FEE__", "input_number.stock_default_order_fee"),
    ("__INIT_FEE_PCT__", "input_number.stock_max_order_fee_pct"),
    ("__INIT_STYLE__", "input_select.stock_investment_style"),
    ("__INIT_CHURCH__", "input_select.stock_tax_church"),
    ("__INIT_ALLOWANCE__", "input_number.stock_tax_allowance"),
    ("__INIT_MAX_WEIGHT__", "input_number.stock_max_position_weight"),
    ("__INIT_SECTOR_LIMIT__", "input_number.stock_sector_limit"),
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
# ---------------------------------------------------------------------------
# packages-Eintrag automatisch in configuration.yaml ergänzen (ab 0.3.2).
# Sicher: nur Texteinfügung (Kommentare, !include und !secret bleiben
# erhalten), Sicherungskopie, Prüfung durch Home Assistant, automatische
# Wiederherstellung bei Fehlern. Steht "packages:" schon drin, passiert nichts.
# ---------------------------------------------------------------------------
python3 - <<'PY' || echo "[WARNUNG] packages-Prüfung übersprungen (unerwarteter Fehler) – Add-on startet trotzdem."
import json, os, re, shutil, sys, time, urllib.error, urllib.request
sys.path.insert(0, "/app")
import sm_paths

CONF = os.path.join(sm_paths.CONFIG_DIR, "configuration.yaml")
TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
PKG_LINE = "packages: !include_dir_named packages"


def api(method, path, payload=None, timeout=60):
    if not TOKEN:
        return None
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        f"http://supervisor/core/api{path}", data=data, method=method,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {}
    except Exception:
        return None


def check_config():
    """'valid', 'invalid' oder None (Home Assistant nicht erreichbar)."""
    res = api("POST", "/config/core/check_config", {}, timeout=120)
    if isinstance(res, dict) and res.get("result") in ("valid", "invalid"):
        return res.get("result"), str(res.get("errors") or "")
    return None, ""


def notify(title, message):
    api("POST", "/services/persistent_notification/create",
        {"title": title, "message": message, "notification_id": "stockmonitor_packages"}, timeout=10)


def has_packages_line(text):
    for line in text.splitlines():
        if re.match(r"^\s+packages\s*:", line) and not line.lstrip().startswith("#"):
            return line.strip()
    return None


if not os.path.isfile(CONF):
    print(f"[WARNUNG] {CONF} nicht gefunden – packages kann nicht automatisch eingetragen werden.")
    sys.exit(0)

with open(CONF, "r", encoding="utf-8") as f:
    original = f.read()

existing = has_packages_line(original)
if existing:
    if "packages" in existing.split(":", 1)[1]:
        print("[OK] configuration.yaml: packages ist bereits eingebunden.")
    else:
        print(f"[WARNUNG] configuration.yaml: packages zeigt auf einen anderen Ordner ({existing}). "
              f"StockMonitor legt sein Package in 'packages/' ab – bitte prüfen.")
    sys.exit(0)

lines = original.splitlines(keepends=True)
ha_idx = None
for i, line in enumerate(lines):
    if re.match(r"^homeassistant\s*:", line):
        ha_idx = i
        break

if ha_idx is not None:
    rest = lines[ha_idx].split(":", 1)[1].split("#", 1)[0].strip()
    if rest:
        # z. B. "homeassistant: !include ha.yaml" – nicht automatisch änderbar.
        msg = ("Der Block 'homeassistant:' wird bei dir ausgelagert oder ist einzeilig. "
               "Bitte unter 'homeassistant:' manuell ergänzen: " + PKG_LINE)
        print("[WARNUNG] " + msg)
        notify("StockMonitor: packages bitte manuell eintragen", msg)
        sys.exit(0)
    indent = "  "
    for nxt in lines[ha_idx + 1:]:
        stripped = nxt.strip()
        if not stripped or stripped.startswith("#"):
            continue
        lead = nxt[: len(nxt) - len(nxt.lstrip())]
        if lead:
            indent = lead
        break
    newline = "\r\n" if lines[ha_idx].endswith("\r\n") else "\n"
    if not lines[ha_idx].endswith(("\n", "\r\n")):
        lines[ha_idx] += newline
    lines.insert(ha_idx + 1, f"{indent}{PKG_LINE}{newline}")
    updated = "".join(lines)
else:
    sep = "" if original.endswith("\n") or not original else "\n"
    updated = original + sep + "\n# Von StockMonitor Pro ergänzt\nhomeassistant:\n  " + PKG_LINE + "\n"

# Lokale Plausibilitätsprüfung (HA-Tags wie !include/!secret werden toleriert).
try:
    import yaml

    class _Loader(yaml.SafeLoader):
        pass

    _Loader.add_multi_constructor("!", lambda loader, suffix, node: None)
    parsed = yaml.load(updated, Loader=_Loader) or {}
    ha_block = parsed.get("homeassistant") if isinstance(parsed, dict) else None
    if not isinstance(ha_block, dict) or "packages" not in ha_block:
        print("[WARNUNG] Automatisches Eintragen von packages nicht eindeutig möglich – bitte manuell ergänzen: " + PKG_LINE)
        sys.exit(0)
except Exception as e:
    print(f"[WARNUNG] configuration.yaml konnte nicht gelesen werden ({e}) – bitte manuell ergänzen: {PKG_LINE}")
    sys.exit(0)

before_state, _ = check_config()
if before_state == "invalid":
    print("[WARNUNG] Deine configuration.yaml ist bereits jetzt fehlerhaft – StockMonitor ändert nichts. "
          "Bitte erst die bestehenden Fehler beheben.")
    sys.exit(0)

backup = f"{CONF}.stockmonitor-backup-{time.strftime('%Y%m%d-%H%M%S')}"
shutil.copy2(CONF, backup)
tmp = CONF + ".stockmonitor.tmp"
with open(tmp, "w", encoding="utf-8", newline="") as f:
    f.write(updated)
    f.flush()
    os.fsync(f.fileno())
os.replace(tmp, CONF)
print(f"[OK] configuration.yaml: '{PKG_LINE}' ergänzt (Sicherung: {os.path.basename(backup)}).")

after_state, errors = check_config()
if after_state == "invalid":
    shutil.copy2(backup, CONF)
    print(f"[FEHLER] Home Assistant meldet nach der Änderung eine ungültige Konfiguration – Original wiederhergestellt. {errors[:300]}")
    notify("StockMonitor: packages nicht eingetragen",
           "Nach dem Eintragen meldete Home Assistant einen Konfigurationsfehler. "
           "Die ursprüngliche configuration.yaml wurde wiederhergestellt. Bitte manuell ergänzen: " + PKG_LINE)
    sys.exit(0)
if after_state is None:
    print("[HINWEIS] Home Assistant war für die Konfigurationsprüfung nicht erreichbar – Änderung bleibt bestehen.")

notify("StockMonitor: Neustart nötig",
       "StockMonitor hat **packages** in deiner configuration.yaml eingetragen "
       f"(Sicherung: `{os.path.basename(backup)}`). Bitte Home Assistant einmal neu starten, "
       "damit Helfer und Skripte geladen werden.")
PY
exec python3 /app/ha_runtime.py
