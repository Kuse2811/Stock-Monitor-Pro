(() => {
  if (window.__stockClickHandlerBound) return;
  window.__stockClickHandlerBound = true;

  const toggleMap = {
    "briefing-CLOSE": { domain: "input_boolean", service: "turn_off", entity_id: "input_boolean.stock_show_briefing" },
    "scanner-core-TOGGLE": { domain: "input_boolean", service: "toggle", entity_id: "input_boolean.stock_show_scanner_core_rank" },
    "scanner-swing-TOGGLE": { domain: "input_boolean", service: "toggle", entity_id: "input_boolean.stock_show_scanner_swing_rank" }
  };

  function getHass() {
    const ha = document.querySelector("home-assistant");
    if (ha && ha.hass) return ha.hass;
    const main = document.querySelector("home-assistant-main");
    return main && main.hass ? main.hass : null;
  }

  function findHashLinkInPath(ev) {
    const path = typeof ev.composedPath === "function" ? ev.composedPath() : [];
    for (const el of path) {
      if (el && el.tagName === "A" && typeof el.getAttribute === "function") {
        const href = (el.getAttribute("href") || "").trim();
        if (href.startsWith("#")) return href;
      }
    }
    if (ev.target && typeof ev.target.closest === "function") {
      const a = ev.target.closest("a[href^='#']");
      if (a) return (a.getAttribute("href") || "").trim();
    }
    return "";
  }

  function clearHashIfMatches(key) {
    if (window.location.hash && window.location.hash.replace(/^#/, "").trim() === key) {
      try {
        history.replaceState(null, "", window.location.pathname + window.location.search);
      } catch (_) {
        window.location.hash = "";
      }
    }
  }

  function dispatchAction(rawKey, attempt = 0) {
    const key = String(rawKey || "").replace(/^#/, "").trim();
    if (!key) return false;

    const hass = getHass();
    if (!hass || typeof hass.callService !== "function") {
      if (attempt < 10) {
        setTimeout(() => dispatchAction(key, attempt + 1), 100);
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
      if (hass.connection && typeof hass.connection.sendMessagePromise === "function") {
        hass.connection.sendMessagePromise({
          type: "fire_event",
          event_type: "stock_monitor_info",
          event_data: { ticker }
        }).catch(() => {});
      }
      hass.callService("input_text", "set_value", {
        entity_id: "input_text.stock_ui_action",
        value: key
      });
      clearHashIfMatches(key);
      return true;
    }

    return false;
  }

  function onInteract(ev) {
    const href = findHashLinkInPath(ev);
    if (!href) return;
    const key = href.replace(/^#/, "").trim();
    if (!toggleMap[key] && !key.startsWith("info-")) return;

    ev.preventDefault();
    dispatchAction(key);
  }

  document.addEventListener("touchend", onInteract, { passive: false, capture: true });
  document.addEventListener("click", onInteract, true);
})();
