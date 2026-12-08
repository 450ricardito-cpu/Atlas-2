import optuna
import pandas as pd
import vectorbt as vbt

from strategies.catalog import (
    signals_bollinger_breakout,
    signals_ema_crossover,
    signals_macd_momentum,
    signals_rsi_mean_reversion,
    signals_xgboost_ml,
)

optuna.logging.set_verbosity(optuna.logging.WARNING)


def _evaluate_portfolio(close: pd.Series, entries: pd.Series, exits: pd.Series, fees: float = 0.001) -> dict:
    pf = vbt.Portfolio.from_signals(
        close,
        entries,
        exits,
        init_cash=10_000,
        fees=fees,
        slippage=0.0005,
        freq="1D",
    )
    trades = int(pf.trades.count())
    total_return = float(pf.total_return())
    sharpe = float(pf.sharpe_ratio()) if not pd.isna(pf.sharpe_ratio()) else -99.0
    max_dd = float(pf.max_drawdown())  # valor negativo o 0
    win_rate = float(pf.trades.win_rate()) if trades > 0 else 0.0

    return {
        "trades": trades,
        "return_pct": total_return * 100,
        "sharpe": sharpe,
        "max_dd_pct": max_dd * 100,
        "win_rate_pct": win_rate * 100,
        "last_entry": bool(entries.iloc[-1]),
        "last_exit": bool(exits.iloc[-1]),
    }


def _score_result(metrics: dict, goal: str) -> float:
    """Puntúa según el objetivo del usuario y penaliza estrategias con pocas operaciones."""
    if metrics["trades"] < 3:
        return -100.0

    sharpe = metrics["sharpe"]
    ret = metrics["return_pct"]
    dd = abs(metrics["max_dd_pct"])

    if goal == "conservative":
        return sharpe * 2.0 - dd * 0.25 + ret * 0.02
    elif goal == "aggressive":
        return ret * 0.15 + sharpe * 1.0 - dd * 0.05
    else:  # balanced
        return sharpe * 1.5 + ret * 0.05 - dd * 0.12


def run_strategy_tournament(
    df: pd.DataFrame, train_ratio: float = 0.70, goal: str = "balanced", n_trials: int = 25
) -> pd.DataFrame:
    """
    1. Optimiza parámetros de cada estrategia en la ventana In-Sample (70%).
    2. Evalúa todas las estrategias ganadoras en la ventana Out-of-Sample (30% no vista).
    3. Devuelve el ranking ordenado por rendimiento ajustado al riesgo.
    """
    split_idx = int(len(df) * train_ratio)
    df_train = df.iloc[:split_idx]
    df_test = df.iloc[split_idx:]

    results = []

    # 1. EMA Crossover (Optuna)
    def obj_ema(trial):
        fast = trial.suggest_int("fast", 5, 25)
        slow = trial.suggest_int("slow", fast + 5, 65)
        ent, ex = signals_ema_crossover(df_train, fast=fast, slow=slow)
        m = _evaluate_portfolio(df_train["Close"], ent, ex)
        return _score_result(m, goal)

    study_ema = optuna.create_study(direction="maximize")
    study_ema.optimize(obj_ema, n_trials=n_trials)
    p = study_ema.best_params
    ent, ex = signals_ema_crossover(df, fast=p["fast"], slow=p["slow"])
    m_test = _evaluate_portfolio(df_test["Close"], ent.iloc[split_idx:], ex.iloc[split_idx:])
    results.append({"strategy": "EMA Crossover", "params": p, "score": _score_result(m_test, goal), **m_test})

    # 2. RSI Mean Reversion (Optuna)
    def obj_rsi(trial):
        length = trial.suggest_int("length", 7, 21)
        low = trial.suggest_int("low", 20, 40)
        high = trial.suggest_int("high", 60, 82)
        ent, ex = signals_rsi_mean_reversion(df_train, length=length, low=low, high=high)
        m = _evaluate_portfolio(df_train["Close"], ent, ex)
        return _score_result(m, goal)

    study_rsi = optuna.create_study(direction="maximize")
    study_rsi.optimize(obj_rsi, n_trials=n_trials)
    p = study_rsi.best_params
    ent, ex = signals_rsi_mean_reversion(df, length=p["length"], low=p["low"], high=p["high"])
    m_test = _evaluate_portfolio(df_test["Close"], ent.iloc[split_idx:], ex.iloc[split_idx:])
    results.append({"strategy": "RSI Mean Reversion", "params": p, "score": _score_result(m_test, goal), **m_test})

    # 3. Bollinger Breakout (Optuna)
    def obj_bb(trial):
        length = trial.suggest_int("length", 12, 30)
        std = trial.suggest_float("std", 1.5, 2.8, step=0.1)
        ent, ex = signals_bollinger_breakout(df_train, length=length, std=std)
        m = _evaluate_portfolio(df_train["Close"], ent, ex)
        return _score_result(m, goal)

    study_bb = optuna.create_study(direction="maximize")
    study_bb.optimize(obj_bb, n_trials=n_trials)
    p = study_bb.best_params
    ent, ex = signals_bollinger_breakout(df, length=p["length"], std=p["std"])
    m_test = _evaluate_portfolio(df_test["Close"], ent.iloc[split_idx:], ex.iloc[split_idx:])
    results.append({"strategy": "Bollinger Breakout", "params": p, "score": _score_result(m_test, goal), **m_test})

    # 4. MACD Momentum (Optuna)
    def obj_macd(trial):
        fast = trial.suggest_int("fast", 8, 16)
        slow = trial.suggest_int("slow", fast + 6, 34)
        sig = trial.suggest_int("signal", 5, 12)
        ent, ex = signals_macd_momentum(df_train, fast=fast, slow=slow, signal=sig)
        m = _evaluate_portfolio(df_train["Close"], ent, ex)
        return _score_result(m, goal)

    study_macd = optuna.create_study(direction="maximize")
    study_macd.optimize(obj_macd, n_trials=n_trials)
    p = study_macd.best_params
    ent, ex = signals_macd_momentum(df, fast=p["fast"], slow=p["slow"], signal=p["signal"])
    m_test = _evaluate_portfolio(df_test["Close"], ent.iloc[split_idx:], ex.iloc[split_idx:])
    results.append({"strategy": "MACD Momentum", "params": p, "score": _score_result(m_test, goal), **m_test})

    # 5. XGBoost ML (entrenado solo en In-Sample)
    ent_ml, ex_ml = signals_xgboost_ml(df, split_idx=split_idx, prob_threshold=0.54)
    m_test_ml = _evaluate_portfolio(df_test["Close"], ent_ml.iloc[split_idx:], ex_ml.iloc[split_idx:])
    results.append(
        {
            "strategy": "XGBoost ML",
            "params": {"prob_threshold": 0.54},
            "score": _score_result(m_test_ml, goal),
            **m_test_ml,
        }
    )

    ranking = pd.DataFrame(results).sort_values(by="score", ascending=False).reset_index(drop=True)
    return ranking
