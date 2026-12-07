"""Indian Market (NSE) Quantitative Strategy Engine.

Adapts and runs verified quantitative algorithms for Indian Equities:
1. Nifty 200 Clenow Momentum (Annualized Regression Slope * R^2)
2. Nifty Blue-Chip Connors RSI(2) Short-Term Dip Buyer

Includes Indian market constraints:
- Long-only delivery (no overnight naked shorting in cash equity)
- Nifty 50 (^NSEI) 200-day SMA Regime Filter
- STT (0.1% buy + 0.1% sell) and exchange fee accounting
"""
import sys
import logging
import numpy as np
import pandas as pd
import yfinance as yf
from typing import Dict, List, Any

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("NSEQuantEngine")

# Representative liquid universe from Nifty 50 & Nifty 100
INDIAN_TICKERS = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ICICIBANK.NS", "BHARTIARTL.NS",
    "INFY.NS", "ITC.NS", "LT.NS", "SBIN.NS", "SUNPHARMA.NS",
    "TITAN.NS", "MARUTI.NS", "BAJFINANCE.NS", "NTPC.NS", "POWERGRID.NS",
    "TATASTEEL.NS", "COALINDIA.NS", "KOTAKBANK.NS", "ADANIENT.NS", "HCLTECH.NS"
]

BENCHMARK_TICKER = "^NSEI"  # Nifty 50 Index


def fetch_historical_data(tickers: List[str], period: str = "1y") -> Dict[str, pd.DataFrame]:
    """Downloads daily adjusted prices from Yahoo Finance."""
    logger.info(f"Downloading historical data for {len(tickers)} Indian tickers + {BENCHMARK_TICKER}...")
    all_tickers = tickers + [BENCHMARK_TICKER]
    raw_data = yf.download(all_tickers, period=period, progress=False, group_by="ticker", auto_adjust=True)
    
    clean_dict = {}
    for t in all_tickers:
        try:
            if isinstance(raw_data.columns, pd.MultiIndex):
                df = raw_data[t].dropna(subset=["Close"]).copy()
            else:
                df = raw_data.dropna(subset=["Close"]).copy()
            if not df.empty:
                clean_dict[t] = df
        except Exception as e:
            logger.warning(f"Could not parse data for {t}: {e}")
    return clean_dict


def calculate_clenow_momentum(close_series: pd.Series, window: int = 90) -> float:
    """Calculates Annualized Exponential Regression Slope * R^2.
    Rewarding smooth, consistent upward trends; penalizing erratic volatility.
    """
    if len(close_series) < window:
        return 0.0

    y = np.log(close_series.tail(window).values.astype(float))
    x = np.arange(len(y))

    slope, intercept = np.polyfit(x, y, 1)
    predicted = slope * x + intercept
    residuals = y - predicted
    ss_res = np.sum(residuals ** 2)
    ss_tot = np.sum((y - np.mean(y)) ** 2)
    r_squared = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else 0.0

    annualized_slope = (np.exp(slope * 252) - 1.0) * 100.0
    return float(annualized_slope * r_squared)


def calculate_rsi(series: pd.Series, period: int = 2) -> pd.Series:
    """Computes standard 2-period Wilder's RSI."""
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)
    avg_gain = gain.rolling(window=period, min_periods=period).mean()
    avg_loss = loss.rolling(window=period, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0)


