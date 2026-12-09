#!/usr/bin/env python3
"""Solana Daily Recap generator.

Turns one day of CoinGecko data into:
  1. a self-contained HTML recap page (data baked in, opens with no server)
  2. a ready-to-post X thread (plain English, 5-7 posts)

One command:
    python3 generate_recap.py

Data source (pick whichever is available, in this order):
  1. COINGECKO_API_KEY environment variable -> direct calls to the
     CoinGecko Pro API (https://pro-api.coingecko.com). This is the path
     for anyone running the repo standalone. See .env.example.
  2. The Muse custom.coingecko connector helper, if present on the
     machine (used by the author inside Muse; the credential stays in
     Muse's secure store and is never read by this script).

No API key is ever printed, logged or written to the output files.
Only the Python standard library is used.
"""

import argparse
import datetime
import json
import os
import subprocess
import sys
import urllib.request

PRO_API_BASE = "https://pro-api.coingecko.com"
CONNECTOR_HELPER = os.path.expanduser(
    "~/workspace/custom-connectors/custom.coingecko/bin/coingecko_call.py"
)

ENDPOINTS = {
    "markets": (
        "/api/v3/coins/markets?vs_currency=usd&category=solana-ecosystem"
        "&order=market_cap_desc&per_page=100&page=1&price_change_percentage=24h"
    ),
    "global": "/api/v3/global",
    "trending": "/api/v3/search/trending",
    "trending_pools": "/api/v3/onchain/networks/solana/trending_pools?page=1",
    "new_pools": "/api/v3/onchain/networks/solana/new_pools?page=1",
}

# Stablecoins sit inside CoinGecko's Solana ecosystem category because they
# also circulate on Solana, but their global supply would swamp the recap
# and they never move. They are excluded from the movers, largest-token
# and totals figures, and the page says so.
STABLECOIN_IDS = {
    "tether", "usd-coin", "dai", "first-digital-usd", "ethena-usde",
    "true-usd", "usdd", "paypal-usd", "frax", "usds",
    "ondo-us-dollar-yield", "usual-usd", "mountain-protocol-usdm",
    "global-dollar", "hashnote-usyc", "usd1-wlfi", "open-usd",
    "blackrock-usd-institutional-digital-liquidity-fund",
}
STABLECOIN_SYMBOLS = {
    "USDT", "USDC", "DAI", "FDUSD", "USDE", "TUSD", "USDD", "PYUSD",
    "FRAX", "USDY", "USDM", "USDG", "USYC", "USD1", "BUIDL", "OUSD",
}


# ---------------------------------------------------------------- fetching

def fetch_with_key(path, api_key):
    """GET one endpoint from the CoinGecko Pro API using the env key."""
    request = urllib.request.Request(PRO_API_BASE + path)
    request.add_header("Accept", "application/json")
    request.add_header("x-cg-pro-api-key", api_key)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_with_connector(path):
    """GET one endpoint through the Muse custom.coingecko helper.

    The helper attaches the stored credential by surrogate; this script
    never sees the key itself.
    """
    result = subprocess.run(
        [sys.executable, CONNECTOR_HELPER, path],
        capture_output=True, text=True, timeout=60,
    )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"connector helper returned non-JSON for {path}")
    if result.returncode != 0:
        raise RuntimeError(f"connector call failed for {path}: {payload}")
    return payload


def fetch_all():
    api_key = os.environ.get("COINGECKO_API_KEY", "").strip()
    if api_key:
        fetch = lambda p: fetch_with_key(p, api_key)  # noqa: E731
        source = "CoinGecko Pro API (COINGECKO_API_KEY)"
    elif os.path.exists(CONNECTOR_HELPER):
        fetch = fetch_with_connector
        source = "CoinGecko Pro API (Muse custom.coingecko connector)"
    else:
        raise SystemExit(
            "No CoinGecko data source available. Set COINGECKO_API_KEY "
            "(see .env.example) or run inside Muse with the "
            "custom.coingecko connector connected."
        )
    data = {}
    for name, path in ENDPOINTS.items():
        try:
            data[name] = fetch(path)
        except Exception as err:  # keep going: a recap with one gap beats none
            print(f"warning: could not fetch {name}: {err}", file=sys.stderr)
            data[name] = None
    if not data.get("markets"):
        raise SystemExit("The markets endpoint returned nothing; cannot build a recap.")
    return data, source


