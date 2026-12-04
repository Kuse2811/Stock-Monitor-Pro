(() => {
  if (window.__stockClickHandlerBound) return;
  window.__stockClickHandlerBound = true;

  let lastHandledAt = 0;
  let lastHandledKey = "";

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

  function isSupportedKey(key) {
    if (!key) return false;
    return (
      Boolean(toggleMap[key]) ||
      key.startsWith("info-") ||
      key.startsWith("edit-") ||
      key.startsWith("remove-")
    );
  }

  function extractKeyFromPath(ev) {
    const path = typeof ev.composedPath === "function" ? ev.composedPath() : [];
    for (const el of path) {
      if (!el || typeof el.getAttribute !== "function") continue;

      if (el.tagName === "A") {
        const href = (el.getAttribute("href") || "").trim();
        if (href.startsWith("#")) {
          const key = href.replace(/^#/, "").trim();
          if (isSupportedKey(key)) return key;
        }
      }

      const dataAction = (el.getAttribute("data-action") || "").trim();
      if (isSupportedKey(dataAction)) return dataAction;

      const dataKey = (el.getAttribute("data-key") || "").trim();
      if (isSupportedKey(dataKey)) return dataKey;
    }

    if (ev.target && typeof ev.target.closest === "function") {
      const a = ev.target.closest("a[href^='#']");
      if (a) {
        const key = (a.getAttribute("href") || "").replace(/^#/, "").trim();
        if (isSupportedKey(key)) return key;
      }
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

  function extractTicker(key, prefix) {
    return key.slice(prefix.length).trim();
  }

  function dispatchAction(rawKey, attempt = 0) {
    const key = String(rawKey || "").replace(/^#/, "").trim();
    if (!isSupportedKey(key)) return false;

    const now = Date.now();
    if (key === lastHandledKey && now - lastHandledAt < 350) {
      clearHashIfMatches(key);
      return true;
    }

    const hass = getHass();
    if (!hass || typeof hass.callService !== "function") {
      if (attempt < 15) {
        setTimeout(() => dispatchAction(key, attempt + 1), 100);
      }
      return false;
    }

    lastHandledKey = key;
    lastHandledAt = now;

    if (toggleMap[key]) {
      const cfg = toggleMap[key];
      hass.callService(cfg.domain, cfg.service, { entity_id: cfg.entity_id });
      clearHashIfMatches(key);
      return true;
    }

    if (key.startsWith("info-")) {
      hass.callService("input_text", "set_value", {
        entity_id: "input_text.stock_ui_action",
        value: key,
      });
      clearHashIfMatches(key);
      return true;
    }

    if (key.startsWith("edit-")) {
      const ticker = extractTicker(key, "edit-");
      if (hass.services && hass.services.script && hass.services.script.stock_watchlist_edit) {
        hass.callService("script", "stock_watchlist_edit", { ticker });
      }
      hass.callService("input_text", "set_value", {
        entity_id: "input_text.stock_ui_action",
        value: key,
      });
      clearHashIfMatches(key);
      return true;
    }

    if (key.startsWith("remove-")) {
      const ticker = extractTicker(key, "remove-");
      if (hass.services && hass.services.script && hass.services.script.stock_watchlist_remove) {
        hass.callService("script", "stock_watchlist_remove", { ticker });
      }
      hass.callService("input_text", "set_value", {
        entity_id: "input_text.stock_ui_action",
        value: key,
      });
      clearHashIfMatches(key);
      return true;
    }

    return false;
  }

  function onInteract(ev) {
    const key = extractKeyFromPath(ev);
    if (!isSupportedKey(key)) return;

    if (typeof ev.preventDefault === "function") {
      ev.preventDefault();
    }
    dispatchAction(key);
  }

  document.addEventListener("click", onInteract, true);
  document.addEventListener("touchend", onInteract, { capture: true, passive: false });

  window.addEventListener("hashchange", () => {
    const key = (window.location.hash || "").replace(/^#/, "").trim();
    if (isSupportedKey(key)) {
      dispatchAction(key);
    }
  });
})();
