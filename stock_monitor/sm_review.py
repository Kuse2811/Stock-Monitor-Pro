"""Evidence-first selection and prose safeguards for the daily AI second opinion.

This module has no AppDaemon dependency, so its invariants can be tested offline.
The model picks among shortlists; the model does not get to invent facts or trades.
"""
import math
import re

NUMBER = re.compile(r"(?<![\w])[-+−]?\d{1,3}(?:\.\d{3})*(?:,\d+)?(?![\w])|(?<![\w])[-+−]?\d+(?:[.,]\d+)?(?![\w])")
LISTISH = re.compile(r"(?:^|[;\n])\s*(?:[-*•]|\d+[.)]|(?:Depotgewicht|Score|CRV|Katalysator|Aktuelle Nachricht|Umsatzwachstum|DCF|ATR/Kurs)\s*[:;])", re.I)
UNSUPPORTED_CLAIMS = re.compile(r"(?i)\b(?:(?<!nicht )garantiert(?:e[rn]?)? (?:rendite|gewinn)|sicherer gewinn|risikofrei|wird (?:sicher|garantiert) (?:steigen|fallen)|(?:jetzt |sofort )?(?:kaufen|verkaufen|nachkaufen)|kursziel (?:von|bei))\b")
SENSITIVE_EVENTS = re.compile(r'(?i)\b(?:übernahme|fusion|zulassung|genehmigung|insolvenz|bankrott|liquidation(?:en)?|upgrades?|mainnet|dividende|aktienrückkauf|klage|rechtsstreit|regulierungsverfahren)\b')
NEWS_TERMS = re.compile(r"(?i)\b(?:nachrichten?|meldungen?|berichteten|berichtete|medienbericht|schlagzeile|liquidationen|übernahme|regulierungsentscheidung|insolvenz)\b")
EVENT_TERMS = re.compile(r"(?i)\b(?:katalysator|upgrade|mainnet|hauptversammlung|quartalszahlen|earnings|termin|produktlaunch|zulassungsentscheid)\b")


def num(value):
    try:
        v = float(value)
        return v if math.isfinite(v) else None
    except (ValueError, TypeError):
        return None


def de(value, places=1):
    v = num(value)
    if v is None:
        return None
    return f"{v:,.{places}f}".replace(',', 'X').replace('.', ',').replace('X', '.')


def _metric(item, key):
    return num((item.get('fundamentals') or {}).get(key))


