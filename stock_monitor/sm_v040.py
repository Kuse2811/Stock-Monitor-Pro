"""StockMonitor Pro 0.4.0: gemeinsam getestete, nebenwirkungsarme Handelsregeln."""
from __future__ import annotations

from datetime import date, datetime
import math
import re

STYLES = {
    "Defensiv": {"risk": 1.5, "score_a": 75, "score_b": 65, "crv_core": 2.2, "crv_swing": 1.6, "sell_1": .30, "prompt": "Kapitalerhalt, Liquidität und Risiken vorrangig bewerten.", "ai_rules": "BUY/ADD nur bei Confidence Hoch und intakter These. Bei Verwässerung über 10 % p. a., steigender Nettoverschuldung oder negativem Free Cashflow eher WATCH oder HOLD. Im Zweifel die vorsichtigere Einstufung wählen; Stopps nie ausweiten."},
    "Ausgewogen": {"risk": 2.0, "score_a": 70, "score_b": 60, "crv_core": 2.0, "crv_swing": 1.4, "sell_1": .25, "prompt": "Chancen und Risiken gleichgewichtig bewerten.", "ai_rules": "BUY/ADD ab Confidence Mittel, wenn Chance und Risiko mindestens ausgeglichen sind. Einzelne Schwächen wie Verwässerung oder negativer Free Cashflow gegen das Wachstum abwägen, nicht isoliert werten."},
    "Offensiv": {"risk": 2.5, "score_a": 65, "score_b": 55, "crv_core": 1.8, "crv_swing": 1.2, "sell_1": .20, "prompt": "Chancen stärker gewichten, harte Risiko- und Cashgrenzen beibehalten.", "ai_rules": "BUY/ADD ab Confidence Mittel, wenn Wachstum oder Momentum klar überwiegen. Verwässerung oder negativer Free Cashflow sind bei starkem Umsatzwachstum je Aktie allein kein Grund gegen einen Kauf. Stopp-, Positions- und Cash-Grenzen bleiben trotzdem hart."},
}

def normalize_investment_style(value: str) -> str:
    """Normalisiert ältere HA-Auswahlwerte mit Prozentzusatz auf Stilnamen."""
    raw = str(value or "").strip()
    if raw in STYLES:
        return raw
    for name in STYLES:
        old_risk = {"Defensiv": r"1[,.]5", "Ausgewogen": r"2(?:[,.]0)?", "Offensiv": r"2[,.]5"}[name]
        if re.fullmatch(rf"{re.escape(name)}\s*\(\s*{old_risk}\s*%\s*\)", raw, re.IGNORECASE):
            return name
    return "Ausgewogen"

