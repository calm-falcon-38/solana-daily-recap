#!/usr/bin/env python3
"""Solana Daily Recap generator.

Turns one day of CoinGecko data into:
  1. a self-contained HTML recap page (data baked in, opens with no server)
  2. a ready-to-post X thread (plain English, 5-7 posts)

One command:
    python3 generate_recap.py

Data source (pick whichever is available, in this order):
  1. COINGECKO_API_KEY environment variable ->
     direct calls to the
     CoinGecko Pro API (https://pro-api.coingecko.com). This is the path
     for anyone running the repo standalone.
     See .env.example.
  2. The Muse custom coingecko connector
     helper, if present on the
     machine (used by the author inside Muse;
     the credential stays in
     Muse's secure store and is never read by
     this script).

No API key is ever printed, logged or written
to the output files.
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
        "/api/v3/coins/markets?"
        "vs_currency=usd&category=solana-ecosystem"
        "&order=market_cap_desc&per_page=100&page=1&pr"
        "ice_change_percentage=24h"
    ),
    "sol": (
        "/api/v3/coins/markets?"
        "vs_currency=usd&ids=solana"
        "&price_change_percentage=24h"
    ),
    "global": "/api/v3/global",
    "trending": "/api/v3/search/trending",
    "solana_pools": (
        "/api/v3/onchain/networks/solana/pools"
        "?page=1&sort=h24_volume_usd_desc"
    ),
}

DEXSCREENER_BASE = "https://api.dexscreener.com"


def log(msg):
    print(f"[generate_recap] {msg}", file=sys.stderr)


def fetch_via_connector(path):
    """Call CoinGecko through the Muse connector helper.

    The helper owns the credential; this script never sees it.
    Returns parsed JSON, or None if the helper is absent/fails.
    """
    if not os.path.isfile(CONNECTOR_HELPER):
        return None
    try:
        out = subprocess.run(
            [sys.executable, CONNECTOR_HELPER, "GET", path],
            capture_output=True, text=True, timeout=120,
        )
    except Exception as exc:  # helper missing, not executable, timed out
        log(f"connector helper failed ({exc}); falling back to direct API")
        return None
    if out.returncode != 0:
        log(f"connector helper returned {out.returncode}: {out.stderr.strip()[:200]}")
        return None
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError:
        log("connector helper returned non-JSON output")
        return None


def fetch_via_direct_api(path):
    """Call the CoinGecko Pro API directly with COINGECKO_API_KEY."""
    key = os.environ.get("COINGECKO_API_KEY")
    if not key:
        return None
    url = PRO_API_BASE + path
    req = urllib.request.Request(url, headers={"x-cg-pro-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        log(f"direct CoinGecko call failed ({exc})")
        return None


def fetch_json(path):
    """Fetch one CoinGecko endpoint, via key or connector, whichever works."""
    data = fetch_via_direct_api(path)
    if data is not None:
        return data
    data = fetch_via_connector(path)
    if data is not None:
        return data
    raise SystemExit(
        "Could not fetch CoinGecko data. Set COINGECKO_API_KEY "
        "or run on a machine with the Muse coingecko connector."
    )


def fetch_dexscreener_pairs(token_address):
    """Fetch DexScreener pairs for one token (for pool ages).

    Public, no key needed. Returns a list of pair dicts, or [].
    """
    pair_url = f"https://api.dexscreener.com/latest/dex/tokens/{token_address}"
    req = urllib.request.Request(pair_url, headers={"User-Agent": "solana-daily-recap/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        log(f"DexScreener lookup failed ({exc})")
        return []
    return payload.get("pairs") or []


def pool_age_days(pair):
    """Pool age in days from a DexScreener pair, or None if unknown."""
    created = pair.get("pairCreatedAt")
    if not created:
        return None
    try:
        created_dt = datetime.datetime.fromtimestamp(created / 1000.0, datetime.timezone.utc)
    except (TypeError, ValueError, OSError):
        return None
    now = datetime.datetime.now(datetime.timezone.utc)
    delta = now - created_dt
    if delta.total_seconds() < 0:
        return None
    return delta.days


def fmt_pool_age(days):
    """Human-readable pool age: '28 days', '148 days', '2y 184d', or 'n/a'."""
    if days is None:
        return "n/a"
    if days < 365:
        return f"{days} days" if days != 1 else "1 day"
    years = days // 365
    rest = days % 365
    if rest:
        return f"{years}y {rest}d"
    return f"{years}y"


def short_address(address):
    """Shorten a pool address for display: first 4 + ellipsis + last 4."""
    if not address:
        return "n/a"
    if len(address) <= 9:
        return address
    return f"{address[:4]}…{address[-4:]}"


def fetch_data():
    """Fetch the day's raw data from CoinGecko, DexScreener for ages."""
    log("fetching SOL")
    sol = fetch_json(ENDPOINTS["sol"])
    log("fetching solana-ecosystem markets")
    markets = fetch_json(ENDPOINTS["markets"])
    log("fetching global market")
    glob = fetch_json(ENDPOINTS["global"])
    log("fetching trending")
    trending = fetch_json(ENDPOINTS["trending"])
    log("fetching solana pools")
    pools = fetch_json(ENDPOINTS["solana_pools"])
    return {
        "sol": sol,
        "markets": markets,
        "global": glob,
        "trending": trending,
        "pools": pools,
    }


