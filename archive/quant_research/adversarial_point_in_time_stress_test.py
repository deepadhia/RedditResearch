"""Adversarial Point-in-Time Stress Test for Quantitative Momentum on NSE.

Goal: Actively attempt to BREAK the Clenow Momentum algorithm by injecting
historical Nifty 50 fallen giants, bankruptcies, and disaster stocks that collapsed 70% to 98%:
- YESBANK.NS (Nifty 50 until March 2020: Collapsed 96% from Rs. 400 to Rs. 15)
- ZEEL.NS (Nifty 50 until Sep 2020: Collapsed 78% from Rs. 600 to Rs. 130)
- IDEA.NS (Vodafone Idea, Nifty 50 until 2017: Collapsed 90% from Rs. 120 to Rs. 6)
- BHEL.NS (Former Nifty 50 darling: Collapsed 80% from Rs. 280 to Rs. 35)
- SUZLON.NS (Nifty 50 in 2008: Collapsed 98% from Rs. 400 to Rs. 3)
- VEDL.NS (Nifty 50 until 2020: Severe debt & commodity crashes)

Tested alongside legitimate historical constituents:
- RELIANCE.NS, TCS.NS, HDFCBANK.NS, INFY.NS, ITC.NS, SUNPHARMA.NS, TITAN.NS, ICICIBANK.NS, SBIN.NS, HCLTECH.NS

Period: 2015 to 2026 (11 Years covering NBFC crisis, COVID, Yes Bank collapse, Rate hikes)
Friction: 0.20% round-trip STT and fees.
"""
import logging
import numpy as np
import pandas as pd
import yfinance as yf
from typing import Dict, List, Tuple, Any

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("AdversarialStressTest")

# True historical mix: winners + catastrophic fallen angels
ADVERSARIAL_UNIVERSE = [
    # Fallen Giants / Disasters that were in Nifty 50 during this period
    "YESBANK.NS", "ZEEL.NS", "IDEA.NS", "BHEL.NS", "SUZLON.NS", "VEDL.NS",
    # Stable Historical Blue Chips
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ITC.NS",
    "SUNPHARMA.NS", "TITAN.NS", "ICICIBANK.NS", "SBIN.NS", "HCLTECH.NS"
]

BENCHMARK_TICKER = "^NSEI"
FRICTION_PER_TRADE = 0.0010  # 0.10% each side = 0.20% round-trip


def download_adversarial_data() -> Tuple[pd.DataFrame, Dict[str, pd.DataFrame]]:
    logger.info("Downloading historical data for adversarial universe (2015 - 2026)...")
    all_symbols = [BENCHMARK_TICKER] + ADVERSARIAL_UNIVERSE
    raw = yf.download(all_symbols, start="2014-01-01", progress=False, group_by="ticker", auto_adjust=True)

    benchmark_df = raw[BENCHMARK_TICKER].dropna().copy()
    stock_dict = {}
    for t in ADVERSARIAL_UNIVERSE:
        try:
            df = raw[t].dropna().copy()
            if len(df) >= 1500:
                stock_dict[t] = df
        except Exception:
            continue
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


