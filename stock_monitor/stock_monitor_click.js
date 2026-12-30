(() => {
  const STOCK_MONITOR_UI_VERSION = "0.8.4-local-feedback";
  if (window.__stockClickHandlerVersion === STOCK_MONITOR_UI_VERSION) return;
  window.__stockClickHandlerVersion = STOCK_MONITOR_UI_VERSION;

  let lastHandledAt = 0;
  let lastHandledKey = "";

  const toggleMap = {
    "briefing-CLOSE": {
      domain: "input_boolean",
      service: "turn_off",
      entity_id: "input_boolean.stock_show_briefing",
    },

  };

  function getHass() {
    for (const selector of ["home-assistant", "home-assistant-main", "ha-panel-lovelace", "hui-root"]) {
      const node = document.querySelector(selector);
      if (node && node.hass && typeof node.hass.callService === "function") return node.hass;
    }
    const root = document.querySelector("home-assistant");
    const main = root?.shadowRoot?.querySelector("home-assistant-main");
    if (main?.hass && typeof main.hass.callService === "function") return main.hass;
    return null;
  }

  // Feedback stays beside the clicked control, never in a global status card.
  const feedback = new Map();
  const jobSensors = {
    briefing: "sensor.stock_monitor_job_briefing",
    scanner: "sensor.stock_monitor_job_scanner",
    analysis: "sensor.stock_monitor_job_analysis",
  };
  function jobForKey(key) {
    return key === "refresh-BRIEFING" ? "briefing" :
      key === "refresh-SCANNER" ? "scanner" :
      (key.startsWith("refresh-GEMINI_REFRESH_") || key.startsWith("info-GEMINI_REFRESH_")) ? "analysis" : "";
  }
  function findPressAnchor(ev) {
    const path = ev && typeof ev.composedPath === "function" ? ev.composedPath() : [];
    return path.find(el => el?.tagName === "A" || el?.tagName === "BUTTON" ||
      el?.tagName === "HA-ICON-BUTTON") || ev?.target || null;
  }
  function findRenderedAction(task) {
    const hash = task === "briefing" ? "refresh-BRIEFING" :
      task === "scanner" ? "refresh-SCANNER" : "refresh-GEMINI_REFRESH_";
    const queue = [document], seen = new Set();
    while (queue.length) {
      const root = queue.shift();
      if (!root || seen.has(root) || !root.querySelectorAll) continue;
      seen.add(root);
      for (const a of root.querySelectorAll("a[href]")) {
        if (String(a.getAttribute("href") || "").includes(hash)) return a;
      }
      for (const child of root.querySelectorAll("*")) {
        if (child.shadowRoot) queue.push(child.shadowRoot);
      }
    }
    return null;
  }
  function beginFeedback(task, anchor) {
    if (!task || !anchor || !anchor.parentNode) return;
    const previous = feedback.get(task);
    if (previous) { clearInterval(previous.timer); previous.node.remove(); }
    const node = document.createElement("span");
    node.className = "stock-monitor-inline-feedback";
    node.setAttribute("role", "status");
    node.setAttribute("aria-live", "polite");
    Object.assign(node.style, {
      display: "inline-block", margin: "4px 8px", padding: "3px 8px",
      borderRadius: "7px", font: "12px/1.4 system-ui,sans-serif",
      background: "#243443", color: "#e2e8f0", verticalAlign: "middle",
    });
    node.textContent = "⏳ Aktion wird gestartet …";
    anchor.insertAdjacentElement("afterend", node);
    const hass = getHass();
    const initial = hass?.states?.[jobSensors[task]];
    const previousId = initial?.attributes?.request_id;
    const started = Date.now();
    let sawFreshState = false;
    const state = { node, timer: null };
    const finish = (text, isError = false) => {
      node.textContent = text;
      node.style.color = isError ? "#fecaca" : "#bbf7d0";
      node.style.background = isError ? "#4c1d1d" : "#163629";
      clearInterval(state.timer);
      setTimeout(() => { node.remove(); if (feedback.get(task) === state) feedback.delete(task); }, 4500);
    };
    state.finish = finish;
    state.timer = setInterval(() => {
      // HA often re-renders a markdown shadow-root while a job runs. Keep
      // the same feedback next to the *new* action link if it was replaced.
      if (!node.isConnected) {
        const replacement = findRenderedAction(task);
        if (replacement?.parentNode) replacement.insertAdjacentElement("afterend", node);
        // Do not discard a running status while HA re-renders the card. On
        // the next tick the new link may be present again.
      }
      const current = getHass()?.states?.[jobSensors[task]];
      const phase = current?.state;
      if (current?.attributes?.request_id && current.attributes.request_id !== previousId) sawFreshState = true;
      // A repeated press can attach to an already active scanner request.
      // Its ID intentionally stays stable across the entire scan.
      if (phase === "running" && (sawFreshState || initial?.state === "running")) {
        node.textContent = `⏳ ${current.attributes.message || "Aktion läuft …"}`;
      } else if ((sawFreshState || initial?.state === "running") && (phase === "done" || phase === "error")) {
        finish(`${phase === "done" ? "✅" : "⚠️"} ${current.attributes.message || (phase === "done" ? "Abgeschlossen" : "Fehlgeschlagen")}`, phase === "error");
      } else if (Date.now() - started > 120000) {
        // The scanner routinely needs > 7 minutes. Only a backend terminal
        // job status (done/error, including watchdog failure) may finish UI.
        node.textContent = "⏳ Warte auf Home-Assistant-Status …";
      }
    }, 350);
    feedback.set(task, state);
  }

  function isSupportedKey(key) {
    if (!key) return false;
    return (
      Boolean(toggleMap[key]) ||
      key === "gemini-qa-CLOSE" ||
      key === "steuern" ||
      key === "risiko" ||
      key === "scanner-core-CLOSE" ||
      key === "scanner-swing-CLOSE" ||
      key === "scanner-CLOSE" ||
      key === "refresh-BRIEFING" ||
      key === "refresh-SCANNER" ||
      key.startsWith("refresh-GEMINI_REFRESH_") ||
      key.startsWith("info-") ||
      key.startsWith("add-") ||
      key.startsWith("edit-") ||
      key.startsWith("remove-")
    );
  }

  function keyFromHref(href) {
    const raw = String(href || "").trim();
    if (!raw) return "";
    try {
      // Die HA-Markdown-Karte macht aus relativen Hash-Links häufig vollständige
      // URLs. Deshalb nicht nur href="#info-…", sondern immer den URL-Hash lesen.
      const url = new URL(raw, window.location.href);
      const key = decodeURIComponent(url.hash || "").replace(/^#/, "").trim();
      return isSupportedKey(key) ? key : "";
    } catch (_) {
      const key = raw.replace(/^.*#/, "").trim();
      return isSupportedKey(key) ? key : "";
    }
  }

  function extractKeyFromPath(ev) {
    const path = typeof ev.composedPath === "function" ? ev.composedPath() : [];
    for (const el of path) {
      if (!el || typeof el.getAttribute !== "function") continue;

      if (el.tagName === "A") {
        const href = (el.getAttribute("href") || "").trim();
        const key = keyFromHref(href);
        if (key) return key;
      }

      const dataAction = (el.getAttribute("data-action") || "").trim();
      if (isSupportedKey(dataAction)) return dataAction;

      const dataKey = (el.getAttribute("data-key") || "").trim();
      if (isSupportedKey(dataKey)) return dataKey;
    }

    if (ev.target && typeof ev.target.closest === "function") {
      const a = ev.target.closest("a[href]");
      if (a) {
        const key = keyFromHref(a.getAttribute("href"));
        if (isSupportedKey(key)) return key;
      }
    }

    return "";
  }

  function extractChartUrlFromPath(ev) {
    const path = typeof ev.composedPath === "function" ? ev.composedPath() : [];
    for (const el of path) {
      if (!el || el.tagName !== "A" || typeof el.getAttribute !== "function") continue;
      const href = (el.getAttribute("href") || "").trim();
      if (!href) continue;
      let url;
      try {
        url = new URL(href, window.location.href);
      } catch (_) {
        continue;
      }
      const containsChartImage = Boolean(
        typeof el.querySelector === "function" &&
        el.querySelector("img[alt*='Kurschart'], img[src*='stock_chart']")
      );
      if (containsChartImage || /\/local\/stock_chart(?:_|\.|\/)/i.test(url.pathname)) {
        return url.href;
      }
    }
    return "";
  }

  function openChartFullscreen(url) {
    let overlay = document.getElementById("stock-monitor-chart-fullscreen");
    if (!overlay) {
      overlay = document.createElement("div");
      overlay.id = "stock-monitor-chart-fullscreen";
      Object.assign(overlay.style, {
        position: "fixed",
        inset: "0",
        zIndex: "100000",
        display: "none",
        alignItems: "center",
        justifyContent: "center",
        padding: "18px",
        // Platz oben für den Schließen-Button (Handy: Statusleiste/Notch).
        paddingTop: "calc(env(safe-area-inset-top, 0px) + 84px)",
        background: "rgba(3, 7, 18, 0.94)",
        boxSizing: "border-box",
        cursor: "zoom-out",
        overflow: "hidden",
        touchAction: "none",
      });
      overlay.innerHTML = `
        <button type="button" aria-label="Chart-Vollbild schließen"
          style="position:absolute;top:calc(env(safe-area-inset-top, 0px) + 22px);right:calc(env(safe-area-inset-right, 0px) + 16px);z-index:2;width:48px;height:48px;display:flex;align-items:center;justify-content:center;border:0;border-radius:999px;padding:0;background:#fff;color:#111827;font-size:24px;line-height:1;cursor:pointer;box-shadow:0 2px 10px rgba(0,0,0,.5);touch-action:manipulation">✕</button>
        <img alt="Kurschart in Großansicht"
          draggable="false"
          style="display:block;max-width:100%;max-height:100%;object-fit:contain;cursor:zoom-in;box-shadow:0 12px 48px rgba(0,0,0,.45);border-radius:10px;transform-origin:0 0;will-change:transform;user-select:none;-webkit-user-drag:none;touch-action:none" />
        <div aria-hidden="true" style="position:absolute;left:50%;bottom:calc(env(safe-area-inset-bottom, 0px) + 12px);transform:translateX(-50%);color:#cbd5e1;font:12px/1.3 system-ui,sans-serif;opacity:.8;pointer-events:none;text-align:center">Zoomen: Mausrad bzw. zwei Finger · Doppelklick/-tipp: zurücksetzen</div>`;
      // ---- Zoom & Verschieben (0.6.0): Mausrad am PC, zwei Finger am Handy.
      const zimg = overlay.querySelector("img");
      const zs = { scale: 1, x: 0, y: 0, pointers: new Map(), startDist: 0, startScale: 1, startMid: null, startXY: null, moved: false, lastTap: 0 };
      const MAX_SCALE = 6;
      const applyZoom = () => {
        zimg.style.transform = `translate(${zs.x}px, ${zs.y}px) scale(${zs.scale})`;
        zimg.style.cursor = zs.scale > 1 ? "grab" : "zoom-in";
      };
      const resetZoom = () => { zs.scale = 1; zs.x = 0; zs.y = 0; applyZoom(); };
      // Zoom um einen Bildschirmpunkt (cx, cy) – der Punkt bleibt unter Finger/Maus.
      const zoomAt = (newScale, cx, cy) => {
        newScale = Math.max(1, Math.min(MAX_SCALE, newScale));
        const r = zimg.getBoundingClientRect();
        const baseLeft = r.left - zs.x, baseTop = r.top - zs.y;
        const px = (cx - baseLeft - zs.x) / zs.scale;
        const py = (cy - baseTop - zs.y) / zs.scale;
        zs.x = cx - baseLeft - px * newScale;
        zs.y = cy - baseTop - py * newScale;
        zs.scale = newScale;
        if (zs.scale <= 1.001) { zs.scale = 1; zs.x = 0; zs.y = 0; }
        applyZoom();
      };
      overlay._smResetZoom = resetZoom;
      overlay.addEventListener("wheel", (event) => {
        if (overlay.style.display === "none") return;
        event.preventDefault();
        const factor = Math.exp(-event.deltaY * 0.0015);
        zoomAt(zs.scale * factor, event.clientX, event.clientY);
      }, { passive: false });
      zimg.addEventListener("pointerdown", (event) => {
        zimg.setPointerCapture?.(event.pointerId);
        zs.pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
        zs.moved = false;
        if (zs.pointers.size === 2) {
          const [a, b] = [...zs.pointers.values()];
          zs.startDist = Math.hypot(a.x - b.x, a.y - b.y) || 1;
          zs.startScale = zs.scale;
        } else if (zs.pointers.size === 1) {
          zs.startMid = { x: event.clientX, y: event.clientY };
          zs.startXY = { x: zs.x, y: zs.y };
        }
      });
      zimg.addEventListener("pointermove", (event) => {
        if (!zs.pointers.has(event.pointerId)) return;
        zs.pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
        if (zs.pointers.size === 2) {
          const [a, b] = [...zs.pointers.values()];
          const dist = Math.hypot(a.x - b.x, a.y - b.y) || 1;
          zoomAt(zs.startScale * (dist / zs.startDist), (a.x + b.x) / 2, (a.y + b.y) / 2);
          zs.moved = true;
        } else if (zs.pointers.size === 1 && zs.scale > 1 && zs.startMid) {
          const dx = event.clientX - zs.startMid.x, dy = event.clientY - zs.startMid.y;
          if (Math.abs(dx) + Math.abs(dy) > 3) zs.moved = true;
          zs.x = zs.startXY.x + dx; zs.y = zs.startXY.y + dy;
          applyZoom();
        }
      });
      const endPointer = (event) => {
        zs.pointers.delete(event.pointerId);
        if (zs.pointers.size === 1) {
          const [p] = [...zs.pointers.values()];
          zs.startMid = { x: p.x, y: p.y }; zs.startXY = { x: zs.x, y: zs.y };
        }
        if (event.type === "pointerup" && !zs.moved && event.pointerType !== "mouse") {
          const now = Date.now();
          if (now - zs.lastTap < 320) { zs.scale > 1 ? resetZoom() : zoomAt(2.5, event.clientX, event.clientY); zs.lastTap = 0; }
          else zs.lastTap = now;
        }
      };
      zimg.addEventListener("pointerup", endPointer);
      zimg.addEventListener("pointercancel", endPointer);
      zimg.addEventListener("dblclick", (event) => {
        event.preventDefault();
        zs.scale > 1 ? resetZoom() : zoomAt(2.5, event.clientX, event.clientY);
      });
      zimg.addEventListener("click", (event) => event.stopPropagation());
      const close = () => {
        overlay.style.display = "none";
        resetZoom();
        document.documentElement.style.overflow = overlay.dataset.oldOverflow || "";
      };
      overlay.addEventListener("click", (event) => {
        if (event.target === overlay || event.target.closest?.("button")) close();
      });
      window.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && overlay.style.display !== "none") close();
      });
      document.body.appendChild(overlay);
    }
    const image = overlay.querySelector("img");
    if (typeof overlay._smResetZoom === "function") overlay._smResetZoom();
    image.src = url;
    const parsed = new URL(url, window.location.href);
    const parts = parsed.pathname.match(/stock_chart_(.+?)_(?:1_Tag|30_Tage|90_Tage|6_Monate|1_Jahr|3_Jahre)\.png$/);
    if (parts) {
      const ticker = parts[1].replace(/_/g, ".");
      const hass = getHass();
      if (hass && typeof hass.callService === "function") {
        hass.callService("input_text", "set_value", {entity_id:"input_text.stock_ui_action",value:`chart-FULL_${ticker}|${Date.now()}`});
        const fullPath = parsed.pathname.replace(/\.png$/, "_full.png");
        const pollFullChart = (attempt) => {
          if (overlay.style.display === "none" || attempt > 10) return;
          const hd = new Image();
          // HD-Bild hat dieselben Proportionen – Zoomzustand bleibt erhalten.
          hd.onload = () => { if (overlay.style.display !== "none") image.src = hd.src; };
          hd.onerror = () => setTimeout(() => pollFullChart(attempt + 1), 1200);
          hd.src = `${fullPath}?v=${Date.now()}`;
        };
        // Rendering von Yahoo/Matplotlib ist asynchron und kann mehrere Sekunden dauern.
        setTimeout(() => pollFullChart(0), 1200);
      }
    }
    overlay.dataset.oldOverflow = document.documentElement.style.overflow || "";
    document.documentElement.style.overflow = "hidden";
    overlay.style.display = "flex";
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

  function dashboardBasePath() {
    const parts = window.location.pathname.split("/").filter(Boolean);
    const knownViews = new Set(["cockpit", "mobil", "portfolio", "analyse", "briefing", "einstellungen"]);
    if (parts.length && knownViews.has(parts[parts.length - 1])) {
      parts.pop();
    }
    return `/${parts.join("/")}`.replace(/\/+/g, "/");
  }

  function navigateToView(view) {
    const target = `${dashboardBasePath()}/${String(view || "cockpit").replace(/^\/+/, "")}`.replace(/\/+/g, "/");
    if (window.location.pathname !== target) {
      history.pushState(null, "", target);
    }
    // Home Assistant reagiert auf dieses Ereignis wie bei seiner eigenen Navigation.
    window.dispatchEvent(new Event("location-changed"));
  }

  function scrollToInvestmentAnalysis() {
    const roots = [document];
    const seen = new Set();
    while (roots.length) {
      const root = roots.shift();
      if (!root || seen.has(root)) continue;
      seen.add(root);
      const candidates = root.querySelectorAll
        ? root.querySelectorAll("h1,h2,h3,h4,.title,[slot='heading'],ha-heading")
        : [];
      for (const el of candidates) {
        const text = String(el.textContent || "").replace(/\s+/g, " ").trim();
        if (text === "Investmentanalyse" || text.startsWith("Investmentanalyse ")) {
          const target = el.closest("ha-card") || el;
          target.scrollIntoView({ behavior: "smooth", block: "start" });
          return true;
        }
      }
      if (root.querySelectorAll) {
        for (const el of root.querySelectorAll("*")) {
          if (el.shadowRoot) roots.push(el.shadowRoot);
        }
      }
    }
    return false;
  }

  function scheduleInvestmentAnalysisScroll() {
    [120, 450, 900, 1600].forEach((delay) => {
      setTimeout(() => scrollToInvestmentAnalysis(), delay);
    });
  }

  // Alle <details> in Dokument und Shadow-DOMs (HA-Markdown) finden.
  function allDetails() {
    const out = [], roots = [document], seen = new Set();
    while (roots.length) {
      const root = roots.shift();
      if (!root || seen.has(root) || !root.querySelectorAll) continue;
      seen.add(root);
      for (const el of root.querySelectorAll('details')) out.push(el);
      for (const el of root.querySelectorAll('*')) if (el.shadowRoot) roots.push(el.shadowRoot);
    }
    return out;
  }

  // Öffnungszustand der Scanner-Ranglisten (Core/Swing) je Browser.
  // HA rendert Markdown in Shadow-DOMs neu; ein Observer am Dokument sieht
  // diese Änderungen nicht. Deshalb wird jede Shadow-Root mit einer
  // Rangliste direkt beobachtet und der Zustand SYNCHRON im Observer-Callback
  // (Microtask, vor dem nächsten Bildaufbau) wiederhergestellt – ohne
  // sichtbares Zu- und wieder Aufklappen.
  const scannerOpen = new Map();
  const observedRoots = new WeakSet();
  let scannerRestoring = false;
  function scannerKey(d) {
    const label = String(d.querySelector?.(':scope > summary')?.textContent || d.querySelector?.('summary')?.textContent || '');
    if (label.includes('Core-Rangliste')) return 'core';
    if (label.includes('Swing-Rangliste')) return 'swing';
    return '';
  }
  function restoreIn(root) {
    if (!root || !root.querySelectorAll) return false;
    let found = false;
    scannerRestoring = true;
    try {
      for (const d of root.querySelectorAll('details')) {
        const k = scannerKey(d);
        if (!k) continue;
        found = true;
        if (!scannerOpen.has(k)) { scannerOpen.set(k, Boolean(d.open)); continue; }
        const want = scannerOpen.get(k);
        if (d.open !== want) d.open = want;
      }
    } finally { scannerRestoring = false; }
    return found;
  }
  function observeRoot(root) {
    if (!root || observedRoots.has(root)) return;
    observedRoots.add(root);
    new MutationObserver(() => {
      if (scannerRestoring) return;
      // Inhalt direkt in dieser Root ersetzt -> sofort wiederherstellen.
      // Wurde ein Unterelement mit eigener Shadow-Root neu erzeugt, diese
      // (noch leere) Root ebenfalls beobachten.
      if (!restoreIn(root)) observeDescendantRoots(root);
    }).observe(root, { childList: true, subtree: true });
  }
  function observeDescendantRoots(start) {
    const roots = [start], seen = new Set();
    while (roots.length) {
      const root = roots.shift();
      if (!root || seen.has(root) || !root.querySelectorAll) continue;
      seen.add(root);
      if (root !== start) { observeRoot(root); restoreIn(root); }
      for (const el of root.querySelectorAll('*')) if (el.shadowRoot) roots.push(el.shadowRoot);
    }
  }
  // Alle Shadow-Roots durchsuchen, die eine Rangliste enthalten, und diese
  // samt ihrer übergeordneten Root beobachten (falls die Karte neu entsteht).
  function discoverScannerRoots() {
    const roots = [document], seen = new Set();
    let any = false;
    while (roots.length) {
      const root = roots.shift();
      if (!root || seen.has(root) || !root.querySelectorAll) continue;
      seen.add(root);
      if (restoreIn(root)) {
        any = true;
        observeRoot(root);
        const host = root.host;
        const parentRoot = host && host.getRootNode ? host.getRootNode() : null;
        if (parentRoot && parentRoot !== document) observeRoot(parentRoot);
      }
      for (const el of root.querySelectorAll('*')) if (el.shadowRoot) roots.push(el.shadowRoot);
    }
    return any;
  }
  function allDetailsScanner() {
    const out = [], roots = [document], seen = new Set();
    while (roots.length) {
      const root = roots.shift();
      if (!root || seen.has(root) || !root.querySelectorAll) continue;
      seen.add(root);
      for (const el of root.querySelectorAll('details')) if (scannerKey(el)) out.push(el);
      for (const el of root.querySelectorAll('*')) if (el.shadowRoot) roots.push(el.shadowRoot);
    }
    return out;
  }
  function keepScannerListsOpen() {
    // Vor einer Aktion den aktuellen sichtbaren Zustand festschreiben.
    for (const d of allDetailsScanner()) {
      const k = scannerKey(d);
      if (k) scannerOpen.set(k, Boolean(d.open));
    }
    discoverScannerRoots();
  }
  // Nur echte Benutzerinteraktion ändert den Sollzustand, nie ein Re-Render.
  // Das native 'toggle'-Event bubbelt nicht; der Klick auf <summary> schon.
  document.addEventListener('click', ev => {
    const path = typeof ev.composedPath === 'function' ? ev.composedPath() : [];
    const summary = path.find(el => el && el.tagName === 'SUMMARY');
    const d = summary && path[path.indexOf(summary) + 1];
    const det = d && d.tagName === 'DETAILS' ? d : summary?.parentElement;
    const k = det && det.tagName === 'DETAILS' && scannerKey(det);
    if (k) {
      scannerOpen.set(k, !det.open);
      const root = det.getRootNode ? det.getRootNode() : null;
      if (root) observeRoot(root);
    }
  }, true);
  // Neue/ausgetauschte Karten (View-Wechsel, Dashboard-Neuaufbau) finden.
  const docObserver = new MutationObserver(() => {
    if (docObserver._t) return;
    docObserver._t = setTimeout(() => { docObserver._t = 0; discoverScannerRoots(); }, 250);
  });
  docObserver.observe(document.documentElement, { childList: true, subtree: true });
  window.addEventListener('location-changed', () => setTimeout(discoverScannerRoots, 400));
  setTimeout(discoverScannerRoots, 800);
  // Sicherheitsnetz für tief verschachtelte Neuaufbauten.
  setInterval(() => {
    if (window.__stockClickHandlerVersion !== STOCK_MONITOR_UI_VERSION) return;
    if (scannerOpen.size) discoverScannerRoots();
  }, 3000);

  function closeScannerList(key, ev) {
    // Markdown steckt in HA oft in mehreren Shadow-DOMs; der angeklickte
    // Link enthält im composedPath sein eigenes <details>.
    const path = typeof ev?.composedPath === 'function' ? ev.composedPath() : [];
    let details = path.find(el => el && el.tagName === 'DETAILS');
    if (!details && ev?.target?.closest) details = ev.target.closest('details');
    const wanted = key === 'scanner-core-CLOSE' ? 'Core-Rangliste' :
                   key === 'scanner-swing-CLOSE' ? 'Swing-Rangliste' : '';
    if (!details) {
      const roots = [document], seen = new Set();
      while (roots.length && !details) {
        const root = roots.shift();
        if (!root || seen.has(root) || !root.querySelectorAll) continue;
        seen.add(root);
        for (const el of root.querySelectorAll('details')) {
          const label = String(el.querySelector?.('summary')?.textContent || '');
          if (label.includes(wanted || 'Rangliste')) { details = el; break; }
        }
        for (const el of root.querySelectorAll('*')) if (el.shadowRoot) roots.push(el.shadowRoot);
      }
    }
    if (details) {
      const k = scannerKey(details);
      if (k) scannerOpen.set(k, false);
      details.open = false;
      (details.querySelector?.('summary') || details).scrollIntoView?.({behavior:'smooth',block:'start'});
      return true;
    }
    // Ohne Details-Knoten keine neue Navigation auslösen, die den
    // Scanner-Scrollzustand verwirft.
    window.scrollTo?.({top:0,behavior:'smooth'});
    return false;
  }

  function scrollToPortfolioTaxCard() {
    // Nicht versehentlich auf die Cockpit-Steuerkarte springen. Alle drei
    // responsiven Portfolio-Layouts liegen in verschachtelten Shadow-DOMs.
    if (!window.location.pathname.endsWith("/portfolio")) return false;
    const roots = [document];
    const seen = new Set();
    while (roots.length) {
      const root = roots.shift();
      if (!root || seen.has(root)) continue;
      seen.add(root);
      if (!root.querySelectorAll) continue;
      const cards = root.querySelectorAll("ha-card, hui-markdown-card, ha-markdown");
      for (const card of cards) {
        if (!card.getClientRects().length ||
            (typeof card.getBoundingClientRect === "function" &&
             (card.getBoundingClientRect().width === 0 || card.getBoundingClientRect().height === 0))) continue;
        const text = String(card.textContent || "").replace(/\s+/g, " ");
        const content = card.shadowRoot?.textContent || "";
        const all = text + content;
        // Seit 0.5.3 kein „Aktuelles Jahr“ mehr; die Portfolio-Steuerkarte
        // erkennt man an der Tabelle je Anlageklasse.
        if (all.includes("Steuern") && (all.includes("je Anlageklasse") || all.includes("Aktuelles Jahr"))) {
          card.scrollIntoView({behavior: "smooth", block: "start", inline: "nearest"});
          return true;
        }
      }
      for (const heading of root.querySelectorAll("h1,h2,h3,h4,ha-heading")) {
        const label = String(heading.textContent || "").trim();
        if (/^(🧾\s*)?Steuern(\s+\d{4})?$/.test(label)) {
          const card = heading.closest("ha-card") || heading;
          if (card.getClientRects().length) {
            card.scrollIntoView({behavior: "smooth", block: "start", inline: "nearest"});
            return true;
          }
        }
      }
      for (const el of root.querySelectorAll("*")) {
        if (el.shadowRoot) roots.push(el.shadowRoot);
      }
    }
    return false;
  }

  function scrollToEditForm() {
    if (!window.location.pathname.endsWith('/portfolio')) return false;
    const roots = [document], seen = new Set();
    while (roots.length) {
      const root = roots.shift();
      if (!root || seen.has(root) || !root.querySelectorAll) continue;
      seen.add(root);
      for (const el of root.querySelectorAll('h1,h2,h3,h4,ha-heading,[slot="heading"],ha-card')) {
        const text = String(el.textContent || el.shadowRoot?.textContent || '').replace(/\s+/g, ' ').trim();
        if (!text.includes('Aktie hinzufügen / Position pflegen')) continue;
        const card = el.closest('ha-card') || el;
        const bounds = card.getBoundingClientRect?.();
        if (card.getClientRects?.().length && bounds && bounds.width > 0 && bounds.height > 0) {
          card.scrollIntoView({behavior:'smooth',block:'start'});
          return true;
        }
      }
      for (const el of root.querySelectorAll('*')) if (el.shadowRoot) roots.push(el.shadowRoot);
    }
    return false;
  }

  function scheduleEditFormScroll() {
    [150,400,800,1500,2600].forEach(delay => setTimeout(scrollToEditForm, delay));
  }

  function schedulePortfolioTaxScroll() {
    [250, 600, 1100, 1900, 3000].forEach(ms => {
      setTimeout(() => scrollToPortfolioTaxCard(), ms);
    });
  }

  function scrollToPortfolioRiskCard() {
    // Drei responsive Layouts enthalten dieselbe Überschrift. Nur die
    // tatsächlich sichtbare Karte im Portfolio ist das Navigationsziel.
    if (!window.location.pathname.endsWith("/portfolio")) return false;
    const roots = [document];
    const seen = new Set();
    const headingText = "Risiko, Klumpen & Depotgewichtung";
    while (roots.length) {
      const root = roots.shift();
      if (!root || seen.has(root)) continue;
      seen.add(root);
      if (!root.querySelectorAll) continue;
      for (const el of root.querySelectorAll("h1,h2,h3,h4,ha-heading,[slot='heading'],.title,ha-card")) {
        const label = String(el.textContent || "").replace(/\s+/g, " ").trim();
        const shadowLabel = String(el.shadowRoot?.textContent || "").replace(/\s+/g, " ").trim();
        if (label !== headingText && shadowLabel !== headingText) continue;
        const card = el.closest("ha-card") || el;
        if (!card.getClientRects().length ||
            (typeof card.getBoundingClientRect === "function" &&
             (card.getBoundingClientRect().width === 0 || card.getBoundingClientRect().height === 0))) continue;
        // Stabile Zielmarke wird an der gerenderten, sichtbaren Karte gesetzt;
        // ein Markdown-HTML-id würde von HA ggf. entfernt/sanitisiert.
        card.id = "stockmonitor-risiko-ziel";
        card.scrollIntoView({behavior: "smooth", block: "start", inline: "nearest"});
        return true;
      }
      for (const el of root.querySelectorAll("*")) {
        if (el.shadowRoot) roots.push(el.shadowRoot);
      }
    }
    return false;
  }

  function schedulePortfolioRiskScroll() {
    // View-Wechsel und verschachtelte Shadow-DOMs werden asynchron aufgebaut.
    const delays = [250, 600, 1100, 1900, 3000];
    function retry(index) {
      if (index >= delays.length) return;
      setTimeout(() => {
        if (!scrollToPortfolioRiskCard()) retry(index + 1);
      }, index === 0 ? delays[0] : delays[index] - delays[index - 1]);
    }
    retry(0);
  }

  function dispatchAction(rawKey, attempt = 0, anchor = null) {
    if (window.__stockClickHandlerVersion !== STOCK_MONITOR_UI_VERSION) return false;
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
        setTimeout(() => dispatchAction(key, attempt + 1, anchor), 100);
      } else if (jobForKey(key) && feedback.has(jobForKey(key))) {
        feedback.get(jobForKey(key)).finish("⚠️ Home Assistant nicht erreichbar.", true);
      }
      return false;
    }

    lastHandledKey = key;
    lastHandledAt = now;
    const task = jobForKey(key);
    if (task && anchor) beginFeedback(task, anchor);

    if (toggleMap[key]) {
      const cfg = toggleMap[key];
      hass.callService(cfg.domain, cfg.service, { entity_id: cfg.entity_id });
      clearHashIfMatches(key);
      return true;
    }

    if (key === "gemini-qa-CLOSE") {
      hass.callService("script", "stock_clear_gemini_qa");
      clearHashIfMatches(key);
      return true;
    }

    if (key === "info-CLOSE") {
      hass.callService("input_text", "set_value", {
        entity_id: "input_text.stock_ui_action",
        value: `info-CLOSE|${Date.now()}`,
      });
      clearHashIfMatches(key);
      return true;
    }

    if (key === "steuern") {
      clearHashIfMatches(key);
      navigateToView("portfolio");
      schedulePortfolioTaxScroll();
      return true;
    }
    if (key === "scanner-CLOSE" || key === 'scanner-core-CLOSE' || key === 'scanner-swing-CLOSE') {
      clearHashIfMatches(key);
      closeScannerList(key);
      return true;
    }
    if (key === "risiko") {
      clearHashIfMatches(key);
      navigateToView("portfolio");
      schedulePortfolioRiskScroll();
      return true;
    }
    if (key === "refresh-BRIEFING" || key === "refresh-SCANNER") {
      clearHashIfMatches(key);
      // Use existing native HA input buttons. Their timestamps are observed
      // by the runtime even when custom event/script forwarding is unavailable.
      // Use native HA scripts with explicit stock_monitor_* event forwarding.
      // The old input_button timestamp bridge can silently miss a second press.
      const name = key === "refresh-BRIEFING" ? "stock_send_briefing_now" : "stock_opportunity_scan";
      Promise.resolve().then(() => hass.callService("script", name)).catch(err => {
        const f = feedback.get(task);
        if (f) f.finish(`⚠️ Aktion nicht gestartet: ${String(err?.message || err).slice(0, 120)}`, true);
      });
      return true;
    }
    // Eine erneute KI-Bewertung darf weder die Ansicht wechseln noch
    // die Scrollposition des Nutzers auf dem Smartphone veraendern.
    if (key.startsWith("refresh-GEMINI_REFRESH_") || key.startsWith("info-GEMINI_REFRESH_")) {
      const ticker = key.replace(/^(refresh-|info-)/, "");
      clearHashIfMatches(key);
      Promise.resolve().then(() => hass.callService("input_text", "set_value", {
        entity_id: "input_text.stock_ui_action",
        value: `info-${ticker}|${Date.now()}`,
      })).catch(err => {
        const f = feedback.get(task);
        if (f) f.finish(`⚠️ KI-Neubewertung nicht gestartet: ${String(err?.message || err).slice(0, 110)}`, true);
      });
      return true;
    }

    if (key.startsWith("info-")) {
      const ticker = extractTicker(key, "info-");
      clearHashIfMatches(key);
      // Sofort navigieren; das Sensor-Update der Analyse folgt asynchron.
      navigateToView("analyse");
      const notice = document.getElementById("stock-monitor-loading") || document.createElement("div");
      notice.id = "stock-monitor-loading"; notice.textContent = "⏳ Analyse wird geladen …";
      Object.assign(notice.style, {position:"fixed",bottom:"16px",right:"16px",padding:"12px 18px",background:"#1e293b",color:"white",zIndex:100001,borderRadius:"8px"});
      document.body.appendChild(notice);
      setTimeout(() => notice.remove(), 3000);
      hass.callService("script", "stock_watchlist_info", { ticker });
      scheduleInvestmentAnalysisScroll();
      return true;
    }

    if (key.startsWith("add-")) {
      const ticker = extractTicker(key, "add-");
      keepScannerListsOpen();
      hass.callService("script", "stock_scanner_watchlist_add", { ticker });
      clearHashIfMatches(key);
      return true;
    }

    if (key.startsWith("edit-")) {
      const ticker = extractTicker(key, "edit-");
      if (hass.services && hass.services.script && hass.services.script.stock_watchlist_edit) {
        hass.callService("script", "stock_watchlist_edit", { ticker });
      }
      clearHashIfMatches(key);
      navigateToView('portfolio');
      scheduleEditFormScroll();
      return true;
    }

    if (key.startsWith("remove-")) {
      const ticker = extractTicker(key, "remove-");
      if (hass.services && hass.services.script && hass.services.script.stock_watchlist_remove) {
        hass.callService("script", "stock_watchlist_remove", { ticker });
      }
      clearHashIfMatches(key);
      return true;
    }

    return false;
  }

  function onInteract(ev) {
    if (window.__stockClickHandlerVersion !== STOCK_MONITOR_UI_VERSION) return;
    // Standard-HA input_button in Cockpit/Schnellsteuerung: native press
    // goes through HA unchanged. Only attach local feedback beside the row.
    const path = typeof ev.composedPath === "function" ? ev.composedPath() : [];
    for (const el of path) {
      const entity = el?.getAttribute?.("data-entity-id") || el?.config?.entity ||
        el?.entity?.entity_id || el?.hass?.entity_id || "";
      const task = entity === "input_button.stock_send_briefing_now" ? "briefing" :
        entity === "input_button.stock_opportunity_scan" ? "scanner" : "";
      if (task) {
        const clickable = path.find(x => x?.tagName === "HA-ICON-BUTTON" ||
          x?.tagName === "MWC-BUTTON" || x?.tagName === "BUTTON");
        if (clickable) beginFeedback(task, clickable);
        break;
      }
    }
    const chartUrl = extractChartUrlFromPath(ev);
    if (chartUrl) {
      if (typeof ev.preventDefault === "function") ev.preventDefault();
      if (typeof ev.stopPropagation === "function") ev.stopPropagation();
      openChartFullscreen(chartUrl);
      return;
    }

    const key = extractKeyFromPath(ev);
    if (!isSupportedKey(key)) return;

    if (key === 'scanner-CLOSE' || key === 'scanner-core-CLOSE' || key === 'scanner-swing-CLOSE') {
      ev.preventDefault?.();
      ev.stopPropagation?.();
      closeScannerList(key, ev);
      clearHashIfMatches(key);
      return;
    }

    if (typeof ev.preventDefault === "function") {
      ev.preventDefault();
    }
    if (key.startsWith("refresh-GEMINI_REFRESH_") || key.startsWith("info-GEMINI_REFRESH_")) {
      ev.stopPropagation?.();
    }
    dispatchAction(key, 0, findPressAnchor(ev));
  }

  document.addEventListener("click", onInteract, true);

  window.addEventListener("hashchange", () => {
    if (window.__stockClickHandlerVersion !== STOCK_MONITOR_UI_VERSION) return;
    const key = (window.location.hash || "").replace(/^#/, "").trim();
    if (isSupportedKey(key)) {
      dispatchAction(key);
    }
  });

  console.info(`StockMonitor Klicksteuerung ${STOCK_MONITOR_UI_VERSION} geladen`);
})();