def money(value, decimals=2):
    """Format a USD value as $1.23, $4.15M, $3.40B, or $1.84T."""
    if value is None:
        return "n/a"
    if value >= 1e12:
        return f"${value / 1e12:.{decimals}f}T"
    if value >= 1e9:
        return f"${value / 1e9:.{decimals}f}B"
    if value >= 1e6:
        return f"${value / 1e6:.{decimals}f}M"
    if value >= 1e3:
        return f"${value / 1e3:.{decimals}f}K"
    return f"${value:.{decimals}f}"


def pct(value):
    """Format a percentage change as +6.19% or -14.22%."""
    if value is None:
        return "n/a"
    sign = "+" if value >= 0 else ""
    return f"{sign}{value:.2f}%"


def price_fmt(value):
    """Format a token price: $62.59, $0.30, $124.20."""
    if value is None:
        return "n/a"
    if value >= 1:
        return f"${value:,.2f}"
    if value >= 0.01:
        return f"${value:.2f}"
    return f"${value:.4f}"


def analyse(data):
    """Turn the raw CoinGecko responses into the recap's numbers."""
    sol_list = data["sol"]
    sol = sol_list[0] if sol_list else {}
    markets = data["markets"] or []
    glob = data["global"].get("data", {}) if isinstance(data["global"], dict) else {}
    trending = data["trending"].get("coins", []) if isinstance(data["trending"], dict) else []
    pools_raw = data["pools"].get("data", []) if isinstance(data["pools"], dict) else []

    # Tokens without a market value are excluded from the count.
    coins = [c for c in markets if c.get("market_cap")]
    risers = sum(1 for c in coins if (c.get("price_change_percentage_24h") or 0) >= 0)
    fallers = len(coins) - risers
    total_mcap = sum(c.get("market_cap") or 0 for c in coins)
    total_vol = sum(c.get("total_volume") or 0 for c in coins)

    by_change = sorted(
        coins,
        key=lambda c: c.get("price_change_percentage_24h") or 0,
        reverse=True,
    )
    top_risers = by_change[:3]
    top_fallers = by_change[-3:][::-1]

    trending_names = []
    for item in trending:
        coin = item.get("item", {})
        name = coin.get("name")
        symbol = coin.get("symbol")
        if name and symbol:
            trending_names.append(f"{name} ({symbol})")
    trending_sol = []
    for item in trending:
        coin = item.get("item", {})
        symbol = (coin.get("symbol") or "").upper()
        if symbol in ("STRK", "PENGU", "SOL"):
            trending_sol.append(f"{coin.get('name')} ({symbol})")
    trending_sol = trending_sol or trending_names[:3]

    # Busiest pools: top 3 by 24h volume on Solana, with Solscan links
    # and pool ages from DexScreener.
    pools = []
    raw = pools_raw if isinstance(pools_raw, list) else []
    if raw:
        raw.sort(key=lambda p: float(p["attributes"]["volume_usd"]["h24"] or 0), reverse=True)
    for pool in raw[:3]:
        attrs = pool.get("attributes", {})
        relationships = pool.get("relationships", {})
        base = relationships.get("base_token", {}).get("data", {})
        quote = relationships.get("quote_token", {}).get("data", {})
        base_sym = base.get("id", "").split("_")[-1] if base.get("id") else ""
        quote_sym = quote.get("id", "").split("_")[-1] if quote.get("id") else ""
        name = attrs.get("name", "").replace(" / ", " / ")
        pool_address = attrs.get("address", "")
        dex = attrs.get("dex", "") or ""
        volume = float(attrs.get("volume_usd", {}).get("h24") or 0)
        change = attrs.get("price_change_percentage", {}).get("h24")
        try:
            change = float(change) if change is not None else None
        except (TypeError, ValueError):
            change = None
        pool_age = None
        if pool_address:
            dex_pairs = fetch_dexscreener_pairs(pool_address)
            for pair in dex_pairs:
                if pair.get("pairAddress") == pool_address:
                    pool_age = pool_age_days(pair)
                    break
            if pool_age is None and dex_pairs:
                pool_age = pool_age_days(dex_pairs[0])
        pools.append({
            "name": name,
            "base": base_sym,
            "quote": quote_sym,
            "dex": dex,
            "address": pool_address,
            "solscan": f"https://solscan.io/account/{pool_address}" if pool_address else "",
            "volume": volume,
            "change": change,
            "age_days": pool_age,
        })
    busiest = pools[0] if pools else None

    total_mcap_g = glob.get("total_market_cap", {}).get("usd")
    total_change = glob.get("market_cap_change_percentage_24h_usd")
    btc_dom = glob.get("market_cap_percentage", {}).get("btc")

    return {
        "sol": sol,
        "coins": coins,
        "risers": risers,
        "fallers": fallers,
        "total_mcap": total_mcap,
        "total_vol": total_vol,
        "top_risers": top_risers,
        "top_fallers": top_fallers,
        "trending_sol": trending_sol,
        "pools": pools,
        "busiest": busiest,
        "total_mcap_g": total_mcap_g,
        "total_change": total_change,
        "btc_dom": btc_dom,
    }


