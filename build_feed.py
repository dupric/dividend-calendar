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

PORTFOLIO_FILE = Path("portfolio.json")
MEXICO_FILE = Path("mexico_dividends.json")
EUROPE_FILE = Path("european_dividends.json")
JAPAN_FILE = Path("japan_dividends.json")

AVERAGE_COSTS_FILE = Path("average_costs.json")

OUTPUT_FILE = Path("docs/dividend.ics")
PRICE_ALERTS_JSON = Path("docs/price-alerts.json")
PRICE_ALERTS_ICS = Path("docs/price-alerts.ics")

PRICE_NEAR_LOW_PERCENT = 5.0

TODAY = date.today()
END_DATE = TODAY + timedelta(days=400)

TIMEOUT = 30


# --------------------------------------------------
# HULPFUNCTIES
# --------------------------------------------------

def safe_date(value):
    if not value:
        return None

    try:
        return datetime.strptime(
            str(value)[:10], "%Y-%m-%d"
        ).date()
    except (ValueError, TypeError):
        return None


def safe_amount(value):
    try:
        if value is None:
            return None
        return float(value)
    except (ValueError, TypeError):
        return None


def ics_escape(value):
    value = str(value)
    value = value.replace("\\", "\\\\")
    value = value.replace(";", "\\;")
    value = value.replace(",", "\\,")
    value = value.replace("\n", "\\n")
    return value


def load_json(path):
    if not path.exists():
        print(f"BESTAND ONTBREEKT: {path}")
        return {}

    try:
        return json.loads(
            path.read_text(encoding="utf-8")
        )
    except Exception as error:
        print(f"FOUT BIJ LEZEN {path}: {error}")
        return {}


def future_date(event_date):
    return (
        event_date is not None
        and TODAY <= event_date <= END_DATE
    )


# --------------------------------------------------
# MBG AUTOMATISCH BIJWERKEN VIA FMP
# --------------------------------------------------

def update_mbg_from_api(europe_file):

    if not FMP_API_KEY:
        print("MBG: FMP API key ontbreekt. Schatting behouden.")
        return

    print("\nMBG: controleren op nieuwe dividendgegevens...")

    try:
        response = requests.get(
            "https://financialmodelingprep.com/stable/dividends",
            params={
                "symbol": "MBG.DE",
                "apikey": FMP_API_KEY
            },
            timeout=TIMEOUT
        )

        response.raise_for_status()
        rows = response.json()

        if not isinstance(rows, list):
            print("MBG: ongeldig API-antwoord.")
            return

        candidates = []

        for row in rows:

            payment_date = safe_date(
                row.get("paymentDate")
            )

            dividend = safe_amount(
                row.get("dividend")
            )

            if (
                payment_date
                and payment_date >= TODAY
                and dividend is not None
                and dividend > 0
            ):
                candidates.append({
                    "payment_date": payment_date,
                    "dividend": dividend,
                    "ex_date": row.get("date")
                })

        if not candidates:
            print("MBG: nog geen nieuwe toekomstige betaling.")
            print("MBG: bestaande schatting behouden.")
            return

        event = min(
            candidates,
            key=lambda item: item["payment_date"]
        )

        data = load_json(europe_file)

        if "MBG" not in data.get("holdings", {}):
            print("MBG: positie ontbreekt in Europees JSON-bestand.")
            return

        mbg = data["holdings"]["MBG"]

        # Dit veld bevat het bedrag van de gevonden uitkering.
        # De regionale kalender gebruikt api_dividend_per_share
        # wanneer api_status gelijk is aan API.
        mbg["api_dividend_per_share"] = event["dividend"]
        mbg["next_dividend_date"] = (
            event["payment_date"].isoformat()
        )

        mbg["api_status"] = "API"
        mbg["api_ex_date"] = event["ex_date"]
        mbg["api_payment_date"] = (
            event["payment_date"].isoformat()
        )

        europe_file.write_text(
            json.dumps(
                data,
                indent=2,
                ensure_ascii=False
            ),
            encoding="utf-8"
        )

        print("MBG: gegevens automatisch bijgewerkt.")
        print(
            f"Dividend per aandeel: "
            f"EUR {event['dividend']:.4f}"
        )
        print(
            f"Betaaldatum: {event['payment_date']}"
        )

    except Exception as error:
        print(f"MBG API WARNING: {error}")
        print("MBG: bestaande gegevens behouden.")


# --------------------------------------------------
# PORTFOLIO LADEN
# --------------------------------------------------

