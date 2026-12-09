# Solana Daily Recap

A generator that turns one day of CoinGecko data into a plain-English
daily recap of the Solana market.

Every run produces two things:

1. **A recap web page** (a single HTML file). All the data is baked into
   the page at generation time, so it opens in any browser with no
   server, no build step and no internet connection.
2. **A ready-to-post X thread** of 5 to 7 posts, written in plain
   English from the same figures. Facts and numbers only. No price
   predictions, no financial advice, no hype.

Built for the **Superteam Long Tail hackathon**, Analytics, Data and
Media track.

## Run it (one command)

```bash
export COINGECKO_API_KEY=your_key_here   # see Setup below
python3 generate_recap.py
```

Output lands in `output/`:

- `recap-YYYY-MM-DD.html` — the day's recap page
- `thread-YYYY-MM-DD.txt` — the day's X thread, one post per block

Use `--out-dir some/folder` to write somewhere else. Python 3.9 or
newer, standard library only, nothing to install.

## Setup

You need a CoinGecko API key.

1. Get one at https://www.coingecko.com/en/api (a free Demo key is
   enough for a daily run; the author used the complimentary Analyst
   key provided to Long Tail builders).
2. Put it in the environment. Either copy `.env.example` to `.env` and
   fill it in, then load it, or export it directly:

   ```bash
   export COINGECKO_API_KEY=your_key_here
   ```

The generator reads the key from the environment only, sends it as the
`x-cg-pro-api-key` header to `pro-api.coingecko.com`, and never prints,
logs or writes it anywhere.

If the environment variable is not set, the generator falls back to the
author's Muse connector (`custom.coingecko`) when that helper is
present on the machine. That path exists so the author can run the tool
inside Muse, where the key lives in Muse's secure credential store.
Standalone users only need the environment variable.

## How CoinGecko API is used

Five GET calls per run, all read-only:

| Endpoint | What it feeds |
| --- | --- |
| `/api/v3/coins/markets` with `category=solana-ecosystem` (top 100 by market value) | SOL spotlight, biggest risers and fallers, largest tokens, ecosystem totals and market breadth |
| `/api/v3/global` | Whole-crypto market value, 24h change, Bitcoin dominance |
| `/api/v3/search/trending` | Trending searches, with Solana ecosystem names flagged |
| `/api/v3/onchain/networks/solana/trending_pools` | Trending Solana DEX pools, ranked by 24h volume; each pool address links to its live Solscan page |
| `/api/v3/onchain/networks/solana/new_pools` | The newest Solana pools, with each pool's age since creation and a Solscan link |

Method notes, also printed on the page itself: stablecoins and other
dollar tokens inside the Solana ecosystem category are excluded from
the movers, largest-token and totals figures, because their global
supply would swamp a Solana recap. Market breadth is the count of the
remaining tokens that rose versus fell in 24 hours. The markets
endpoint returns no Solana contract addresses, so token names on the
page are not linked; only pools carry Solscan links, because the
onchain API returns each pool's real Solana address.

## How Solana is used

Solana is not just the topic here; it is where much of the data lives.
The pool data is Solana onchain data from CoinGecko's onchain API
(GeckoTerminal): real pools on real Solana DEXes such as Raydium and
PumpSwap, with their volume, value, creation timestamps and pool
addresses. Every pool on the recap page shows its Solana address as a
link to its live page on Solscan, so any reader can open the pool on
Solana itself and check the figures onchain. The newest-pools section
shows how long ago each pool was created onchain. The token data is
CoinGecko's Solana ecosystem category, and Solana itself gets the
spotlight card at the top of the page. The recap exists to answer one
question each day: what happened on Solana in the last 24 hours?

## Sample output (live data, Wednesday 9 December 2026)

- Page: [sample/recap-2026-12-09.html](sample/recap-2026-12-09.html)
  (download and open it in a browser; it needs no server)
- Thread: [sample/thread-2026-12-09.txt](sample/thread-2026-12-09.txt)

From that day's run: SOL at $62.59, up 6.19% in 24 hours, $3.40B
traded. Across the 86 largest non-stablecoin Solana ecosystem tokens,
76 rose and 10 fell. Biggest riser Ethena (ENA), up 15.01%. Biggest
faller Starknet (STRK), down 14.22%. Busiest trending pool SPCX / USDC
on Raydium, $4.15M traded in 24 hours.

## Honest limits

- Figures are a snapshot. Prices move between the API call and the
  moment anyone reads the page, and the page states when it was pulled.
- The movers tables rank the top 100 ecosystem tokens by market value,
  so very small tokens are out of scope by design.
- The thread is a starting draft for a human to post, not an automated
  poster. This tool never posts anything itself.

## Licence

MIT. Do what you like with it; the data belongs to CoinGecko and the
respective markets.
