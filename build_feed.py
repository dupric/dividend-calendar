import json
import os
import time
import requests
import yfinance as yf

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# --------------------------------------------------
# INSTELLINGEN
# --------------------------------------------------

FMP_API_KEY = os.environ.get("FMP_API_KEY")
AV_API_KEY = os.environ.get("ALPHA_VANTAGE_API_KEY")

PORTFOLIO_FILE = Path("portfolio.json")
MEXICO_FILE = Path("mexico_dividends.json")
EUROPE_FILE = Path("european_dividends.json")
JAPAN_FILE = Path("japan_dividends.json")
AVERAGE_COSTS_FILE = Path("average_costs.json")

OUTPUT_FILE = Path("docs/dividend.ics")
PRICE_ALERTS_JSON = Path("docs/price-alerts.json")
PRICE_ALERTS_ICS = Path("docs/price-alerts.ics")

PRICE_NEAR_LOW_PERCENT = 5.0
TIMEOUT = 30

TODAY = date.today()
END_DATE = TODAY + timedelta(days=400)

REGIONAL_TICKERS = {
    "MBG", "AGN", "TDIV", "SHELL", "SAN", "KPN",
    "ENEL", "WDP", "ECMPA", "SU", "MELE", "9432"
}

# Mexicaanse tickers die ook zonder .MX in portfolio.json kunnen staan.
# Deze worden verwerkt via mexico_dividends.json en niet via FMP/Alpha Vantage.
MEXICAN_TICKERS = {
    "WALMEX", "GFNORTEO", "BBAJIOO", "BIMBOA", "ARA",
    "BOLSAA", "FEMSAUBD", "FMTY14", "DANHOS13"
}

DIVIDEND_FREQUENCIES = {
    "AGN": 2, "TDIV": 4, "SHELL": 4, "SAN": 2,
    "KPN": 2, "ENEL": 2, "WDP": 1, "ECMPA": 1,
    "SU": 1, "MELE": 2, "9432": 2, "MBG": 1
}

# FMP-symbolen uitsluitend voor de dividend-API.
FMP_SYMBOLS = {
    "MBG": "MBG.DE", "AGN": "AGN.AS", "TDIV": "TDIV.AS",
    "SHELL": "SHELL.AS", "SAN": "SAN.MC", "KPN": "KPN.AS",
    "ENEL": "ENEL.MI", "WDP": "WDP.BR", "ECMPA": "ECMPA.AS",
    "SU": "SU.PA", "MELE": "MELE.BR", "9432": "9432.T"
}

# Yahoo-symbolen staan los van FMP-symbolen.
# Zowel tickers met als zonder .MX worden ondersteund.
YAHOO_SYMBOLS = {
    "MBG": "MBG.DE", "AGN": "AGN.AS", "TDIV": "TDIV.AS",
    "SHELL": "SHELL.AS", "SAN": "SAN.MC", "KPN": "KPN.AS",
    "ENEL": "ENEL.MI", "WDP": "WDP.BR", "ECMPA": "ECMPA.AS",
    "SU": "SU.PA", "MELE": "MELE.BR", "9432": "9432.T",
    "WALMEX": "WALMEX.MX", "WALMEX.MX": "WALMEX.MX",
    "GFNORTEO": "GFNORTEO.MX", "GFNORTEO.MX": "GFNORTEO.MX",
    "BBAJIOO": "BBAJIOO.MX", "BBAJIOO.MX": "BBAJIOO.MX",
    "BIMBOA": "BIMBOA.MX", "BIMBOA.MX": "BIMBOA.MX",
    "ARA": "ARA.MX", "ARA.MX": "ARA.MX",
    "BOLSAA": "BOLSAA.MX", "BOLSAA.MX": "BOLSAA.MX",
    "FEMSAUBD": "FEMSAUBD.MX", "FEMSAUBD.MX": "FEMSAUBD.MX",
    "FMTY14": "FMTY14.MX", "FMTY14.MX": "FMTY14.MX",
    "DANHOS13": "DANHOS13.MX", "DANHOS13.MX": "DANHOS13.MX"
}

CURRENCY_ALIASES = {
    "US$": "USD", "$": "USD", "€": "EUR",
    "¥": "JPY", "MX$": "MXN"
}


# --------------------------------------------------
# HULPFUNCTIES
# --------------------------------------------------