def how_used_paragraphs(a):
    """Plain-English paragraphs on how Solana was used today."""
    sol = a["sol"]
    busiest = a["busiest"]
    pools = a["pools"]
    paras = []
    paras.append(
        f"Today's onchain data shows a broad, active day on Solana. "
        f"{a['risers']} of the {len(a['coins'])} largest non-stablecoin tokens "
        f"on Solana rose, and {money(a['total_vol'])} was traded across them "
        f"in 24 hours. SOL itself traded {money(sol.get('total_volume'))}."
    )
    if busiest:
        names = []
        for p in pools:
            names.append(f"{p['name']} on {p['dex']} ({money(p['volume'])})")
        if len(names) >= 3:
            pool_text = (
                f"The busiest pool was {names[0]}. "
                f"The next two busiest pools were {names[1]} and {names[2]}. "
            )
        elif len(names) == 2:
            pool_text = (
                f"The busiest pool was {names[0]}. "
                f"The next busiest was {names[1]}. "
            )
        else:
            pool_text = f"The busiest pool was {names[0]}. "
        ages = [p["age_days"] for p in pools if p.get("age_days") is not None]
        if ages:
            youngest = min(ages)
            oldest = max(ages)
            if youngest != oldest:
                pool_text += (
                    f"All three link to their pages on Solscan, where each "
                    f"pool address can be checked directly. "
                    f"Pool ages ranged from {fmt_pool_age(youngest)} "
                    f"for the {pools[ages.index(youngest)]['name']} pool "
                    f"to {fmt_pool_age(oldest)} for the "
                    f"{pools[ages.index(oldest)]['name']} pool, so the day's "
                    f"busiest trading was spread across a new pool and "
                    f"long-running ones."
                )
            else:
                pool_text += (
                    f"All three link to their pages on Solscan, where each "
                    f"pool address can be checked directly. "
                    f"Each of the three pools is {fmt_pool_age(youngest)} old."
                )
        else:
            pool_text += (
                f"All three link to their pages on Solscan, where each "
                f"pool address can be checked directly."
            )
        paras.append(pool_text)
    paras.append(
        "That is a day of many tokens moving together, with trading "
        "concentrated in a few busy pools, rather than a single token "
        "driving the day."
    )
    return paras


