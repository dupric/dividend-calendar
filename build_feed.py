
import json
import os
import time
import requests

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# --------------------------------------------------
# INSTELLINGEN
# --------------------------------------------------

FMP_API_KEY = os.environ.get("FMP_API_KEY")
AV_API_KEY = os.environ.get("ALPHA_VANTAGE_API_KEY")

if not FMP_API_KEY:
    raise SystemExit("Missing FMP_API_KEY GitHub secret")

if not AV_API_KEY:
    raise SystemExit("Missing ALPHA_VANTAGE_API_KEY GitHub secret")

PORTFOLIO_FILE = Path("portfolio.json")
MEXICO_FILE = Path("mexico_dividends.json")
OUTPUT_FILE = Path("docs/dividend.ics")

START_DATE = date.today()
END_DATE = START_DATE + timedelta(days=400)

# --------------------------------------------------
# HULPFUNCTIES
# --------------------------------------------------

def safe_amount(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def safe_date(value):
    if not value:
        return None

    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def ics_escape(value):
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def future_date(value):
    return value and START_DATE <= value <= END_DATE


# --------------------------------------------------
# PORTFOLIO LADEN
# --------------------------------------------------

cfg = json.loads(PORTFOLIO_FILE.read_text(encoding="utf-8"))

owned_holdings = {
    ticker: safe_amount(shares)
    for ticker, shares in cfg.get("holdings", {}).items()
}

watchlist = cfg.get("watchlist", [])

holdings = dict(owned_holdings)

for ticker in watchlist:
    holdings.setdefault(ticker, 0.0)

watchlist_only = {
    ticker for ticker in watchlist
    if safe_amount(owned_holdings.get(ticker, 0)) <= 0
}

print("PORTFOLIO TICKERS:", len(owned_holdings))
print("WATCHLIST TICKERS:", len(watchlist))
print("WATCHLIST ONLY:", sorted(watchlist_only))


# --------------------------------------------------
# DIVIDENDGEGEVENS OPSLAAN
# --------------------------------------------------

all_events = []
successful_tickers = 0


def add_event(
    ticker,
    shares,
    dividend,
    event_date,
    event_type,
    currency,
    source,
    watchlist_item=False,
    status="estimated"
):

    if not future_date(event_date):
        return

    gross = shares * dividend

    if watchlist_item:
        label = "WATCHLIST - not owned"
        marker = "🔵 WATCHLIST"
        gross = 0.0

    elif str(status).lower() == "official":
        label = "OFFICIAL - confirmed"
        marker = "🟢 OFFICIEEL"

    else:
        label = "ESTIMATED - not confirmed"
        marker = "🟠 GESCHAT"

    if event_type == "ex":
        event_description = "ex-dividend"
    else:
        event_description = "expected dividend payment"

    summary = f"{marker} | {ticker}: {event_description}"

    description = (
        f"Status: {label}; "
        f"Shares: {shares}; "
        f"Dividend/share: {dividend:.6f}; "
        f"Estimated gross: {gross:.2f} {currency}; "
        f"Date status: {status}; "
        f"Source: {source}"
    )

    all_events.append({
        "uid": f"{ticker}-{event_date.isoformat()}-{event_type}",
        "date": event_date,
        "summary": summary,
        "description": description
    })


# --------------------------------------------------
# FINANCIAL MODELING PREP
# --------------------------------------------------

def get_fmp_events(ticker, shares, watchlist_item):

    print(f"CHECK FMP: {ticker}")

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
        raise ValueError(f"Unexpected FMP response for {ticker}")

    found = 0

    for row in rows:

        dividend = safe_amount(row.get("dividend"))

        ex_date = safe_date(
            row.get("date") or row.get("exDate")
        )

        payment_date = safe_date(
            row.get("paymentDate") or row.get("payment_date")
        )

        if dividend <= 0:
            continue

        if future_date(ex_date):
            add_event(
                ticker,
                shares,
                dividend,
                ex_date,
                "ex",
                "USD",
                "FMP",
                watchlist_item,
                "estimated"
            )
            found += 1

        if future_date(payment_date):
            add_event(
                ticker,
                shares,
                dividend,
                payment_date,
                "pay",
                "USD",
                "FMP",
                watchlist_item,
                "estimated"
            )
            found += 1

    return found


# --------------------------------------------------
# ALPHA VANTAGE
# --------------------------------------------------

def get_alpha_vantage_events(ticker, shares, watchlist_item):

    print(f"Trying Alpha Vantage for {ticker}")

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

    if "Note" in data or "Information" in data:
        print(f"ALPHA VANTAGE LIMIT: {ticker}")
        return 0

    rows = data.get("data", [])

    if not isinstance(rows, list):
        print(f"Unexpected Alpha Vantage response: {ticker}")
        return 0

    found = 0

    for row in rows:

        dividend = safe_amount(row.get("amount"))

        ex_date = safe_date(row.get("ex_dividend_date"))
        payment_date = safe_date(row.get("payment_date"))

        if dividend <= 0:
            continue

        if future_date(ex_date):
            add_event(
                ticker,
                shares,
                dividend,
                ex_date,
                "ex",
                "USD",
                "Alpha Vantage",
                watchlist_item,
                "estimated"
            )
            found += 1

        if future_date(payment_date):
            add_event(
                ticker,
                shares,
                dividend,
                payment_date,
                "pay",
                "USD",
                "Alpha Vantage",
                watchlist_item,
                "estimated"
            )
            found += 1

    return found


# --------------------------------------------------
# AMERIKAANSE AANDELEN
# --------------------------------------------------

for ticker, shares in holdings.items():

    if ticker.endswith(".MX"):
        continue

    watchlist_item = ticker in watchlist_only

    try:

        count = get_fmp_events(
            ticker,
            shares,
            watchlist_item
        )

        if count == 0:
            count = get_alpha_vantage_events(
                ticker,
                shares,
                watchlist_item
            )

        if count > 0:
            successful_tickers += 1
            print(f"EVENTS FOUND: {ticker}: {count}")
        else:
            print(f"NO FUTURE EVENTS: {ticker}")

    except Exception as error:

        print(f"ERROR {ticker}: {error}")

        try:

            count = get_alpha_vantage_events(
                ticker,
                shares,
                watchlist_item
            )

            if count > 0:
                successful_tickers += 1

        except Exception as fallback_error:

            print(
                f"ALPHA VANTAGE ERROR "
                f"{ticker}: {fallback_error}"
            )


# --------------------------------------------------
# MEXICAANSE DIVIDENDEN
# --------------------------------------------------

if MEXICO_FILE.exists():

    mexico_cfg = json.loads(
        MEXICO_FILE.read_text(encoding="utf-8")
    )

    mexico_holdings = mexico_cfg.get("holdings", {})

    for event in mexico_cfg.get("events", []):

        ticker = event["ticker"]

        shares = safe_amount(
            mexico_holdings.get(ticker, 0)
        )

        dividend = safe_amount(
            event.get("dividend_per_share")
        )

        currency = event.get("currency", "MXN")
        source = event.get("source", "Manual")

        if dividend <= 0 or shares <= 0:
            continue

        ex_date = safe_date(event.get("ex_date"))
        payment_date = safe_date(event.get("payment_date"))

        if ex_date:
            add_event(
                ticker,
                shares,
                dividend,
                ex_date,
                "ex",
                currency,
                source,
                status=event.get(
                    "ex_date_status",
                    "estimated"
                )
            )

        if payment_date:
            add_event(
                ticker,
                shares,
                dividend,
                payment_date,
                "pay",
                currency,
                source,
                status=event.get(
                    "payment_date_status",
                    "estimated"
                )
            )


# --------------------------------------------------
# DUBBELE GEBEURTENISSEN VERWIJDEREN
# --------------------------------------------------

unique_events = {}

for event in all_events:
    unique_events[event["uid"]] = event

all_events = sorted(
    unique_events.values(),
    key=lambda event: event["date"]
)


# --------------------------------------------------
# ICS-KALENDER MAKEN
# --------------------------------------------------

if not all_events:
    raise SystemExit(
        "No calendar events found. Existing calendar was not changed."
    )

OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

ics = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Dividend Calendar//EN",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH"
]