def is_mexican_ticker(ticker):
    """Herken Mexicaanse tickers met én zonder het achtervoegsel .MX."""
    normalized = str(ticker).strip().upper()
    return normalized.endswith(".MX") or normalized in MEXICAN_TICKERS


def normalize_mexican_ticker(ticker):
    """Maak .MX-tickers vergelijkbaar met dezelfde ticker zonder .MX."""
    normalized = str(ticker).strip().upper()
    return normalized[:-3] if normalized.endswith(".MX") else normalized


def get_mexican_shares(holdings, ticker):
    """Zoek het aantal Mexicaanse aandelen, ongeacht het gebruik van .MX."""
    if not isinstance(holdings, dict):
        return 0

    target = normalize_mexican_ticker(ticker)

    # Eerst de exacte schrijfwijze proberen.
    if ticker in holdings:
        value = holdings[ticker]
        if isinstance(value, dict):
            value = value.get("shares", 0)
        return safe_amount(value) or 0

    # Daarna zoeken op genormaliseerde tickernaam.
    for holding_ticker, value in holdings.items():
        if normalize_mexican_ticker(holding_ticker) == target:
            if isinstance(value, dict):
                value = value.get("shares", 0)
            return safe_amount(value) or 0

    return 0


def safe_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def safe_amount(value):
    try:
        return None if value is None else float(value)
    except (ValueError, TypeError):
        return None


def ics_escape(value):
    value = str(value)
    return (value.replace("\\", "\\\\")
                 .replace(";", "\\;")
                 .replace(",", "\\,")
                 .replace("\n", "\\n"))


def load_json(path):
    if not path.exists():
        print(f"BESTAND ONTBREEKT: {path}")
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:
        print(f"FOUT BIJ LEZEN {path}: {error}")
        return {}


def future_date(value):
    return value is not None and TODAY <= value <= END_DATE


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def write_ics(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")


def make_calendar_header(name, product_id):
    return [
        "BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{product_id}",
        "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
        f"X-WR-CALNAME:{name}", "X-WR-TIMEZONE:America/Mexico_City"
    ]


def add_ics_event(lines, uid, event_date, summary, description, stamp):
    start = event_date.strftime("%Y%m%d")
    end = (event_date + timedelta(days=1)).strftime("%Y%m%d")
    lines.extend([
        "BEGIN:VEVENT", f"UID:{ics_escape(uid)}", f"DTSTAMP:{stamp}",
        f"DTSTART;VALUE=DATE:{start}", f"DTEND;VALUE=DATE:{end}",
        f"SUMMARY:{ics_escape(summary)}",
        f"DESCRIPTION:{ics_escape(description)}", "END:VEVENT"
    ])


# --------------------------------------------------
# DIVIDENDKALENDER
# --------------------------------------------------

events = []
event_uids = set()
counts = {"official": 0, "api": 0, "estimated": 0, "watchlist": 0}


def add_event(ticker, shares, event_date, event_type, currency, source,
              dividend_per_share=None, status="estimated",
              watchlist_item=False, extra_description=None):
    if not future_date(event_date):
        return

    uid = f"{ticker}-{event_date}-{event_type}@dividend-calendar"
    if uid in event_uids:
        return
    event_uids.add(uid)

    if watchlist_item:
        status_text, marker = "watchlist", "🔵 WATCHLIST"
        counts["watchlist"] += 1
    elif str(status).lower() == "official":
        status_text, marker = "official", "🟢 OFFICIEEL"
        counts["official"] += 1
    elif str(status).lower() == "api":
        status_text, marker = "api", "🔷 API-DATA"
        counts["api"] += 1
    else:
        status_text, marker = "estimated", "🟠 GESCHAT"
        counts["estimated"] += 1

    dividend = safe_amount(dividend_per_share)
    shares = safe_amount(shares) or 0
    if dividend is not None and not watchlist_item:
        amount_text = f"{shares * dividend:.4f} {currency}"
        dividend_text = f"{dividend:.4f} {currency}"
    else:
        amount_text = dividend_text = "Nog onbekend"

    description = [
        f"Status: {status_text}", f"Aantal aandelen: {shares}",
        f"Dividend per aandeel: {dividend_text}",
        f"Verwacht bruto bedrag: {amount_text}",
        f"Valuta: {currency}", f"Bron: {source}"
    ]
    if extra_description:
        description.extend(extra_description)

    events.append({
        "uid": uid, "date": event_date,
        "summary": f"{marker} | {ticker}: {event_type}",
        "description": "\n".join(description)
    })


def get_fmp_dividend_events(ticker, shares, watchlist_item=False):
    if not FMP_API_KEY:
        return False
    api_symbol = FMP_SYMBOLS.get(ticker, ticker)
    print(f"FMP DIVIDEND: {ticker} ({api_symbol})")
    try:
        response = requests.get(
            "https://financialmodelingprep.com/stable/dividends",
            params={"symbol": api_symbol, "apikey": FMP_API_KEY}, timeout=TIMEOUT
        )
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list):
            raise ValueError("FMP gaf geen lijst terug")

        found = False
        currency = "JPY" if ticker == "9432" else (
            "EUR" if ticker in REGIONAL_TICKERS else "USD"
        )
        for row in rows:
            ex_date = safe_date(row.get("date"))
            pay_date = safe_date(row.get("paymentDate"))
            amount = safe_amount(row.get("dividend"))
            if future_date(ex_date):
                add_event(ticker, shares, ex_date, "ex-dividend date", currency,
                          "Financial Modeling Prep", amount, "api",
                          watchlist_item=watchlist_item)
                found = True
            if future_date(pay_date):
                add_event(ticker, shares, pay_date, "expected dividend payment",
                          currency, "Financial Modeling Prep", amount, "api",
                          watchlist_item=watchlist_item)
                found = True
        return found
    except Exception as error:
        print(f"FMP DIVIDEND WARNING {ticker}: {error}")
        return False


