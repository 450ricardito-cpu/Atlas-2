import numpy as np
import pandas as pd
from sklearn.mixture import GaussianMixture


def detect_market_regime(df: pd.DataFrame, n_states: int = 3) -> dict:
    """
    Detecta el régimen actual del mercado usando GaussianMixture sobre retornos y volatilidad.
    """
    features = pd.DataFrame(index=df.index)
    features["ret"] = df["Close"].pct_change()
    features["vol"] = features["ret"].rolling(10).std()
    features = features.dropna()

    X = features[["ret", "vol"]].values
    model = GaussianMixture(n_components=n_states, covariance_type="full", max_iter=300, random_state=42)
    model.fit(X)
    states = model.predict(X)

    state_stats = []
    for s in range(n_states):
        mask = states == s
        mean_ret = float(features.loc[mask, "ret"].mean()) if mask.any() else 0.0
        mean_vol = float(features.loc[mask, "vol"].mean()) if mask.any() else 0.0
        state_stats.append((s, mean_ret, mean_vol))

    sorted_by_vol = sorted(state_stats, key=lambda x: x[2])
    labels = {}
    if n_states == 3:
        s_low, s_mid, s_high = sorted_by_vol[0], sorted_by_vol[1], sorted_by_vol[2]
        labels[s_low[0]] = "Tendencia Estable" if s_low[1] >= 0 else "Baja Volatilidad / Goteo"
        labels[s_mid[0]] = "Rango Lateral / Transición"
        labels[s_high[0]] = "Alta Volatilidad / Pánico" if s_high[1] < 0 else "Alta Volatilidad / Impulso"
    else:
        for idx, item in enumerate(sorted_by_vol):
            labels[item[0]] = f"Régimen {idx}"

    current_state = int(states[-1])
    probs = model.predict_proba(X)[-1]

    return {
        "regime_label": labels[current_state],
        "confidence": float(np.max(probs)),
        "recent_volatility_annualized": float(features["ret"].iloc[-20:].std() * np.sqrt(252)),
        "recent_return_20d": float((df["Close"].iloc[-1] / df["Close"].iloc[-21]) - 1) if len(df) > 21 else 0.0,
    }
