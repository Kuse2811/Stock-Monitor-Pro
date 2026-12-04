class CsvUploadCard extends HTMLElement {
  set hass(hass) {
    this._hass = hass;
    if (!this._rendered) {
      this._render();
    }
  }

  setConfig(config) {
    this._config = config || {};
    if (!this._rendered) {
      this._render();
    }
  }

  _render() {
    this._rendered = true;
    const title = this._config.title || "CSV-Transaktionen importieren";
    this.innerHTML = `
      <ha-card header="${title}">
        <div style="padding: 16px; display: flex; flex-direction: column; gap: 10px;">
          <input type="file" accept=".csv,text/csv" style="font-size: 14px;" />
          <div class="csv-status" style="font-size: 13px; opacity: 0.85;">
            CSV-Datei auswählen, um sie direkt zu importieren.
          </div>
        </div>
      </ha-card>
    `;

    const input = this.querySelector('input[type="file"]');
    const statusEl = this.querySelector(".csv-status");

    input.addEventListener("change", (ev) => {
      const file = ev.target.files && ev.target.files[0];
      if (!file) return;

      const reader = new FileReader();
      reader.onload = () => {
        const csvContent = String(reader.result || "");
        if (!this._hass || typeof this._hass.callApi !== "function") {
          statusEl.textContent = "Home Assistant API nicht bereit.";
          return;
        }
        statusEl.textContent = `Lade ${file.name} hoch...`;
        this._hass
          .callApi("POST", "events/stock_monitor_csv_upload", {
            filename: file.name,
            csv_content: csvContent,
          })
          .then(() => {
            statusEl.textContent = `Gesendet: ${file.name} (${file.size} Bytes). Import läuft.`;
            input.value = "";
          })
          .catch((err) => {
            statusEl.textContent = `Upload-Fehler: ${err && err.message ? err.message : err}`;
          });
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