for event in all_events:

    event_date = event["date"].strftime("%Y%m%d")

    ics.extend([
        "BEGIN:VEVENT",
        f"UID:{ics_escape(event['uid'])}@dividend-calendar",
        f"DTSTAMP:{now}",
        f"DTSTART;VALUE=DATE:{event_date}",
        f"SUMMARY:{ics_escape(event['summary'])}",
        f"DESCRIPTION:{ics_escape(event['description'])}",
        "END:VEVENT"
    ])

ics.append("END:VCALENDAR")

OUTPUT_FILE.write_text(
    "\r\n".join(ics) + "\r\n",
    encoding="utf-8"
)


# --------------------------------------------------
# RESULTAAT
# --------------------------------------------------

watchlist_events = sum(
    1 for event in all_events
    if "WATCHLIST" in event["summary"]
)

official_events = sum(
    1 for event in all_events
    if "OFFICIEEL" in event["summary"]
)

estimated_events = sum(
    1 for event in all_events
    if "GESCHAT" in event["summary"]
)

portfolio_events = len(all_events) - watchlist_events

print("--------------------------------")
print("DIVIDEND CALENDAR UPDATED")
print("--------------------------------")
print("Portfolio events:", portfolio_events)
print("Official events:", official_events)
print("Estimated events:", estimated_events)
print("Watchlist events:", watchlist_events)
print("Total events:", len(all_events))
print("Successful US tickers:", successful_tickers)
print("Output:", OUTPUT_FILE)