def top_five(items, depot, watchlist, scanner, minimum_amount, max_weight):
    """Deterministic preselection, *not* a deterministic final recommendation."""
    risks = []
    opportunities = []
    for t in dict.fromkeys(list(depot) + list(watchlist) + list(scanner)):
        it = items.get(t)
        if not isinstance(it, dict):
            continue
        price = num(it.get('price'))
        if price is None or price <= 0:
            continue
        weight = max(0., num(it.get('weight_pct')) or 0.)
        atr = num(it.get('atr'))
        atr_pct = 100 * atr / price if atr is not None and atr > 0 else None
        score = num((it.get('pillars') or {}).get('total'))
        fcf = num((it.get('deep_fin') or {}).get('fcf'))
        if fcf is None:
            fcf = _metric(it, 'free_cashflow')
        dilution = num((it.get('deep_fin') or {}).get('dilution_yoy_pct'))
        if t in depot and (num(it.get('pos_value')) or 0) >= max(0., num(minimum_amount(t)) or 0.) and (num(it.get('pos_value')) or 0) > 0:
            # Weight measures portfolio impact. ATR, cash-flow, dilution and
            # existing review/sell signals supply non-weight risk evidence.
            sig = it.get('signal') or {}
            risk_score = weight * (1. + min(atr_pct or 0., 15.) / 12.)
            risk_score += 3 if num(max_weight) is not None and weight > num(max_weight) else 0
            risk_score += 4 if fcf is not None and fcf < 0 else 0
            risk_score += min(7., max(0., dilution or 0.) / 12.)
            risk_score += 2 if num(it.get('days_to_earnings')) is not None and 0 <= num(it.get('days_to_earnings')) <= 14 else 0
            risk_score += 3 if sig.get('sell_category') in ('review', 'reduce', 'strategic') or int(sig.get('sell_stage') or 0) > 0 else 0
            risks.append((risk_score, t))
        if t in depot and (num(it.get('pos_value')) or 0) < max(0., num(minimum_amount(t)) or 0.):
            continue
        if it.get('is_etf') or it.get('is_crypto') or str(t).upper().endswith(('-EUR', '-USD')):
            # Chances are equity-only. Miners/infrastructure companies remain equities.
            continue
        growth = _metric(it, 'revenue_growth')
        fair = it.get('fair_value') or {}
        fair_diff = num(fair.get('diff_pct')) if fair.get('has_intrinsic_fv') is True else None
        crv = num(it.get('rr_ratio'))
        # A return opportunity needs at least one business/valuation input; a
        # strong mechanical score alone is not evidence of 6–12m upside.
        if (growth is None and _metric(it, 'operating_margins') is None
                and num(fcf) is None and fair_diff is None):
            continue
        # A selection score is NOT a predicted return. Limit outlier impact.
        opportunity_score = (score or 0.) + min(12., max(-10., (growth or 0.) * 30.))
        if fair_diff is not None and fair_diff < 0:
            opportunity_score += min(12., abs(fair_diff) / 5.)
        opportunity_score += min(7., max(0., (crv or 0.) - 1.) * 2.)
        if num(it.get('days_to_earnings')) is not None and 0 <= num(it.get('days_to_earnings')) <= 14:
            opportunity_score += 1  # Known event is a possible driver, NOT a guaranteed positive catalyst
        opportunities.append((opportunity_score, t))
    return ([t for _, t in sorted(risks, key=lambda p: (-p[0], p[1]))[:5]],
            [t for _, t in sorted(opportunities, key=lambda p: (-p[0], p[1]))[:5]])


def evidence(item, kind, news=(), catalysts=()):
    """The ONLY facts Gemini may use for the two public paragraphs."""
    fields = []
    def add(label, val, places=1, suffix=''):
        formatted = de(val, places)
        if formatted is not None:
            fields.append(f"{label}: {formatted}{suffix}")
    add('Kurs EUR', item.get('price'), 2)
    add('Score (Qualitätsmaß, KEINE Renditeprognose)', (item.get('pillars') or {}).get('total'), 0, '/100')
    add('CRV (Setupchance/-risiko, KEINE Renditeprognose)', item.get('rr_ratio'), 2, ':1')
    add('ATR (absolute Kursvolatilität EUR)', item.get('atr'), 2)
    price, atr = num(item.get('price')), num(item.get('atr'))
    if price and atr is not None and atr > 0:
        add('ATR/Kurs (Volatilitätsmaß)', 100 * atr / price, 1, ' %')
    if kind == 'risk':
        add('Depotwert EUR', item.get('pos_value'), 0)
        add('Depotgewicht', item.get('weight_pct'), 1, ' %')
    fund = item.get('fundamentals') or {}
    deep = item.get('deep_fin') or {}
    fcf = deep.get('fcf') if deep.get('fcf') is not None else fund.get('free_cashflow')
    if num(fcf) is not None:
        fields.append('Free Cashflow: negativ' if float(fcf) < 0 else 'Free Cashflow: nicht negativ')
        fields.append('FCF-Einheit und -Berichtsperiode nicht verifiziert: KEINE absoluten FCF-Beträge ableiten')
    dilution = num(deep.get('dilution_yoy_pct'))
    add('Aktienzahlveränderung 1J (Ursache nicht belegt)', dilution, 1, ' %')
    growth = num(fund.get('revenue_growth'))
    add('Umsatzwachstum letztes Quartal ggü. Vorjahr', 100 * growth if growth is not None else None, 1, ' %')
    margin = num(fund.get('operating_margins'))
    add('Operative Marge', 100 * margin if margin is not None else None, 1, ' %')
    add('Forward-KGV (Anbieterschätzung)', fund.get('forward_pe'), 1)
    fair = item.get('fair_value') or {}
    if fair.get('has_intrinsic_fv') is True and num(fair.get('dcf_fair_value_eur')) is not None:
        add('Interner DCF-Modellwert EUR (kein Kursziel)', fair.get('dcf_fair_value_eur'), 2)
        add('DCF-Abweichung nach Modell, keine Prognose', fair.get('diff_pct'), 1, ' %')
    stop = num(item.get('active_stop_loss') or (item.get('signal') or {}).get('active_stop_loss'))
    add('Bereits vorhandener Stopp EUR (KEINE Verkaufsempfehlung)', stop, 2)
    relevant_news = [n for n in news if n.get('date') and n.get('source') and n.get('headline')][:2]
    relevant_events = [c for c in catalysts if c.get('date') and c.get('title')][:2]
    for n in relevant_news:
        fields.append(f"Bestätigt titelbezogene Feedmeldung: {str(n['date'])[:15]} | {str(n['source'])[:45]} | {str(n['headline'])[:150]}")
    for c in relevant_events:
        fields.append(f"Erfasster Titelkatalysator (Termin/Eintritt nicht garantiert): {str(c['date'])[:15]} | {str(c['title'])[:120]} | Auswirkung: {str(c.get('impact') or '')[:90]}")
    return {'facts': fields, 'news': relevant_news, 'catalysts': relevant_events}


