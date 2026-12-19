"""Einmalige, ausschließlich darstellende FIFO-Rekonstruktion aus Bestandsbuchungen/CSV.

Weder Transaktionen noch Jahresnettos, Steuer oder Verlusttopf werden hier geändert.
Nicht belegbare Verkäufe bleiben unaufgeteilt. Die Zuordnung ist absichtlich streng.
"""
from __future__ import annotations

import csv
import glob
import os
from collections import defaultdict, deque
from sm_tax import timestamp
from broker_utils import parse_broker_float, stable_transaction_id, broker_header_signature, broker_namespace


def _kind(raw):
    value = str(raw or '').strip().lower()
    return value if value in ('stock', 'etf', 'crypto') else None


def _csv_candidates(import_dir, isin_cache=None):
    # isin_cache: Zuordnung ISIN -> Ticker (feste Liste + Import-Cache), damit
    # die CSV-Zeilen dieselben Ticker tragen wie die gespeicherten Buchungen.
    """Historische Exporte lesen, die der normale Import bereits archiviert hat."""
    seen_files, unique_rows = set(), {}
    isin_cache = isin_cache or {}
    paths = glob.glob(os.path.join(import_dir, 'processed', '*.csv')) + glob.glob(os.path.join(import_dir, '*.csv'))
    for path in sorted(paths):
        try:
            data = open(path, 'rb').read()
            import hashlib
            digest = hashlib.sha256(data).hexdigest()
            if digest in seen_files:
                continue
            seen_files.add(digest)
            text = data.decode('utf-8-sig', errors='replace')
            delim = ';' if text[:2048].count(';') > text[:2048].count(',') else ','
            repeated = defaultdict(int)
            reader = csv.DictReader(text.splitlines(), delimiter=delim)
            header_sig = broker_header_signature(reader.fieldnames)
            for row in reader:
                r = {str(k).strip().lower(): str(v or '').strip() for k,v in row.items() if k}
                if r.get('category', 'TRADING').upper() not in ('TRADING','TRADE','ORDER'):
                    continue
                typ = (r.get('type') or r.get('typ') or r.get('side') or r.get('action') or r.get('transaktion') or '').upper()
                side = 'BUY' if any(x in typ for x in ('BUY','KAUF','SPARPLAN','LONG')) else ('SELL' if any(x in typ for x in ('SELL','VERKAUF','CLOSE')) else '')
                raw_symbol = (r.get('ticker') or r.get('symbol') or r.get('isin') or r.get('wkn') or '').upper()
                resolved = isin_cache.get(raw_symbol)
                ticker = str(resolved.get('ticker') if isinstance(resolved, dict) else (resolved or raw_symbol)).upper()
                date = r.get('date') or r.get('datum') or r.get('datetime') or r.get('open date') or ''
                qty = abs(parse_broker_float(r.get('shares') or r.get('stück') or r.get('stueck') or r.get('units') or r.get('anzahl') or r.get('quantity'), ',' if delim == ';' else '.'))
                price = abs(parse_broker_float(r.get('price') or r.get('kurs') or r.get('open rate') or r.get('rate') or r.get('execution price'), ',' if delim == ';' else '.'))
                fee = abs(parse_broker_float(r.get('fee') or r.get('gebühr') or r.get('gebuehr') or r.get('commission') or r.get('spread'), ',' if delim == ';' else '.'))
                if not side or not ticker or not date or qty <= 0 or price <= 0:
                    continue
                # Brokerexporte führen Verkaufsmengen und Gebühren teils negativ (z. B. -113 / -1,00).
                # Kein historischer FX-Kurs aus dem aktuellen Tageskurs erfinden.
                if (r.get('currency') or r.get('währung') or 'EUR').upper() != 'EUR':
                    continue
                external = r.get('transaction_id') or r.get('position id') or r.get('order_id') or ''
                broker = broker_namespace(r, header_sig)
                if external:
                    occ = 1
                else:
                    sig = f'{broker}|{date}|{ticker}|{side}|{qty:.6f}|{price:.4f}|{fee:.2f}'
                    repeated[sig] += 1
                    occ = repeated[sig]
                tx_id = stable_transaction_id(external, date, ticker, side, qty, price, fee, occ, broker=broker)
                legacy_id = stable_transaction_id(external, date, ticker, side, qty, price, fee, occ)
                asset = (r.get('asset_class') or '').upper()
                kind = 'etf' if asset in ('ETF','FUND','ETP') else ('crypto' if ticker.endswith(('-EUR','-USD')) and ticker.split('-')[0] in ('BTC','ETH','SOL','SUI','VET','DOT','ADA','XRP','DOGE','AVAX','LINK') else 'stock')
                item = {'date':date, 'ticker':ticker, 'type':side, 'shares':qty, 'price':price, 'fee':fee, 'tx_id':tx_id, 'legacy_tx_id':legacy_id, 'broker':broker, 'asset_type_at_sale':kind}
                unique_rows.setdefault(tx_id, item)
        except (OSError, UnicodeError, csv.Error):
            continue
    return list(unique_rows.values())


def _day(value):
    ts = timestamp(value)
    return ts.date() if ts.year > 1 else str(value or '')[:10]


def _pnl_of(t):
    for key in ('realized_pnl_eur', 'realized_pnl', 'pnl_eur'):
        if isinstance(t.get(key), (int, float)):
            return float(t[key])
    return None