portfolio = load_json(PORTFOLIO_FILE)

holdings = portfolio.get("holdings", {})
watchlist = portfolio.get("watchlist", [])

all_holdings = dict(holdings)

for ticker in watchlist:
    all_holdings.setdefault(ticker, 0)


# --------------------------------------------------
# AGENDA-EVENEMENTEN
# --------------------------------------------------

events = []
event_uids = set()

counts = {
    "official": 0,
    "estimated": 0,
    "watchlist": 0
}


def add_event(
    ticker,
    shares,
    event_date,
    event_type,
    currency,
    source,
    dividend_per_share=None,
    status="estimated",
    watchlist_item=False,
    extra_description=None
):

    if not future_date(event_date):
        return

    uid = (
        f"{ticker}-{event_date}-{event_type}"
        "@dividend-calendar"
    )

    if uid in event_uids:
        return

    event_uids.add(uid)

    if watchlist_item:
        status = "watchlist"
        marker = "🔵 WATCHLIST"
        counts["watchlist"] += 1

    elif str(status).lower() == "official":
        marker = "🟢 OFFICIEEL"
        counts["official"] += 1

    else:
        status = "estimated"
        marker = "🟠 GESCHAT"
        counts["estimated"] += 1

    dividend_per_share = safe_amount(
        dividend_per_share
    )

    shares = safe_amount(shares) or 0

    if (
        dividend_per_share is not None
        and not watchlist_item
    ):
        gross = shares * dividend_per_share

        amount_text = f"{gross:.4f} {currency}"
        dividend_text = (
            f"{dividend_per_share:.4f} {currency}"
        )
    else:
        amount_text = "Nog onbekend"
        dividend_text = "Nog onbekend"

    summary = f"{marker} | {ticker}: {event_type}"

    description = [
        f"Status: {status}",
        f"Aantal aandelen: {shares}",
        f"Dividend per aandeel: {dividend_text}",
        f"Verwacht bruto bedrag: {amount_text}",
        f"Valuta: {currency}",
        f"Bron: {source}"
    ]

    if extra_description:
        description.extend(extra_description)

    events.append({
        "uid": uid,
        "date": event_date,
        "summary": summary,
        "description": "\n".join(description)
    })


# --------------------------------------------------
# AMERIKAANSE AANDELEN - FMP
# --------------------------------------------------

def get_fmp_events(ticker, shares):

    if not FMP_API_KEY:
        return False

    print(f"FMP: {ticker}")

    try:
        response = requests.get(
            "https://financialmodelingprep.com/stable/dividends",
            params={
                "symbol": ticker,
                "apikey": FMP_API_KEY
            },
            timeout=TIMEOUT
        )

        response.raise_for_status()

        rows = response.json()

        if not isinstance(rows, list):
            raise ValueError("Unexpected FMP response")

        found = False

        for row in rows:

            ex_date = safe_date(row.get("date"))
            payment_date = safe_date(
                row.get("paymentDate")
            )

            dividend = safe_amount(
                row.get("dividend")
            )

            if ex_date and future_date(ex_date):
                add_event(
                    ticker=ticker,
                    shares=shares,
                    event_date=ex_date,
                    event_type="ex-dividend date",
                    currency="USD",
                    source="Financial Modeling Prep",
                    dividend_per_share=dividend,
                    status="estimated"
                )
                found = True

            if payment_date and future_date(payment_date):
                add_event(
                    ticker=ticker,
                    shares=shares,
                    event_date=payment_date,
                    event_type="expected dividend payment",
                    currency="USD",
                    source="Financial Modeling Prep",
                    dividend_per_share=dividend,
                    status="estimated"
                )
                found = True

        return found

    except Exception as error:
        print(f"FMP WARNING {ticker}: {error}")
        return False


# --------------------------------------------------
# AMERIKAANSE AANDELEN - ALPHA VANTAGE
# --------------------------------------------------

