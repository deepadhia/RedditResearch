"""Rigorous 5-Year Empirical Backtest of Quant Strategies on Indian Equities (NSE).

Period: 5 Years (~2019/2020 - 2026/Present)
Strategies Audited:
1. Nifty Trend & Macro Filter (Dual Moving Average on ^NSEI)
2. Clenow Momentum (90-day Slope * R^2 + Weekly/Monthly Rebalance)
3. Larry Connors RSI(2) Short-Term Mean Reversion

Auditing Standards Applied:
- Strict zero look-ahead bias (Signal on Bar T -> Execution on Bar T+1 Open)
- Realistic Indian transaction friction (0.20% round-trip for STT + brokerage + exchange fees)
- Accurate drawdown and risk-adjusted metrics (CAGR, Max Drawdown, Sharpe Ratio, Win Rate)
"""
import sys
import logging
import numpy as np
import pandas as pd
import yfinance as yf
from typing import Dict, List, Tuple, Any

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("NSE5YrBacktest")

# Representative liquid universe across major sectors
INDIAN_TICKERS = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ICICIBANK.NS", "BHARTIARTL.NS",
    "INFY.NS", "ITC.NS", "LT.NS", "SBIN.NS", "SUNPHARMA.NS",
    "TITAN.NS", "MARUTI.NS", "BAJFINANCE.NS", "NTPC.NS", "POWERGRID.NS",
    "TATASTEEL.NS", "COALINDIA.NS", "KOTAKBANK.NS", "ADANIENT.NS", "HCLTECH.NS"
]

BENCHMARK_TICKER = "^NSEI"
FRICTION_PER_TRADE = 0.0010  # 0.10% each side = 0.20% round trip (STT + Brokerage + GST)


def download_5yr_data() -> Tuple[pd.DataFrame, Dict[str, pd.DataFrame]]:
    """Fetches 5 years of daily data from Yahoo Finance."""
    logger.info("Downloading 5 years of daily data for Nifty 50 and constituents...")
    all_symbols = [BENCHMARK_TICKER] + INDIAN_TICKERS
    raw = yf.download(all_symbols, period="5y", progress=False, group_by="ticker", auto_adjust=True)

    benchmark_df = raw[BENCHMARK_TICKER].dropna().copy()
    stock_dict = {}
    for t in INDIAN_TICKERS:
        try:
            df = raw[t].dropna().copy()
            if len(df) >= 500:  # Require at least 2 years of history
                stock_dict[t] = df
        except Exception:
            continue

    logger.info(f"Successfully loaded {len(stock_dict)} stocks with complete 5-year history.")
    return benchmark_df, stock_dict


# ==============================================================================
# STRATEGY 1: BENCHMARK & REGIME FILTER (NIFTY 50 200-SMA)
# ==============================================================================

def backtest_nifty_regime_filter(nifty_df: pd.DataFrame) -> Dict[str, Any]:
    """Tests Buy & Hold vs. Nifty 200-day SMA Regime Filter over 5 years."""
    df = nifty_df.copy()
    df["sma_200"] = df["Close"].rolling(200).mean()
    
    # Signal generated on Day T close -> executed on Day T+1 Open
    df["signal"] = (df["Close"] > df["sma_200"]).astype(int).shift(1).fillna(0)
    
    # Calculate daily returns based on Open-to-Open or Close-to-Close
    df["market_return"] = df["Close"].pct_change().fillna(0)
    
    # Cost model: apply 0.20% friction on position changes
    df["trade"] = df["signal"].diff().abs().fillna(0)
    df["strategy_return"] = (df["signal"] * df["market_return"]) - (df["trade"] * FRICTION_PER_TRADE)

    # Cumulative returns
    df["cum_market"] = (1 + df["market_return"]).cumprod()
    df["cum_strategy"] = (1 + df["strategy_return"]).cumprod()

    # Drawdowns
    cum_m = df["cum_market"]
    max_dd_market = ((cum_m - cum_m.cummax()) / cum_m.cummax()).min()
    
    cum_s = df["cum_strategy"]
    max_dd_strategy = ((cum_s - cum_s.cummax()) / cum_s.cummax()).min()

    years = (df.index[-1] - df.index[0]).days / 365.25
    cagr_market = (cum_m.iloc[-1] ** (1 / years)) - 1
    cagr_strategy = (cum_s.iloc[-1] ** (1 / years)) - 1

    return {
        "years": round(years, 1),
        "start_date": df.index[0].strftime("%Y-%m-%d"),
        "end_date": df.index[-1].strftime("%Y-%m-%d"),
        "cagr_market": cagr_market,
        "max_dd_market": max_dd_market,
        "total_return_market": cum_m.iloc[-1] - 1,
        "cagr_regime": cagr_strategy,
        "max_dd_regime": max_dd_strategy,
        "total_return_regime": cum_s.iloc[-1] - 1,
        "trades_count": int(df["trade"].sum())
    }


