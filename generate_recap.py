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
                "dex": pool["relationships"]["dex"]["data"]["id"],
                "fdv": float(a["fdv_usd"]) if a.get("fdv_usd") else None,
                "volume_24h": float(a["volume_usd"]["h24"] or 0),
                "change_24h": float(a["price_change_percentage"]["h24"] or 0),
                "created": (a.get("pool_created_at") or "")[:10],
            })

    new_pool_names = []
    if data.get("new_pools"):
        for pool in data["new_pools"].get("data", [])[:5]:
            a = pool["attributes"]
            new_pool_names.append({
                "name": a["name"],
                "created": (a.get("pool_created_at") or "")[:10],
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

def coin_rows(coins):
    rows = []
    for c in coins:
