from datetime import datetime, time as dt_time, timedelta
import json
import os
import sys
import threading
import time
import types
import urllib.error
import urllib.request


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

    def log(self, msg: str, level: str = "INFO"):
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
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

    def fire_event(self, event_name: str, data: dict | None = None):
        with self._lock:
            cbs = list(self._event_listeners.get(str(event_name), []))
        for cb in cbs:
            try:
                cb(event_name, data or {}, {})
            except Exception as e:
                self.log(f"Event-Callback Fehler ({event_name}): {e}", level="ERROR")

    def listen_state(self, cb, entity_id: str):
        cur = self.get_state(entity_id)
        with self._lock:
            self._state_listeners.append({"entity_id": entity_id, "cb": cb, "last_state": cur})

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
                "handle": handle,
                "kind": "once",
                "cb": cb,
                "next_ts": time.time() + float(delay_sec),
                "kwargs": kwargs,
            })
            return handle

    def run_every(self, cb, start, interval_sec: float, **kwargs):
        with self._lock:
            self._timer_seq += 1
            handle = f"every_{self._timer_seq}"
            self._timers.append({
                "handle": handle,
                "kind": "interval",
                "cb": cb,
                "next_ts": self._parse_start_ts(start),
                "interval": float(interval_sec),
                "kwargs": kwargs,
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
                "handle": handle,
                "kind": "daily",
                "cb": cb,
                "next_ts": run_dt.timestamp(),
                "target_time": target_time,
                "kwargs": kwargs,
            })
            return handle

    def cancel_timer(self, handle):
        with self._lock:
            self._timers = [t for t in self._timers if t["handle"] != handle]

    def _poll_ha_events(self):
        while not self._stop_event.is_set():
            time.sleep(2.0)
            with self._lock:
                watchers = list(self._state_listeners)
            for w in watchers:
                cur = self.get_state(w["entity_id"])
                old = w["last_state"]
                if cur is not None and cur != old:
                    w["last_state"] = cur
                    try:
                        w["cb"](w["entity_id"], "state", old, cur, {})
                    except Exception as e:
                        self.log(f"State-Listener Fehler ({w['entity_id']}): {e}", level="ERROR")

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

        async def _ws_loop():
            while not self._stop_event.is_set():
                try:
                    async with websockets.connect(ws_url, ping_interval=20, ping_timeout=20) as ws:
                        auth_req = json.loads(await ws.recv())
                        if auth_req.get("type") == "auth_required":
                            await ws.send(json.dumps({"type": "auth", "access_token": self.supervisor_token}))
                            auth_res = json.loads(await ws.recv())
                            if auth_res.get("type") != "auth_ok":
                                self.log(f"HA WebSocket Auth fehlgeschlagen: {auth_res}", level="ERROR")
                                await asyncio.sleep(10)
                                continue

                        await ws.send(json.dumps({"id": 1, "type": "subscribe_events"}))
                        self.log("HA WebSocket Event-Bridge verbunden.")
                        self.fire_event("stock_monitor_ha_ready", {})

                        while not self._stop_event.is_set():
                            raw_msg = await ws.recv()
                            msg = json.loads(raw_msg)
                            if msg.get("type") == "event":
                                ev = msg.get("event") or {}
                                ev_type = str(ev.get("event_type") or "")
                                if ev_type.startswith("stock_monitor_"):
                                    self.fire_event(ev_type, ev.get("data") or {})
                except Exception as e:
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
    "ntfy_topic": "",
    "ntfy_click_url": "",
    "ha_notify_click_url": "",
    "smtp_server": "smtp.gmail.com",
    "smtp_port": 587,
    "smtp_sender": "",
    "smtp_username": "",
    "smtp_password": "",
    "smtp_encryption": "starttls",
    "smtp_sender_name": "Home Assistant Aktien-Cockpit",
    "smtp_recipient": "",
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
        "ntfy_click_url",
        "ha_notify_click_url",
        "smtp_server",
        "smtp_port",
        "smtp_sender",
        "smtp_username",
        "smtp_password",
        "smtp_encryption",
        "smtp_sender_name",
        "smtp_recipient",
        "interval_seconds",
        "off_hours_interval_seconds",
        "license_server_url",
        "license_ed25519_public_key_hex",
        "license_grace_hours",
    ):
        val = opts.get(env_key)
        if val is not None:
            os.environ[f"STOCKMONITOR_{env_key.upper()}"] = str(val)

    app.initialize()
    app.run_loop()


if __name__ == "__main__":
    main()
