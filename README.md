# Solana Daily Recap

One plain-English page a day about Solana. It answers one question: **what actually happened on Solana today?**

The answer comes from **onchain data**: prices, trading volumes, the biggest risers and fallers, the tokens people are searching for, and the busiest pools. Nothing in it is a prediction, a tip, or a recommendation.

## What it is

- **One page per day.** A self-contained HTML file with everything baked in: no server, no build step, no sign-in.
- **Plain English.** Every number is explained in words, with its source named.
- **Figures only.** No predictions, no tips, no recommendations. The page says what happened, not what will happen next.

## What it shows

Each recap covers:

- **SOL for the day** — price, 24-hour change, 24-hour trading volume, and market value.
- **The Solana market** — how many of the largest non-stablecoin tokens on Solana rose and fell, their combined market value, and their combined 24-hour trading volume.
- **Biggest risers and fallers** — the tokens that moved the most, with their 24-hour change.
- **Trending** — the Solana ecosystem names in CoinGecko's trending searches.
- **The busiest pool** — the most traded pool on Solana in the last 24 hours, with its volume and 24-hour change, and a link to it on Solscan.
- **The wider market** — total crypto market value, its 24-hour change, and Bitcoin's share of it.
- **How Solana is used** — what the day's onchain data says about how people actually used Solana: which tokens were bought and sold, which pools were busiest, and where the activity was. This section is written from the day's figures, not from headlines.

## Latest recap

See [`sample/recap-2026-12-09.html`](sample/recap-2026-12-09.html) — the recap for **Wednesday 09 December 2026**.

## The X thread

Each recap also has a short thread for X, in plain English, one post per block. See [`sample/thread-2026-12-09.txt`](sample/thread-2026-12-09.txt).

## How it is made

`generate_recap.py` builds the HTML page and the X thread from one day of CoinGecko data. One command:

```sh
python3 generate_recap.py
```

It uses only the Python standard library. No API key is ever printed, logged, or written to the output files. See the docstring at the top of `generate_recap.py` for the data sources and options.

The generator fetches prices and volumes from CoinGecko, and also looks up the pool that traded the most on Solana in the last 24 hours — which tokens it pairs, how much it traded, and how much its price moved. Pool age comes from DexScreener, and the output links each pool to its page on Solscan, where the pair's own pool address can be checked directly. Data is not checked against any other source; the page names its source.

Use `--out-dir` for the output files — it is a folder, not a file. For example:

```sh
python3 generate_recap.py --out-dir sample
```

## Output files

- `recap-YYYY-MM-DD.html` — the self-contained recap page for that day.
- `thread-YYYY-MM-DD.txt` — the X thread for that day.

## Sample files

- [`sample/recap-2026-12-09.html`](sample/recap-2026-12-09.html)
- [`sample/thread-2026-12-09.txt`](sample/thread-2026-12-09.txt)
