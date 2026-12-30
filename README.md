# Chest-deep / বুকপানি

A page about what prices do to pay in Bangladesh. A garment worker stands on a bed raised on bricks. The bricks are her pay, the water is prices.

[![A woman stands chest-deep in floodwater on a bed raised on bricks, November 2023. The minimum pay is Tk 8,000 and Tk 13,035 is needed to keep up.](docs/chest-deep.jpg)](https://rahibchy.github.io/chest-deep/)

The story runs in six scenes, each sized to fit one screen on a laptop or a phone:

1. The water rises from December 2018 to today, while the pay stays put.
2. The bricks that went missing, month by month.
3. Which food pushed the water up. Hold one at its 2018 price and see.
4. Five raises since 2006, and which ones held until the next.
5. The same pay in different towns, on a map.
6. Whether Tk 17,000 would hold, by replaying past price rises.

It also has three things to use:

- **My pay**: see how much your pay has shrunk since your last raise, and get a short message for your employer in English or Bangla.
- **Bazaar list**: what your shopping costs this month, in your town if it was recorded, against last month and last year. The change since then is measured across all markets.
- **Fair price check**: type a price and see it against every market that reported.

**Live page:** https://rahibchy.github.io/chest-deep/

## How it stays up to date

`update.py` runs every morning on GitHub Actions. It fetches the World Food Programme's price file, checks it, and rebuilds the page. The source adds a month at a time, usually in the middle of the next month.

The Bangla page, `site/bn/index.html`, is built from the same template. Its sentences are in `src/bangla.txt` and its place names in `src/places.txt`. If an English sentence changes and its Bangla does not, the build stops.

It keeps the last good page if the new file has missing columns, goes back in time, rewrites past months or December 2018, loses records, or has a month later than the file's own date. It also refuses a jump of more than 40% in a month for rice, lentils or palm oil, and a change of more than four times for other foods. If the World Bank figures are incomplete or look wrong, it keeps the old ones and still updates the food prices.

GitHub switches off a scheduled job after 60 days with no activity in a public repository. If prices stop arriving for that long, turn the job back on in the Actions tab.

One thing is done by hand: when a new minimum wage becomes final, edit `data/wages.json`.

## Run it

Python 3.9 or later, nothing to install.

```
python update.py
python -m unittest discover tests
```

Then open `site/index.html`.

## Sources

The map outline is from [geoBoundaries](https://www.geoboundaries.org/) (CC0). Food prices: [World Food Programme on HDX](https://data.humdata.org/dataset/wfp-food-prices-for-bangladesh), CC BY-IGO. Overall prices: [World Bank](https://data.worldbank.org/indicator/FP.CPI.TOTL?locations=BD). The limits are explained at the bottom of the page.

## Licence

The code is under the [MIT licence](LICENSE). The price data keeps its source's terms.
