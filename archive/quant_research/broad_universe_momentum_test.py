"""Broad-Universe Momentum Test on NSE (35+ Liquid Stocks).

Tests the Fundamental Law of Active Management:
Alpha requires BREADTH. When you force a 10-stock portfolio out of only 16 stocks (38% toxic),
the algorithm is forced to buy mediocrity.
When you select from 35-40 stocks (Nifty 100 scale), keeping the exact same disaster stocks,
does true alpha emerge?

Adversarial disaster stocks STILL INCLUDED: YESBANK, ZEEL, IDEA, BHEL, SUZLON, VEDL
Broader universe leaders included: TRENT, BAJFINANCE, TITAN, BEL, HAL, SUNPHARMA, etc.
"""
import logging
import numpy as np
import pandas as pd
import yfinance as yf
from typing import Dict, List, Tuple, Any

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("BroadUniverseMomentum")

REALISTIC_NIFTY_UNIVERSE = [
    # Fallen Angels (Kept to ensure honesty)
    "YESBANK.NS", "ZEEL.NS", "IDEA.NS", "BHEL.NS", "SUZLON.NS", "VEDL.NS",
    
    # Core Nifty 50 & Nifty 100 leaders across sectors
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS",
    "ITC.NS", "LT.NS", "SBIN.NS", "SUNPHARMA.NS", "TITAN.NS",
    "BAJFINANCE.NS", "TRENT.NS", "BEL.NS", "HAL.NS", "HCLTECH.NS",
    "MARUTI.NS", "NTPC.NS", "POWERGRID.NS", "TATASTEEL.NS", "COALINDIA.NS",
    "KOTAKBANK.NS", "AXISBANK.NS", "ASIANPAINT.NS", "DIVISLAB.NS", "CIPLA.NS",
    "DRREDDY.NS", "WIPRO.NS", "TECHM.NS", "JSWSTEEL.NS", "GRASIM.NS",
    "EICHERMOT.NS", "NESTLEIND.NS", "ULTRACEMCO.NS", "BAJAJFINSV.NS"
]

BENCHMARK_TICKER = "^NSEI"
FRICTION_PER_TRADE = 0.0010  # 0.20% round trip


def fetch_data() -> Tuple[pd.DataFrame, Dict[str, pd.DataFrame]]:
    logger.info("Downloading historical daily data for 35+ NSE stocks (2014 - 2026)...")
    all_symbols = [BENCHMARK_TICKER] + REALISTIC_NIFTY_UNIVERSE
    raw = yf.download(all_symbols, start="2014-01-01", progress=False, group_by="ticker", auto_adjust=True)

    benchmark_df = raw[BENCHMARK_TICKER].dropna().copy()
    stock_dict = {}
    for t in REALISTIC_NIFTY_UNIVERSE:
        try:
            df = raw[t].dropna().copy()
            if len(df) >= 1200:
                stock_dict[t] = df
        except Exception:
            continue
    logger.info(f"Loaded {len(stock_dict)} stocks with complete history.")
    return benchmark_df, stock_dict


def calculate_momentum_score(close_series: pd.Series, window: int = 90) -> float:
    if len(close_series) < window:
        return -999.0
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


def is_quality_candidate(df_slice: pd.DataFrame) -> bool:
    if len(df_slice) < 100:
        return False
    close = df_slice["Close"]
    current_price = float(close.iloc[-1])
    sma_100 = float(close.rolling(100).mean().iloc[-1])

    if current_price < 20.0 or current_price <= sma_100:
        return False
    recent_rets = close.pct_change().tail(60)
    if (recent_rets < -0.15).any():
        return False
    if float(recent_rets.std() * np.sqrt(252)) > 0.55:
        return False
    return True


