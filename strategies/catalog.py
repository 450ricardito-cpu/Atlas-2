import numpy as np
import pandas as pd
from core import indicators as ta
from xgboost import XGBClassifier


def _adx_series(df: pd.DataFrame, length: int = 14) -> pd.Series:
    adx_df = ta.adx(df["High"], df["Low"], df["Close"], length=length)
    col = [c for c in adx_df.columns if c.startswith("ADX_")][0]
    return adx_df[col].fillna(18.0)


def signals_ema_crossover(df: pd.DataFrame, fast: int = 12, slow: int = 26) -> tuple[pd.Series, pd.Series]:
    fast_ema = ta.ema(df["Close"], length=fast)
    slow_ema = ta.ema(df["Close"], length=slow)
    ema200 = ta.ema(df["Close"], length=min(200, max(50, len(df) // 3)))
    adx = _adx_series(df, 14)
    # Filtro institucional: cruce + tendencia mayor + fuerza ADX >= 17 + vela de confirmación
    bull_ctx = (df["Close"] >= ema200 * 0.992) & (adx >= 17.0) & (df["Close"] > df["Open"])
    bear_ctx = (df["Close"] <= ema200 * 1.008) & (adx >= 17.0) & (df["Close"] < df["Open"])
    entries = (fast_ema > slow_ema) & (fast_ema.shift(1) <= slow_ema.shift(1)) & bull_ctx
    exits = (fast_ema < slow_ema) & (fast_ema.shift(1) >= slow_ema.shift(1)) & bear_ctx
    return entries.fillna(False), exits.fillna(False)


def signals_rsi_mean_reversion(df: pd.DataFrame, length: int = 14, low: int = 30, high: int = 70) -> tuple[pd.Series, pd.Series]:
    rsi = ta.rsi(df["Close"], length=length)
    ema50 = ta.ema(df["Close"], length=50)
    # Reversión inteligente: gira desde sobreventa con vela verde, o desde sobrecompra con vela roja
    entries = (rsi.shift(1) < low) & (rsi > rsi.shift(1)) & (df["Close"] > df["Open"]) & (df["Close"] >= ema50 * 0.96)
    exits = (rsi.shift(1) > high) & (rsi < rsi.shift(1)) & (df["Close"] < df["Open"]) & (df["Close"] <= ema50 * 1.04)
    return entries.fillna(False), exits.fillna(False)


def signals_bollinger_breakout(df: pd.DataFrame, length: int = 20, std: float = 2.0) -> tuple[pd.Series, pd.Series]:
    bb = ta.bbands(df["Close"], length=length, std=std)
    upper_col = [c for c in bb.columns if c.startswith("BBU_")][0]
    mid_col = [c for c in bb.columns if c.startswith("BBM_")][0]
    adx = _adx_series(df, 14)
    vol_ma = df["Volume"].rolling(20).mean().replace(0, np.nan)
    vol_ok = (df["Volume"] >= vol_ma * 1.05).fillna(True)
    entries = (df["Close"] > bb[upper_col]) & (df["Close"].shift(1) <= bb[upper_col].shift(1)) & (adx >= 18.0) & vol_ok
    exits = (df["Close"] < bb[mid_col]) & (df["Close"].shift(1) >= bb[mid_col].shift(1))
    return entries.fillna(False), exits.fillna(False)


def signals_macd_momentum(df: pd.DataFrame, fast: int = 12, slow: int = 26, signal: int = 9) -> tuple[pd.Series, pd.Series]:
    macd = ta.macd(df["Close"], fast=fast, slow=slow, signal=signal)
    macd_col = [c for c in macd.columns if c.startswith("MACD_")][0]
    sig_col = [c for c in macd.columns if c.startswith("MACDs_")][0]
    hist_col = [c for c in macd.columns if c.startswith("MACDh_")][0]
    ema50 = ta.ema(df["Close"], length=50)
    entries = (macd[macd_col] > macd[sig_col]) & (macd[macd_col].shift(1) <= macd[sig_col].shift(1)) & (macd[hist_col] > 0) & (df["Close"] > ema50)
    exits = (macd[macd_col] < macd[sig_col]) & (macd[macd_col].shift(1) >= macd[sig_col].shift(1)) & (macd[hist_col] < 0) & (df["Close"] < ema50)
    return entries.fillna(False), exits.fillna(False)


def _build_ml_features(df: pd.DataFrame) -> pd.DataFrame:
    feat = pd.DataFrame(index=df.index)
    feat["ret_1"] = df["Close"].pct_change(1)
    feat["ret_3"] = df["Close"].pct_change(3)
    feat["ret_7"] = df["Close"].pct_change(7)
    feat["vol_10"] = feat["ret_1"].rolling(10).std()
    rsi14 = ta.rsi(df["Close"], length=14)
    feat["rsi_14"] = rsi14
    feat["rsi_slope"] = rsi14.diff(2)
    feat["atr_pct"] = ta.atr(df["High"], df["Low"], df["Close"], length=14) / df["Close"].replace(0, np.nan)
    feat["ema_ratio"] = ta.ema(df["Close"], length=10) / ta.ema(df["Close"], length=30).replace(0, np.nan) - 1.0
    feat["ema50_dist"] = df["Close"] / ta.ema(df["Close"], length=50).replace(0, np.nan) - 1.0
    macd_df = ta.macd(df["Close"])
    hist_col = [c for c in macd_df.columns if c.startswith("MACDh_")][0]
    feat["macd_hist_pct"] = macd_df[hist_col] / df["Close"].replace(0, np.nan)
    bb = ta.bbands(df["Close"], length=20, std=2.0)
    bbl = bb[[c for c in bb.columns if c.startswith("BBL_")][0]]
    bbu = bb[[c for c in bb.columns if c.startswith("BBU_")][0]]
    feat["bb_pos"] = (df["Close"] - bbl) / (bbu - bbl).replace(0, np.nan)
    vol_ma = df["Volume"].rolling(20).mean().replace(0, np.nan)
    feat["vol_ratio"] = (df["Volume"] / vol_ma).fillna(1.0).clip(0.1, 5.0)
    return feat


def signals_xgboost_ml(
    df: pd.DataFrame, split_idx: int, prob_threshold: float = 0.58
) -> tuple[pd.Series, pd.Series]:
    """
    Entrena XGBoost estrictamente en la ventana In-Sample (hasta split_idx)
    con 12 features institucionales y umbral de alta selectividad sin look-ahead bias.
    """
    feat = _build_ml_features(df)
    target = (df["Close"].shift(-1) > df["Close"]).astype(int)

    valid_mask = feat.notna().all(axis=1) & target.notna()
    train_mask = valid_mask & (np.arange(len(df)) < split_idx)

    X_train = feat.loc[train_mask]
    y_train = target.loc[train_mask]

    if len(X_train) < 30 or y_train.nunique() < 2:
        empty = pd.Series(False, index=df.index)
        return empty, empty

    model = XGBClassifier(
        n_estimators=60,
        tree_method="hist",
        max_depth=3,
        learning_rate=0.04,
        subsample=0.82,
        colsample_bytree=0.82,
        reg_lambda=1.5,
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
