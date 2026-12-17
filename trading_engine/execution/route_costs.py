"""
What a round trip really costs per coin on Uniswap V3 Polygon. Measured with the
Quoter for 2,500 USDC on 2026-10-31; see android's PolygonRoutes, which holds the
routes these belong to. Only these coins have a usable route.
"""
from __future__ import annotations

ROUND_TRIP_COST = {
    "WETH/USDC": 0.0037,
    "LINK/USDC": 0.0063,
    "WMATIC/USDC": 0.0104,
    "WBTC/USDC": 0.0112,
    "AAVE/USDC": 0.0122,
    "UNI/USDC": 0.0204,
    "LDO/USDC": 0.0437,
}

# Simulation only (added December 2026 at the user's request): big coins that
# have no Polygon route, at what a round trip costs on a large exchange (0.1%
# fee per side plus spread). They can never be bought through the wallet.
SIM_ONLY_COST = {
    f"{coin}/USDC": 0.003
    for coin in ("SOL", "XRP", "ADA", "DOGE", "AVAX", "DOT", "LTC", "BCH", "ATOM", "NEAR")
}
SIMULATION_COST = {**ROUND_TRIP_COST, **SIM_ONLY_COST}


def slippage_bps_by_symbol(taker_fee: float = 0.001) -> dict[str, float]:
    """Per-side slippage for PaperExchange, so that fee + slippage on both
    sides adds up to the measured round trip."""
    return {symbol: (cost / 2 - taker_fee) * 10_000 for symbol, cost in SIMULATION_COST.items()}
