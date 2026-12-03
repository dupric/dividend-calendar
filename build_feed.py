
import json
import os
import requests
from datetime import date, timedelta, datetime, timezone
from pathlib import Path

# --------------------------------------------------
# INSTELLINGEN
# --------------------------------------------------

API_KEY = os.environ.get("FMP_API_KEY")

if not API_KEY:
    raise SystemExit("Missing FMP_API_KEY GitHub secret")

cfg = json.loads(Path("portfolio.json").read_text())
holdings = dict(cfg["holdings"])

# Neem toekomstige aankopen uit de watchlist mee
if cfg.get("include_watchlist"):
    for ticker in cfg.get("watchlist", []):
        holdings.setdefault(ticker, 0.0)

start = date.today()
end = start + timedelta(days=400)

all_events = []
errors = []
successful_tickers = 0
empty_tickers = []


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
    all_events.extend([
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        f"DTSTART;VALUE=DATE:{day.strftime('%Y%m%d')}",
        f"SUMMARY:{ics_escape(summary)}",
        f"DESCRIPTION:{ics_escape(description)}",
        "END:VEVENT"
    ])


# --------------------------------------------------
# HANDMATIGE MAIN DIVIDENDEN
# LET OP: DATUMS EN BEDRAGEN NOG VERIFIËREN
# --------------------------------------------------

def add_main_dividends(shares):

    manual_dividends = [
        ("2026-12-08", "2026-12-15", 0.265),
        ("2026-12-18", "2026-12-28", 0.300),
        ("2027-01-08", "2027-01-15", 0.270),
        ("2027-02-05", "2027-02-12", 0.270),
        ("2027-03-08", "2027-03-15", 0.270),
    ]

    for ex_date, pay_date, amount in manual_dividends:

        ex_day = date.fromisoformat(ex_date)
        pay_day = date.fromisoformat(pay_date)
        gross = shares * amount

        if start <= ex_day <= end:
            add_event(
                f"MAIN-{ex_date}-ex@dividend-calendar",
                ex_day,
                "MAIN: ex-dividend",
                f"Shares: {shares}; "
                f"dividend/share: {amount:.3f}; "
                f"estimated gross: {gross:.2f} USD. "
                "Manual data; verify with Main Street Capital."
            )

        if start <= pay_day <= end:
            add_event(
                f"MAIN-{pay_date}-pay@dividend-calendar",
                pay_day,
                "MAIN: expected dividend payment",
                f"Shares: {shares}; "
                f"dividend/share: {amount:.3f}; "
                f"estimated gross: {gross:.2f} USD. "
                "Manual data; verify with Main Street Capital."
            )


# --------------------------------------------------
# DIVIDENDGEGEVENS OPHALEN
# --------------------------------------------------

for ticker, shares in holdings.items():

    print(f"CHECK TICKER: {ticker}")

    try:

        response = requests.get(
            "https://financialmodelingprep.com/stable/dividends",
            params={
                "symbol": ticker,
                "apikey": API_KEY
            },
            timeout=30
        )

        response.raise_for_status()

        rows = response.json()

        if not isinstance(rows, list):
            raise ValueError(
                f"Unexpected API response: {str(rows)[:200]}"
            )

        print(
            f"CHECK TICKER: {ticker} - "
            f"FMP records: {len(rows)}"
        )

        # MAIN fallback bij lege FMP-resultaten
        if ticker == "MAIN" and len(rows) == 0:

            print(
                "FMP returned no MAIN records; "
                "using manual fallback."
            )

            add_main_dividends(shares)
            continue

        if len(rows) == 0:
            empty_tickers.append(ticker)

        successful_tickers += 1

        for row in rows:

            ex_date = row.get("date")
            pay_date = row.get("paymentDate")
            amount = float(row.get("dividend") or 0)

            # EX-DIVIDENDDATUM

            if ex_date:

                d = date.fromisoformat(ex_date[:10])

                if start <= d <= end:

                    gross = shares * amount

                    add_event(
                        f"{ticker}-{ex_date}-ex@dividend-calendar",
                        d,
                        f"{ticker}: ex-dividend",
                        f"Shares: {shares}; "
                        f"dividend/share: {amount:.6f}; "
                        f"estimated gross: {gross:.2f} "
                        f"{cfg.get('currency', 'USD')}. "
                        "Source: FMP."
                    )

            # BETAALDATUM

            if pay_date:

                d = date.fromisoformat(pay_date[:10])

                if start <= d <= end:

                    gross = shares * amount

                    add_event(
                        f"{ticker}-{pay_date}-pay@dividend-calendar",
                        d,
                        f"{ticker}: expected dividend payment",
                        f"Shares: {shares}; "
                        f"dividend/share: {amount:.6f}; "
                        f"estimated gross: {gross:.2f} "
                        f"{cfg.get('currency', 'USD')}. "
                        "Verify payment date with broker."
                    )

    except Exception as exc:

        errors.append(f"{ticker}: {exc}")

        print(
            f"WARNING: {ticker} could not be refreshed: {exc}"
        )

        # MAIN fallback bij API-fout
        if ticker == "MAIN":

            print("Using manual MAIN dividend fallback.")

            add_main_dividends(shares)


# --------------------------------------------------
# KALENDER OPBOUWEN
# --------------------------------------------------

if not all_events:

    raise SystemExit(
        "No dividend events returned; "
        "refusing to overwrite calendar. "
        + "; ".join(errors)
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

print("--------------------------------")
print("DIVIDEND CALENDAR UPDATE")
print("--------------------------------")

print(f"Tickers checked: {len(holdings)}")
print(f"Tickers with API response: {successful_tickers}")
print(f"Tickers with empty response: {empty_tickers}")
print(f"Calendar events: {len(all_events) // 7}")

if errors:

    print("WARNING: Some tickers could not be refreshed:")

    for error in errors:
        print(error)

else:

    print("All tickers refreshed without API errors.")

print("Wrote docs/dividend.ics")
