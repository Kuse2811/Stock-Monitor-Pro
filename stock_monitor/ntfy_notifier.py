"""
StockMonitor Pro - Live-Push über ntfy.sh (inkl. Topic, Auth-Token, Priorität, Tags & Click-URL)
"""
import threading
import re
import urllib.error
import urllib.request
from urllib.parse import urlparse, quote


class NtfyNotifier:
    """Sendet Live-Push-Benachrichtigungen über ntfy.sh oder einen selbst gehosteten ntfy-Server."""

    def __init__(
        self,
        server_url: str = "https://ntfy.sh",
        topic: str = "",
        token: str = "",
        default_priority: str = "default",
        timeout_sec: int = 10,
        logger=None,
    ):
        raw_server = str(server_url or "https://ntfy.sh").strip().rstrip("/")
        parsed = urlparse(raw_server)
        self.server_url = raw_server if parsed.scheme in ("http", "https") and parsed.netloc else ""
        self.topic = self._clean_topic(topic)
        self.token = str(token or "").strip()
        self.default_priority = str(default_priority or "default").strip()
        self.timeout_sec = max(4, int(timeout_sec or 10))
        self._log = logger or (lambda msg, level="INFO": None)

    def is_configured(self, override_topic: str = "") -> bool:
        t = self._clean_topic(override_topic or self.topic)
        return bool(self.server_url and t)

    @staticmethod
    def _clean_topic(topic: str) -> str:
        # Keine Pfadsegmente, Steuerzeichen oder Query-Parameter zulassen.
        return re.sub(r"[^A-Za-z0-9_-]", "", str(topic or "").strip())[:120]

    def _category_style(self, category: str) -> tuple[str, list[str]]:
        cat = str(category or "general").strip().lower()
        if cat == "buy":
            return "high", ["chart_with_upwards_trend", "moneybag"]
        if cat == "sell":
            return "urgent", ["rotating_light", "warning"]
        if cat == "briefing":
            return "default", ["newspaper", "sunrise"]
        return self.default_priority, ["bell", "chart"]

    def send_push(
        self,
        title: str,
        message: str,
        category: str = "general",
        click_url: str | None = None,
        topic_override: str = "",
        async_send: bool = True,
    ):
        topic = self._clean_topic(topic_override or self.topic)
        if not self.server_url or not topic:
            return

        priority, tags = self._category_style(category)
        clean_title = " ".join(str(title or "StockMonitor").replace("\r", " ").replace("\n", " ").split())[:180]
        clean_body = str(message or "").replace("**", "").strip()
        if not clean_body:
            clean_body = clean_title

        url = f"{self.server_url}/{quote(topic, safe='')}"
        ascii_title = (
            clean_title.replace("·", "-")
            .replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
            .replace("Ä", "Ae").replace("Ö", "Oe").replace("Ü", "Ue")
            .replace("ß", "ss")
            .encode("ascii", errors="ignore")
            .decode("ascii")
            .strip()
        ) or "StockMonitor"

        headers = {
            "Content-Type": "text/plain; charset=utf-8",
            "Title": ascii_title,
            "Priority": priority,
            "Tags": ",".join(tags),
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if click_url and str(click_url).startswith(("http://", "https://")):
            clean_url = str(click_url).strip()
            if ".local" not in clean_url.lower():
                headers["Click"] = clean_url
                headers["Actions"] = f"view, Dashboard oeffnen, {clean_url}, clear=true"

        data_bytes = clean_body.encode("utf-8")

        def _post():
            try:
                req = urllib.request.Request(url, data=data_bytes, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                    _ = resp.status
            except urllib.error.HTTPError as he:
                err_body = ""
                try:
                    err_body = he.read().decode("utf-8", errors="replace").strip()
                except Exception:
                    pass
                self._log(f"ntfy.sh HTTP-Fehler ({topic}): {he.code} {err_body}", level="WARNING")
            except Exception as e:
                self._log(f"ntfy.sh Sende-Fehler ({topic}): {e}", level="WARNING")

        if async_send:
            threading.Thread(target=_post, daemon=True).start()
        else:
            _post()
