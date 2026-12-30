"""
StockMonitor Pro - Lizenzserver-Client, Basis- & Abo-Prüfung, Ed25519-Signatur & KI-Proxy
"""
import base64
import hashlib
import hmac
import json
import os
import platform
import threading
import time
import urllib.error
import urllib.request

import sm_paths
from datetime import datetime, timezone

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519

DEFAULT_ED25519_PUBLIC_KEY_HEX = "c985a862cd2225b8af266853ae98793c998bec31e56b32a594b31d33f9fe6122"


class AiLimitReached(RuntimeError):
    """Tageslimit für KI-Aufrufe am Lizenzserver erreicht – nicht wiederholen."""


class AiUpstreamLimited(RuntimeError):
    """Gemini-Kontingent bei Google erschöpft – bis retry_at keine KI-Aufrufe."""

    def __init__(self, msg: str, retry_at_ts: float, retry_at_local: str = ""):
        super().__init__(msg)
        self.retry_at_ts = float(retry_at_ts or 0)
        self.retry_at_local = retry_at_local


class LicenseClient:
    """Prüft Basis-Lizenz & Pro-Abo gegen den Lizenzserver, verifiziert Ed25519/HMAC-Signaturen,
    verwaltet das tägliche AI Fair-Use-Kontingent und leitet KI-Anfragen über den Proxy."""

    def __init__(
        self,
        license_server_url: str,
        license_key: str,
        cache_file: str = sm_paths.LICENSE_CACHE_FILE,
        ai_daily_limit: int = 40,
        grace_hours: int = 72,
        public_hmac_secret: str = "",
        ed25519_public_key_hex: str = DEFAULT_ED25519_PUBLIC_KEY_HEX,
        timeout_sec: int = 12,
        logger=None,
    ):
        self.server_url = str(license_server_url or "").strip().rstrip("/")
        self.license_key = str(license_key or "").strip()
        self.cache_file = cache_file
        self.ai_daily_limit = max(1, int(ai_daily_limit or 40))
        self.grace_seconds = max(3600, int(grace_hours or 72) * 3600)
        self.public_hmac_secret = str(public_hmac_secret or "").strip()
        self.ed25519_public_key_hex = str(ed25519_public_key_hex or "").strip()
        self._ed25519_public_key = None
        if self.ed25519_public_key_hex:
            try:
                self._ed25519_public_key = ed25519.Ed25519PublicKey.from_public_bytes(
                    bytes.fromhex(self.ed25519_public_key_hex)
                )
            except Exception as e:
                if logger:
                    logger(f"Ungültiger Ed25519 Public Key: {e}", level="WARNING")
        self.timeout_sec = max(4, int(timeout_sec or 12))
        self._log = logger or (lambda msg, level="INFO": None)
        self._lock = threading.RLock()
        self._last_remote_check = 0.0
        self._remote_interval_sec = 900
        # Sperre nach „Google-Kontingent erschöpft“ (nur im Speicher; ein Add-on-Neustart hebt sie auf).
        self.ai_blocked_until = 0.0
        self.ai_blocked_until_local = ""
        self.state = self._load_or_init_state()

    def get_machine_fingerprint(self) -> str:
        raw = "|".join([
            platform.node() or "unknown-node",
            platform.system() or "unknown-sys",
            platform.machine() or "unknown-arch",
            os.path.abspath(self.cache_file),
        ])
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    def _today_key(self) -> str:
        return datetime.now().strftime("%Y-%m-%d")

    def _default_state(self) -> dict:
        return {
            "license_key": self.license_key,
            "machine_id": self.get_machine_fingerprint(),
            "valid": False,
            "base_active": False,
            "pro_active": False,
            "plan": "free",
            "base_status": "unlicensed",
            "status": "unlicensed",
            "message": "Keine gültige Lizenz hinterlegt – Demo-Modus (max. 2 Depot / 2 Watchlist).",
            "expires_at": None,
            "last_verified_ts": 0.0,
            "last_server_response_ts": 0.0,
            "signature": "",
            "signature_alg": "",
            "ai_daily_limit": self.ai_daily_limit,
            "ai_usage_by_day": {},
        }

    def _load_or_init_state(self) -> dict:
        st = self._default_state()
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    st.update(loaded)
            except Exception as e:
                self._log(f"Lizenz-Cache konnte nicht geladen werden: {e}", level="WARNING")

        st["license_key"] = self.license_key
        st["machine_id"] = self.get_machine_fingerprint()
        # Ein positiver Offline-Status darf nur aus einer weiterhin gültig
        # signierten Serverantwort stammen. Nutzungszähler bleiben erhalten.
        if (st.get("valid") or st.get("base_active") or st.get("pro_active")) and not self._verify_payload_signature(st):
            usage = st.get("ai_usage_by_day") if isinstance(st.get("ai_usage_by_day"), dict) else {}
            st = self._default_state()
            st["ai_usage_by_day"] = usage
            st["status"] = "invalid_cache_signature"
            st["base_status"] = "invalid_cache_signature"
            st["message"] = "Lokaler Lizenz-Cache war nicht authentisch signiert; erneute Online-Prüfung erforderlich."
        if "pro_active" not in st:
            st["pro_active"] = bool(st.get("valid"))
        if "base_active" not in st:
            st["base_active"] = bool(st.get("valid"))
        if not isinstance(st.get("ai_usage_by_day"), dict):
            st["ai_usage_by_day"] = {}
        self._prune_old_usage(st)
        return st

    def _prune_old_usage(self, st: dict, keep_days: int = 14):
        usage = st.get("ai_usage_by_day")
        if not isinstance(usage, dict):
            st["ai_usage_by_day"] = {}
            return
        keys = sorted(usage.keys())
        if len(keys) > keep_days:
            for k in keys[:-keep_days]:
                usage.pop(k, None)

    def _save_state_locked(self):
        self._prune_old_usage(self.state)
        parent = os.path.dirname(self.cache_file)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = f"{self.cache_file}.{os.getpid()}.tmp"
        disk_state = dict(self.state)
        # Der Schlüssel liegt bereits geschützt in /data/options.json und wird
        # nicht zusätzlich im beschreibbaren Konfigurations-Cache dupliziert.
        disk_state["license_key"] = ""
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(disk_state, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.cache_file)

    def _build_canonical_payload(self, payload: dict) -> bytes:
        return json.dumps(
            {
                "valid": bool(payload.get("valid")),
                "base_active": bool(payload.get("base_active")),
                "pro_active": bool(payload.get("pro_active")),
                "plan": str(payload.get("plan") or "free"),
                "base_status": str(payload.get("base_status") or "inactive"),
                "status": str(payload.get("status") or "inactive"),
                "expires_at": payload.get("expires_at"),
                "ai_daily_limit": int(payload.get("ai_daily_limit") or self.ai_daily_limit),
                "license_key": str(payload.get("license_key") or self.license_key),
                "machine_id": str(payload.get("machine_id") or self.get_machine_fingerprint()),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")

    def _verify_payload_signature(self, payload: dict) -> bool:
        sig = str(payload.get("signature") or "").strip()
        alg = str(payload.get("signature_alg") or "").strip().lower()

        if self._ed25519_public_key is not None:
            if not sig:
                return False
            canonical = self._build_canonical_payload(payload)
            try:
                self._ed25519_public_key.verify(base64.b64decode(sig), canonical)
                return True
            except (InvalidSignature, ValueError, TypeError):
                return False

        if alg == "ed25519" and self._ed25519_public_key is None:
            return False

        if not self.public_hmac_secret:
            return True
        if not sig:
            return False
        canonical = self._build_canonical_payload(payload)
        expected = hmac.new(self.public_hmac_secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)

    def verify_with_server(self, force: bool = False) -> dict:
        with self._lock:
            now_ts = time.time()
            if not force and (now_ts - self._last_remote_check) < self._remote_interval_sec:
                return self._evaluate_current_status_locked(now_ts)

            self._last_remote_check = now_ts

            if not self.license_key:
                self.state["valid"] = False
                self.state["base_active"] = False
                self.state["pro_active"] = False
                self.state["plan"] = "free"
                self.state["base_status"] = "no_key"
                self.state["status"] = "no_key"
                self.state["message"] = "Kein Lizenzschlüssel konfiguriert – Demo-Modus (max. 2 Depot / 2 Watchlist)."
                self._save_state_locked()
                return dict(self.state)

            if not self.server_url:
                return self._evaluate_offline_grace_locked(now_ts, "Kein Lizenzserver konfiguriert")

            endpoint = f"{self.server_url}/api/v1/license/verify"
            body = json.dumps({
                "license_key": self.license_key,
                "machine_id": self.get_machine_fingerprint(),
                "product": "stock_monitor_pro",
                "timestamp": int(now_ts),
            }).encode("utf-8")

            req = urllib.request.Request(
                endpoint,
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "X-License-Key": self.license_key,
                    "X-Machine-Id": self.get_machine_fingerprint(),
                },
                method="POST",
            )

            try:
                with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                    raw = resp.read().decode("utf-8")
                data = json.loads(raw)
                if not isinstance(data, dict):
                    return self._evaluate_offline_grace_locked(now_ts, "Ungültige Lizenzserver-Antwort")

                if not self._verify_payload_signature(data):
                    self.state["valid"] = False
                    self.state["base_active"] = False
                    self.state["pro_active"] = False
                    self.state["base_status"] = "invalid_signature"
                    self.state["status"] = "invalid_signature"
                    self.state["message"] = "Lizenzsignatur ungültig – bitte Lizenzschlüssel prüfen."
                    self._save_state_locked()
                    return dict(self.state)

                server_pro = bool(data.get("pro_active", data.get("valid", False)))
                server_base = bool(data.get("base_active", False))
                plan = str(data.get("plan") or ("pro" if server_pro else ("base" if server_base else "free"))).strip().lower()
                base_status = str(data.get("base_status") or ("active" if server_base else "inactive")).strip().lower()
                status = str(data.get("status") or ("active" if server_pro else "inactive")).strip().lower()
                expires_at = data.get("expires_at")
                msg = str(data.get("message") or "").strip()

                if data.get("ai_daily_limit") is not None:
                    try:
                        srv_lim = int(data["ai_daily_limit"])
                        if srv_lim > 0:
                            self.ai_daily_limit = srv_lim
                    except (ValueError, TypeError):
                        pass

                if server_pro and expires_at:
                    try:
                        exp_dt = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                        if exp_dt.tzinfo is None:
                            exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                        if datetime.now(timezone.utc) > exp_dt:
                            server_pro = False
                            status = "expired"
                            msg = f"Basis {'AKTIV' if server_base else 'INAKTIV'} · Abo abgelaufen am {exp_dt.strftime('%d.%m.%Y')}."
                    except Exception:
                        pass

                self.state["valid"] = server_pro
                self.state["pro_active"] = server_pro
                self.state["base_active"] = server_base
                self.state["plan"] = plan
                self.state["base_status"] = base_status
                self.state["status"] = status
                self.state["expires_at"] = expires_at
                self.state["message"] = msg or f"Basis {'AKTIV' if server_base else 'INAKTIV'} · Abo {'AKTIV' if server_pro else 'INAKTIV'}"
                self.state["signature"] = str(data.get("signature") or "")
                self.state["signature_alg"] = str(data.get("signature_alg") or "")
                self.state["ai_daily_limit"] = self.ai_daily_limit
                self.state["last_verified_ts"] = now_ts
                self.state["last_server_response_ts"] = now_ts
                self._save_state_locked()
                return dict(self.state)

            except urllib.error.HTTPError as he:
                if he.code in (401, 403, 410, 422):
                    self.state["valid"] = False
                    self.state["base_active"] = False
                    self.state["pro_active"] = False
                    self.state["plan"] = "free"
                    self.state["base_status"] = f"rejected_{he.code}"
                    self.state["status"] = f"rejected_{he.code}"
                    self.state["message"] = f"Lizenz vom Server abgelehnt (HTTP {he.code})."
                    self.state["last_verified_ts"] = now_ts
                    self._save_state_locked()
                    return dict(self.state)
                # 404 ist typischerweise ein Reverse-Proxy-/Routingfehler und
                # keine fachliche Lizenzablehnung.
                return self._evaluate_offline_grace_locked(now_ts, f"Lizenzserver HTTP {he.code}")
            except Exception as e:
                return self._evaluate_offline_grace_locked(now_ts, f"Lizenzserver nicht erreichbar ({e})")

    def _evaluate_offline_grace_locked(self, now_ts: float, reason: str) -> dict:
        last_ok = float(self.state.get("last_server_response_ts") or 0.0)
        was_pro = bool(self.state.get("pro_active", self.state.get("valid")))
        was_base = bool(self.state.get("base_active"))
        exp_raw = self.state.get("expires_at")
        if exp_raw:
            try:
                exp_dt = datetime.fromisoformat(str(exp_raw).replace("Z", "+00:00"))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                if datetime.now(timezone.utc) > exp_dt:
                    was_pro = False
                    self.state["status"] = "expired"
            except Exception:
                pass

        if (was_pro or was_base) and last_ok > 0 and (now_ts - last_ok) <= self.grace_seconds:
            rem_h = max(1, int((self.grace_seconds - (now_ts - last_ok)) // 3600))
            self.state["valid"] = was_pro
            self.state["pro_active"] = was_pro
            self.state["base_active"] = was_base
            if was_pro:
                self.state["status"] = "offline_grace"
            if was_base:
                self.state["base_status"] = "offline_grace"
            self.state["message"] = f"Offline-Kulanz aktiv ({rem_h}h verbleibend) – {reason}"
            self._save_state_locked()
            return dict(self.state)

        self.state["valid"] = False
        self.state["pro_active"] = False
        self.state["base_active"] = False
        self.state["base_status"] = "offline_expired"
        self.state["status"] = "offline_expired"
        self.state["message"] = f"Lizenzprüfung fehlgeschlagen ({reason}) – Demo-Modus aktiv."
        self._save_state_locked()
        return dict(self.state)

    def _evaluate_current_status_locked(self, now_ts: float) -> dict:
        if not self.license_key:
            self.state["valid"] = False
            self.state["base_active"] = False
            self.state["pro_active"] = False
            self.state["base_status"] = "no_key"
            self.state["status"] = "no_key"
            self.state["message"] = "Kein Lizenzschlüssel konfiguriert – Demo-Modus (max. 2 Depot / 2 Watchlist)."
            return dict(self.state)
        exp_raw = self.state.get("expires_at")
        if exp_raw and bool(self.state.get("pro_active")):
            try:
                exp_dt = datetime.fromisoformat(str(exp_raw).replace("Z", "+00:00"))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                if datetime.now(timezone.utc) > exp_dt:
                    self.state["valid"] = False
                    self.state["pro_active"] = False
                    self.state["status"] = "expired"
                    self.state["message"] = "Abo abgelaufen."
                    self._save_state_locked()
            except Exception:
                pass
        return dict(self.state)

    def has_active_base_license(self) -> bool:
        st = self.verify_with_server(force=False)
        return bool(st.get("base_active"))

    def has_active_subscription(self) -> bool:
        st = self.verify_with_server(force=False)
        return bool(st.get("pro_active", st.get("valid")))

    def can_use_notifications(self) -> tuple[bool, str]:
        if self.has_active_base_license():
            return True, "Basis-Lizenz aktiv"
        return False, "🔒 Push- & E-Mail-Benachrichtigungen erfordern eine aktive Basis-Lizenz."

    def can_use_csv_import(self) -> tuple[bool, str]:
        if self.has_active_base_license():
            return True, "Basis-Lizenz aktiv"
        return False, "🔒 Multi-Broker CSV-Import erfordert eine aktive Basis-Lizenz."

    def can_use_scanner(self) -> tuple[bool, str]:
        if self.has_active_subscription():
            return True, "Abo aktiv"
        return False, "🔒 Chancen-Scanner ist ein Abo-Feature."

    def get_ai_usage_today(self) -> tuple[int, int]:
        with self._lock:
            day = self._today_key()
            usage_map = self.state.setdefault("ai_usage_by_day", {})
            used = int(usage_map.get(day, 0) or 0)
            return used, self.ai_daily_limit

    def consume_ai_quota(self, units: int = 1, feature_name: str = "ai") -> tuple[bool, str]:
        units_n = max(1, int(units or 1))
        with self._lock:
            if not self.has_active_subscription():
                return False, "🔒 KI-Funktionen erfordern ein aktives Abo."

            if self.ai_blocked_until and time.time() < self.ai_blocked_until:
                return False, (f"Gemini-Kontingent bei Google erschöpft – erneuter Versuch ab "
                               f"{self.ai_blocked_until_local or 'später'} Uhr.")

            day = self._today_key()
            usage_map = self.state.setdefault("ai_usage_by_day", {})
            used = int(usage_map.get(day, 0) or 0)
            limit = self.ai_daily_limit

            if used + units_n > limit:
                msg = (
                    f"⏳ Tages-Fair-Use-Limit für KI-Funktionen erreicht ({used}/{limit} heute verbraucht). "
                    f"Morgen steht das Kontingent wieder voll zur Verfügung."
                )
                return False, msg

            usage_map[day] = used + units_n
            self.state["ai_daily_limit"] = limit
            self._save_state_locked()
            return True, f"KI-Kontingent OK ({used + units_n}/{limit} heute)"

    def sync_ai_usage_to_server(self, feature_name: str = "ai", units: int = 1):
        if not self.server_url or not self.license_key:
            return
        used, limit = self.get_ai_usage_today()
        payload = json.dumps({
            "license_key": self.license_key,
            "machine_id": self.get_machine_fingerprint(),
            "day": self._today_key(),
            "feature": feature_name,
            "units": units,
            "used_today": used,
            "daily_limit": limit,
        }).encode("utf-8")

        def _worker():
            try:
                req = urllib.request.Request(
                    f"{self.server_url}/api/v1/ai/usage",
                    data=payload,
                    headers={"Content-Type": "application/json", "X-License-Key": self.license_key},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=6):
                    pass
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def generate_ai_via_proxy(
        self,
        prompt: str,
        model: str | None = None,
        temperature: float = 0.2,
        json_mode: bool = False,
        enable_search: bool = False,
    ) -> dict:
        if not self.server_url or not self.license_key:
            raise RuntimeError("Lizenzserver oder Lizenzschlüssel für KI-Proxy nicht konfiguriert.")
        req_payload = {
            "license_key": self.license_key,
            "machine_id": self.get_machine_fingerprint(),
            "prompt": prompt,
            "temperature": temperature,
            "json_mode": bool(json_mode),
            "enable_search": bool(enable_search),
        }
        clean_model = str(model or "").strip()
        if clean_model:
            req_payload["model"] = clean_model
        body = json.dumps(req_payload).encode("utf-8")

        last_err = None
        for attempt in range(2):
            req = urllib.request.Request(
                f"{self.server_url}/api/v1/ai/generate",
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "X-License-Key": self.license_key,
                    "X-Machine-Id": self.get_machine_fingerprint(),
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=340) as resp:
                    raw = resp.read().decode("utf-8")
                data = json.loads(raw)
                if not isinstance(data, dict):
                    raise RuntimeError("Ungültige Proxy-Antwort vom Lizenzserver.")
                self._sync_usage_from_server(data)
                return data
            except urllib.error.HTTPError as he:
                last_err = he
                try:
                    err_body = json.loads(he.read().decode("utf-8") or "{}")
                except Exception:
                    err_body = {}
                if not isinstance(err_body, dict):
                    err_body = {}
                self._sync_usage_from_server(err_body)
                if he.code == 429:
                    if err_body.get("code") == "upstream_rate_limited":
                        retry_ts = time.time() + max(30, int(err_body.get("retry_after_sec") or 60))
                        retry_lbl = str(err_body.get("retry_at_local") or datetime.fromtimestamp(retry_ts).strftime("%d.%m. %H:%M"))
                        with self._lock:
                            self.ai_blocked_until = retry_ts
                            self.ai_blocked_until_local = retry_lbl
                        raise AiUpstreamLimited(
                            f"Gemini-Kontingent bei Google erschöpft – erneuter Versuch ab {retry_lbl} Uhr.",
                            retry_ts, retry_lbl,
                        ) from None
                    if err_body.get("code") == "daily_limit_reached":
                        with self._lock:
                            usage_map = self.state.setdefault("ai_usage_by_day", {})
                            usage_map[self._today_key()] = max(int(usage_map.get(self._today_key(), 0) or 0),
                                                               int(err_body.get("daily_limit") or self.ai_daily_limit))
                            self._save_state_locked()
                        raise AiLimitReached("KI-Tageslimit am Lizenzserver erreicht.") from None
                if he.code in (502, 503, 504) and attempt == 0:
                    time.sleep(2.0)
                    continue
                raise
            except Exception as e:
                last_err = e
                if attempt == 0:
                    time.sleep(2.0)
                    continue
                raise
        raise RuntimeError(str(last_err or "Unbekannter Proxy-Fehler"))

    def _sync_usage_from_server(self, data: dict):
        """Im Proxy-Betrieb ist der Serverzähler maßgeblich (fehlgeschlagene Aufrufe werden dort erstattet)."""
        try:
            srv_used = data.get("used_today")
            if srv_used is None:
                return
            with self._lock:
                usage_map = self.state.setdefault("ai_usage_by_day", {})
                usage_map[self._today_key()] = max(0, int(srv_used))
                self._save_state_locked()
        except Exception:
            pass

    def ai_block_status(self) -> tuple[bool, str]:
        if self.ai_blocked_until and time.time() < self.ai_blocked_until:
            return True, self.ai_blocked_until_local
        return False, ""

    def release_other_machines(self) -> dict:
        """Selbstbedienung: alle anderen Geräte dieser Lizenz abmelden (höchstens einmal je 7 Tage)."""
        if not self.server_url or not self.license_key:
            return {"ok": False, "message": "Kein Lizenzserver oder Lizenzschlüssel konfiguriert."}
        body = json.dumps({"license_key": self.license_key,
                           "machine_id": self.get_machine_fingerprint()}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.server_url}/api/v1/license/release-other-machines",
            data=body, headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as he:
            try:
                data = json.loads(he.read().decode("utf-8") or "{}")
            except Exception:
                data = {}
            if he.code == 429 and data.get("message"):
                return {"ok": False, "message": str(data["message"])}
            if he.code == 404:
                return {"ok": False, "message": "Lizenzschlüssel am Server nicht gefunden."}
            if he.code == 403:
                return {"ok": False, "message": "Lizenz gesperrt – Geräte können nicht abgemeldet werden."}
            return {"ok": False, "message": f"Lizenzserver HTTP {he.code}."}
        except Exception as e:
            return {"ok": False, "message": f"Lizenzserver nicht erreichbar ({e})."}
        if not isinstance(data, dict):
            return {"ok": False, "message": "Ungültige Antwort vom Lizenzserver."}
        self.verify_with_server(force=True)
        msg = str(data.get("message") or "Andere Geräte abgemeldet.")
        nxt = data.get("next_allowed_at")
        if nxt and int(data.get("released") or 0) > 0:
            try:
                nxt_dt = datetime.fromisoformat(str(nxt).replace("Z", "+00:00")).astimezone()
                msg += f" Nächste Abmeldung ab {nxt_dt.strftime('%d.%m.%Y')} möglich."
            except Exception:
                pass
        return {"ok": bool(data.get("ok", True)), "message": msg, "released": int(data.get("released") or 0)}

    def get_status_summary(self) -> dict:
        with self._lock:
            st = self._evaluate_current_status_locked(time.time())
            used, limit = self.get_ai_usage_today()
            base_ok = bool(st.get("base_active"))
            pro_ok = bool(st.get("pro_active", st.get("valid")))
            return {
                "base_license_active": base_ok,
                "subscription_active": pro_ok,
                "scanner_unlocked": pro_ok,
                "ai_unlocked": pro_ok,
                "notifications_unlocked": base_ok,
                "csv_import_unlocked": base_ok,
                "max_depot_positions": 0 if base_ok else 2,
                "max_watchlist_positions": 0 if base_ok else 2,
                "plan": st.get("plan", "free"),
                "base_license_status": st.get("base_status", "unlicensed"),
                "license_status": st.get("status", "unlicensed"),
                "license_message": st.get("message", ""),
                "license_expires_at": st.get("expires_at"),
                "ai_used_today": used,
                "ai_daily_limit": limit,
                "ai_remaining_today": max(0, limit - used),
                "machine_id": self.get_machine_fingerprint(),
            }