def run_adversarial_backtest(
    nifty_df: pd.DataFrame, 
    stock_dict: Dict[str, pd.DataFrame],
    top_n: int = 4
) -> Dict[str, Any]:
    # Start in 2015 to give 1 year warmup for indicators
    n_slice = nifty_df.loc["2015-01-01":"2026-10-26"]
    monthly_dates = n_slice["Close"].resample("ME").last().index

    portfolio_values = [100000.0]
    portfolio_dates = [monthly_dates[0]]
    current_holdings = []
    
    trade_log = []
    disaster_stock_picks = []

    for i in range(len(monthly_dates) - 1):
        dt = monthly_dates[i]
        next_dt = monthly_dates[i + 1]

        # 1. Macro Regime Check on Nifty 50
        nifty_history = nifty_df.loc[:dt, "Close"]
        nifty_cur = nifty_history.iloc[-1]
        nifty_sma200 = nifty_history.rolling(200).mean().iloc[-1]
        is_bull = nifty_cur > nifty_sma200

        # Cash / liquid yield during bear markets (6% annual)
        if not is_bull:
            days_held = (next_dt - dt).days
            yield_return = (0.06 / 365.25) * days_held
            new_val = portfolio_values[-1] * (1.0 + yield_return)
            portfolio_values.append(new_val)
            portfolio_dates.append(next_dt)
            current_holdings = []
            continue

        # 2. Score candidate stocks
        scores = []
        for ticker, df in stock_dict.items():
            s_history = df.loc[:dt, "Close"]
            if len(s_history) < 100:
                continue
            cur_price = s_history.iloc[-1]
            sma_100 = s_history.rolling(100).mean().iloc[-1]
            
            # Clenow Filter: Stock must be above 100-day SMA
            if cur_price > sma_100:
                score = calculate_momentum_score(s_history, window=90)
                if score > 0:
                    scores.append((ticker, score))

        scores.sort(key=lambda x: x[1], reverse=True)
        top_stocks = [t for t, _ in scores[:top_n]]

        if not top_stocks:
            days_held = (next_dt - dt).days
            yield_return = (0.06 / 365.25) * days_held
            new_val = portfolio_values[-1] * (1.0 + yield_return)
            portfolio_values.append(new_val)
            portfolio_dates.append(next_dt)
            current_holdings = []
            continue

        # Log any disaster stock selections
        fallen_angels = ["YESBANK.NS", "ZEEL.NS", "IDEA.NS", "BHEL.NS", "SUZLON.NS", "VEDL.NS"]
        for t in top_stocks:
            if t in fallen_angels:
                disaster_stock_picks.append({
                    "ticker": t.replace(".NS", ""),
                    "date": dt.strftime("%Y-%m-%d"),
                    "score": round([s for tk, s in scores if tk == t][0], 1)
                })

        # 3. Monthly Return with transaction friction (0.20% roundtrip)
        period_rets = []
        for t in top_stocks:
            df = stock_dict[t]
            fwd = df.loc[dt:next_dt, "Close"]
            if len(fwd) >= 2:
                fee = (FRICTION_PER_TRADE * 2) if t not in current_holdings else 0.0
                ret = (fwd.iloc[-1] / fwd.iloc[0]) - 1.0 - fee
                period_rets.append(ret)
                trade_log.append({
                    "date": dt.strftime("%Y-%m-%d"),
                    "ticker": t.replace(".NS", ""),
                    "month_ret": round(ret * 100, 2)
                })

        avg_ret = np.mean(period_rets) if period_rets else 0.0
        new_val = portfolio_values[-1] * (1.0 + avg_ret)
        portfolio_values.append(new_val)
        portfolio_dates.append(next_dt)
        current_holdings = top_stocks

    pv = pd.Series(portfolio_values, index=portfolio_dates)
    total_ret = (pv.iloc[-1] / pv.iloc[0]) - 1.0
    years = (pv.index[-1] - pv.index[0]).days / 365.25
    cagr = (pv.iloc[-1] / pv.iloc[0]) ** (1.0 / years) - 1.0
    max_dd = ((pv - pv.cummax()) / pv.cummax()).min()

    # Benchmark comparison
    b_cum = (1 + n_slice["Close"].pct_change().fillna(0)).cumprod()
    bench_cagr = (b_cum.iloc[-1] ** (1.0 / years)) - 1.0
    bench_max_dd = ((b_cum - b_cum.cummax()) / b_cum.cummax()).min()

    return {
        "start_date": pv.index[0].strftime("%Y-%m-%d"),
        "end_date": pv.index[-1].strftime("%Y-%m-%d"),
        "years": round(years, 1),
        "total_return": total_ret,
        "cagr": cagr,
        "max_drawdown": max_dd,
        "bench_cagr": bench_cagr,
        "bench_max_dd": bench_max_dd,
        "disaster_stock_picks": disaster_stock_picks,
        "worst_monthly_loss": min(t["month_ret"] for t in trade_log) if trade_log else 0.0,
        "best_monthly_gain": max(t["month_ret"] for t in trade_log) if trade_log else 0.0,
        "trade_log": trade_log
    }


if __name__ == "__main__":
    nifty_df, stock_dict = download_adversarial_data()
    res = run_adversarial_backtest(nifty_df, stock_dict)

    print("\n" + "="*75)
    print("      ADVERSARIAL STRESS TEST: TESTING WITH FALLEN DISASTER STOCKS")
    print("="*75)
    print(f"Period: {res['start_date']} to {res['end_date']} ({res['years']} Years)")
    print(f"Universe: Winners + Catastrophic Fallen Angels (YESBANK, ZEEL, IDEA, BHEL, VEDL, SUZLON)")
    print("\n[PERFORMANCE COMPARISON]")
    print(f"• NIFTY 50 BUY & HOLD CAGR:     {res['bench_cagr']*100:.2f}% | Max Drawdown: {res['bench_max_dd']*100:.2f}%")
    print(f"• ADVERSARIAL MOMENTUM CAGR:    {res['cagr']*100:.2f}% | Max Drawdown: {res['max_drawdown']*100:.2f}%")
    print(f"• Outperformance (Alpha):       {(res['cagr'] - res['bench_cagr'])*100:+.2f}% per year")

    print(f"\n[SINGLE MONTH EXTREMES]")
    print(f"• Best Single Stock Month:      +{res['best_monthly_gain']:.2f}%")
    print(f"• Worst Single Stock Month:     {res['worst_monthly_loss']:.2f}%")

    print(f"\n[DID THE ALGORITHM BUY THE DISASTER STOCKS?]")
    print(f"Total times a disaster stock was selected: {len(res['disaster_stock_picks'])}")
    if res['disaster_stock_picks']:
        # Show first 10 occurrences
        seen = set()
        for p in res['disaster_stock_picks']:
            if p['ticker'] not in seen:
                print(f"  [ALERT] Selected {p['ticker']} on {p['date']} with momentum score {p['score']}")
                seen.add(p['ticker'])

    print("\n" + "="*75)