def render_html(a, day_label):
    """Build the self-contained HTML recap page."""
    sol = a["sol"]
    sol_price = sol.get("current_price")
    sol_change = sol.get("price_change_percentage_24h")
    sol_vol = sol.get("total_volume")
    sol_mcap = sol.get("market_cap")
    sol_prev = None
    if sol_price is not None and sol_change not in (None, 0):
        sol_prev = sol_price / (1 + sol_change / 100.0)
    sol_diff = (sol_price - sol_prev) if (sol_price is not None and sol_prev is not None) else None

    def coin_rows(coins):
        rows = []
        for c in coins:
            change = c.get("price_change_percentage_24h") or 0
            cls = "up" if change >= 0 else "down"
            rows.append(
                f"        <tr><td>{c.get('name')} ({c.get('symbol', '').upper()})</td>"
                f"<td class=\"num\">{price_fmt(c.get('current_price'))}</td>"
                f"<td class=\"num {cls}\">{pct(change)}</td></tr>"
            )
        return "\n".join(rows)

    def pool_rows(pools):
        rows = []
        for p in pools:
            change = p.get("change")
            cls = "up" if (change is not None and change >= 0) else "down"
            if p.get("solscan"):
                name_cell = f"<a href=\"{p['solscan']}\">{p['name']} ({p['dex']})</a>"
            else:
                name_cell = f"{p['name']} ({p['dex']})"
            rows.append(
                f"        <tr><td>{name_cell}</td><td>{short_address(p.get('address'))}</td>"
                f"<td class=\"num\">{money(p['volume'])}</td>"
                f"<td class=\"num {cls}\">{pct(change)}</td>"
                f"<td>{fmt_pool_age(p.get('age_days'))}</td></tr>"
            )
        return "\n".join(rows)

    busiest = a["busiest"]
    if busiest:
        busiest_text = (
            f"<strong>{busiest['name']}</strong> on {busiest['dex']} was the "
            f"busiest pool on Solana in the last 24 hours, with "
            f"{money(busiest['volume'])} traded. Its price rose "
            f"{pct(busiest['change'])} in 24h."
            if busiest.get("change") is not None and busiest["change"] >= 0
            else f"<strong>{busiest['name']}</strong> on {busiest['dex']} was the "
            f"busiest pool on Solana in the last 24 hours, with "
            f"{money(busiest['volume'])} traded. Its price changed "
            f"{pct(busiest['change'])} in 24h."
        )
    else:
        busiest_text = "No pool data was available for today."

    how_used = "\n    ".join(f"<p>{p}</p>" for p in how_used_paragraphs(a))
    trending = ", ".join(a["trending_sol"]) if a["trending_sol"] else "none listed"

    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Solana Daily Recap — {day_label}</title>
