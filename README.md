# Turning Point Atlas

**When did the expected path break?** A map of UK and US economic moments where the outcome broke from what was expected. Each one shows the forecast published before, what actually happened, and the gap, scored against how wrong forecasts usually are.

Built by [Ravjoth Brar](https://ravjothbrar.com). Exploratory and independent. Not affiliated with any data publisher.

## What's on the page

- **Break map**: years run across and topics run down. A bigger dot means a more unusual gap. UK events are circles and US events are squares.
- **Fork view**: the expected path is dashed and what happened is solid. The shaded area is the gap, and the hatched band is the usual range of misses.
- **Rewind**: hides every figure published after the chosen date, which turns each event into a test question you can rewind to.
- **Live wire**: the latest UK and US prints, plus open questions that compare today's forecasts with the newest data. US public debt is polled live in the browser from the Treasury Fiscal Data API.
- **Signal guide**: every layer and event has four lines: meaning, why it matters, weakness and one real example.

## An event makes the map only if

1. It has a clear date.
2. A forecast, or a market's implied expectation, was published before that date.
3. Real data shows what happened next.
4. The gap is bigger than 9 in 10 past misses for the same measure at the same horizon.

## Data

| File | What | Refreshed |
| --- | --- | --- |
| `assets/data.js` | UK events (OBR, HM Treasury, ONS, Bank of England) | by hand |
| `data/us.json` | US events and open questions (Philadelphia Fed SPF, CBO, FRED/ALFRED, US Treasury) | `scripts/build_us.py` |
| `data/live.json` | Latest prints for the live wire | `scripts/build_live.py` |

`.github/workflows/refresh-data.yml` reruns both scripts every 6 hours and commits any changed JSON. GitHub Pages then serves the new files. An optional repository secret `FRED_API_KEY` adds access to more vintages, but the scripts also run without it.

Sources and licences are listed in `scripts/US_SOURCES.md` and `scripts/LIVE_SOURCES.md`.

## Run locally

```bash
python3 -m http.server 8000
```

Then open http://localhost:8000. The page is static HTML, CSS and JS, with no build step and no dependencies.

## Deploy

Settings → Pages → Deploy from a branch → `main` / root.

## Limits

- An AI trained after an event may already know the answer, so fair tests need outcomes from after its training cut-off.
- Forecasts come out only now and then, and other news can land between a forecast and an event.
- Some forecasts assume government policy stays as announced.
- A handful of chosen shocks can't show how often expectations break.
- A gap shows that expectations broke. It doesn't prove the event caused all of it.
