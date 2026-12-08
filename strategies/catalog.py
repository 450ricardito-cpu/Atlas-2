import numpy as np
import pandas as pd
from core import indicators as ta
from xgboost import XGBClassifier


def signals_ema_crossover(df: pd.DataFrame, fast: int = 12, slow: int = 26) -> tuple[pd.Series, pd.Series]:
    fast_ema = ta.ema(df["Close"], length=fast)
    slow_ema = ta.ema(df["Close"], length=slow)
    entries = (fast_ema > slow_ema) & (fast_ema.shift(1) <= slow_ema.shift(1))
    exits = (fast_ema < slow_ema) & (fast_ema.shift(1) >= slow_ema.shift(1))
    return entries.fillna(False), exits.fillna(False)


def signals_rsi_mean_reversion(df: pd.DataFrame, length: int = 14, low: int = 30, high: int = 70) -> tuple[pd.Series, pd.Series]:
    rsi = ta.rsi(df["Close"], length=length)
    entries = (rsi < low) & (rsi.shift(1) >= low)
    exits = (rsi > high) & (rsi.shift(1) <= high)
    return entries.fillna(False), exits.fillna(False)


def signals_bollinger_breakout(df: pd.DataFrame, length: int = 20, std: float = 2.0) -> tuple[pd.Series, pd.Series]:
    bb = ta.bbands(df["Close"], length=length, std=std)
    upper_col = [c for c in bb.columns if c.startswith("BBU_")][0]
    mid_col = [c for c in bb.columns if c.startswith("BBM_")][0]
    entries = (df["Close"] > bb[upper_col]) & (df["Close"].shift(1) <= bb[upper_col].shift(1))
    exits = (df["Close"] < bb[mid_col]) & (df["Close"].shift(1) >= bb[mid_col].shift(1))
    return entries.fillna(False), exits.fillna(False)


def signals_macd_momentum(df: pd.DataFrame, fast: int = 12, slow: int = 26, signal: int = 9) -> tuple[pd.Series, pd.Series]:
    macd = ta.macd(df["Close"], fast=fast, slow=slow, signal=signal)
    macd_col = [c for c in macd.columns if c.startswith("MACD_")][0]
    sig_col = [c for c in macd.columns if c.startswith("MACDs_")][0]
    entries = (macd[macd_col] > macd[sig_col]) & (macd[macd_col].shift(1) <= macd[sig_col].shift(1))
    exits = (macd[macd_col] < macd[sig_col]) & (macd[macd_col].shift(1) >= macd[sig_col].shift(1))
    return entries.fillna(False), exits.fillna(False)


def _build_ml_features(df: pd.DataFrame) -> pd.DataFrame:
    feat = pd.DataFrame(index=df.index)
    feat["ret_1"] = df["Close"].pct_change(1)
    feat["ret_3"] = df["Close"].pct_change(3)
    feat["ret_7"] = df["Close"].pct_change(7)
    feat["vol_10"] = feat["ret_1"].rolling(10).std()
    feat["rsi_14"] = ta.rsi(df["Close"], length=14)
    feat["atr_pct"] = ta.atr(df["High"], df["Low"], df["Close"], length=14) / df["Close"]
    feat["ema_ratio"] = ta.ema(df["Close"], length=10) / ta.ema(df["Close"], length=30) - 1.0
    return feat


def signals_xgboost_ml(
    df: pd.DataFrame, split_idx: int, prob_threshold: float = 0.54
) -> tuple[pd.Series, pd.Series]:
    """
    Entrena XGBoost estrictamente en la ventana In-Sample (hasta split_idx)
    y genera señales sin look-ahead bias sobre todo el DataFrame.
    """
    feat = _build_ml_features(df)
    target = (df["Close"].shift(-1) > df["Close"]).astype(int)

    valid_mask = feat.notna().all(axis=1) & target.notna()
    train_mask = valid_mask & (np.arange(len(df)) < split_idx)

    X_train = feat.loc[train_mask]
    y_train = target.loc[train_mask]

    model = XGBClassifier(
        n_estimators=120,
        max_depth=3,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        eval_metric="logloss",
        random_state=42,
        n_jobs=-1,
    )
    model.fit(X_train, y_train)

    probs = pd.Series(0.5, index=df.index)
    pred_mask = feat.notna().all(axis=1)
    probs.loc[pred_mask] = model.predict_proba(feat.loc[pred_mask])[:, 1]

    entries = (probs >= prob_threshold) & (probs.shift(1) < prob_threshold)
    exits = (probs <= (1.0 - prob_threshold)) & (probs.shift(1) > (1.0 - prob_threshold))
    return entries.fillna(False), exits.fillna(False)
