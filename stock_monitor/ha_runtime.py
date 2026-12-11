from datetime import datetime, time as dt_time, timedelta
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import sys
import threading
import time
import types
import urllib.error
import urllib.request


def _load_build_version() -> str:
    for path in ("/app/BUILD_VERSION", os.path.join(os.path.dirname(__file__), "BUILD_VERSION")):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                value = handle.read().strip()
            if value:
                return value
        except OSError:
            continue
    return "0.2.5"


RUNTIME_VERSION = _load_build_version()
# Home Assistant verlangt einen Bindestrich im Dashboard-Pfad.
DASHBOARD_URL_PATH = "stock-monitor"
DASHBOARD_TITLE = "StockMonitor"


class HassRuntime:
    def __init__(self, args: dict | None = None):
        self.args = dict(args or {})
        self.supervisor_token = str(os.environ.get("SUPERVISOR_TOKEN", "") or "").strip()
        self.base_url = "http://supervisor/core/api"
        self._event_listeners: dict[str, list] = {}
        self._state_listeners: list[dict] = []
        self._timers: list[dict] = []
        self._timer_seq = 0
        self._stop_event = threading.Event()
        self._lock = threading.RLock()
        self._cb_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="sm-cb")
        self._ws_connected = threading.Event()

    def log(self, msg: str, level: str = "INFO"):
        ts = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z%z")
        print(f"[{ts}] [{str(level or 'INFO').upper()}] {msg}", flush=True)

    def _api_request(self, method: str, path: str, payload: dict | None = None):
        if not self.supervisor_token:
            return None
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "Authorization": f"Bearer {self.supervisor_token}",
            "Content-Type": "application/json",
        }
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            if e.code != 404:
                self.log(f"HA API {method} {path} -> HTTP {e.code}", level="DEBUG")
            return None
        except Exception as e:
            self.log(f"HA API Fehler {method} {path}: {e}", level="DEBUG")
            return None

    def entity_exists(self, entity_id: str) -> bool:
        return self._api_request("GET", f"/states/{entity_id}") is not None

    def get_state(self, entity_id: str):
        res = self._api_request("GET", f"/states/{entity_id}")
        if isinstance(res, dict):
            return res.get("state")
        return None

    def set_state(self, entity_id: str, state=None, attributes: dict | None = None):
        body = {"state": "" if state is None else str(state)}
        if isinstance(attributes, dict):
            body["attributes"] = attributes
        self._api_request("POST", f"/states/{entity_id}", body)

    def call_service(self, service: str, **kwargs):
        svc_clean = str(service or "").strip().lstrip("/")
        if "." in svc_clean and "/" not in svc_clean:
            domain, srv = svc_clean.split(".", 1)
        elif "/" in svc_clean:
            domain, srv = svc_clean.split("/", 1)
        else:
            return
        self._api_request("POST", f"/services/{domain}/{srv}", kwargs or {})

    def list_services(self) -> list[dict]:
        res = self._api_request("GET", "/services")
        out = []
        if isinstance(res, list):
            for dom_entry in res:
                dom = dom_entry.get("domain")
                srvs = dom_entry.get("services") or {}
                for srv_name in srvs.keys():
                    out.append({"domain": dom, "service": srv_name})
        return out

    def listen_event(self, cb, event_name: str):
        with self._lock:
            self._event_listeners.setdefault(str(event_name), []).append(cb)
            listener_count = len(self._event_listeners.get(str(event_name), []))
        self.log(f"Event-Listener registriert: {event_name} ({listener_count})", level="DEBUG")

    def fire_event(self, event_name: str, data: dict | None = None):
        with self._lock:
            cbs = list(self._event_listeners.get(str(event_name), []))
        if str(event_name).startswith("stock_monitor_"):
            keys = sorted((data or {}).keys()) if isinstance(data, dict) else []
            self.log(f"Event-Dispatch: {event_name} -> {len(cbs)} Handler; Felder={keys}", level="DEBUG")
        for cb in cbs:
            self._cb_pool.submit(self._safe_event_callback, cb, event_name, data or {})

    def _safe_event_callback(self, cb, event_name: str, data: dict):
        try:
            cb(event_name, data, {})
        except Exception as e:
            self.log(f"Event-Callback Fehler ({event_name}): {e}", level="ERROR")

    def _safe_state_callback(self, cb, entity_id: str, old_state, new_state):
        try:
            cb(entity_id, "state", old_state, new_state, {})
        except Exception as e:
            self.log(f"State-Listener Fehler ({entity_id}): {e}", level="ERROR")

    def listen_state(self, cb, entity_id: str):
        initial_state = self.get_state(entity_id)
        with self._lock:
            self._state_listeners.append({
                "entity_id": entity_id,
                "cb": cb,
                "last_state": initial_state,
                "initialized": initial_state is not None,
            })

    def _parse_start_ts(self, start) -> float:
        now = time.time()
        if start is None or start == "now":
            return now
        s = str(start).strip()
        if s.startswith("now+"):
            try:
                return now + float(s[4:])
            except ValueError:
                return now
        return now

    def run_in(self, cb, delay_sec: float, **kwargs):
        with self._lock:
            self._timer_seq += 1
            handle = f"in_{self._timer_seq}"
            self._timers.append({
                "handle": handle, "kind": "once", "cb": cb,
                "next_ts": time.time() + float(delay_sec), "kwargs": kwargs,
            })
            return handle

    def run_every(self, cb, start, interval_sec: float, **kwargs):
        with self._lock:
            self._timer_seq += 1
            handle = f"every_{self._timer_seq}"
            self._timers.append({
                "handle": handle, "kind": "interval", "cb": cb,
                "next_ts": self._parse_start_ts(start), "interval": float(interval_sec), "kwargs": kwargs,
            })
            return handle

    def run_daily(self, cb, target_time: dt_time, **kwargs):
        now = datetime.now()
        run_dt = datetime.combine(now.date(), target_time)
        if run_dt <= now:
            run_dt += timedelta(days=1)
        with self._lock:
            self._timer_seq += 1
            handle = f"daily_{self._timer_seq}"
            self._timers.append({
                "handle": handle, "kind": "daily", "cb": cb,
                "next_ts": run_dt.timestamp(), "target_time": target_time, "kwargs": kwargs,
            })
            return handle

    def cancel_timer(self, handle):
        with self._lock:
            self._timers = [t for t in self._timers if t["handle"] != handle]

    def _poll_ha_events(self):
        """Ausfallsicherer Zustandsabgleich mit einem REST-Aufruf pro Runde."""
        while not self._stop_event.is_set():
            time.sleep(2.0)
            all_states = self._api_request("GET", "/states")
            if not isinstance(all_states, list):
                continue
            state_map = {
                str(item.get("entity_id") or ""): item.get("state")
                for item in all_states
                if isinstance(item, dict) and item.get("entity_id")
            }
            with self._lock:
                watchers = list(self._state_listeners)
            for w in watchers:
                if w["entity_id"] not in state_map:
                    continue
                cur = state_map[w["entity_id"]]
                with self._lock:
                    old = w["last_state"]
                    if not w.get("initialized"):
                        w["last_state"] = cur
                        w["initialized"] = True
                        continue
                    if cur == old:
                        continue
                    w["last_state"] = cur
                self._cb_pool.submit(self._safe_state_callback, w["cb"], w["entity_id"], old, cur)

    def _dispatch_state_changed(self, event_data: dict):
        entity_id = str((event_data or {}).get("entity_id") or "")
        if not entity_id:
            return
        old_obj = (event_data or {}).get("old_state") or {}
        new_obj = (event_data or {}).get("new_state") or {}
        old_state = old_obj.get("state") if isinstance(old_obj, dict) else None
        new_state = new_obj.get("state") if isinstance(new_obj, dict) else None
        to_call = []
        with self._lock:
            for w in self._state_listeners:
                if w["entity_id"] != entity_id:
                    continue
                already_seen = w.get("initialized") and w["last_state"] == new_state
                w["last_state"] = new_state
                w["initialized"] = True
                if old_state != new_state and not already_seen:
                    to_call.append(w)
        for w in to_call:
            self._cb_pool.submit(self._safe_state_callback, w["cb"], entity_id, old_state, new_state)

    def _listen_ha_ws_events(self):
        if not self.supervisor_token:
            return
        try:
            import asyncio
            import websockets
        except ImportError:
            self.log("Paket 'websockets' fehlt – HA-Events über WebSocket inaktiv.", level="WARNING")
            return
        ws_url = "ws://supervisor/core/websocket"

        async def _ws_command(ws, asyncio_mod, next_id, payload, timeout=15):
            """Sendet einen WS-Befehl und wartet auf genau dessen Ergebnis-ID."""
            command_id = next_id()
            message = dict(payload)
            message["id"] = command_id
            await ws.send(json.dumps(message))
            while True:
                raw = json.loads(await asyncio_mod.wait_for(ws.recv(), timeout=timeout))
                if raw.get("type") == "result" and raw.get("id") == command_id:
                    return raw

        def _asset_version(file_name):
            path = os.path.join("/app", file_name)
            try:
                with open(path, "rb") as handle:
                    digest = hashlib.sha256(handle.read()).hexdigest()[:12]
                return f"{RUNTIME_VERSION}-{digest}"
            except OSError:
                return RUNTIME_VERSION

        async def _ensure_lovelace_resources(ws, asyncio_mod, next_id):
            wanted = {
                "/local/stock_monitor_click.js": f"/local/stock_monitor_click.js?v={_asset_version('stock_monitor_click.js')}",
                "/local/csv_upload_card.js": f"/local/csv_upload_card.js?v={_asset_version('csv-upload-card.js')}",
            }
            try:
                raw = await _ws_command(ws, asyncio_mod, next_id, {"type": "lovelace/resources"})
                if raw.get("type") != "result" or not raw.get("success"):
                    self.log("Lovelace-Ressourcen konnten nicht per API gelesen werden (evtl. YAML-Modus).", level="WARNING")
                    return
                resources = raw.get("result") or []
                by_base = {
                    str(item.get("url") or "").split("?", 1)[0]: item
                    for item in resources if isinstance(item, dict)
                }
                for base_url, versioned_url in wanted.items():
                    existing = by_base.get(base_url)
                    if existing:
                        if str(existing.get("url") or "") == versioned_url and str(existing.get("type") or existing.get("res_type") or "") == "module":
                            continue
                        payload = {"type": "lovelace/resources/update",
                                   "resource_id": existing.get("id"), "res_type": "module", "url": versioned_url}
                    else:
                        payload = {"type": "lovelace/resources/create",
                                   "res_type": "module", "url": versioned_url}
                    result = await _ws_command(ws, asyncio_mod, next_id, payload)
                    if result.get("type") != "result" or not result.get("success"):
                        self.log(f"Lovelace-Ressource {base_url} konnte nicht registriert werden: {result.get('error')}", level="WARNING")
            except Exception as e:
                self.log(f"Lovelace-Ressourcenregistrierung übersprungen: {e}", level="DEBUG")

        async def _ensure_stockmonitor_dashboard(ws, asyncio_mod, next_id):
            """Legt das Storage-Dashboard an und überschreibt dessen Konfiguration."""
            try:
                import yaml
                dashboard_path = "/app/stock_monitor_dashboard_modern.yaml"
                with open(dashboard_path, "r", encoding="utf-8") as handle:
                    dashboard_config = yaml.safe_load(handle)
                if not isinstance(dashboard_config, dict) or not isinstance(dashboard_config.get("views"), list):
                    raise ValueError("Dashboard-YAML enthält keine gültige views-Liste")

                listed = await _ws_command(ws, asyncio_mod, next_id, {"type": "lovelace/dashboards/list"})
                if not listed.get("success"):
                    raise RuntimeError(f"Dashboard-Liste abgelehnt: {listed.get('error')}")
                dashboards = listed.get("result") or []
                existing = next(
                    (item for item in dashboards if isinstance(item, dict) and item.get("url_path") == DASHBOARD_URL_PATH),
                    None,
                )
                common = {
                    "url_path": DASHBOARD_URL_PATH,
                    "title": DASHBOARD_TITLE,
                    "icon": "mdi:chart-line",
                    "show_in_sidebar": True,
                    "require_admin": False,
                }
                if existing is None:
                    created = await _ws_command(
                        ws, asyncio_mod, next_id,
                        {"type": "lovelace/dashboards/create", "mode": "storage", **common},
                    )
                    if not created.get("success"):
                        raise RuntimeError(f"Dashboard konnte nicht angelegt werden: {created.get('error')}")
                    self.log(f"Dashboard '{DASHBOARD_TITLE}' in der Seitenleiste angelegt.")
                elif existing.get("id"):
                    updated = await _ws_command(
                        ws, asyncio_mod, next_id,
                        {"type": "lovelace/dashboards/update", "dashboard_id": existing["id"], **common},
                    )
                    if not updated.get("success"):
                        self.log(f"Dashboard-Metadaten konnten nicht aktualisiert werden: {updated.get('error')}", level="WARNING")

                saved = await _ws_command(
                    ws, asyncio_mod, next_id,
                    {"type": "lovelace/config/save", "url_path": DASHBOARD_URL_PATH, "config": dashboard_config},
                    timeout=30,
                )
                if not saved.get("success"):
                    raise RuntimeError(f"Dashboard-Konfiguration konnte nicht gespeichert werden: {saved.get('error')}")
                self.log(f"Dashboard '{DASHBOARD_TITLE}' aus stock_monitor_dashboard_modern.yaml aktualisiert.")
            except Exception as exc:
                self.log(f"StockMonitor-Dashboard konnte nicht automatisch aktualisiert werden: {exc}", level="ERROR")

        async def _ws_loop():
            while not self._stop_event.is_set():
                try:
                    async with websockets.connect(ws_url, ping_interval=20, ping_timeout=20, max_size=None) as ws:
                        auth_req = json.loads(await ws.recv())
                        if auth_req.get("type") == "auth_required":
                            await ws.send(json.dumps({"type": "auth", "access_token": self.supervisor_token}))
                            auth_res = json.loads(await ws.recv())
                            if auth_res.get("type") != "auth_ok":
                                self.log(f"HA WebSocket Auth fehlgeschlagen: {auth_res}", level="ERROR")
                                await asyncio.sleep(10)
                                continue

                        # HA verlangt pro Verbindung streng steigende Nachrichten-IDs.
                        id_counter = {"value": 0}

                        def next_id():
                            id_counter["value"] += 1
                            return id_counter["value"]

                        await _ensure_lovelace_resources(ws, asyncio, next_id)
                        await _ensure_stockmonitor_dashboard(ws, asyncio, next_id)

                        sub_id = next_id()
                        await ws.send(json.dumps({"id": sub_id, "type": "subscribe_events"}))
                        sub_res = None
                        for _ in range(20):
                            candidate = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                            if candidate.get("type") == "result" and candidate.get("id") == sub_id:
                                sub_res = candidate
                                break
                        if not sub_res or not sub_res.get("success"):
                            raise RuntimeError(f"subscribe_events abgelehnt: {sub_res}")

                        self._ws_connected.set()
                        self.log(f"HA WebSocket Event-Bridge verbunden (Abo-ID {sub_id}, alle Events).")
                        self.fire_event("stock_monitor_ha_ready", {})

                        while not self._stop_event.is_set():
                            msg = json.loads(await ws.recv())
                            if msg.get("type") != "event":
                                continue
                            ev = msg.get("event") or {}
                            ev_type = str(ev.get("event_type") or "")
                            if ev_type == "state_changed":
                                self._dispatch_state_changed(ev.get("data") or {})
                            elif ev_type.startswith("stock_monitor_"):
                                ev_data = ev.get("data") or {}
                                keys = sorted(ev_data.keys()) if isinstance(ev_data, dict) else []
                                self.log(f"HA Event empfangen: {ev_type}; Felder={keys}", level="DEBUG")
                                self.fire_event(ev_type, ev_data)
                except Exception as e:
                    self._ws_connected.clear()
                    self.log(f"HA WebSocket Verbindung unterbrochen ({e}) – Reconnect in 5s...", level="DEBUG")
                    await asyncio.sleep(5)

        asyncio.run(_ws_loop())

    def run_loop(self):
        threading.Thread(target=self._poll_ha_events, daemon=True).start()
        threading.Thread(target=self._listen_ha_ws_events, daemon=True).start()
        while not self._stop_event.is_set():
            now_ts = time.time()
            due = []
            with self._lock:
                remaining = []
                for t in self._timers:
                    if now_ts >= t["next_ts"]:
                        due.append(t)
                        if t["kind"] == "interval":
                            t["next_ts"] = now_ts + t["interval"]
                            remaining.append(t)
                        elif t["kind"] == "daily":
                            nd = datetime.now().date() + timedelta(days=1)
                            t["next_ts"] = datetime.combine(nd, t["target_time"]).timestamp()
                            remaining.append(t)
                    else:
                        remaining.append(t)
                self._timers = remaining
            for t in due:
                try:
                    t["cb"](t["kwargs"])
                except Exception as e:
                    self.log(f"Timer-Fehler ({t['handle']}): {e}", level="ERROR")
            time.sleep(1.0)
        self._cb_pool.shutdown(wait=False, cancel_futures=True)


