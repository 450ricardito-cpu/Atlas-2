# IA Autónoma Multi-Estrategia (MVP)

Este prototipo implementa el núcleo cuantitativo de tu IA:
1. Descarga datos reales (`core/data_loader.py`).
2. Detecta el régimen de mercado actual con un Modelo Oculto de Markov (`core/regime.py`).
3. Pone a competir 5 familias de estrategias (Tendencia, Reversión a la media, Ruptura, Momentum y Machine Learning con XGBoost), optimizándolas con `Optuna` en el 70% inicial y evaluándolas en el 30% no visto (`core/tournament.py`).

## Cómo ejecutarlo en Zorin OS

Descomprime esta carpeta dentro de `~/ia-trading/`, activa tu entorno virtual y ejecuta:

```bash
source venv/bin/activate
python3 main.py --ticker BTC-USD --goal balanced
```

Puedes probar distintos activos y objetivos:

```bash
python3 main.py --ticker NVDA --period 3y --goal aggressive
python3 main.py --ticker SPY --period 5y --goal conservative
```
