import argparse

from core.data_loader import load_market_data
from core.regime import detect_market_regime
from core.tournament import run_strategy_tournament


def main():
    parser = argparse.ArgumentParser(description="IA Autónoma Multi-Estrategia para Trading")
    parser.add_argument("--ticker", type=str, default="BTC-USD", help="Activo a analizar (ej. BTC-USD, SPY, NVDA)")
    parser.add_argument("--period", type=str, default="2y", help="Historial a descargar (ej. 1y, 2y, 5y)")
    parser.add_argument(
        "--goal",
        type=str,
        default="balanced",
        choices=["conservative", "balanced", "aggressive"],
        help="Perfil de objetivo para puntuar estrategias",
    )
    args = parser.parse_args()

    print(f"\n[1/3] Descargando datos de {args.ticker} ({args.period})...")
    df = load_market_data(ticker=args.ticker, period=args.period)

    print("[2/3] Detectando régimen actual del mercado (HMM)...")
    regime = detect_market_regime(df)
    print(f"      -> Régimen actual: {regime['regime_label']} (confianza: {regime['confidence']:.1%})")
    print(f"      -> Volatilidad anualizada (20d): {regime['recent_volatility_annualized']:.1%}")
    print(f"      -> Retorno últimos 20 días: {regime['recent_return_20d']:.2%}")

    print(f"\n[3/3] Ejecutando torneo multi-estrategia (objetivo: {args.goal})...")
    ranking = run_strategy_tournament(df, goal=args.goal)

    cols = ["strategy", "score", "return_pct", "sharpe", "max_dd_pct", "win_rate_pct", "trades"]
    print("\n=== RANKING OUT-OF-SAMPLE (DATOS NO VISTOS) ===")
    print(ranking[cols].to_string(index=False, float_format=lambda x: f"{x:.2f}"))

    winner = ranking.iloc[0]
    if winner["last_entry"]:
        signal_text = "COMPRAR (Nueva entrada)"
    elif winner["last_exit"]:
        signal_text = "VENDER / CERRAR"
    else:
        signal_text = "ESPERAR (Sin señal nueva hoy)"

    print(f"\n>> Estrategia ganadora: {winner['strategy']} | Parámetros: {winner['params']}")
    print(f">> Señal actual en la última vela: {signal_text}\n")


if __name__ == "__main__":
    main()
