"""Reine Hilfsfunktionen für Broker-CSV-Importe und stabile Transaktions-IDs."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import math


def parse_broker_float(raw_val, decimal_mark: str | None = None) -> float:
    if raw_val is None:
        return 0.0
    text = str(raw_val).strip().replace("€", "").replace("$", "").replace(" ", "")
    if not text or text.lower() in ("nan", "none", "null", "-"):
        return 0.0
    if decimal_mark == ",":
        text = text.replace(".", "").replace(",", ".")
    elif decimal_mark == ".":
        text = text.replace(",", "")
    elif "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        value = float(text)
        return 0.0 if math.isnan(value) or math.isinf(value) else value
    except ValueError:
        return 0.0


def parse_tx_datetime(raw_dt: str) -> datetime:
    text = str(raw_dt or "").strip()
    if not text:
        return datetime.min
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed
    except ValueError:
        pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
        "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%d.%m.%Y",
    ):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    return datetime.min


BROKER_COLUMNS = ("broker", "bank", "depot", "depotbank", "broker_name", "account", "konto", "account_id", "depotnummer")


def _slug(text: str) -> str:
    out = "".join(ch if ch.isalnum() else "-" for ch in str(text or "").strip().lower())
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-")[:40]


def broker_header_signature(fieldnames) -> str:
    """Stabile Kennung des Exportformats (Spaltenköpfe, sortiert, ohne Groß/Klein)."""
    cols = sorted({str(c or "").strip().lower() for c in (fieldnames or []) if str(c or "").strip()})
    if not cols:
        return ""
    return "fmt-" + hashlib.sha256("|".join(cols).encode("utf-8")).hexdigest()[:10]


def broker_namespace(norm_row: dict | None, header_sig: str) -> str:
    """Brokerkennung für den Duplikatschlüssel.

    1. Explizite Spalte (Broker/Bank/Depot/Konto) – auch für kombinierte Exporte.
    2. Sonst die Signatur des Exportformats: Exporte desselben Brokers teilen
       dieselben Spaltenköpfe, verschiedene Broker praktisch nie.
    """
    row = norm_row or {}
    for col in BROKER_COLUMNS:
        val = _slug(row.get(col, ""))
        if val:
            return f"col-{val}"
    return header_sig or ""


def stable_transaction_id(
    raw_tx_id: str,
    tx_date: str,
    ticker: str,
    tx_type: str,
    shares: float,
    price_eur: float,
    fee_eur: float,
    occurrence: int = 1,
    broker: str = "",
) -> str:
    """Stabile Transaktions-ID.

    Ohne ``broker`` entspricht die ID exakt dem Schema bis 0.5.2 (Altbestand).
    Mit ``broker`` wird die ID je Broker getrennt, damit gleiche Orderdaten
    oder gleiche Order-Nummern verschiedener Broker nicht als Duplikat gelten.
    """
    external_id = str(raw_tx_id or "").strip()
    if external_id:
        material = f"{external_id}|{ticker}|{tx_type}"
    else:
        base = f"{tx_date}|{ticker}|{tx_type}|{shares:.6f}|{price_eur:.4f}|{fee_eur:.2f}"
        material = f"{base}|{max(1, int(occurrence))}"
    ns = str(broker or "").strip()
    if ns:
        material = f"{ns}|{material}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:22]
