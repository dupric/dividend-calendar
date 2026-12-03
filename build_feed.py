1
2
3
4
5
6
7
8
9
10
11
12
13
14
15
16
17
18
19
20
21
22
23
24
25
26
27
28
29
30
31
32
33
34
35
36
37
38
39
40
41
42
43
44
45
46
47
48
49
50
51
52
53
54
55
56
57
58
59
60
61
62
63
64
65
66
67
68
69
70
71
72
73
74
75
76
77
78
79
80
81
82
83
84
85
86
87
88
89
90
91
92
93
94
95
96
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
TIMEOUT = 30

TODAY = date.today()
END_DATE = TODAY + timedelta(days=400)

REGIONAL_TICKERS = {
    "MBG", "AGN", "TDIV", "SHELL", "SAN", "KPN",
    "ENEL", "WDP", "ECMPA", "SU", "MELE", "9432"
}

DIVIDEND_FREQUENCIES = {
    "AGN": 2, "TDIV": 4, "SHELL": 4, "SAN": 2,
    "KPN": 2, "ENEL": 2, "WDP": 1, "ECMPA": 1,
    "SU": 1, "MELE": 2, "9432": 2, "MBG": 1
}

# FMP-symbolen voor niet-Amerikaanse aandelen.
# Controleer in de log welke symbolen jouw FMP-abonnement ondersteunt.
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


# --------------------------------------------------
# HULPFUNCTIES
# --------------------------------------------------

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