def _same_order(candidate, row, with_ticker=True):
    try:
        return (str(candidate.get('type') or '').upper() == row['type'] and
                (not with_ticker or str(candidate.get('ticker') or '').upper() == row['ticker']) and
                _day(candidate.get('date')) == _day(row['date']) and
                abs(float(candidate.get('shares') or 0) - row['shares']) < 1e-5 and
                abs(float(candidate.get('price') or 0) - row['price']) < 1e-3 and
                abs(float(candidate.get('fee') or 0) - row['fee']) < .006)
    except (TypeError, ValueError):
        return False


def rebuild_display_sales(history, import_dir, isin_map=None):
    """Gibt rekonstruierte Verkaufswerte für die Anzeige zurück, ohne Historie anzufassen.

    Ausschließlich vorhandene SELL-Buchungen dürfen ergänzt werden. Fehlende
    Kaufbelege, nicht eindeutige Zuordnung oder unvollständige FIFO-Kette führen
    zu keiner Schätzung. Bestehende detaillierte SELL-Werte haben Vorrang.
    """
    recorded = [dict(t) for t in (history.get('trades') or []) if isinstance(t, dict)]
    # Welche Verkäufe waren bereits vollständig (Anlageklasse + G&V)?
    complete = {id(t) for t in recorded if t.get('type') == 'SELL'
                and _kind(t.get('asset_type_at_sale')) and _pnl_of(t) is not None}
    saved_by_id = {}
    for t in recorded:
        for key in ('tx_id', 'tx_id_v2'):
            if t.get(key):
                saved_by_id.setdefault(t[key], t)
    resolve = dict(history.get('isin_ticker_cache') or {})
    resolve.update(isin_map or {})
    claimed = set()
    extras = []
    for row in _csv_candidates(import_dir, resolve):
        existing = saved_by_id.get(row['tx_id'])
        if existing is not None and id(existing) in claimed:
            existing = None
        if not existing:
            # Altbuchung (vor 0.5.3, ohne Broker) – nur zulässig, wenn sie keinem
            # anderen Broker zugeordnet ist und noch nicht verbraucht wurde.
            cand = saved_by_id.get(row.get('legacy_tx_id'))
            if cand is not None and id(cand) not in claimed and cand.get('broker') in (None, '', row.get('broker')):
                existing = cand
        if not existing:
            # Gleiche Orderdaten (Datum, Typ, Stück, Kurs, Gebühr) – jede Buchung
            # nur einmal und nur brokergleich zuordnen.
            free = [c for c in recorded if id(c) not in claimed
                    and c.get('broker') in (None, '', row.get('broker'))]
            same = [c for c in free if _same_order(c, row)]
            if not same:
                # Ticker kann abweichen (ISIN in der CSV, Ticker in der Historie):
                # nur bei genau einem eindeutigen Treffer zuordnen.
                same = [c for c in free if _same_order(c, row, with_ticker=False)]
                if len(same) != 1:
                    same = []
            existing = same[0] if same else None
        if existing:
            claimed.add(id(existing))
            if not _kind(existing.get('asset_type_at_sale')) and _kind(row.get('asset_type_at_sale')):
                existing['asset_type_at_sale'] = row['asset_type_at_sale']
            continue
        # Ergänzende CSV-Belege nur für den temporären Anzeige-FIFO-Lauf:
        # keine Wiederbuchung in trade_history, watchlist oder Verlusttopf.
        extras.append(row)
    rows = recorded + extras
    rows.sort(key=lambda r: (timestamp(r.get('date')), 0 if r.get('type') == 'BUY' else 1))
    lots = defaultdict(deque)
    out = []
    used = set()
    for t in rows:
        ticker = str(t.get('ticker') or '').upper()
        typ = str(t.get('type') or '').upper()
        try:
            qty = float(t.get('shares') or 0)
            price = float(t.get('price') or 0)
            fee = float(t.get('fee') or 0)
        except (ValueError, TypeError):
            continue
        if not ticker or qty <= 0 or price <= 0:
            continue
        if typ == 'BUY':
            lots[ticker].append([qty, price, fee / qty])
            continue
        if typ != 'SELL':
            continue
        # FIFO auch für vollständige Buchungen mitlaufen lassen (Zuordnung).
        left, cost = qty, 0.0
        while left > 1e-6 and lots[ticker]:
            lot = lots[ticker][0]
            take = min(left, lot[0])
            cost += take * (lot[1] + lot[2])
            lot[0] -= take
            left -= take
            if lot[0] <= 1e-6:
                lots[ticker].popleft()
        if id(t) in complete:
            continue
        sale_id = t.get('tx_id') or stable_transaction_id('', str(t.get('date')), ticker, 'SELL', qty, price, fee)
        if not sale_id or sale_id in used:
            continue
        used.add(sale_id)
        kind = _kind(t.get('asset_type_at_sale'))
        if not kind:
            continue
        known_pnl = _pnl_of(t)
        if known_pnl is not None:
            # G&V war schon gespeichert, nur die Anlageklasse fehlte.
            pnl = round(known_pnl, 2)
        else:
            stored_cost = t.get('fifo_cost_eur')
            if isinstance(stored_cost, (int, float)) and float(stored_cost) >= 0:
                cost = float(stored_cost)
            elif left > 1e-6:
                continue
            pnl = round(price * qty - fee - cost, 2)
        out.append({'tx_id': sale_id, 'date': t.get('date'), 'ticker': ticker, 'shares': qty, 'price': price,
                    'type': 'SELL', 'asset_type_at_sale': kind, 'realized_pnl_eur': pnl})
    return out