def realized_tax_breakdown(history: dict, year: str, reasons: dict | None = None) -> dict:
    """Brutto-Gewinn/Verlust nur aus eindeutig kategorisierten FIFO-Verkäufen.

    Alte Transaktionen oder nur vorhandene Jahressummen erlauben keine
    zuverlässige Aufteilung in positive und negative Buchungen.
    """
    year = str(year)
    ledger = history or {}
    keys = {
        "Aktien": ("realized_stock_by_year",),
        "ETFs": ("realized_etf_by_year",),
        "Krypto": ("realized_crypto_taxable_by_year", "realized_crypto_taxfree_by_year"),
    }
    out = {}
    for label, sources in keys.items():
        net = round(sum(float((ledger.get(k) or {}).get(year) or 0) for k in sources), 2)
        out[label] = {"net": net, "gain": None, "loss": None}
        def sale_year(entry):
            raw = str(entry.get("date") or "")
            if len(raw) >= 4 and raw[:4].isdigit():
                return raw[:4]
            if len(raw) >= 10 and raw[6:10].isdigit():
                return raw[6:10]  # 16.12.2026
            return ""
        records = [dict(t) for t in (ledger.get("trades") or []) if isinstance(t, dict)
                   and t.get("type") == "SELL" and sale_year(t) == year]
        # Darstellungs-Backfill ist KEINE neue Transaktion. Nur als Ergänzung
        # eines unvollständigen Verkaufs einsetzen; Transaktions-IDs schützen
        # vor doppelter Zählung. Jahressummen bleiben die Referenz.
        by_id = {t.get('tx_id'): t for t in records if t.get('tx_id')}
        for extra in (ledger.get('display_sales_backfill') or []):
            if not isinstance(extra, dict) or sale_year(extra) != year or extra.get('type') != 'SELL':
                continue
            key = extra.get('tx_id')
            if not key:
                continue
            if key not in by_id:
                # Ältere Buchungen ohne Transaktions-ID über die Orderdaten finden.
                for cand in records:
                    if cand.get('tx_id') or cand.get('_matched'):
                        continue
                    try:
                        if (str(cand.get('date') or '')[:10] == str(extra.get('date') or '')[:10]
                                and str(cand.get('ticker') or '').upper() == str(extra.get('ticker') or '').upper()
                                and abs(float(cand.get('shares') or 0) - float(extra.get('shares') or -1)) < 1e-5):
                            cand['_matched'] = True
                            by_id[key] = cand
                            break
                    except (TypeError, ValueError):
                        continue
            if key in by_id:
                target = by_id[key]
                if not isinstance(target.get('realized_pnl_eur'), (int,float)):
                    target['realized_pnl_eur'] = extra.get('realized_pnl_eur')
                if target.get('asset_type_at_sale') not in ('stock','etf','crypto'):
                    target['asset_type_at_sale'] = extra.get('asset_type_at_sale')
            else:
                target = dict(extra)
                records.append(target)
                by_id[key] = target
        # Falls eine Buchung des Jahres noch keine eindeutige Kategorie hat,
        # werden keinerlei Gewinne oder Verluste hinzuerfunden.
        asset_type = {"Aktien": "stock", "ETFs": "etf", "Krypto": "crypto"}[label]
        def _blocks(t):
            # Ein offener Verkauf blockiert nur seine eigene Anlageklasse.
            kind = t.get("asset_type_at_sale")
            if kind not in ("stock", "etf", "crypto"):
                tk = str(t.get("ticker") or "").upper()
                is_crypto = tk.endswith(("-EUR", "-USD"))
                return (asset_type == "crypto") if is_crypto else (asset_type in ("stock", "etf"))
            return kind == asset_type
        open_rows = [t for t in records if (t.get("asset_type_at_sale") not in ("stock", "etf", "crypto") or
                     not isinstance(t.get("realized_pnl_eur"), (int, float))) and _blocks(t)]
        if open_rows:
            if reasons is not None:
                reasons[label] = (f"{len(open_rows)} Verkauf/Verkäufe {year} ohne Anlageklasse oder G&V, z. B. "
                                  + ", ".join(sorted({str(t.get('ticker') or '?') for t in open_rows})[:5]))
            continue
        own = [t for t in records if t.get("asset_type_at_sale") == asset_type]
        if not own:
            # Ohne Krypto-Verkäufe und ohne Krypto-Jahresnetto ist 0,00 belegt.
            # Bei Aktien/ETFs kann ein Netto 0 aus unbekannten Altverkäufen
            # bestehen; deshalb dort keine Aufteilung erfinden.
            if asset_type == 'crypto' and abs(net) < .005:
                out[label]['gain'] = 0.0
                out[label]['loss'] = 0.0
            continue
        if asset_type == "crypto":
            if any(not isinstance(t.get("realized_pnl_eur"), (int,float)) for t in own):
                continue
            # Für Gewinne/Verluste zählt der gesamte realisierte Betrag.
            # Die steuerliche Haltefrist bleibt ausschließlich im alten Ledger.
            realized = [float(t['realized_pnl_eur']) for t in own]
        else:
            realized = [float(t["realized_pnl_eur"]) for t in own]
        if abs(sum(realized) - net) > max(.02, .011 * len(own)):
            if reasons is not None:
                reasons[label] = (f"Summe der Einzelverkäufe {sum(realized):.2f} € weicht vom Jahresnetto "
                                  f"{net:.2f} € ab").replace(".", ",")
            continue
        out[label]["gain"] = round(sum(max(0., x) for x in realized), 2)
        out[label]["loss"] = round(sum(min(0., x) for x in realized), 2)
    return out

def style_config(style: str) -> dict:
    return STYLES.get(str(style), STYLES["Ausgewogen"])

def eur_decimals(value: float) -> int:
    v = abs(float(value))
    return 6 if 0 < v < .01 else (4 if 0 < v < 1 else 2)

def fmt_price(value: float) -> str:
    return f"{float(value):,.{eur_decimals(value)}f}".replace(",", "X").replace(".", ",").replace("X", ".") + " €"