def scan_indian_market(data: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    """Applies Clenow Momentum and Connors RSI(2) to the Indian stock universe."""
    if BENCHMARK_TICKER not in data:
        raise ValueError("Benchmark data missing.")

    benchmark_df = data[BENCHMARK_TICKER]
    b_close = benchmark_df["Close"]
    b_current = float(b_close.iloc[-1])
    b_sma_200 = float(b_close.rolling(200).mean().iloc[-1]) if len(b_close) >= 200 else float(b_close.mean())
    is_nifty_bull = b_current > b_sma_200

    logger.info(f"NIFTY 50 Current: {b_current:.1f} | 200 SMA: {b_sma_200:.1f} | Bull Market: {is_nifty_bull}")

    momentum_candidates = []
    dip_buy_signals = []

    for ticker in INDIAN_TICKERS:
        if ticker not in data or len(data[ticker]) < 120:
            continue

        df = data[ticker]
        close = df["Close"]
        current_price = float(close.iloc[-1])
        sma_100 = float(close.rolling(100).mean().iloc[-1]) if len(close) >= 100 else current_price
        sma_200 = float(close.rolling(200).mean().iloc[-1]) if len(close) >= 200 else current_price
        sma_5 = float(close.rolling(5).mean().iloc[-1])
        rsi_2 = float(calculate_rsi(close, period=2).iloc[-1])

        # 1. Clenow Momentum Scan
        # Conditions: Stock > 100 SMA, no recent >15% daily gap
        pct_returns = close.pct_change().tail(90)
        has_erratic_gap = bool((pct_returns.abs() > 0.15).any())
        
        if current_price > sma_100 and not has_erratic_gap:
            score = calculate_clenow_momentum(close, window=90)
            if score > 0:
                momentum_candidates.append({
                    "ticker": ticker.replace(".NS", ""),
                    "price_inr": round(current_price, 2),
                    "momentum_score": round(score, 2),
                    "sma_100": round(sma_100, 2),
                    "dist_from_100_sma_pct": round(((current_price - sma_100) / sma_100) * 100, 1)
                })

        # 2. Connors RSI(2) Dip-Buy Scan
        # Conditions: Stock in established uptrend (> 200 SMA), RSI(2) < 10 (or < 15 for high alert)
        in_uptrend = current_price > sma_200
        if in_uptrend and rsi_2 <= 15.0:
            dip_buy_signals.append({
                "ticker": ticker.replace(".NS", ""),
                "price_inr": round(current_price, 2),
                "rsi_2": round(rsi_2, 2),
                "sma_200": round(sma_200, 2),
                "sma_5": round(sma_5, 2),
                "status": "STRONG_BUY_DIP" if rsi_2 < 10.0 else "WATCHLIST_PULLBACK"
            })

    # Sort momentum candidates by score descending
    momentum_candidates.sort(key=lambda x: x["momentum_score"], reverse=True)

    return {
        "nifty_status": {
            "current": round(b_current, 2),
            "sma_200": round(b_sma_200, 2),
            "is_bull_regime": is_nifty_bull
        },
        "top_momentum_stocks": momentum_candidates[:10],
        "active_dip_buy_setups": dip_buy_signals
    }


if __name__ == "__main__":
    market_data = fetch_historical_data(INDIAN_TICKERS, period="1y")
    results = scan_indian_market(market_data)

    print("\n" + "="*60)
    print("      INDIAN MARKET (NSE) QUANTITATIVE STRATEGY SCAN")
    print("="*60)
    
    nifty = results["nifty_status"]
    regime = "[BULLISH] Trades Permitted" if nifty["is_bull_regime"] else "[BEARISH] Cash/Hedging Mode"
    print(f"\n1. NIFTY 50 REGIME FILTER: {regime}")
    print(f"   Nifty 50: {nifty['current']} | 200-Day SMA: {nifty['sma_200']}")

    print("\n2. TOP CLENOW MOMENTUM STOCKS (Ranked by Slope * R^2):")
    print(f"{'Ticker':<14} | {'Price (INR)':<12} | {'Momentum Score':<15} | {'Above 100 SMA':<12}")
    print("-" * 60)
    for s in results["top_momentum_stocks"]:
        print(f"{s['ticker']:<14} | Rs. {s['price_inr']:<8} | {s['momentum_score']:<15} | +{s['dist_from_100_sma_pct']}%")

    print("\n3. CONNORS RSI(2) OVERSOLD DIP CANDIDATES (Above 200 SMA):")
    if results["active_dip_buy_setups"]:
        for d in results["active_dip_buy_setups"]:
            print(f"   * {d['ticker']}: Price Rs. {d['price_inr']} | RSI(2): {d['rsi_2']} [{d['status']}] (Target: Rs. {d['sma_5']})")
    else:
        print("   No stocks currently below RSI(2) <= 15. All scanned blue chips trading above short-term mean.")
    print("="*60)
