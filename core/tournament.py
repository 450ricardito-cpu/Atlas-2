import numpy as np
import optuna
import pandas as pd

from strategies.catalog import (
    signals_bollinger_breakout,
    signals_ema_crossover,
    signals_estallido_rango,
    signals_extremos_rsi14,
    signals_macd_momentum,
    signals_pulso_rango,
    signals_rechazo,
    signals_rsi_mean_reversion,
    signals_xgboost_ml,
)

optuna.logging.set_verbosity(optuna.logging.WARNING)


def _evaluate_portfolio(close: pd.Series, entries: pd.Series, exits: pd.Series, fees: float = 0.001) -> dict:
    """Simulador ligero vectorizado con comisiones, slippage, Sharpe y Max Drawdown."""
    slippage = 0.0005
    cost = fees + slippage

    pos = np.zeros(len(close), dtype=float)
    in_pos = False
    entry_price = 0.0
    trade_returns = []

    c_vals = close.values
    e_vals = entries.values.astype(bool)
    x_vals = exits.values.astype(bool)

    for i in range(len(c_vals)):
        if not in_pos and e_vals[i]:
            in_pos = True
            entry_price = c_vals[i] * (1.0 + cost)
        elif in_pos and x_vals[i]:
            in_pos = False
            exit_price = c_vals[i] * (1.0 - cost)
            trade_returns.append((exit_price / entry_price) - 1.0)
        pos[i] = 1.0 if in_pos else 0.0

    if in_pos and len(c_vals) > 0:
        exit_price = c_vals[-1] * (1.0 - cost)
        trade_returns.append((exit_price / entry_price) - 1.0)

    rets = close.pct_change().fillna(0.0).values * np.roll(pos, 1)
    rets[0] = 0.0
    equity = np.cumprod(1.0 + rets)
    total_return = float(equity[-1] - 1.0) if len(equity) > 0 else 0.0

    std_r = float(np.std(rets))
    sharpe = float((np.mean(rets) / std_r) * np.sqrt(252)) if std_r > 1e-9 else -99.0

    peak = np.maximum.accumulate(equity)
    drawdowns = (equity / peak) - 1.0
    max_dd = float(np.min(drawdowns)) if len(drawdowns) > 0 else 0.0

    trades = len(trade_returns)
    win_rate = float(sum(1 for r in trade_returns if r > 0) / trades) if trades > 0 else 0.0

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
    if metrics["trades"] < 3:
        return -100.0

    sharpe = metrics["sharpe"]
    ret = metrics["return_pct"]
    dd = abs(metrics["max_dd_pct"])
    wr = metrics["win_rate_pct"]
    # Bono de consistencia real: evita premiar golpes de suerte con solo 3 trades
    cons_bonus = min(1.0, metrics["trades"] / 8.0) * 0.45 + ((wr - 50.0) * 0.02)

    if goal == "conservative":
        return sharpe * 2.0 - dd * 0.25 + ret * 0.02 + cons_bonus
    elif goal == "aggressive":
        return ret * 0.15 + sharpe * 1.0 - dd * 0.05 + cons_bonus * 0.6
    else:
        return sharpe * 1.5 + ret * 0.05 - dd * 0.12 + cons_bonus