def _numbers(s):
    # Treat 1.000 and 1,000 as different values; normalized only for decimals
    # and harmless spaces. Signed values compare strictly as magnitudes.
    return {m.group().lstrip('+-−') for m in NUMBER.finditer(s)}


def validate_prose(text, proof, forbidden_names=()):
    """Fail closed on unsupported measurable assertions, source swaps or lists.

    Validation never rewrites legitimate Gemini sentences. On failure, caller
    renders a deterministic *prose* fallback instead of a metric dump.
    """
    s = re.sub(r'\s+', ' ', str(text or '')).strip()
    words = s.split()
    if not 32 <= len(words) <= 85 or not ('.' in s or '!' in s):
        return False, 'length-or-structure'
    if LISTISH.search(str(text)) or s.count(';') > 0 or s.count(':') > 1:
        return False, 'metric-list'
    if UNSUPPORTED_CLAIMS.search(s) or re.search(r"(?i)\b(?:im vergleich zu|anders als)\b", s):
        return False, 'unsupported-order-or-visible-comparison'
    # The time frame 6–12 months is a task constraint, not a return projection.
    allowed = _numbers(' '.join(proof['facts']) + ' 6–12 6-12 6 12')
    if not _numbers(s).issubset(allowed):
        return False, 'ungrounded-number'
    # A documented percentage is not the same as the same magnitude in euros,
    # and euros in a price field do not justify a percent claim.
    facts_text = ' '.join(proof['facts'])
    for match in re.finditer(r'(?<!\w)(\d+(?:[.,]\d+)?)\s*(%|€)', s):
        value, unit = match.groups()
        if not re.search(r'(?<!\d)' + re.escape(value) + r'\s*' + re.escape(unit), facts_text):
            return False, 'ungrounded-unit'
    if re.search(r'(?i)\b(?:klumpenrisiko|übergewicht|positionslimit überschritten|konzentrationsrisiko)\b', s) and not proof.get('above_limit'):
        return False, 'unverified-concentration'
    if re.search(r'(?i)\b(?:sektorlimit|sektorklumpen)\b', s):
        return False, 'unverified-sector-limit'
    if re.search(r'(?i)\b(?:negativ(?:er|en|em|e)? free cashflow|negativ(?:er|en|em|e)? cashflow)\b', s) and not any('Free Cashflow: negativ' in f for f in proof['facts']):
        return False, 'unverified-negative-cashflow'
    if re.search(r'(?i)\b(?:verschuldung|schuldenstand|nettoverschuldung|regulatorische[nr]? prüfungen?|aufsichtsbehörd(?:e|en)|rechtsstreit(?:e)?)\b', s):
        return False, 'unverified-debt'
    if re.search(r'(?i)\b(?:verwässerung|aktienzahl gestiegen|aktienanzahl gestiegen)\b', s) and not any('Aktienzahlveränderung 1J' in f for f in proof['facts']):
        return False, 'unverified-dilution'
    if NEWS_TERMS.search(s) and not proof['news']:
        return False, 'news-not-proven'
    if EVENT_TERMS.search(s) and not proof['catalysts']:
        return False, 'event-not-proven'
    # Specific external events require a traceable matching headline/event.
    record = ' '.join(str(x.get('headline') or '') for x in proof['news']) + ' ' + ' '.join(str(x.get('title') or '') + ' ' + str(x.get('impact') or '') for x in proof['catalysts'])
    # Match evidence-bearing event claims against their own dated record.
    for match in SENSITIVE_EVENTS.finditer(s):
        token = match.group().lower()
        if token.startswith('liquidation'):
            token = 'liquidation'
        if token.startswith('upgrade'):
            token = 'upgrade'
        if not re.search(re.escape(token), record, re.I):
            return False, 'unproven-specific-event'
    for name in forbidden_names:
        if name and len(name) >= 4 and re.search(r'(?<!\w)' + re.escape(name) + r'(?!\w)', s, re.I):
            return False, 'visible-other-candidate'
    # Calendar and headline references must have source records for this
    # ticker. Dates/financial figures alone cannot supply such evidence.
    return True, ''