def get_alpha_vantage_events(ticker, shares, watchlist_item=False):
    if not AV_API_KEY:
        return False
    print(f"ALPHA VANTAGE: {ticker}")
    try:
        response = requests.get(
            "https://www.alphavantage.co/query",
            params={"function": "DIVIDENDS", "symbol": ticker, "apikey": AV_API_KEY},
            timeout=TIMEOUT
        )
        response.raise_for_status()
        data = response.json()
        rows = data.get("data", [])
        if not isinstance(rows, list):
            return False

        found = False
        for row in rows:
            ex_date = safe_date(row.get("exDate"))
            pay_date = safe_date(row.get("paymentDate"))
            amount = safe_amount(row.get("amount"))
            if future_date(ex_date):
                add_event(ticker, shares, ex_date, "ex-dividend date", "USD",
                          "Alpha Vantage", amount, "api",
                          watchlist_item=watchlist_item)
                found = True
            if future_date(pay_date):
                add_event(ticker, shares, pay_date, "expected dividend payment",
                          "USD", "Alpha Vantage", amount, "api",
                          watchlist_item=watchlist_item)
                found = True
        time.sleep(1.2)
        return found
    except Exception as error:
        print(f"ALPHA VANTAGE WARNING {ticker}: {error}")
        time.sleep(1.2)
        return False


def update_mbg_from_api():
    if not FMP_API_KEY:
        print("MBG: FMP API key ontbreekt; bestaande gegevens behouden.")
        return
    print("\nMBG: controleren op nieuwe dividendgegevens...")
    try:
        response = requests.get(
            "https://financialmodelingprep.com/stable/dividends",
            params={"symbol": "MBG.DE", "apikey": FMP_API_KEY}, timeout=TIMEOUT
        )
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list):
            print("MBG: ongeldig API-antwoord.")
            return

        candidates = []
        for row in rows:
            pay_date = safe_date(row.get("paymentDate"))
            amount = safe_amount(row.get("dividend"))
            if pay_date and pay_date >= TODAY and amount and amount > 0:
                candidates.append({
                    "payment_date": pay_date, "dividend": amount,
                    "ex_date": row.get("date")
                })
        if not candidates:
            print("MBG: geen toekomstige betaling gevonden; schatting behouden.")
            return

        event = min(candidates, key=lambda item: item["payment_date"])
        data = load_json(EUROPE_FILE)
        if "MBG" not in data.get("holdings", {}):
            print("MBG: positie ontbreekt in european_dividends.json.")
            return
        mbg = data["holdings"]["MBG"]
        mbg["api_dividend_per_share"] = event["dividend"]
        mbg["next_dividend_date"] = event["payment_date"].isoformat()
        mbg["api_status"] = "API"
        mbg["api_ex_date"] = event["ex_date"]
        mbg["api_payment_date"] = event["payment_date"].isoformat()
        write_json(EUROPE_FILE, data)
        print(f"MBG bijgewerkt: EUR {event['dividend']:.4f}, betaaldatum {event['payment_date']}")
    except Exception as error:
        print(f"MBG API WARNING: {error}")


