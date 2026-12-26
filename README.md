# Atlas Cloud — IA para Trading

Plataforma web de análisis para trading **Spot, Futuros y OTC** construida con
Streamlit: datos de mercado en vivo, escáner visual OTC, bots/estrategias,
memoria persistente, chat con Atlas Mind y panel de rendimiento.

- **Versión del paquete:** 1.3.1 (+ arreglos menores)
- **App principal:** `app.py`
- **Entrada auxiliar por consola:** `main.py` (torneo multi-estrategia)

## Estructura

```
app.py                    Interfaz Streamlit (página pública + panel privado)
core/
  atlas_brain.py          Motor de decisión multi-factor
  atlas_mind.py           Chat / razonamiento de Atlas (RAG + web)
  data_loader.py          Datos de mercado (Binance/CCXT/yfinance)
  live_ticker.py          Cinta y widgets de precio en vivo
  otc_vision.py           Análisis visual de capturas OTC
  otc_broker_feed.py      Feed OTC del bróker
  memory.py               Memoria y registro de operaciones (SQLite/Supabase)
  supabase_store.py       Sincronización con Supabase
  indicators.py           Indicadores técnicos
  regime.py               Detección de régimen (HMM)
  tournament.py           Torneo de estrategias out-of-sample
strategies/
  catalog.py              Catálogo de estrategias
  otc_scripts.py          Scripts/estrategias OTC
assets/                   Imágenes de la página pública
data/
  atlas_rag_index.json    Índice RAG propio (se llena solo; arranca vacío)
static/                   robots.txt y sitemap.xml
.streamlit/config.toml   Tema visual
```

> `data/users.db` **no** se incluye en el paquete: la app la crea
> automáticamente al arrancar (con respaldo en `/tmp` si no puede escribir).

## Cómo ejecutarlo localmente

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .streamlit/secrets.example.toml .streamlit/secrets.toml   # completa tus claves
streamlit run app.py
```

## Variables secretas (`.streamlit/secrets.toml`)

Opcionales según la función que uses. Ver `.streamlit/secrets.example.toml`:
`SUPABASE_URL`, `SUPABASE_KEY`, `GEMINI_API_KEY`, `PERPLEXITY_API_KEY`,
`SMTP_EMAIL`, `SMTP_PASSWORD`, `ELEVENLABS_API_KEY` y las de login social
(Google/Facebook/X). Sin ellas, la app arranca igual y esas funciones quedan
desactivadas.

## Modo consola (main.py)

Núcleo cuantitativo sin interfaz:

```bash
python3 main.py --ticker BTC-USD --goal balanced
python3 main.py --ticker NVDA --period 3y --goal aggressive
python3 main.py --ticker SPY --period 5y --goal conservative
```

Descarga datos, detecta el régimen actual con un Modelo Oculto de Markov y
pone a competir 5 familias de estrategias (tendencia, reversión a la media,
ruptura, momentum y ML con XGBoost), optimizándolas con Optuna en el 70%
inicial y evaluándolas en el 30% no visto.

## Notas

- Los secretos reales nunca deben ir en el repositorio ni en el ZIP:
  están cubiertos por `.gitignore` (`secrets.toml`, `.env`, `data/*.db`).
- Requiere Python 3.10+.

## v135 — BotsStrike layout / 4K / precisión IA
- Menú Bots estilo BotsStrike: DEMO/REAL en cabecera, filtros con conteo, buscador, columna P/L por bot. Eliminado "BOT rápido".
- Configuración, Spot y Futuros: botones modernos sin iconos emoji.
- Rendimiento: gráficos canvas con supersampling x4 (antes 110px/320px, por eso se veía borroso). Eliminado el formulario "Registrar operación rápida".
- Precisión Spot/Futuros: con <=3 de 6 filtros la señal pasa a ESPERAR y no se registra operación; el registro automático exige >=5/6 y mercado no serrucho.

## v136 — Diseños BotsStrike / trabajador en segundo plano / seguridad
- Mis BOTs según la captura enviada: cabecera (Estrategias, + Nuevo BOT, BOT rápido, ⋮),
  KPI "Resultado de hoy" con badge DEMO/REAL, filtros con conteo, tabla con
  Últimos cierres (sparkline), Hoy, Win rate con barra y Encendido.
- Nuevo BOT según el video: Vencimiento, chips de importe 1/5/10/25/50,
  panel Resumen con "Nace detenido: lo activas cuando quieras" y botones Cancelar / Crear BOT.
- Wallet → Cuentas según el video: tarjeta por cuenta con resultados REAL y DEMO separados.
- Configuración según el video: submenú Perfil, Idioma y formatos, Seguridad, Cuenta,
  Brokers, Trading, Notificaciones y Apariencia.
- Trabajador en segundo plano (core/bot_worker.py): los BOTs se guardan en
  data/atlas_bots.db y un hilo del servidor sigue generando señales aunque cierres
  la pestaña, mientras el proceso esté despierto. Solo registra señales (gate de
  precisión); no ejecuta órdenes ni inventa P/L. Si el hosting duerme el proceso,
  los BOTs quedan guardados y se reanudan al despertar. Para garantía 24/7 hace
  falta un proceso siempre encendido (servidor dedicado/VPS).
- Seguridad: contraseñas con PBKDF2-HMAC-SHA256 (260.000 rondas, sal única),
  migración automática de hashes SHA-256 antiguos al iniciar sesión y bloqueo de
  5 minutos tras 5 intentos fallidos. Los SSID de brokers siguen solo en memoria.
