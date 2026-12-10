class CsvUploadCard extends HTMLElement {
  constructor() {
    super();
    this._config = {};
    this._hass = null;
    this._bound = false;
  }

  setConfig(config) {
    this._config = config || {};
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _render() {
    const title = this._config.title || "CSV-Transaktionen importieren";
    if (!this.querySelector('input[type="file"]')) {
      this.innerHTML = `
        <ha-card>
          <div class="card-header"></div>
          <div style="padding:16px;display:flex;flex-direction:column;gap:10px">
            <input type="file" accept=".csv,text/csv" style="font-size:14px;max-width:100%" />
            <div class="csv-status" style="font-size:13px;opacity:.85">
              CSV-Datei auswählen, um sie direkt zu importieren.
            </div>
          </div>
        </ha-card>`;
      this._bindEvents();
    }

    const header = this.querySelector(".card-header");
    if (header) header.textContent = title;
    const input = this.querySelector('input[type="file"]');
    const status = this.querySelector(".csv-status");
    // Nur bei einem explizit bekannten Nicht-Admin sperren. Manche HA-Versionen
    // liefern die Benutzerrolle beim ersten Rendern noch nicht mit.
    const explicitlyNotAdmin = Boolean(this._hass && this._hass.user && this._hass.user.is_admin === false);
    if (input) input.disabled = explicitlyNotAdmin;
    if (status && explicitlyNotAdmin) {
      status.textContent = "CSV-Import ist nur für Home-Assistant-Administratoren verfügbar.";
    }
  }

  _setStatus(text) {
    const el = this.querySelector(".csv-status");
    if (el) el.textContent = text;
  }

  _splitUtf8(text, maxBytes = 18000) {
    const encoder = new TextEncoder();
    const chunks = [];
    let start = 0;
    while (start < text.length) {
      let low = start + 1;
      let high = Math.min(text.length, start + maxBytes);
      let best = low;
      while (low <= high) {
        const mid = Math.floor((low + high) / 2);
        if (encoder.encode(text.slice(start, mid)).length <= maxBytes) {
          best = mid;
          low = mid + 1;
        } else {
          high = mid - 1;
        }
      }
      chunks.push(text.slice(start, best));
      start = best;
    }
    return chunks.length ? chunks : [""];
  }

  async _fireEvent(payload) {
    if (!this._hass) throw new Error("Home Assistant Verbindung nicht bereit");
    if (typeof this._hass.callWS === "function") {
      return this._hass.callWS({
        type: "fire_event",
        event_type: "stock_monitor_csv_upload",
        event_data: payload,
      });
    }
    if (typeof this._hass.callApi === "function") {
      return this._hass.callApi("POST", "events/stock_monitor_csv_upload", payload);
    }
    throw new Error("Keine Home-Assistant-API verfügbar");
  }

  _bindEvents() {
    if (this._bound) return;
    const input = this.querySelector('input[type="file"]');
    if (!input) return;
    this._bound = true;

    input.addEventListener("change", (ev) => {
      const file = ev.target.files && ev.target.files[0];
      if (!file) return;
      if (file.size > 5 * 1024 * 1024) {
        this._setStatus("Datei zu groß: maximal 5 MiB.");
        input.value = "";
        return;
      }
      if (!file.name.toLowerCase().endsWith(".csv")) {
        this._setStatus("Ungültiger Dateityp: Bitte eine .csv-Datei auswählen.");
        input.value = "";
        return;
      }

      const reader = new FileReader();
      reader.onload = async () => {
        try {
          const csvContent = String(reader.result || "");
          const chunks = this._splitUtf8(csvContent);
          const randomPart = (globalThis.crypto && crypto.randomUUID)
            ? crypto.randomUUID()
            : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
          const uploadId = `csv-${randomPart}`;

          for (let index = 0; index < chunks.length; index += 1) {
            this._setStatus(`Übertrage ${file.name}: Teil ${index + 1}/${chunks.length} …`);
            await this._fireEvent({
              upload_id: uploadId,
              chunk_index: index,
              chunk_total: chunks.length,
              filename: file.name,
              csv_content: chunks[index],
            });
          }
          this._setStatus(`Übertragen: ${file.name} (${file.size} Bytes). Import läuft.`);
          input.value = "";
        } catch (err) {
          this._setStatus(`Upload-Fehler: ${err && err.message ? err.message : err}`);
        }
      };
      reader.onerror = () => this._setStatus("Datei konnte nicht gelesen werden.");
      reader.readAsText(file, "utf-8");
    });
  }

  getCardSize() {
    return 2;
  }
}

if (!customElements.get("csv-upload-card")) {
  customElements.define("csv-upload-card", CsvUploadCard);
}