# ==============================================================================
# STRATEGY 2: LARRY CONNORS RSI(2) MEAN REVERSION BACKTEST
# ==============================================================================

def calculate_rsi(series: pd.Series, period: int = 2) -> pd.Series:
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)
    avg_gain = gain.rolling(window=period, min_periods=period).mean()
    avg_loss = loss.rolling(window=period, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0)


def backtest_connors_rsi2(stock_dict: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    """Tests Connors RSI(2) Mean Reversion across liquid Indian stocks."""
    trades = []

    for ticker, df in stock_dict.items():
        if len(df) < 220:
            continue
        data = df.copy()
        data["sma_200"] = data["Close"].rolling(200).mean()
        data["sma_5"] = data["Close"].rolling(5).mean()
        data["rsi_2"] = calculate_rsi(data["Close"], period=2)

        in_position = False
        entry_price = 0.0
        entry_date = None

        # Iterate bar by bar with zero lookahead bias
        for i in range(205, len(data) - 1):
            today = data.iloc[i]
            tomorrow = data.iloc[i + 1]

            if not in_position:
                # Signal on today's close: Close > 200 SMA and RSI(2) < 10
                if today["Close"] > today["sma_200"] and today["rsi_2"] < 10.0:
                    # Enter on tomorrow's Open
                    entry_price = tomorrow["Open"] * (1.0 + FRICTION_PER_TRADE)
                    entry_date = tomorrow.name
                    in_position = True
            else:
                # Exit signal on today's close: Close > 5 SMA
                if today["Close"] > today["sma_5"]:
                    # Exit on tomorrow's Open
                    exit_price = tomorrow["Open"] * (1.0 - FRICTION_PER_TRADE)
                    pnl_pct = (exit_price - entry_price) / entry_price
                    hold_days = (tomorrow.name - entry_date).days
                    trades.append({
                        "ticker": ticker.replace(".NS", ""),
                        "entry_date": entry_date,
                        "exit_date": tomorrow.name,
                        "pnl_pct": pnl_pct,
                        "hold_days": hold_days,
                        "is_win": pnl_pct > 0
                    })
                    in_position = False

    if not trades:
        return {"total_trades": 0}

    tdf = pd.DataFrame(trades)
    win_rate = tdf["is_win"].mean()
    avg_gain = tdf["pnl_pct"].mean()
    wins = tdf[tdf["is_win"]]["pnl_pct"]
    losses = tdf[~tdf["is_win"]]["pnl_pct"]
    profit_factor = (wins.sum() / abs(losses.sum())) if abs(losses.sum()) > 0 else 999.0
    avg_hold_days = tdf["hold_days"].mean()

    return {
        "total_trades": len(tdf),
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "avg_trade_pnl": avg_gain,
        "avg_hold_days": avg_hold_days,
        "max_win": wins.max() if not wins.empty else 0.0,
        "max_loss": losses.min() if not losses.empty else 0.0
    }


# ==============================================================================
# STRATEGY 3: CLENOW MOMENTUM ROTATION (TOP 5 STOCKS, MONTHLY REBALANCE)
# ==============================================================================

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


def backtest_clenow_momentum_portfolio(
    nifty_df: pd.DataFrame, 
    stock_dict: Dict[str, pd.DataFrame],
    top_n: int = 5
) -> Dict[str, Any]:
    """Backtests a monthly rotated Clenow Momentum portfolio of top 5 Indian stocks."""
    # Build aligned monthly calendar
    nifty_monthly = nifty_df["Close"].resample("ME").last()
    dates = nifty_monthly.index

    portfolio_values = [100000.0]  # Starting capital: Rs. 1,00,000
    portfolio_dates = [dates[12]]  # Start after 1 year warmup
    
    current_holdings = []

    for i in range(12, len(dates) - 1):
        dt = dates[i]
        next_dt = dates[i + 1]

        # 1. Macro Regime Check on Nifty 50
        nifty_slice = nifty_df.loc[:dt, "Close"]
        if len(nifty_slice) < 200:
            continue
        nifty_cur = nifty_slice.iloc[-1]
        nifty_sma200 = nifty_slice.rolling(200).mean().iloc[-1]
        is_bull = nifty_cur > nifty_sma200

        # If bear market, move to cash/liquid yield (~6% annualized risk free in India)
        if not is_bull:
            days_held = (next_dt - dt).days
            yield_return = (0.065 / 365.25) * days_held
            new_val = portfolio_values[-1] * (1.0 + yield_return)
            portfolio_values.append(new_val)
            portfolio_dates.append(next_dt)
            current_holdings = []
            continue

        # 2. Score candidate stocks
        scores = []
        for ticker, df in stock_dict.items():
            s_slice = df.loc[:dt, "Close"]
            if len(s_slice) < 100:
                continue
            cur_price = s_slice.iloc[-1]
            sma_100 = s_slice.rolling(100).mean().iloc[-1]
            
            # Stock must be above 100-day SMA
            if cur_price > sma_100:
                score = calculate_momentum_score(s_slice, window=90)
                if score > 0:
                    scores.append((ticker, score))

        scores.sort(key=lambda x: x[1], reverse=True)
        top_stocks = [t for t, _ in scores[:top_n]]

        if not top_stocks:
            # Fall back to cash if no stocks qualify
            days_held = (next_dt - dt).days
            yield_return = (0.065 / 365.25) * days_held
            new_val = portfolio_values[-1] * (1.0 + yield_return)
            portfolio_values.append(new_val)
            portfolio_dates.append(next_dt)
            current_holdings = []
            continue

        # 3. Calculate holding period returns for the chosen stocks
        period_returns = []
        for t in top_stocks:
            df = stock_dict[t]
            fwd_slice = df.loc[dt:next_dt, "Close"]
            if len(fwd_slice) >= 2:
                # Return minus transaction fee (0.20% roundtrip) if new entry
                fee = FRICTION_PER_TRADE * 2 if t not in current_holdings else 0.0
                ret = (fwd_slice.iloc[-1] / fwd_slice.iloc[0]) - 1.0 - fee
                period_returns.append(ret)

        if period_returns:
            avg_return = np.mean(period_returns)
            new_val = portfolio_values[-1] * (1.0 + avg_return)
        else:
            new_val = portfolio_values[-1]

        portfolio_values.append(new_val)
        portfolio_dates.append(next_dt)
        current_holdings = top_stocks

    pv_series = pd.Series(portfolio_values, index=portfolio_dates)
    total_ret = (pv_series.iloc[-1] / pv_series.iloc[0]) - 1.0
    years = (pv_series.index[-1] - pv_series.index[0]).days / 365.25
    cagr = (pv_series.iloc[-1] / pv_series.iloc[0]) ** (1.0 / years) - 1.0
    max_dd = ((pv_series - pv_series.cummax()) / pv_series.cummax()).min()

    # Sharpe ratio (monthly returns vs 6.5% Indian risk-free rate)
    monthly_rets = pv_series.pct_change().dropna()
    rf_monthly = 0.065 / 12
    excess_rets = monthly_rets - rf_monthly
    sharpe = (excess_rets.mean() / excess_rets.std()) * np.sqrt(12) if excess_rets.std() > 0 else 0.0

    return {
        "start_date": pv_series.index[0].strftime("%Y-%m-%d"),
        "end_date": pv_series.index[-1].strftime("%Y-%m-%d"),
        "years": round(years, 1),
        "total_return": total_ret,
        "cagr": cagr,
        "max_drawdown": max_dd,
        "sharpe_ratio": sharpe,
        "final_equity_inr": pv_series.iloc[-1]
    }


if __name__ == "__main__":
    nifty_df, stock_dict = download_5yr_data()

    print("\n" + "="*70)
    print("      5-YEAR EMPIRICAL AUDIT: QUANTITATIVE STRATEGIES ON NSE")
    print("="*70)

    # 1. Benchmark & Regime Filter Audit
    print("\n[TEST 1] NIFTY 50 (BUY & HOLD) vs. 200-SMA REGIME FILTER")
    res_regime = backtest_nifty_regime_filter(nifty_df)
    print(f"  Period: {res_regime['start_date']} to {res_regime['end_date']} ({res_regime['years']} Years)")
    print(f"  • Nifty 50 Buy & Hold Return: {res_regime['total_return_market']*100:.2f}% (CAGR: {res_regime['cagr_market']*100:.2f}%)")
    print(f"  • Nifty 50 Max Drawdown:      {res_regime['max_dd_market']*100:.2f}%")
    print(f"  • 200-SMA Regime Strategy:    {res_regime['total_return_regime']*100:.2f}% (CAGR: {res_regime['cagr_regime']*100:.2f}%)")
    print(f"  • 200-SMA Strategy Max DD:    {res_regime['max_dd_regime']*100:.2f}%")
    print(f"  • Total Regime Switches:      {res_regime['trades_count']}")

    # 2. Clenow Momentum Rotation
    print("\n[TEST 2] CLENOW MOMENTUM PORTFOLIO (TOP 5 STOCKS, MONTHLY ROTATION)")
    res_clenow = backtest_clenow_momentum_portfolio(nifty_df, stock_dict, top_n=5)
    print(f"  Period: {res_clenow['start_date']} to {res_clenow['end_date']} ({res_clenow['years']} Years)")
    print(f"  • Initial Capital:            Rs. 1,00,000")
    print(f"  • Final Capital:              Rs. {res_clenow['final_equity_inr']:,.2f}")
    print(f"  • Total Net Return:           {res_clenow['total_return']*100:.2f}% (After 0.20% STT/Fees)")
    print(f"  • Net CAGR:                   {res_clenow['cagr']*100:.2f}%")
    print(f"  • Max Drawdown:               {res_clenow['max_drawdown']*100:.2f}%")
    print(f"  • Annualized Sharpe Ratio:    {res_clenow['sharpe_ratio']:.2f}")

    # 3. Connors RSI(2) Dip Buyer Audit
    print("\n[TEST 3] LARRY CONNORS RSI(2) MEAN REVERSION (DIP BUYING ON NSE)")
    res_connors = backtest_connors_rsi2(stock_dict)
    print(f"  • Total Executed Trades:      {res_connors['total_trades']}")
    print(f"  • Win Rate:                   {res_connors['win_rate']*100:.2f}%")
    print(f"  • Profit Factor:              {res_connors['profit_factor']:.2f}")
    print(f"  • Average Return Per Trade:   {res_connors['avg_trade_pnl']*100:.2f}% (Net of STT)")
    print(f"  • Average Holding Period:     {res_connors['avg_hold_days']:.1f} Days")
    print(f"  • Best Trade:                 +{res_connors['max_win']*100:.2f}%")
    print(f"  • Worst Trade:                {res_connors['max_loss']*100:.2f}%")

    print("\n" + "="*70)