def load_regional_dividends(path, default_currency):
    data = load_json(path)
    currency = data.get("currency", default_currency)
    source = data.get("source", str(path))
    region = data.get("region", str(path))
    print(f"\nREGIO: {region} | VALUTA: {currency}")

    for ticker, details in data.get("holdings", {}).items():
        if not isinstance(details, dict):
            continue
        shares = safe_amount(details.get("shares")) or 0
        next_date = safe_date(details.get("next_dividend_date"))
        if not next_date:
            print(f"GEEN VOLGENDE DATUM: {ticker}")
            continue

        frequency = DIVIDEND_FREQUENCIES.get(ticker, 1)
        annual = safe_amount(details.get("annual_dividend_per_share"))
        ttm = safe_amount(details.get("dividend_ttm_per_share"))
        api_amount = None
        if ticker == "MBG" and details.get("api_status") == "API":
            api_amount = safe_amount(details.get("api_dividend_per_share"))
        per_share = api_amount if api_amount is not None else (
            annual / frequency if annual is not None else None
        )
        total = per_share * shares if per_share is not None else None
        amount_info = (
            [f"Geschat dividend per aandeel: {per_share:.4f} {currency}",
             f"Geschat bruto totaal: {total:.4f} {currency}",
             f"Aangenomen uitkeringsfrequentie: {frequency} keer per jaar"]
            if per_share is not None else ["Geschat dividendbedrag: onbekend"]
        )
        extra = [
            f"Regio: {region}", f"Beurs: {details.get('exchange', 'Onbekend')}",
            f"Jaarlijks dividend per aandeel: {annual if annual is not None else 'Onbekend'} {currency}",
            f"TTM dividend per aandeel: {ttm if ttm is not None else 'Onbekend'} {currency}"
        ] + amount_info + [
            "Datum en bedrag zijn schattingen op basis van aangeleverde gegevens en aangenomen uitkeringsfrequentie."
        ]
        add_event(ticker, shares, next_date, "geschatte dividendbetaling",
                  currency, source, per_share, "estimated", extra_description=extra)
        print(f"{ticker}: {next_date} | bedrag: {total if total is not None else 'onbekend'} {currency}")


def build_dividend_calendar():
    portfolio = load_json(PORTFOLIO_FILE)
    holdings = portfolio.get("holdings", {})
    watchlist = portfolio.get("watchlist", [])
    all_holdings = dict(holdings)
    watchlist_set = set(watchlist) if portfolio.get("include_watchlist", True) else set()
    for ticker in watchlist_set:
        all_holdings.setdefault(ticker, 0)

    successful_us = 0
    for ticker, shares in all_holdings.items():
        if is_mexican_ticker(ticker) or ticker in REGIONAL_TICKERS:
            if is_mexican_ticker(ticker):
                print(f"{ticker}: overgeslagen bij FMP/Alpha Vantage; verwerking via mexico_dividends.json")
            continue
        is_watchlist = ticker in watchlist_set and ticker not in holdings
        print(f"\nCHECK TICKER: {ticker}")
        found = get_fmp_dividend_events(ticker, shares, is_watchlist)
        if not found:
            print(f"FMP geen toekomstige events: {ticker}")
            found = get_alpha_vantage_events(ticker, shares, is_watchlist)
        if found:
            successful_us += 1
        else:
            print(f"NO FUTURE EVENTS: {ticker}")

    mexico = load_json(MEXICO_FILE)
    mexico_holdings = mexico.get("holdings", {})
    for item in mexico.get("events", []):
        ticker = item.get("ticker", "Onbekend")
        shares = get_mexican_shares(mexico_holdings, ticker)
        amount = safe_amount(item.get("dividend_per_share"))
        currency = item.get("currency", "MXN")
        source = item.get("source", "Mexico JSON")
        ex_date = safe_date(item.get("ex_date"))
        pay_date = safe_date(item.get("payment_date"))
        if ex_date:
            add_event(ticker, shares, ex_date, "ex-dividend date", currency,
                      source, amount, item.get("ex_date_status", "estimated"))
        if pay_date:
            add_event(ticker, shares, pay_date, "expected dividend payment",
                      currency, source, amount, item.get("payment_date_status", "estimated"))

    update_mbg_from_api()
    load_regional_dividends(EUROPE_FILE, "EUR")
    load_regional_dividends(JAPAN_FILE, "JPY")

    events.sort(key=lambda item: item["date"])
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = make_calendar_header("Dividend Calendar", "-//Dividend Calendar//EN")
    for event in events:
        add_ics_event(lines, event["uid"], event["date"], event["summary"],
                      event["description"], stamp)
    lines.append("END:VCALENDAR")
    write_ics(OUTPUT_FILE, lines)

    print("\nDIVIDEND CALENDAR KLAAR")
    print(f"Portfolio tickers: {len(holdings)}")
    print(f"Watchlist tickers: {len(watchlist)}")
    print(f"Succesvolle Amerikaanse tickers: {successful_us}")
    print(f"Officiële events: {counts['official']}")
    print(f"API-events: {counts['api']}")
    print(f"Geschatte events: {counts['estimated']}")
    print(f"Watchlist events: {counts['watchlist']}")
    print(f"Totaal agenda-events: {len(events)}")
    print(f"Dividend uitvoerbestand: {OUTPUT_FILE}")