def get_alpha_vantage_events(ticker, shares):

    if not AV_API_KEY:
        return False

    print(f"ALPHA VANTAGE: {ticker}")

    try:
        response = requests.get(
            "https://www.alphavantage.co/query",
            params={
                "function": "DIVIDENDS",
                "symbol": ticker,
                "apikey": AV_API_KEY
            },
            timeout=TIMEOUT
        )

        response.raise_for_status()

        data = response.json()
        rows = data.get("data", [])

        if not isinstance(rows, list):
            return False

        found = False

        for row in rows:

            payment_date = safe_date(
                row.get("paymentDate")
            )

            ex_date = safe_date(
                row.get("exDate")
            )

            dividend = safe_amount(
                row.get("amount")
            )

            if ex_date and future_date(ex_date):
                add_event(
                    ticker=ticker,
                    shares=shares,
                    event_date=ex_date,
                    event_type="ex-dividend date",
                    currency="USD",
                    source="Alpha Vantage",
                    dividend_per_share=dividend,
                    status="estimated"
                )
                found = True

            if payment_date and future_date(payment_date):
                add_event(
                    ticker=ticker,
                    shares=shares,
                    event_date=payment_date,
                    event_type="expected dividend payment",
                    currency="USD",
                    source="Alpha Vantage",
                    dividend_per_share=dividend,
                    status="estimated"
                )
                found = True

        time.sleep(1.2)

        return found

    except Exception as error:
        print(f"ALPHA VANTAGE WARNING {ticker}: {error}")
        time.sleep(1.2)
        return False


# --------------------------------------------------
# AMERIKAANSE AANDELEN VERWERKEN
# --------------------------------------------------

regional_tickers = {
    "MBG", "AGN", "TDIV", "SHELL", "SAN",
    "KPN", "ENEL", "WDP", "ECMPA", "SU",
    "MELE", "9432"
}

successful_us = 0

for ticker, shares in all_holdings.items():

    if ticker.endswith(".MX"):
        continue

    if ticker in regional_tickers:
        continue

    if safe_amount(shares) == 0:
        continue

    print(f"\nCHECK TICKER: {ticker}")

    found = get_fmp_events(ticker, shares)

    if not found:
        print(f"FMP geen toekomstige events: {ticker}")
        found = get_alpha_vantage_events(
            ticker, shares
        )

    if found:
        successful_us += 1
    else:
        print(f"NO FUTURE EVENTS: {ticker}")


# --------------------------------------------------
# MEXICO - MXN
# --------------------------------------------------

mexico_data = load_json(MEXICO_FILE)

mexico_holdings = mexico_data.get("holdings", {})
mexico_events = mexico_data.get("events", [])

for item in mexico_events:

    ticker = item.get("ticker")

    shares = safe_amount(
        mexico_holdings.get(ticker, 0)
    ) or 0

    dividend = safe_amount(
        item.get("dividend_per_share")
    )

    currency = item.get("currency", "MXN")
    source = item.get("source", "Mexico JSON")

    ex_date = safe_date(item.get("ex_date"))
    payment_date = safe_date(
        item.get("payment_date")
    )

    if ex_date:
        add_event(
            ticker=ticker,
            shares=shares,
            event_date=ex_date,
            event_type="ex-dividend date",
            currency=currency,
            source=source,
            dividend_per_share=dividend,
            status=item.get(
                "ex_date_status", "estimated"
            )
        )

    if payment_date:
        add_event(
            ticker=ticker,
            shares=shares,
            event_date=payment_date,
            event_type="expected dividend payment",
            currency=currency,
            source=source,
            dividend_per_share=dividend,
            status=item.get(
                "payment_date_status", "estimated"
            )
        )


# --------------------------------------------------
# EUROPA EN JAPAN
# --------------------------------------------------

DIVIDEND_FREQUENCIES = {
    "AGN": 2,
    "TDIV": 4,
    "SHELL": 4,
    "SAN": 2,
    "KPN": 2,
    "ENEL": 2,
    "WDP": 1,
    "ECMPA": 1,
    "SU": 1,
    "MELE": 2,
    "9432": 2,
    "MBG": 1
}


