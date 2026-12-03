(() => {
  if (window.__stockClickHandlerBound) return;
  window.__stockClickHandlerBound = true;

  const map = {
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

  document.addEventListener("click", (ev) => {
    const link = ev.target && ev.target.closest ? ev.target.closest("a[href^='#']") : null;
    if (!link) return;
    const key = (link.getAttribute("href") || "").replace(/^#/, "").trim();
    const cfg = map[key];
    if (!cfg) return;

    ev.preventDefault();
    const hass = getHass();
    if (hass && typeof hass.callService === "function") {
      hass.callService(cfg.domain, cfg.service, { entity_id: cfg.entity_id });
    }
  }, true);
})();