# --------------------------------------------------
# KOERSOPHALEN VIA YAHOO FINANCE
# --------------------------------------------------

def normalize_currency(value):
    if value is None:
        return None
    text = str(value).strip().upper()
    text = CURRENCY_ALIASES.get(text, text)
    return text if len(text) == 3 and text.isalpha() else None


def get_yahoo_currency(yahoo_symbol):
    """Haalt handelsvaluta op; geeft None terug als deze niet bevestigd kan worden."""
    try:
        fast_info = yf.Ticker(yahoo_symbol).fast_info
        currency = normalize_currency(fast_info.get("currency"))
        if currency:
            return currency
    except Exception as error:
        print(f"YAHOO FAST_INFO VALUTA NIET BESCHIKBAAR ({yahoo_symbol}): {error}")

    # Fallback voor yfinance-versies/accounts waarbij fast_info geen valuta levert.
    try:
        info = yf.Ticker(yahoo_symbol).get_info()
        return normalize_currency(info.get("currency"))
    except Exception as error:
        print(f"YAHOO VALUTA FALLBACK MISLUKT ({yahoo_symbol}): {error}")
        return None


def get_yahoo_quote(ticker, yahoo_symbol):
    try:
        frame = yf.download(
            yahoo_symbol, period="1y", interval="1d",
            auto_adjust=False, progress=False, threads=False
        )
        if frame is None or frame.empty:
            print(f"YAHOO GEEN DATA: {ticker} ({yahoo_symbol})")
            return None

        if getattr(frame.columns, "nlevels", 1) > 1:
            flattened = False
            for level in range(frame.columns.nlevels):
                values = frame.columns.get_level_values(level)
                if "Close" in values:
                    frame.columns = values
                    flattened = True
                    break
            if not flattened:
                print(f"YAHOO ONBEKENDE KOLOMMEN: {ticker} ({yahoo_symbol})")
                return None

        required = ["Close", "Low", "High"]
        missing = [column for column in required if column not in frame.columns]
        if missing:
            print(f"YAHOO ONTBREKENDE KOLOMMEN {ticker}: {missing}")
            return None

        close_values = frame["Close"].dropna()
        low_values = frame["Low"].dropna()
        high_values = frame["High"].dropna()
        if getattr(close_values, "ndim", 1) > 1:
            close_values = close_values.squeeze()
        if getattr(low_values, "ndim", 1) > 1:
            low_values = low_values.squeeze()
        if getattr(high_values, "ndim", 1) > 1:
            high_values = high_values.squeeze()

        if close_values.empty:
            print(f"YAHOO GEEN SLOTKOERS: {ticker} ({yahoo_symbol})")
            return None

        price = safe_amount(close_values.iloc[-1])
        year_low = safe_amount(low_values.min()) if not low_values.empty else None
        year_high = safe_amount(high_values.max()) if not high_values.empty else None
        if price is None or price <= 0:
            print(f"YAHOO ONGELDIGE KOERS: {ticker} ({yahoo_symbol})")
            return None

        last_index = close_values.index[-1]
        timestamp = last_index.isoformat() if hasattr(last_index, "isoformat") else str(last_index)
        yahoo_currency = get_yahoo_currency(yahoo_symbol)
        return {
            "price": price, "yearLow": year_low, "yearHigh": year_high,
            "timestamp": timestamp, "symbol": yahoo_symbol,
            "currency": yahoo_currency
        }
    except Exception as error:
        print(f"YAHOO FOUT {ticker} ({yahoo_symbol}): {error}")
        return None