def run_strategy_tournament(
    df: pd.DataFrame, train_ratio: float = 0.70, goal: str = "balanced", n_trials: int = 5
) -> pd.DataFrame:
    from concurrent.futures import ThreadPoolExecutor

    split_idx = int(len(df) * train_ratio)
    df_train = df.iloc[:split_idx]
    df_test = df.iloc[split_idx:]

    def _run_ema():
        def obj_ema(trial):
            fast = trial.suggest_int("fast", 5, 25)
            slow = trial.suggest_int("slow", fast + 5, 65)
            ent, ex = signals_ema_crossover(df_train, fast=fast, slow=slow)
            return _score_result(_evaluate_portfolio(df_train["Close"], ent, ex), goal)

        study = optuna.create_study(direction="maximize")
        study.optimize(obj_ema, n_trials=n_trials)
        p = study.best_params
        ent, ex = signals_ema_crossover(df, fast=p["fast"], slow=p["slow"])
        m_test = _evaluate_portfolio(df_test["Close"], ent.iloc[split_idx:], ex.iloc[split_idx:])
        return {"strategy": "EMA Crossover", "params": p, "score": _score_result(m_test, goal), **m_test}

    def _run_rsi():
        def obj_rsi(trial):
            length = trial.suggest_int("length", 7, 21)
            low = trial.suggest_int("low", 20, 40)
            high = trial.suggest_int("high", 60, 82)
            ent, ex = signals_rsi_mean_reversion(df_train, length=length, low=low, high=high)
            return _score_result(_evaluate_portfolio(df_train["Close"], ent, ex), goal)

        study = optuna.create_study(direction="maximize")
        study.optimize(obj_rsi, n_trials=n_trials)
        p = study.best_params
        ent, ex = signals_rsi_mean_reversion(df, length=p["length"], low=p["low"], high=p["high"])
        m_test = _evaluate_portfolio(df_test["Close"], ent.iloc[split_idx:], ex.iloc[split_idx:])
        return {"strategy": "RSI Mean Reversion", "params": p, "score": _score_result(m_test, goal), **m_test}

    def _run_bb():
        def obj_bb(trial):
            length = trial.suggest_int("length", 12, 30)
            std = trial.suggest_float("std", 1.5, 2.8, step=0.1)
            ent, ex = signals_bollinger_breakout(df_train, length=length, std=std)
            return _score_result(_evaluate_portfolio(df_train["Close"], ent, ex), goal)

        study = optuna.create_study(direction="maximize")
        study.optimize(obj_bb, n_trials=n_trials)
        p = study.best_params
        ent, ex = signals_bollinger_breakout(df, length=p["length"], std=p["std"])
        m_test = _evaluate_portfolio(df_test["Close"], ent.iloc[split_idx:], ex.iloc[split_idx:])
        return {"strategy": "Bollinger Breakout", "params": p, "score": _score_result(m_test, goal), **m_test}

    def _run_macd():
        def obj_macd(trial):
            fast = trial.suggest_int("fast", 8, 16)
            slow = trial.suggest_int("slow", fast + 6, 34)
            sig = trial.suggest_int("signal", 5, 12)
            ent, ex = signals_macd_momentum(df_train, fast=fast, slow=slow, signal=sig)
            return _score_result(_evaluate_portfolio(df_train["Close"], ent, ex), goal)

        study = optuna.create_study(direction="maximize")
        study.optimize(obj_macd, n_trials=n_trials)
        p = study.best_params
        ent, ex = signals_macd_momentum(df, fast=p["fast"], slow=p["slow"], signal=p["signal"])
        m_test = _evaluate_portfolio(df_test["Close"], ent.iloc[split_idx:], ex.iloc[split_idx:])
        return {"strategy": "MACD Momentum", "params": p, "score": _score_result(m_test, goal), **m_test}

    def _run_estallido():
        def obj_est(trial):
            lb = trial.suggest_int("lookback", 10, 24)
            br = trial.suggest_float("min_body_ratio", 0.45, 0.65, step=0.05)
            ent, ex = signals_estallido_rango(df_train, lookback=lb, min_body_ratio=br, adx_min=16.5)
            return _score_result(_evaluate_portfolio(df_train["Close"], ent, ex), goal)

        study = optuna.create_study(direction="maximize")
        study.optimize(obj_est, n_trials=n_trials)
        p = study.best_params
        ent, ex = signals_estallido_rango(df, lookback=p["lookback"], min_body_ratio=p["min_body_ratio"], adx_min=16.5)
        m_test = _evaluate_portfolio(df_test["Close"], ent.iloc[split_idx:], ex.iloc[split_idx:])
        return {"strategy": "Estallido de rango v1.0", "params": p, "score": _score_result(m_test, goal), **m_test}

    def _run_extremos_rsi():
        def obj_ext(trial):
            low_l = trial.suggest_int("low_lvl", 22, 32)
            high_l = trial.suggest_int("high_lvl", 68, 78)
            sr_l = trial.suggest_int("sr_len", 16, 36)
            ent, ex = signals_extremos_rsi14(df_train, low_lvl=low_l, high_lvl=high_l, sr_len=sr_l)
            return _score_result(_evaluate_portfolio(df_train["Close"], ent, ex), goal)

        study = optuna.create_study(direction="maximize")
        study.optimize(obj_ext, n_trials=n_trials)
        p = study.best_params
        ent, ex = signals_extremos_rsi14(df, low_lvl=p["low_lvl"], high_lvl=p["high_lvl"], sr_len=p["sr_len"])
        m_test = _evaluate_portfolio(df_test["Close"], ent.iloc[split_idx:], ex.iloc[split_idx:])
        return {"strategy": "Extremos de fuerza · RSI 14", "params": p, "score": _score_result(m_test, goal), **m_test}

    def _run_pulso():
        def obj_pulso(trial):
            rl = trial.suggest_int("range_len", 14, 30)
            zp = trial.suggest_float("zone_pct", 0.18, 0.30, step=0.04)
            ent, ex = signals_pulso_rango(df_train, range_len=rl, zone_pct=zp)
            return _score_result(_evaluate_portfolio(df_train["Close"], ent, ex), goal)

        study = optuna.create_study(direction="maximize")
        study.optimize(obj_pulso, n_trials=n_trials)
        p = study.best_params
        ent, ex = signals_pulso_rango(df, range_len=p["range_len"], zone_pct=p["zone_pct"])
        m_test = _evaluate_portfolio(df_test["Close"], ent.iloc[split_idx:], ex.iloc[split_idx:])
        return {"strategy": "Pulso de Rango v1.0", "params": p, "score": _score_result(m_test, goal), **m_test}

    def _run_rechazo():
        def obj_rech(trial):
            ms = trial.suggest_int("min_streak", 2, 5)
            mr = trial.suggest_float("min_recovery", 0.40, 0.65, step=0.05)
            ent, ex = signals_rechazo(df_train, min_streak=ms, min_recovery=mr)
            return _score_result(_evaluate_portfolio(df_train["Close"], ent, ex), goal)

        study = optuna.create_study(direction="maximize")
        study.optimize(obj_rech, n_trials=n_trials)
        p = study.best_params
        ent, ex = signals_rechazo(df, min_streak=p["min_streak"], min_recovery=p["min_recovery"])
        m_test = _evaluate_portfolio(df_test["Close"], ent.iloc[split_idx:], ex.iloc[split_idx:])
        return {"strategy": "Rechazo v1.3", "params": p, "score": _score_result(m_test, goal), **m_test}

    def _run_xgb():
        ent_ml, ex_ml = signals_xgboost_ml(df, split_idx=split_idx, prob_threshold=0.56)
        m_test_ml = _evaluate_portfolio(df_test["Close"], ent_ml.iloc[split_idx:], ex_ml.iloc[split_idx:])
        return {
            "strategy": "XGBoost ML",
            "params": {"prob_threshold": 0.56},
            "score": _score_result(m_test_ml, goal),
            **m_test_ml,
        }

    with ThreadPoolExecutor(max_workers=9) as pool:
        futs = [
            pool.submit(fn)
            for fn in (
                _run_ema,
                _run_rsi,
                _run_bb,
                _run_macd,
                _run_estallido,
                _run_extremos_rsi,
                _run_pulso,
                _run_rechazo,
                _run_xgb,
            )
        ]
        results = [f.result() for f in futs]

    ranking = pd.DataFrame(results).sort_values(by="score", ascending=False).reset_index(drop=True)
    return ranking