# -------------------------------------------------------------- formatting

def money(value, compact=True):
    if value is None:
        return "n/a"
    value = float(value)
    if compact and abs(value) >= 1_000_000_000_000:
        return f"${value / 1_000_000_000_000:,.2f}T"
    if compact and abs(value) >= 1_000_000_000:
        return f"${value / 1_000_000_000:,.2f}B"
    if compact and abs(value) >= 1_000_000:
        return f"${value / 1_000_000:,.2f}M"
    if compact and abs(value) >= 1_000:
        return f"${value / 1_000:,.1f}K"
    return f"${value:,.2f}"


def price(value):
    if value is None:
        return "n/a"
    value = float(value)
    if value >= 1:
        return f"${value:,.2f}"
    if value >= 0.01:
        return f"${value:,.4f}"
    return f"${value:,.6f}"


def pct(value):
    if value is None:
        return "n/a"
    return f"{float(value):+,.2f}%"


def plain_pct(value):
    """Percentage for prose: 'up 3.70%' / 'down 1.25%'."""
    if value is None:
        return "flat"
    value = float(value)
    if value > 0:
        return f"up {value:,.2f}%"
    if value < 0:
        return f"down {abs(value):,.2f}%"
    return "unchanged"


# --------------------------------------------------------------- analysis

def pool_address(pool):
    """The pool's Solana address, taken from the payload only.

    GeckoTerminal pool entries carry the address in attributes, and the
    entry id is "solana_<address>". Returns "" when neither is present,
    so the caller renders the pool without a link rather than guess one.
    """
    address = (pool.get("attributes") or {}).get("address") or ""
    if not address:
        pid = pool.get("id") or ""
        if pid.startswith("solana_"):
            address = pid[len("solana_"):]
    return address


def analyse(data):
    markets = data["markets"]
    movers = [
        c for c in markets
        if c["id"] not in STABLECOIN_IDS
        and c["symbol"].upper() not in STABLECOIN_SYMBOLS
        and c.get("price_change_percentage_24h") is not None
    ]
    by_change = sorted(movers, key=lambda c: c["price_change_percentage_24h"])
    sol = next((c for c in markets if c["id"] == "solana"), None)

    ecosystem_ids = {c["id"] for c in markets}
    trending_coins = []
    if data.get("trending"):
        for entry in data["trending"].get("coins", [])[:10]:
            item = entry["item"]
            change = (
                item.get("data", {})
                .get("price_change_percentage_24h", {})
                .get("usd")
            )
            trending_coins.append({
                "name": item["name"],
                "symbol": item["symbol"],
                "change": change,
                "on_solana": item["id"] in ecosystem_ids,
            })

    pools = []
    if data.get("trending_pools"):
        raw = data["trending_pools"].get("data", [])
        raw.sort(key=lambda p: float(p["attributes"]["volume_usd"]["h24"] or 0),
                 reverse=True)
        for pool in raw[:5]:
            a = pool["attributes"]
            pools.append({
                "name": a["name"],
                "address": pool_address(pool),
                "dex": pool["relationships"]["dex"]["data"]["id"],
                "fdv": float(a["fdv_usd"]) if a.get("fdv_usd") else None,
                "volume_24h": float(a["volume_usd"]["h24"] or 0),
                "change_24h": float(a["price_change_percentage"]["h24"] or 0),
                "created": (a.get("pool_created_at") or "")[:10],
                "created_at": a.get("pool_created_at") or "",
            })

    new_pool_names = []
    if data.get("new_pools"):
        for pool in data["new_pools"].get("data", [])[:5]:
            a = pool["attributes"]
            new_pool_names.append({
                "name": a["name"],
                "address": pool_address(pool),
                "created": (a.get("pool_created_at") or "")[:10],
                "created_at": a.get("pool_created_at") or "",
            })

    global_data = (data.get("global") or {}).get("data", {})
    return {
        "sol": sol,
        "gainers": list(reversed(by_change[-5:])),
        "losers": by_change[:5],
        "largest": movers[:10],
        "eco_mcap": sum(c["market_cap"] or 0 for c in movers),
        "eco_volume": sum(c["total_volume"] or 0 for c in movers),
        "eco_count": len(movers),
        "up_count": sum(1 for c in movers if c["price_change_percentage_24h"] > 0),
        "down_count": sum(1 for c in movers if c["price_change_percentage_24h"] < 0),
        "trending_coins": trending_coins,
        "pools": pools,
        "new_pools": new_pool_names,
        "global_mcap": global_data.get("total_market_cap", {}).get("usd"),
        "global_change": global_data.get("market_cap_change_percentage_24h_usd"),
        "btc_dominance": global_data.get("market_cap_percentage", {}).get("btc"),
    }


