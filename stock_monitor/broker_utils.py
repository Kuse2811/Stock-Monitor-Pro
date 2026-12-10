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


def stable_transaction_id(
    raw_tx_id: str,
    tx_date: str,
    ticker: str,
    tx_type: str,
    shares: float,
    price_eur: float,
    fee_eur: float,
    occurrence: int = 1,
) -> str:
    external_id = str(raw_tx_id or "").strip()
    if external_id:
        material = f"{external_id}|{ticker}|{tx_type}"
    else:
        base = f"{tx_date}|{ticker}|{tx_type}|{shares:.6f}|{price_eur:.4f}|{fee_eur:.2f}"
        material = f"{base}|{max(1, int(occurrence))}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:22]
