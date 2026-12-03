

import os
import time
import requests

FMP_API_KEY = os.environ.get("FMP_API_KEY")
AV_API_KEY = os.environ.get("ALPHA_VANTAGE_API_KEY")

TICKERS = [
    "ARA.MX",
    "BIMBOA.MX",
    "FEMSAUBD.MX",
    "BBAJIOO.MX",
    "GFNORTEO.MX",
    "DANHOS13.MX",
    "BOLSAA.MX",
    "WALMEX.MX",
    "FMTY14.MX"
]

if not FMP_API_KEY:
    raise SystemExit("FMP_API_KEY ontbreekt")

if not AV_API_KEY:
    raise SystemExit("ALPHA_VANTAGE_API_KEY ontbreekt")


def test_fmp(ticker):
    response = requests.get(
        "https://financialmodelingprep.com/stable/dividends",
        params={
            "symbol": ticker,
            "apikey": FMP_API_KEY
        },
        timeout=30
    )
    response.raise_for_status()

    data = response.json()

    if isinstance(data, list):
        return data

    raise ValueError(f"Onverwacht FMP-antwoord: {str(data)[:200]}")


def test_alpha_vantage(ticker):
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
        raise RuntimeError(
            data.get("Note") or data.get("Information")
        )

    if "Error Message" in data:
        raise ValueError(data["Error Message"])

    rows = data.get("data")

    if not isinstance(rows, list):
        raise ValueError(str(data)[:200])

    return rows


print("\n================================")
print("MEXICAN TICKER TEST")
print("================================")

for ticker in TICKERS:
    print(f"\nCHECK: {ticker}")

    fmp_ok = False

    try:
        rows = test_fmp(ticker)
        print(f"FMP: OK - {len(rows)} records")

        if rows:
            print("FMP voorbeeld:", rows[0])

        fmp_ok = True

    except Exception as exc:
        print(f"FMP ERROR: {exc}")

    try:
        rows = test_alpha_vantage(ticker)
        print(f"ALPHA VANTAGE: OK - {len(rows)} records")

        if rows:
            print("AV voorbeeld:", rows[0])
        else:
            print("AV: Geen dividendrecords")

    except Exception as exc:
        print(f"AV ERROR: {exc}")

        message = str(exc).lower()

        if any(word in message for word in (
            "rate limit",
            "call frequency",
            "25 requests",
            "standard api rate limit"
        )):
            print("DAGLIMIET BEREIKT - TEST GESTOPT")
            break

print("\n================================")
print("MEXICAN TEST FINISHED")
print("================================")
