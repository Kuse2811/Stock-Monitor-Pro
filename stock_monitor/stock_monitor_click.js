(() => {
  if (window.__stockClickHandlerBound) return;
  window.__stockClickHandlerBound = true;

  const toggleMap = {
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

  function extractHashKeyFromEvent(ev) {
    if (ev && typeof ev.composedPath === "function") {
      for (const el of ev.composedPath()) {
        if (!el) continue;
        if (el.tagName === "A" && typeof el.getAttribute === "function") {
          const href = (el.getAttribute("href") || "").trim();
          if (href.startsWith("#")) return href.slice(1).trim();
        }
        if (typeof el.getAttribute === "function") {
          const href = (el.getAttribute("href") || "").trim();
          if (href.startsWith("#")) return href.slice(1).trim();
        }
      }
    }
    if (ev && ev.target && typeof ev.target.closest === "function") {
      const a = ev.target.closest("a[href^='#']");
      if (a) return (a.getAttribute("href") || "").replace(/^#/, "").trim();
    }
    if (window.location.hash && window.location.hash.startsWith("#")) {
      return window.location.hash.slice(1).trim();
    }
    return "";
  }

  function clearHashIfMatches(key) {
    if (window.location.hash && window.location.hash.replace(/^#/, "").trim() === key) {
      try {
        history.replaceState(null, "", window.location.pathname + window.location.search);
      } catch (_) {}
    }
  }

  function runAction(rawKey, attempt = 0) {
    const key = String(rawKey || "").replace(/^#/, "").trim();
    if (!key) return false;

    const hass = getHass();
    if (!hass || typeof hass.callService !== "function") {
      if (attempt < 12) {
        setTimeout(() => runAction(key, attempt + 1), 100);
      }
      return false;
    }

    if (toggleMap[key]) {
      const cfg = toggleMap[key];
      hass.callService(cfg.domain, cfg.service, { entity_id: cfg.entity_id });
      clearHashIfMatches(key);
      return true;
    }

    if (key.startsWith("info-")) {
      const ticker = key.slice(5).trim();
      hass.callService("script", "stock_watchlist_info", { ticker });
      clearHashIfMatches(key);
      return true;
    }

    return false;
  }

  document.addEventListener("click", (ev) => {
    const key = extractHashKeyFromEvent(ev);
    if (!key) return;
    if (!toggleMap[key] && !key.startsWith("info-")) return;

    ev.preventDefault();
    runAction(key);
  }, true);

  window.addEventListener("hashchange", () => {
    const key = (window.location.hash || "").replace(/^#/, "").trim();
    if (toggleMap[key] || key.startsWith("info-")) {
      runAction(key);
    }
  });
})();
