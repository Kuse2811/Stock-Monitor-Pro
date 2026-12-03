(() => {
  if (window.__stockClickHandlerBound) return;
  window.__stockClickHandlerBound = true;

  const map = {
    "briefing-CLOSE": {
      domain: "input_boolean",
      service: "turn_off",
      entity_id: "input_boolean.stock_show_briefing",
    },
    "scanner-core-TOGGLE": {
      domain: "input_boolean",
      service: "toggle",
      entity_id: "input_boolean.stock_show_scanner_core_rank",
    },
    "scanner-swing-TOGGLE": {
      domain: "input_boolean",
      service: "toggle",
      entity_id: "input_boolean.stock_show_scanner_swing_rank",
    },
  };

  function getHass() {
    const ha = document.querySelector("home-assistant");
    if (ha && ha.hass) return ha.hass;
    const main = document.querySelector("home-assistant-main");
    return main && main.hass ? main.hass : null;
  }

  function triggerAction(rawKey) {
    const key = String(rawKey || "").replace(/^#/, "").trim();
    const cfg = map[key];
    if (!cfg) return false;

    const hass = getHass();
    if (!hass || typeof hass.callService !== "function") return false;

    hass.callService(cfg.domain, cfg.service, { entity_id: cfg.entity_id });
    if (window.location.hash && window.location.hash.replace(/^#/, "") === key) {
      try {
        history.replaceState(null, "", window.location.pathname + window.location.search);
      } catch (_) {
        window.location.hash = "";
      }
    }
    return true;
  }

  function findHashLinkInPath(ev) {
    const path = typeof ev.composedPath === "function" ? ev.composedPath() : [];
    for (const el of path) {
      if (el && el.tagName === "A" && typeof el.getAttribute === "function") {
        const href = el.getAttribute("href") || "";
        if (href.startsWith("#")) return href;
      }
    }
    if (ev.target && typeof ev.target.closest === "function") {
      const a = ev.target.closest("a[href^='#']");
      if (a) return a.getAttribute("href") || "";
    }
    return "";
  }

  document.addEventListener("click", (ev) => {
    const href = findHashLinkInPath(ev);
    if (!href) return;
    const key = href.replace(/^#/, "").trim();
    if (!map[key]) return;

    ev.preventDefault();
    ev.stopPropagation();
    triggerAction(key);
  }, true);

  window.addEventListener("hashchange", () => {
    const key = (window.location.hash || "").replace(/^#/, "").trim();
    if (map[key]) {
      triggerAction(key);
    }
  });
})();