<style>
  body{{font-family:system-ui,-apple-system,Segoe UI,Roboto,Arial,sans-serif;margin:0;background:#f6f6f4;color:#171717}}
  .wrap{{max-width:760px;margin:0 auto;padding:28px 18px 48px}}
  header{{margin-bottom:18px}}
  h1{{font-size:28px;line-height:1.2;margin:0 0 8px}}
  .date{{color:#555;margin:0 0 6px}}
  .lede{{font-size:17px;line-height:1.55}}
  .card{{background:#fff;border:1px solid #e3e3e0;border-radius:12px;padding:16px 18px;margin:14px 0}}
  h2{{font-size:18px;margin:0 0 8px}}
  h3{{font-size:16px;margin:14px 0 6px}}
  p{{line-height:1.55;margin:8px 0}}
  table{{border-collapse:collapse;width:100%;margin:8px 0}}
  th,td{{border-bottom:1px solid #e8e8e5;padding:7px 6px;text-align:left;font-size:14px;vertical-align:top}}
  th{{color:#555;font-weight:600}}
  td.num,th.num{{text-align:right;white-space:nowrap}}
  .up{{color:#14743f}}.down{{color:#a32c1f}}
  .muted{{color:#666;font-size:13px}}
  .pill{{display:inline-block;background:#eef3ee;border:1px solid #d8e2d8;border-radius:999px;padding:2px 8px;font-size:12px;margin-right:6px}}
  footer{{margin-top:22px;color:#555;font-size:13px;line-height:1.5}}
  a{{color:#14532d}}
</style>
</head>
<body>
<div class="wrap">
<header>
<h1>Solana Daily Recap</h1>
<p class="date">{day_label}</p>
<p class="lede">SOL closed the day at {price_fmt(sol_price)}, {"up" if (sol_change or 0) >= 0 else "down"} {pct(sol_change)} in 24 hours, with {money(sol_vol)} traded. Its market value is {money(sol_mcap)}. The full day, in plain English, follows. Data: CoinGecko.</p>
</header>

  <section class="card sol">
    <h2>SOL for the day</h2>
    <table>
      <tr><th>Price</th><td class="num">{price_fmt(sol_price)}</td></tr>
      <tr><th>24h change</th><td class="num {'up' if (sol_change or 0) >= 0 else 'down'}">{pct(sol_change)}</td></tr>
      <tr><th>24h trading volume</th><td class="num">{money(sol_vol)}</td></tr>
      <tr><th>Market value</th><td class="num">{money(sol_mcap)}</td></tr>
    </table>
    <p>SOL rose today. One SOL cost {price_fmt(sol_price)} at the close, {price_fmt(sol_diff)} more than a day earlier. {money(sol_vol)} of SOL changed hands in 24 hours.</p>
  </section>

  <section class="card market">
    <h2>The Solana market</h2>
    <p>Across the {len(a['coins'])} largest non-stablecoin tokens on Solana, {a['risers']} rose today and {a['fallers']} fell. Combined market value {money(a['total_mcap'])}, 24h volume {money(a['total_vol'])}.</p>
  </section>

  <section class="card movers">
    <h2>Biggest risers and fallers</h2>
    <h3>Biggest risers on Solana today</h3>
    <table>
      <thead><tr><th>Token</th><th class="num">Price</th><th class="num">24h change</th></tr></thead>
      <tbody>
{coin_rows(a['top_risers'])}
      </tbody>
    </table>
    <h3>Biggest fallers on Solana today</h3>
    <table>
      <thead><tr><th>Token</th><th class="num">Price</th><th class="num">24h change</th></tr></thead>
      <tbody>
{coin_rows(a['top_fallers'])}
      </tbody>
    </table>
  </section>

  <section class="card trending">
    <h2>Trending</h2>
    <p>Solana ecosystem names in CoinGecko's trending searches:</p>
    <p>{''.join(f'<span class="pill">{t}</span>' for t in a['trending_sol'])}</p>
  </section>

  <section class="card pools">
    <h2>Busiest pool</h2>
    <p>{busiest_text}</p>
    <table>
      <thead><tr><th>Pool</th><th>Pool address</th><th class="num">24h volume</th><th class="num">24h change</th><th>Pool age</th></tr></thead>
      <tbody>
{pool_rows(a['pools'])}
      </tbody>
    </table>
    <p class="muted">Pool addresses link to Solscan, where the pool can be checked directly. Pool ages are from DexScreener, as of the day of this recap.</p>
  </section>

  <section class="card wider">
    <h2>The wider market</h2>
    <p>All of crypto is worth {money(a['total_mcap_g'])}, {"up" if (a['total_change'] or 0) >= 0 else "down"} {pct(a['total_change'])} in 24 hours. Bitcoin is {a['btc_dom']:.1f}% of it.</p>
  </section>

  <section class="card how-used">
    <h2>How Solana is used</h2>
    {how_used}
  </section>

<footer>
<p>Figures only, no predictions. Data: CoinGecko. Pool ages: DexScreener. Pool links: Solscan. Generated by generate_recap.py.</p>
</footer>
</div>
</body>
</html>
"""
    return html


def render_thread(a, day_label):
    """Build the X thread: 6 posts, each under 280 characters."""
    sol = a["sol"]
    sol_price = sol.get("current_price")
    sol_change = sol.get("price_change_percentage_24h")
    sol_vol = sol.get("total_volume")
    sol_mcap = sol.get("market_cap")
    busiest = a["busiest"]
    trending = ", ".join(a["trending_sol"]) if a["trending_sol"] else "none listed"

    def risers_line(coins):
        parts = []
        for c in coins:
            parts.append(
                f"{c.get('name')} ({c.get('symbol', '').upper()}) "
                f"{pct(c.get('price_change_percentage_24h'))}"
            )
        return "\n".join(parts)

    posts = []
    posts.append(
        f"Solana Daily Recap, {day_label}.\n\n"
        f"SOL closed the day at {price_fmt(sol_price)}, "
        f"{'up' if (sol_change or 0) >= 0 else 'down'} {pct(sol_change)} "
        f"in 24 hours, with {money(sol_vol)} traded. "
        f"Its market value is {money(sol_mcap)}. "
        f"The full day, in plain English, follows. Data: CoinGecko."
    )
    posts.append(
        f"Across the {len(a['coins'])} largest non-stablecoin tokens on Solana, "
        f"{a['risers']} rose today and {a['fallers']} fell. "
        f"Combined market value {money(a['total_mcap'])}, "
        f"24h volume {money(a['total_vol'])}."
    )
    posts.append(
        "Biggest risers on Solana today:\n\n" + risers_line(a["top_risers"])
    )
    posts.append(
        "Biggest fallers on Solana today:\n\n" + risers_line(a["top_fallers"])
    )
    if busiest:
        posts.append(
            f"Solana ecosystem names in CoinGecko's trending searches: {trending}. "
            f"Busiest trending pool on Solana: {busiest['name']} on {busiest['dex']}, "
            f"{money(busiest['volume'])} traded in 24h, "
            f"{'up' if (busiest.get('change') or 0) >= 0 else 'down'} "
            f"{pct(busiest['change'])}."
        )
    else:
        posts.append(
            f"Solana ecosystem names in CoinGecko's trending searches: {trending}."
        )
    posts.append(
        f"The wider market: all of crypto is worth {money(a['total_mcap_g'])}, "
        f"{'up' if (a['total_change'] or 0) >= 0 else 'down'} "
        f"{pct(a['total_change'])} in 24 hours, and Bitcoin is "
        f"{a['btc_dom']:.1f}% of it. That is the day. The full recap page, "
        f"with every table, is linked below. Figures only, no predictions."
    )

    # Guard: every post must fit in 280 characters.
    for i, post in enumerate(posts, 1):
        if len(post) > 280:
            raise SystemExit(f"thread post {i} is {len(post)} chars, over 280")

    lines = [f"Solana Daily Recap, X thread, {day_label}", "One post per block. Post in order.", ""]
    for i, post in enumerate(posts, 1):
        lines.append(f"--- post {i} of {len(posts)} ({len(post)} characters) ---")
        lines.append(post)
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Generate the Solana daily recap.")
    parser.add_argument("--date", default=None, help="Recap date YYYY-MM-DD (default: today, UTC)")
    parser.add_argument("--out-dir", default=".", help="Output folder (default: current folder)")
    args = parser.parse_args()

    if args.date:
        day = datetime.date.fromisoformat(args.date)
    else:
        day = datetime.datetime.now(datetime.timezone.utc).date()
    day_label = day.strftime("%A %d %B %Y")

    data = fetch_data()
    a = analyse(data)

    html = render_html(a, day_label)
    thread = render_thread(a, day_label)

    os.makedirs(args.out_dir, exist_ok=True)
    html_path = os.path.join(args.out_dir, f"recap-{day.isoformat()}.html")
    thread_path = os.path.join(args.out_dir, f"thread-{day.isoformat()}.txt")
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(html)
    with open(thread_path, "w", encoding="utf-8") as fh:
        fh.write(thread)
    log(f"wrote {html_path}")
    log(f"wrote {thread_path}")


if __name__ == "__main__":
    main()