def run_broad_simulation(
    nifty_df: pd.DataFrame, 
    stock_dict: Dict[str, pd.DataFrame],
    top_n: int = 8
) -> Dict[str, Any]:
    n_slice = nifty_df.loc["2015-01-01":"2026-10-26"]
    trading_days = n_slice.index

    capital = 100000.0
    cash = capital
    positions: Dict[str, Dict[str, float]] = {}
    portfolio_equity = []
    stopped_out = 0
    last_rebalance_month = None

    for i in range(len(trading_days) - 1):
        today = trading_days[i]
        tomorrow = trading_days[i + 1]

        # Liquid yield on unallocated cash (6.5% annual)
        cash += cash * (0.065 / 365.25)

        # Value portfolio
        today_equity = cash
        for ticker, pos in list(positions.items()):
            df = stock_dict[ticker]
            if today in df.index:
                price = float(df.loc[today, "Close"])
                today_equity += pos["shares"] * price
                pos["peak_price"] = max(pos["peak_price"], price)
            else:
                today_equity += pos["shares"] * pos["entry_price"]

        portfolio_equity.append((today, today_equity))

        # Daily emergency stop check (-12% entry or -16% trailing)
        for ticker, pos in list(positions.items()):
            df = stock_dict[ticker]
            if today in df.index:
                price = float(df.loc[today, "Close"])
                loss_from_entry = (price - pos["entry_price"]) / pos["entry_price"]
                trailing_drop = (price - pos["peak_price"]) / pos["peak_price"]

                if loss_from_entry <= -0.12 or trailing_drop <= -0.16:
                    exit_price = float(df.loc[tomorrow, "Open"]) * (1.0 - FRICTION_PER_TRADE) if tomorrow in df.index else price
                    cash += pos["shares"] * exit_price
                    stopped_out += 1
                    del positions[ticker]

        # Monthly Rebalance
        current_month = today.month
        is_month_end = (i == len(trading_days) - 2) or (trading_days[i + 1].month != current_month)

        if is_month_end and (current_month != last_rebalance_month):
            last_rebalance_month = current_month

            # Nifty 200 SMA regime check
            n_hist = nifty_df.loc[:today, "Close"]
            n_cur = float(n_hist.iloc[-1])
            n_sma200 = float(n_hist.rolling(200).mean().iloc[-1])
            is_bull = n_cur > n_sma200

            if not is_bull:
                for ticker, pos in list(positions.items()):
                    df = stock_dict[ticker]
                    exit_price = float(df.loc[tomorrow, "Open"]) * (1.0 - FRICTION_PER_TRADE) if tomorrow in df.index else pos["peak_price"]
                    cash += pos["shares"] * exit_price
                positions.clear()
                continue

            # Candidate ranking
            candidates = []
            for ticker, df in stock_dict.items():
                s_hist = df.loc[:today]
                if is_quality_candidate(s_hist):
                    score = calculate_momentum_score(s_hist["Close"], window=90)
                    if score > 0:
                        candidates.append((ticker, score))

            candidates.sort(key=lambda x: x[1], reverse=True)
            target_tickers = [t for t, _ in candidates[:top_n]]

            # Reconcile exits
            for ticker in list(positions.keys()):
                if ticker not in target_tickers:
                    df = stock_dict[ticker]
                    exit_price = float(df.loc[tomorrow, "Open"]) * (1.0 - FRICTION_PER_TRADE) if tomorrow in df.index else float(df.loc[:today, "Close"].iloc[-1])
                    cash += positions[ticker]["shares"] * exit_price
                    del positions[ticker]

            # Reallocate
            if target_tickers:
                tot_eq = cash + sum(pos["shares"] * float(stock_dict[t].loc[:today, "Close"].iloc[-1]) for t, pos in positions.items() if t in stock_dict and today in stock_dict[t].index)
                target_alloc = tot_eq / top_n

                for ticker in target_tickers:
                    df = stock_dict[ticker]
                    open_price = float(df.loc[tomorrow, "Open"]) * (1.0 + FRICTION_PER_TRADE) if tomorrow in df.index else float(df.loc[:today, "Close"].iloc[-1])
                    if ticker not in positions and cash >= target_alloc * 0.4:
                        alloc = min(cash, target_alloc)
                        shares = int(alloc / open_price)
                        if shares > 0:
                            cash -= shares * open_price
                            positions[ticker] = {"shares": shares, "entry_price": open_price, "peak_price": open_price}

    # Final valuation
    final_eq = cash
    last_day = trading_days[-1]
    for ticker, pos in positions.items():
        final_eq += pos["shares"] * float(stock_dict[ticker].loc[:last_day, "Close"].iloc[-1])

    eq_series = pd.Series([val for _, val in portfolio_equity], index=[dt for dt, _ in portfolio_equity])
    years = (eq_series.index[-1] - eq_series.index[0]).days / 365.25
    cagr = ((final_eq / capital) ** (1.0 / years)) - 1.0
    max_dd = ((eq_series - eq_series.cummax()) / eq_series.cummax()).min()

    b_cum = (1 + n_slice["Close"].pct_change().fillna(0)).cumprod()
    bench_cagr = (b_cum.iloc[-1] ** (1.0 / years)) - 1.0
    bench_max_dd = ((b_cum - b_cum.cummax()) / b_cum.cummax()).min()

    return {
        "start_date": eq_series.index[0].strftime("%Y-%m-%d"),
        "end_date": eq_series.index[-1].strftime("%Y-%m-%d"),
        "years": round(years, 1),
        "initial_capital": capital,
        "final_equity": final_eq,
        "total_return_pct": ((final_eq - capital) / capital) * 100,
        "cagr": cagr,
        "max_drawdown": max_dd,
        "bench_cagr": bench_cagr,
        "bench_max_dd": bench_max_dd,
        "stopped_out": stopped_out
    }


if __name__ == "__main__":
    nifty_df, stock_dict = fetch_data()
    res = run_broad_simulation(nifty_df, stock_dict, top_n=8)

    print("\n" + "="*75)
    print("      BROAD-UNIVERSE MOMENTUM AUDIT: NIFTY 100 BREADTH (35+ STOCKS)")
    print("="*75)
    print(f"Period: {res['start_date']} to {res['end_date']} ({res['years']} Years)")
    print("Adversarial Disasters INCLUDED: YESBANK, ZEEL, IDEA, BHEL, SUZLON, VEDL")
    print(f"Candidate Universe Size: {len(stock_dict)} Stocks (Top 8 Selected)")

    print("\n[PERFORMANCE RESULTS]")
    print(f"• Initial Capital:              Rs. {res['initial_capital']:,.2f}")
    print(f"• Final Equity:                 Rs. {res['final_equity']:,.2f}")
    print(f"• Total Net Return:             {res['total_return_pct']:.2f}% (After 0.20% STT/Fees)")
    print(f"• Net CAGR:                     {res['cagr']*100:.2f}%")
    print(f"• Max Portfolio Drawdown:       {res['max_drawdown']*100:.2f}%")

    print("\n[BENCHMARK COMPARISON]")
    print(f"• Nifty 50 Buy & Hold CAGR:     {res['bench_cagr']*100:.2f}% | Max Drawdown: {res['bench_max_dd']*100:.2f}%")
    alpha = (res['cagr'] - res['bench_cagr']) * 100
    print(f"• Net Alpha Generated:          {alpha:+.2f}% per year")
    print("="*75)
