(() => {
  const VERSION = "4.1.1";
  if (window.__stockMonitorClickVersion === VERSION) return;
  if (typeof window.__stockMonitorClickCleanup === "function") {
    try { window.__stockMonitorClickCleanup(); } catch (_) { /* ignorieren */ }
  }
  window.__stockMonitorClickVersion = VERSION;
  window.__stockClickHandlerBound = true;

  let lastHandledAt = 0;
  let lastHandledKey = "";

  const toggleMap = {
    "briefing-CLOSE": ["turn_off", "input_boolean.stock_show_briefing"],
    "scanner-core-TOGGLE": ["toggle", "input_boolean.stock_show_scanner_core_rank"],
    "scanner-swing-TOGGLE": ["toggle", "input_boolean.stock_show_scanner_swing_rank"],
  };

  function deepFindHass(root, depth = 0) {
    if (!root || depth > 8) return null;
    if (root.hass && typeof root.hass.callService === "function") return root.hass;
    const shadow = root.shadowRoot;
    if (shadow) {
      for (const child of shadow.children || []) {
        const found = deepFindHass(child, depth + 1);
        if (found) return found;
      }
    }
    return null;
  }

  function getHass(ev) {
    const path = ev && typeof ev.composedPath === "function" ? ev.composedPath() : [];
    for (const node of path) {
      if (node && node.hass && typeof node.hass.callService === "function") return node.hass;
    }
    const ha = document.querySelector("home-assistant");
    if (ha && ha.hass) return ha.hass;
    const main = document.querySelector("home-assistant-main");
    if (main && main.hass) return main.hass;
    return deepFindHass(document.documentElement);
  }

  function isSupportedKey(key) {
    return Boolean(
      key && (
        toggleMap[key] ||
        key === "gemini-qa-CLOSE" ||
        key.startsWith("info-") ||
        key.startsWith("edit-") ||
        key.startsWith("remove-")
      )
    );
  }

  function extractKey(ev) {
    const path = typeof ev.composedPath === "function" ? ev.composedPath() : [];
    for (const el of path) {
      if (!el || typeof el.getAttribute !== "function") continue;
      const href = (el.getAttribute("href") || "").trim();
      const dataAction = (el.getAttribute("data-action") || "").trim();
      const dataKey = (el.getAttribute("data-key") || "").trim();
      for (const raw of [href.startsWith("#") ? href.slice(1) : "", dataAction, dataKey]) {
        const key = String(raw || "").trim();
        if (isSupportedKey(key)) return key;
      }
    }
    return "";
  }

  function clearHash(key) {
    if ((window.location.hash || "").replace(/^#/, "").trim() !== key) return;
    try {
      history.replaceState(null, "", window.location.pathname + window.location.search);
    } catch (_) {
      window.location.hash = "";
    }
  }

  async function dispatchAction(rawKey, ev, attempt = 0) {
    const key = String(rawKey || "").replace(/^#/, "").trim();
    if (!isSupportedKey(key)) return false;

    const now = Date.now();
    if (key === lastHandledKey && now - lastHandledAt < 450) {
      clearHash(key);
      return true;
    }

    const hass = getHass(ev);
    if (!hass || typeof hass.callService !== "function") {
      if (attempt < 20) setTimeout(() => dispatchAction(key, ev, attempt + 1), 100);
      return false;
    }

    lastHandledKey = key;
    lastHandledAt = now;
    try {
      if (toggleMap[key]) {
        const [service, entityId] = toggleMap[key];
        await hass.callService("input_boolean", service, { entity_id: entityId });
      } else {
        // Zeitstempel verhindert, dass zwei gleiche Klicks denselben Helper-
        // Zustand erzeugen. Der Backend-Fallback erkennt die Änderung spätestens
        // beim nächsten gebündelten REST-Abgleich.
        await hass.callService("input_text", "set_value", {
          entity_id: "input_text.stock_ui_action",
          value: `${key}|${Date.now()}`,
        });
      }
      clearHash(key);
      return true;
    } catch (err) {
      console.error(`[StockMonitor ${VERSION}] Aktion fehlgeschlagen:`, key, err);
      return false;
    }
  }

  function onInteract(ev) {
    const key = extractKey(ev);
    if (!key) return;
    if (typeof ev.preventDefault === "function") ev.preventDefault();
    if (typeof ev.stopPropagation === "function") ev.stopPropagation();
    dispatchAction(key, ev);
  }

  function onHashChange() {
    const key = (window.location.hash || "").replace(/^#/, "").trim();
    if (isSupportedKey(key)) dispatchAction(key, null);
  }

  document.addEventListener("click", onInteract, true);
  document.addEventListener("touchend", onInteract, { capture: true, passive: false });
  window.addEventListener("hashchange", onHashChange);
  window.__stockMonitorClickCleanup = () => {
    document.removeEventListener("click", onInteract, true);
    document.removeEventListener("touchend", onInteract, true);
    window.removeEventListener("hashchange", onHashChange);
  };
  console.info(`[StockMonitor] Klicksteuerung ${VERSION} geladen.`);
})();