def fallback_prose(kind, proof):
    """Natural language only; never string together semicolon-separated fields."""
    joined = ' | '.join(proof['facts'])
    has = lambda x: x in joined
    if kind == 'risk':
        lead = ('Das Depotgewicht dieser Position macht eine deutliche Kursbewegung für das Gesamtdepot spürbar. '
                if has('Depotgewicht') else 'Für diese Depotposition können größere Kursverluste die Gesamtentwicklung belasten. ')
        middle = ('Die im Datenstand erkennbare Volatilität verstärkt dieses Risiko. '
                  if has('ATR/Kurs') else 'Wie stark sich ein Kursrückgang auswirken würde, lässt sich ohne belastbare Schwankungsdaten nicht genauer einordnen. ')
        final = ('Der negative Free Cashflow ist ein zusätzlicher Unsicherheitsfaktor, ohne dass daraus allein ein konkreter Verlust abgeleitet werden kann. '
                 if has('Free Cashflow: negativ') else 'Eine konkrete Verlusthöhe oder Eintrittswahrscheinlichkeit lässt sich aus den vorliegenden Daten nicht seriös ableiten. ')
        return lead + middle + final + 'Die Auswahl beschreibt ein relatives Portfoliorisiko und ist kein Verkaufssignal.'
    lead = ('Die aktuelle Geschäftsentwicklung liefert mit dem ausgewiesenen Umsatzwachstum eine nachvollziehbare Grundlage für ein längerfristiges Kurspotenzial. '
            if has('Umsatzwachstum') else 'Die vorhandenen Bewertungs- und Qualitätssignale machen den Titel für ein mittelfristiges Kurspotenzial interessant. ')
    middle = ('Der interne DCF-Modellwert eröffnet eine Bewertungsdiskussion, ist aber kein gesichertes Kursziel. '
              if has('Interner DCF') else 'Das Regelwerk liefert eine strukturierte Einschätzung, jedoch keine verlässliche Renditeprognose. ')
    return lead + middle + 'Ob sich die Chance in den kommenden 6–12 Monaten tatsächlich realisiert, hängt von der weiteren Unternehmensentwicklung ab. Eine Kaufempfehlung folgt daraus nicht automatisch.'
