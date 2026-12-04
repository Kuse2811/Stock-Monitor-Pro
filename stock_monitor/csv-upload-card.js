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
    if (!this.querySelector("ha-card")) {
      this._render();
    }
  }

  _render() {
    const title = this._config.title || "CSV-Transaktionen importieren";
    const existingInput = this.querySelector('input[type="file"]');
    const existingStatus = this.querySelector(".csv-status");

    if (!existingInput || !existingStatus) {
      this.innerHTML = `
        <ha-card>
          <div class="card-header"></div>
          <div style="padding: 16px; display: flex; flex-direction: column; gap: 10px;">
            <input type="file" accept=".csv,text/csv,*/*" style="font-size: 14px; max-width: 100%;" />
            <div class="csv-status" style="font-size: 13px; opacity: 0.85;">
              CSV-Datei auswählen, um sie direkt zu importieren.
            </div>
          </div>
        </ha-card>
      `;
      this._bindEvents();
    }

    const headerEl = this.querySelector(".card-header");
    if (headerEl) {
      headerEl.textContent = title;
    }
  }

  _bindEvents() {
    if (this._bound) return;
    const input = this.querySelector('input[type="file"]');
    const statusEl = this.querySelector(".csv-status");
    if (!input || !statusEl) return;

    this._bound = true;
    input.addEventListener("change", (ev) => {
      const file = ev.target.files && ev.target.files[0];
      if (!file) return;

      const reader = new FileReader();
      reader.onload = () => {
        const csvContent = String(reader.result || "");
        const payload = {
          filename: file.name,
          csv_content: csvContent,
        };

        statusEl.textContent = `Sende ${file.name}...`;

        if (this._hass && typeof this._hass.callWS === "function") {
          this._hass
            .callWS({
              type: "fire_event",
              event_type: "stock_monitor_csv_upload",
              event_data: payload,
            })
            .then(() => {
              statusEl.textContent = `Gesendet: ${file.name} (${file.size} Bytes). Import läuft.`;
              input.value = "";
            })
            .catch((err) => {
              statusEl.textContent = `Upload-Fehler: ${err && err.message ? err.message : err}`;
            });
          return;
        }

        if (this._hass && typeof this._hass.callApi === "function") {
          this._hass
            .callApi("POST", "events/stock_monitor_csv_upload", payload)
            .then(() => {
              statusEl.textContent = `Gesendet: ${file.name} (${file.size} Bytes). Import läuft.`;
              input.value = "";
            })
            .catch((err) => {
              statusEl.textContent = `Upload-Fehler: ${err && err.message ? err.message : err}`;
            });
          return;
        }

        statusEl.textContent = "Home Assistant Verbindung nicht bereit.";
      };

      reader.onerror = () => {
        statusEl.textContent = "Datei konnte nicht gelesen werden.";
      };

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
