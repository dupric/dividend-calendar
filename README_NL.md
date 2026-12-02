# Amerikaanse dividendkalender

## Uploaden
Upload de volledige inhoud van deze map naar de hoofdmap van de GitHub-repository `dividend-calendar`. Neem ook de verborgen map `.github/workflows` mee.

## FMP API-sleutel instellen
1. Open de repository op GitHub.
2. Ga naar **Settings → Secrets and variables → Actions**.
3. Kies **New repository secret**.
4. Name: `FMP_API_KEY`; Secret: jouw echte FMP API-sleutel.
5. Gebruik geen test-/nepsleutel. Controleer bij FMP of je abonnement toegang geeft tot het Stable Dividends-endpoint.

## Workflow starten
Ga naar **Actions → Update dividend calendar → Run workflow**. Controleer of de run groen is en of `docs/dividend.ics` met gebeurtenissen is gevuld.

## GitHub Pages
Ga naar **Settings → Pages**. Kies **Deploy from a branch**, branch `main`, map `/docs`, en sla op. De feed wordt dan doorgaans bereikbaar via:
`https://GITHUB-GEBRUIKERSNAAM.github.io/dividend-calendar/dividend.ics`

## iPhone
Open Agenda → Agenda's → Voeg agenda toe → Voeg agenda-abonnement toe en plak de gepubliceerde URL.

## Opmerkingen
De workflow ververst dagelijks. Apple bepaalt zelf hoe vaak een geabonneerde agenda wordt bijgewerkt. Dividendbedragen zijn schattingen op basis van de opgegeven aantallen en FMP-data; controleer ex-datums en betaaldatums bij je broker. ETF-uitkeringen kunnen variëren. Watchlist-tickers worden met nul aandelen opgenomen totdat je de aantallen in `portfolio.json` bijwerkt. Deel je API-sleutel nooit in code of chat.