def load_regional_dividends(path, default_currency):

    data = load_json(path)

    currency = data.get(
        "currency", default_currency
    )

    source = data.get(
        "source", str(path)
    )

    regional_holdings = data.get(
        "holdings", {}
    )

    print(f"\nREGIO: {data.get('region', path)}")
    print(f"VALUTA: {currency}")

    for ticker, details in regional_holdings.items():

        if not isinstance(details, dict):
            continue

        shares = safe_amount(
            details.get("shares")
        ) or 0

        next_date = safe_date(
            details.get("next_dividend_date")
        )

        annual_dividend = safe_amount(
            details.get("annual_dividend_per_share")
        )

        ttm_dividend = safe_amount(
            details.get("dividend_ttm_per_share")
        )

        if not next_date:
            print(f"GEEN VOLGENDE DATUM: {ticker}")
            continue

        frequency = DIVIDEND_FREQUENCIES.get(
            ticker, 1
        )

        api_dividend = None
        if (
            ticker == "MBG"
            and details.get("api_status") == "API"
        ):
            api_dividend = safe_amount(
                details.get("api_dividend_per_share")
            )

        if api_dividend is not None:
            estimated_per_share = api_dividend
        elif annual_dividend is not None:
            estimated_per_share = (
                annual_dividend / frequency
            )
        else:
            estimated_per_share = None

        estimated_total = (
            estimated_per_share * shares
            if estimated_per_share is not None
            else None
        )

        if estimated_per_share is not None:

            amount_info = [
                f"Geschat dividend per aandeel: "
                f"{estimated_per_share:.4f} {currency}",

                f"Geschat bruto totaal: "
                f"{estimated_total:.4f} {currency}",

                f"Aangenomen uitkeringsfrequentie: "
                f"{frequency} keer per jaar"
            ]

            print(
                f"{ticker}: {next_date} - "
                f"{estimated_total:.4f} {currency}"
            )

        else:

            amount_info = [
                "Geschat dividendbedrag: onbekend"
            ]

            print(
                f"{ticker}: {next_date} - bedrag onbekend"
            )

        extra = [
            f"Regio: {data.get('region', 'Onbekend')}",
            f"Beurs: {details.get('exchange', 'Onbekend')}",
            f"Jaarlijks dividend per aandeel: "
            f"{annual_dividend if annual_dividend is not None else 'Onbekend'} {currency}",
            f"TTM dividend per aandeel: "
            f"{ttm_dividend if ttm_dividend is not None else 'Onbekend'} {currency}"
        ] + amount_info + [
            "Datum en bedrag zijn schattingen op basis "
            "van aangeleverde gegevens en aangenomen "
            "uitkeringsfrequentie."
        ]

        add_event(
            ticker=ticker,
            shares=shares,
            event_date=next_date,
            event_type="geschatte dividendbetaling",
            currency=currency,
            source=source,
            dividend_per_share=estimated_per_share,
            status="estimated",
            extra_description=extra
        )


# --------------------------------------------------
# EUROPESE EN JAPANSE BESTANDEN
# --------------------------------------------------

update_mbg_from_api(EUROPE_FILE)

load_regional_dividends(
    EUROPE_FILE,
    "EUR"
)

load_regional_dividends(
    JAPAN_FILE,
    "JPY"
)


# --------------------------------------------------
# KOERSBEWAKING - AANKOOPPRIJS EN 52-WEEKS LAAG
# --------------------------------------------------

# Let op: FMP-tickers kunnen per beurs en API-abonnement verschillen.
# Pas deze mapping aan als de FMP API een andere ticker vereist.
FMP_SYMBOLS = {
    "MBG": "MBG.DE",
    "AGN": "AGN.AS",
    "TDIV": "TDIV.AS",
    "SHELL": "SHELL.AS",
    "SAN": "SAN.MC",
    "KPN": "KPN.AS",
    "ENEL": "ENEL.MI",
    "WDP": "WDP.BR",
    "ECMPA": "ECMPA.AS",
    "SU": "SU.PA",
    "MELE": "MELE.BR",
    "9432": "9432.T"
}


def get_fmp_quotes(symbols):
    """Haal koersen in kleine batches op om URL-lengte te beperken."""

    all_rows = []

    if not FMP_API_KEY:
        print("KOERSBEWAKING: FMP API key ontbreekt.")
        return all_rows

    # Batch-quote endpoint. Bij API-fout wordt geen oude koers
    # als actuele koers gepresenteerd.
    batch_size = 20

    for start in range(0, len(symbols), batch_size):

        batch = symbols[start:start + batch_size]

        try:
            response = requests.get(
                "https://financialmodelingprep.com/stable/batch-quote",
                params={
                    "symbols": ",".join(batch),
                    "apikey": FMP_API_KEY
                },
                timeout=TIMEOUT
            )

            response.raise_for_status()
            rows = response.json()

            if isinstance(rows, list):
                all_rows.extend(rows)
            else:
                print(
                    f"FMP QUOTE: ongeldig antwoord voor "
                    f"{', '.join(batch)}"
                )

        except Exception as error:
            print(
                f"FMP QUOTE WARNING ({', '.join(batch)}): "
                f"{error}"
            )

    return all_rows