def _install_appdaemon_module_shims(runtime_cls):
    mod_appdaemon = types.ModuleType("appdaemon")
    mod_plugins = types.ModuleType("appdaemon.plugins")
    mod_hass = types.ModuleType("appdaemon.plugins.hass")
    mod_hassapi = types.ModuleType("appdaemon.plugins.hass.hassapi")
    mod_appdaemon.__path__ = []
    mod_plugins.__path__ = []
    mod_hass.__path__ = []
    mod_hassapi.Hass = runtime_cls
    mod_appdaemon.plugins = mod_plugins
    mod_plugins.hass = mod_hass
    mod_hass.hassapi = mod_hassapi
    sys.modules["appdaemon"] = mod_appdaemon
    sys.modules["appdaemon.plugins"] = mod_plugins
    sys.modules["appdaemon.plugins.hass"] = mod_hass
    sys.modules["appdaemon.plugins.hass.hassapi"] = mod_hassapi
    return mod_hassapi


DEFAULT_ADDON_OPTIONS = {
    "license_key": "",
    "ntfy_server_url": "https://ntfy.sh",
    "ntfy_topic": "",
    "ntfy_token": "",
    "ntfy_click_url": "",
    "ha_notify_click_url": "homeassistant://navigate/stock-monitor/cockpit",
    "smtp_server": "smtp.gmail.com",
    "smtp_port": 587,
    "smtp_sender": "",
    "smtp_username": "",
    "smtp_password": "",
    "smtp_encryption": "starttls",
    "smtp_sender_name": "Home Assistant Aktien-Cockpit",
    "smtp_recipient": "",
    "crypto_personal_tax_rate_pct": 35.0,
    "crypto_tax_free_limit_eur": 1000.0,
    "position_risk_pct": 2.0,
    "order_fee_eur": 1.0,
    "sector_limit_pct": 30.0,
    # Feste interne Werte (nicht über Add-on-UI sichtbar)
    "interval_seconds": 300,
    "off_hours_interval_seconds": 1800,
    "license_server_url": "https://stockmonitor-licenses.duckdns.org",
    "license_ed25519_public_key_hex": "c985a862cd2225b8af266853ae98793c998bec31e56b32a594b31d33f9fe6122",
    "license_grace_hours": 72,
}