def tranche_fraction(score: float, crv: float, rsi: float | None, cautious: bool, style: str) -> float:
    """Kontinuierliche Bewertung, 5%-Schritte und stilabhängige Grenzen."""
    r = 50 if rsi is None else max(0, min(100, float(rsi)))
    raw = .25 + .32 * max(0, min(1, (float(score) - 55) / 35)) + .23 * max(0, min(1, (float(crv) - 1) / 2.5))
    raw += .12 * (1 - abs(r - 45) / 55)
    raw += {"Defensiv": -.08, "Ausgewogen": 0, "Offensiv": .08}.get(style, 0)
    if cautious:
        raw -= .15
    low, high = {"Defensiv": (.25, .75), "Ausgewogen": (.25, 1.), "Offensiv": (.50, 1.)}.get(style, (.25, 1.))
    return max(low, min(high, round(raw * 20) / 20))

def quantity_for_fraction(max_qty: float, fraction: float, crypto: bool = False) -> float:
    val = max(0., float(max_qty) * max(0., min(1., fraction)))
    return round(val, 6) if crypto else float(math.floor(val))

def sell_one_fraction(style: str, score: float) -> float:
    """Risikoorientierte Variation ±5 Prozentpunkte um den Stil-Basiswert."""
    base = style_config(style)["sell_1"]
    adj = .05 if score < 60 else (-.05 if score >= 85 else 0.)
    return round(max(.10, min(.50, base + adj)), 2)

def normalize_symbol(raw: str) -> str:
    sym = str(raw or '').strip().upper().replace(' ', '')
    if re.fullmatch(r'(BTC|ETH|SOL|SUI|VET|DOT|ADA|XRP|DOGE|AVAX|LINK)', sym):
        return sym + '-EUR'
    return sym

def plausible_quote(symbol: str, price: float, quote_type: str = '') -> bool:
    if not re.fullmatch(r'[A-Z0-9^][A-Z0-9.\-^=]{0,19}', symbol):
        return False
    try:
        if not 0 < float(price) < 1e9 or not math.isfinite(float(price)):
            return False
    except (ValueError, TypeError):
        return False
    if symbol.endswith('-EUR') and quote_type and quote_type.upper() not in ('CRYPTOCURRENCY', 'CRYPTO'):
        return False
    return True

def rotate_pool(existing: dict, newcomers: dict, *, capacity: int = 10, replace: int = 5, today: date | None = None) -> dict:
    """Schont Neuzugänge zwei Kalendertage und rotiert höchstens fünf Alttitel pro Tag."""
    today = today or date.today()
    keep = dict(existing)
    eligible = []
    for sym, meta in keep.items():
        entered = str(meta.get('entered_at') or '')[:10]
        try:
            age = (today - date.fromisoformat(entered)).days if entered else 99
        except ValueError:
            age = 99
        if age >= 2:
            eligible.append((float(meta.get('last_score', 50)), sym))
    eligible.sort()
    for _, sym in eligible[:min(replace, len(newcomers))]:
        keep.pop(sym, None)
    for sym, meta in newcomers.items():
        if sym in keep:
            continue
        if len(keep) >= capacity:
            break
        keep[sym] = dict(meta, entered_at=today.isoformat())
    return dict(sorted(keep.items(), key=lambda x: -float(x[1].get('last_score', 50)))[:capacity])

def top_base(scores: dict[str, dict], limit: int = 20) -> dict:
    return dict(sorted(scores.items(), key=lambda x: (-float(x[1].get('last_score', 0)), x[0]))[:limit])

def estimate_tax_years(stock: dict, other: dict, crypto: dict, *, stock_carry=0., other_carry=0., paid: dict | None = None, allowance=1000., rate=.26375, crypto_limit=1000., crypto_rate=.35) -> tuple[dict, dict]:
    """Vereinfachte Jahresrechnung mit separaten Verlustvorträgen und bereits bezahlter Steuer."""
    paid = paid or {}
    years = sorted(set(stock) | set(other) | set(crypto) | set(paid))
    out = {}
    for year in years:
        a = float(stock.get(year, 0)) - stock_carry
        b = float(other.get(year, 0)) - other_carry
        stock_carry = max(0., -a)
        other_carry = max(0., -b)
        taxable = max(0., a) + max(0., b)
        cp = float(crypto.get(year, 0))
        gross = max(0., taxable - allowance) * rate + (max(0, cp) * crypto_rate if cp > crypto_limit else 0.)
        out[str(year)] = round(max(0, gross - float(paid.get(year, 0))), 2)
    return out, {"stock": round(stock_carry, 2), "other": round(other_carry, 2)}

def stock_market_closed(moment: datetime) -> bool:
    return moment.weekday() >= 5 or not (9 <= moment.hour < 23)