# ------------------------------------------------------------------- HTML

def short_address(address):
    if len(address) <= 12:
        return address
    return f"{address[:4]}…{address[-4:]}"


def solscan_link(address):
    """Link to the pool's live Solscan page, or "" when there is no address."""
    if not address:
        return ""
    return (
        f"<a class='addr' href='https://solscan.io/account/{address}' "
        f"title='Open this pool on Solscan: {address}'>"
        f"{short_address(address)}</a>"
    )


def pool_age(created_at, now):
    """Plain-words age of a pool: 'created 3 hours ago'. '' if unknown."""
    if not created_at:
        return ""
    try:
        created = datetime.datetime.strptime(
            created_at, "%Y-%m-%dT%H:%M:%SZ"
        ).replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return ""
    seconds = (now - created).total_seconds()
    if seconds < 0:
        return ""
    minutes = int(seconds // 60)
    if minutes < 1:
        return "created just now"
    if minutes < 60:
        return f"created {minutes} minute{'s' if minutes != 1 else ''} ago"
    hours = minutes // 60
    if hours < 48:
        return f"created {hours} hour{'s' if hours != 1 else ''} ago"
    days = hours // 24
    return f"created {days} day{'s' if days != 1 else ''} ago"


def coin_rows(coins):
    rows = []
    for c in coins:
        rows.append(
            "<tr>"
            f"<td>{c['name']} <span class='sym'>{c['symbol'].upper()}</span></td>"
            f"<td>{price(c['current_price'])}</td>"
            f"<td class='{ 'up' if c['price_change_percentage_24h'] >= 0 else 'down' }'>"
            f"{pct(c['price_change_percentage_24h'])}</td>"
            f"<td>{money(c['market_cap'])}</td>"
            f"<td>{money(c['total_volume'])}</td>"
            "</tr>"
        )
    return "\n".join(rows)


def render_html(stats, recap_date, generated_at, source):
    sol = stats["sol"]
    trending_rows = []
    for t in stats["trending_coins"]:
        badge = " <span class='badge'>Solana ecosystem</span>" if t["on_solana"] else ""
        trending_rows.append(
            f"<li>{t['name']} <span class='sym'>{t['symbol'].upper()}</span> "
            f"({pct(t['change'])}){badge}</li>"
        )
    pool_rows = []
    for p in stats["pools"]:
        link = solscan_link(p.get("address", ""))
        name_cell = f"{p['name']}<br>{link}" if link else p["name"]
        pool_rows.append(
            "<tr>"
            f"<td>{name_cell}</td><td>{p['dex']}</td>"
            f"<td>{money(p['fdv'])}</td>"
            f"<td>{money(p['volume_24h'])}</td>"
            f"<td class='{ 'up' if p['change_24h'] >= 0 else 'down' }'>{pct(p['change_24h'])}</td>"
            f"<td>{p['created']}</td>"
            "</tr>"
        )
    now = datetime.datetime.now(datetime.timezone.utc)
    new_pool_lis = []
    for p in stats["new_pools"]:
        age = pool_age(p.get("created_at", ""), now)
        opened = f"opened {p['created']}" if p["created"] else ""
        detail = ", ".join(part for part in (opened, age) if part)
        link = solscan_link(p.get("address", ""))
        suffix = f" {link}" if link else ""
        new_pool_lis.append(f"<li>{p['name']} ({detail}){suffix}</li>")
    new_pool_items = "".join(new_pool_lis) or "<li>No new pool data returned today.</li>"

    sol_card = ""
    if sol:
        sol_card = f"""
    <section class="card sol">
      <h2>Solana (SOL) today</h2>
      <p class="big">{price(sol['current_price'])}</p>
      <p>{plain_pct(sol['price_change_percentage_24h'])} in 24 hours.
      24h range {price(sol['low_24h'])} to {price(sol['high_24h'])}.
      Market value {money(sol['market_cap'])}, ranked number {sol['market_cap_rank']}
      across all crypto. Trading volume in 24h: {money(sol['total_volume'])}.</p>
    </section>"""

    return f"""<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Solana Daily Recap, {recap_date}</title>
<style>
  body {{ font-family: Georgia, 'Times New Roman', serif; margin: 0; background: #f7f5f0; color: #1d2733; }}
  main {{ max-width: 760px; margin: 0 auto; padding: 32px 20px 48px; }}
  h1 {{ font-size: 2rem; margin: 0 0 4px; }}
  h2 {{ font-size: 1.15rem; margin: 0 0 10px; }}
  .date {{ color: #5a6a7a; margin: 0 0 24px; }}
  .card {{ background: #fff; border: 1px solid #e2ddd2; border-radius: 10px; padding: 18px 20px; margin: 0 0 18px; }}
  .sol .big {{ font-size: 2rem; margin: 4px 0; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.95rem; }}
  th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid #eee7d8; }}
  th {{ color: #5a6a7a; font-weight: normal; }}
  .sym {{ color: #5a6a7a; font-size: 0.85em; }}
  .up {{ color: #0a7a42; }}
  .down {{ color: #b3261e; }}
  .badge {{ background: #eef4ff; color: #274b8f; border-radius: 4px; padding: 1px 6px; font-size: 0.8em; }}
  .addr {{ color: #274b8f; font-size: 0.82em; }}
  ul {{ margin: 0; padding-left: 20px; }}
  li {{ margin: 4px 0; }}
  footer {{ color: #5a6a7a; font-size: 0.85rem; margin-top: 28px; }}
</style>
</head>
<body>
<main>
  <h1>Solana Daily Recap</h1>
  <p class="date">{recap_date}. One day of the Solana market, in plain English.</p>

  {sol_card}

  <section class="card">
    <h2>The wider Solana ecosystem</h2>
    <p>Across the {stats['eco_count']} largest non-stablecoin tokens in CoinGecko's
    Solana ecosystem list, the combined market value is {money(stats['eco_mcap'])}
    and 24h trading volume is {money(stats['eco_volume'])}.
    {stats['up_count']} tokens rose in the last 24 hours and {stats['down_count']} fell.</p>
    <p>Across all of crypto, the total market value is {money(stats['global_mcap'])},
    {plain_pct(stats['global_change'])} in 24 hours, and Bitcoin accounts for
    {stats['btc_dominance']:.1f}% of it.</p>
  </section>

  <section class="card">
    <h2>Biggest risers (24h)</h2>
    <table>
      <tr><th>Token</th><th>Price</th><th>24h</th><th>Market value</th><th>Volume</th></tr>
      {coin_rows(stats['gainers'])}
    </table>
  </section>

  <section class="card">
    <h2>Biggest fallers (24h)</h2>
    <table>
      <tr><th>Token</th><th>Price</th><th>24h</th><th>Market value</th><th>Volume</th></tr>
      {coin_rows(stats['losers'])}
    </table>
  </section>

  <section class="card">
    <h2>Largest Solana ecosystem tokens</h2>
    <table>
      <tr><th>Token</th><th>Price</th><th>24h</th><th>Market value</th><th>Volume</th></tr>
      {coin_rows(stats['largest'])}
    </table>
  </section>

  <section class="card">
    <h2>Trending on CoinGecko search</h2>
    <ul>
      {''.join(trending_rows) if trending_rows else '<li>No trending data returned today.</li>'}
    </ul>
  </section>

  <section class="card">
    <h2>Trending Solana pools (by 24h volume)</h2>
    <table>
      <tr><th>Pool</th><th>DEX</th><th>Value (FDV)</th><th>Volume 24h</th><th>24h</th><th>Opened</th></tr>
      {''.join(pool_rows) if pool_rows else '<tr><td colspan="6">No pool data returned today.</td></tr>'}
    </table>
  </section>

  <section class="card">
    <h2>Newest Solana pools</h2>
    <ul>{new_pool_items}</ul>
  </section>

  <footer>
    <p>Data: {source}, pulled {generated_at}. Figures are the values the API
    returned at that moment and move constantly. Stablecoins are excluded from
    the movers, largest-token and ecosystem totals because their global supply
    would swamp a Solana recap. Pool addresses on this page link to the
    live pool on Solscan, so any pool figure here can be checked onchain.
    This page is information only. It is not
    financial advice and makes no prediction about any price.</p>
    <p>Built for the Superteam Long Tail hackathon (Analytics, Data and Media track).</p>
  </footer>
</main>
</body>
</html>
"""


# ----------------------------------------------------------------- thread

def render_thread(stats, recap_date):
    sol = stats["sol"]
    posts = []
    if sol:
        posts.append(
            f"Solana Daily Recap, {recap_date}.\n\n"
            f"SOL closed the day at {price(sol['current_price'])}, "
            f"{plain_pct(sol['price_change_percentage_24h'])} in 24 hours, "
            f"with {money(sol['total_volume'])} traded. "
            f"Its market value is {money(sol['market_cap'])}. "
            "The full day, in plain English, follows. Data: CoinGecko."
        )
    posts.append(
        f"Across the {stats['eco_count']} largest non-stablecoin tokens on "
        f"Solana, {stats['up_count']} rose today and {stats['down_count']} fell. "
        f"Combined market value {money(stats['eco_mcap'])}, "
        f"24h volume {money(stats['eco_volume'])}."
    )
    gainers = "\n".join(
        f"{c['name']} ({c['symbol'].upper()}) {pct(c['price_change_percentage_24h'])}"
        for c in stats["gainers"][:3]
    )
    posts.append(f"Biggest risers on Solana today:\n\n{gainers}")
    losers = "\n".join(
        f"{c['name']} ({c['symbol'].upper()}) {pct(c['price_change_percentage_24h'])}"
        for c in stats["losers"][:3]
    )
    posts.append(f"Biggest fallers on Solana today:\n\n{losers}")
    bits = []
    sol_trending = [t for t in stats["trending_coins"] if t["on_solana"]]
    if sol_trending:
        names = ", ".join(f"{t['name']} ({t['symbol'].upper()})" for t in sol_trending[:3])
        bits.append(f"Solana ecosystem names in CoinGecko's trending searches: {names}.")
    if stats["pools"]:
        top = stats["pools"][0]
        bits.append(
            f"Busiest trending pool on Solana: {top['name']} on {top['dex']}, "
            f"{money(top['volume_24h'])} traded in 24h, {plain_pct(top['change_24h'])}."
        )
    if bits:
        posts.append(" ".join(bits))
    posts.append(
        f"The wider market: all of crypto is worth {money(stats['global_mcap'])}, "
        f"{plain_pct(stats['global_change'])} in 24 hours, and Bitcoin is "
        f"{stats['btc_dominance']:.1f}% of it. "
        "That is the day. The full recap page, with every table, is linked below. "
        "Figures only, no predictions."
    )
    return posts


# -------------------------------------------------------------------- main

def main():
    parser = argparse.ArgumentParser(description="Generate the Solana Daily Recap.")
    parser.add_argument("--out-dir", default="output",
                        help="directory for the generated files (default: output)")
    args = parser.parse_args()

    data, source = fetch_all()
    stats = analyse(data)

    today = datetime.date.today()
    recap_date = today.strftime("%A %d %B %Y")
    stamp = today.isoformat()
    generated_at = datetime.datetime.now().strftime("%d %B %Y, %H:%M")

    os.makedirs(args.out_dir, exist_ok=True)
    html_path = os.path.join(args.out_dir, f"recap-{stamp}.html")
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(render_html(stats, recap_date, generated_at, source))

    posts = render_thread(stats, recap_date)
    thread_path = os.path.join(args.out_dir, f"thread-{stamp}.txt")
    with open(thread_path, "w", encoding="utf-8") as fh:
        fh.write(f"Solana Daily Recap, X thread, {recap_date}\n")
        fh.write("One post per block. Post in order.\n\n")
        for i, post in enumerate(posts, 1):
            fh.write(f"--- post {i} of {len(posts)} ({len(post)} characters) ---\n")
            fh.write(post + "\n\n")

    print(f"wrote {html_path}")
    print(f"wrote {thread_path} ({len(posts)} posts)")
    for i, post in enumerate(posts, 1):
        if len(post) > 280:
            print(f"warning: post {i} is {len(post)} characters (over 280)",
                  file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
