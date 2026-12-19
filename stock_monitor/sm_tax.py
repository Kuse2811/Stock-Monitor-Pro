"""Steuermodell 0.5.1 – vereinfachte, nachvollziehbare Schätzung, keine Steuerberatung.

Broker-Verlusttöpfe sind Snapshot-Stände, keine historischen Startbeträge. Der
Snapshot wird ausschließlich durch danach datierte Verkäufe fortgeschrieben.
Die Schätzung historischer Jahressteuern verwendet getrennte Jahresrechnungen.
"""
from __future__ import annotations
from datetime import datetime


def timestamp(value):
    raw = str(value or "").strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y"):
        try:
            dt = datetime.strptime(raw[:len(datetime.now().strftime(fmt))], fmt)
            return dt.replace(tzinfo=None) if dt.tzinfo else dt
        except (ValueError, TypeError):
            pass
    return datetime.min


def effective_capital_rate(church_pct=0):
    """Abgeltungsteuer incl. Soli und Kirchensteuer mit §32d EStG Ermäßigung."""
    k = max(0.0, float(church_pct)) / 100.0
    return (.25 * (1.055 + k)) / (1 + .25 * k)


def loss_pots_after_sale(stock_pot, other_pot, kind, pnl, exemption=.30):
    """Aktienverluste ausschließlich gegen Aktiengewinne; sonstige Verluste universell."""
    a, b = max(0., float(stock_pot)), max(0., float(other_pot))
    p = float(pnl) * (1. - exemption if kind == 'etf' else 1.)
    if kind == 'crypto':
        return a, b, 0.
    if p < 0:
        if kind == 'stock':
            a += -p
        else:
            b += -p
        return a, b, 0.
    if kind == 'stock':
        covered = min(a, p)
        a -= covered
        p -= covered
    covered_other = min(b, p)
    b -= covered_other
    return a, b, max(0., p - covered_other)


