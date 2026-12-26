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
  regime.py               Detección de régimen (GaussianMixture / GMM)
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

Descarga datos, detecta el régimen actual con un modelo GaussianMixture (GMM) y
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


## v155 — Rediseño UI completo (Landing, Inicio, Perfil y Wallet)
- **Landing principal (`app.py` · `_hero_html`):** rediseñada al estilo azul medianoche con esfera orbital luminosa, barra superior limpia (integrada con los botones flotantes reales de *Iniciar Sesión* / *Registrarse*), 3 KPIs abajo a la izquierda, doble CTA a la derecha, sección de 3 pasos en línea curva, cuadrícula de 6 beneficios, tabla comparativa (*Cuando operas con ATLAS* vs *Operando sin sistema*), vista previa del panel y FAQ interactivo. Se eliminó la imagen base64 gigante del hero (~48 KB menos, carga inmediata).
- **Inicio / Gráfico (`app.py` · `active_view == "home_ui"`):** rediseñado al estilo *Crypto Trading Dashboard* (`#070B14`): barra superior de temporalidades (`1M`, `5M`, `15M`, `1H`, `4H`, `1D`), cambio **Velas / Línea**, indicador `f EMA` (20/50), barra lateral fina de herramientas (cursor, EMA, S/R, volumen, modo, actualizar), velas verdes/rojas nítidas con cuadrícula vertical/horizontal discontinua, tabla **Watchlist** interactiva (8 pares Binance en vivo; clic cambia el gráfico) y **Mapa de calor hexagonal** alimentado por los retornos reales de las 64 velas.
- **Perfil (`app.py` · `active_view == "profile"`):** rediseñado al estilo grafito/carbón mate (*TraderTale*): avatar + nombre + badges (`ATLAS CLOUD`, modo y trades), pestañas **Mis Trades** / **Editar perfil**, filtros (`Recientes`, `Rentables`, `Con pérdida`), tarjetas de operaciones con mini sparkline SVG verde/rojo y columna derecha con **gráfico radar de 5 ejes** (Trades totales, Riesgo/Beneficio, Drawdown, Win Rate, Retorno) + KPIs (`Avg. Win`, `Avg. Loss`, `Avg. Return`, `Win Rate`) con barras horizontales. Todo calculado con datos reales (incluye cierres DEMO del worker).
- **Wallet (`app.py` · `active_view == "wallet"`):** rediseñada al estilo *Finexis Wealth Portal*: tarjeta principal con **gráfico dot-matrix / pixel apilado**, chips de rango (`1D`..`ALL`), distribución real por categoría (`Disponible`, `En BOTs`, `Spot`, `Futuros`, `OTC`), **Mercados en seguimiento** en vivo desde Binance, **Acciones rápidas** en 2×2 y calculadora rápida de importe/pago. Corregido también el bug donde Wallet leía `atlas_bots_list` en vez de `atlas_bots` / `bot_worker.load_bots()`.

## v154 — Correcciones críticas, voz natural y botones profesionales
- **Motor de BOTs (`core/bot_engine.py`):**
  - Preservado el índice de fecha UTC real (`DatetimeIndex`) en `fetch_candles()` para Binance y Yahoo Finance (antes `reset_index(drop=True)` dejaba `candle_ts` congelado en `"300"` y el BOT se quedaba en "esperando vela nueva" para siempre). Añadido `candle_epoch`.
  - Corregido `_choppiness()` para usar `high`, `low`, `close` reales en el cálculo de *True Range* (antes pasaba `atr(high, high, high)` y rompía el filtro de mercado serrucho).
  - Eliminado intervalo inválido `"2m"` en `BINANCE_INTERVAL` (va directo a Yahoo Finance).
  - Guardas contra `NaN`/`0` y eliminación de código muerto.
- **Worker en segundo plano (`core/bot_worker.py`):**
  - `sync_bots()` ahora conserva `_wins_total`, `_decided_total`, `signals_day`, `last_refreshed` y `last_candle_epoch`.
  - Reemplazado `_save_one()` por `_save_worker_state()` para no resucitar BOTs borrados ni pisar cambios de pausa/configuración hechos desde la UI mientras se descargaban velas.
  - Evita consultas HTTP innecesarias a Binance/Yahoo entre cierres de vela (reduciendo riesgo de rate-limit), manteniendo la liquidación inmediata de simulaciones DEMO vencidas.
  - Ruta SQLite con respaldo seguro en `/tmp/atlas_bots`.
- **Seguridad y autenticación (`app.py`, `supabase_schema.sql`, `core/memory.py`):**
  - Eliminada la persistencia de contraseñas en base64 en `data/saved_login.json` (fuga entre usuarios en servidor compartido); borra cualquier archivo antiguo automáticamente.
  - Códigos de recuperación de contraseña con `secrets.randbelow`, comparación en tiempo constante (`hmac.compare_digest`), bloqueo/invalidación tras 5 intentos fallidos y sincronización del hash nuevo con Supabase.
  - `register_user()` ya no simula éxito cuando falla SQLite y Supabase no está configurado.
  - Activado **Row Level Security (RLS)** en `supabase_schema.sql` (usar `service_role` solo en Secrets del servidor).
  - `core/memory.py`: fallback seguro de ruta SQLite, `timeout=15` con WAL y parseo correcto de `direction` desde el respaldo de Supabase.
