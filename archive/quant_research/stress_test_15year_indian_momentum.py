"""15+ Year Multi-Cycle Empirical Stress Test on Indian Equities (NSE).

Tests Clenow Momentum across ALL historical market regimes from 2008 to 2026:
1. 2008-2009 Global Financial Crisis (-60% crash)
2. 2010-2013 Sideways / Policy Paralysis / Taper Tantrum Bear Market
3. 2014-2019 Pre-COVID Structural Growth & 2018 NBFC Crisis
4. 2020-2021 COVID Crash (-40%) & Liquidity Bull
5. 2022-2026 Rate Hikes & Recent Regime

Zero look-ahead bias, 0.20% round-trip friction for STT and exchange fees.
"""
import logging
import numpy as np
import pandas as pd
import yfinance as yf
from typing import Dict, List, Tuple, Any

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("NSEMultiCycleAudit")

# Long-standing blue chips with continuous data since 2007-2008
LONG_TERM_TICKERS = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS",
    "ITC.NS", "LT.NS", "SBIN.NS", "SUNPHARMA.NS", "TITAN.NS",
    "MARUTI.NS", "TATASTEEL.NS", "NTPC.NS", "POWERGRID.NS", "HCLTECH.NS"
]

BENCHMARK_TICKER = "^NSEI"
FRICTION_PER_TRADE = 0.0010  # 0.10% each side = 0.20% round trip


def fetch_multi_cycle_data() -> Tuple[pd.DataFrame, Dict[str, pd.DataFrame]]:
    logger.info("Downloading historical data back to 2008...")
    all_symbols = [BENCHMARK_TICKER] + LONG_TERM_TICKERS
    raw = yf.download(all_symbols, start="2008-01-01", progress=False, group_by="ticker", auto_adjust=True)

    benchmark_df = raw[BENCHMARK_TICKER].dropna().copy()
    stock_dict = {}
    for t in LONG_TERM_TICKERS:
        try:
            df = raw[t].dropna().copy()
            if len(df) >= 2000:  # Require at least 8-10 years of data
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


def run_portfolio_simulation(
    nifty_df: pd.DataFrame, 
    stock_dict: Dict[str, pd.DataFrame], 
    start_year: str, 
    end_year: str,
    top_n: int = 4
) -> Dict[str, Any]:
    """Runs a strict monthly rebalance momentum backtest over a specific date range."""
    n_slice = nifty_df.loc[start_year:end_year]
    if len(n_slice) < 50:
        return {}

    monthly_dates = n_slice["Close"].resample("ME").last().index
    if len(monthly_dates) < 3:
        return {}

    # Buy & Hold benchmark
    bench_cum = (1 + n_slice["Close"].pct_change().fillna(0)).cumprod()
    bench_ret = bench_cum.iloc[-1] - 1.0
    bench_dd = ((bench_cum - bench_cum.cummax()) / bench_cum.cummax()).min()
    years = (n_slice.index[-1] - n_slice.index[0]).days / 365.25
    bench_cagr = (bench_cum.iloc[-1] ** (1.0 / years)) - 1.0 if years > 0 else 0.0

    portfolio_values = [100000.0]
    portfolio_dates = [monthly_dates[0]]
    current_holdings = []

    for i in range(len(monthly_dates) - 1):
        dt = monthly_dates[i]
        next_dt = monthly_dates[i + 1]

        # 1. Macro Regime Check on Nifty 50
        nifty_history = nifty_df.loc[:dt, "Close"]
        if len(nifty_history) < 200:
            continue
        nifty_cur = nifty_history.iloc[-1]
        nifty_sma200 = nifty_history.rolling(200).mean().iloc[-1]
        is_bull = nifty_cur > nifty_sma200

        # Cash / liquid yield if bear market (6% annual risk-free rate)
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

        # 3. Monthly Return with transaction friction (0.20% roundtrip)
        period_rets = []
        for t in top_stocks:
            df = stock_dict[t]
            fwd = df.loc[dt:next_dt, "Close"]
            if len(fwd) >= 2:
                fee = (FRICTION_PER_TRADE * 2) if t not in current_holdings else 0.0
                ret = (fwd.iloc[-1] / fwd.iloc[0]) - 1.0 - fee
                period_rets.append(ret)

        avg_ret = np.mean(period_rets) if period_rets else 0.0
        new_val = portfolio_values[-1] * (1.0 + avg_ret)
        portfolio_values.append(new_val)
        portfolio_dates.append(next_dt)
        current_holdings = top_stocks

    pv = pd.Series(portfolio_values, index=portfolio_dates)
    total_ret = (pv.iloc[-1] / pv.iloc[0]) - 1.0
    cagr = (pv.iloc[-1] / pv.iloc[0]) ** (1.0 / years) - 1.0 if years > 0 else 0.0
    max_dd = ((pv - pv.cummax()) / pv.cummax()).min()

    return {
        "start_date": n_slice.index[0].strftime("%Y-%m-%d"),
        "end_date": n_slice.index[-1].strftime("%Y-%m-%d"),
        "years": round(years, 1),
        "bench_total_ret": bench_ret,
        "bench_cagr": bench_cagr,
        "bench_max_dd": bench_dd,
        "strategy_total_ret": total_ret,
        "strategy_cagr": cagr,
        "strategy_max_dd": max_dd,
        "outperformance_cagr": cagr - bench_cagr
    }


if __name__ == "__main__":
    nifty_df, stock_dict = fetch_multi_cycle_data()

    print("\n" + "="*75)
    print("   17-YEAR MULTI-CYCLE STRESS TEST: CLENOW MOMENTUM vs. NIFTY 50")
    print("="*75)

    regimes = [
        ("FULL 17-YEAR PERIOD (2009 - 2026)", "2009-01-01", "2026-10-26"),
        ("CYCLE 1: 2008 GFC CRASH & RECOVERY", "2008-01-01", "2010-12-31"),
        ("CYCLE 2: 2011 - 2013 POLICY PARALYSIS (CHOP/BEAR)", "2011-01-01", "2013-12-31"),
        ("CYCLE 3: 2014 - 2018 STRUCTURAL GROWTH & REFORMS", "2014-01-01", "2018-12-31"),
        ("CYCLE 4: 2019 - 2021 COVID CRASH & LIQUIDITY BOOM", "2019-01-01", "2021-12-31"),
        ("CYCLE 5: 2022 - 2026 RATE HIKES & RECENT REGIME", "2022-01-01", "2026-10-26")
    ]

    for label, start_d, end_d in regimes:
        res = run_portfolio_simulation(nifty_df, stock_dict, start_d, end_d)
        if not res:
            continue
        print(f"\n>>> {label}")
        print(f"    Dates: {res['start_date']} to {res['end_date']} ({res['years']} Years)")
        print(f"    • NIFTY 50 CAGR:        {res['bench_cagr']*100:>6.2f}% | Max Drawdown: {res['bench_max_dd']*100:>6.2f}%")
        print(f"    • CLENOW MOMENTUM CAGR: {res['strategy_cagr']*100:>6.2f}% | Max Drawdown: {res['strategy_max_dd']*100:>6.2f}%")
        alpha = res['outperformance_cagr'] * 100
        sign = "+" if alpha >= 0 else ""
        print(f"    • NET ALPHA (Annual):   {sign}{alpha:>5.2f}% per year (After STT & Fees)")

    print("\n" + "="*75)