def _load_addon_options() -> dict:
    merged = dict(DEFAULT_ADDON_OPTIONS)
    opts_path = "/data/options.json"
    if os.path.exists(opts_path):
        try:
            with open(opts_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                for k, v in data.items():
                    if k in DEFAULT_ADDON_OPTIONS and isinstance(v, str) and v.strip() == "" and DEFAULT_ADDON_OPTIONS[k] != "":
                        continue
                    merged[k] = v
        except Exception:
            pass
    return merged


def main():
    opts = _load_addon_options()
    hassapi_mod = _install_appdaemon_module_shims(HassRuntime)
    import stock_monitor as sm_mod
    sm_mod.hass = hassapi_mod
    app = sm_mod.StockMonitor()
    app.args = opts
    app.supervisor_token = str(os.environ.get("SUPERVISOR_TOKEN", "") or "").strip()
    app.base_url = "http://supervisor/core/api"
    path_defaults = {
        "license_cache_file": "/config/scripts/stock_monitor_license.json",
        "watchlist_file": "/config/scripts/watchlist.json",
        "state_file": "/config/scripts/stock_monitor_state.json",
        "signals_file": "/config/scripts/signals_history.json",
        "trades_file": "/config/scripts/trade_history.json",
        "scanner_file": "/config/scripts/scanner_results.json",
        "scanner_pool_file": "/config/scripts/scanner_pool.json",
        "import_dir": "/config/scripts/import",
        "www_dir": "/config/www",
    }
    for attr_name, default_path in path_defaults.items():
        cur_val = str(getattr(app, attr_name, "") or "").strip()
        if not cur_val:
            setattr(app, attr_name, default_path)
        elif cur_val.startswith("/homeassistant/"):
            setattr(app, attr_name, cur_val.replace("/homeassistant/", "/config/", 1))
    raw_www = str(getattr(app, "www_dir", "") or "").strip()
    if not raw_www or raw_www == "www":
        setattr(app, "www_dir", "/config/www")
    elif raw_www.startswith("/homeassistant/"):
        setattr(app, "www_dir", raw_www.replace("/homeassistant/", "/config/", 1))
    if getattr(app, "license_client", None) is not None and getattr(app, "license_cache_file", ""):
        app.license_client.cache_file = app.license_cache_file
        if hasattr(app.license_client, "_load_or_init_state"):
            app.license_client.state = app.license_client._load_or_init_state()
    for env_key in (
        "ntfy_server_url", "ntfy_token", "ntfy_click_url", "ha_notify_click_url",
        "smtp_server", "smtp_port", "smtp_sender", "smtp_username", "smtp_password",
        "smtp_encryption", "smtp_sender_name", "smtp_recipient",
        "crypto_personal_tax_rate_pct", "crypto_tax_free_limit_eur",
        "position_risk_pct", "order_fee_eur", "sector_limit_pct",
        "interval_seconds", "off_hours_interval_seconds",
        "license_server_url", "license_ed25519_public_key_hex", "license_grace_hours",
    ):
        val = opts.get(env_key)
        if val is not None:
            os.environ[f"STOCKMONITOR_{env_key.upper()}"] = str(val)
    app.initialize()
    app.run_loop()


if __name__ == "__main__":
    main()