def check_price_alerts():

    print("\n--------------------------------")
    print("START KOERSBEWAKING")
    print("--------------------------------")

    if not FMP_API_KEY:
        print("KOERSBEWAKING: FMP API key ontbreekt.")
        return

    cost_data = load_json(AVERAGE_COSTS_FILE)
    cost_holdings = cost_data.get("holdings", {})

    if not cost_holdings:
        print("KOERSBEWAKING: geen aankoopprijzen gevonden.")
        return

    symbol_to_ticker = {
        FMP_SYMBOLS.get(ticker, ticker): ticker
        for ticker in cost_holdings
    }

    symbols = list(symbol_to_ticker.keys())

    print(f"Aankoopprijzen gevonden: {len(cost_holdings)}")
    print(f"FMP-symbolen: {len(symbols)}")

    rows = get_fmp_quotes(symbols)

    if not rows:
        print(
            "KOERSBEWAKING: geen koersen ontvangen. "
            "Bestaande koersbestanden blijven behouden."
        )
        return

    quotes = {}

    for row in rows:
        symbol = row.get("symbol")

        if symbol in symbol_to_ticker:
            quotes[symbol_to_ticker[symbol]] = row

    results = []
    alerts = []
    checked_at = datetime.now(timezone.utc).isoformat()

    for ticker, details in cost_holdings.items():

        quote_symbol = FMP_SYMBOLS.get(ticker, ticker)
        quote = quotes.get(ticker)

        if not quote:
            print(f"KOERS NIET BESCHIKBAAR: {ticker} ({quote_symbol})")
            continue

        average_cost = safe_amount(
            details.get("average_cost")
        )

        price = safe_amount(
            quote.get("price")
        )

        year_low = safe_amount(
            quote.get("yearLow")
        )

        year_high = safe_amount(
            quote.get("yearHigh")
        )

        currency = details.get("currency", "Onbekend")

        if (
            average_cost is None
            or average_cost <= 0
            or price is None
            or price <= 0
        ):
            print(f"ONGELDIGE KOERS OF AANKOOPPRIJS: {ticker}")
            continue

        difference = price - average_cost
        difference_percent = (
            difference / average_cost
        ) * 100

        low_distance_percent = None

        if year_low is not None and year_low > 0:
            low_distance_percent = (
                (price - year_low) / year_low
            ) * 100

        result = {
            "ticker": ticker,
            "fmp_symbol": quote_symbol,
            "currency": currency,
            "average_cost": average_cost,
            "current_price": price,
            "year_low": year_low,
            "year_high": year_high,
            "difference": round(difference, 4),
            "difference_percent": round(
                difference_percent, 2
            ),
            "distance_from_year_low_percent": (
                round(low_distance_percent, 2)
                if low_distance_percent is not None
                else None
            ),
            "quote_timestamp": quote.get("timestamp"),
            "checked_at": checked_at
        }

        results.append(result)

        print(
            f"{ticker}: koers {price:.4f} {currency} | "
            f"gemiddelde aankoopprijs {average_cost:.4f} {currency} | "
            f"52-weeks laag "
            f"{year_low if year_low is not None else 'onbekend'}"
        )

        # Waarschuwing 1: actuele koers onder aankoopprijs.
        if price < average_cost:

            alerts.append({
                "ticker": ticker,
                "type": "below_average_cost",
                "date": TODAY.isoformat(),
                "price": price,
                "average_cost": average_cost,
                "currency": currency,
                "difference_percent": round(
                    difference_percent, 2
                )
            })

        # Waarschuwing 2: koers binnen 5% boven 52-weeks laag.
        if (
            low_distance_percent is not None
            and 0 <= low_distance_percent <= PRICE_NEAR_LOW_PERCENT
        ):

            alerts.append({
                "ticker": ticker,
                "type": "near_52_week_low",
                "date": TODAY.isoformat(),
                "price": price,
                "year_low": year_low,
                "currency": currency,
                "distance_percent": round(
                    low_distance_percent, 2
                )
            })

    # Sla koersgegevens op.
    PRICE_ALERTS_JSON.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    PRICE_ALERTS_JSON.write_text(
        json.dumps(
            {
                "checked_at": checked_at,
                "near_52_week_low_threshold_percent":
                    PRICE_NEAR_LOW_PERCENT,
                "results": results,
                "alerts": alerts
            },
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    # Maak agenda met actieve waarschuwingen.
    now_utc = datetime.now(
        timezone.utc
    ).strftime("%Y%m%dT%H%M%SZ")

    ics_lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Price Alerts//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:Koerswaarschuwingen",
        "X-WR-TIMEZONE:America/Mexico_City"
    ]

    for alert in alerts:

        ticker = alert["ticker"]
        alert_type = alert["type"]

        if alert_type == "below_average_cost":

            summary = (
                f"ROOD: {ticker} onder aankoopprijs"
            )

            description = (
                f"Actuele koers: {alert['price']:.4f} "
                f"{alert['currency']}\n"
                f"Gemiddelde aankoopprijs: "
                f"{alert['average_cost']:.4f} "
                f"{alert['currency']}\n"
                f"Verschil: "
                f"{alert['difference_percent']:.2f}%"
            )

        else:

            summary = (
                f"ORANJE: {ticker} nabij 52-weeks laag"
            )

            description = (
                f"Actuele koers: {alert['price']:.4f} "
                f"{alert['currency']}\n"
                f"52-weeks laag: {alert['year_low']:.4f} "
                f"{alert['currency']}\n"
                f"Boven 52-weeks laag: "
                f"{alert['distance_percent']:.2f}%"
            )

        uid = (
            f"{ticker}-{alert_type}"
            "@price-alerts"
        )

        start_date = TODAY.strftime("%Y%m%d")
        end_date = (
            TODAY + timedelta(days=1)
        ).strftime("%Y%m%d")

        ics_lines.extend([
            "BEGIN:VEVENT",
            f"UID:{ics_escape(uid)}",
            f"DTSTAMP:{now_utc}",
            f"DTSTART;VALUE=DATE:{start_date}",
            f"DTEND;VALUE=DATE:{end_date}",
            f"SUMMARY:{ics_escape(summary)}",
            f"DESCRIPTION:{ics_escape(description)}",
            "END:VEVENT"
        ])

    ics_lines.append("END:VCALENDAR")

    PRICE_ALERTS_ICS.write_text(
        "\r\n".join(ics_lines) + "\r\n",
        encoding="utf-8"
    )

    print("\nKOERSBEWAKING KLAAR")
    print(f"Koersen opgehaald: {len(results)}")
    print(f"Waarschuwingen: {len(alerts)}")
    print(f"JSON: {PRICE_ALERTS_JSON}")
    print(f"Agenda: {PRICE_ALERTS_ICS}")


# --------------------------------------------------
# KOERSBEWAKING UITVOEREN
# --------------------------------------------------

check_price_alerts()


# --------------------------------------------------
# ICS DIVIDENDKALENDER GENEREREN
# --------------------------------------------------

events.sort(
    key=lambda item: item["date"]
)

OUTPUT_FILE.parent.mkdir(
    parents=True,
    exist_ok=True
)

now_utc = datetime.now(
    timezone.utc
).strftime("%Y%m%dT%H%M%SZ")

ics_lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Dividend Calendar//EN",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH",
    "X-WR-CALNAME:Dividend Calendar",
    "X-WR-TIMEZONE:America/Mexico_City"
]

