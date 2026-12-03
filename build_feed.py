
import json
import os
import time
import requests

from datetime import date, timedelta, datetime, timezone
from pathlib import Path

# --------------------------------------------------
# INSTELLINGEN
# --------------------------------------------------

FMP_API_KEY = os.environ.get("FMP_API_KEY")
AV_API_KEY = os.environ.get("ALPHA_VANTAGE_API_KEY")

if not FMP_API_KEY:
    raise SystemExit("Missing FMP_API_KEY GitHub secret")

if not AV_API_KEY:
    raise SystemExit("Missing ALPHA_VANTAGE_API_KEY")

cfg = json.loads(Path("portfolio.json").read_text(encoding="utf-8"))

holdings = dict(cfg["holdings"])

if cfg.get("include_watchlist"):
    for ticker in cfg.get("watchlist", []):
        holdings.setdefault(ticker, 0.0)

start = date.today()
end = start + timedelta(days=400)

all_events = []
event_uids = set()
errors = []
empty_tickers = []
successful_tickers = 0
mexico_events_count = 0

av_blocked = False


# --------------------------------------------------
# VALUTA
# --------------------------------------------------

def currency_for_ticker(ticker):
    if ticker.upper().endswith(".MX"):
        return "MXN"
    return cfg.get("currency", "USD")


# --------------------------------------------------
# DATUM EN BEDRAG
# --------------------------------------------------

def safe_date(value):
    if value is None:
        return None

    value = str(value).strip()

    if value.lower() in ("", "none", "null", "nan"):
        return None

    try:
        return date.fromisoformat(value[:10])
    except (ValueError, TypeError):
        print(f"SKIPPED INVALID DATE: {value}")
        return None


def safe_amount(value):
    try:
        return float(value or 0)
    except (ValueError, TypeError):
        return 0.0


# --------------------------------------------------
# ICS HULPFUNCTIES
# --------------------------------------------------

def ics_escape(value):
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace(";", r"\;")
        .replace(",", r"\,")
        .replace("\n", r"\n")
    )


def add_event(uid, day, summary, description):
    if uid in event_uids:
        return False

    event_uids.add(uid)

    all_events.extend([
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        f"DTSTART;VALUE=DATE:{day.strftime('%Y%m%d')}",
        f"SUMMARY:{ics_escape(summary)}",
        f"DESCRIPTION:{ics_escape(description)}",
        "END:VEVENT"
    ])

    return True


# --------------------------------------------------
# AMERIKAANSE DIVIDENDEN VERWERKEN
# --------------------------------------------------

def add_dividend_records(ticker, shares, rows, source):
    events_before = len(event_uids)
    currency = currency_for_ticker(ticker)

    for row in rows:

        if source == "FMP":
            ex_date = row.get("date")
            pay_date = row.get("paymentDate")
            amount = safe_amount(row.get("dividend"))
        else:
            ex_date = row.get("ex_dividend_date")
            pay_date = row.get("payment_date")
            amount = safe_amount(row.get("amount"))

        if amount <= 0:
            continue

        gross = shares * amount

        ex_day = safe_date(ex_date)

        if ex_day and start <= ex_day <= end:
            add_event(
                f"{ticker}-{ex_day}-ex@dividend-calendar",
                ex_day,
                f"{ticker}: ex-dividend",
                f"Shares: {shares}; "
                f"dividend/share: {amount:.6f}; "
                f"estimated gross: {gross:.2f} {currency}; "
                f"Source: {source}."
            )

        pay_day = safe_date(pay_date)

        if pay_day and start <= pay_day <= end:
            add_event(
                f"{ticker}-{pay_day}-pay@dividend-calendar",
                pay_day,
                f"{ticker}: expected dividend payment",
                f"Shares: {shares}; "
                f"dividend/share: {amount:.6f}; "
                f"estimated gross: {gross:.2f} {currency}; "
                f"Source: {source}. Verify with broker."
            )

    return len(event_uids) - events_before


# --------------------------------------------------
# FMP
# --------------------------------------------------

def get_fmp_dividends(ticker):
    response = requests.get(
        "https://financialmodelingprep.com/stable/dividends",
        params={
            "symbol": ticker,
            "apikey": FMP_API_KEY
        },
        timeout=30
    )

    response.raise_for_status()
    rows = response.json()

    if not isinstance(rows, list):
        raise ValueError(
            f"Unexpected FMP response: {str(rows)[:200]}"
        )

    return rows


# --------------------------------------------------
# ALPHA VANTAGE
# --------------------------------------------------

def get_alpha_vantage_dividends(ticker):
    time.sleep(1.2)

    response = requests.get(
        "https://www.alphavantage.co/query",
        params={
            "function": "DIVIDENDS",
            "symbol": ticker,
            "apikey": AV_API_KEY
        },
        timeout=30
    )

    response.raise_for_status()
    data = response.json()

    if not isinstance(data, dict):
        raise ValueError("Unexpected Alpha Vantage response")

    if "Error Message" in data:
        raise ValueError(data["Error Message"])

    if "Note" in data or "Information" in data:
        raise ValueError(
            data.get("Note") or data.get("Information")
        )

    rows = data.get("data")

    if not isinstance(rows, list):
        raise ValueError(
            f"No dividend data returned: {str(data)[:200]}"
        )

    return rows


# --------------------------------------------------
# AMERIKAANSE AANDELEN OPHALEN
# --------------------------------------------------

