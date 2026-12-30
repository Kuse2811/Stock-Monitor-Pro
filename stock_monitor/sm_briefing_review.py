"""Pure, testable safeguards for the StockMonitor morning AI portfolio comparison.

The model is an advisory selector: ticker membership, evidence, and trade permission
are independently checked by StockMonitor before display.
"""
import math
import re
from collections import Counter

QUALITIES = {"confirmed", "provisional", "insufficient"}
_NUM = re.compile(r"(?<![\w])([+-]?(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?))\s*(%|€|EUR\b|Stück\b|Coins\b)", re.I)


def number(value):
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


def shortlist(candidates, count=5, max_sector=2, max_crypto=1, preserve_critical=False):
    """Diversify without hiding hard stop/limit/concentration risks.

    Unknown sectors do not crowd each other out. When a strict cap would
    yield fewer than five names, fill with the best remaining names.
    """
    ranked = sorted(candidates, key=lambda c: (-c.get("rank", 0), c["ticker"]))
    chosen, sector_counts = [], Counter()
    crypto = 0

    def add(c):
        nonlocal crypto
        chosen.append(c)
        sector = c.get("sector") or "Sonstige"
        if sector not in ("Sonstige", "Unbekannt", "Unknown"):
            sector_counts[sector] += 1
        crypto += bool(c.get("crypto"))

    if preserve_critical:
        for c in ranked:
            if len(chosen) == count:
                break
            if c.get("critical") and (not c.get("crypto") or crypto < max_crypto):
                add(c)
    for c in ranked:
        if len(chosen) == count:
            break
        if c in chosen or (c.get("crypto") and crypto >= max_crypto):
            continue
        sector = c.get("sector") or "Sonstige"
        if sector_counts[sector] >= max_sector:
            continue
        add(c)
    for c in ranked:
        if len(chosen) == count:
            break
        if c not in chosen and (not c.get("crypto") or crypto < max_crypto):
            add(c)
    return chosen


def _parse_local_number(s):
    s = s.strip()
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    elif s.count('.') > 1 or re.fullmatch(r'[+-]?\d{1,3}\.\d{3}', s):
        s = s.replace('.', '')
    return number(s)


def supported_prose(text, evidence):
    """Remove unsupported quantified claims, never all numerals or the prose.

    Only ticker-specific numeric anchors delivered to Gemini are accepted.
    Comparing numeric values with a tolerance for displayed rounding avoids
    rejecting legitimate depot weights, stop distances and share counts.
    Unchecked model percent forecasts are never treated as factual evidence.
    """
    text = str(text or "")[:1200].replace('\r', ' ').strip()
    allow = {unit: [float(v) for v in evidence.get(unit, []) if number(v) is not None]
             for unit in ("%", "€", "Stück", "Coins")}

    def check(match):
        value = _parse_local_number(match.group(1))
        unit = match.group(2).lower()
        unit = {"eur": "€", "stück": "Stück", "coins": "Coins"}.get(unit, unit)
        if value is None:
            return "[nicht quantifiziert]"
        if any(abs(value - v) <= max(0.011, abs(v) * 0.005) for v in allow.get(unit, [])):
            return match.group(0)
        return "[nicht belegt]"

    return _NUM.sub(check, text)


def normalize_model_selection(data, risk_candidates, upside_candidates):
    """Fail closed when quality is insufficient, ticker is invented or omitted."""
    if not isinstance(data, dict):
        return {"risk": {"ticker": None, "quality": "insufficient"},
                "upside": {"ticker": None, "quality": "insufficient"}}
    result = {}
    for kind, accepted in (("risk", risk_candidates), ("upside", upside_candidates)):
        qual = str(data.get(f"{kind}_quality") or "insufficient").strip().lower()
        tk = str(data.get(f"{kind}_ticker") or "").strip().upper()
        if qual not in QUALITIES or qual == "insufficient" or tk not in accepted:
            qual, tk = "insufficient", None
        result[kind] = {"ticker": tk, "quality": qual,
                        "reason": str(data.get(f"{kind}_reason") or "")[:1200],
                        "comparison": str(data.get(f"{kind}_comparison") or "")[:1200],
                        "negative": str(data.get(f"{kind}_negative") or "")[:600],
                        "base": str(data.get(f"{kind}_base") or "")[:600],
                        "positive": str(data.get(f"{kind}_positive") or "")[:600]}
    return result