def annual_sales_tax(trades, stock_by_year, etf_by_year, crypto_by_year, *,
                     current_year, stock_pot, other_pot, snapshot_at,
                     allowance=1000., church_pct=0., exemption=.30,
                     correction=0., crypto_rate=.35, crypto_limit=1000.):
    """Steuerschätzung je Jahr mit getrenntem internem Rechenanteil.

    Für das laufende Jahr wird der Broker-Snapshot als Basis der Steuerschätzung
    verwendet; bei der Fortschreibung werden nur spätere Verkäufe einbezogen.
    Bei fehlenden Verkaufsdetails dienen Jahresnettos als Rückfall.
    """
    cur = str(current_year)
    records = [t for t in trades if t.get('type') == 'SELL' and
               t.get('asset_type_at_sale') in ('stock', 'etf', 'crypto') and
               isinstance(t.get('realized_pnl_eur'), (int, float))]
    records.sort(key=lambda t: timestamp(t.get('date')))
    snap = timestamp(snapshot_at)
    running_a, running_b = stock_pot, other_pot
    for t in records:
        if timestamp(t.get('date')) > snap:
            running_a, running_b, _ = loss_pots_after_sale(
                running_a, running_b, t['asset_type_at_sale'],
                t['realized_pnl_eur'], exemption)
    by_year = {}
    paid_by_year = {}
    crypto_tax_by_year = {}
    years = set(stock_by_year) | set(etf_by_year) | set(crypto_by_year) | {cur}
    rate = effective_capital_rate(church_pct)
    for year in sorted(years):
        year = str(year)
        rows = [t for t in records if str(t.get('date',''))[:4] == year]
        a = float(stock_pot) if year == cur else 0.
        b = float(other_pot) if year == cur else 0.
        exemption_left = max(0., float(allowance))
        taxable = 0.
        withheld = 0.
        correction_due = 0.
        sum_stock = sum(float(t['realized_pnl_eur']) for t in rows if t['asset_type_at_sale'] == 'stock')
        sum_etf = sum(float(t['realized_pnl_eur']) for t in rows if t['asset_type_at_sale'] == 'etf')
        # Jahresaggregat kann ältere Importdaten ohne einzelne Trades enthalten.
        if not rows or abs(sum_stock - float(stock_by_year.get(year, 0))) > .03 or abs(sum_etf - float(etf_by_year.get(year,0))) > .03:
            a, b, stock_taxable = loss_pots_after_sale(a,b,'stock',stock_by_year.get(year,0),exemption)
            a, b, etf_taxable = loss_pots_after_sale(a,b,'etf',etf_by_year.get(year,0),exemption)
            correction_taxable = 0.
            if year == cur and correction:
                a,b,correction_taxable = loss_pots_after_sale(a,b,'stock',correction,exemption)
            taxable = max(0.,stock_taxable + etf_taxable + correction_taxable)
            withheld = max(0., taxable - exemption_left)*rate
            # Ohne echte Verkaufsdetails kann der tatsächliche Einbehalt nicht
            # belegt werden; die Bruttoschätzung bleibt trotzdem sichtbar.
            correction_due = 0.
            if year == cur and correction > 0:
                # Korrektur ist kein Broker-Orderbeleg.
                correction_due = min(withheld, correction_taxable*rate)
                withheld = max(0.,withheld-correction_due)
        else:
            for t in rows:
                if t['asset_type_at_sale'] == 'crypto': continue
                a,b,taxable_sale = loss_pots_after_sale(a,b,t['asset_type_at_sale'],t['realized_pnl_eur'],exemption)
                taxable += taxable_sale
                used = min(exemption_left,taxable_sale)
                exemption_left -= used
                withheld += (taxable_sale-used)*rate
            if year == cur and correction:
                a,b,extra = loss_pots_after_sale(a,b,'stock',correction,exemption)
                taxable += extra
                used = min(exemption_left,extra)
                exemption_left -= used
                # Manuelle Korrektur ist kein aus CSV belegter Steuerabzug;
                # sie geht allein in die unverbindliche Gesamtschätzung ein.
                correction_due = (extra-used)*rate
        cp = float(crypto_by_year.get(year, 0) or 0)
        crypto_tax = max(0.,cp)*float(crypto_rate)*(1.+max(0.,float(church_pct))/100.) if cp > crypto_limit else 0.
        crypto_tax_by_year[year] = round(crypto_tax,2)
        by_year[year] = round(max(0.,withheld)+max(0.,correction_due)+crypto_tax,2)
        paid_by_year[year] = round(max(0.,withheld),2)
    return by_year, paid_by_year, crypto_tax_by_year, round(running_a,2), round(running_b,2)


def fee_for_ticker(ticker, watchlist, trades, default_fee=1.0):
    """Aktienformular (>0), letzte drei CSV-Gebühren dieser Aktie, HA-Standard.

    Null im Formular bedeutet automatisch (nicht gebührenfrei); nur
    importierte BUY/SELL-Orderdaten des betreffenden Tickers mit Gebühr > 0
    zählen. Depotüberträge (Gebühr 0) würden sonst den Mindestbetrag auf 0
    setzen und Kleinstpositionen unerkannt lassen.
    """
    cfg = (watchlist or {}).get(ticker, {})
    try:
        fixed = float(cfg.get('order_fee_eur') or 0)
    except (TypeError, ValueError):
        fixed = 0.0
    if fixed > 0:
        return fixed
    own = sorted((t for t in trades if t.get('ticker') == ticker and
                  t.get('type') in ('BUY','SELL') and t.get('fee') is not None and
                  isinstance(t.get('fee'), (int,float)) and float(t['fee']) > 0),
                 key=lambda t: timestamp(t.get('date')), reverse=True)[:3]
    if own:
        return round(sum(float(t['fee']) for t in own)/len(own),2)
    return max(0.,float(default_fee))