for ticker, shares in holdings.items():

    print(f"\nCHECK TICKER: {ticker}")

    if ticker.upper().endswith(".MX"):
        print("MEXICO: handled through mexico_dividends.json")
        continue

    ticker_events = 0
    fmp_error = None

    print(f"Currency: {currency_for_ticker(ticker)}")

    try:
        fmp_rows = get_fmp_dividends(ticker)

        print(f"FMP: {ticker} - {len(fmp_rows)} records")

        ticker_events = add_dividend_records(
            ticker, shares, fmp_rows, "FMP"
        )

        if ticker_events > 0:
            print(f"SUCCESS: {ticker} via FMP")

    except Exception as exc:
        fmp_error = str(exc)
        print(f"FMP WARNING: {ticker}: {fmp_error}")

    if ticker_events == 0:

        if av_blocked:
            print(f"SKIPPED ALPHA VANTAGE: {ticker}")
            errors.append(
                f"{ticker}: Alpha Vantage daily limit reached"
            )

        else:
            print(f"Trying Alpha Vantage for {ticker}")

            try:
                av_rows = get_alpha_vantage_dividends(ticker)

                print(
                    f"ALPHA VANTAGE: {ticker} - {len(av_rows)} records"
                )

                ticker_events = add_dividend_records(
                    ticker, shares, av_rows, "Alpha Vantage"
                )

                if ticker_events > 0:
                    print(f"SUCCESS: {ticker} via Alpha Vantage")
                else:
                    print(f"NO FUTURE EVENTS: {ticker}")
                    empty_tickers.append(ticker)

            except Exception as exc:
                error_message = str(exc)

                errors.append(
                    f"{ticker}: FMP: {fmp_error}; "
                    f"Alpha Vantage: {error_message}"
                )

                print(f"WARNING: {ticker}: {error_message}")

                lower_error = error_message.lower()

                if any(word in lower_error for word in (
                    "rate limit",
                    "call frequency",
                    "25 requests",
                    "25 api",
                    "limit of 25",
                    "standard api rate limit"
                )):
                    av_blocked = True
                    print("ALPHA VANTAGE DAILY LIMIT DETECTED")

    if ticker_events > 0:
        successful_tickers += 1


# --------------------------------------------------
# MEXICAANSE DIVIDENDEN INLEZEN
# --------------------------------------------------

mexico_file = Path("mexico_dividends.json")

if not mexico_file.exists():
    raise SystemExit("ERROR: mexico_dividends.json not found")

mexico_cfg = json.loads(
    mexico_file.read_text(encoding="utf-8")
)

mexico_holdings = mexico_cfg.get("holdings", {})

for event in mexico_cfg.get("events", []):

    ticker = event["ticker"]

    # Aantallen automatisch uit mexico_dividends.json halen
    shares = safe_amount(mexico_holdings.get(ticker, 0))

    amount = safe_amount(event.get("dividend_per_share"))
    currency = event.get("currency", "MXN")

    if shares <= 0 or amount <= 0:
        print(f"SKIPPED MEXICO: {ticker} - invalid shares or amount")
        continue

    gross = shares * amount

    ex_day = safe_date(event.get("ex_date"))
    pay_day = safe_date(event.get("payment_date"))

    print(f"\nMEXICO TICKER: {ticker}")
    print(f"Shares: {shares}")
    print(f"Estimated gross: {gross:.2f} {currency}")

    if ex_day and start <= ex_day <= end:

        added = add_event(
            f"{ticker}-{ex_day}-ex-mx@dividend-calendar",
            ex_day,
            f"{ticker}: ex-dividend",
            f"Shares: {shares}; "
            f"dividend/share: {amount:.6f}; "
            f"estimated gross: {gross:.2f} {currency}; "
            f"Date status: {event.get('ex_date_status', 'unverified')}; "
            f"Source: {event.get('source', 'unverified')}."
        )

        if added:
            mexico_events_count += 1

    if pay_day and start <= pay_day <= end:

        added = add_event(
            f"{ticker}-{pay_day}-pay-mx@dividend-calendar",
            pay_day,
            f"{ticker}: expected dividend payment",
            f"Shares: {shares}; "
            f"dividend/share: {amount:.6f}; "
            f"estimated gross: {gross:.2f} {currency}; "
            f"Date status: {event.get('payment_date_status', 'unverified')}; "
            f"Source: {event.get('source', 'unverified')}."
        )

        if added:
            mexico_events_count += 1

print(f"\nMexican calendar events added: {mexico_events_count}")


# --------------------------------------------------
# KALENDER OPBOUWEN
# --------------------------------------------------

if not all_events:
    raise SystemExit(
        "No dividend events returned. "
        "Existing calendar was not overwritten."
    )

calendar = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Dividend Calendar//EN",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH"
] + all_events + ["END:VCALENDAR"]

Path("docs").mkdir(parents=True, exist_ok=True)

Path("docs/dividend.ics").write_text(
    "\r\n".join(calendar) + "\r\n",
    encoding="utf-8"
)


# --------------------------------------------------
# RESULTAAT
# --------------------------------------------------

print("\n--------------------------------")
print("DIVIDEND CALENDAR UPDATE")
print("--------------------------------")

print(f"Tickers checked: {len(holdings)}")
print(f"Tickers with future events: {successful_tickers}")
print(f"Mexican calendar events: {mexico_events_count}")
print(f"Tickers without future events: {empty_tickers}")
print(f"Calendar events: {len(all_events) // 7}")

if av_blocked:
    print("WARNING: Alpha Vantage daily limit reached.")

if errors:
    print("\nWARNING: Some tickers could not be refreshed:")
    for error in errors:
        print(error)

print("\nWrote docs/dividend.ics")