for event in events:

    start_date = event["date"].strftime(
        "%Y%m%d"
    )

    end_date = (
        event["date"] + timedelta(days=1)
    ).strftime("%Y%m%d")

    ics_lines.extend([
        "BEGIN:VEVENT",
        f"UID:{ics_escape(event['uid'])}",
        f"DTSTAMP:{now_utc}",
        f"DTSTART;VALUE=DATE:{start_date}",
        f"DTEND;VALUE=DATE:{end_date}",
        f"SUMMARY:{ics_escape(event['summary'])}",
        f"DESCRIPTION:{ics_escape(event['description'])}",
        "END:VEVENT"
    ])

ics_lines.append("END:VCALENDAR")

OUTPUT_FILE.write_text(
    "\r\n".join(ics_lines) + "\r\n",
    encoding="utf-8"
)


# --------------------------------------------------
# RESULTAAT
# --------------------------------------------------

print("\n--------------------------------")
print("DIVIDEND CALENDAR KLAAR")
print("--------------------------------")

print(f"Portfolio tickers: {len(holdings)}")
print(f"Watchlist tickers: {len(watchlist)}")

print(
    f"Succesvolle Amerikaanse tickers: "
    f"{successful_us}"
)

print(
    f"Officiële events: {counts['official']}"
)

print(
    f"Geschatte events: {counts['estimated']}"
)

print(
    f"Watchlist events: {counts['watchlist']}"
)

print(f"Totaal agenda-events: {len(events)}")
print(f"Dividend uitvoerbestand: {OUTPUT_FILE}")
print(f"Koersgegevens: {PRICE_ALERTS_JSON}")
print(f"Koersagenda: {PRICE_ALERTS_ICS}")
