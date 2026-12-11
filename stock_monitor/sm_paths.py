"""Zentrale Pfade für StockMonitor Pro.

Dies ist die EINZIGE Stelle, an der Dateisystem-Pfade festgelegt werden.
run.sh, ha_runtime.py, stock_monitor.py und license_client.py lesen ihre
Pfade ausschließlich von hier.

Seit 0.2.6 nutzt das Add-on die Map-Option ``homeassistant_config``. Der
Home-Assistant-Konfigurationsordner liegt im Container dann unter
``/homeassistant`` (früher ``/config``). Die Erkennung unten funktioniert
mit beiden Varianten, damit ein Rückfall auf die alte Option nichts zerstört.
"""

import os


def _detect_config_dir() -> str:
    override = str(os.environ.get("STOCKMONITOR_CONFIG_DIR", "") or "").strip().rstrip("/")
    if override:
        return override
    # Der echte HA-Konfigurationsordner enthält immer configuration.yaml.
    for candidate in ("/homeassistant", "/config"):
        if os.path.isfile(os.path.join(candidate, "configuration.yaml")):
            return candidate
    return "/homeassistant"


CONFIG_DIR = _detect_config_dir()

SCRIPTS_DIR = os.path.join(CONFIG_DIR, "scripts")
WWW_DIR = os.path.join(CONFIG_DIR, "www")
PACKAGES_DIR = os.path.join(CONFIG_DIR, "packages")
IMPORT_DIR = os.path.join(SCRIPTS_DIR, "import")

LICENSE_CACHE_FILE = os.path.join(SCRIPTS_DIR, "stock_monitor_license.json")
WATCHLIST_FILE = os.path.join(SCRIPTS_DIR, "watchlist.json")
STATE_FILE = os.path.join(SCRIPTS_DIR, "stock_monitor_state.json")
SIGNALS_FILE = os.path.join(SCRIPTS_DIR, "signals_history.json")
TRADES_FILE = os.path.join(SCRIPTS_DIR, "trade_history.json")
SCANNER_FILE = os.path.join(SCRIPTS_DIR, "scanner_results.json")
SCANNER_POOL_FILE = os.path.join(SCRIPTS_DIR, "scanner_pool.json")

PACKAGE_FILE = os.path.join(PACKAGES_DIR, "stockmonitor_pro_entities.yaml")
DASHBOARD_YAML_COPY = os.path.join(CONFIG_DIR, "stock_monitor_dashboard_modern.yaml")

# Standardpfade für die konfigurierbaren Attribute der App.
DEFAULT_APP_PATHS = {
    "license_cache_file": LICENSE_CACHE_FILE,
    "watchlist_file": WATCHLIST_FILE,
    "state_file": STATE_FILE,
    "signals_file": SIGNALS_FILE,
    "trades_file": TRADES_FILE,
    "scanner_file": SCANNER_FILE,
    "scanner_pool_file": SCANNER_POOL_FILE,
    "import_dir": IMPORT_DIR,
    "www_dir": WWW_DIR,
}

_LEGACY_PREFIXES = ("/config/", "/homeassistant/")


def normalize(path: str) -> str:
    """Biegt alte absolute Pfade (/config/… oder /homeassistant/…) auf CONFIG_DIR um."""
    raw = str(path or "").strip()
    if not raw:
        return raw
    for prefix in _LEGACY_PREFIXES:
        if raw.startswith(prefix):
            return os.path.join(CONFIG_DIR, raw[len(prefix):])
        if raw == prefix.rstrip("/"):
            return CONFIG_DIR
    return raw


def in_scripts(filename: str) -> str:
    return os.path.join(SCRIPTS_DIR, filename)


if __name__ == "__main__":
    # Für run.sh: `python3 /app/sm_paths.py` gibt den Konfigurationsordner aus.
    print(CONFIG_DIR)