# --------------------------------------------------
# KOERSWAARSCHUWINGEN
# --------------------------------------------------

def build_price_alerts():
    print("\n--------------------------------")
    print("START KOERSBEWAKING")
    print("--------------------------------")

    checked_at = datetime.now(timezone.utc).isoformat()
    results, alerts, unavailable = [], [], []
    currency_issues = []

    cost_data = load_json(AVERAGE_COSTS_FILE)
    cost_holdings = cost_data.get("holdings", {}) if isinstance(cost_data, dict) else {}

    if not cost_holdings:
        print("KOERSBEWAKING: geen aankoopprijzen in average_costs.json.")
    else:
        print(f"Aankoopprijzen gevonden: {len(cost_holdings)}")
        print("Koersbron: Yahoo Finance")

        for ticker, details in cost_holdings.items():
            if not isinstance(details, dict):
                unavailable.append(ticker)
                results.append({"ticker": ticker, "status": "invalid_cost_entry"})
                print(f"ONGELDIGE POSITIE IN average_costs.json: {ticker}")
                continue

            yahoo_symbol = YAHOO_SYMBOLS.get(ticker, ticker)
            currency = details.get("currency", "Onbekend")
            average_cost = safe_amount(details.get("average_cost"))
            quote = get_yahoo_quote(ticker, yahoo_symbol)

            if not quote:
                unavailable.append(ticker)
                results.append({
                    "ticker": ticker, "yahoo_symbol": yahoo_symbol,
                    "currency": currency, "average_cost": average_cost,
                    "current_price": None, "year_low": None, "year_high": None,
                    "status": "quote_unavailable"
                })
                continue

            price = safe_amount(quote.get("price"))
            year_low = safe_amount(quote.get("yearLow"))
            year_high = safe_amount(quote.get("yearHigh"))
            yahoo_currency = normalize_currency(quote.get("currency"))
            cost_currency = normalize_currency(currency)

            if price is None or price <= 0:
                unavailable.append(ticker)
                results.append({
                    "ticker": ticker, "yahoo_symbol": yahoo_symbol,
                    "currency": currency, "current_price": price,
                    "year_low": year_low, "year_high": year_high,
                    "status": "invalid_quote"
                })
                continue

            # De 52-weeks-afstand gebruikt uitsluitend Yahoo-koersdata.
            # Deze controle blijft dus geldig, ook als aankoopvaluta niet matcht.
            low_distance_percent = (
                (price - year_low) / year_low * 100
                if year_low is not None and year_low > 0 else None
            )

            currency_matches = bool(
                yahoo_currency and cost_currency and yahoo_currency == cost_currency
            )
            cost_is_valid = average_cost is not None and average_cost > 0

            result = {
                "ticker": ticker,
                "yahoo_symbol": yahoo_symbol,
                "currency": currency,
                "yahoo_currency": yahoo_currency,
                "average_cost": average_cost,
                "current_price": price,
                "year_low": year_low,
                "year_high": year_high,
                "distance_from_year_low_percent": (
                    round(low_distance_percent, 2)
                    if low_distance_percent is not None else None
                ),
                "quote_timestamp": quote.get("timestamp"),
                "checked_at": checked_at
            }

            # Alleen aankoopprijsvergelijking bij geldige aankoopprijs én gelijke valuta.
            if currency_matches and cost_is_valid:
                difference = price - average_cost
                difference_percent = difference / average_cost * 100
                result.update({
                    "difference": round(difference, 4),
                    "difference_percent": round(difference_percent, 2),
                    "status": "ok"
                })
                if price < average_cost:
                    alerts.append({
                        "ticker": ticker, "type": "below_average_cost",
                        "date": TODAY.isoformat(), "price": price,
                        "average_cost": average_cost, "currency": yahoo_currency,
                        "difference_percent": round(difference_percent, 2)
                    })
            else:
                if not currency_matches:
                    status = "currency_unknown" if not yahoo_currency or not cost_currency else "currency_mismatch"
                    currency_issues.append({
                        "ticker": ticker, "cost_currency": currency,
                        "yahoo_currency": yahoo_currency, "status": status
                    })
                    print(
                        f"VALUTA NIET GELIJK: {ticker} | aankoop={currency} | "
                        f"Yahoo={yahoo_currency or 'onbekend'}; aankoopprijs-alert overgeslagen."
                    )
                if not cost_is_valid:
                    status = "invalid_average_cost"
                    print(f"ONGELDIGE GEMIDDELDE AANKOOPPRIJS: {ticker}")
                result["status"] = status if not currency_matches or not cost_is_valid else "ok"

            # 52-weeks-waarschuwing onafhankelijk van aankoopvaluta.
            if (
                low_distance_percent is not None
                and 0 <= low_distance_percent <= PRICE_NEAR_LOW_PERCENT
            ):
                alerts.append({
                    "ticker": ticker, "type": "near_52_week_low",
                    "date": TODAY.isoformat(), "price": price,
                    "year_low": year_low, "currency": yahoo_currency or "Yahoo-valuta onbekend",
                    "distance_percent": round(low_distance_percent, 2)
                })

            results.append(result)
            print(
                f"{ticker}: koers {price:.4f} {yahoo_currency or 'valuta onbekend'} | "
                f"52-weeks laag {year_low if year_low is not None else 'onbekend'} | "
                f"status {result['status']}"
            )
            time.sleep(0.15)

    write_json(PRICE_ALERTS_JSON, {
        "checked_at": checked_at,
        "near_52_week_low_threshold_percent": PRICE_NEAR_LOW_PERCENT,
        "price_source": "Yahoo Finance",
        "currency_check": "Average-cost alerts require matching verified currencies; 52-week-low alerts use Yahoo data only",
        "status": "partial" if unavailable or currency_issues else "ok",
        "unavailable_tickers": unavailable,
        "currency_issues": currency_issues,
        "results": results,
        "alerts": alerts
    })

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = make_calendar_header("Koerswaarschuwingen", "-//Price Alerts//EN")
    for alert in alerts:
        ticker = alert["ticker"]
        if alert["type"] == "below_average_cost":
            summary = f"ROOD: {ticker} onder aankoopprijs"
            description = (
                f"Actuele koers: {alert['price']:.4f} {alert['currency']}\n"
                f"Gemiddelde aankoopprijs: {alert['average_cost']:.4f} {alert['currency']}\n"
                f"Verschil: {alert['difference_percent']:.2f}%"
            )
        else:
            summary = f"ORANJE: {ticker} nabij 52-weeks laag"
            description = (
                f"Actuele koers: {alert['price']:.4f} {alert['currency']}\n"
                f"52-weeks laag: {alert['year_low']:.4f} {alert['currency']}\n"
                f"Boven 52-weeks laag: {alert['distance_percent']:.2f}%"
            )
        uid = f"{ticker}-{alert['type']}@price-alerts"
        add_ics_event(lines, uid, TODAY, summary, description, stamp)

    if not alerts:
        print("Geen actieve koerswaarschuwingen; lege koersagenda wordt aangemaakt.")
    lines.append("END:VCALENDAR")
    write_ics(PRICE_ALERTS_ICS, lines)

    print("\nKOERSBEWAKING KLAAR")
    print(f"Koersen verwerkt: {len(results) - len(unavailable)}")
    print(f"Niet beschikbare tickers: {len(unavailable)}")
    print(f"Valutaproblemen: {len(currency_issues)}")
    print(f"Waarschuwingen: {len(alerts)}")
    print(f"JSON: {PRICE_ALERTS_JSON}")
    print(f"Agenda: {PRICE_ALERTS_ICS}")


# --------------------------------------------------
# HOOFDPROGRAMMA
# --------------------------------------------------

if __name__ == "__main__":
    build_dividend_calendar()
    build_price_alerts()