- **Despliegue (`packages.txt`):** añadido `ffmpeg` para extracción de fotogramas de video en Linux/Streamlit Cloud.
- **Voz de ATLAS (`app.py`):**
  - Ritmo más calmado, natural y menos robótico: ElevenLabs con `stability=0.62`, `style=0.12`, `similarity_boost=0.78` y `speed` ajustable (con fallback automático si la cuenta/plan no acepta `speed`).
  - Edge TTS neural ajustado a `rate="-12%"` y `pitch="-2Hz"` por defecto (en lugar de `-4%`), con pool de voces masculinas en español neutro/latino.
  - Nuevo selector **Ritmo de la voz** (`Pausada`, `Natural`, `Ágil`) en **Configuración → Apariencia**.
  - Limpieza de texto hablado mejorada: elimina URLs, redondea decimales largos, añade pausas naturales y pronuncia términos de trading (`RSI`, `MACD`, `ADX`, `ATR`, `SL`, `TP`, `P/L`, `BTC`, `ETH`).
- **Interfaz / botones más reales (`app.py`):**
  - Unificado el sistema de botones en todo el sitio (landing pública, navbar, login, sidebar, Spot, Futuros, Bots, Perfil y Configuración) con superficies planas sólidas (`#0284C7` primario, `#111827` secundario, `#059669` conectar bróker), bordes finos de 1px y texto nítido, eliminando neón lima `#D9FF00`, degradados cian-rosa y animaciones de rebote (`scale`/`translateY`).

## v153 — Página completa, login glass del sistema, ventana de BOT y motor especialista
- **Página completa (ya no se corta):** el hero exterior ocupaba un iframe fijo de 900px a `100vw` y el panel interior estaba topado a 1180px. Ahora: `100%`/`100dvh`, contenedor del iframe sin hueco de 900px, escenario con scroll si la pantalla es baja, y contenedor interior al 100% con respiro lateral adaptable.
- **Login moderno glass alineado con la UI de afuera:** se eliminó el fondo azul/morado ajeno (y su imagen base64 gigante). Tarjeta obsidian `rgba(11,17,29,0.80)` con blur, mismos cyan/esmeralda del panel, inputs cristal oscuro, botón plano `#0284C7` sin rebotes, tarjeta centrada a pantalla completa y responsive.
- **Menú BOT: botones que no se ven "IA":** estilo plano profesional (`#111827`, borde fino `#2B3A52`, primario sólido `#0E7490`, sin neón ni degradados brillantes ni `transform` con rebote) en Nuevo BOT, BOT rápido, filtros y chips de importe.
- **"+ Nuevo BOT" abre ventana:** la creación ahora es un `st.dialog` (ventana) con el resumen en vivo a la derecha; "BOT rápido" abre la misma ventana en modo rápido.
- **Arreglo del BOT que "no hacía nada" (causa raíz):** (1) "Activar al crearlo" nacía deshabilitado sin broker incluso en DEMO; (2) el toggle no dejaba encender un Autónomo sin broker ni en DEMO; (3) el worker solo guardaba señales en otra tabla y nunca actualizaba ops/P&L del BOT, y la sesión mostraba su copia vieja. Ahora: DEMO y "Solo señales" nacen/encienden En marcha sin broker; la BD del worker es la fuente de verdad al entrar al menú; cada fila muestra señal, score/100, detalle auditable, nº de señales y simulación abierta con su vencimiento.
- **Motor especialista (`core/bot_engine.py`) + worker v153:** ensamble multi-factor sobre **velas cerradas** (tendencia EMA/ADX, MACD, RSI, Bollinger, estocástico, ROC, confirmación de vela/rechazo) con pesos por estrategia (Atlas Auto, Rechazo OHLC v2, Estallido de rango, Extremos de fuerza, Pulso de rango), alineación de temporalidad superior y filtro de régimen (ADX/choppiness/ATR: no opera en serrucho). Gate: score ≥60, acuerdo ≥62% y régimen operable; si no, ESPERAR con el motivo. En DEMO abre **operación simulada** etiquetada, la liquida al vencimiento con precio real (payout configurable) y actualiza ops/P&L/win-rate; guardarraíles de pérdida diaria, 1 simulación abierta, cooldown por vela y martingala con pasos. En REAL solo registra la señal: la ejecución en broker exige la conexión web (SSID solo en memoria); nunca se inventan órdenes ni P/L.
- **Apartados en alta resolución:** fondos con copias 2x supersampleadas (`static/*@2x.webp`, `tools/make_2x_assets.py`) para pantallas Retina/4K; los canvas/gráficos ya usaban supersampling. Una imagen 1344px no se convierte en captura 8K real solo escalándola: el 2x evita el borroso al ampliar.
- **Sobre BotsStrike:** no se tiene acceso a su código ni a su IA interna (plataforma cerrada); no se copia ni se puede garantizar su precisión. El motor v153 replica el comportamiento (disciplina de entrada, gestión de riesgo, operación autónoma DEMO verificable), no un resultado garantizado: ningún sistema acierta siempre.
