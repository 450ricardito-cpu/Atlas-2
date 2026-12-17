import asyncio
import base64
from datetime import datetime, timedelta
from email.message import EmailMessage
import hashlib
import io
import json
import os
import random
import smtplib
import sqlite3
import ssl
import tempfile
from pathlib import Path
from urllib.parse import urlencode

import numpy as np
import pandas as pd
from core import indicators as ta
import plotly.graph_objects as go
import requests
import re
import streamlit as st
import streamlit.components.v1 as components
from PIL import Image

try:
    from core.atlas_brain import _fmt_p, institutional_trade_brain
except ImportError:
    from core.atlas_brain import institutional_trade_brain

    def _fmt_p(val: float) -> str:
        if val >= 1000:
            return f"${val:,.2f}"
        if val >= 1:
            return f"${val:,.4f}".rstrip("0").rstrip(".")
        if val >= 0.001:
            return f"${val:.5f}".rstrip("0").rstrip(".")
        return f"${val:.8f}".rstrip("0").rstrip(".")
from core.atlas_mind import ask_atlas_mind
from core.live_ticker import render_live_market_tape, render_live_asset_widget
from core.otc_broker_feed import fetch_broker_otc_candles
from core.supabase_store import is_supabase_configured, sb_delete, sb_insert, sb_select
from core.data_loader import fetch_binance_live_snapshot, list_all_crypto_pairs, load_market_data, load_resampled_intraday
from core.memory import add_memory, export_knowledge_json, get_global_memories, get_global_stats, get_memories, get_memory_context_text, get_trade_history, import_knowledge_json, init_memory_db, log_trade_operation, update_memory_outcome
from core.otc_vision import analyze_otc_image, learn_from_otc_outcome
from core.regime import detect_market_regime
from core.tournament import run_strategy_tournament
from strategies.otc_scripts import evaluate_otc_strategies, get_script_code

st.set_page_config(
    page_title="Atlas | Tu IA para el trading",
    page_icon="🌐",
    layout="wide",
    initial_sidebar_state="auto",
)
# --- SEO LOCAL & META ESTRUCTURADA (GOOGLE / OPEN GRAPH / JSON-LD) ---
st.markdown(
    """
    <!-- ATLAS_SEO_LOCAL_SCHEMA -->
    <meta name="description" content="ATLAS Trading de Rojas Corporation: Plataforma de análisis inteligente para trading Spot, Futuros y OTC con más de 107 pares, señales claras de compra/venta y escáner visual en vivo." />
    <meta name="keywords" content="trading IA, señales OTC, análisis Spot Futuros, ATLAS Trading, Rojas Corporation, plataforma de trading Venezuela, señales compra venta EUR/USD OTC" />
    <meta name="robots" content="index, follow" />
    <meta property="og:title" content="ATLAS Trading | IA para Trading Spot, Futuros y OTC" />
    <meta property="og:description" content="Análisis cuantitativo y visual en tiempo real con más de 107 pares OTC, señales claras de compra/venta y seguimiento en la nube." />
    <meta property="og:type" content="website" />
    <script type="application/ld+json">
    {
      "@context": "https://schema.org",
      "@type": "SoftwareApplication",
      "name": "ATLAS Trading - Rojas Corporation",
      "applicationCategory": "FinanceApplication",
      "operatingSystem": "Web",
      "description": "Inteligencia artificial de análisis técnico y visual para trading Spot, Futuros y OTC con más de 107 pares y alertas en tiempo real.",
      "areaServed": "VE",
      "url": "https://atlas-2-qfphrrr5pbib9uubspqfs5.streamlit.app",
      "publisher": {
        "@type": "Organization",
        "name": "Rojas Corporation",
        "address": {
          "@type": "PostalAddress",
          "addressLocality": "Punta de Mata",
          "addressRegion": "Monagas",
          "addressCountry": "VE"
        }
      }
    }
    </script>
    """,
    unsafe_allow_html=True,
)


# --- BASE CSS COMÚN + TIPOGRAFÍA INTER ---
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap');

    html, body, [class*="css"], .stApp, button, input, select, textarea {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif !important;
        -webkit-font-smoothing: antialiased;
    }
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header[data-testid="stHeader"] {
        background: transparent !important;
        visibility: visible !important;
        pointer-events: none !important;
    }
    header[data-testid="stHeader"] button,
    [data-testid="stSidebarCollapsedControl"],
    [data-testid="collapsedControl"],
    [data-testid="stExpandSidebarButton"] {
        pointer-events: auto !important;
        display: flex !important;
        visibility: visible !important;
        opacity: 1 !important;
        z-index: 99999 !important;
        background: #111216 !important;
        color: #FFFFFF !important;
        border: 1.5px solid #4ADE80 !important;
        border-radius: 12px !important;
        margin: 6px !important;
        box-shadow: 0 4px 14px rgba(0,0,0,0.45) !important;
    }
    header[data-testid="stHeader"] button *,
    [data-testid="stSidebarCollapsedControl"] *,
    [data-testid="collapsedControl"] *,
    [data-testid="stExpandSidebarButton"] * {
        color: #FFFFFF !important;
        fill: #FFFFFF !important;
    }
    [data-testid="stToolbarActions"], [data-testid="stMainMenu"], [data-testid="stAppDeployButton"] {
        display: none !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- CATÁLOGO GLOBAL DE ACTIVOS ---
SPOT_CATALOG = {
    "🌐 Todas las Criptos del Mundo (Binance / CCXT)": {},
    "Criptomonedas Top": {
        "BTC-USD": "Bitcoin",
        "ETH-USD": "Ethereum",
        "SOL-USD": "Solana",
        "BNB-USD": "BNB",
        "XRP-USD": "XRP",
        "ADA-USD": "Cardano",
        "DOGE-USD": "Dogecoin",
        "AVAX-USD": "Avalanche",
        "LINK-USD": "Chainlink",
        "DOT-USD": "Polkadot",
        "TRX-USD": "TRON",
        "LTC-USD": "Litecoin",
        "BCH-USD": "Bitcoin Cash",
        "ATOM-USD": "Cosmos",
        "TON11419-USD": "Toncoin",
        "SUI20947-USD": "Sui",
    },
    "Forex Mundial": {
        "EURUSD=X": "EUR/USD",
        "GBPUSD=X": "GBP/USD",
        "USDJPY=X": "USD/JPY",
        "USDCHF=X": "USD/CHF",
        "AUDUSD=X": "AUD/USD",
        "USDCAD=X": "USD/CAD",
        "NZDUSD=X": "NZD/USD",
        "EURGBP=X": "EUR/GBP",
        "EURJPY=X": "EUR/JPY",
        "GBPJPY=X": "GBP/JPY",
        "EURCHF=X": "EUR/CHF",
        "AUDJPY=X": "AUD/JPY",
        "CADJPY=X": "CAD/JPY",
        "USDMXN=X": "USD/MXN",
        "USDBRL=X": "USD/BRL",
        "USDCLP=X": "USD/CLP",
        "USDCOP=X": "USD/COP",
        "USDARS=X": "USD/ARS",
    },
    "Acciones Globales": {
        "NVDA": "NVIDIA",
        "AAPL": "Apple",
        "MSFT": "Microsoft",
        "AMZN": "Amazon",
        "GOOGL": "Alphabet (Google)",
        "META": "Meta",
        "TSLA": "Tesla",
        "AMD": "AMD",
        "NFLX": "Netflix",
        "PLTR": "Palantir",
        "COIN": "Coinbase",
        "MSTR": "MicroStrategy",
        "AVGO": "Broadcom",
        "TSM": "TSMC",
        "UBER": "Uber",
        "JPM": "JPMorgan Chase",
        "MELI": "MercadoLibre",
    },
    "Índices y ETFs": {
        "SPY": "S&P 500 ETF",
        "QQQ": "Nasdaq 100 ETF",
        "DIA": "Dow Jones ETF",
        "IWM": "Russell 2000 ETF",
        "GLD": "Oro ETF",
        "SLV": "Plata ETF",
        "USO": "Petróleo ETF",
        "^GSPC": "Índice S&P 500",
        "^IXIC": "Índice Nasdaq",
        "^DJI": "Índice Dow Jones",
    },
}

FUTURES_CATALOG = {
    "🌐 Todos los Futuros Binance / Mundo (CCXT)": {},
    "Cripto Futuros Binance Top (USDT-M)": {
        "BTC/USDT:USDT": "Bitcoin Perpetuo Binance",
        "ETH/USDT:USDT": "Ethereum Perpetuo Binance",
        "SOL/USDT:USDT": "Solana Perpetuo Binance",
        "BNB/USDT:USDT": "BNB Perpetuo Binance",
        "XRP/USDT:USDT": "XRP Perpetuo Binance",
        "DOGE/USDT:USDT": "Dogecoin Perpetuo Binance",
        "ADA/USDT:USDT": "Cardano Perpetuo Binance",
        "AVAX/USDT:USDT": "Avalanche Perpetuo Binance",
        "LINK/USDT:USDT": "Chainlink Perpetuo Binance",
        "SUI/USDT:USDT": "Sui Perpetuo Binance",
        "PEPE/USDT:USDT": "Pepe Perpetuo Binance",
        "TON/USDT:USDT": "Toncoin Perpetuo Binance",
        "TRX/USDT:USDT": "TRON Perpetuo Binance",
        "NEAR/USDT:USDT": "NEAR Perpetuo Binance",
        "WIF/USDT:USDT": "dogwifhat Perpetuo Binance",
        "LTC/USDT:USDT": "Litecoin Perpetuo Binance",
    },
    "Índices Bursátiles Mundiales": {
        "ES=F": "Futuro S&P 500 (EE.UU.)",
        "NQ=F": "Futuro Nasdaq 100 (EE.UU.)",
        "YM=F": "Futuro Dow Jones (EE.UU.)",
        "RTY=F": "Futuro Russell 2000",
        "^GDAXI": "DAX 40 (Alemania)",
        "^FTSE": "FTSE 100 (Reino Unido)",
        "^N225": "Nikkei 225 (Japón)",
        "^HSI": "Hang Seng (Hong Kong)",
    },
    "Metales y Energía": {
        "GC=F": "Oro",
        "SI=F": "Plata",
        "HG=F": "Cobre",
        "PL=F": "Platino",
        "CL=F": "Petróleo WTI",
        "BZ=F": "Petróleo Brent",
        "NG=F": "Gas Natural",
    },
    "Cripto y Divisas (CME)": {
        "BTC=F": "Futuro Bitcoin CME",
        "ETH=F": "Futuro Ether CME",
        "6E=F": "Futuro Euro FX",
        "6B=F": "Futuro Libra Esterlina",
        "6J=F": "Futuro Yen Japonés",
    },
    "Agrícolas": {
        "ZC=F": "Maíz",
        "ZW=F": "Trigo",
        "ZS=F": "Soja",
        "KC=F": "Café",
        "SB=F": "Azúcar",
    },
}

OTC_BROKERS = [
    "Todos los Brókers (Global)",
    "Pocket Option",
    "Quotex",
    "IQ Option",
    "Binomo",
    "Olymp Trade",
    "Deriv",
]

OTC_PAIRS = {
    # --- Forex Majors ---
    "EURUSD=X": "EUR/USD OTC",
    "GBPUSD=X": "GBP/USD OTC",
    "USDJPY=X": "USD/JPY OTC",
    "AUDUSD=X": "AUD/USD OTC",
    "USDCAD=X": "USD/CAD OTC",
    "USDCHF=X": "USD/CHF OTC",
    "NZDUSD=X": "NZD/USD OTC",
    # --- Forex Cruces Menores ---
    "EURGBP=X": "EUR/GBP OTC",
    "EURJPY=X": "EUR/JPY OTC",
    "GBPJPY=X": "GBP/JPY OTC",
    "AUDJPY=X": "AUD/JPY OTC",
    "CADJPY=X": "CAD/JPY OTC",
    "CHFJPY=X": "CHF/JPY OTC",
    "NZDJPY=X": "NZD/JPY OTC",
    "EURCHF=X": "EUR/CHF OTC",
    "EURAUD=X": "EUR/AUD OTC",
    "EURCAD=X": "EUR/CAD OTC",
    "EURNZD=X": "EUR/NZD OTC",
    "GBPAUD=X": "GBP/AUD OTC",
    "GBPCAD=X": "GBP/CAD OTC",
    "GBPCHF=X": "GBP/CHF OTC",
    "GBPNZD=X": "GBP/NZD OTC",
    "AUDCAD=X": "AUD/CAD OTC",
    "AUDCHF=X": "AUD/CHF OTC",
    "AUDNZD=X": "AUD/NZD OTC",
    "CADCHF=X": "CAD/CHF OTC",
    "NZDCAD=X": "NZD/CAD OTC",
    "NZDCHF=X": "NZD/CHF OTC",
    # --- Forex Exóticos / Emergentes (Quotex / Pocket Option / IQ) ---
    "USDBRL=X": "USD/BRL OTC",
    "USDMXN=X": "USD/MXN OTC",
    "USDARS=X": "USD/ARS OTC",
    "USDCLP=X": "USD/CLP OTC",
    "USDCOP=X": "USD/COP OTC",
    "USDZAR=X": "USD/ZAR OTC",
    "USDTRY=X": "USD/TRY OTC",
    "USDINR=X": "USD/INR OTC",
    "USDPKR=X": "USD/PKR OTC",
    "USDBDT=X": "USD/BDT OTC",
    "USDPHP=X": "USD/PHP OTC",
    "USDIDR=X": "USD/IDR OTC",
    "USDVND=X": "USD/VND OTC",
    "USDEGP=X": "USD/EGP OTC",
    "USDDZD=X": "USD/DZD OTC",
    "USDNGN=X": "USD/NGN OTC",
    "USDSGD=X": "USD/SGD OTC",
    "USDHKD=X": "USD/HKD OTC",
    "USDPLN=X": "USD/PLN OTC",
    "USDNOK=X": "USD/NOK OTC",
    "USDSEK=X": "USD/SEK OTC",
    "USDDKK=X": "USD/DKK OTC",
    "USDHUF=X": "USD/HUF OTC",
    "USDCZK=X": "USD/CZK OTC",
    "USDRUB=X": "USD/RUB OTC",
    "EURSGD=X": "EUR/SGD OTC",
    "EURPLN=X": "EUR/PLN OTC",
    "EURTRY=X": "EUR/TRY OTC",
    "EURHUF=X": "EUR/HUF OTC",
    "EURNOK=X": "EUR/NOK OTC",
    "EURSEK=X": "EUR/SEK OTC",
    # --- Criptomonedas OTC ---
    "BTC-USD": "BTC/USD OTC",
    "ETH-USD": "ETH/USD OTC",
    "SOL-USD": "SOL/USD OTC",
    "XRP-USD": "XRP/USD OTC",
    "BNB-USD": "BNB/USD OTC",
    "DOGE-USD": "DOGE/USD OTC",
    "LTC-USD": "LTC/USD OTC",
    "ADA-USD": "ADA/USD OTC",
    "AVAX-USD": "AVAX/USD OTC",
    "DOT-USD": "DOT/USD OTC",
    "LINK-USD": "LINK/USD OTC",
    "TRX-USD": "TRX/USD OTC",
    "BCH-USD": "BCH/USD OTC",
    "ATOM-USD": "ATOM/USD OTC",
    "TON-USD": "TON/USD OTC",
    "SUI-USD": "SUI/USD OTC",
    "SHIB-USD": "SHIB/USD OTC",
    "PEPE-USD": "PEPE/USD OTC",
    # --- Materias Primas OTC ---
    "GC=F": "Gold OTC",
    "SI=F": "Silver OTC",
    "CL=F": "WTI Crude OTC",
    "BZ=F": "Brent Oil OTC",
    "NG=F": "Natural Gas OTC",
    "HG=F": "Copper OTC",
    "PL=F": "Platinum OTC",
    "PA=F": "Palladium OTC",
    # --- Índices OTC ---
    "^GSPC": "US 500 OTC",
    "^NDX": "US 100 OTC",
    "^DJI": "US 30 OTC",
    "^GDAXI": "DAX 40 OTC",
    "^FTSE": "FTSE 100 OTC",
    "^N225": "Nikkei 225 OTC",
    "^FCHI": "CAC 40 OTC",
    "^STOXX50E": "EuroStoxx 50 OTC",
    # --- Acciones Populares OTC ---
    "AAPL": "Apple OTC",
    "MSFT": "Microsoft OTC",
    "AMZN": "Amazon OTC",
    "TSLA": "Tesla OTC",
    "META": "Meta OTC",
    "NVDA": "Nvidia OTC",
    "GOOGL": "Google OTC",
    "NFLX": "Netflix OTC",
    "BA": "Boeing OTC",
    "INTC": "Intel OTC",
    "JNJ": "Johnson & Johnson OTC",
    "MCD": "McDonald's OTC",
    "PFE": "Pfizer OTC",
    "NKE": "Nike OTC",
}

OTC_TIMEFRAMES = ["5s", "15s", "30s", "1min", "2min", "5min", "15min", "1hr"]

AVATAR_OPTIONS = ["🦊", "🦁", "🐺", "🦅", "🐉", "🤖", "💎", "⚡", "🌐", "🧠"]

ATLAS_THEMES = {
    "glassy": {
        "label": "Glassy Dashboard V30 (Frosted Pro)",
        "outer_bg": "radial-gradient(circle at 18% 20%, rgba(96, 165, 250, 0.24) 0%, transparent 45%), radial-gradient(circle at 82% 80%, rgba(74, 222, 128, 0.18) 0%, transparent 48%), linear-gradient(135deg, #101622 0%, #1B2433 50%, #0D121C 100%)",
        "main_bg": "rgba(255, 255, 255, 0.045)",
        "card_bg": "rgba(255, 255, 255, 0.075)",
        "card_border": "rgba(255, 255, 255, 0.16)",
        "text_primary": "#F8FAFC",
        "text_muted": "#94A3B8",
        "sidebar_bg": "rgba(14, 19, 30, 0.65)",
        "accent": "#4ADE80",
        "accent_dark": "#4ADE80",
        "accent_soft": "rgba(74, 222, 128, 0.18)",
        "chart_template": "plotly_dark",
        "chart_bg": "rgba(15, 23, 42, 0.28)",
        "chart_grid": "rgba(255, 255, 255, 0.07)",
    },
    "twilight": {
        "label": "Atardecer Glassy (Twilight)",
        "outer_bg": "radial-gradient(circle at 20% 18%, rgba(245, 158, 108, 0.28) 0%, transparent 48%), radial-gradient(circle at 82% 78%, rgba(139, 76, 112, 0.30) 0%, transparent 50%), linear-gradient(135deg, #231936 0%, #3d2645 50%, #1c152b 100%)",
        "main_bg": "rgba(255, 255, 255, 0.055)",
        "card_bg": "rgba(255, 255, 255, 0.085)",
        "card_border": "rgba(245, 158, 108, 0.24)",
        "text_primary": "#FFF7ED",
        "text_muted": "#E2C6B8",
        "sidebar_bg": "rgba(35, 25, 54, 0.72)",
        "accent": "#F59E6C",
        "accent_dark": "#F59E6C",
        "accent_soft": "rgba(245, 158, 108, 0.20)",
        "chart_template": "plotly_dark",
        "chart_bg": "rgba(35, 25, 54, 0.34)",
        "chart_grid": "rgba(255, 255, 255, 0.08)",
    },
    "crema": {
        "label": "Crema Clásico (Rojas Original)",
        "outer_bg": "linear-gradient(135deg, #2B2E43 0%, #4A4E69 50%, #24273A 100%)",
        "main_bg": "#F4F3EE",
        "card_bg": "#FFFFFF",
        "card_border": "#ECEAE4",
        "text_primary": "#111827",
        "text_muted": "#6B7280",
        "sidebar_bg": "#111216",
        "accent": "#4ADE80",
        "accent_dark": "#15803D",
        "accent_soft": "#DCFCE7",
        "chart_template": "plotly_white",
        "chart_bg": "#FFFFFF",
        "chart_grid": "#F3F4F6",
    },
    "obsidiana": {
        "label": "Obsidiana Nocturna (Dark Pro)",
        "outer_bg": "linear-gradient(135deg, #050608 0%, #111827 50%, #090A0F 100%)",
        "main_bg": "#0F1117",
        "card_bg": "#181B24",
        "card_border": "#262B38",
        "text_primary": "#F3F4F6",
        "text_muted": "#9CA3AF",
        "sidebar_bg": "#090B10",
        "accent": "#4ADE80",
        "accent_dark": "#4ADE80",
        "accent_soft": "rgba(74, 222, 128, 0.16)",
        "chart_template": "plotly_dark",
        "chart_bg": "#181B24",
        "chart_grid": "#262B38",
    },
    "zafiro": {
        "label": "Zafiro Institucional",
        "outer_bg": "linear-gradient(135deg, #0F172A 0%, #1E3A8A 50%, #0F172A 100%)",
        "main_bg": "#EEF2F7",
        "card_bg": "#FFFFFF",
        "card_border": "#DCE4F0",
        "text_primary": "#0F172A",
        "text_muted": "#475569",
        "sidebar_bg": "#0F172A",
        "accent": "#3B82F6",
        "accent_dark": "#1D4ED8",
        "accent_soft": "#DBEAFE",
        "chart_template": "plotly_white",
        "chart_bg": "#FFFFFF",
        "chart_grid": "#E2E8F0",
    },
    "esmeralda": {
        "label": "Esmeralda Cuántica",
        "outer_bg": "linear-gradient(135deg, #022C22 0%, #065F46 50%, #022C22 100%)",
        "main_bg": "#ECFDF5",
        "card_bg": "#FFFFFF",
        "card_border": "#D1FAE5",
        "text_primary": "#064E3B",
        "text_muted": "#047857",
        "sidebar_bg": "#064E3B",
        "accent": "#10B981",
        "accent_dark": "#047857",
        "accent_soft": "#D1FAE5",
        "chart_template": "plotly_white",
        "chart_bg": "#FFFFFF",
        "chart_grid": "#D1FAE5",
    },
    "oro": {
        "label": "Oro Imperial (Luxury)",
        "outer_bg": "linear-gradient(135deg, #0C0A09 0%, #292524 50%, #0C0A09 100%)",
        "main_bg": "#141210",
        "card_bg": "#1F1B18",
        "card_border": "#362F28",
        "text_primary": "#FAF5EB",
        "text_muted": "#D6C7B2",
        "sidebar_bg": "#0A0908",
        "accent": "#F59E0B",
        "accent_dark": "#FBBF24",
        "accent_soft": "rgba(245, 158, 11, 0.18)",
        "chart_template": "plotly_dark",
        "chart_bg": "#1F1B18",
        "chart_grid": "#362F28",
    },
    "carmesi": {
        "label": "Carmesí Trading",
        "outer_bg": "linear-gradient(135deg, #180A0D 0%, #4C0519 50%, #180A0D 100%)",
        "main_bg": "#140D10",
        "card_bg": "#1F1418",
        "card_border": "#3B222A",
        "text_primary": "#FFF1F2",
        "text_muted": "#FDA4AF",
        "sidebar_bg": "#0D0709",
        "accent": "#FB7185",
        "accent_dark": "#FB7185",
        "accent_soft": "rgba(251, 113, 133, 0.18)",
        "chart_template": "plotly_dark",
        "chart_bg": "#1F1418",
        "chart_grid": "#3B222A",
    },
}


def _get_secret(key: str, default: str = "") -> str:
    val = os.environ.get(key, "")
    if val:
        return str(val).strip()
    try:
        return str(st.secrets.get(key, default)).strip()
    except Exception:
        return default

# --- BASE DE DATOS DE USUARIOS (SQLite con fallback seguro) ---
def _resolve_db_path() -> Path:
    primary = Path(__file__).parent / "data" / "users.db"
    try:
        primary.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(primary, timeout=5) as c:
            c.execute("CREATE TABLE IF NOT EXISTS _ping (x INTEGER)")
        return primary
    except Exception:
        fallback = Path(tempfile.gettempdir()) / "atlas_users.db"
        fallback.parent.mkdir(parents=True, exist_ok=True)
        return fallback


DB_PATH = _resolve_db_path()


def _ensure_users_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            avatar TEXT DEFAULT '🦊',
            avatar_b64 TEXT DEFAULT '',
            theme TEXT DEFAULT 'crema',
            voice_auto INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS password_resets (
            email TEXT PRIMARY KEY,
            code TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS active_sessions (
            session_id TEXT PRIMARY KEY,
            last_seen TEXT NOT NULL
        )
        """
    )
    for ddl in [
        "ALTER TABLE users ADD COLUMN avatar TEXT DEFAULT '🦊'",
        "ALTER TABLE users ADD COLUMN avatar_b64 TEXT DEFAULT ''",
        "ALTER TABLE users ADD COLUMN theme TEXT DEFAULT 'crema'",
        "ALTER TABLE users ADD COLUMN voice_auto INTEGER DEFAULT 1",
        "ALTER TABLE users ADD COLUMN surname TEXT DEFAULT ''",
        "ALTER TABLE users ADD COLUMN phone TEXT DEFAULT ''",
        "ALTER TABLE users ADD COLUMN currency TEXT DEFAULT 'USD'",
    ]:
        try:
            conn.execute(ddl)
        except sqlite3.OperationalError:
            pass


def _init_db():
    try:
        with sqlite3.connect(DB_PATH, timeout=5) as conn:
            _ensure_users_schema(conn)
    except Exception:
        pass
    try:
        init_memory_db()
    except Exception:
        pass


def touch_and_count_online(session_id: str) -> tuple[int, int]:
    now = datetime.now()
    cutoff = (now - timedelta(minutes=10)).isoformat()
    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS active_sessions (session_id TEXT PRIMARY KEY, last_seen TEXT NOT NULL)"
            )
            conn.execute(
                "INSERT OR REPLACE INTO active_sessions (session_id, last_seen) VALUES (?, ?)",
                (session_id, now.isoformat()),
            )
            conn.execute("DELETE FROM active_sessions WHERE last_seen < ?", (cutoff,))
            online_n = conn.execute("SELECT COUNT(*) FROM active_sessions").fetchone()[0]
            total_u = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        return max(1, int(online_n)), int(total_u)
    except Exception:
        return 1, 1


def _hash_pw(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def _backup_user_cloud(name: str, surname: str, email: str, pw_hash: str, phone: str = "", currency: str = "USD") -> None:
    try:
        from core.supabase_store import is_supabase_configured, sb_insert
        if is_supabase_configured():
            payload = {
                "name": name.strip(),
                "surname": surname.strip(),
                "email": email.strip().lower(),
                "password_hash": pw_hash,
                "phone": phone.strip(),
                "currency": currency,
                "avatar": "🦊",
                "theme": "crema",
                "voice_auto": True,
            }
            sb_insert(
                "atlas_memory",
                {
                    "user_email": email.strip().lower(),
                    "category": "CuentaATLAS",
                    "title": (name.strip() or email.strip().lower())[:140],
                    "content": json.dumps(payload, ensure_ascii=False),
                    "outcome": "Activa",
                    "is_global": 0,
                },
            )
    except Exception:
        pass


def _find_user_cloud(ident: str) -> dict | None:
    try:
        from core.supabase_store import is_supabase_configured, sb_select
        if not is_supabase_configured() or not ident:
            return None
        rows = sb_select("atlas_memory", {"category": "eq.CuentaATLAS", "user_email": f"eq.{ident}", "order": "id.desc", "limit": "5"}) or []
        if not rows:
            rows = sb_select("atlas_memory", {"category": "eq.CuentaATLAS", "order": "id.desc", "limit": "500"}) or []
        for r in rows:
            try:
                data = json.loads(r.get("content") or "{}")
            except Exception:
                continue
            em = (data.get("email") or r.get("user_email") or "").strip().lower()
            nm = (data.get("name") or r.get("title") or "").strip().lower()
            if ident in (em, nm) and em:
                # Rehidratar en SQLite local para futuras consultas rápidas
                try:
                    with sqlite3.connect(DB_PATH) as conn:
                        conn.execute(
                            "INSERT OR IGNORE INTO users (name, surname, email, password_hash, phone, currency, avatar, avatar_b64, theme, voice_auto) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (
                                data.get("name", em.split("@")[0]),
                                data.get("surname", ""),
                                em,
                                data.get("password_hash", ""),
                                data.get("phone", ""),
                                data.get("currency", "USD"),
                                data.get("avatar", "🦊"),
                                "",
                                data.get("theme", "glassy"),
                                1 if data.get("voice_auto", True) else 0,
                            ),
                        )
                except Exception:
                    pass
                return data
    except Exception:
        pass
    return None


def register_user(name: str, email: str, password: str, surname: str = "", phone: str = "", currency: str = "USD") -> tuple[bool, str]:
    clean_email = email.strip().lower()
    pw_hash = _hash_pw(password)
    try:
        with sqlite3.connect(DB_PATH, timeout=5) as conn:
            _ensure_users_schema(conn)
            conn.execute(
                "INSERT INTO users (name, surname, email, password_hash, phone, currency, avatar, avatar_b64, theme, voice_auto) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (name.strip(), surname.strip(), clean_email, pw_hash, phone.strip(), currency, "🦊", "", "crema", 1),
            )
        _backup_user_cloud(name, surname, clean_email, pw_hash, phone, currency)
        return True, "Cuenta creada correctamente."
    except sqlite3.IntegrityError:
        return False, "Ese correo ya está registrado. Inicia sesión en la otra pestaña."
    except Exception as exc:
        _backup_user_cloud(name, surname, clean_email, pw_hash, phone, currency)
        return True, f"Cuenta creada en la nube ({exc.__class__.__name__})."


SAVED_LOGIN_PATH = Path(__file__).parent / "data" / "saved_login.json"


def _load_saved_login() -> dict:
    try:
        if SAVED_LOGIN_PATH.exists():
            data = json.loads(SAVED_LOGIN_PATH.read_text(encoding="utf-8"))
            pw_b64 = data.get("pw_b64", "")
            pw = base64.b64decode(pw_b64.encode("ascii")).decode("utf-8") if pw_b64 else ""
            return {"email": data.get("email", ""), "password": pw, "remember": bool(data.get("remember", True))}
    except Exception:
        pass
    return {"email": "", "password": "", "remember": True}


def _save_login_creds(email_or_user: str, password: str, remember: bool) -> None:
    try:
        SAVED_LOGIN_PATH.parent.mkdir(parents=True, exist_ok=True)
        if remember and email_or_user.strip() and password:
            pw_b64 = base64.b64encode(password.encode("utf-8")).decode("ascii")
            SAVED_LOGIN_PATH.write_text(
                json.dumps({"email": email_or_user.strip(), "pw_b64": pw_b64, "remember": True}),
                encoding="utf-8",
            )
        elif SAVED_LOGIN_PATH.exists():
            SAVED_LOGIN_PATH.unlink()
    except Exception:
        pass


def user_exists(email_or_name: str) -> bool:
    ident = email_or_name.strip().lower()
    if not ident:
        return False
    try:
        with sqlite3.connect(DB_PATH, timeout=5) as conn:
            _ensure_users_schema(conn)
            row = conn.execute(
                "SELECT 1 FROM users WHERE LOWER(email) = ? OR LOWER(name) = ?",
                (ident, ident),
            ).fetchone()
        if row is not None:
            return True
    except Exception:
        pass
    return _find_user_cloud(ident) is not None


def authenticate_user(email: str, password: str) -> dict | None:
    ident = email.strip().lower()
    pw_h = _hash_pw(password)
    row = None
    try:
        with sqlite3.connect(DB_PATH, timeout=5) as conn:
            _ensure_users_schema(conn)
            row = conn.execute(
                "SELECT name, email, avatar, avatar_b64, created_at, theme, voice_auto FROM users WHERE (LOWER(email) = ? OR LOWER(name) = ?) AND password_hash = ?",
                (ident, ident, pw_h),
            ).fetchone()
    except Exception:
        row = None
    if not row:
        cloud_u = _find_user_cloud(ident)
        if cloud_u and cloud_u.get("password_hash") == pw_h:
            return {
                "name": cloud_u.get("name", ident.split("@")[0]),
                "email": cloud_u.get("email", ident),
                "avatar": cloud_u.get("avatar", "🦊"),
                "avatar_b64": "",
                "created_at": "",
                "theme": cloud_u.get("theme", "glassy") if cloud_u.get("theme") in ATLAS_THEMES else "crema",
                "voice_auto": bool(cloud_u.get("voice_auto", True)),
            }
        return None
    # Asegurar que la cuenta también exista en Supabase para no perderse en futuras actualizaciones
    try:
        if _find_user_cloud(row[1].strip().lower()) is None:
            _backup_user_cloud(row[0], "", row[1], pw_h)
    except Exception:
        pass
    return {
        "name": row[0],
        "email": row[1],
        "avatar": row[2] or "🦊",
        "avatar_b64": row[3] or "",
        "created_at": row[4] or "",
        "theme": row[5] if row[5] in ATLAS_THEMES else "crema",
        "voice_auto": True if row[6] is None else bool(row[6]),
    }


def upsert_oauth_user(name: str, email: str) -> dict:
    clean_email = email.strip().lower()
    clean_name = (name or clean_email.split("@")[0]).strip()
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT name, email, avatar, avatar_b64, created_at, theme, voice_auto FROM users WHERE email = ?",
            (clean_email,),
        ).fetchone()
        if not row:
            rand_pw = _hash_pw(f"oauth_{clean_email}_{random.randint(100000, 999999)}")
            conn.execute(
                "INSERT INTO users (name, email, password_hash, avatar, avatar_b64, theme, voice_auto) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (clean_name, clean_email, rand_pw, "🦊", "", "crema", 1),
            )
            row = conn.execute(
                "SELECT name, email, avatar, avatar_b64, created_at, theme, voice_auto FROM users WHERE email = ?",
                (clean_email,),
            ).fetchone()
    return {
        "name": row[0],
        "email": row[1],
        "avatar": row[2] or "🦊",
        "avatar_b64": row[3] or "",
        "created_at": row[4] or "",
        "theme": row[5] if row[5] in ATLAS_THEMES else "crema",
        "voice_auto": True if row[6] is None else bool(row[6]),
    }


def update_user_profile(email: str, name: str, avatar: str, avatar_b64: str):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "UPDATE users SET name = ?, avatar = ?, avatar_b64 = ? WHERE email = ?",
            (name.strip(), avatar, avatar_b64, email.strip().lower()),
        )


def update_user_preferences(email: str, theme: str, voice_auto: bool):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "UPDATE users SET theme = ?, voice_auto = ? WHERE email = ?",
            (theme, 1 if voice_auto else 0, email.strip().lower()),
        )


def create_password_reset_code(email: str) -> tuple[bool, str]:
    clean_email = email.strip().lower()
    with sqlite3.connect(DB_PATH) as conn:
        exists = conn.execute("SELECT 1 FROM users WHERE email = ?", (clean_email,)).fetchone()
        if not exists:
            return False, "No existe ninguna cuenta registrada con ese correo."
        code = f"{random.randint(100000, 999999)}"
        expires = (datetime.now() + timedelta(minutes=15)).isoformat()
        conn.execute(
            "INSERT OR REPLACE INTO password_resets (email, code, expires_at) VALUES (?, ?, ?)",
            (clean_email, code, expires),
        )
    return True, code


def send_reset_email(to_email: str, code: str) -> tuple[bool, str]:
    smtp_email = _get_secret("SMTP_EMAIL")
    smtp_pass = _get_secret("SMTP_PASSWORD")
    if not smtp_email or not smtp_pass:
        return (
            False,
            "El envío automático de correos requiere configurar SMTP_EMAIL y SMTP_PASSWORD en Streamlit Secrets (por ejemplo, una App Password de Gmail).",
        )
    try:
        msg = EmailMessage()
        msg["Subject"] = "ATLAS | Código de recuperación de contraseña"
        msg["From"] = f"ATLAS - Rojas Corporation <{smtp_email}>"
        msg["To"] = to_email
        msg.set_content(
            f"Hola,\n\nTu código de recuperación para ATLAS es: {code}\n\n"
            "Este código vence en 15 minutos.\n\n— Rojas Corporation"
        )
        context = ssl.create_default_context()
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context, timeout=15) as server:
            server.login(smtp_email, smtp_pass)
            server.send_message(msg)
        return True, "Código enviado a tu correo. Revisa tu bandeja de entrada o spam."
    except Exception as exc:
        return False, f"No se pudo enviar el correo: {exc}"


def reset_password_with_code(email: str, code: str, new_password: str) -> tuple[bool, str]:
    clean_email = email.strip().lower()
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT code, expires_at FROM password_resets WHERE email = ?",
            (clean_email,),
        ).fetchone()
        if not row:
            return False, "Primero solicita un código de recuperación."
        saved_code, expires_at = row
        if saved_code != code.strip():
            return False, "El código ingresado es incorrecto."
        if datetime.now() > datetime.fromisoformat(expires_at):
            return False, "El código expiró. Solicita uno nuevo."
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE email = ?",
            (_hash_pw(new_password), clean_email),
        )
        conn.execute("DELETE FROM password_resets WHERE email = ?", (clean_email,))
    return True, "Contraseña actualizada. Ya puedes iniciar sesión."


ELEVENLABS_VOICE_FEMALE = "ByzPpv6d6pT90CCpgb7k"
ELEVENLABS_VOICE_MALE = "5IVIDaJ9euE4sYMwKwGA"
ELEVENLABS_VOICE_ID = ELEVENLABS_VOICE_FEMALE


def _clean_display_text(raw: str) -> str:
    t = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", raw)
    t = re.sub(r"[#*_`>]+", " ", t)
    return " ".join(t.split())


def _clean_speech_text(raw: str) -> str:
    t = _clean_display_text(raw)
    # Quitar emojis y símbolos decorativos para lectura fluida
    t = re.sub(r"[🌐📊📈📉⚡🚀✅⚠️🎯🛡️📌💬🧹🎙️🔇📎✨🔥💡🎓🔧]+", " ", t)
    # Quitar comas de miles estilo inglés (95,432.50 -> 95432.50) para que la voz lea el número completo
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    # Convertir precios con $ / US$ / USD / USDT siempre a dólares (nunca pesos)
    t = re.sub(r"(?:US|USD)?\$\s*1(?![\d.])\b(?:\s*(?:USD|USDT|USDC|dólares|dolar))?", "1 dólar", t, flags=re.I)
    t = re.sub(r"(?:US|USD)?\$\s*(\d+(?:\.\d+)?)(?:\s*(?:USD|USDT|USDC|dólares|dolares))?", r"\1 dólares", t, flags=re.I)
    t = t.replace("$", " dólares ")
    t = re.sub(r"\b(USDT|USDC|BUSD|USD)\b", "dólares", t, flags=re.I)
    t = re.sub(r"dólares\s+dólares", "dólares", t, flags=re.I)
    # Porcentajes con signo natural
    t = re.sub(r"\+(\d+(?:\.\d+)?)\s*%", r"más \1 por ciento", t)
    t = re.sub(r"-(\d+(?:\.\d+)?)\s*%", r"menos \1 por ciento", t)
    t = t.replace("%", " por ciento")
    # Ratios y términos técnicos a lenguaje hablado natural
    t = re.sub(r"\b(\d+)\s*x\s*[–\-]\s*(\d+)\s*x\b", r"de \1 a \2 equis", t, flags=re.I)
    t = re.sub(r"\b(\d+)\s*x\b", r"\1 equis", t, flags=re.I)
    t = re.sub(r"\b1\s*:\s*(\d+(?:\.\d+)?)\b", r"uno a \1", t)
    t = re.sub(r"\bR\s*:\s*R\b", "riesgo beneficio", t, flags=re.I)
    t = re.sub(r"\bEMA\s*200\b", "media de 200", t, flags=re.I)
    t = re.sub(r"\bEMA\s*50\b", "media de 50", t, flags=re.I)
    t = re.sub(r"\bEMA\s*20\b", "media de 20", t, flags=re.I)
    t = re.sub(r"\bRSI\s*\(14\)", "R S I", t, flags=re.I)
    t = re.sub(r"\bADX\s*\(14\)", "A D X", t, flags=re.I)
    t = re.sub(r"\bATR\s*\(14\)", "A T R", t, flags=re.I)
    t = re.sub(r"\bOTC\b", "O T C", t)
    t = re.sub(r"\bSMC\b", "Smart Money", t)
    t = re.sub(r"\b1D\b", "en gráfico diario", t)
    t = re.sub(r"\b4H\b", "en cuatro horas", t)
    t = re.sub(r"\b1H\b", "en una hora", t)
    t = t.replace("/", " contra ").replace("|", ". ").replace("•", ". ").replace("=", " en ")
    t = re.sub(r"\s*[;]+\s*", ". ", t)
    t = re.sub(r"\.{2,}", ".", t)
    return " ".join(t.split())


def _render_voice_wave(audio_bytes: bytes, spoken_text: str = "", autoplay: bool = True, show_orb: bool = True):
    """Visualizador orbital 3D de partículas idéntico al estilo Obsidian LARP: esfera 3D de puntos, órbitas con satélites luminosos, picos radiales reactivos a la voz y subtítulo centrado."""
    import json as _json
    b64 = base64.b64encode(audio_bytes).decode("ascii")
    if not show_orb:
        auto_attr = "autoplay" if autoplay else ""
        components.html(
            f'<audio id="atlas_hero_audio" {auto_attr} controls style="width:100%;height:34px;margin-top:6px;border-radius:10px;opacity:0.88;"><source src="data:audio/mp3;base64,{b64}" type="audio/mpeg"></audio>',
            height=48,
        )
        return
    uid = f"orb_{abs(hash(b64[:48] + spoken_text[:24]))}"
    auto_attr = "autoplay" if autoplay else ""
    safe_words = _json.dumps(spoken_text.split() if spoken_text else ["ATLAS", "hablando..."])
    html_orb = f"""
    <div id="box_{uid}" style="position:relative;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;background:radial-gradient(circle at 50% 44%, rgba(30,41,59,0.42) 0%, #050608 65%, #020305 100%);border:1px solid rgba(255,255,255,0.09);border-radius:22px;padding:12px 18px 16px 18px;box-sizing:border-box;box-shadow:0 18px 48px rgba(0,0,0,0.72);font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;overflow:hidden;">
      <button id="btn_{uid}" onclick="toggle_{uid}()" title="Toca para pausar o repetir a ATLAS" style="background:transparent;border:none;padding:0;margin:0;cursor:pointer;width:230px;height:230px;display:flex;align-items:center;justify-content:center;outline:none;">
        <canvas id="cv_{uid}" width="460" height="460" style="width:230px;height:230px;display:block;"></canvas>
      </button>
      <div id="txt_{uid}" style="font-size:14px;font-weight:400;color:#CBD5E1;line-height:1.45;text-align:center;max-width:90%;min-height:40px;letter-spacing:0.15px;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;"></div>
      <div style="position:absolute;top:11px;right:15px;display:flex;align-items:center;gap:6px;font-size:10px;font-weight:600;letter-spacing:1.2px;text-transform:uppercase;color:#64748B;">
        <span id="dot_{uid}" style="width:6px;height:6px;border-radius:50%;background:#10E88A;box-shadow:0 0 8px #10E88A;display:inline-block;"></span>
        <span id="st_{uid}">ATLAS</span>
      </div>
      <audio id="au_{uid}" {auto_attr} style="display:none;">
        <source src="data:audio/mp3;base64,{b64}" type="audio/mpeg">
      </audio>
    </div>
    <script>
    (function() {{
      const audio = document.getElementById("au_{uid}");
      const canvas = document.getElementById("cv_{uid}");
      const txtEl = document.getElementById("txt_{uid}");
      const stEl = document.getElementById("st_{uid}");
      const dotEl = document.getElementById("dot_{uid}");
      const ctx = canvas.getContext("2d");
      const words = {safe_words};
      let actx = null, analyser = null, dataArr = null, wired = false;

      // Esfera 3D de puntos (distribución Fibonacci)
      const N_SPHERE = 190;
      const spherePts = [];
      const goldenAngle = Math.PI * (3 - Math.sqrt(5));
      for (let i = 0; i < N_SPHERE; i++) {{
        const y = 1 - (i / (N_SPHERE - 1)) * 2;
        const radiusAtY = Math.sqrt(Math.max(0, 1 - y * y));
        const theta = goldenAngle * i;
        spherePts.push({{
          x: Math.cos(theta) * radiusAtY,
          y: y,
          z: Math.sin(theta) * radiusAtY
        }});
      }}

      // Estrellas lejanas sutiles en el fondo oscuro
      const stars = Array.from({{length: 55}}, () => ({{
        x: Math.random() * 460,
        y: Math.random() * 460,
        r: 0.6 + Math.random() * 1.1,
        o: 0.12 + Math.random() * 0.35,
        tw: Math.random() * Math.PI * 2
      }}));

      function updateSubtitle() {{
        if (!words || !words.length) return;
        const dur = (audio.duration && isFinite(audio.duration) && audio.duration > 0) ? audio.duration : Math.max(2.5, words.length * 0.36);
        const cur = audio.currentTime || 0;
        const ratio = Math.min(1, Math.max(0, cur / dur));
        const idx = Math.min(words.length - 1, Math.floor(ratio * words.length));
        const winSize = 13;
        const start = Math.max(0, Math.floor(idx / winSize) * winSize);
        const end = Math.min(words.length, start + winSize);
        const slice = words.slice(start, end);
        const rel = idx - start;
        txtEl.innerHTML = slice.map((w, i) => {{
          if (i === rel && !audio.paused && !audio.ended) {{
            return `<span style="color:#FFFFFF;font-weight:600;text-shadow:0 0 12px rgba(255,255,255,0.7);">${{w}}</span>`;
          }} else if (i < rel) {{
            return `<span style="color:#E2E8F0;">${{w}}</span>`;
          }}
          return `<span style="color:#64748B;">${{w}}</span>`;
        }}).join(" ");
      }}

      function wireAudio() {{
        if (wired) return;
        try {{
          const AudioCtx = window.AudioContext || window.webkitAudioContext;
          actx = new AudioCtx();
          const srcNode = actx.createMediaElementSource(audio);
          analyser = actx.createAnalyser();
          analyser.fftSize = 128;
          analyser.smoothingTimeConstant = 0.76;
          srcNode.connect(analyser);
          analyser.connect(actx.destination);
          dataArr = new Uint8Array(analyser.frequencyBinCount);
          wired = true;
        }} catch(e) {{}}
      }}

      window["toggle_{uid}"] = function() {{
        wireAudio();
        if (actx && actx.state === "suspended") actx.resume();
        if (audio.paused || audio.ended) {{
          if (audio.ended) audio.currentTime = 0;
          audio.play().catch(()=>{{}});
        }} else {{
          audio.pause();
        }}
      }};

      function stopOtherAudios() {{
        try {{
          const pdoc = window.parent.document;
          pdoc.querySelectorAll("audio").forEach((a) => {{ if (a !== audio) a.pause(); }});
          pdoc.querySelectorAll("iframe").forEach((ifr) => {{
            try {{
              if (ifr.contentWindow && ifr.contentWindow !== window && ifr.contentWindow.document) {{
                ifr.contentWindow.document.querySelectorAll("audio").forEach((a) => a.pause());
              }}
            }} catch(e) {{}}
          }});
        }} catch(e) {{}}
      }}

      audio.addEventListener("play", () => {{
        stopOtherAudios();
        wireAudio();
        if (actx && actx.state === "suspended") actx.resume();
        stEl.textContent = "HABLANDO";
        dotEl.style.background = "#10E88A";
        dotEl.style.boxShadow = "0 0 10px #10E88A";
      }});
      audio.addEventListener("pause", () => {{
        if (!audio.ended) {{
          stEl.textContent = "PAUSA";
          dotEl.style.background = "#94A3B8";
          dotEl.style.boxShadow = "none";
        }}
      }});
      audio.addEventListener("ended", () => {{
        stEl.textContent = "LISTO";
        dotEl.style.background = "#E2E8F0";
        dotEl.style.boxShadow = "0 0 8px rgba(255,255,255,0.5)";
        txtEl.innerHTML = `<span style="color:#CBD5E1;">${{words.slice(-13).join(" ")}}</span>`;
      }});
      audio.addEventListener("timeupdate", updateSubtitle);

      let phase = 0;
      function draw() {{
        requestAnimationFrame(draw);
        const w = canvas.width, h = canvas.height, cx = w / 2, cy = h / 2;
        ctx.clearRect(0, 0, w, h);
        const playing = !audio.paused && !audio.ended;

        let amp = 0.0;
        if (wired && analyser && playing) {{
          analyser.getByteFrequencyData(dataArr);
          let sum = 0;
          for (let i = 0; i < dataArr.length; i++) sum += dataArr[i];
          amp = Math.min(1.0, sum / (dataArr.length * 105));
        }} else if (playing) {{
          amp = 0.42 + 0.30 * Math.abs(Math.sin(phase * 2.2));
        }}
        phase += playing ? 0.042 : 0.011;

        // Estrellas suaves de fondo
        for (const s of stars) {{
          const tw = 0.65 + 0.35 * Math.sin(phase * 1.4 + s.tw);
          ctx.fillStyle = `rgba(226,232,240,${{(s.o * tw).toFixed(2)}})`;
          ctx.beginPath();
          ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
          ctx.fill();
        }}

        // Resplandor difuso detrás de la esfera
        const glow = ctx.createRadialGradient(cx, cy, 12, cx, cy, 180);
        glow.addColorStop(0, playing ? `rgba(255,255,255,${{(0.16 + amp * 0.18).toFixed(2)}})` : "rgba(255,255,255,0.07)");
        glow.addColorStop(0.5, "rgba(148,163,184,0.04)");
        glow.addColorStop(1, "rgba(5,6,8,0)");
        ctx.fillStyle = glow;
        ctx.beginPath();
        ctx.arc(cx, cy, 185, 0, Math.PI * 2);
        ctx.fill();

        // Órbita exterior 1 (anillo fino + satélites luminosos)
        ctx.strokeStyle = "rgba(255,255,255,0.10)";
        ctx.lineWidth = 1.0;
        ctx.beginPath();
        ctx.arc(cx, cy, 186 + amp * 6, 0, Math.PI * 2);
        ctx.stroke();

        // Órbita media punteada
        ctx.save();
        ctx.setLineDash([2, 8]);
        ctx.strokeStyle = "rgba(255,255,255,0.18)";
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.arc(cx, cy, 154 + amp * 5, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();

        // Satélites brillantes en las órbitas (como en el video)
        const sats = [
          {{r: 186 + amp * 6, sp: 0.38, off: 0.4, sz: 4.2}},
          {{r: 186 + amp * 6, sp: 0.38, off: 3.55, sz: 3.2}},
          {{r: 154 + amp * 5, sp: -0.52, off: 1.7, sz: 4.8}},
          {{r: 154 + amp * 5, sp: -0.52, off: 4.9, sz: 2.8}},
        ];
        for (const sat of sats) {{
          const a = phase * sat.sp + sat.off;
          const sx = cx + Math.cos(a) * sat.r;
          const sy = cy + Math.sin(a) * sat.r;
          const sg = ctx.createRadialGradient(sx, sy, 0.5, sx, sy, sat.sz * 3.4);
          sg.addColorStop(0, "#FFFFFF");
          sg.addColorStop(0.35, "rgba(255,255,255,0.55)");
          sg.addColorStop(1, "rgba(255,255,255,0)");
          ctx.fillStyle = sg;
          ctx.beginPath();
          ctx.arc(sx, sy, sat.sz * 3.4, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = "#FFFFFF";
          ctx.beginPath();
          ctx.arc(sx, sy, sat.sz, 0, Math.PI * 2);
          ctx.fill();
        }}

        // Anillo ecualizador radial con picos luminosos reactivos a la voz
        const bars = 84;
        const eqBaseR = 96 + amp * 7;
        for (let i = 0; i < bars; i++) {{
          const ang = (i / bars) * Math.PI * 2 - Math.PI / 2;
          let binVal = 0.0;
          if (wired && analyser && playing && dataArr) {{
            const bIdx = Math.floor(((i % 42) / 42) * (dataArr.length * 0.75));
            binVal = dataArr[bIdx] / 255.0;
          }} else if (playing) {{
            binVal = 0.25 + 0.62 * Math.abs(Math.sin(phase * 3.8 + i * 0.38)) * (0.6 + 0.4 * Math.cos(i * 0.22 - phase * 2));
          }} else {{
            binVal = 0.06 + 0.05 * Math.sin(phase * 1.8 + i * 0.3);
          }}
          const spike = playing ? (6 + binVal * 46) : (3 + binVal * 5);
          const x1 = cx + Math.cos(ang) * (eqBaseR - 3);
          const y1 = cy + Math.sin(ang) * (eqBaseR - 3);
          const x2 = cx + Math.cos(ang) * (eqBaseR + spike);
          const y2 = cy + Math.sin(ang) * (eqBaseR + spike);

          const alpha = playing ? (0.35 + binVal * 0.65) : 0.28;
          ctx.strokeStyle = `rgba(255,255,255,${{alpha.toFixed(2)}})`;
          ctx.lineWidth = playing ? 2.1 : 1.4;
          ctx.lineCap = "round";
          ctx.beginPath();
          ctx.moveTo(x1, y1);
          ctx.lineTo(x2, y2);
          ctx.stroke();

          if (playing && binVal > 0.28) {{
            ctx.fillStyle = "#FFFFFF";
            ctx.beginPath();
            ctx.arc(x2, y2, 2.2, 0, Math.PI * 2);
            ctx.fill();
          }}
        }}

        // Esfera 3D giratoria de puntos Fibonacci en el centro
        const sphereR = 64 + amp * 6;
        const rotY = phase * 0.65;
        const rotX = Math.sin(phase * 0.35) * 0.32;
        const cosY = Math.cos(rotY), sinY = Math.sin(rotY);
        const cosX = Math.cos(rotX), sinX = Math.sin(rotX);

        for (const p of spherePts) {{
          // Rotación 3D
          const x1 = p.x * cosY - p.z * sinY;
          const z1 = p.x * sinY + p.z * cosY;
          const y2 = p.y * cosX - z1 * sinX;
          const z2 = p.y * sinX + z1 * cosX;

          const depth = (z2 + 1.2) / 2.2; // 0..1
          const px = cx + x1 * sphereR;
          const py = cy + y2 * sphereR;
          const dotSz = 1.0 + depth * 1.45;
          const op = (0.14 + depth * 0.78) * (playing ? 1.0 : 0.85);
          ctx.fillStyle = `rgba(248,250,252,${{op.toFixed(2)}})`;
          ctx.beginPath();
          ctx.arc(px, py, dotSz, 0, Math.PI * 2);
          ctx.fill();
        }}
      }}
      updateSubtitle();
      draw();
      if ({str(autoplay).lower()}) {{
        audio.play().catch(() => {{
          stEl.textContent = "TOCA PARA OÍR";
          dotEl.style.background = "#FBBF24";
          dotEl.style.boxShadow = "0 0 8px #FBBF24";
        }});
      }}
    }})();
    </script>
    """
    components.html(html_orb, height=312)


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_tts_audio(speech_text: str, v_gender: str, el_key: str) -> bytes:
    """Sintetiza audio TTS y lo cachea 1 hora para carga instantánea en saludos y respuestas."""
    if el_key:
        try:
            active_el_voice = ELEVENLABS_VOICE_MALE if v_gender == "Hombre" else ELEVENLABS_VOICE_FEMALE
            url = f"https://api.elevenlabs.io/v1/text-to-speech/{active_el_voice}"
            headers = {
                "xi-api-key": el_key.strip(),
                "Content-Type": "application/json",
                "Accept": "audio/mpeg",
            }
            payload = {
                "text": speech_text,
                "model_id": "eleven_multilingual_v2",
                "voice_settings": {
                    "stability": 0.36,
                    "similarity_boost": 0.84,
                    "style": 0.35,
                    "use_speaker_boost": True,
                },
            }
            resp = requests.post(url, json=payload, headers=headers, timeout=8)
            if resp.status_code == 200 and resp.content:
                return resp.content
        except Exception:
            pass

    try:
        import edge_tts
        from concurrent.futures import ThreadPoolExecutor

        async def _gen_edge_voice(voice_name: str) -> bytes:
            communicate = edge_tts.Communicate(speech_text, voice_name, rate="+5%", pitch="+0Hz")
            audio_chunks = bytearray()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_chunks.extend(chunk["data"])
            return bytes(audio_chunks)

        def _run_edge_sync() -> bytes:
            voice_pool = (
                ("es-VE-SebastianNeural", "es-CO-GonzaloNeural", "es-MX-JorgeNeural")
                if v_gender == "Hombre"
                else ("es-VE-PaolaNeural", "es-CO-SalomeNeural", "es-MX-DaliaNeural")
            )
            for v_name in voice_pool:
                try:
                    data = asyncio.run(_gen_edge_voice(v_name))
                    if data:
                        return data
                except Exception:
                    continue
            return b""

        try:
            asyncio.get_running_loop()
            with ThreadPoolExecutor(max_workers=1) as pool:
                audio_bytes = pool.submit(_run_edge_sync).result(timeout=8)
        except RuntimeError:
            audio_bytes = _run_edge_sync()

        if audio_bytes:
            return audio_bytes
    except Exception:
        pass

    try:
        from gtts import gTTS

        buf = io.BytesIO()
        tts = gTTS(text=speech_text, lang="es", slow=False)
        tts.write_to_fp(buf)
        buf.seek(0)
        return buf.read()
    except Exception:
        return b""


def speak_atlas(text: str, autoplay: bool = True, force: bool = False, show_orb: bool = True):
    """Genera audio natural y fluido en español (con caché instantáneo) y lo muestra con el orbe luminoso."""
    if autoplay and not force:
        if st.session_state.get("_audio_emitted_this_run", False):
            return
        st.session_state["_audio_emitted_this_run"] = True

    display_text = _clean_display_text(text)
    speech_text = _clean_speech_text(text)
    if not speech_text:
        return
    el_key = (st.session_state.get("elevenlabs_key") or _get_secret("ELEVENLABS_API_KEY") or "").strip()
    v_gender = st.session_state.get("voice_gender", "Mujer")
    audio_bytes = _cached_tts_audio(speech_text, v_gender, el_key)
    if audio_bytes:
        _render_voice_wave(audio_bytes, spoken_text=display_text, autoplay=autoplay, show_orb=show_orb)

_init_db()
st.session_state["_audio_emitted_this_run"] = False

if "user" not in st.session_state:
    st.session_state["user"] = None
if "market_tab" not in st.session_state:
    st.session_state["market_tab"] = "Spot"
if "active_view" not in st.session_state:
    st.session_state["active_view"] = "dashboard"
if "voice_auto" not in st.session_state:
    st.session_state["voice_auto"] = True
if "voice_gender" not in st.session_state:
    st.session_state["voice_gender"] = "Mujer"
if "otc_tf" not in st.session_state:
    st.session_state["otc_tf"] = "1min"
if "otc_focus" not in st.session_state:
    st.session_state["otc_focus"] = "Automático"
if "sf_focus" not in st.session_state:
    st.session_state["sf_focus"] = "Automático"
if "dock_open" not in st.session_state:
    st.session_state["dock_open"] = True
if "atlas_theme" not in st.session_state:
    st.session_state["atlas_theme"] = "glassy"
if "gemini_key" not in st.session_state:
    st.session_state["gemini_key"] = _get_secret("GEMINI_API_KEY")
if "web_knowledge" not in st.session_state:
    st.session_state["web_knowledge"] = True
PUBLIC_CHAT_PATH = DB_PATH.parent / "public_chat_history.json"


def _load_public_chat() -> list[dict[str, str]]:
    if is_supabase_configured():
        try:
            sb_rows = sb_select(
                "atlas_chat_history",
                {"session_key": "eq.public@atlas", "order": "id.desc", "limit": "40"},
            )
            if sb_rows:
                sb_rows.reverse()
                return [{"role": str(r["role"]), "content": str(r["content"])} for r in sb_rows if r.get("role") and r.get("content")]
        except Exception:
            pass
    try:
        if PUBLIC_CHAT_PATH.exists():
            data = json.loads(PUBLIC_CHAT_PATH.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [m for m in data if isinstance(m, dict) and "role" in m and "content" in m][-40:]
    except Exception:
        pass
    return []


def _save_public_chat(history: list[dict[str, str]]) -> None:
    if is_supabase_configured():
        try:
            if not history:
                sb_delete("atlas_chat_history", {"session_key": "eq.public@atlas"})
            elif len(history) >= 2:
                last_two = [
                    {"session_key": "public@atlas", "role": str(m["role"]), "content": str(m["content"])[:3500]}
                    for m in history[-2:]
                ]
                sb_insert("atlas_chat_history", last_two)
        except Exception:
            pass
    try:
        PUBLIC_CHAT_PATH.parent.mkdir(parents=True, exist_ok=True)
        PUBLIC_CHAT_PATH.write_text(json.dumps(history[-40:], ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


if "public_chat_history" not in st.session_state:
    st.session_state["public_chat_history"] = _load_public_chat()
if "_sid" not in st.session_state:
    st.session_state["_sid"] = f"s_{random.randint(10000000, 99999999)}"


auth_shell = st.empty()
if "landing_tab" not in st.session_state:
    st.session_state["landing_tab"] = "inicio"

# --- MANEJO DE CALLBACK OAUTH (Google / Facebook / X) ---
def _handle_oauth_callback():
    qp = st.query_params
    code = qp.get("code")
    state = qp.get("state")
    if not code or not state or st.session_state.get("user") is not None:
        return
    base_url = _get_secret("APP_BASE_URL")
    if not base_url:
        return
    try:
        if state == "google":
            cid = _get_secret("GOOGLE_CLIENT_ID")
            csec = _get_secret("GOOGLE_CLIENT_SECRET")
            if cid and csec:
                tok = requests.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "code": code,
                        "client_id": cid,
                        "client_secret": csec,
                        "redirect_uri": base_url,
                        "grant_type": "authorization_code",
                    },
                    timeout=15,
                ).json()
                if tok.get("access_token"):
                    info = requests.get(
                        "https://www.googleapis.com/oauth2/v2/userinfo",
                        headers={"Authorization": f"Bearer {tok['access_token']}"},
                        timeout=15,
                    ).json()
                    if info.get("email"):
                        st.session_state["user"] = upsert_oauth_user(info.get("name", ""), info["email"])
                        st.session_state["atlas_theme"] = st.session_state["user"].get("theme", "glassy")
                        st.session_state["voice_auto"] = st.session_state["user"].get("voice_auto", True)
                        st.query_params.clear()
                        st.rerun()
        elif state == "facebook":
            fid = _get_secret("FACEBOOK_APP_ID")
            fsec = _get_secret("FACEBOOK_APP_SECRET")
            if fid and fsec:
                tok = requests.get(
                    "https://graph.facebook.com/v19.0/oauth/access_token",
                    params={
                        "client_id": fid,
                        "redirect_uri": base_url,
                        "client_secret": fsec,
                        "code": code,
                    },
                    timeout=15,
                ).json()
                if tok.get("access_token"):
                    info = requests.get(
                        "https://graph.facebook.com/me",
                        params={"fields": "name,email", "access_token": tok["access_token"]},
                        timeout=15,
                    ).json()
                    email_fb = info.get("email") or f"{info.get('id', 'fb')}@facebook.atlas"
                    st.session_state["user"] = upsert_oauth_user(info.get("name", "Usuario Facebook"), email_fb)
                    st.session_state["atlas_theme"] = st.session_state["user"].get("theme", "glassy")
                    st.session_state["voice_auto"] = st.session_state["user"].get("voice_auto", True)
                    st.query_params.clear()
                    st.rerun()
        elif state == "x":
            xid = _get_secret("X_CLIENT_ID")
            xsec = _get_secret("X_CLIENT_SECRET")
            if xid and xsec:
                tok = requests.post(
                    "https://api.twitter.com/2/oauth2/token",
                    auth=(xid, xsec),
                    data={
                        "code": code,
                        "grant_type": "authorization_code",
                        "redirect_uri": base_url,
                        "code_verifier": "atlas_pkce_verifier",
                    },
                    timeout=15,
                ).json()
                if tok.get("access_token"):
                    info = requests.get(
                        "https://api.twitter.com/2/users/me",
                        headers={"Authorization": f"Bearer {tok['access_token']}"},
                        timeout=15,
                    ).json().get("data", {})
                    uname = info.get("username", "usuario_x")
                    st.session_state["user"] = upsert_oauth_user(info.get("name", uname), f"{uname}@x.atlas")
                    st.session_state["atlas_theme"] = st.session_state["user"].get("theme", "glassy")
                    st.session_state["voice_auto"] = st.session_state["user"].get("voice_auto", True)
                    st.query_params.clear()
                    st.rerun()
    except Exception:
        pass


def _show_auth_alert(msg: str, kind: str = "error"):
    if kind == "error":
        bg, brd, fg, ico = "#FEE2E2", "#DC2626", "#991B1B", "⚠️"
    elif kind == "success":
        bg, brd, fg, ico = "#DCFCE7", "#16A34A", "#166534", "✅"
    else:
        bg, brd, fg, ico = "#FEF3C7", "#D97706", "#92400E", "ℹ️"
    st.markdown(
        f'<div style="background:{bg} !important;border:1.5px solid {brd} !important;border-radius:12px;padding:0.75rem 1rem;margin:0.65rem 0;color:{fg} !important;font-weight:700;font-size:0.9rem;box-shadow:0 4px 12px rgba(0,0,0,0.06);">{ico} {msg}</div>',
        unsafe_allow_html=True,
    )


_handle_oauth_callback()

# --- PANTALLA 1: LANDING MODERNA + DOCK SUPERIOR + HABLA CON ATLAS + LOGIN ---
if st.session_state["user"] is None:
    with auth_shell.container():
        st.markdown(
            """
            <style>
            section[data-testid="stSidebar"] { display: none !important; }
            .stApp {
                background: radial-gradient(circle at 50% 18%, rgba(16, 232, 138, 0.14), transparent 46%),
                            radial-gradient(circle at 12% 78%, rgba(76, 29, 149, 0.34), transparent 46%),
                            radial-gradient(circle at 88% 76%, rgba(15, 118, 110, 0.22), transparent 44%),
                            #090A0F !important;
                color: #F9FAFB !important;
            }
            .stApp p, .stApp label, .stApp span, .stApp h1, .stApp h2, .stApp h3, .stApp div { color: #F9FAFB; }
            .block-container { padding-top: 1.0rem; padding-bottom: 3rem; max-width: 1100px !important; }
            [data-testid="stAppViewContainer"] {
                background: radial-gradient(circle at 20% 20%, rgba(16,232,138,0.10) 0%, transparent 45%),
                            radial-gradient(circle at 80% 10%, rgba(56,189,248,0.08) 0%, transparent 40%),
                            #0D0E14 !important;
            }
            .block-container { padding-top: 1.0rem; padding-bottom: 3rem; max-width: 1100px !important; }
            div[data-testid="stForm"] {
                background: rgba(18, 19, 28, 0.88) !important;
                border: 1px solid rgba(255, 255, 255, 0.12) !important;
                border-radius: 20px !important;
                padding: 1.4rem 1.45rem 1.3rem 1.45rem !important;
                box-shadow: 0 24px 60px rgba(0, 0, 0, 0.55) !important;
            }
            div[data-baseweb="input"] > div,
            div[data-baseweb="select"] > div {
                background: #12131C !important;
                border: 1px solid #2D3142 !important;
                border-radius: 12px !important;
                color: #F9FAFB !important;
            }
            div[data-baseweb="input"] input {
                color: #F9FAFB !important;
                -webkit-text-fill-color: #F9FAFB !important;
            }
            .stTabs [data-baseweb="tab-list"] {
                background: #171824 !important; border-radius: 12px !important;
                padding: 4px !important; gap: 4px !important; border: 1px solid #2A2C3E !important;
            }
            .stTabs [data-baseweb="tab"] {
                border-radius: 9px !important; color: #9CA3AF !important;
                font-weight: 700 !important; flex: 1 !important; justify-content: center !important;
            }
            .stTabs [aria-selected="true"] { background: #3F375C !important; color: #FFFFFF !important; }
            .stButton > button {
                background: rgba(24, 25, 36, 0.85) !important;
                border: 1px solid rgba(255, 255, 255, 0.14) !important;
                border-radius: 999px !important;
                color: #F9FAFB !important;
                font-weight: 700 !important;
            }
            .stButton > button[kind="primary"] {
                background: #D9FF00 !important; border-color: #10E88A !important;
                color: #062819 !important; font-weight: 800 !important;
            }
            .stButton > button[kind="primary"] * { color: #062819 !important; }
            .hero-badge {
                display:inline-flex;align-items:center;gap:8px;
                background:rgba(16,232,138,0.12);border:1px solid rgba(16,232,138,0.35);
                border-radius:999px;padding:0.28rem 0.9rem;font-size:0.78rem;font-weight:700;color:#10E88A !important;
            }
            .hero-title {
                font-size:3.1rem;font-weight:900;text-align:center;line-height:1.08;
                color:#FFFFFF !important;margin:0.85rem auto 0.65rem auto;max-width:760px;letter-spacing:-0.03em;
            }
            .hero-sub {
                font-size:1.02rem;color:#9CA3AF !important;text-align:center;
                max-width:620px;margin:0 auto 1.4rem auto;line-height:1.5;
            }
            .hero-prompt-shell {
                background: rgba(20, 22, 32, 0.92);
                border: 1px solid rgba(16, 232, 138, 0.35);
                border-radius: 22px;
                padding: 1.05rem 1.2rem;
                max-width: 780px;
                margin: 0 auto;
                box-shadow: 0 22px 60px rgba(0, 0, 0, 0.55);
            }
            .metrics-strip {
                display:grid;grid-template-columns:repeat(4,1fr);gap:0.9rem;
                max-width:920px;margin:2.0rem auto 0 auto;
            }
            .m-box {
                background:rgba(20,22,32,0.85);border:1px solid rgba(255,255,255,0.10);
                border-radius:16px;padding:1rem;text-align:center;
            }
            .m-num { font-size:1.55rem;font-weight:900;color:#10E88A !important; }
            .m-lbl { font-size:0.78rem;color:#9CA3AF !important;margin-top:0.2rem; }
            .val-pill-ok {
                display:inline-flex;align-items:center;justify-content:center;
                background:#10E88A;color:#062819 !important;border-radius:6px;
                width:22px;height:22px;font-size:0.78rem;font-weight:900;margin-top:28px;
            }
            .val-pill-bad {
                display:inline-flex;align-items:center;justify-content:center;
                background:#F43F5E;color:#FFFFFF !important;border-radius:6px;
                width:22px;height:22px;font-size:0.78rem;font-weight:900;margin-top:28px;
            }
            .social-grid { display:grid; grid-template-columns:repeat(3,1fr); gap:10px; margin-top:0.55rem; }
            .social-link-btn {
                display:flex; align-items:center; justify-content:center; gap:8px;
                background:#161823; border:1px solid #2E3247; border-radius:12px;
                padding:0.62rem 0.7rem; color:#F9FAFB !important; text-decoration:none !important;
                font-weight:700; font-size:0.86rem; transition:0.15s;
            }
            .social-link-btn:hover { background:#1F2233; border-color:#10E88A; }
            @keyframes floatShot { 0%, 100% { transform: translateY(0px); } 50% { transform: translateY(-6px); } }
            .shots-grid { display: grid; grid-template-columns: 1fr; gap: 1.8rem; margin-top: 1.4rem; }
            .shot-card {
                background: rgba(20, 22, 32, 0.94); border: 1px solid rgba(255, 255, 255, 0.14);
                border-radius: 22px; padding: 1.15rem; box-shadow: 0 14px 34px rgba(0, 0, 0, 0.45);
                animation: floatShot 4.6s ease-in-out infinite; transition: transform 0.25s ease, border-color 0.25s ease;
            }
            .shot-card:hover { transform: translateY(-4px) scale(1.01); border-color: #10E88A; }
            .shot-card img { width: 100%; border-radius: 12px; display: block; }
            .shot-title { font-size: 1.18rem; font-weight: 800; color: #F9FAFB !important; margin-top: 0.65rem; }
            .shot-desc { font-size: 0.92rem; color: #9CA3AF !important; margin-top: 0.2rem; line-height: 1.45; }
            .about-dark {
                background: rgba(20, 22, 32, 0.88); border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 16px; padding: 1.2rem 1.35rem; margin-top: 1.4rem;
            }
            @media (max-width: 768px) {
                .block-container { padding: 0.7rem 0.65rem 2.5rem 0.65rem !important; }
                .hero-title { font-size: 1.9rem !important; }
                .hero-sub { font-size: 0.88rem !important; }
                .metrics-strip { grid-template-columns: repeat(2, 1fr); }
                .brand-hero-pad { padding: 0.5rem 0.2rem !important; text-align: center; }
                .brand-hero-pad svg { margin: 0 auto 0.4rem auto !important; width: 250px !important; }
                .brand-hero-title { font-size: 1.5rem !important; }
            }
            </style>
            """,
            unsafe_allow_html=True,
        )

        # --- DOCK SUPERIOR MINIMALISTA INTEGRADO (ESTILO ELOQWNT DEL VIDEO) ---
        st.markdown(
            """
            <style>
            .st-key-top_nav_inicio button,
            .st-key-top_nav_reg button {
                background: transparent !important;
                border: none !important;
                box-shadow: none !important;
                color: #94A3B8 !important;
                font-weight: 500 !important;
                font-size: 0.9rem !important;
                padding: 0.35rem 0.5rem !important;
                transition: color 0.18s ease !important;
            }
            .st-key-top_nav_inicio button:hover,
            .st-key-top_nav_reg button:hover {
                background: transparent !important;
                color: #FFFFFF !important;
            }
            .st-key-top_nav_inicio button[kind="primary"] *,
            .st-key-top_nav_reg button[kind="primary"] * {
                color: #FFFFFF !important;
                font-weight: 700 !important;
            }
            .st-key-top_nav_login button {
                background: rgba(255, 255, 255, 0.06) !important;
                border: 1px solid rgba(255, 255, 255, 0.18) !important;
                border-radius: 999px !important;
                color: #FFFFFF !important;
                font-weight: 600 !important;
                font-size: 0.88rem !important;
                padding: 0.38rem 0.95rem !important;
                transition: all 0.2s ease !important;
            }
            .st-key-top_nav_login button:hover {
                background: rgba(255, 255, 255, 0.14) !important;
                border-color: #10E88A !important;
            }
            .st-key-top_nav_login button * {
                color: #FFFFFF !important;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
        st.markdown(
            """
            <style>
            .st-key-glassy_navbar {
                max-width: 920px !important;
                margin: 0.35rem auto 1.5rem auto !important;
                background: linear-gradient(180deg, rgba(255,255,255,0.09) 0%, rgba(15,16,22,0.72) 100%) !important;
                backdrop-filter: blur(22px) saturate(160%) !important;
                -webkit-backdrop-filter: blur(22px) saturate(160%) !important;
                border: 1px solid rgba(255, 255, 255, 0.16) !important;
                border-radius: 999px !important;
                padding: 0.38rem 0.7rem !important;
                box-shadow: inset 0 1px 0 rgba(255,255,255,0.22), 0 18px 46px rgba(0,0,0,0.82) !important;
            }
            .st-key-glassy_navbar .stButton > button {
                border-radius: 999px !important;
                min-height: 36px !important;
                height: 36px !important;
                font-size: 0.86rem !important;
                transition: all 0.2s ease !important;
            }
            .st-key-glassy_navbar .stButton > button[kind="primary"] {
                background: rgba(255, 255, 255, 0.14) !important;
                border: 1px solid rgba(255, 255, 255, 0.24) !important;
                color: #FFFFFF !important;
                box-shadow: inset 0 1px 0 rgba(255,255,255,0.20) !important;
            }
            .st-key-glassy_navbar .stButton > button[kind="secondary"] {
                background: transparent !important;
                border: 1px solid transparent !important;
                color: #94A3B8 !important;
            }
            .st-key-glassy_navbar .stButton > button[kind="secondary"]:hover {
                background: rgba(255, 255, 255, 0.06) !important;
                color: #FFFFFF !important;
            }
            .st-key-top_nav_login button {
                background: rgba(255, 255, 255, 0.08) !important;
                border: 1px solid rgba(255, 255, 255, 0.20) !important;
                color: #FFFFFF !important;
            }
            .st-key-top_nav_login button:hover {
                background: #D9FF00 !important;
                border-color: #D9FF00 !important;
                color: #050507 !important;
            }
            .st-key-top_nav_login button:hover * {
                color: #050507 !important;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
        cur_lt = st.session_state.get("landing_tab", "inicio")
        if cur_lt in {"habla", "capturas"}:
            cur_lt = "inicio"
            st.session_state["landing_tab"] = "inicio"
        with st.container(key="glassy_navbar"):
            nav_c = st.columns([1.45, 0.95, 1.15, 1.2, 1.25], vertical_alignment="center")
            with nav_c[0]:
                st.markdown(
                    '<div style="display:flex;align-items:center;gap:9px;padding-left:8px;">'
                    '<svg viewBox="0 0 120 120" width="26" height="26" xmlns="http://www.w3.org/2000/svg" style="border-radius:7px;"><rect x="0" y="0" width="120" height="120" rx="24" fill="#111216"/><polygon points="56,17 64,17 86,74 75,74" fill="#F4F1EA"/><path d="M 58 19 L 35 70 C 33 76 39 78 42 72 C 51 54 78 52 88 68 C 96 82 86 101 68 102 C 56 103 48 96 46 90" fill="none" stroke="#F4F1EA" stroke-width="2.4" stroke-linecap="round"/><circle cx="46" cy="90" r="3.4" fill="#F4F1EA"/></svg>'
                    '<span style="font-weight:800;font-size:0.98rem;letter-spacing:0.6px;color:#FFFFFF;">ATLAS</span></div>',
                    unsafe_allow_html=True,
                )
            with nav_c[1]:
                if st.button("Inicio", key="top_nav_inicio", use_container_width=True, type="primary" if cur_lt == "inicio" else "secondary"):
                    st.session_state["landing_tab"] = "inicio"
                    st.rerun()
            with nav_c[2]:
                if st.button("Crear Cuenta", key="top_nav_reg", use_container_width=True, type="primary" if cur_lt == "register" else "secondary"):
                    st.session_state["landing_tab"] = "register"
                    st.rerun()
            with nav_c[4]:
                if st.button("Iniciar Sesión →", key="top_nav_login", use_container_width=True, type="secondary"):
                    st.session_state["landing_tab"] = "login"
                    st.rerun()

        # --- VISTA 1: PORTADA EDITORIAL (ESTILO ELOQWNT DEL VIDEO) + CÁPSULA ATLAS ---
        if cur_lt == "inicio":
            st.markdown(
                """
                <style>
                [data-testid="stAppViewContainer"], .stApp, body {
                    background: #050507 !important;
                    background-color: #050507 !important;
                }
                .eq-eyebrow {
                    font-size: 0.72rem; font-weight: 700; letter-spacing: 2px; text-transform: uppercase;
                    color: #D9FF00; margin-bottom: 0.9rem;
                }
                .eq-hero-title {
                    font-size: clamp(2.5rem, 5.2vw, 4.25rem); font-weight: 800; line-height: 1.03;
                    letter-spacing: -2px; color: #FFFFFF; margin: 0 0 1.1rem 0;
                    text-shadow: 0 10px 40px rgba(16, 232, 138, 0.12);
                }
                .eq-hero-sub {
                    font-size: 1.05rem; color: #94A3B8; line-height: 1.6; max-width: 560px; margin-bottom: 1.5rem;
                }
                .eq-div {
                    height: 1px; background: linear-gradient(90deg, rgba(255,255,255,0.14), rgba(16,232,138,0.18), transparent);
                    margin: 2.8rem 0 2.3rem 0;
                }
                .eq-big-stmt {
                    font-size: clamp(2.0rem, 4.2vw, 3.3rem); font-weight: 800; line-height: 1.05;
                    letter-spacing: -1.4px; text-transform: uppercase; color: #FFFFFF; margin-bottom: 1.8rem;
                }
                .eq-big-stmt span { color: #D9FF00; }
                .eq-split { display: grid; grid-template-columns: 0.85fr 1.35fr; gap: 2.2rem; align-items: start; }
                .eq-bento { display: grid; grid-template-columns: repeat(3, 1fr); gap: 1rem; margin-top: 1.2rem; }
                .eq-bento-c {
                    background: #0B0C10; border: 1px solid rgba(255,255,255,0.08);
                    border-radius: 20px; padding: 1.45rem; min-height: 185px;
                    display: flex; flex-direction: column; justify-content: space-between;
                    transition: transform 0.22s ease, border-color 0.22s ease;
                }
                .eq-bento-c:hover { transform: translateY(-4px); border-color: rgba(217, 255, 0, 0.55); box-shadow: 0 18px 42px rgba(217, 255, 0, 0.06); }
                .eq-bento-c.tall {
                    grid-row: span 2;
                    background: linear-gradient(160deg, rgba(16,232,138,0.14) 0%, rgba(14,18,26,0.94) 68%);
                    border-color: rgba(16,232,138,0.32);
                }
                .eq-work-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 1rem; margin-top: 1.2rem; }
                .eq-work-c {
                    background: rgba(16, 20, 29, 0.88); border: 1px solid rgba(255,255,255,0.10);
                    border-radius: 20px; padding: 1.45rem; display: flex; justify-content: space-between; align-items: flex-end;
                }
                .eq-work-val { font-size: 2.0rem; font-weight: 800; color: #10E88A; line-height: 1; }
                .eq-two-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 1rem; margin-top: 1.2rem; }
                .eq-two-c {
                    background: rgba(16, 20, 29, 0.88); border: 1px solid rgba(255,255,255,0.10);
                    border-radius: 20px; padding: 1.55rem;
                }
                .eq-footer {
                    margin-top: 3.2rem; padding: 2.2rem 0 1rem 0; border-top: 1px solid rgba(255,255,255,0.10);
                    display: grid; grid-template-columns: 1.5fr 1fr 1fr 1fr; gap: 1.5rem;
                    font-size: 0.84rem; color: #94A3B8;
                }
                @keyframes agAuroraPulse {
                    0%, 100% { opacity: 0.68; transform: translateY(0px) scale(1); }
                    50% { opacity: 1.0; transform: translateY(-4px) scale(1.03); }
                }
                @keyframes agTextReveal {
                    0% { opacity: 0; filter: blur(8px); transform: translateY(6px); }
                    100% { opacity: 1; filter: blur(0px); transform: translateY(0px); }
                }
                @keyframes agCometFly {
                    0% { transform: translate(-20%, 15px) scale(0.8); opacity: 0; }
                    20% { opacity: 0.95; }
                    80% { opacity: 0.85; }
                    100% { transform: translate(115%, -18px) scale(1.1); opacity: 0; }
                }
                .ag-stage {
                    position: relative;
                    padding: 1.15rem 1.05rem 1.35rem 1.05rem;
                    border-radius: 26px;
                    background: radial-gradient(120% 85% at 35% 110%, rgba(37, 99, 235, 0.48) 0%, rgba(14, 165, 233, 0.16) 38%, rgba(5, 7, 13, 0.96) 76%);
                    overflow: hidden;
                    border: 1px solid rgba(56, 189, 248, 0.16);
                }
                .ag-stage::before {
                    content: "";
                    position: absolute;
                    left: -10%; right: -10%; bottom: -45px; height: 130px;
                    background: radial-gradient(ellipse at center, rgba(59, 130, 246, 0.62) 0%, rgba(37, 99, 235, 0.22) 48%, transparent 75%);
                    filter: blur(22px);
                    pointer-events: none;
                    animation: agAuroraPulse 4.6s ease-in-out infinite;
                }
                .ag-comet {
                    position: absolute;
                    top: 32%; left: 0; width: 120px; height: 2px;
                    background: linear-gradient(90deg, transparent, rgba(125, 211, 252, 0.95), #FFFFFF);
                    box-shadow: 0 0 14px rgba(56, 189, 248, 0.95), 0 0 28px rgba(59, 130, 246, 0.7);
                    border-radius: 999px;
                    pointer-events: none;
                    animation: agCometFly 4.2s cubic-bezier(0.22, 1, 0.36, 1) infinite;
                    z-index: 2;
                }
                .ag-greeting {
                    position: relative; z-index: 3;
                    display:flex;align-items:center;justify-content:center;gap:12px;
                    margin:0.15rem 0 1.05rem 0;
                    animation: agTextReveal 0.85s ease-out both;
                }
                .ag-greeting-mark {
                    width:28px;height:28px;display:inline-flex;align-items:center;justify-content:center;
                    filter: drop-shadow(0 0 12px rgba(56,189,248,0.65));
                }
                .ag-greeting-txt {
                    font-family: 'Georgia', 'Times New Roman', serif;
                    font-size:clamp(1.75rem, 2.7vw, 2.35rem);
                    font-weight:400;
                    letter-spacing:-0.02em;
                    color:#F8FAFC;
                    line-height:1.1;
                    text-shadow: 0 0 26px rgba(56, 189, 248, 0.28);
                }
                .ag-side-reply {
                    background:linear-gradient(160deg,rgba(13,17,28,0.95),rgba(7,9,15,0.97));
                    border:1px solid rgba(56,189,248,0.26);
                    border-radius:20px;padding:1rem 1.15rem;margin-top:0.55rem;
                    box-shadow:0 18px 46px rgba(0,0,0,0.55), 0 0 28px rgba(37,99,235,0.12);
                    color:#E2E8F0;font-size:0.90rem;line-height:1.55;
                    animation: agTextReveal 0.65s ease-out both;
                }
                .ag-side-reply-hdr {
                    display:flex;justify-content:space-between;align-items:center;
                    font-size:0.72rem;font-weight:700;letter-spacing:1.3px;
                    color:#38BDF8;text-transform:uppercase;margin-bottom:0.45rem;
                }
                .st-key-gemini_prompt_box {
                    position: relative; z-index: 3;
                    background: linear-gradient(180deg, rgba(16, 20, 30, 0.94) 0%, rgba(10, 12, 19, 0.96) 100%) !important;
                    backdrop-filter: blur(26px) !important;
                    -webkit-backdrop-filter: blur(26px) !important;
                    border: 1px solid rgba(96, 165, 250, 0.24) !important;
                    border-radius: 18px !important;
                    padding: 0.95rem 1.1rem 0.72rem 1.1rem !important;
                    width: 100% !important;
                    margin: 0 !important;
                    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.72), 0 0 38px rgba(37, 99, 235, 0.22) !important;
                    transition: border-color 0.25s ease, box-shadow 0.25s ease !important;
                }
                .st-key-gemini_prompt_box:focus-within {
                    border-color: rgba(96, 165, 250, 0.72) !important;
                    box-shadow: 0 26px 70px rgba(0, 0, 0, 0.78), 0 0 0 1px rgba(56, 189, 248, 0.35), 0 0 46px rgba(37, 99, 235, 0.36) !important;
                }
                .st-key-gemini_prompt_box [data-baseweb="input"],
                .st-key-gemini_prompt_box [data-baseweb="input"] > div,
                .st-key-gemini_prompt_box [data-baseweb="base-input"],
                .st-key-gemini_prompt_box [data-testid="stTextInput"] > div,
                .st-key-gemini_prompt_box [data-testid="stTextInput"] > div > div {
                    background: transparent !important;
                    background-color: transparent !important;
                    border: none !important;
                    box-shadow: none !important;
                    outline: none !important;
                    padding-left: 0 !important;
                }
                .st-key-gemini_prompt_box input {
                    color: #F8FAFC !important;
                    font-size: 1.08rem !important;
                    font-weight: 400 !important;
                    padding: 0.42rem 0.15rem 0.85rem 0.15rem !important;
                    border: none !important;
                    box-shadow: none !important;
                }
                .st-key-gemini_prompt_box input::placeholder {
                    color: #CBD5E1 !important;
                    opacity: 0.92 !important;
                }
                .st-key-gemini_prompt_box [data-testid="stPopover"] > button {
                    background: transparent !important;
                    border: none !important;
                    border-radius: 10px !important;
                    color: #CBD5E1 !important;
                    min-height: 34px !important;
                    height: 34px !important;
                    padding: 0 0.45rem !important;
                    white-space: nowrap !important;
                    font-size: 0.92rem !important;
                    font-weight: 500 !important;
                    box-shadow: none !important;
                }
                .st-key-gemini_prompt_box [data-testid="stPopover"] > button:hover {
                    background: rgba(255, 255, 255, 0.08) !important;
                    color: #FFFFFF !important;
                }
                .st-key-ag_plus_pop [data-testid="stPopover"] > button {
                    font-size: 1.35rem !important;
                    font-weight: 400 !important;
                    color: #CBD5E1 !important;
                    padding: 0 0.35rem !important;
                }
                .st-key-ag_plus_pop [data-testid="stPopover"] > button svg {
                    display: none !important;
                }
                .st-key-hero_send_btn button,
                .st-key-hero_send_btn button[kind="primary"] {
                    background: linear-gradient(135deg, #3B82F6 0%, #2563EB 100%) !important;
                    background-color: #2563EB !important;
                    border: 1px solid rgba(147, 197, 253, 0.45) !important;
                    border-radius: 11px !important;
                    color: #FFFFFF !important;
                    min-height: 38px !important;
                    height: 38px !important;
                    width: 42px !important;
                    font-weight: 900 !important;
                    font-size: 1.15rem !important;
                    box-shadow: 0 0 22px rgba(59, 130, 246, 0.55) !important;
                    transition: transform 0.15s ease, filter 0.15s ease !important;
                }
                .st-key-hero_send_btn button *,
                .st-key-hero_send_btn button[kind="primary"] * {
                    color: #FFFFFF !important;
                }
                .st-key-hero_send_btn button:hover,
                .st-key-hero_send_btn button[kind="primary"]:hover {
                    background: linear-gradient(135deg, #60A5FA 0%, #3B82F6 100%) !important;
                    filter: brightness(1.08) !important;
                    transform: scale(1.04) !important;
                }
                .st-key-ag_pills_row .stButton > button {
                    background: rgba(16, 20, 30, 0.85) !important;
                    border: 1px solid rgba(255, 255, 255, 0.10) !important;
                    border-radius: 999px !important;
                    color: #CBD5E1 !important;
                    font-size: 0.79rem !important;
                    font-weight: 600 !important;
                    min-height: 34px !important;
                    height: 34px !important;
                    padding: 0 0.75rem !important;
                }
                .st-key-ag_pills_row .stButton > button:hover {
                    border-color: rgba(56, 189, 248, 0.50) !important;
                    color: #FFFFFF !important;
                    background: rgba(30, 41, 59, 0.90) !important;
                }

                .st-key-gemini_prompt_box [data-testid="stCheckbox"] label p {
                    color: #E2E8F0 !important;
                    font-size: 0.80rem !important;
                    font-weight: 600 !important;
                    white-space: nowrap !important;
                }
                .prompt-chip {
                    display:inline-flex;align-items:center;gap:6px;
                    background:rgba(255,255,255,0.06);border:1px solid rgba(255,255,255,0.10);
                    border-radius:999px;padding:0.30rem 0.78rem;font-size:0.78rem;font-weight:600;color:#CBD5E1 !important;margin-top:3px;
                }
                @media (max-width: 768px) {
                    .eq-split, .eq-bento, .eq-work-grid, .eq-two-grid, .eq-footer { grid-template-columns: 1fr; }
                    .eq-bento-c.tall { grid-row: span 1; }
                }
                </style>
                """,
                unsafe_allow_html=True,
            )

            if st.session_state.pop("_clear_hero_q", False):
                st.session_state["hero_atlas_q"] = ""

            def _queue_hero_submit():
                txt_q = (st.session_state.get("hero_atlas_q") or "").strip()
                if txt_q:
                    st.session_state["_pending_hero_q"] = txt_q
                    st.session_state["_clear_hero_q"] = True

            hr_now = datetime.now().hour
            greet_lbl = "Buenos días" if hr_now < 12 else ("Buenas tardes" if hr_now < 19 else "Buenas noches")

            # SEO semántico + Google Analytics / WhatsApp opcionales desde secrets
            _ga_id = (_get_secret("GA_MEASUREMENT_ID") or "").strip()
            if _ga_id and _ga_id.startswith("G-"):
                components.html(
                    f"""<script async src="https://www.googletagmanager.com/gtag/js?id={_ga_id}"></script>
                    <script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}
                    gtag('js',new Date());gtag('config','{_ga_id}');</script>""",
                    height=0,
                )
            _wa_num = re.sub(r"\D", "", _get_secret("WHATSAPP_NUMBER") or "")
            if _wa_num:
                st.markdown(
                    f'<a href="https://wa.me/{_wa_num}?text=Hola%2C%20vengo%20de%20ATLAS%20Trading" target="_blank" '
                    f'style="position:fixed;bottom:22px;right:22px;z-index:9999;background:#22C55E;color:#FFFFFF;'
                    f'padding:0.68rem 1.05rem;border-radius:999px;font-weight:800;font-size:0.86rem;'
                    f'text-decoration:none;box-shadow:0 10px 28px rgba(34,197,94,0.42);">💬 WhatsApp</a>',
                    unsafe_allow_html=True,
                )

            # 1. "Buenas noches," centrado arriba en la web de afuera + H1 SEO
            st.markdown(
                f"""
                <div class="ag-greeting" style="margin:0.25rem 0 0.7rem 0;">
                  <span class="ag-greeting-mark">
                    <svg width="30" height="30" viewBox="0 0 24 24" fill="none">
                      <defs>
                        <linearGradient id="agLg" x1="0%" y1="100%" x2="100%" y2="0%">
                          <stop offset="0%" stop-color="#3B82F6"/>
                          <stop offset="45%" stop-color="#38BDF8"/>
                          <stop offset="75%" stop-color="#F59E0B"/>
                          <stop offset="100%" stop-color="#EF4444"/>
                        </linearGradient>
                      </defs>
                      <path d="M4 19C7.5 19 9.5 5 12 5C14.5 5 16.5 19 20 19" stroke="url(#agLg)" stroke-width="3.2" stroke-linecap="round"/>
                    </svg>
                  </span>
                  <h1 style="position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden;">ATLAS Trading — Inteligencia Artificial para Spot, Futuros y OTC | Rojas Corporation</h1><span class="ag-greeting-txt">{greet_lbl},</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # Procesar pregunta pendiente antes de renderizar la esfera única y la respuesta
            pending_hero_q = st.session_state.pop("_pending_hero_q", None)
            pending_has_file = st.session_state.pop("_pending_hero_has_file", False)
            hero_file_pending = st.session_state.get("hero_atlas_file")
            if pending_hero_q is not None and (pending_hero_q or (pending_has_file and hero_file_pending is not None)):
                st.session_state["_atlas_greeted"] = True
                with st.spinner("ATLAS está pensando e investigando en libros del mundo y la web..."):
                    ans_h, srcs_h = ask_atlas_mind(
                        question=pending_hero_q,
                        user_name="amigo",
                        uploaded_file=hero_file_pending,
                        use_web_knowledge=st.session_state.get("web_knowledge", True),
                        gemini_key=st.session_state.get("gemini_key") or _get_secret("GEMINI_API_KEY"),
                        perplexity_key=st.session_state.get("perplexity_key") or _get_secret("PERPLEXITY_API_KEY"),
                        chat_history=st.session_state["public_chat_history"],
                        ai_mode=st.session_state.get("atlas_ai_mode", "ATLAS 4 Neon"),
                    )
                full_h = ans_h + ("\n\n**Fuentes consultadas:** " + " · ".join(srcs_h) if srcs_h else "")
                u_lbl = pending_hero_q or hero_file_pending.name
                add_memory("public@atlas", "Conversación ATLAS", u_lbl[:120], ans_h[:500], outcome="Aprendido", is_global=True)
                st.session_state["public_chat_history"].append({"role": "user", "content": u_lbl})
                st.session_state["public_chat_history"].append({"role": "assistant", "content": full_h})
                _save_public_chat(st.session_state["public_chat_history"])
                st.session_state["_hero_speak_now"] = ans_h
                st.session_state["_hero_last_spoken_txt"] = ans_h

            speak_now_txt = st.session_state.pop("_hero_speak_now", None)
            announced_vg = st.session_state.pop("_announce_voice_change", None)
            greet_audio_txt = None
            if speak_now_txt:
                greet_audio_txt = speak_now_txt
            elif announced_vg:
                greet_audio_txt = (
                    "Voz de hombre activada. ATLAS aquí, listo para ayudarte."
                    if announced_vg == "Hombre"
                    else "Voz de mujer activada. ATLAS aquí, lista para ayudarte."
                )
            elif not st.session_state.get("_atlas_greeted", False):
                st.session_state["_atlas_greeted"] = True
                greet_audio_txt = "Bienvenido, soy ATLAS, ¿en qué te puedo ayudar?"

            # 2. Izquierda/Centro: ÚNICA esfera real con animación de voz (arriba de la barra) + Barra Antigravity
            #    Derecha: SOLO el texto que dice ATLAS ("ATLAS DICE")
            hero_l, hero_r = st.columns([1.22, 0.98], gap="large", vertical_alignment="top")

            with hero_l:
                if greet_audio_txt and st.session_state.get("voice_auto", True):
                    speak_atlas(greet_audio_txt, autoplay=True, force=True, show_orb=True)
                else:
                    # Esfera única en reposo idéntica (con mismo estilo Obsidian y clic para hablar/escuchar)
                    replay_txt = st.session_state.get("_hero_last_spoken_txt") or "Bienvenido, soy ATLAS, ¿en qué te puedo ayudar?"
                    components.html(
                        f"""
                        <div style="display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;background:radial-gradient(circle at 50% 44%, rgba(30,41,59,0.42) 0%, #050608 65%, #020305 100%);border:1px solid rgba(255,255,255,0.09);border-radius:22px;padding:10px 16px 12px 16px;box-shadow:0 18px 48px rgba(0,0,0,0.72);font-family:Inter,-apple-system,sans-serif;">
                          <canvas id="hero_idle_orb" width="460" height="460" style="width:210px;height:210px;display:block;"></canvas>
                          <div style="font-size:13px;color:#94A3B8;text-align:center;">ATLAS en espera · escribe abajo para conversar</div>
                        </div>
                        <script>
                        (function(){{
                          const cv=document.getElementById("hero_idle_orb"), ctx=cv.getContext("2d");
                          const N=190, pts=[], ga=Math.PI*(3-Math.sqrt(5));
                          for(let i=0;i<N;i++){{const y=1-(i/(N-1))*2,r=Math.sqrt(Math.max(0,1-y*y)),th=ga*i;pts.push({{x:Math.cos(th)*r,y:y,z:Math.sin(th)*r}});}}
                          const stars=Array.from({{length:55}},()=>({{x:Math.random()*460,y:Math.random()*460,r:0.6+Math.random()*1.1,o:0.12+Math.random()*0.35,tw:Math.random()*6.28}}));
                          let ph=0;
                          function loop(){{
                            requestAnimationFrame(loop);
                            const w=cv.width,h=cv.height,cx=w/2,cy=h/2;
                            ctx.clearRect(0,0,w,h); ph+=0.012;
                            for(const s of stars){{const tw=0.65+0.35*Math.sin(ph*1.4+s.tw);ctx.fillStyle=`rgba(226,232,240,${{(s.o*tw).toFixed(2)}})`;ctx.beginPath();ctx.arc(s.x,s.y,s.r,0,Math.PI*2);ctx.fill();}}
                            const g=ctx.createRadialGradient(cx,cy,12,cx,cy,180);g.addColorStop(0,"rgba(255,255,255,0.08)");g.addColorStop(1,"rgba(5,6,8,0)");ctx.fillStyle=g;ctx.beginPath();ctx.arc(cx,cy,185,0,Math.PI*2);ctx.fill();
                            ctx.strokeStyle="rgba(255,255,255,0.10)";ctx.lineWidth=1;ctx.beginPath();ctx.arc(cx,cy,186,0,Math.PI*2);ctx.stroke();
                            ctx.save();ctx.setLineDash([2,8]);ctx.strokeStyle="rgba(255,255,255,0.18)";ctx.lineWidth=1.2;ctx.beginPath();ctx.arc(cx,cy,154,0,Math.PI*2);ctx.stroke();ctx.restore();
                            const sats=[{{r:186,sp:0.38,off:0.4,sz:4.2}},{{r:186,sp:0.38,off:3.55,sz:3.2}},{{r:154,sp:-0.52,off:1.7,sz:4.8}},{{r:154,sp:-0.52,off:4.9,sz:2.8}}];
                            for(const sat of sats){{const a=ph*sat.sp+sat.off,sx=cx+Math.cos(a)*sat.r,sy=cy+Math.sin(a)*sat.r;ctx.fillStyle="#FFFFFF";ctx.beginPath();ctx.arc(sx,sy,sat.sz,0,Math.PI*2);ctx.fill();}}
                            const bars=84,eqR=102;
                            for(let i=0;i<bars;i++){{const ang=(i/bars)*Math.PI*2-Math.PI/2,bv=0.14+0.18*Math.abs(Math.sin(ph*2+i*0.35)),spk=4+bv*14;ctx.strokeStyle="rgba(255,255,255,0.35)";ctx.lineWidth=1.6;ctx.beginPath();ctx.moveTo(cx+Math.cos(ang)*eqR,cy+Math.sin(ang)*eqR);ctx.lineTo(cx+Math.cos(ang)*(eqR+spk),cy+Math.sin(ang)*(eqR+spk));ctx.stroke();}}
                            const sr=70,ry=ph*0.7,rx=Math.sin(ph*0.4)*0.3,cy2=Math.cos(ry),sy2=Math.sin(ry),cx2=Math.cos(rx),sx2=Math.sin(rx);
                            for(const p of pts){{const x1=p.x*cy2-p.z*sy2,z1=p.x*sy2+p.z*cy2,y2=p.y*cx2-z1*sx2,z2=p.y*sx2+z1*cx2,d=(z2+1.2)/2.2;ctx.fillStyle=`rgba(248,250,252,${{(0.16+d*0.8).toFixed(2)}})`;ctx.beginPath();ctx.arc(cx+x1*sr,cy+y2*sr,1+d*1.4,0,Math.PI*2);ctx.fill();}}
                          }}
                          loop();
                        }})();
                        </script>
                        """,
                        height=268,
                    )

                st.markdown('<div class="ag-stage" style="padding-top:0.95rem;"><div class="ag-comet"></div>', unsafe_allow_html=True)

                with st.container(key="gemini_prompt_box"):
                    hero_q = st.text_input(
                        "Pregúntale a ATLAS",
                        placeholder="¿Por qué ATLAS es tan preciso? Pregúntale lo que sea...",
                        key="hero_atlas_q",
                        label_visibility="collapsed",
                        on_change=_queue_hero_submit,
                    )
                    b1, b_sp, b_mod, b5 = st.columns([0.10, 0.44, 0.34, 0.12], vertical_alignment="center")
                    with b1:
                        with st.container(key="ag_plus_pop"):
                            with st.popover("+", help="Adjuntar archivo y opciones de voz"):
                                hero_file = st.file_uploader(
                                    "Adjuntar imagen o archivo",
                                    type=["png", "jpg", "jpeg", "webp", "pdf", "txt", "csv", "py", "json", "md"],
                                    key="hero_atlas_file",
                                )
                                prev_vg = st.session_state.get("voice_gender", "Mujer")
                                is_male_sw = st.toggle(
                                    "👨 Voz Hombre" if prev_vg == "Hombre" else "👩 Voz Mujer",
                                    value=(prev_vg == "Hombre"),
                                    key="hero_vox_switch",
                                )
                                new_vg = "Hombre" if is_male_sw else "Mujer"
                                if new_vg != prev_vg:
                                    st.session_state["voice_gender"] = new_vg
                                    st.session_state["_announce_voice_change"] = new_vg
                                    st.rerun()
                                vc1, vc2 = st.columns(2)
                                with vc1:
                                    if st.button("🎙️ Voz ON" if st.session_state.get("voice_auto", True) else "🔇 Voz OFF", key="hero_mic_btn", use_container_width=True):
                                        st.session_state["voice_auto"] = not st.session_state.get("voice_auto", True)
                                        st.rerun()
                                with vc2:
                                    if st.button("🧹 Limpiar", key="hero_clr_btn", use_container_width=True):
                                        st.session_state["public_chat_history"] = []
                                        _save_public_chat([])
                                        st.rerun()
                    with b_sp:
                        if hero_file is not None:
                            st.markdown(
                                f'<span class="prompt-chip">📎 {hero_file.name[:18]}</span>',
                                unsafe_allow_html=True,
                            )
                    with b_mod:
                        cur_mode = st.session_state.get("atlas_ai_mode", "ATLAS 4 Neon")
                        with st.popover(cur_mode, use_container_width=True):
                            for m_opt, m_desc in [
                                ("ATLAS 4 Carbon", "Máxima potencia cuantitativa"),
                                ("ATLAS 4 Neon", "Rápido para agentes y mercado"),
                                ("ATLAS 4 Hydrogen", "Equilibrado para libros y web"),
                                ("ATLAS 3.8 Flash", "Respuestas instantáneas"),
                            ]:
                                if st.button(f"{'✓ ' if cur_mode == m_opt else ''}{m_opt} · {m_desc}", key=f"mode_sel_{m_opt}", use_container_width=True):
                                    st.session_state["atlas_ai_mode"] = m_opt
                                    st.rerun()
                    with b5:
                        hero_send = st.button("↑", key="hero_send_btn", type="primary", use_container_width=True)

                if hero_send and (hero_q.strip() or hero_file is not None):
                    st.session_state["_pending_hero_q"] = hero_q.strip()
                    st.session_state["_pending_hero_has_file"] = hero_file is not None
                    st.session_state["_clear_hero_q"] = True
                    st.rerun()

                with st.container(key="ag_pills_row"):
                    p1, p2, p3, p4, p5 = st.columns(5, gap="small")
                    with p1:
                        if st.button("</>", key="ag_p_code", help="Scripts Pine & Lua", use_container_width=True):
                            st.session_state["_pending_hero_q"] = "Muéstrame la lógica del script Smart Money Barrida de Liquidez para IQ Option"
                            st.rerun()
                    with p2:
                        if st.button("✦ Spot", key="ag_p_spot", use_container_width=True):
                            st.session_state["_pending_hero_q"] = "Analiza Bitcoin y el mercado cripto hoy con zonas clave y gestión de riesgo"
                            st.rerun()
                    with p3:
                        if st.button("✦ OTC", key="ag_p_otc", use_container_width=True):
                            st.session_state["_pending_hero_q"] = "Explícame cómo detectar una barrida de liquidez en OTC para entrar a 1 o 2 minutos"
                            st.rerun()
                    with p4:
                        if st.button("✎ Plan", key="ag_p_write", use_container_width=True):
                            st.session_state["_pending_hero_q"] = "Dame un plan profesional de gestión de riesgo para operar con interés compuesto"
                            st.rerun()
                    with p5:
                        if st.button("🌐 Web", key="ag_p_web", use_container_width=True):
                            st.session_state["_pending_hero_q"] = "Busca en libros y fuentes reales qué es el efecto Doppler y cómo se calcula"
                            st.rerun()

                st.markdown("</div>", unsafe_allow_html=True)

            with hero_r:
                last_assistant = next(
                    (m["content"] for m in reversed(st.session_state.get("public_chat_history", [])) if m["role"] == "assistant"),
                    "Bienvenido, soy ATLAS, ¿en qué te puedo ayudar?",
                )
                st.markdown(
                    f"""
                    <div class="ag-side-reply">
                      <div class="ag-side-reply-hdr">
                        <span>🌐 ATLAS DICE · {st.session_state.get("atlas_ai_mode", "ATLAS 4 Neon").upper()}</span>
                        <span>{'👨 Voz Hombre' if st.session_state.get('voice_gender') == 'Hombre' else '👩 Voz Mujer'}</span>
                      </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                st.markdown(last_assistant)

                if len(st.session_state.get("public_chat_history", [])) > 2:
                    with st.expander(f"💬 Historial ({len(st.session_state['public_chat_history'])//2})", expanded=False):
                        for msg_h in st.session_state["public_chat_history"][-8:]:
                            with st.chat_message(msg_h["role"], avatar="🌐" if msg_h["role"] == "assistant" else "👤"):
                                st.markdown(msg_h["content"])

            st.markdown(
                """
                <div class="eq-div"></div>
                <div class="eq-eyebrow" style="color:#D9FF00;">UN DASHBOARD · TRES ESTILOS VISUALES · HALFTONE · OUTLINE · SOLID</div>
                <div class="eq-big-stmt">TELEMETRÍA EN VIVO.<br><span>PRECISIÓN CUANTITATIVA.</span></div>
                """,
                unsafe_allow_html=True,
            )

            components.html(
                """
                <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:14px;font-family:Inter,-apple-system,sans-serif;color:#FFF;background:#050507;">
                  <!-- Card 1: Overview 340 / 1,540+ -->
                  <div style="background:#0B0C10;border:1px solid rgba(255,255,255,0.09);border-radius:18px;padding:18px;display:flex;flex-direction:column;justify-content:space-between;">
                    <div style="display:flex;justify-content:space-between;align-items:center;">
                      <span style="font-size:11px;font-weight:700;letter-spacing:1.4px;color:#94A3B8;">OVERVIEW · MERCADOS</span>
                      <span style="font-size:10px;font-weight:700;padding:3px 8px;border-radius:999px;background:rgba(217,255,0,0.14);color:#D9FF00;">SOLID</span>
                    </div>
                    <div style="margin:10px 0 4px 0;">
                      <span style="font-size:34px;font-weight:900;letter-spacing:-1px;">1,540+</span>
                      <span style="font-size:12px;color:#D9FF00;font-weight:700;margin-left:6px;">+18.4%</span>
                    </div>
                    <canvas id="v2_c1" width="320" height="110" style="width:100%;height:96px;display:block;"></canvas>
                    <div style="display:flex;justify-content:space-between;font-size:10px;color:#64748B;margin-top:6px;letter-spacing:1px;">
                      <span>SPOT</span><span>FUTURES</span><span>OTC</span>
                    </div>
                  </div>

                  <!-- Card 2: Halftone Dot Matrix -->
                  <div style="background:#0B0C10;border:1px solid rgba(255,255,255,0.09);border-radius:18px;padding:18px;display:flex;flex-direction:column;justify-content:space-between;">
                    <div style="display:flex;justify-content:space-between;align-items:center;">
                      <span style="font-size:11px;font-weight:700;letter-spacing:1.4px;color:#94A3B8;">VOLUMEN · CONFLUENCIA</span>
                      <span style="font-size:10px;font-weight:700;padding:3px 8px;border-radius:999px;border:1px solid rgba(255,255,255,0.18);color:#FFF;">HALFTONE</span>
                    </div>
                    <div style="margin:10px 0 4px 0;">
                      <span style="font-size:34px;font-weight:900;letter-spacing:-1px;">74.2%</span>
                      <span style="font-size:12px;color:#94A3B8;font-weight:600;margin-left:6px;">WIN RATE</span>
                    </div>
                    <canvas id="v2_c2" width="320" height="110" style="width:100%;height:96px;display:block;"></canvas>
                    <div style="display:flex;justify-content:space-between;font-size:10px;color:#64748B;margin-top:6px;letter-spacing:1px;">
                      <span>EMA 20/50</span><span>ADX 14</span><span>SMC</span>
                    </div>
                  </div>

                  <!-- Card 3: Outline Dual Curve -->
                  <div style="background:#0B0C10;border:1px solid rgba(217,255,0,0.28);border-radius:18px;padding:18px;display:flex;flex-direction:column;justify-content:space-between;">
                    <div style="display:flex;justify-content:space-between;align-items:center;">
                      <span style="font-size:11px;font-weight:700;letter-spacing:1.4px;color:#94A3B8;">RIESGO · BENEFICIO</span>
                      <span style="font-size:10px;font-weight:700;padding:3px 8px;border-radius:999px;border:1px solid #D9FF00;color:#D9FF00;">OUTLINE</span>
                    </div>
                    <div style="margin:10px 0 4px 0;">
                      <span style="font-size:34px;font-weight:900;letter-spacing:-1px;color:#D9FF00;">1:1.85</span>
                      <span style="font-size:12px;color:#94A3B8;font-weight:600;margin-left:6px;">MÍNIMO</span>
                    </div>
                    <canvas id="v2_c3" width="320" height="110" style="width:100%;height:96px;display:block;"></canvas>
                    <div style="display:flex;justify-content:space-between;font-size:10px;color:#64748B;margin-top:6px;letter-spacing:1px;">
                      <span>BINANCE</span><span>FOREX</span><span>USD</span>
                    </div>
                  </div>
                </div>
                <script>
                (function(){
                  // Chart 1: Solid Area + Neon Lime line
                  const c1=document.getElementById("v2_c1").getContext("2d");
                  const pts1=[78,66,70,52,58,40,46,28,34,18,22,12];
                  c1.beginPath(); c1.moveTo(0,110);
                  pts1.forEach((y,i)=>c1.lineTo(i*(320/(pts1.length-1)), y));
                  c1.lineTo(320,110); c1.closePath();
                  const g1=c1.createLinearGradient(0,0,0,110);
                  g1.addColorStop(0,"rgba(217,255,0,0.32)"); g1.addColorStop(1,"rgba(217,255,0,0.0)");
                  c1.fillStyle=g1; c1.fill();
                  c1.beginPath();
                  pts1.forEach((y,i)=> i===0 ? c1.moveTo(0,y) : c1.lineTo(i*(320/(pts1.length-1)), y));
                  c1.strokeStyle="#D9FF00"; c1.lineWidth=2.5; c1.stroke();

                  // Chart 2: Halftone Dot-Matrix Bars (exact Video 2 signature)
                  const c2=document.getElementById("v2_c2").getContext("2d");
                  const cols=16, rows=7, vals=[3,5,4,6,3,7,5,4,6,7,5,6,4,7,6,5];
                  for(let x=0;x<cols;x++){
                    for(let y=0;y<rows;y++){
                      const active = (rows-1-y) < vals[x];
                      c2.fillStyle = !active ? "rgba(255,255,255,0.06)" : (x===9||x===13 ? "#D9FF00" : "#E2E8F0");
                      c2.beginPath();
                      c2.arc(10 + x*20, 12 + y*14, active ? 3.2 : 2.0, 0, Math.PI*2);
                      c2.fill();
                    }
                  }

                  // Chart 3: Outline Dual Curves
                  const c3=document.getElementById("v2_c3").getContext("2d");
                  const a=[82,74,78,60,64,46,50,36,40,26,30,16];
                  const b=[90,88,80,76,72,68,62,56,54,48,46,40];
                  c3.beginPath(); b.forEach((y,i)=>i===0?c3.moveTo(0,y):c3.lineTo(i*29,y));
                  c3.strokeStyle="rgba(255,255,255,0.28)"; c3.setLineDash([4,4]); c3.lineWidth=1.8; c3.stroke();
                  c3.setLineDash([]);
                  c3.beginPath(); a.forEach((y,i)=>i===0?c3.moveTo(0,y):c3.lineTo(i*29,y));
                  c3.strokeStyle="#D9FF00"; c3.lineWidth=2.4; c3.stroke();
                })();
                </script>
                """,
                height=245,
            )

            st.markdown(
                '<div class="eq-div"></div><div class="eq-eyebrow" style="color:#D9FF00;">ASÍ LUCE ATLAS POR DENTRO</div>',
                unsafe_allow_html=True,
            )
            img_r1 = st.columns(2, gap="medium")
            with img_r1[0]:
                if Path("assets/real_spot.jpg").exists():
                    st.image("assets/real_spot.jpg", caption="01 · SPOT & CRIPTO EN VIVO", use_container_width=True)
            with img_r1[1]:
                if Path("assets/real_futuros.jpg").exists():
                    st.image("assets/real_futuros.jpg", caption="02 · FUTUROS BINANCE & CME", use_container_width=True)
            img_r2 = st.columns(2, gap="medium")
            with img_r2[0]:
                if Path("assets/real_otc.jpg").exists():
                    st.image("assets/real_otc.jpg", caption="03 · ESCÁNER VISUAL OTC", use_container_width=True)
            with img_r2[1]:
                if Path("assets/preview_dashboard.jpg").exists():
                    st.image("assets/preview_dashboard.jpg", caption="04 · PANEL CUANTITATIVO ATLAS", use_container_width=True)

            st.markdown(
                """
                <div class="eq-footer">
                  <div>
                    <div style="font-weight:900;font-size:1.15rem;color:#FFF;margin-bottom:6px;">ATLAS</div>
                    <div>Plataforma de inteligencia cuantitativa desarrollada por Rojas Corporation.</div>
                  </div>
                  <div><b style="color:#FFF;">PLATAFORMA</b><br><br>Spot &amp; Cripto<br>Futuros CME<br>Escáner OTC</div>
                  <div><b style="color:#FFF;">ECOSISTEMA</b><br><br>ATLAS Trading<br>Rojas Data Center<br>ATLAS Mobile</div>
                  <div><b style="color:#FFF;">SOPORTE</b><br><br>Voz Neural ES<br>Memoria Global<br>2026 © Rojas Corp</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            leg1, leg2, leg3 = st.columns(3, gap="small")
            with leg1:
                with st.popover("⚖️ Aviso Legal", use_container_width=True):
                    st.markdown(
                        "**Aviso Legal — Rojas Corporation (ATLAS)**\n\n"
                        "ATLAS es una plataforma de análisis cuantitativo, educación financiera y asistencia con IA. "
                        "Ningún análisis, señal o proyección constituye asesoría financiera personalizada ni garantiza rendimientos futuros."
                    )
            with leg2:
                with st.popover("🔒 Política de Privacidad", use_container_width=True):
                    st.markdown(
                        "**Política de Privacidad**\n\n"
                        "Los datos de registro (nombre y correo) se utilizan exclusivamente para autenticar tu cuenta y "
                        "guardar tu historial y preferencias en la Nube de ATLAS. No vendemos ni compartimos tus datos con terceros."
                    )
            with leg3:
                with st.popover("🍪 Política de Cookies", use_container_width=True):
                    st.markdown(
                        "**Política de Cookies**\n\n"
                        "ATLAS utiliza cookies técnicas y almacenamiento de sesión estrictamente necesarios para mantener "
                        "tu sesión iniciada, recordar tu preferencia de voz y acelerar la carga de la plataforma."
                    )
            if not st.session_state.get("cookies_accepted", False):
                ck_l, ck_r = st.columns([4, 1], vertical_alignment="center")
                with ck_l:
                    st.caption("🍪 Usamos cookies técnicas esenciales para mantener tu sesión y mejorar la velocidad de ATLAS.")
                with ck_r:
                    if st.button("Aceptar cookies", key="accept_cookies_btn", use_container_width=True):
                        st.session_state["cookies_accepted"] = True
                        st.rerun()

        # --- VISTA 2: HABLA CON ATLAS (CONVERSACIÓN COMPLETA) ---
        elif cur_lt == "habla":
            st.markdown(
                """
<div style="margin-top:1.2rem;padding:1.2rem 1.35rem;background:rgba(18,20,30,0.92);border:1px solid rgba(16,232,138,0.35);border-radius:20px;">
<div style="font-size:1.5rem;font-weight:900;color:#FFFFFF;">🧠 Habla con ATLAS</div>
<div style="font-size:0.86rem;color:#9CA3AF;margin-top:0.2rem;">Investigación extensa multi-fuente en vivo, análisis de archivos e imágenes, y voz fluida con onda sonora.</div>
</div>
""",
                unsafe_allow_html=True,
            )
            pub_c1, pub_c2 = st.columns([0.7, 0.3])
            with pub_c1:
                st.session_state["voice_auto"] = st.toggle(
                    "🔊 Hablar en automático cada respuesta",
                    value=st.session_state.get("voice_auto", True),
                    key="habla_voice_toggle",
                )
            with pub_c2:
                if st.button("🧹 Limpiar chat", key="pub_clear_chat", use_container_width=True):
                    st.session_state["public_chat_history"] = []
                    _save_public_chat([])
                    st.rerun()

            for msg_p in st.session_state["public_chat_history"][-12:]:
                with st.chat_message(msg_p["role"], avatar="🌐" if msg_p["role"] == "assistant" else "👤"):
                    st.markdown(msg_p["content"])

            if st.session_state.pop("_clear_pub_q", False):
                st.session_state["pub_atlas_input"] = ""

            pub_file = st.file_uploader(
                "📎 Adjuntar imagen o archivo (opcional)",
                type=["png", "jpg", "jpeg", "webp", "pdf", "txt", "csv", "py", "json", "md"],
                key="pub_atlas_file",
            )
            q_col1, q_col2 = st.columns([0.80, 0.20])
            with q_col1:
                pub_q = st.text_input(
                    "Escribe tu pregunta aquí",
                    placeholder="Pregúntale lo que quieras a ATLAS...",
                    key="pub_atlas_input",
                    label_visibility="collapsed",
                )
            with q_col2:
                send_pub = st.button("Enviar ➤", key="pub_atlas_send", type="primary", use_container_width=True)

            if send_pub and (pub_q.strip() or pub_file is not None):
                st.session_state["_pending_pub_q"] = pub_q.strip()
                st.session_state["_pending_pub_has_file"] = pub_file is not None
                st.session_state["_clear_pub_q"] = True
                st.rerun()

            pending_pub_q = st.session_state.pop("_pending_pub_q", None)
            pending_pub_file = st.session_state.pop("_pending_pub_has_file", False)
            if pending_pub_q is not None and (pending_pub_q or (pending_pub_file and pub_file is not None)):
                user_msg_txt = pending_pub_q or f"Analiza el archivo adjunto: {pub_file.name}"
                with st.spinner("ATLAS está investigando en libros del mundo y la web..."):
                    ans_txt, ans_srcs = ask_atlas_mind(
                        question=pending_pub_q,
                        user_name="amigo",
                        uploaded_file=pub_file,
                        use_web_knowledge=st.session_state.get("web_knowledge", True),
                        gemini_key=st.session_state.get("gemini_key") or _get_secret("GEMINI_API_KEY"),
                        perplexity_key=st.session_state.get("perplexity_key") or _get_secret("PERPLEXITY_API_KEY"),
                        chat_history=st.session_state["public_chat_history"],
                    )
                full_ans = ans_txt + ("\n\n**Fuentes consultadas:** " + " · ".join(ans_srcs) if ans_srcs else "")
                add_memory("public@atlas", "Consulta Pública", user_msg_txt[:100], ans_txt[:350], outcome="Aprendido", is_global=True)
                st.session_state["public_chat_history"].append({"role": "user", "content": user_msg_txt})
                st.session_state["public_chat_history"].append({"role": "assistant", "content": full_ans})
                _save_public_chat(st.session_state["public_chat_history"])
                if st.session_state.get("voice_auto", True):
                    speak_atlas(ans_txt, autoplay=True, force=True)
                else:
                    with st.chat_message("assistant", avatar="🌐"):
                        st.markdown(full_ans)

        # --- VISTA 3: GLASSY LOGIN V2 (EXACTO AL VIDEO CON .st-key-*) ---
        elif cur_lt in {"login", "register"}:
            st.markdown(
                """
                <style>
                [data-testid="stAppViewContainer"] {
                    background-color: #08090D !important;
                    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='800' height='800' viewBox='0 0 800 800'%3E%3Crect width='800' height='800' fill='%2308090d'/%3E%3Cpolygon points='0,0 420,160 150,360' fill='%23101218' stroke='%2320242e' stroke-width='1.2'/%3E%3Cpolygon points='420,160 800,0 640,340' fill='%230c0e13' stroke='%2320242e' stroke-width='1.2'/%3E%3Cpolygon points='150,360 420,160 640,340 410,560' fill='%2313161f' stroke='%23252a36' stroke-width='1.2'/%3E%3Cpolygon points='0,0 150,360 0,680' fill='%230a0b0f' stroke='%231b1f29' stroke-width='1.2'/%3E%3Cpolygon points='800,0 800,540 640,340' fill='%23151822' stroke='%23282e3b' stroke-width='1.2'/%3E%3Cpolygon points='0,680 150,360 410,560 220,800 0,800' fill='%230d0f15' stroke='%231e222c' stroke-width='1.2'/%3E%3Cpolygon points='410,560 640,340 800,540 800,800 220,800' fill='%2311141c' stroke='%23242936' stroke-width='1.2'/%3E%3C/svg%3E") !important;
                    background-size: cover !important;
                }
                @keyframes gv2PanelFromRight {
                    0% { opacity: 0.35; transform: translateX(95%); }
                    100% { opacity: 1; transform: translateX(0%); }
                }
                @keyframes gv2PanelFromLeft {
                    0% { opacity: 0.35; transform: translateX(-95%); }
                    100% { opacity: 1; transform: translateX(0%); }
                }
                @keyframes gv2FormFadeL {
                    0% { opacity: 0; transform: translateX(-28px); }
                    100% { opacity: 1; transform: translateX(0); }
                }
                @keyframes gv2FormFadeR {
                    0% { opacity: 0; transform: translateX(28px); }
                    100% { opacity: 1; transform: translateX(0); }
                }
                .st-key-gv2_card {
                    max-width: 820px !important;
                    margin: 2.0rem auto 0 auto !important;
                    background: rgba(18, 20, 26, 0.72) !important;
                    backdrop-filter: blur(24px) !important;
                    -webkit-backdrop-filter: blur(24px) !important;
                    border: 1px solid rgba(255, 255, 255, 0.18) !important;
                    border-radius: 24px !important;
                    padding: 0 !important;
                    box-shadow: 0 32px 85px rgba(0, 0, 0, 0.82) !important;
                    overflow: hidden !important;
                }
                .st-key-gv2_card [data-testid="stHorizontalBlock"] {
                    gap: 0 !important;
                }
                .st-key-gv2_form_L {
                    padding: 2.6rem 2.4rem !important;
                    min-height: 455px !important;
                    display: flex !important; flex-direction: column !important; justify-content: center !important;
                    animation: gv2FormFadeL 0.6s cubic-bezier(0.22, 1, 0.36, 1) both !important;
                }
                .st-key-gv2_form_R {
                    padding: 2.3rem 2.4rem !important;
                    min-height: 455px !important;
                    display: flex !important; flex-direction: column !important; justify-content: center !important;
                    animation: gv2FormFadeR 0.6s cubic-bezier(0.22, 1, 0.36, 1) both !important;
                }
                .st-key-gv2_panel_L {
                    background: linear-gradient(145deg, rgba(255,255,255,0.14) 0%, rgba(255,255,255,0.04) 100%) !important;
                    padding: 3.0rem 2.4rem !important;
                    min-height: 455px !important;
                    display: flex !important; flex-direction: column !important; justify-content: center !important;
                    border-right: 1px solid rgba(255,255,255,0.08) !important;
                    animation: gv2PanelFromRight 0.62s cubic-bezier(0.22, 1, 0.36, 1) both !important;
                }
                .st-key-gv2_panel_R {
                    background: linear-gradient(145deg, rgba(255,255,255,0.14) 0%, rgba(255,255,255,0.04) 100%) !important;
                    padding: 3.0rem 2.4rem !important;
                    min-height: 455px !important;
                    display: flex !important; flex-direction: column !important; justify-content: center !important;
                    border-left: 1px solid rgba(255,255,255,0.08) !important;
                    animation: gv2PanelFromLeft 0.62s cubic-bezier(0.22, 1, 0.36, 1) both !important;
                }
                /* Inputs minimalistas con SOLO línea inferior */
                .st-key-gv2_card div[data-baseweb="input"],
                .st-key-gv2_card div[data-baseweb="input"] > div,
                .st-key-gv2_card div[data-baseweb="base-input"] {
                    background: transparent !important;
                    background-color: transparent !important;
                    border: none !important;
                    border-radius: 0 !important;
                    box-shadow: none !important;
                    padding-left: 0 !important;
                }
                .st-key-gv2_card div[data-baseweb="input"] > div {
                    border-bottom: 1.5px solid rgba(255, 255, 255, 0.28) !important;
                    transition: border-color 0.25s ease !important;
                }
                .st-key-gv2_card div[data-baseweb="input"] > div:focus-within {
                    border-bottom: 2px solid #FFFFFF !important;
                }
                /* Botones píldora principales */
                .st-key-gv2_card .stButton > button {
                    background: rgba(255, 255, 255, 0.08) !important;
                    border: 1.5px solid rgba(255, 255, 255, 0.34) !important;
                    border-radius: 999px !important;
                    color: #FFFFFF !important;
                    font-weight: 700 !important;
                    transition: all 0.22s ease !important;
                }
                .st-key-gv2_card .stButton > button:hover {
                    background: rgba(255, 255, 255, 0.18) !important;
                    border-color: #FFFFFF !important;
                    box-shadow: 0 0 22px rgba(255, 255, 255, 0.24) !important;
                }
                .st-key-gv2_card .stButton > button * { color: #FFFFFF !important; }
                /* Botón enlace inferior sin caja */
                .st-key-gv2_btm_reg button,
                .st-key-gv2_btm_login button {
                    background: transparent !important;
                    border: none !important;
                    box-shadow: none !important;
                    color: #CBD5E1 !important;
                    font-size: 0.84rem !important;
                    font-weight: 500 !important;
                    padding-top: 0.2rem !important;
                }
                .st-key-gv2_btm_reg button:hover,
                .st-key-gv2_btm_login button:hover {
                    background: transparent !important;
                    color: #FFFFFF !important;
                    text-decoration: underline !important;
                    box-shadow: none !important;
                }
                .gv2-title { font-size: 2.3rem; font-weight: 900; line-height: 1.05; color: #FFFFFF; letter-spacing: -0.5px; margin-bottom: 0.7rem; }
                .gv2-sub { font-size: 0.9rem; color: #CBD5E1; line-height: 1.5; margin-bottom: 1.5rem; max-width: 280px; }
                .gv2-ftitle { font-size: 1.75rem; font-weight: 800; color: #FFFFFF; text-align: center; margin-bottom: 1.25rem; }
                </style>
                """,
                unsafe_allow_html=True,
            )

            online_cnt, total_cnt = touch_and_count_online(st.session_state["_sid"])
            with st.container(key="gv2_card"):
                col_l, col_r = st.columns(2, gap="small")

                if cur_lt == "register":
                    with col_l:
                        with st.container(key="gv2_panel_L"):
                            st.markdown(
                                '<div class="gv2-title">¡BIENVENIDO<br>DE VUELTA!</div>'
                                '<div class="gv2-sub">¿Ya eres miembro? Inicia sesión con tus credenciales para entrar a ATLAS.</div>',
                                unsafe_allow_html=True,
                            )
                            if st.button("Iniciar Sesión →", key="gv2_to_login"):
                                st.session_state["landing_tab"] = "login"
                                st.rerun()

                    with col_r:
                        with st.container(key="gv2_form_R"):
                            st.markdown('<div class="gv2-ftitle">Crear Cuenta</div>', unsafe_allow_html=True)
                            name = st.text_input("Nombre", key="reg_name", placeholder="👤 Nombre completo", label_visibility="collapsed")
                            email = st.text_input("Correo", key="reg_email", placeholder="✉️ Correo electrónico", label_visibility="collapsed")
                            password = st.text_input("Contraseña", type="password", key="reg_pw", placeholder="🔒 Crea tu contraseña (mín. 8)", label_visibility="collapsed")
                            terms_ok = st.checkbox("Acepto Términos y Declaración de Riesgo", value=True, key="reg_terms")

                            if st.button("Registrarse", key="btn_reg_submit", use_container_width=True):
                                if not terms_ok:
                                    _show_auth_alert("Debes aceptar los Términos y Declaración de Riesgo.", "error")
                                elif len(name.strip()) < 2 or "@" not in email or len(password) < 8:
                                    _show_auth_alert("Revisa tu nombre, correo y contraseña (mínimo 8 caracteres).", "error")
                                else:
                                    parts = name.strip().split(" ", 1)
                                    fn = parts[0]
                                    sn = parts[1] if len(parts) > 1 else ""
                                    ok, msg = register_user(fn, email, password, surname=sn)
                                    if ok:
                                        _save_login_creds(email.strip().lower(), password, True)
                                        st.session_state["user"] = {
                                            "name": name.strip(),
                                            "email": email.strip().lower(),
                                            "avatar": "🦊",
                                            "avatar_b64": "",
                                            "theme": "crema",
                                            "voice_auto": True,
                                            "created_at": datetime.now().strftime("%Y-%m-%d"),
                                        }
                                        st.session_state["atlas_theme"] = "glassy"
                                        st.session_state["voice_auto"] = True
                                        st.session_state["welcome_spoken"] = False
                                        st.rerun()
                                    else:
                                        _show_auth_alert(msg, "error")

                            if st.button("¿Ya tienes cuenta? Inicia sesión", key="gv2_btm_login", use_container_width=True):
                                st.session_state["landing_tab"] = "login"
                                st.rerun()

                else:
                    with col_l:
                        with st.container(key="gv2_form_L"):
                            st.markdown('<div class="gv2-ftitle">Iniciar Sesión</div>', unsafe_allow_html=True)
                            saved_creds = _load_saved_login()
                            if "login_email" not in st.session_state and saved_creds.get("email"):
                                st.session_state["login_email"] = saved_creds["email"]
                            if "login_pw" not in st.session_state and saved_creds.get("password"):
                                st.session_state["login_pw"] = saved_creds["password"]

                            email_in = st.text_input("Usuario o correo", key="login_email", placeholder="👤 Usuario o correo", label_visibility="collapsed")
                            pw_in = st.text_input("Contraseña", type="password", key="login_pw", placeholder="🔒 Contraseña", label_visibility="collapsed")
                            remember_me = st.checkbox("Recordar correo y contraseña", value=bool(saved_creds.get("remember", True)), key="login_remember")

                            if st.button("Entrar", key="btn_login_submit", use_container_width=True):
                                if not email_in.strip() or not pw_in:
                                    _show_auth_alert("Escribe tu correo o usuario y tu contraseña.", "error")
                                else:
                                    user = authenticate_user(email_in, pw_in)
                                    if user:
                                        _save_login_creds(email_in, pw_in, remember_me)
                                        st.session_state["user"] = user
                                        st.session_state["atlas_theme"] = user.get("theme", "glassy")
                                        st.session_state["voice_auto"] = user.get("voice_auto", True)
                                        st.session_state["welcome_spoken"] = False
                                        st.rerun()
                                    elif not user_exists(email_in):
                                        _show_auth_alert("No hay una cuenta registrada con ese correo o usuario. Crea tu cuenta al lado en 'Crear Cuenta'.", "error")
                                    else:
                                        _show_auth_alert("Contraseña incorrecta. Inténtalo de nuevo o usa '¿Olvidaste tu contraseña?'.", "error")

                            if st.button("¿No tienes cuenta? Crear cuenta", key="gv2_btm_reg", use_container_width=True):
                                st.session_state["landing_tab"] = "register"
                                st.rerun()

                            with st.expander("¿Olvidaste tu contraseña?"):
                                rst_email = st.text_input("Tu correo registrado", key="rst_email", placeholder="tu@correo.com")
                                if st.button("Enviar código", key="btn_send_rst", use_container_width=True):
                                    if "@" not in rst_email:
                                        _show_auth_alert("Ingresa un correo válido.", "error")
                                    else:
                                        ok_code, res_code = create_password_reset_code(rst_email)
                                        if not ok_code:
                                            _show_auth_alert(res_code, "error")
                                        else:
                                            sent_ok, sent_msg = send_reset_email(rst_email.strip().lower(), res_code)
                                            _show_auth_alert(sent_msg, "success" if sent_ok else "info")
                                rst_code = st.text_input("Código de 6 dígitos", key="rst_code", placeholder="123456")
                                rst_new_pw = st.text_input("Nueva contraseña", type="password", key="rst_new_pw", placeholder="Mínimo 8 caracteres")
                                if st.button("Cambiar contraseña", key="btn_apply_rst", use_container_width=True):
                                    if len(rst_new_pw) < 8:
                                        _show_auth_alert("Mínimo 8 caracteres.", "error")
                                    else:
                                        ok_r, msg_r = reset_password_with_code(rst_email, rst_code, rst_new_pw)
                                        _show_auth_alert(msg_r, "success" if ok_r else "error")

                    with col_r:
                        with st.container(key="gv2_panel_R"):
                            st.markdown(
                                '<div class="gv2-title">¡HOLA,<br>AMIGO!</div>'
                                '<div class="gv2-sub">Ingresa tus datos personales y comienza tu camino operando con ATLAS.</div>',
                                unsafe_allow_html=True,
                            )
                            if st.button("Crear Cuenta →", key="gv2_to_reg"):
                                st.session_state["landing_tab"] = "register"
                                st.rerun()

            st.markdown(
                f'<div style="text-align:center;color:#64748B;font-size:0.78rem;margin-top:0.85rem;">🟢 {online_cnt} conectados · {total_cnt} registrados</div>',
                unsafe_allow_html=True,
            )

        # --- GALERÍA DE CAPTURAS REALES (VISIBLE EN INICIO Y EN CAPTURAS) ---
        st.markdown(
            '<div style="text-align:center;color:#6B7280;font-size:0.84rem;font-weight:500;margin-top:2.4rem;">Copyright © Rojas Corporation 2026</div>',
            unsafe_allow_html=True,
        )

    st.stop()

auth_shell.empty()

# --- PANTALLA 2: BENTO DASHBOARD CREMA/BLANCO + TARJETA NEGRA + BARRA LATERAL FINA ---
user = st.session_state["user"]
active_tab = st.session_state["market_tab"]
first_name = user["name"].strip().split()[0]

if not st.session_state.get("theme_manually_picked"):
    st.session_state["atlas_theme"] = "glassy"
theme_key = st.session_state.get("atlas_theme", "glassy")
if theme_key not in ATLAS_THEMES:
    theme_key = "glassy"
T = ATLAS_THEMES[theme_key]

st.markdown(
    f"""
    <style>
    .stApp, [data-testid="stAppViewContainer"] {{
        background: {T['outer_bg']} !important;
        background-attachment: fixed !important;
    }}
    [data-testid="stHeader"] {{
        background: transparent !important;
    }}
    .main .block-container {{
        background: {T['main_bg']} !important;
        color: {T['text_primary']} !important;
        border-radius: 26px !important;
        margin: 16px auto !important;
        padding: 1.5rem 1.8rem 2rem 1.8rem !important;
        box-shadow: 0 30px 80px rgba(0, 0, 0, 0.40) !important;
        max-width: 1180px !important;
    }}
    .main .block-container h1, .main .block-container h2, .main .block-container h3,
    .main .block-container p, .main .block-container label, .main .block-container span {{
        color: {T['text_primary']};
    }}

    section[data-testid="stSidebar"] {{
        display: flex !important;
        visibility: visible !important;
        background: rgba(255, 255, 255, 0.07) !important;
        backdrop-filter: blur(28px) saturate(180%) !important;
        -webkit-backdrop-filter: blur(28px) saturate(180%) !important;
        color: #F8FAFC !important;
        width: 198px !important;
        min-width: 198px !important;
        max-width: 198px !important;
        border-radius: 28px !important;
        margin: 14px 0 14px 14px !important;
        height: calc(100vh - 28px) !important;
        border: 1px solid rgba(255, 255, 255, 0.20) !important;
        box-shadow: 0 24px 60px rgba(0, 0, 0, 0.42), inset 0 1px 0 rgba(255, 255, 255, 0.24) !important;
        transition: width 0.32s cubic-bezier(0.22, 1, 0.36, 1), box-shadow 0.3s ease !important;
    }}
    section[data-testid="stSidebar"] > div:first-child {{
        background: transparent !important;
        padding: 1rem 0.7rem !important;
    }}
    section[data-testid="stSidebar"] * {{ color: #E5E7EB !important; }}
    section[data-testid="stSidebar"] .stButton > button {{
        background: rgba(255, 255, 255, 0.03) !important;
        border: 1px solid transparent !important;
        border-radius: 14px !important;
        color: #CBD5E1 !important;
        font-size: 0.84rem !important;
        font-weight: 600 !important;
        padding: 0.5rem 0.7rem !important;
        justify-content: flex-start !important;
        white-space: nowrap !important;
        transition: transform 0.22s cubic-bezier(0.22, 1, 0.36, 1), background 0.22s ease, border-color 0.22s ease !important;
    }}
    section[data-testid="stSidebar"] .stButton > button:hover {{
        transform: translateX(4px) !important;
        background: rgba(255, 255, 255, 0.12) !important;
        border-color: rgba(255, 255, 255, 0.22) !important;
    }}
    section[data-testid="stSidebar"] .stButton > button[kind="primary"] {{
        background: rgba(255, 255, 255, 0.16) !important;
        border: 1px solid rgba(255, 255, 255, 0.30) !important;
        box-shadow: 0 6px 20px rgba(74, 222, 128, 0.18), inset 0 1px 0 rgba(255, 255, 255, 0.28) !important;
        color: #FFFFFF !important;
    }}
    section[data-testid="stSidebar"] .stButton > button:hover {{
        background: rgba(255, 255, 255, 0.08) !important;
        color: #FFFFFF !important;
    }}
    section[data-testid="stSidebar"] .stButton > button[kind="primary"] {{
        background: rgba(255, 255, 255, 0.14) !important;
        border: 1px solid rgba(255, 255, 255, 0.22) !important;
        color: #FFFFFF !important;
    }}

    @media (max-width: 768px) {{
        .main .block-container {{
            margin: 4px !important;
            padding: 0.7rem 0.6rem 5.5rem 0.6rem !important;
            border-radius: 16px !important;
        }}
        iframe {{ max-width: 100% !important; }}
        .main div[data-testid="stHorizontalBlock"] {{
            flex-wrap: wrap !important;
            gap: 0.4rem !important;
        }}
        .main div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {{
            min-width: calc(25% - 0.35rem) !important;
            flex: 1 1 auto !important;
        }}
        .main .stButton > button {{
            min-height: 38px !important;
            padding: 0.38rem 0.55rem !important;
            font-size: 0.80rem !important;
        }}
        .bento-hello-title {{ font-size: 1.45rem !important; }}
        .bento-hello-sub {{ font-size: 0.78rem !important; }}
        .bento-kpi-white {{ padding: 0.75rem 0.8rem !important; border-radius: 14px !important; }}
        .bento-kpi-val {{ font-size: 1.2rem !important; }}
        .bento-white-card, .bento-black-card {{ padding: 0.9rem !important; border-radius: 16px !important; }}
        div[data-testid="stElementContainer"]:has(.atlas-dock-anchor) + div[data-testid="stHorizontalBlock"] {{
            flex-direction: row !important;
            flex-wrap: nowrap !important;
            overflow-x: auto !important;
            width: 94vw !important;
            max-width: 94vw !important;
            bottom: 10px !important;
            padding: 0.35rem 0.45rem !important;
            gap: 0.25rem !important;
            justify-content: flex-start !important;
        }}
        div[data-testid="stElementContainer"]:has(.atlas-dock-anchor) + div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {{
            width: auto !important;
            min-width: max-content !important;
            flex: 0 0 auto !important;
        }}
        div[data-testid="stElementContainer"]:has(.atlas-dock-anchor) + div[data-testid="stHorizontalBlock"] .stButton > button {{
            font-size: 0.74rem !important;
            padding: 0.34rem 0.58rem !important;
        }}
    }}

    .main .stButton > button {{
        background: {T['card_bg']} !important;
        border: 1px solid {T['card_border']} !important;
        border-radius: 999px !important;
        color: {T['text_primary']} !important;
        font-weight: 600 !important;
        box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04) !important;
    }}
    .main .stButton > button[kind="primary"] {{
        background: {T['sidebar_bg']} !important;
        border-color: {T['accent']} !important;
        color: #FFFFFF !important;
    }}
    .main .stButton > button[kind="primary"] * {{
        color: #FFFFFF !important;
    }}
    .main div[data-baseweb="select"] > div,
    .main div[data-baseweb="input"] > div,
    .main div[data-baseweb="textarea"] > div {{
        background: {T['card_bg']} !important;
        border: 1px solid {T['card_border']} !important;
        border-radius: 14px !important;
        color: {T['text_primary']} !important;
    }}
    .main div[data-testid="stExpander"] {{
        background: {T['card_bg']} !important;
        border: 1px solid {T['card_border']} !important;
        border-radius: 18px !important;
        box-shadow: 0 4px 18px rgba(0, 0, 0, 0.03) !important;
    }}

    .bento-header-row {{
        display: flex; align-items: center; justify-content: space-between;
        flex-wrap: wrap; gap: 12px; margin-bottom: 1rem;
    }}
    .bento-hello-title {{ font-size: 2.05rem !important; font-weight: 800; color: {T['text_primary']} !important; line-height: 1.1; margin: 0; }}
    .bento-hello-sub {{ font-size: 0.88rem !important; color: {T['text_muted']} !important; margin-top: 0.2rem; }}
    .bento-user-pill {{
        display: flex; align-items: center; gap: 10px; background: {T['card_bg']};
        border: 1px solid {T['card_border']}; border-radius: 999px;
        padding: 0.35rem 0.9rem 0.35rem 0.45rem;
        box-shadow: 0 2px 10px rgba(0, 0, 0, 0.04);
    }}
    .bento-kpi-grid {{
        display: grid; grid-template-columns: repeat(4, 1fr); gap: 0.85rem; margin: 0.4rem 0 1rem 0;
    }}
    @media (max-width: 768px) {{ .bento-kpi-grid {{ grid-template-columns: repeat(2, 1fr); }} }}
    @keyframes glassRise {{
        0% {{ opacity: 0; transform: translateY(14px) scale(0.985); }}
        100% {{ opacity: 1; transform: translateY(0) scale(1); }}
    }}
    .main .block-container,
    section[data-testid="stSidebar"] {{
        backdrop-filter: blur(24px) saturate(165%) !important;
        -webkit-backdrop-filter: blur(24px) saturate(165%) !important;
    }}
    .bento-kpi-white, .bento-white-card, .bento-black-card, .bento-user-pill, .main div[data-testid="stExpander"] {{
        backdrop-filter: blur(20px) saturate(160%) !important;
        -webkit-backdrop-filter: blur(20px) saturate(160%) !important;
        box-shadow: 0 14px 36px rgba(0, 0, 0, 0.26), inset 0 1px 0 rgba(255, 255, 255, 0.16) !important;
        animation: glassRise 0.45s cubic-bezier(0.22, 1, 0.36, 1) both;
        transition: transform 0.25s cubic-bezier(0.22, 1, 0.36, 1), border-color 0.25s ease, box-shadow 0.25s ease !important;
    }}
    .bento-kpi-white:hover, .bento-white-card:hover, .bento-black-card:hover {{
        transform: translateY(-2px);
        border-color: rgba(255, 255, 255, 0.30) !important;
        box-shadow: 0 20px 44px rgba(0, 0, 0, 0.34), inset 0 1px 0 rgba(255, 255, 255, 0.24) !important;
    }}
    .main .stButton > button {{
        backdrop-filter: blur(14px) saturate(150%) !important;
        -webkit-backdrop-filter: blur(14px) saturate(150%) !important;
        transition: transform 0.2s cubic-bezier(0.22, 1, 0.36, 1), box-shadow 0.2s ease, border-color 0.2s ease !important;
    }}
    .main .stButton > button:hover {{
        transform: translateY(-1.5px);
        border-color: rgba(255, 255, 255, 0.34) !important;
        box-shadow: 0 8px 22px rgba(0, 0, 0, 0.24) !important;
    }}
    .bento-kpi-white {{
        background: {T['card_bg']}; border: 1px solid {T['card_border']}; border-radius: 18px;
        padding: 1rem 1.15rem;
    }}
    .bento-kpi-top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.45rem; }}
    .bento-kpi-lbl {{ font-size: 0.78rem; color: {T['text_muted']} !important; font-weight: 500; }}
    .bento-kpi-ico {{ background: {T['accent_soft']}; border-radius: 8px; padding: 0.2rem 0.45rem; font-size: 0.85rem; }}
    .bento-kpi-val {{ font-size: 1.55rem; font-weight: 800; color: {T['text_primary']} !important; line-height: 1.1; }}
    .bento-kpi-delta {{
        display: inline-block; margin-top: 0.45rem; font-size: 0.72rem; font-weight: 600;
        padding: 0.14rem 0.5rem; border-radius: 999px; background: {T['accent_soft']}; color: {T['accent_dark']} !important;
    }}
    .bento-white-card {{
        background: {T['card_bg']}; border: 1px solid {T['card_border']}; border-radius: 20px;
        padding: 1.15rem 1.3rem; box-shadow: 0 4px 18px rgba(0, 0, 0, 0.03); margin-bottom: 0.85rem;
    }}
    .bento-black-card {{
        background: {T['sidebar_bg']}; color: #FFFFFF !important; border-radius: 20px;
        padding: 1.2rem 1.25rem; box-shadow: 0 12px 30px rgba(0, 0, 0, 0.20); margin-bottom: 0.85rem;
    }}
    .bento-black-card * {{ color: #FFFFFF !important; }}
    .sig-badge-buy {{
        background: #DCFCE7; color: #166534 !important; border: 1px solid #86EFAC;
        padding: 0.45rem 0.9rem; border-radius: 12px; font-weight: 700; font-size: 0.88rem; margin-bottom: 0.65rem;
    }}
    .sig-badge-sell {{
        background: #FEE2E2; color: #991B1B !important; border: 1px solid #FCA5A5;
        padding: 0.45rem 0.9rem; border-radius: 12px; font-weight: 700; font-size: 0.88rem; margin-bottom: 0.65rem;
    }}
    .sig-badge-wait {{
        background: #F3F4F6; color: #374151 !important; border: 1px solid #D1D5DB;
        padding: 0.45rem 0.9rem; border-radius: 12px; font-weight: 700; font-size: 0.88rem; margin-bottom: 0.65rem;
    }}
    .avatar-circle {{
        width: 40px; height: 40px; border-radius: 50%; background: {T['sidebar_bg']}; color: #FFFFFF !important;
        display: flex; align-items: center; justify-content: center; font-size: 1.2rem;
        overflow: hidden; border: 2px solid {T['accent']};
    }}
    .avatar-circle img {{ width: 100%; height: 100%; object-fit: cover; }}
    </style>
    """,
    unsafe_allow_html=True,
)

a_logo_64 = '<svg viewBox="0 0 120 120" width="64" height="64" xmlns="http://www.w3.org/2000/svg" style="border-radius:16px;flex-shrink:0;box-shadow:0 6px 18px rgba(0,0,0,0.18);"><rect x="0" y="0" width="120" height="120" rx="24" fill="#111216"/><polygon points="56,17 64,17 86,74 75,74" fill="#F4F1EA"/><path d="M 58 19 L 35 70 C 33 76 39 78 42 72 C 51 54 78 52 88 68 C 96 82 86 101 68 102 C 56 103 48 96 46 90" fill="none" stroke="#F4F1EA" stroke-width="2.4" stroke-linecap="round"/><circle cx="46" cy="90" r="3.4" fill="#F4F1EA"/><text x="60" y="84" text-anchor="middle" font-family="Inter, sans-serif" font-size="5.2" font-weight="600" letter-spacing="1.8" fill="#F4F1EA">ROJAS CORPORATION</text></svg>'

a_logo_44 = '<svg viewBox="0 0 120 120" width="46" height="46" xmlns="http://www.w3.org/2000/svg" style="display:block;margin:0 auto 0.6rem auto;border-radius:12px;"><rect x="0" y="0" width="120" height="120" rx="24" fill="#111216"/><polygon points="56,17 64,17 86,74 75,74" fill="#F4F1EA"/><path d="M 58 19 L 35 70 C 33 76 39 78 42 72 C 51 54 78 52 88 68 C 96 82 86 101 68 102 C 56 103 48 96 46 90" fill="none" stroke="#F4F1EA" stroke-width="2.4" stroke-linecap="round"/><circle cx="46" cy="90" r="3.4" fill="#F4F1EA"/><text x="60" y="84" text-anchor="middle" font-family="Inter, sans-serif" font-size="5.2" font-weight="600" letter-spacing="1.8" fill="#F4F1EA">ROJAS CORPORATION</text></svg>'

# --- GLASSY SIDEBAR V10 (ESTILO VIDEO EXACTO) + TOGGLE 3 ESTADOS SIN BOTÓN EXTRA ---
st.markdown(
    """
    <style>
    section[data-testid="stSidebar"] {
        display: flex !important;
        visibility: visible !important;
        background: linear-gradient(180deg, rgba(96, 134, 186, 0.62) 0%, rgba(36, 54, 84, 0.74) 48%, rgba(16, 24, 40, 0.88) 100%) !important;
        backdrop-filter: blur(28px) saturate(185%) !important;
        -webkit-backdrop-filter: blur(28px) saturate(185%) !important;
        border: 1.5px solid rgba(255, 255, 255, 0.32) !important;
        border-radius: 28px !important;
        margin: 12px 0 12px 12px !important;
        height: calc(100vh - 24px) !important;
        width: 242px !important;
        min-width: 242px !important;
        max-width: 242px !important;
        box-shadow: 0 24px 60px rgba(0, 0, 0, 0.52), inset 0 1px 1px rgba(255, 255, 255, 0.42) !important;
        overflow: hidden !important;
        transition: all 0.36s cubic-bezier(0.22, 1, 0.36, 1) !important;
    }
    section[data-testid="stSidebar"] > div:first-child {
        background: transparent !important;
        padding: 0.9rem 0.65rem 0.9rem 0.75rem !important;
        position: relative !important;
        min-height: 100% !important;
    }
    /* Rail blanco vertical derecho estilo Glassy Sidebar V10 */
    section[data-testid="stSidebar"] > div:first-child::after {
        content: "";
        position: fixed;
        right: 9px;
        top: 12px;
        bottom: 12px;
        width: 34px;
        background: #FFFFFF;
        border-radius: 20px;
        z-index: 1;
        pointer-events: none;
        box-shadow: -4px 0 22px rgba(255, 255, 255, 0.18);
    }
    section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
        position: relative;
        z-index: 2;
    }
    /* Espacio para el rail blanco en controles del sidebar */
    section[data-testid="stSidebar"] div[data-baseweb="input"],
    section[data-testid="stSidebar"] .stButton {
        padding-right: 40px !important;
    }
    section[data-testid="stSidebar"] div[data-baseweb="input"] > div {
        background: rgba(255, 255, 255, 0.11) !important;
        border: 1px solid rgba(255, 255, 255, 0.20) !important;
        border-radius: 14px !important;
        color: #FFFFFF !important;
        backdrop-filter: blur(10px) !important;
    }
    section[data-testid="stSidebar"] div[data-baseweb="input"] input {
        color: #FFFFFF !important;
        font-size: 0.82rem !important;
    }
    section[data-testid="stSidebar"] div[data-baseweb="input"] input::placeholder {
        color: rgba(255, 255, 255, 0.68) !important;
    }
    /* Botones del menú: cápsulas glassy por defecto */
    section[data-testid="stSidebar"] .stButton > button {
        justify-content: flex-start !important;
        text-align: left !important;
        background: rgba(255, 255, 255, 0.08) !important;
        border: 1px solid rgba(255, 255, 255, 0.14) !important;
        border-radius: 14px !important;
        color: rgba(255, 255, 255, 0.92) !important;
        font-size: 0.83rem !important;
        font-weight: 600 !important;
        padding: 0.50rem 0.78rem !important;
        transition: transform 0.28s cubic-bezier(0.34, 1.56, 0.64, 1), background 0.25s ease, border-color 0.25s ease, width 0.3s ease !important;
    }
    section[data-testid="stSidebar"] .stButton > button:hover {
        background: rgba(255, 255, 255, 0.18) !important;
        border-color: rgba(255, 255, 255, 0.30) !important;
        color: #FFFFFF !important;
        transform: translateX(4px) !important;
    }
    /* Ítem activo: píldora blanca conectada sin costuras al rail derecho */
    section[data-testid="stSidebar"] .stButton > button[kind="primary"] {
        background: #FFFFFF !important;
        border: 1px solid #FFFFFF !important;
        border-radius: 14px 0 0 14px !important;
        width: calc(100% + 22px) !important;
        color: #0F172A !important;
        font-weight: 800 !important;
        box-shadow: 0 8px 24px rgba(255, 255, 255, 0.24) !important;
        position: relative !important;
        z-index: 4 !important;
        transform: translateX(0) !important;
    }
    section[data-testid="stSidebar"] .stButton > button[kind="primary"] * {
        color: #0F172A !important;
    }
    section[data-testid="stSidebar"] .stButton > button[kind="primary"]::before {
        content: "";
        position: absolute;
        right: 12px;
        top: -14px;
        width: 14px;
        height: 14px;
        background: radial-gradient(circle at 0 0, transparent 14px, #FFFFFF 14.5px);
        pointer-events: none;
    }
    section[data-testid="stSidebar"] .stButton > button[kind="primary"]::after {
        content: "";
        position: absolute;
        right: 12px;
        bottom: -14px;
        width: 14px;
        height: 14px;
        background: radial-gradient(circle at 0 100%, transparent 14px, #FFFFFF 14.5px);
        pointer-events: none;
    }
    /* Ocultar botones puente del toggle sin sacarlos del DOM */
    section[data-testid="stSidebar"] div[data-testid="stElementContainer"]:has(.atlas-hidden-theme-bridge) + div,
    section[data-testid="stSidebar"] div[data-testid="stElementContainer"]:has(.atlas-hidden-theme-bridge) + div + div,
    section[data-testid="stSidebar"] div[data-testid="stElementContainer"]:has(.atlas-hidden-theme-bridge) + div + div + div {
        position: absolute !important;
        width: 1px !important;
        height: 1px !important;
        overflow: hidden !important;
        opacity: 0 !important;
        pointer-events: none !important;
        margin: 0 !important;
        padding: 0 !important;
    }
    .gsb-head {
        display: flex; align-items: center; gap: 9px;
        padding: 4px 40px 10px 2px;
    }
    .gsb-orb {
        width: 34px; height: 34px; border-radius: 50%;
        background: radial-gradient(circle at 30% 30%, #E0F2FE, #60A5FA 55%, #1E3A8A 100%);
        display: flex; align-items: center; justify-content: center;
        font-weight: 900; font-size: 14px; color: #0F172A !important;
        box-shadow: 0 4px 14px rgba(96, 165, 250, 0.45);
        flex-shrink: 0;
    }
    .gsb-lbl {
        font-size: 0.68rem; font-weight: 700; letter-spacing: 1.3px; text-transform: uppercase;
        color: rgba(255, 255, 255, 0.56) !important; margin: 10px 0 4px 4px; padding-right: 40px;
    }
    .gsb-rail-top-icon {
        position: fixed; right: 14px; top: 20px; width: 24px; height: 24px; border-radius: 8px;
        background: #2563EB; color: #FFFFFF !important; display: flex; align-items: center; justify-content: center;
        font-size: 12px; font-weight: 800; z-index: 5; pointer-events: none;
        box-shadow: 0 4px 10px rgba(37, 99, 235, 0.40);
    }
    .gsb-rail-vert {
        position: fixed; right: 17px; bottom: 26px; writing-mode: vertical-rl; transform: rotate(180deg);
        font-size: 9px; font-weight: 800; letter-spacing: 2px; text-transform: uppercase;
        color: #94A3B8 !important; z-index: 5; pointer-events: none;
    }
    .gsb-user-card {
        display: flex; align-items: center; gap: 8px; margin-top: 10px;
        padding: 7px 8px; margin-right: 40px; border-radius: 14px;
        background: rgba(255, 255, 255, 0.09); border: 1px solid rgba(255, 255, 255, 0.14);
    }
    .gsb-user-ini {
        width: 28px; height: 28px; border-radius: 50%; background: #FFFFFF; color: #0F172A !important;
        display: flex; align-items: center; justify-content: center; font-weight: 800; font-size: 0.72rem; flex-shrink: 0;
    }
    </style>
    """,
    unsafe_allow_html=True,
)
with st.sidebar:
    _cur_t = st.session_state.get("atlas_theme", "glassy")
    _mood_idx = 0 if _cur_t == "crema" else (1 if _cur_t == "twilight" else 2)
    _rail_label = active_tab if st.session_state["active_view"] == "dashboard" else ("AJUSTES" if st.session_state["active_view"] == "settings" else "PERFIL")
    st.markdown(f'<div class="gsb-rail-top-icon">✦</div><div class="gsb-rail-vert">{_rail_label}</div>', unsafe_allow_html=True)

    st.markdown(
        """
        <div class="gsb-head">
            <div class="gsb-orb">A</div>
            <div>
                <div style="font-size:0.92rem;font-weight:800;color:#FFFFFF;line-height:1.1;">ATLAS</div>
                <div style="font-size:0.68rem;color:rgba(255,255,255,0.68);">Rojas Workspace</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Toggle animado 3-estados (Día / Atardecer / Noche) idéntico al video, click directo sin botón debajo
    components.html(
        f"""
        <!DOCTYPE html>
        <html>
        <head>
        <style>
        *{{box-sizing:border-box;margin:0;padding:0;}}
        body{{background:transparent;display:flex;justify-content:flex-start;align-items:center;height:52px;padding-left:2px;overflow:hidden;font-family:Inter,sans-serif;}}
        .pill{{
            position:relative;width:164px;height:46px;border-radius:999px;cursor:pointer;
            border:1.5px solid rgba(255,255,255,0.28);
            box-shadow:0 10px 26px rgba(0,0,0,0.38), inset 0 1px 1px rgba(255,255,255,0.28);
            transition:background 0.55s ease, box-shadow 0.45s ease;
            display:flex;align-items:center;justify-content:space-between;padding:0 12px;
            user-select:none;outline:none;
        }}
        .pill[data-mood="0"]{{background:linear-gradient(120deg,#60a5fa 0%,#93c5fd 45%,#fde68a 100%);}}
        .pill[data-mood="1"]{{background:linear-gradient(120deg,#3b2d54 0%,#8b4c70 55%,#f59e6c 100%);}}
        .pill[data-mood="2"]{{background:linear-gradient(120deg,#2e2658 0%,#4b3a7d 55%,#271e4b 100%);}}
        .stop{{
            position:relative;z-index:2;width:30px;height:30px;display:flex;align-items:center;justify-content:center;
            background:transparent;border:none;cursor:pointer;opacity:0.65;transition:opacity 0.3s ease, transform 0.25s ease;
        }}
        .stop:hover{{opacity:0.95;transform:scale(1.1);}}
        .pill[data-mood="0"] .stop[data-idx="0"],
        .pill[data-mood="1"] .stop[data-idx="1"],
        .pill[data-mood="2"] .stop[data-idx="2"]{{opacity:0;pointer-events:none;}}
        .knob{{
            position:absolute;left:4px;top:3.5px;width:37px;height:37px;border-radius:50%;z-index:3;
            transition:transform 0.55s cubic-bezier(0.34,1.56,0.64,1), background 0.45s ease, box-shadow 0.45s ease;
            display:flex;align-items:center;justify-content:center;pointer-events:none;
        }}
        .pill[data-mood="0"] .knob{{
            transform:translateX(0px);
            background:radial-gradient(circle at 35% 35%,#fef08a,#f59e0b);
            box-shadow:0 0 18px rgba(251,191,36,0.85), inset 0 1px 2px rgba(255,255,255,0.6);
        }}
        .pill[data-mood="1"] .knob{{
            transform:translateX(59px);
            background:radial-gradient(circle at 50% 60%,#4a2c40 0%,#261830 85%);
            box-shadow:0 0 16px rgba(245,158,108,0.65), inset 0 1px 2px rgba(255,255,255,0.22);
        }}
        .pill[data-mood="2"] .knob{{
            transform:translateX(118px);
            background:radial-gradient(circle at 35% 35%,#2b214d 0%,#140f2d 88%);
            box-shadow:0 0 18px rgba(167,139,250,0.55), inset 0 1px 2px rgba(255,255,255,0.25);
        }}
        .k-icon{{position:absolute;transition:opacity 0.35s ease, transform 0.45s cubic-bezier(0.34,1.56,0.64,1);}}
        .pill[data-mood="0"] .k-sun{{opacity:1;transform:scale(1) rotate(0deg);}}
        .pill:not([data-mood="0"]) .k-sun{{opacity:0;transform:scale(0.4) rotate(-60deg);}}
        .pill[data-mood="1"] .k-set{{opacity:1;transform:scale(1);}}
        .pill:not([data-mood="1"]) .k-set{{opacity:0;transform:scale(0.4);}}
        .pill[data-mood="2"] .k-moon{{opacity:1;transform:scale(1) rotate(0deg);}}
        .pill:not([data-mood="2"]) .k-moon{{opacity:0;transform:scale(0.4) rotate(45deg);}}
        </style>
        </head>
        <body>
        <div class="pill" id="pill" data-mood="{_mood_idx}" tabindex="0" role="slider" aria-label="Tema Día Atardecer Noche">
            <button class="stop" data-idx="0" title="Día">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="rgba(255,255,255,0.88)" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32l1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32l1.41-1.41"/></svg>
            </button>
            <button class="stop" data-idx="1" title="Atardecer">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="rgba(255,255,255,0.88)" stroke-width="2" stroke-linecap="round"><path d="M12 10V2m0 0l-3 3m3-3l3 3M4 18h16M7 21h10M17 18a5 5 0 0 0-10 0"/></svg>
            </button>
            <button class="stop" data-idx="2" title="Noche">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="rgba(255,255,255,0.88)" stroke-width="2" stroke-linecap="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>
            </button>
            <div class="knob">
                <svg class="k-icon k-sun" width="18" height="18" viewBox="0 0 24 24" fill="#FFFFFF" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32l1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32l1.41-1.41"/></svg>
                <svg class="k-icon k-set" width="20" height="20" viewBox="0 0 24 24" fill="none"><path d="M7 15a5 5 0 0 1 10 0" fill="#FDE68A"/><path d="M3 16h18M6 19h12" stroke="#FDBA74" stroke-width="2" stroke-linecap="round"/><path d="M12 5v3M6.5 7.5l2 2M17.5 7.5l-2 2" stroke="#FDE68A" stroke-width="1.8" stroke-linecap="round"/></svg>
                <svg class="k-icon k-moon" width="18" height="18" viewBox="0 0 24 24" fill="#F8FAFC"><path d="M20.354 15.354A9 9 0 018.646 3.646 9.003 9.003 0 0012 21a9.003 9.003 0 008.354-5.646z"/><circle cx="17" cy="6" r="1" fill="#F8FAFC"/><circle cx="20" cy="9" r="0.8" fill="#E2E8F0"/></svg>
            </div>
        </div>
        <script>
        const pill = document.getElementById("pill");
        const labels = ["__ATLAS_T_DAY__", "__ATLAS_T_TWILIGHT__", "__ATLAS_T_NIGHT__"];
        function playTick(){{
            try{{
                const ctx = new (window.AudioContext || window.webkitAudioContext)();
                const o = ctx.createOscillator();
                const g = ctx.createGain();
                o.type = "sine"; o.frequency.setValueAtTime(520, ctx.currentTime);
                o.frequency.exponentialRampToValueAtTime(760, ctx.currentTime + 0.06);
                g.gain.setValueAtTime(0.06, ctx.currentTime);
                g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.08);
                o.connect(g); g.connect(ctx.destination);
                o.start(); o.stop(ctx.currentTime + 0.09);
            }}catch(e){{}}
        }}
        function setMood(idx){{
            pill.dataset.mood = String(idx);
            playTick();
            setTimeout(() => {{
                try{{
                    const btns = window.parent.document.querySelectorAll("section[data-testid='stSidebar'] button");
                    for(const b of btns){{
                        if((b.innerText || "").includes(labels[idx])){{ b.click(); break; }}
                    }}
                }}catch(e){{}}
            }}, 320);
        }}
        pill.querySelectorAll(".stop").forEach(btn => {{
            btn.addEventListener("click", (e) => {{
                e.stopPropagation();
                setMood(Number(btn.dataset.idx));
            }});
        }});
        pill.addEventListener("keydown", (e) => {{
            const i = Number(pill.dataset.mood || 2);
            const map = {{ArrowRight: i+1, ArrowDown: i+1, ArrowLeft: i-1, ArrowUp: i-1, Home: 0, End: 2}};
            if(map[e.key] === undefined) return;
            e.preventDefault();
            setMood((map[e.key] + 3) % 3);
        }});
        </script>
        </body>
        </html>
        """,
        height=54,
    )

    st.markdown('<div class="atlas-hidden-theme-bridge"></div>', unsafe_allow_html=True)
    if st.button("__ATLAS_T_DAY__", key="sb_t_day"):
        st.session_state["atlas_theme"] = "crema"
        st.session_state["theme_manually_picked"] = True
        st.rerun()
    if st.button("__ATLAS_T_TWILIGHT__", key="sb_t_twilight"):
        st.session_state["atlas_theme"] = "twilight"
        st.session_state["theme_manually_picked"] = True
        st.rerun()
    if st.button("__ATLAS_T_NIGHT__", key="sb_t_night"):
        st.session_state["atlas_theme"] = "glassy"
        st.session_state["theme_manually_picked"] = True
        st.rerun()

    sb_q = st.text_input("Buscar", placeholder="🔍 Buscar...", key="sb_search_q", label_visibility="collapsed").strip().lower()
    st.markdown('<div class="gsb-lbl">MENÚ</div>', unsafe_allow_html=True)

    sb_items = [
        ("Spot", "⚡ Spot", "dashboard"),
        ("Futuros", "📈 Futuros", "dashboard"),
        ("OTC", "📷 OTC", "dashboard"),
        ("Nube", "☁️ Nube", "dashboard"),
    ]
    for tab_id, tab_lbl, _ in sb_items:
        if sb_q and sb_q not in tab_lbl.lower():
            continue
        is_active = active_tab == tab_id and st.session_state["active_view"] == "dashboard"
        if st.button(tab_lbl, key=f"sb_{tab_id}", use_container_width=True, type="primary" if is_active else "secondary"):
            st.session_state["market_tab"] = tab_id
            st.session_state["active_view"] = "dashboard"
            st.rerun()

    st.markdown("<div style='height:18px;'></div>", unsafe_allow_html=True)
    st.markdown('<div class="gsb-lbl">CUENTA</div>', unsafe_allow_html=True)

    is_cfg = st.session_state["active_view"] == "settings"
    if st.button("⚙️ Configuración", key="sb_cfg", use_container_width=True, type="primary" if is_cfg else "secondary"):
        st.session_state["active_view"] = "settings"
        st.rerun()

    is_prof = st.session_state["active_view"] == "profile"
    if st.button("👤 Mi Perfil", key="sb_prof", use_container_width=True, type="primary" if is_prof else "secondary"):
        st.session_state["active_view"] = "profile"
        st.rerun()

    if st.button("🚪 Salir", key="sb_exit", use_container_width=True, type="secondary"):
        st.session_state["user"] = None
        st.rerun()

    _u_ini = "".join([w[0].upper() for w in (user.get("name") or "A").split()[:2]]) or "A"
    st.markdown(
        f"""
        <div class="gsb-user-card">
            <div class="gsb-user-ini">{_u_ini}</div>
            <div style="overflow:hidden;">
                <div style="font-size:0.75rem;font-weight:700;color:#FFFFFF;white-space:nowrap;text-overflow:ellipsis;overflow:hidden;">{user.get('name', 'Usuario')}</div>
                <div style="font-size:0.64rem;color:rgba(255,255,255,0.62);white-space:nowrap;text-overflow:ellipsis;overflow:hidden;">{user.get('email', '')}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# --- CABECERA PRINCIPAL CON EL MONOGRAMA A JUNTO A LA BIENVENIDA ---
if user.get("avatar_b64"):
    top_av = f'<div class="avatar-circle" style="width:34px;height:34px;font-size:1rem;"><img src="data:image/png;base64,{user["avatar_b64"]}" /></div>'
else:
    top_av = f'<div class="avatar-circle" style="width:34px;height:34px;font-size:1rem;">{user.get("avatar", "🦊")}</div>'

_pending_welcome = bool(st.session_state.get("voice_auto", True) and not st.session_state.get("welcome_spoken", False))
if _pending_welcome and active_tab == "Nube":
    st.session_state["welcome_spoken"] = True
    speak_atlas(f"Hola {first_name}, qué gusto verte de nuevo en ATLAS. Tu nube y tus reglas ya están listas.", autoplay=True)

st.markdown(
    f"""
<div class="bento-header-row">
<div style="display:flex;align-items:center;gap:14px;">
{a_logo_64}
<div>
<div class="bento-hello-title">¡Hola, {first_name}!</div>
<div class="bento-hello-sub">ATLAS • Rojas Corporation ({active_tab})</div>
</div>
</div>
<div class="bento-user-pill">
{top_av}
<span style="font-weight:600;font-size:0.86rem;color:{T['text_primary']};">{user['name']}</span>
</div>
</div>
""",
    unsafe_allow_html=True,
)

# --- BARRA DE SESIONES INSTITUCIONALES EN VIVO + ESTILO GLASS PRO ---
_utc_now = datetime.utcnow()
_uh = _utc_now.hour
_sessions = [
    ("🗽 Nueva York", 13 <= _uh < 22),
    ("🇬🇧 Londres", 8 <= _uh < 17),
    ("🇯🇵 Tokio", 0 <= _uh < 9),
    ("🇦🇺 Sídney", (_uh >= 22 or _uh < 7)),
]
_sess_pills = "".join(
    f'<span style="display:inline-flex;align-items:center;gap:5px;padding:3px 10px;border-radius:999px;font-size:0.74rem;font-weight:700;'
    f'background:{"rgba(16,232,138,0.16)" if open_f else "rgba(148,163,184,0.12)"};'
    f'color:{"#10B981" if open_f else T["text_muted"]};'
    f'border:1px solid {"rgba(16,232,138,0.4)" if open_f else "rgba(148,163,184,0.22)"};">'
    f'{"●" if open_f else "○"} {lbl}</span>'
    for lbl, open_f in _sessions
)
st.markdown(
    f"""
<style>
.bento-white-card, .bento-kpi-white, .bento-black-card {{
    transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease !important;
}}
.bento-white-card:hover, .bento-kpi-white:hover {{
    transform: translateY(-2px);
    box-shadow: 0 12px 28px rgba(0,0,0,0.12) !important;
}}
.session-strip {{
    display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;
    background:{T['card_bg']};border:1px solid {T['card_border']};border-radius:14px;
    padding:0.48rem 0.9rem;margin:-0.25rem 0 0.9rem 0;
}}
</style>
<div class="session-strip">
  <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
    <span style="font-size:0.75rem;font-weight:800;color:{T['text_muted']};margin-right:4px;">SESIONES EN VIVO:</span>
    {_sess_pills}
  </div>
  <div style="font-size:0.75rem;font-weight:700;color:{T['text_muted']};">
    🕒 {_utc_now.strftime('%H:%M')} UTC · Motor ATLAS v89 Ultra Sniper
  </div>
</div>
""",
    unsafe_allow_html=True,
)
render_live_market_tape(dark_mode=(st.session_state.get("theme_mode", "Oscuro") == "Oscuro"))


# --- VISTA DE PERFIL ---
if st.session_state["active_view"] == "profile":
    st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
    st.subheader("👤 Mi Perfil y Personalización de Avatar")
    st.write(f"**Nombre:** {user['name']}  |  **Correo:** {user['email']}  |  **Miembro desde:** {user.get('created_at', 'Hoy')}")

    new_name = st.text_input("Editar nombre", value=user["name"])
    new_avatar = st.selectbox(
        "Elige tu avatar",
        options=AVATAR_OPTIONS,
        index=AVATAR_OPTIONS.index(user.get("avatar", "🦊")) if user.get("avatar", "🦊") in AVATAR_OPTIONS else 0,
    )
    uploaded_av = st.file_uploader("O sube tu propia foto de perfil (PNG/JPG)", type=["png", "jpg", "jpeg"])

    col_sv, col_bk = st.columns(2)
    with col_sv:
        if st.button("Guardar cambios", type="primary", use_container_width=True):
            b64_data = user.get("avatar_b64", "")
            if uploaded_av is not None:
                img = Image.open(uploaded_av).convert("RGB")
                img.thumbnail((200, 200))
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                b64_data = base64.b64encode(buf.getvalue()).decode("utf-8")
            update_user_profile(user["email"], new_name, new_avatar, b64_data)
            st.session_state["user"]["name"] = new_name.strip()
            st.session_state["user"]["avatar"] = new_avatar
            st.session_state["user"]["avatar_b64"] = b64_data
            st.success("Perfil actualizado.")
            st.rerun()
    with col_bk:
        if st.button("Volver al Tablero", use_container_width=True):
            st.session_state["active_view"] = "dashboard"
            st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)
    st.stop()


# --- VISTA DE CONFIGURACIÓN ---
if st.session_state["active_view"] == "settings":
    st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
    st.subheader("⚙️ Configuración y Personalización de ATLAS")

    theme_keys = list(ATLAS_THEMES.keys())
    cur_t = st.session_state.get("atlas_theme", "glassy")
    sel_theme = st.selectbox(
        "🎨 Tema y colores de la interfaz",
        options=theme_keys,
        index=theme_keys.index(cur_t) if cur_t in theme_keys else 0,
        format_func=lambda k: ATLAS_THEMES[k]["label"],
    )

    sw = ATLAS_THEMES[sel_theme]
    st.markdown(
        f"""
<div style="display:flex;gap:10px;align-items:center;margin:0.5rem 0 1rem 0;">
<span style="font-size:0.84rem;font-weight:600;">Vista previa:</span>
<span style="width:26px;height:26px;border-radius:50%;background:{sw['main_bg']};border:2px solid {sw['card_border']};display:inline-block;"></span>
<span style="width:26px;height:26px;border-radius:50%;background:{sw['sidebar_bg']};border:2px solid #999;display:inline-block;"></span>
<span style="width:26px;height:26px;border-radius:50%;background:{sw['accent']};display:inline-block;"></span>
</div>
""",
        unsafe_allow_html=True,
    )

    new_voice_auto = st.toggle(
        "🔊 Voz automática (ATLAS habla por sí sola en saludos, escaneos y chat)",
        value=st.session_state.get("voice_auto", True),
    )
    st.session_state["voice_gender"] = st.radio(
        "🎭 Voz de ATLAS",
        options=["Mujer", "Hombre"],
        index=0 if st.session_state.get("voice_gender", "Mujer") == "Mujer" else 1,
        horizontal=True,
        key="settings_voice_gender_radio",
    )
    st.session_state["web_knowledge"] = st.toggle(
        "🌐 Conocimiento universal en vivo (libros del mundo y fuentes abiertas)",
        value=st.session_state.get("web_knowledge", True),
    )

    with st.expander("🔧 Conexiones avanzadas (opcional)", expanded=False):
        st.session_state["elevenlabs_key"] = st.text_input(
            "ElevenLabs (voz personalizada)",
            value=st.session_state.get("elevenlabs_key", _get_secret("ELEVENLABS_API_KEY")),
            type="password",
        )
        st.session_state["gemini_key"] = st.text_input(
            "Gemini (IA multimodal)",
            value=st.session_state.get("gemini_key", _get_secret("GEMINI_API_KEY")),
            type="password",
        )
        st.session_state["perplexity_key"] = st.text_input(
            "Perplexity Sonar (investigación en vivo)",
            value=st.session_state.get("perplexity_key", _get_secret("PERPLEXITY_API_KEY")),
            type="password",
        )

    c_s1, c_s2 = st.columns(2)
    with c_s1:
        if st.button("💾 Guardar ajustes y tema", type="primary", use_container_width=True):
            st.session_state["atlas_theme"] = sel_theme
            st.session_state["theme_manually_picked"] = True
            st.session_state["voice_auto"] = new_voice_auto
            st.session_state["user"]["theme"] = sel_theme
            st.session_state["user"]["voice_auto"] = new_voice_auto
            update_user_preferences(user["email"], sel_theme, new_voice_auto)
            st.success("Personalización guardada.")
            st.rerun()
    with c_s2:
        if st.button("Volver al Tablero", use_container_width=True):
            st.session_state["active_view"] = "dashboard"
            st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)
    st.stop()


# --- FUNCIONES DE DATOS Y GRÁFICOS ---
@st.cache_data(ttl=21600, show_spinner=False)
def cached_global_pairs(futures: bool) -> list[str]:
    return list_all_crypto_pairs(futures=futures)


@st.cache_data(ttl=25, show_spinner=False)
def cached_scan(ticker: str, period: str, interval: str, goal: str):
    df = load_market_data(ticker=ticker, period=period, interval=interval)
    regime = detect_market_regime(df)
    ranking = run_strategy_tournament(df, goal=goal)
    return df, regime, ranking


@st.cache_data(ttl=5, show_spinner=False)
def _cached_live_otc_tick(otc_ticker: str):
    try:
        if otc_ticker.endswith("-USD") or otc_ticker == "GC=F":
            _btk = "PAXG" if otc_ticker == "GC=F" else otc_ticker.replace("-USD", "")
            _sn = fetch_binance_live_snapshot(_btk)
            if _sn and _sn.get("spot_price"):
                return float(_sn["spot_price"])
        elif otc_ticker.endswith("=X") and len(otc_ticker) >= 6:
            _r_fx = requests.get(f"https://open.er-api.com/v6/latest/{otc_ticker[:3]}", timeout=1.5)
            if _r_fx.ok:
                val = float(_r_fx.json().get("rates", {}).get(otc_ticker[3:6], 0) or 0)
                if val > 0:
                    return val
        import yfinance as yf
        _fi = yf.Ticker(otc_ticker).fast_info
        val = float(_fi.get("last_price") or _fi.get("lastPrice") or 0)
        return val if val > 0 else None
    except Exception:
        return None


@st.cache_data(ttl=8, show_spinner=False)
def cached_otc_scan(ticker: str, tf_label: str):
    return load_resampled_intraday(ticker=ticker, tf_label=tf_label)


def render_clean_area_chart(df, ticker: str, sl_price: float | None = None, tp_price: float | None = None):
    sub = df.tail(70).copy()
    sub["EMA20"] = ta.ema(df["Close"], length=20).tail(70)
    sub["EMA50"] = ta.ema(df["Close"], length=50).tail(70)
    t_cfg = ATLAS_THEMES.get(st.session_state.get("atlas_theme", "glassy"), ATLAS_THEMES["crema"])

    fig = go.Figure()
    fig.add_trace(
        go.Candlestick(
            x=sub.index,
            open=sub["Open"],
            high=sub["High"],
            low=sub["Low"],
            close=sub["Close"],
            increasing_line_color="#22C55E",
            increasing_fillcolor="#22C55E",
            decreasing_line_color="#EF4444",
            decreasing_fillcolor="#EF4444",
            name=ticker,
        )
    )
    fig.add_trace(
        go.Scatter(
            x=sub.index,
            y=sub["EMA20"],
            mode="lines",
            line=dict(color="#3B82F6", width=1.6),
            name="EMA 20",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=sub.index,
            y=sub["EMA50"],
            mode="lines",
            line=dict(color="#F59E0B", width=1.5, dash="dot"),
            name="EMA 50",
        )
    )
    if sl_price is not None:
        fig.add_hline(y=sl_price, line_dash="dash", line_color="#EF4444", annotation_text="SL", annotation_position="bottom right")
    if tp_price is not None:
        fig.add_hline(y=tp_price, line_dash="dash", line_color="#22C55E", annotation_text="TP", annotation_position="top right")

    fig.update_layout(
        template=t_cfg["chart_template"],
        paper_bgcolor=t_cfg["chart_bg"],
        plot_bgcolor=t_cfg["chart_bg"],
        margin=dict(l=8, r=8, t=14, b=8),
        height=330,
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="right", x=1),
        xaxis=dict(showgrid=False),
        yaxis=dict(gridcolor=t_cfg["chart_grid"]),
    )
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False, "responsive": True})


def render_ring_gauge(confidence_pct: float):
    val = max(0.0, min(100.0, confidence_pct))
    fig = go.Figure(
        data=[
            go.Pie(
                values=[val, 100 - val],
                hole=0.76,
                marker=dict(colors=["#4ADE80", "#27272A"]),
                textinfo="none",
                hoverinfo="none",
                sort=False,
            )
        ]
    )
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
        margin=dict(l=8, r=8, t=8, b=8),
        height=195,
        annotations=[
            dict(
                text=f"<b>{val:.1f}%</b><br><span style='font-size:11px;color:#9CA3AF'>Confianza</span>",
                x=0.5, y=0.5, font=dict(size=24, color="#FFFFFF"), showarrow=False,
            )
        ],
    )
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False, "responsive": True})


# ==============================================================================
# TAB 1: NUBE (MEMORIA ADAPTATIVA DE ATLAS + ESTUDIO DE VIDEOS)
# ==============================================================================
if active_tab == "Nube":
    memories = get_memories(user["email"], limit=100)
    g_total, g_users, g_wins = get_global_stats()
    global_memories = get_global_memories(limit=15)
    wins = sum(1 for m in memories if m["outcome"] == "Acertó")
    losses = sum(1 for m in memories if m["outcome"] == "Falló")
    total_eval = wins + losses
    acc_pct = (wins / total_eval * 100) if total_eval > 0 else 0.0

    st.markdown(
        f"""
<div class="bento-kpi-grid">
<div class="bento-kpi-white">
<div class="bento-kpi-top"><span class="bento-kpi-lbl">Recuerdos en Nube</span><span class="bento-kpi-ico">☁️</span></div>
<div class="bento-kpi-val">{len(memories)}</div>
<span class="bento-kpi-delta">Memoria activa</span>
</div>
<div class="bento-kpi-white">
<div class="bento-kpi-top"><span class="bento-kpi-lbl">Aciertos Validados</span><span class="bento-kpi-ico">✅</span></div>
<div class="bento-kpi-val">{wins}</div>
<span class="bento-kpi-delta">Aprendizaje real</span>
</div>
<div class="bento-kpi-white">
<div class="bento-kpi-top"><span class="bento-kpi-lbl">Fallos Registrados</span><span class="bento-kpi-ico">⚠️</span></div>
<div class="bento-kpi-val">{losses}</div>
<span class="bento-kpi-delta">Ajuste continuo</span>
</div>
<div class="bento-kpi-white">
<div class="bento-kpi-top"><span class="bento-kpi-lbl">Precisión Aprendida</span><span class="bento-kpi-ico">🧠</span></div>
<div class="bento-kpi-val">{acc_pct:.1f}%</div>
<span class="bento-kpi-delta">Basado en tu feedback</span>
</div>
</div>
""",
        unsafe_allow_html=True,
    )

    col_vid, col_teach = st.columns([1.2, 1.0], gap="medium")

    with col_vid:
        st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
        st.subheader("🎥 Pasar Video para que ATLAS estudie")
        st.caption("Sube cualquier video de trading de cualquier plataforma (TikTok, YouTube, TradingView, IQ Option, Quotex, Pocket Option, Binance, MT4/MT5) o pega un enlace/tema.")

        gemini_key = st.session_state.get("gemini_key") or _get_secret("GEMINI_API_KEY")
        video_file = st.file_uploader(
            "Sube cualquier video de trading (cualquier formato/plataforma)",
            type=["mp4", "mov", "webm", "mkv", "avi", "m4v", "mpeg", "mpg", "3gp", "flv", "wmv", "ts", "ogv", "gif"],
        )
        yt_link = st.text_input("O pega un enlace de YouTube / TikTok / TradingView / notas", placeholder="https://...")

        def _extract_video_keyframes(v_path: str, max_frames: int = 6):
            frames_pil = []
            try:
                import cv2
                cap = cv2.VideoCapture(v_path)
                total_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                if total_f > 0:
                    idxs = np.linspace(0, max(0, total_f - 1), min(max_frames, total_f), dtype=int)
                    for fi in idxs:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, int(fi))
                        ok, frame = cap.read()
                        if ok and frame is not None:
                            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                            pil_im = Image.fromarray(rgb)
                            pil_im.thumbnail((1280, 1280))
                            frames_pil.append(pil_im)
                else:
                    step, idx_f = 0, 0
                    while len(frames_pil) < max_frames:
                        ok, frame = cap.read()
                        if not ok or frame is None:
                            break
                        if idx_f % 30 == 0:
                            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                            pil_im = Image.fromarray(rgb)
                            pil_im.thumbnail((1280, 1280))
                            frames_pil.append(pil_im)
                        idx_f += 1
                cap.release()
            except Exception:
                pass
            if not frames_pil:
                try:
                    import shutil, subprocess as _sp
                    if shutil.which("ffmpeg"):
                        with tempfile.TemporaryDirectory() as td:
                            out_pat = os.path.join(td, "kf_%02d.jpg")
                            _sp.run(
                                ["ffmpeg", "-y", "-i", v_path, "-vf", "fps=1/3,scale=1280:-2", "-frames:v", str(max_frames), out_pat],
                                capture_output=True, timeout=25,
                            )
                            for fn in sorted(os.listdir(td)):
                                if fn.endswith(".jpg"):
                                    frames_pil.append(Image.open(os.path.join(td, fn)).convert("RGB"))
                except Exception:
                    pass
            return frames_pil

        if st.button("🧠 Estudiar y Guardar en Memoria", type="primary", use_container_width=True):
            if video_file is None and not yt_link.strip():
                st.warning("Sube un video o pega un enlace o nota para que Atlas lo guarde.")
            elif not gemini_key:
                tmp_path = None
                try:
                    if video_file is not None:
                        suffix = Path(video_file.name).suffix or ".mp4"
                        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                            tmp.write(video_file.read())
                            tmp_path = tmp.name
                        kfs = _extract_video_keyframes(tmp_path, max_frames=3)
                        if kfs:
                            vis_res = analyze_otc_image(image=kfs[-1], pair_hint="", user_email=user["email"], api_key="")
                            summary_local = (
                                f"Video analizado localmente ({video_file.name}, {len(kfs)} fotogramas clave):\n\n"
                                + vis_res.get("markdown", "")
                            )
                        else:
                            summary_local = f"Video guardado en la Nube de ATLAS: {video_file.name}."
                        title_mem = f"Estudio de video: {video_file.name}"
                    else:
                        title_mem = yt_link.strip()[:80]
                        summary_local = f"Material guardado en la Nube de ATLAS: {title_mem}. Úsalo como referencia activa en tus análisis."
                    add_memory(user["email"], "Estudio Video", title_mem, summary_local, outcome="pendiente")
                    st.success("Material estudiado y guardado en tu Nube.")
                    st.markdown(summary_local)
                finally:
                    if tmp_path and os.path.exists(tmp_path):
                        try:
                            os.unlink(tmp_path)
                        except Exception:
                            pass
            else:
                tmp_path = None
                try:
                    from google import genai
                    import time as _t

                    client = genai.Client(api_key=gemini_key)
                    study_prompt = (
                        "Eres Atlas, una IA de trading institucional que está estudiando este video (de TikTok, YouTube, TradingView, IQ Option, Quotex, Pocket Option, Binance o MetaTrader) para aplicarlo en tus propios análisis.\n"
                        "Extrae en español de forma clara, técnica y accionable:\n"
                        "1. Estrategia, plataforma o patrón principal enseñado.\n"
                        "2. Condiciones exactas de entrada (COMPRA / VENTA), en qué vela entrar y temporalidad.\n"
                        "3. Reglas de gestión de riesgo, Stop Loss / Take Profit o errores que evitar.\n"
                        "4. REGLA_APLICABLE: <escribe en 1 sola frase concreta la regla clave de este video para que ATLAS la aplique automáticamente en Spot, Futuros y OTC>."
                    )
                    with st.spinner("ATLAS está procesando y estudiando el video..."):
                        if video_file is not None:
                            suffix = Path(video_file.name).suffix.lower() or ".mp4"
                            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                                tmp.write(video_file.read())
                                tmp_path = tmp.name
                            title_mem = f"Estudio de video: {video_file.name}"
                            resp_text = ""
                            # 1) Intentar subida directa a Gemini Files (esperando estado ACTIVE)
                            try:
                                uploaded_v = client.files.upload(file=tmp_path)
                                for _ in range(18):
                                    st_name = getattr(getattr(uploaded_v, "state", None), "name", "ACTIVE")
                                    if st_name == "ACTIVE":
                                        break
                                    if st_name == "FAILED":
                                        raise RuntimeError("Video FAILED en procesamiento directo")
                                    _t.sleep(1.5)
                                    uploaded_v = client.files.get(name=uploaded_v.name)
                                resp = client.models.generate_content(
                                    model="gemini-2.5-flash",
                                    contents=[uploaded_v, study_prompt],
                                )
                                resp_text = resp.text or ""
                            except Exception:
                                # 2) Respaldo universal: extraer fotogramas clave de cualquier códec/plataforma
                                kfs = _extract_video_keyframes(tmp_path, max_frames=6)
                                if kfs:
                                    resp = client.models.generate_content(
                                        model="gemini-2.5-flash",
                                        contents=[study_prompt + "\nAnaliza esta secuencia de fotogramas extraídos del video de trading:"] + kfs,
                                    )
                                    resp_text = resp.text or ""
                                else:
                                    raise RuntimeError("No se pudieron leer fotogramas del video. Verifica que el archivo no esté dañado.")
                        else:
                            resp = client.models.generate_content(
                                model="gemini-2.5-flash",
                                contents=f"{study_prompt}\nMaterial / enlace: {yt_link}",
                            )
                            resp_text = resp.text or ""
                            title_mem = f"Estudio: {yt_link[:45]}"

                    add_memory(user["email"], "Estudio Video", title_mem, resp_text, outcome="Aprendido", is_global=True)
                    m_reg = re.search(r"REGLA_APLICABLE:\s*(.+)", resp_text, flags=re.IGNORECASE)
                    if m_reg:
                        add_memory(user["email"], "Regla Usuario", f"Regla de {title_mem[:60]}", m_reg.group(1).strip(), outcome="Activa", is_global=True)
                    st.success("¡Video estudiado, aprendido y activado en el cerebro de ATLAS!")
                    st.markdown(resp_text)
                except ImportError:
                    st.error("Ejecuta `pip install google-genai` en tu terminal.")
                except Exception as exc:
                    st.error(f"Error al estudiar el material: {exc}")
                finally:
                    if tmp_path and os.path.exists(tmp_path):
                        try:
                            os.unlink(tmp_path)
                        except Exception:
                            pass
        st.markdown("</div>", unsafe_allow_html=True)

    with col_teach:
        st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
        st.subheader("📝 Enseñar Regla Directa a ATLAS")
        rule_title = st.text_input("Título de la regla", placeholder="Ej. No entrar contra EMA 50 en 1min")
        rule_body = st.text_area("Qué debe recordar ATLAS", placeholder="Ej. En OTC si la vela tiene mecha larga en resistencia, esperar confirmación.")
        if st.button("Guardar regla en Nube", use_container_width=True):
            if rule_title.strip() and rule_body.strip():
                add_memory(user["email"], "Regla Usuario", rule_title.strip(), rule_body.strip(), outcome="Activa")
                st.success("Regla guardada. ATLAS la usará en sus próximos análisis.")
                st.rerun()
            else:
                st.warning("Completa el título y la descripción de la regla.")
        st.markdown("</div>", unsafe_allow_html=True)

    from core.supabase_store import is_supabase_configured as _is_sb_ok, test_supabase_connection as _test_sb
    _sb_on = _is_sb_ok()
    _sb_real_ok, _sb_real_msg = _test_sb() if _sb_on else (False, "Faltan Secrets")
    with st.expander("💾 Respaldo y Sincronización Permanente de Videos y Reglas", expanded=not _sb_real_ok):
        if _sb_real_ok:
            st.success("🟢 Supabase conectado y verificado: tus videos, reglas, operaciones y cuentas se guardan en la nube permanente.")
        elif _sb_on:
            st.error(f"🔴 Supabase configurado pero con error de conexión: {_sb_real_msg}")
        else:
            st.warning("🟡 Supabase no está configurado en Secrets de Streamlit Cloud. Sin Supabase, al actualizar la app se reinicia el disco temporal; descarga tu respaldo o configura SUPABASE_URL y SUPABASE_KEY en Secrets.")
        _bk_c1, _bk_c2 = st.columns(2)
        with _bk_c1:
            _kb_json = export_knowledge_json(user["email"])
            st.download_button(
                "⬇️ Descargar Respaldo (.json)",
                data=_kb_json,
                file_name="atlas_conocimiento_backup.json",
                mime="application/json",
                use_container_width=True,
            )
        with _bk_c2:
            _up_kb = st.file_uploader("⬆️ Restaurar Respaldo (.json)", type=["json"], key="restore_kb_json", label_visibility="collapsed")
            if _up_kb is not None and st.button("Aplicar Respaldo Ahora", key="btn_apply_kb_json", use_container_width=True):
                try:
                    _n_imp = import_knowledge_json(user["email"], _up_kb.read().decode("utf-8"))
                    st.success(f"¡Restaurados {_n_imp} aprendizajes y videos en ATLAS!")
                    st.rerun()
                except Exception as _ex_imp:
                    st.error(f"No se pudo leer el respaldo: {_ex_imp}")

    st.markdown(
        f'<div class="bento-white-card">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">'
        f'<span style="font-weight:800;font-size:1.05rem;">🌐 Inteligencia Colectiva Global de ATLAS</span>'
        f'<span style="background:rgba(16,232,138,0.14);color:#059669;padding:4px 12px;border-radius:999px;font-weight:700;font-size:0.82rem;">'
        f'{g_total} aprendizajes compartidos · {g_users} cuentas aportando · {g_wins} aciertos validados</span>'
        f'</div>'
        f'<div style="font-size:0.84rem;opacity:0.82;margin-top:4px;">Todo lo que cualquier usuario pregunta, sube o escanea en OTC entrena automáticamente el cerebro global de ATLAS.</div>'
        f'</div>',
        unsafe_allow_html=True,
    )
    with st.expander("🧠 Ver últimos aprendizajes globales de todos los usuarios", expanded=False):
        if not global_memories:
            st.caption("Aún no hay aprendizajes globales registrados.")
        else:
            for gm in global_memories:
                st.markdown(f"- **[{gm['category']}] {gm['title']}** (`{gm['outcome']}`): {gm['content'][:180]}")

    st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
    st.subheader("📒 Registro Permanente de Operaciones (Sin Pérdidas)")
    _trade_ops = get_trade_history(user["email"], limit=20)
    if not _trade_ops:
        st.caption("Aún no hay operaciones registradas. Cada análisis en Spot, Futuros u OTC se guarda automáticamente aquí.")
    else:
        for _op in _trade_ops[:12]:
            _p_info = f" · Entrada `{_op['entry_price']:.6g}` | SL `{_op['stop_loss']:.6g}` | TP `{_op['take_profit']:.6g}`" if _op["entry_price"] else ""
            st.markdown(f"- **[{_op['market_mode']}] {_op['asset']} ({_op['timeframe']})** → `{_op['direction']}` ({_op['confidence']}%){_p_info} · _{_op['created_at']}_")
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
    st.subheader("📚 Historial de Memoria y Aprendizaje")
    if not memories:
        st.info("Aún no hay recuerdos guardados. Escanea cualquier mercado o sube un video para que ATLAS empiece a aprender.")
    else:
        for m in memories[:20]:
            c_m1, c_m2, c_m3 = st.columns([3.5, 0.8, 0.8])
            with c_m1:
                st.markdown(f"**[{m['category']}] {m['title']}** · `{m['outcome']}` · _{m['created_at']}_")
                st.caption(m["content"][:260])
            with c_m2:
                if st.button("✅ Acertó", key=f"win_{m['id']}", use_container_width=True):
                    update_memory_outcome(m["id"], "Acertó")
                    st.rerun()
            with c_m3:
                if st.button("❌ Falló", key=f"los_{m['id']}", use_container_width=True):
                    update_memory_outcome(m["id"], "Falló")
                    st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)


# ==============================================================================
# TAB 2: OTC (PARES + SCRIPTS + ESCÁNER VISUAL + COLOCAR ATLAS EN BRÓKER)
# ==============================================================================
elif active_tab == "OTC":
    if "otc_submode" not in st.session_state:
        st.session_state["otc_submode"] = "pares"

    om1, om2, om3, om4 = st.columns(4, gap="small")
    with om1:
        if st.button(
            "📊 Pares y Temporalidades",
            key="otc_nav_pares",
            use_container_width=True,
            type="primary" if st.session_state["otc_submode"] == "pares" else "secondary",
        ):
            st.session_state["otc_submode"] = "pares"
            st.rerun()
    with om2:
        if st.button(
            "📜 Scripts y Efectividad",
            key="otc_nav_scripts",
            use_container_width=True,
            type="primary" if st.session_state["otc_submode"] == "scripts" else "secondary",
        ):
            st.session_state["otc_submode"] = "scripts"
            st.rerun()
    with om3:
        if st.button(
            "📷 Escáner Visual",
            key="otc_nav_visual",
            use_container_width=True,
            type="primary" if st.session_state["otc_submode"] == "visual" else "secondary",
        ):
            st.session_state["otc_submode"] = "visual"
            st.rerun()
    with om4:
        if st.button(
            "🤖 Colocar ATLAS en Bróker",
            key="otc_nav_broker",
            use_container_width=True,
            type="primary" if st.session_state["otc_submode"] == "broker" else "secondary",
        ):
            st.session_state["otc_submode"] = "broker"
            st.rerun()

    otc_submode = st.session_state["otc_submode"]

    if otc_submode == "pares":
        st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
        b_col, p_col = st.columns([1, 1.4])
        with b_col:
            broker = st.selectbox("Bróker", options=OTC_BROKERS, key="otc_broker")
        with p_col:
            pair_keys = list(OTC_PAIRS.keys()) + ["CUSTOM"]
            sel_pair = st.selectbox(
                f"Par OTC ({len(pair_keys)-1} disponibles)",
                options=pair_keys,
                format_func=lambda k: "Otro (escribir par)" if k == "CUSTOM" else OTC_PAIRS.get(k, k),
                key="otc_pair_sel",
            )

        otc_ticker = (
            st.text_input("Escribe el par exacto", value="EURUSD=X", key="otc_custom_pair").strip().upper()
            if sel_pair == "CUSTOM"
            else sel_pair
        )

        st.markdown(
            """
            <style>
            .otc-pad-lbl{font-size:0.72rem;font-weight:700;letter-spacing:0.08em;text-transform:uppercase;color:#94A3B8;margin:8px 0 4px 2px;}
            .otc-pad-summary{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 10px 0;}
            .otc-pad-chip{background:rgba(15,23,42,0.72);border:1px solid rgba(148,163,184,0.22);border-radius:999px;padding:3px 10px;font-size:0.72rem;font-weight:700;color:#E2E8F0;}
            </style>
            <div class="otc-pad-lbl">⏱️ Temporalidad (Expiración)</div>
            """,
            unsafe_allow_html=True,
        )
        tf_row1 = st.columns(4, gap="small")
        for idx, tf_lbl in enumerate(OTC_TIMEFRAMES[:4]):
            with tf_row1[idx]:
                if st.button(
                    tf_lbl,
                    key=f"tf_btn_{tf_lbl}",
                    use_container_width=True,
                    type="primary" if st.session_state["otc_tf"] == tf_lbl else "secondary",
                ):
                    st.session_state["otc_tf"] = tf_lbl
                    st.rerun()
        tf_row2 = st.columns(4, gap="small")
        for idx, tf_lbl in enumerate(OTC_TIMEFRAMES[4:]):
            with tf_row2[idx]:
                if st.button(
                    tf_lbl,
                    key=f"tf_btn_{tf_lbl}",
                    use_container_width=True,
                    type="primary" if st.session_state["otc_tf"] == tf_lbl else "secondary",
                ):
                    st.session_state["otc_tf"] = tf_lbl
                    st.rerun()

        st.markdown('<div class="otc-pad-lbl">🎯 Enfoque Táctico</div>', unsafe_allow_html=True)
        focus_opts = [
            ("Automático", "⚡ Automático"),
            ("Impulso", "🚀 Impulso"),
            ("Reversión", "🔄 Reversión"),
            ("Ruptura", "💥 Ruptura"),
        ]
        f_row1 = st.columns(2, gap="small")
        for f_idx, (f_val, f_lbl) in enumerate(focus_opts[:2]):
            with f_row1[f_idx]:
                if st.button(
                    f_lbl,
                    key=f"focus_btn_{f_val}",
                    use_container_width=True,
                    type="primary" if st.session_state["otc_focus"] == f_val else "secondary",
                ):
                    st.session_state["otc_focus"] = f_val
                    st.rerun()
        f_row2 = st.columns(2, gap="small")
        for f_idx, (f_val, f_lbl) in enumerate(focus_opts[2:]):
            with f_row2[f_idx]:
                if st.button(
                    f_lbl,
                    key=f"focus_btn_{f_val}",
                    use_container_width=True,
                    type="primary" if st.session_state["otc_focus"] == f_val else "secondary",
                ):
                    st.session_state["otc_focus"] = f_val
                    st.rerun()

        selected_tf = st.session_state["otc_tf"]
        selected_focus = st.session_state["otc_focus"]
        otc_label = OTC_PAIRS.get(otc_ticker, otc_ticker)
        st.markdown(
            f"""
            <div class="otc-pad-summary">
                <span class="otc-pad-chip">🏦 {broker}</span>
                <span class="otc-pad-chip">💱 {otc_label}</span>
                <span class="otc-pad-chip">⏱️ {selected_tf}</span>
                <span class="otc-pad-chip">🎯 {selected_focus}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        def _analyze_otc_df(_df_in: pd.DataFrame, _focus_in: str, _tf_in: str = '1min') -> dict:
            _c = _df_in["Close"].astype(float)
            _o = _df_in["Open"].astype(float)
            _h = _df_in["High"].astype(float)
            _l = _df_in["Low"].astype(float)
            _lp = float(_c.iloc[-1])
            _lo = float(_o.iloc[-1])
            _lh = float(_h.iloc[-1])
            _ll = float(_l.iloc[-1])

            _rsi_s = ta.rsi(_c, length=7)
            _rsi = float(_rsi_s.iloc[-1]) if _rsi_s is not None and not _rsi_s.dropna().empty else 50.0
            _rsi_prev = float(_rsi_s.iloc[-2]) if _rsi_s is not None and len(_rsi_s.dropna()) >= 2 else _rsi
            _e9 = float(ta.ema(_c, length=9).iloc[-1])
            _e21 = float(ta.ema(_c, length=21).iloc[-1])
            _e50 = float(ta.ema(_c, length=50).iloc[-1]) if len(_c) >= 50 else _e21
            _st = ta.stoch(_h, _l, _c, k=5, d=3)
            _stk = float(_st.iloc[-1, 0]) if _st is not None and not _st.dropna().empty else 50.0
            _bb = ta.bbands(_c, length=14, std=2.0)
            _bbl = float(_bb[[c for c in _bb.columns if c.startswith("BBL_")][0]].iloc[-1])
            _bbu = float(_bb[[c for c in _bb.columns if c.startswith("BBU_")][0]].iloc[-1])
            _mc = ta.macd(_c)
            _mch = float(_mc[[c for c in _mc.columns if c.startswith("MACDh_")][0]].iloc[-1]) if _mc is not None and not _mc.dropna().empty else 0.0
            _mch_prev = float(_mc[[c for c in _mc.columns if c.startswith("MACDh_")][0]].iloc[-2]) if _mc is not None and len(_mc.dropna()) >= 2 else _mch
            _adx_df = ta.adx(_h, _l, _c, length=14)
            _adx = float(_adx_df[[c for c in _adx_df.columns if c.startswith("ADX_")][0]].iloc[-1]) if _adx_df is not None and not _adx_df.dropna().empty else 20.0

            _rng = max(1e-9, _lh - _ll)
            _body = abs(_lp - _lo) / _rng
            _lwick = (min(_lo, _lp) - _ll) / _rng
            _uwick = (_lh - max(_lo, _lp)) / _rng
            _is_green_now = _lp > _lo
            _is_red_now = _lp < _lo

            _p12_lo = float(_l.iloc[-13:-1].min()) if len(_l) >= 14 else float(_l.min())
            _p12_hi = float(_h.iloc[-13:-1].max()) if len(_h) >= 14 else float(_h.max())
            _brk_up = _lp > _p12_hi and _is_green_now and _body >= 0.42
            _brk_dn = _lp < _p12_lo and _is_red_now and _body >= 0.42

            _rec = (_c.tail(6) > _o.tail(6)).tolist()
            _flips = sum(1 for i in range(1, len(_rec)) if _rec[i] != _rec[i - 1])
            _dojis = sum(
                1 for idx_d in range(-4, 0)
                if abs(float(_c.iloc[idx_d]) - float(_o.iloc[idx_d])) / max(1e-9, float(_h.iloc[idx_d]) - float(_l.iloc[idx_d])) < 0.20
            ) if len(_c) >= 4 else 0
            _whipsaw = (_lwick + _uwick) >= 0.74 and _body < 0.26
            _serrucho = (_flips >= 5 and _dojis >= 3) or (_dojis >= 4 and _whipsaw)

            _same_bull = len(_rec) >= 4 and all(_rec[-4:])
            _same_bear = len(_rec) >= 4 and not any(_rec[-4:])
            _p10_lo = float(_l.iloc[-11:-1].min()) if len(_l) >= 12 else float(_l.min())
            _p10_hi = float(_h.iloc[-11:-1].max()) if len(_h) >= 12 else float(_h.max())
            _sw_bull = _ll < _p10_lo and _lp > _p10_lo and _lwick >= 0.36
            _sw_bear = _lh > _p10_hi and _lp < _p10_hi and _uwick >= 0.36

            def _eval_mode(_mode: str):
                _bs, _ss = 0.0, 0.0
                _br, _sr = [], []
                if _mode == "Impulso":
                    if _e9 > _e21 and _lp > _e50:
                        _bs += 26; _br.append("tendencia alineada EMA 9/21/50")
                    elif _e9 > _e21 and _lp > _e21:
                        _bs += 16; _br.append("estructura alcista sobre EMA 21")
                    if _e9 < _e21 and _lp < _e50:
                        _ss += 26; _sr.append("tendencia alineada bajo EMA 9/21/50")
                    elif _e9 < _e21 and _lp < _e21:
                        _ss += 16; _sr.append("estructura bajista bajo EMA 21")

                    if 48 <= _rsi <= 65 and _rsi >= _rsi_prev:
                        _bs += 20; _br.append(f"RSI(7) en impulso alcista ({_rsi:.0f})")
                    if 35 <= _rsi <= 52 and _rsi <= _rsi_prev:
                        _ss += 20; _sr.append(f"RSI(7) en impulso bajista ({_rsi:.0f})")

                    if _mch > 0 and _mch >= _mch_prev:
                        _bs += 18; _br.append("MACD acelerando al alza")
                    if _mch < 0 and _mch <= _mch_prev:
                        _ss += 18; _sr.append("MACD acelerando a la baja")

                    if _is_green_now and _body >= 0.42:
                        _bs += 18; _br.append("vela viva compradora sólida")
                    elif _is_red_now and _body >= 0.42:
                        _ss += 18; _sr.append("vela viva vendedora sólida")

                    if _adx >= 20:
                        if _bs > _ss: _bs += 12
                        elif _ss > _bs: _ss += 12
                elif _mode == "Reversión":
                    if _rsi <= 28:
                        _bs += 26; _br.append(f"sobreventa extrema RSI(7)={_rsi:.0f}")
                    if _rsi >= 72:
                        _ss += 26; _sr.append(f"sobrecompra extrema RSI(7)={_rsi:.0f}")

                    if _stk <= 20:
                        _bs += 20; _br.append(f"estocástico en piso ({_stk:.0f})")
                    if _stk >= 80:
                        _ss += 20; _sr.append(f"estocástico en techo ({_stk:.0f})")

                    if _lp <= _bbl * 1.0012:
                        _bs += 20; _br.append("rechazo en banda inferior Bollinger")
                    if _lp >= _bbu * 0.9988:
                        _ss += 20; _sr.append("rechazo en banda superior Bollinger")

                    if _sw_bull or _lwick >= 0.38:
                        _bs += 22; _br.append("mecha fuerte de rechazo comprador")
                    if _sw_bear or _uwick >= 0.38:
                        _ss += 22; _sr.append("mecha fuerte de rechazo vendedor")

                    if _same_bear and _rsi <= 35:
                        _bs += 12; _br.append("agotamiento tras 4 velas rojas")
                    if _same_bull and _rsi >= 65:
                        _ss += 12; _sr.append("agotamiento tras 4 velas verdes")
                else:  # Ruptura
                    if _brk_up:
                        _bs += 34; _br.append("ruptura alcista de resistencia 12V")
                    if _brk_dn:
                        _ss += 34; _sr.append("ruptura bajista de soporte 12V")

                    if _e9 > _e21 and _lp > _e9:
                        _bs += 20; _br.append("alineación alcista EMA 9/21")
                    elif _e9 < _e21 and _lp < _e9:
                        _ss += 20; _sr.append("alineación bajista EMA 9/21")

                    if _mch > 0 and _mch >= _mch_prev:
                        _bs += 18; _br.append("presión MACD positiva")
                    elif _mch < 0 and _mch <= _mch_prev:
                        _ss += 18; _sr.append("presión MACD negativa")

                    if 54 <= _rsi <= 72:
                        _bs += 16; _br.append(f"fuerza compradora RSI {_rsi:.0f}")
                    elif 28 <= _rsi <= 46:
                        _ss += 16; _sr.append(f"fuerza vendedora RSI {_rsi:.0f}")

                    if _adx >= 20:
                        if _bs > _ss: _bs += 12
                        elif _ss > _bs: _ss += 12

                # Regla Anti-Trampa + Sniper v88: nunca comprar sobrecompra extrema ni vender sobreventa extrema en Impulso/Ruptura
                if _is_red_now and _body >= 0.40 and _lwick < 0.28:
                    _bs = max(0.0, _bs - 32)
                if _is_green_now and _body >= 0.40 and _uwick < 0.28:
                    _ss = max(0.0, _ss - 32)
                if _mode in ("Impulso", "Ruptura"):
                    if _rsi >= 73 or _stk >= 88:
                        _bs = max(0.0, _bs - 28)
                    if _rsi <= 27 or _stk <= 12:
                        _ss = max(0.0, _ss - 28)
                if _body < 0.24 and not (_sw_bull or _sw_bear or _lwick >= 0.42 or _uwick >= 0.42):
                    _bs = max(0.0, _bs - 18)
                    _ss = max(0.0, _ss - 18)
                if _tf_in in ("5s", "15s", "30s") and len(_c) >= 12:
                    _e3 = float(ta.ema(_c, length=3).iloc[-1])
                    _e8 = float(ta.ema(_c, length=8).iloc[-1])
                    _rsi5_s = ta.rsi(_c, length=5)
                    _rsi5 = float(_rsi5_s.iloc[-1]) if _rsi5_s is not None and not _rsi5_s.dropna().empty else 50.0
                    _roc3 = ((_lp - float(_c.iloc[-4])) / max(1e-9, float(_c.iloc[-4]))) * 100.0
                    if _e3 > _e8 and _lp > _e3 and _roc3 > 0 and _rsi5 >= 52:
                        _bs += 16; _br.append("micro-impulso 5s EMA 3/8")
                    elif _e3 < _e8 and _lp < _e3 and _roc3 < 0 and _rsi5 <= 48:
                        _ss += 16; _sr.append("micro-impulso 5s EMA 3/8")
                return _bs, _ss, _br, _sr, _mode

            if _focus_in == "Automático":
                _cands = [_eval_mode("Impulso"), _eval_mode("Reversión"), _eval_mode("Ruptura")]
                _best_cand = max(_cands, key=lambda x: max(x[0], x[1]) + abs(x[0] - x[1]) * 0.30)
                bull_s, bear_s, bull_rs, bear_rs, used_mode = _best_cand
            else:
                bull_s, bear_s, bull_rs, bear_rs, used_mode = _eval_mode(_focus_in)

            # --- v97 Ultra Sniper: Confirmación de racha de 3 velas, rechazo de mecha y macro EMA 200 ---
            try:
                _c3_bull = sum(1 for _k in (-3, -2, -1) if len(_c) >= 3 and float(_c.iloc[_k]) > float(_o.iloc[_k]))
                _c3_bear = sum(1 for _k in (-3, -2, -1) if len(_c) >= 3 and float(_c.iloc[_k]) < float(_o.iloc[_k]))
                if _c3_bull == 3 and float(_c.iloc[-1]) > float(_c.iloc[-3]):
                    bull_s += 7.0
                    bull_rs.append("3 velas alcistas seguidas (presión viva)")
                elif _c3_bear == 3 and float(_c.iloc[-1]) < float(_c.iloc[-3]):
                    bear_s += 7.0
                    bear_rs.append("3 velas bajistas seguidas (presión viva)")
                if _lwick >= 0.42 and _body <= 0.36:
                    bull_s += 6.0
                    bull_rs.append("rechazo inferior limpio (Pin Bar alcista)")
                if _uwick >= 0.42 and _body <= 0.36:
                    bear_s += 6.0
                    bear_rs.append("rechazo superior limpio (Pin Bar bajista)")
                if len(_c) >= 120:
                    _e200_v = float(ta.ema(_c, length=200).iloc[-1])
                    if _lp > _e200_v:
                        bull_s += 4.5
                    else:
                        bear_s += 4.5
            except Exception:
                pass

            if _serrucho:
                bull_s = min(bull_s, 40.0)
                bear_s = min(bear_s, 40.0)

            bias_bull = bull_s >= bear_s
            top_s = int(min(96, round(max(bull_s, bear_s))))
            opp_s = int(min(96, round(min(bull_s, bear_s))))

            if bias_bull:
                chk_l = [
                    ("Tendencia EMA 9/21/50", (_e9 > _e21) and (_lp > _e21)),
                    ("Nivel / Ruptura Clave", _brk_up or _sw_bull or (_lp <= _bbl * 1.002)),
                    ("Cuerpo vs Mecha Viva", (_lwick >= 0.34) or (_is_green_now and _body >= 0.40)),
                    ("Momentum RSI(7)/Stoch", (_rsi <= 30) or (48 <= _rsi <= 65 and _rsi >= _rsi_prev) or (_stk <= 22)),
                    ("Filtro Anti-Serrucho", not _serrucho),
                    ("Presión MACD / ADX", (_mch > 0 and _mch >= _mch_prev) and (_adx >= 18)),
                ]
            else:
                chk_l = [
                    ("Tendencia EMA 9/21/50", (_e9 < _e21) and (_lp < _e21)),
                    ("Nivel / Ruptura Clave", _brk_dn or _sw_bear or (_lp >= _bbu * 0.998)),
                    ("Cuerpo vs Mecha Viva", (_uwick >= 0.34) or (_is_red_now and _body >= 0.40)),
                    ("Momentum RSI(7)/Stoch", (_rsi >= 70) or (35 <= _rsi <= 52 and _rsi <= _rsi_prev) or (_stk >= 78)),
                    ("Filtro Anti-Serrucho", not _serrucho),
                    ("Presión MACD / ADX", (_mch < 0 and _mch <= _mch_prev) and (_adx >= 18)),
                ]
            chk_ok = sum(1 for _, ok in chk_l if ok)

            if _serrucho:
                dir_code = "SERRUCHO"
                conf_final = max(22, min(42, top_s))
            elif (top_s >= 54 and top_s >= opp_s + 4) or chk_ok >= 3:
                dir_code = "CALL" if bias_bull else "PUT"
                conf_final = min(96, max(62, top_s + (6 if chk_ok >= 5 else 2)))
            else:
                dir_code = "WAIT"
                conf_final = max(30, min(55, int(top_s * 0.88)))

            _tot_bs = max(1.0, bull_s + bear_s)
            _bull_pct = int(round((bull_s / _tot_bs) * 100))
            _bear_pct = 100 - _bull_pct
            _macro_dir = "Alcista (sobre EMA 50)" if _lp > _e50 else "Bajista (bajo EMA 50)"
            _slope_1m = ((_lp - float(_c.iloc[-3])) / max(1e-9, float(_c.iloc[-3]))) * 100.0 if len(_c) >= 3 else 0.0
            _atr_s = ta.atr(_h, _l, _c, length=14)
            _atr_v = float(_atr_s.iloc[-1]) if _atr_s is not None and not _atr_s.dropna().empty else (_lh - _ll)
            _vol_pct = (_atr_v / max(1e-9, _lp)) * 100.0
            _readings_8 = [
                ("Tendencia EMA", "↑ Alza" if _e9 > _e21 else "↓ Baja", _e9 > _e21),
                ("Momentum RSI", f"{_rsi:.1f} ({'↑' if _rsi >= _rsi_prev else '↓'})", _rsi >= _rsi_prev),
                ("Pendiente 1m", f"{_slope_1m:+.3f}%", _slope_1m >= 0),
                ("Resumen Macro", "↑ Sobre 50" if _lp > _e50 else "↓ Bajo 50", _lp > _e50),
                ("Volatilidad", f"{_vol_pct:.3f}%", _vol_pct >= 0.02),
                ("Vela Actual", "↑ Verde" if _is_green_now else ("↓ Roja" if _is_red_now else "— Doji"), _is_green_now),
                ("Soporte / Res", "↑ Cerca Sup" if abs(_lp - _p12_lo) < abs(_p12_hi - _lp) else "↓ Cerca Res", abs(_lp - _p12_lo) < abs(_p12_hi - _lp)),
                ("Fuerza ADX", f"{_adx:.1f}", _adx >= 18),
            ]

            return {
                "dir": dir_code,
                "conf": conf_final,
                "chk_ok": chk_ok,
                "chk_list": chk_l,
                "used_mode": used_mode,
                "reasons": (bull_rs if bias_bull else bear_rs),
                "bull_reasons": bull_rs,
                "bear_reasons": bear_rs,
                "bull_pct": _bull_pct,
                "bear_pct": _bear_pct,
                "sup_lvl": _p12_lo,
                "res_lvl": _p12_hi,
                "macro_dir": _macro_dir,
                "last_p": _lp,
                "rsi7": _rsi,
                "stoch_k": _stk,
                "adx": _adx,
                "serrucho": _serrucho,
                "readings_8": _readings_8,
            }

        col_ref_btn, col_auto_btn = st.columns([1.2, 1.8])
        with col_ref_btn:
            if st.button("🔄 Analizar Al Instante Ahora", key="otc_instant_refresh", type="primary", use_container_width=True):
                import time as _t_anim
                _st_bar = st.empty()
                for _step_msg in ("1/4 Analizando el mercado...", "2/4 Revisando indicadores...", "3/4 Confirmando tendencia...", "4/4 Calculando señal..."):
                    _st_bar.info(_step_msg)
                    _t_anim.sleep(0.18)
                _st_bar.empty()
                cached_otc_scan.clear()
                _cached_live_otc_tick.clear()
                st.rerun()
        with col_auto_btn:
            st.caption("⚡ Las señales son **al instante** según la hora local de tu dispositivo (no uses hora del servidor).")

        with st.expander("📡 Escáner Rápido OTC (Encontrar Pares con Operación Ahora)", expanded=False):
            st.caption("Escanea en paralelo los principales pares OTC en tu temporalidad actual para ir directo al que tiene 5/6 o 6/6.")
            if st.button("⚡ Buscar Mejores Pares OTC Ahora", key="otc_radar_btn", type="primary", use_container_width=True):
                from concurrent.futures import ThreadPoolExecutor as _OTCTPE
                _otc_radar_syms = [
                    "EURUSD=X", "GBPUSD=X", "USDJPY=X", "AUDUSD=X", "USDCAD=X",
                    "EURGBP=X", "EURJPY=X", "GBPJPY=X", "BTC-USD", "ETH-USD",
                    "SOL-USD", "GC=F", "^GSPC", "^NDX",
                ]
                def _scan_otc_one(_sym: str):
                    try:
                        _d = cached_otc_scan(_sym, selected_tf)
                        _r = _analyze_otc_df(_d, selected_focus, selected_tf)
                        _sig_lbl = "🟢 CALL ▲" if _r["dir"] == "CALL" else ("🔴 PUT ▼" if _r["dir"] == "PUT" else ("⚠️ SERRUCHO" if _r["dir"] == "SERRUCHO" else "⏸️ ESPERAR"))
                        return {
                            "Par": OTC_PAIRS.get(_sym, _sym),
                            "Señal": _sig_lbl,
                            "Enfoque": _r["used_mode"],
                            "Checklist": f"{_r['chk_ok']}/6",
                            "Confianza": _r["conf"],
                            "RSI(7)": round(_r["rsi7"], 1),
                        }
                    except Exception:
                        return None
                with st.spinner(f"Escaneando 14 pares OTC en {selected_tf}..."):
                    with _OTCTPE(max_workers=7) as _pool:
                        _ores = [x for x in _pool.map(_scan_otc_one, _otc_radar_syms) if x is not None]
                if _ores:
                    _odf = pd.DataFrame(_ores).sort_values(by="Confianza", ascending=False)
                    st.dataframe(_odf, use_container_width=True, hide_index=True)

        _sec_iq = _get_secret("IQ_OPTION_SSID")
        _sec_po = _get_secret("POCKET_OPTION_SSID")
        _sec_qx = _get_secret("QUOTEX_SSID")
        _sec_gen = _get_secret("OTC_BROKER_SSID")
        _sec_brk = _get_secret("OTC_FEED_BROKER")

        _candidates = []
        _manual_brk = st.session_state.get("otc_feed_broker", "")
        _manual_ssid = (st.session_state.get("otc_broker_ssid", "") or "").strip()
        if _manual_ssid:
            _candidates.append((_manual_brk or broker, _manual_ssid))
        if "iq" in broker.lower() and _sec_iq:
            _candidates.append(("IQ Option", _sec_iq))
        elif "pocket" in broker.lower() and _sec_po:
            _candidates.append(("Pocket Option", _sec_po))
        elif "quotex" in broker.lower() and _sec_qx:
            _candidates.append(("Quotex", _sec_qx))
        for _b_nm, _b_ss in (
            (_sec_brk or "IQ Option", _sec_gen),
            ("Quotex", _sec_qx),
            ("Pocket Option", _sec_po),
            ("IQ Option", _sec_iq),
        ):
            if _b_ss and not any(c[0] == _b_nm and c[1] == _b_ss for c in _candidates):
                _candidates.append((_b_nm, _b_ss))

        feed_broker = _candidates[0][0] if _candidates else "Quotex"
        otc_ssid = _candidates[0][1] if _candidates else ""

        try:
            broker_feed_msg = ""
            df_otc = pd.DataFrame()
            _from_broker = False
            _tried_errs = []
            with st.spinner(f"ATLAS v97 Ultra Sniper analizando {otc_label} ({selected_tf} · {selected_focus})..."):
                for _cb_name, _cb_ssid in _candidates:
                    _d_try, _m_try = fetch_broker_otc_candles(_cb_name, otc_ticker, selected_tf, _cb_ssid)
                    if _d_try is not None and not _d_try.empty:
                        df_otc = _d_try
                        feed_broker = _cb_name
                        broker_feed_msg = _m_try
                        _from_broker = True
                        break
                    if _m_try:
                        _tried_errs.append(f"{_cb_name}: {_m_try}")
                if not _from_broker and _tried_errs:
                    broker_feed_msg = " · ".join(_tried_errs)
                if not _from_broker:
                    with st.expander("🔌 Renovar / Pegar SSID fresco (IQ Option / Quotex / Pocket Option)", expanded=False):
                        st.caption("Si tu cookie `ssid` en Secrets expiró, pega aquí una nueva para conectar al instante sin reiniciar la app.")
                        _feed_opts = ["Quotex", "IQ Option", "Pocket Option"]
                        _def_idx = next((i for i, b_opt in enumerate(_feed_opts) if b_opt.lower() in broker.lower()), 0)
                        _fc1, _fc2 = st.columns([1, 2])
                        with _fc1:
                            st.selectbox("Bróker", options=_feed_opts, index=_def_idx, key="otc_feed_broker")
                        with _fc2:
                            st.text_input("Nuevo SSID", type="password", key="otc_broker_ssid", placeholder="Pega aquí tu ssid activo...")
                if df_otc is None or df_otc.empty:
                    df_otc = cached_otc_scan(otc_ticker, selected_tf).copy()
                    try:
                        _live_p_otc = _cached_live_otc_tick(otc_ticker)
                        if _live_p_otc and _live_p_otc > 0 and not df_otc.empty:
                            df_otc.iloc[-1, df_otc.columns.get_loc("Close")] = _live_p_otc
                            if _live_p_otc > float(df_otc["High"].iloc[-1]):
                                df_otc.iloc[-1, df_otc.columns.get_loc("High")] = _live_p_otc
                            if _live_p_otc < float(df_otc["Low"].iloc[-1]):
                                df_otc.iloc[-1, df_otc.columns.get_loc("Low")] = _live_p_otc
                    except Exception:
                        pass

            if broker_feed_msg:
                if broker_feed_msg.startswith("✅"):
                    st.success(broker_feed_msg)
                elif not _from_broker:
                    st.warning("🔌 Ningún SSID activo respondió con velas OTC reales (renueva tu cookie en el desplegable de arriba o usa el Escáner Visual).")

            otc_res = _analyze_otc_df(df_otc, selected_focus, selected_tf)
            last_p = otc_res["last_p"]
            rsi7 = otc_res["rsi7"]
            stoch_k = otc_res["stoch_k"]
            chk_list = otc_res["chk_list"]
            checks_passed = otc_res["chk_ok"]
            used_mode = otc_res["used_mode"]
            conf_pct = float(otc_res["conf"])
            reasons_txt = ", ".join(otc_res["reasons"][:3]) if otc_res["reasons"] else "estructura institucional"

            # Usar hora local real de Venezuela (UTC-4) / dispositivo en lugar de UTC del servidor
            from zoneinfo import ZoneInfo
            _now_local = datetime.now(ZoneInfo("America/Caracas"))
            _sec_now = _now_local.second
            if _sec_now <= 20:
                entry_timing_lbl = f"⚡ AL INSTANTE AHORA ({_now_local.strftime('%I:%M %p').lstrip('0')})"
                entry_spoken = "entra al instante ahora mismo"
            else:
                _nxt = (_now_local + timedelta(minutes=1)).replace(second=0)
                entry_timing_lbl = f"⏱️ AL CIERRE :00 ({_nxt.strftime('%I:%M %p').lstrip('0')})"
                entry_spoken = f"entra exacto al segundo cero cero de las {_nxt.strftime('%I:%M %p').lstrip('0')}"

            pair_spoken = OTC_PAIRS.get(otc_ticker, otc_ticker).replace("/", " ")

            if otc_res["dir"] == "SERRUCHO":
                otc_cls = "sig-badge-wait"
                sig_dir_big = "⚠️ GRÁFICO SERRUCHO"
                sig_dir_col = "#FACC15"
                otc_msg = f"⚠️ GRÁFICO SERRUCHO / VOLÁTIL EN {otc_label} ({selected_tf}) — NO OPERAR · Confianza {checks_passed}/6 ({int(conf_pct)}%)"
                panorama_txt = "Velas alternadas con dojis e indecisión extrema. Riesgo alto de trampa."
                mg_rule = "No aplica 1 MG en mercado serrucho. Espera ruptura limpia."
                otc_prefix = f"Hola {first_name}, ATLAS aquí. En " if _pending_welcome else "En "
                if _pending_welcome:
                    st.session_state["welcome_spoken"] = True
                otc_voice = f"{otc_prefix}{pair_spoken} a {selected_tf} detecto gráfico tipo serrucho. No operes este par ahora."
            elif otc_res["dir"] == "CALL":
                otc_cls = "sig-badge-buy"
                sig_dir_big = "COMPRA / CALL ▲"
                sig_dir_col = "#4ADE80"
                otc_msg = f"● COMPRAR / CALL ({otc_label}) · {selected_tf} · {used_mode} • {entry_timing_lbl} · Confianza {checks_passed}/6 ({int(conf_pct)}%)"
                panorama_txt = f"Escenario {used_mode} alcista confirmado ({reasons_txt})."
                mg_rule = "1 MG condicional: solo si la primera vela cierra roja dejando mecha inferior clara de rechazo comprador."
                otc_prefix = f"Hola {first_name}, ATLAS aquí. En " if _pending_welcome else "En "
                if _pending_welcome:
                    st.session_state["welcome_spoken"] = True
                otc_voice = (
                    f"{otc_prefix}{pair_spoken} a {selected_tf} en {used_mode}, compra fuerte con {checks_passed} de 6 confirmaciones y {int(conf_pct)} por ciento, "
                    f"por {reasons_txt}. {entry_spoken}."
                )
            elif otc_res["dir"] == "PUT":
                otc_cls = "sig-badge-sell"
                sig_dir_big = "VENTA / PUT ▼"
                sig_dir_col = "#F87171"
                otc_msg = f"● VENDER / PUT ({otc_label}) · {selected_tf} · {used_mode} • {entry_timing_lbl} · Confianza {checks_passed}/6 ({int(conf_pct)}%)"
                panorama_txt = f"Escenario {used_mode} bajista confirmado ({reasons_txt})."
                mg_rule = "1 MG condicional: solo si la primera vela cierra verde dejando mecha superior clara de rechazo vendedor."
                otc_prefix = f"Hola {first_name}, ATLAS aquí. En " if _pending_welcome else "En "
                if _pending_welcome:
                    st.session_state["welcome_spoken"] = True
                otc_voice = (
                    f"{otc_prefix}{pair_spoken} a {selected_tf} en {used_mode}, venta fuerte con {checks_passed} de 6 confirmaciones y {int(conf_pct)} por ciento, "
                    f"por {reasons_txt}. {entry_spoken}."
                )
            else:
                otc_cls = "sig-badge-wait"
                sig_dir_big = "ESPERAR CONFIRMACIÓN ⏸"
                sig_dir_col = "#FBBF24"
                otc_msg = f"● ESPERAR EN {otc_label} ({selected_tf} · {used_mode}) · Confianza {checks_passed}/6 ({int(conf_pct)}%)"
                _missing_chks = [lbl for lbl, ok in chk_list if not ok]
                _miss_str = ", ".join(_missing_chks[:2]) if _missing_chks else "mayor confluencia"
                panorama_txt = f"Falta confirmar: {_miss_str} (requiere mínimo 5/6 checks para evitar entradas falsas)."
                mg_rule = "Sin señal activa. Mantente fuera hasta ver CALL o PUT 5/6 confirmado."
                otc_prefix = f"Hola {first_name}, ATLAS aquí. En " if _pending_welcome else "En "
                if _pending_welcome:
                    st.session_state["welcome_spoken"] = True
                otc_voice = f"{otc_prefix}{pair_spoken} a {selected_tf} faltan confirmaciones ({checks_passed} de 6). No entres todavía."

            _is_otc_fallback = not _from_broker
            if _is_otc_fallback:
                _tier_lbl, _tier_bg, _tier_col, _tier_tip = "⛔ FEED OTC DESCONECTADO", "rgba(239,68,68,0.22)", "#EF4444", "NO operes con esta señal — precios distintos al bróker"
                _safe_dir_big = "⛔ NO OPERAR (USA ESCÁNER VISUAL)"
                _safe_dir_col = "#EF4444"
                _safe_action = f"🚫 Bloqueado: {feed_broker} no envió velas OTC reales (respaldo de mercado real distinto a tu gráfico)."
                _safe_panorama = "Para operar este par OTC exacto, usa el Escáner Visual compartiendo pantalla o captura de tu bróker."
                _safe_conf_display = "—"
                otc_voice = f"Atención: no hay conexión en vivo con {feed_broker}. No operes {pair_spoken} con esta señal; usa el escáner visual."
            else:
                if conf_pct >= 80 and checks_passed >= 5 and otc_res["dir"] in ("CALL", "PUT"):
                    _tier_lbl, _tier_bg, _tier_col, _tier_tip = "🔥 FUERTE — ENTRAR", "rgba(74,222,128,0.18)", "#4ADE80", "Alta confluencia institucional"
                elif conf_pct >= 66 and checks_passed >= 4 and otc_res["dir"] in ("CALL", "PUT"):
                    _tier_lbl, _tier_bg, _tier_col, _tier_tip = "⚡ MEDIA — PRECAUCIÓN", "rgba(250,204,21,0.16)", "#FACC15", "Entrada moderada / monto reducido"
                else:
                    _tier_lbl, _tier_bg, _tier_col, _tier_tip = "⏭️ DÉBIL — SALTAR / REFRESCAR", "rgba(248,113,113,0.16)", "#F87171", "Usa Refrescar para esperar una señal Fuerte"
                _safe_dir_big = sig_dir_big
                _safe_dir_col = sig_dir_col
                _safe_action = (
                    f"⚡ Abrir COMPRA por {selected_tf} en {broker}" if otc_res["dir"] == "CALL"
                    else (f"⚡ Abrir VENTA por {selected_tf} en {broker}" if otc_res["dir"] == "PUT" else "⏸️ Esperando confirmación limpia")
                ) + f" · {_tier_tip}"
                _safe_panorama = panorama_txt
                _safe_conf_display = f"{int(conf_pct)}%"

            c_otc_l, c_otc_r = st.columns([2.1, 1.0], gap="medium")
            with c_otc_l:
                # Tarjeta Pro estilo Terminal de Señales Web con bloqueo de seguridad anti-desfase OTC
                st.markdown(
                    f"""
                    <div style="background:linear-gradient(135deg,#0B1120,#111827);border:1.5px solid {_tier_col}88;border-radius:16px;padding:14px 18px;margin-bottom:8px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;box-shadow:0 10px 28px rgba(0,0,0,0.34);">
                        <div>
                            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                                <span style="font-size:11px;color:#94A3B8;text-transform:uppercase;letter-spacing:.06em;">{OTC_PAIRS.get(otc_ticker, otc_ticker)} · {selected_tf} · Enfoque {used_mode}</span>
                                <span style="background:{_tier_bg};color:{_tier_col};border:1px solid {_tier_col}88;border-radius:999px;padding:2px 9px;font-size:10.5px;font-weight:800;letter-spacing:.04em;">{_tier_lbl}</span>
                            </div>
                            <div style="font-size:22px;font-weight:900;color:{_safe_dir_col};letter-spacing:-0.01em;margin-top:4px;">{_safe_dir_big}</div>
                            <div style="font-size:12.5px;font-weight:700;color:#F8FAFC;margin-top:3px;">{_safe_action}</div>
                            <div style="font-size:11.5px;color:#CBD5E1;margin-top:2px;">{_safe_panorama}</div>
                        </div>
                        <div style="text-align:right;">
                            <div style="font-size:11px;color:#94A3B8;">{"Sin feed bróker" if _is_otc_fallback else f"Confianza {checks_passed}/6"}</div>
                            <div style="font-size:26px;font-weight:900;color:{_tier_col};">{_safe_conf_display}</div>
                            <div style="font-size:11px;color:{'#EF4444' if _is_otc_fallback else '#4ADE80'};font-weight:700;">{"⚠️ USA ESCÁNER VISUAL" if _is_otc_fallback else entry_timing_lbl}</div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if st.button("🔄 Refrescar señal ahora (saltar si está Débil)", key="otc_quick_refresh_tier", use_container_width=True):
                    st.cache_data.clear()
                    st.rerun()
                _bp = otc_res["bull_pct"]
                _sp = otc_res["bear_pct"]
                _br_txt = " · ".join(otc_res["bull_reasons"][:2]) if otc_res["bull_reasons"] else "Sin fuerza compradora clara"
                _sr_txt = " · ".join(otc_res["bear_reasons"][:2]) if otc_res["bear_reasons"] else "Sin fuerza vendedora clara"
                st.markdown(
                    f"""
                    <div style="background:#0F172A;border:1px solid rgba(148,163,184,0.22);border-radius:12px;padding:10px 14px;margin-bottom:6px;">
                        <div style="display:flex;justify-content:space-between;font-size:12px;font-weight:800;margin-bottom:5px;">
                            <span style="color:#4ADE80;">▲ ALZA (CALL): {_bp}%</span>
                            <span style="color:#94A3B8;font-size:11px;">Macro: {otc_res['macro_dir']}</span>
                            <span style="color:#F87171;">▼ BAJA (PUT): {_sp}%</span>
                        </div>
                        <div style="display:flex;height:8px;border-radius:999px;overflow:hidden;background:#1E293B;margin-bottom:7px;">
                            <div style="width:{_bp}%;background:linear-gradient(90deg,#16A34A,#4ADE80);"></div>
                            <div style="width:{_sp}%;background:linear-gradient(90deg,#F87171,#DC2626);"></div>
                        </div>
                        <div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;font-size:11px;color:#CBD5E1;">
                            <div><b style="color:#4ADE80;">A favor Alza:</b> {_br_txt}</div>
                            <div><b style="color:#F87171;">A favor Baja:</b> {_sr_txt}</div>
                        </div>
                        <div style="margin-top:5px;font-size:11px;color:#94A3B8;">
                            🛡️ <b>Soporte 12V:</b> {otc_res['sup_lvl']:,.5f} &nbsp;|&nbsp; 🧱 <b>Resistencia 12V:</b> {otc_res['res_lvl']:,.5f}
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                _r8_cards = "".join(
                    f'<div style="background:#1E293B;border:1px solid rgba(148,163,184,0.16);border-radius:9px;padding:6px 8px;">'
                    f'<div style="font-size:10px;color:#94A3B8;">{r_lbl}</div>'
                    f'<div style="font-size:12px;font-weight:800;color:{"#4ADE80" if r_ok else "#F87171"};margin-top:1px;">{r_val}</div>'
                    f'</div>'
                    for r_lbl, r_val, r_ok in otc_res.get("readings_8", [])
                )
                if _r8_cards:
                    st.markdown(
                        f'<div style="margin-bottom:6px;"><div style="font-size:11px;color:#94A3B8;font-weight:700;margin-bottom:4px;">Lecturas en Tiempo Real (8 de 8)</div>'
                        f'<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px;">{_r8_cards}</div></div>',
                        unsafe_allow_html=True,
                    )
                # Reloj en vivo sincronizado al segundo :00
                components.html(
                    f"""
                    <div id="otc-timer-box" style="font-family:Inter,system-ui,sans-serif;background:linear-gradient(90deg,#0f172a,#1e293b);border:1px solid rgba(74,222,128,0.35);border-radius:12px;padding:10px 14px;display:flex;align-items:center;justify-content:space-between;color:#f8fafc;margin:4px 0;">
                        <div>
                            <div style="font-size:11px;color:#94a3b8;text-transform:uppercase;letter-spacing:.05em;">Sincronización de Vela (:00) · Exp {selected_tf}</div>
                            <div id="otc-timer-msg" style="font-size:14px;font-weight:700;color:#4ade80;margin-top:2px;">Calculando segundo exacto...</div>
                        </div>
                        <div id="otc-timer-sec" style="font-size:22px;font-weight:800;font-variant-numeric:tabular-nums;background:#020617;padding:6px 12px;border-radius:8px;border:1px solid rgba(255,255,255,0.12);">--s</div>
                    </div>
                    <script>
                    (function(){{
                        function tick(){{
                            var now = new Date();
                            var s = now.getSeconds();
                            var tfStr = "{selected_tf}";
                            var step = tfStr === "5s" ? 5 : (tfStr === "15s" ? 15 : (tfStr === "30s" ? 30 : 60));
                            var rem = (step - (s % step)) % step;
                            var secEl = document.getElementById('otc-timer-sec');
                            var msgEl = document.getElementById('otc-timer-msg');
                            var boxEl = document.getElementById('otc-timer-box');
                            if(!secEl || !msgEl) return;
                            if(s <= 2){{
                                secEl.textContent = ":00!";
                                secEl.style.color = "#020617";
                                secEl.style.background = "#4ade80";
                                msgEl.textContent = "🚀 ¡ENTRAR AHORA EN APERTURA (:00)!";
                                msgEl.style.color = "#4ade80";
                                boxEl.style.borderColor = "#4ade80";
                            }} else if(rem <= 5){{
                                secEl.textContent = rem + "s";
                                secEl.style.color = "#facc15";
                                secEl.style.background = "#020617";
                                msgEl.textContent = "⏳ ¡Prepárate! Entrada exacta en " + rem + "...";
                                msgEl.style.color = "#facc15";
                                boxEl.style.borderColor = "#facc15";
                            }} else {{
                                secEl.textContent = rem + "s";
                                secEl.style.color = "#f8fafc";
                                secEl.style.background = "#020617";
                                msgEl.textContent = "Esperando cierre de vela hacia :00";
                                msgEl.style.color = "#94a3b8";
                                boxEl.style.borderColor = "rgba(74,222,128,0.28)";
                            }}
                        }}
                        tick();
                        setInterval(tick, 250);
                    }})();
                    </script>
                    """,
                    height=74,
                )
                render_live_asset_widget(ticker=otc_ticker, initial_price=float(df_otc["Close"].iloc[-1]), dark_mode=(st.session_state.get("theme_mode", "Oscuro") == "Oscuro"), display_name=otc_label)
                render_clean_area_chart(df_otc, f"{otc_label} ({selected_tf})")
            with c_otc_r:
                st.markdown('<div class="bento-black-card">', unsafe_allow_html=True)
                st.markdown(f"**Confianza {checks_passed}/6 · {selected_tf}**")
                render_ring_gauge(conf_pct)
                chk_rows_html = "".join(
                    f'<div style="display:flex;justify-content:space-between;align-items:center;padding:0.22rem 0.15rem;border-bottom:1px solid rgba(255,255,255,0.06);">'
                    f'<span style="color:#CBD5E1;font-size:0.76rem;">{lbl}</span>'
                    f'<span style="font-size:0.80rem;font-weight:700;color:{"#4ADE80" if ok else "#F87171"};">{"✓ OK" if ok else "✕ NO"}</span>'
                    f'</div>'
                    for lbl, ok in chk_list
                )
                st.markdown(
                    f"""
<div style="margin-top:0.35rem;margin-bottom:0.45rem;">{chk_rows_html}</div>
<div style="display:flex;justify-content:space-between;padding:0.30rem 0.2rem;border-top:1px solid rgba(255,255,255,0.12);">
<span style="color:#9CA3AF;font-size:0.78rem;">Precio</span>
<span style="color:#FFFFFF;font-weight:700;font-size:0.82rem;">{last_p:,.5f}</span>
</div>
<div style="display:flex;justify-content:space-between;padding:0.20rem 0.2rem;">
<span style="color:#9CA3AF;font-size:0.78rem;">RSI(7) / Stoch</span>
<span style="color:#4ADE80;font-weight:700;font-size:0.82rem;">{rsi7:.1f} / {stoch_k:.0f}</span>
</div>
<div style="margin-top:0.45rem;padding:0.45rem;border-radius:8px;background:rgba(255,255,255,0.05);font-size:0.74rem;color:#CBD5E1;line-height:1.35;">
<b>1 MG:</b> {mg_rule}
</div>
""",
                    unsafe_allow_html=True,
                )
                st.markdown("</div>", unsafe_allow_html=True)

            manual_otc = st.button("🔊 Escuchar entrada OTC de Atlas", use_container_width=True)
            _photo_or_live_active = (st.session_state.get("otc_live_uploader") is not None) or bool(st.session_state.get("otc_last_analysis"))
            if manual_otc or (st.session_state.get("voice_auto") and not _photo_or_live_active):
                speak_atlas(otc_voice, autoplay=True, force=manual_otc)

            if st.button("☁️ Guardar este análisis OTC en la Nube", use_container_width=True):
                add_memory(user["email"], f"OTC {broker}", f"{otc_ticker} ({selected_tf} · {used_mode})", otc_msg, outcome="pendiente")
                st.success("Guardado en tu Nube para que ATLAS aprenda de este resultado.")

        except Exception as exc:
            st.error(f"No se pudo escanear {otc_ticker} en {selected_tf}: {exc}")

        st.markdown("</div>", unsafe_allow_html=True)

    elif otc_submode == "scripts":
        st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
        st.subheader("📜 Scripts Listos + Efectividad Real por Estrategia")
        st.caption("Elige tu plataforma, revisa la efectividad calculada sobre el par y tiempo elegidos, y copia el script con un clic.")

        plat_col, exp_col = st.columns([1.4, 1.0])
        with plat_col:
            platform = st.selectbox(
                "Plataforma compatible",
                options=["IQ Option (Lua / QuadCode)", "TradingView (Pine Script v5)"],
                key="otc_script_platform",
            )
        with exp_col:
            exp_candles = st.selectbox("Expiración (velas)", options=[1, 2, 3], index=0, key="otc_exp_candles")

        cur_pair = st.session_state.get("otc_pair_sel", "EURUSD=X")
        if cur_pair == "CUSTOM":
            cur_pair = st.session_state.get("otc_custom_pair", "EURUSD=X").strip().upper()
        cur_tf = st.session_state.get("otc_tf", "1min")

        try:
            df_scr = cached_otc_scan(cur_pair, cur_tf)
            strat_evals = evaluate_otc_strategies(df_scr, expiry_candles=exp_candles)

            st.markdown(f"**Efectividad medida en `{cur_pair}` ({cur_tf}, expiración {exp_candles} vela/s):**")
            for item in strat_evals:
                badge_color = "#DCFCE7;color:#166534" if item["win_rate"] >= 70 else ("#FEF9C3;color:#854D0E" if item["win_rate"] >= 58 else "#F3F4F6;color:#374151")
                st.markdown(
                    f"""
<div style="display:flex;justify-content:space-between;align-items:center;padding:0.6rem 0.9rem;border:1px solid #E5E7EB;border-radius:12px;margin-bottom:0.45rem;background:#FAFAFA;">
<div>
<div style="font-weight:700;color:#111827;font-size:0.94rem;">{item['name']}</div>
<div style="color:#6B7280;font-size:0.78rem;">{item['desc']} · {item['wins']}/{item['total']} aciertos</div>
</div>
<div style="text-align:right;">
<span style="background:{badge_color};padding:0.25rem 0.7rem;border-radius:999px;font-weight:800;font-size:0.86rem;">
{item['win_rate']:.1f}% ({item['rating']})
</span>
</div>
</div>
""",
                    unsafe_allow_html=True,
                )

            chosen_strat = st.selectbox(
                "Elige la estrategia para copiar su script",
                options=[s["key"] for s in strat_evals],
                format_func=lambda k: next(f"{s['name']} — {s['win_rate']:.1f}% efectividad" for s in strat_evals if s["key"] == k),
                key="otc_chosen_script_key",
            )
            code_str = get_script_code(chosen_strat, platform)
            lang = "lua" if "IQ Option" in platform else "pine"
            st.code(code_str, language=lang)

        except Exception as exc:
            st.error(f"No se pudieron evaluar las estrategias en {cur_pair}: {exc}")

        st.markdown("</div>", unsafe_allow_html=True)

    else:
        is_broker_mode = (otc_submode == "broker")
        st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
        if is_broker_mode:
            st.subheader("🤖 Colocar ATLAS en Bróker (Monitoreo Automático en Tiempo Real)")
            st.caption(
                "Conecta la pestaña de tu bróker (IQ Option, Quotex, Pocket Option, Binomo) una sola vez. "
                "ATLAS observará el gráfico automáticamente cada pocos segundos, abrirá una ventana flotante sobre tu bróker y te avisará por voz cuando vea una entrada >= 75%."
            )
        else:
            st.subheader("Escáner Visual OTC Detallado")
            st.caption("Sube una captura, usa tu cámara o comparte tu pantalla en vivo: ATLAS detecta la moneda, si HAY o NO HAY operación, las posibles entradas exactas y aprende de cada análisis en la Nube Global.")

        api_key = st.session_state.get("gemini_key") or _get_secret("GEMINI_API_KEY")
        otc_q_hint = st.text_input(
            "Pregunta o par opcional (ej. ¿Ves una operación en EUR/USD OTC?)",
            placeholder="Opcional: ej. ¿Ves una operación en EUR/USD OTC?",
            key="otc_vision_q",
        )

        # Bridge uploader siempre presente para que Pantalla en Vivo y Colocar ATLAS en Bróker envíen capturas automáticas
        if is_broker_mode:
            interval_sec = st.select_slider(
                "Frecuencia de análisis automático en tiempo real (segundos)",
                options=[8, 12, 15, 20, 30],
                value=12,
                key="otc_broker_interval",
            )
            uploaded = st.file_uploader(
                "Puente en tiempo real (auto-recibe capturas del bróker)",
                type=["png", "jpg", "jpeg", "webp"],
                key="otc_live_uploader",
            )
            camera_img = None
            last_res_hud = st.session_state.get("otc_last_hud", {"pair": "Esperando gráfico", "signal": "ESPERAR", "confidence": 0})
            hud_pair = str(last_res_hud.get("pair", "Esperando"))[:24].replace("'", "")
            hud_sig = str(last_res_hud.get("signal", "ESPERAR")).replace("'", "")
            hud_conf = int(last_res_hud.get("confidence", 0))

            broker_html = f"""
            <div style="background:linear-gradient(155deg,#0B0F1A,#111827);border:1px solid rgba(56,189,248,0.40);border-radius:18px;padding:14px;color:#F8FAFC;font-family:Inter,sans-serif;">
              <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:10px;">
                <button id="bk_start" onclick="startBrokerIntegration()" style="background:linear-gradient(135deg,#10E88A,#059669);color:#042F1E;border:none;border-radius:10px;padding:9px 16px;font-weight:800;cursor:pointer;">🤖 Conectar y Colocar ATLAS en Bróker</button>
                <button id="bk_pip" onclick="openFloatingHud()" style="background:#2563EB;color:#fff;border:none;border-radius:10px;padding:9px 14px;font-weight:700;cursor:pointer;">🫧 Mostrar Burbuja Flotante de ATLAS</button>
                <button id="bk_stop" onclick="stopBrokerIntegration()" style="background:#1E293B;color:#F87171;border:1px solid rgba(248,113,113,0.4);border-radius:10px;padding:9px 14px;font-weight:700;cursor:pointer;">⏹️ Cerrar ATLAS del Bróker</button>
              </div>
              <div id="bk_status" style="font-size:12.5px;color:#93C5FD;margin-bottom:8px;">Pulsa "Conectar y Colocar ATLAS en Bróker" y elige la pestaña de tu bróker. ATLAS abrirá su burbuja flotante y seguirá analizando hasta que tú la cierres.</div>
              <div style="display:grid;grid-template-columns:1.1fr 0.9fr;gap:10px;align-items:center;">
                <video id="bk_vid" autoplay playsinline muted style="width:100%;max-height:220px;background:#020617;border-radius:10px;object-fit:contain;display:none;"></video>
                <canvas id="bk_hud_cv" width="420" height="240" style="width:100%;border-radius:14px;border:1px solid rgba(56,189,248,0.28);background:#05070E;"></canvas>
              </div>
              <canvas id="bk_cap_cv" style="display:none;"></canvas>
            </div>
            <script>
            const P = window.parent;
            const INTERVAL_MS = {int(interval_sec) * 1000};
            const bkVid = document.getElementById("bk_vid");
            const bkCap = document.getElementById("bk_cap_cv");
            const bkHud = document.getElementById("bk_hud_cv");
            const bkSt = document.getElementById("bk_status");

            if (!P.__atlasBroker) {{
              P.__atlasBroker = {{
                running: false,
                stream: null,
                timer: null,
                nextCapAt: 0,
                pipVideo: null,
                pipCanvas: null,
                hud: {{ pair: "{hud_pair}", signal: "{hud_sig}", conf: {hud_conf} }},
                pts: (() => {{
                  const arr = [], ga = Math.PI * (3 - Math.sqrt(5));
                  for (let i = 0; i < 140; i++) {{
                    const y = 1 - (i / 139) * 2, r = Math.sqrt(Math.max(0, 1 - y * y)), th = ga * i;
                    arr.push({{ x: Math.cos(th) * r, y: y, z: Math.sin(th) * r }});
                  }}
                  return arr;
                }})()
              }};
            }}
            const B = P.__atlasBroker;
            B.hud = {{ pair: "{hud_pair}", signal: "{hud_sig}", conf: {hud_conf} }};

            function renderSphereBubble(ctx, w, h, ph) {{
              ctx.fillStyle = "#05070E";
              ctx.fillRect(0, 0, w, h);

              const sig = (B.hud.signal || "ESPERAR").toUpperCase();
              const sigColor = sig === "COMPRA" ? "#10E88A" : (sig === "VENTA" ? "#F87171" : "#38BDF8");
              const cx = 92, cy = h / 2;
              const g = ctx.createRadialGradient(cx, cy, 8, cx, cy, 86);
              g.addColorStop(0, sig === "COMPRA" ? "rgba(16,232,138,0.28)" : (sig === "VENTA" ? "rgba(248,113,113,0.28)" : "rgba(56,189,248,0.26)"));
              g.addColorStop(1, "rgba(5,7,14,0)");
              ctx.fillStyle = g;
              ctx.beginPath(); ctx.arc(cx, cy, 86, 0, Math.PI * 2); ctx.fill();

              const bars = 44, eqR = 54;
              for (let i = 0; i < bars; i++) {{
                const ang = (i / bars) * Math.PI * 2 - Math.PI / 2;
                const bv = 0.2 + 0.35 * Math.abs(Math.sin(ph * 2.2 + i * 0.4));
                const spk = 4 + bv * 11;
                ctx.strokeStyle = sigColor;
                ctx.globalAlpha = 0.35 + bv * 0.55;
                ctx.lineWidth = 1.6;
                ctx.beginPath();
                ctx.moveTo(cx + Math.cos(ang) * eqR, cy + Math.sin(ang) * eqR);
                ctx.lineTo(cx + Math.cos(ang) * (eqR + spk), cy + Math.sin(ang) * (eqR + spk));
                ctx.stroke();
              }}
              ctx.globalAlpha = 1;

              const sr = 38, ry = ph * 0.8, rx = Math.sin(ph * 0.45) * 0.3;
              const cy2 = Math.cos(ry), sy2 = Math.sin(ry), cx2 = Math.cos(rx), sx2 = Math.sin(rx);
              for (const pt of B.pts) {{
                const x1 = pt.x * cy2 - pt.z * sy2, z1 = pt.x * sy2 + pt.z * cy2;
                const y2 = pt.y * cx2 - z1 * sx2, z2 = pt.y * sx2 + z1 * cx2;
                const d = (z2 + 1.2) / 2.2;
                ctx.fillStyle = `rgba(248,250,252,${{(0.20 + d * 0.78).toFixed(2)}})`;
                ctx.beginPath(); ctx.arc(cx + x1 * sr, cy + y2 * sr, 0.9 + d * 1.2, 0, Math.PI * 2); ctx.fill();
              }}

              const rx0 = 178;
              ctx.fillStyle = "#38BDF8";
              ctx.font = "bold 12px Inter, sans-serif";
              ctx.fillText("ATLAS EN BRÓKER · VIVO", rx0, 38);

              ctx.fillStyle = "#CBD5E1";
              ctx.font = "13px Inter, sans-serif";
              ctx.fillText(String(B.hud.pair || "Escaneando...").slice(0, 22), rx0, 68);

              ctx.fillStyle = sigColor;
              ctx.font = "bold 26px Inter, sans-serif";
              const conf = Number(B.hud.conf || 0);
              ctx.fillText(sig + (conf > 0 ? " " + conf + "%" : ""), rx0, 110);

              const secLeft = B.running ? Math.max(0, Math.ceil((B.nextCapAt - Date.now()) / 1000)) : 0;
              ctx.fillStyle = "#94A3B8";
              ctx.font = "12px Inter, sans-serif";
              ctx.fillText(B.running ? ("Auto-análisis en: " + secLeft + "s") : "Listo para conectar", rx0, 148);

              ctx.fillStyle = "rgba(255,255,255,0.10)";
              ctx.fillRect(rx0, 166, w - rx0 - 18, 7);
              const pct = B.running ? Math.max(0, Math.min(1, 1 - (secLeft * 1000 / INTERVAL_MS))) : 0;
              ctx.fillStyle = sigColor;
              ctx.fillRect(rx0, 166, (w - rx0 - 18) * pct, 7);
            }}

            function startSphereLoop() {{
              if (B.localAnim) cancelAnimationFrame(B.localAnim);
              let ph = 0;
              function step() {{
                ph += 0.04;
                try {{
                  renderSphereBubble(bkHud.getContext("2d"), bkHud.width, bkHud.height, ph);
                  if (B.pipCanvas) {{
                    renderSphereBubble(B.pipCanvas.getContext("2d"), B.pipCanvas.width, B.pipCanvas.height, ph);
                  }}
                }} catch (e) {{}}
                B.localAnim = requestAnimationFrame(step);
              }}
              step();
            }}
            startSphereLoop();

            function pushBrokerCapture() {{
              if (!B.running || !B.stream) return;
              const v = bkVid.videoWidth ? bkVid : B.bgVid;
              if (!v || !v.videoWidth || !v.videoHeight) return;
              const sc = Math.min(1, 1280 / v.videoWidth);
              bkCap.width = Math.round(v.videoWidth * sc);
              bkCap.height = Math.round(v.videoHeight * sc);
              bkCap.getContext("2d").drawImage(v, 0, 0, bkCap.width, bkCap.height);
              bkCap.toBlob((blob) => {{
                if (!blob) return;
                const file = new File([blob], "pantalla_en_vivo_" + Date.now() + ".jpg", {{ type: "image/jpeg" }});
                try {{
                  const inputs = P.document.querySelectorAll('input[type="file"]');
                  let target = null;
                  for (const inp of inputs) {{
                    if (inp.accept && (inp.accept.includes("jpg") || inp.accept.includes("png"))) target = inp;
                  }}
                  if (target) {{
                    const dt = new DataTransfer();
                    dt.items.add(file);
                    target.files = dt.files;
                    target.dispatchEvent(new Event("change", {{ bubbles: true }}));
                    bkSt.textContent = "🟢 ATLAS integrada en tu bróker (burbuja activa hasta que tú la cierres).";
                  }}
                }} catch (e) {{}}
              }}, "image/jpeg", 0.88);
            }}

            window.openFloatingHud = async function() {{
              try {{
                if (!B.pipCanvas) {{
                  B.pipCanvas = P.document.createElement("canvas");
                  B.pipCanvas.width = 420;
                  B.pipCanvas.height = 240;
                }}
                if (!B.pipVideo) {{
                  B.pipVideo = P.document.createElement("video");
                  B.pipVideo.autoplay = true;
                  B.pipVideo.muted = true;
                  B.pipVideo.playsInline = true;
                  B.pipVideo.style.cssText = "position:fixed;width:2px;height:2px;bottom:0;right:0;opacity:0.01;pointer-events:none;z-index:-1;";
                  P.document.body.appendChild(B.pipVideo);
                }}
                if (!B.pipVideo.srcObject && B.pipCanvas.captureStream) {{
                  B.pipVideo.srcObject = B.pipCanvas.captureStream(15);
                  await B.pipVideo.play();
                }}
                if (B.pipVideo.requestPictureInPicture && P.document.pictureInPictureElement !== B.pipVideo) {{
                  await B.pipVideo.requestPictureInPicture();
                  bkSt.textContent = "🫧 Burbuja flotante de ATLAS fijada sobre tu bróker. Puedes cambiar a la pestaña del bróker.";
                }}
              }} catch (e) {{
                bkSt.textContent = "ℹ️ Toca '🫧 Mostrar Burbuja Flotante de ATLAS' si tu navegador pide un clic directo.";
              }}
            }};

            window.startBrokerIntegration = async function() {{
              try {{
                if (B.stream) {{
                  B.stream.getTracks().forEach(t => t.stop());
                }}
                B.stream = await navigator.mediaDevices.getDisplayMedia({{ video: {{ cursor: "never" }}, audio: false }});
                B.running = true;
                if (!B.bgVid) {{
                  B.bgVid = P.document.createElement("video");
                  B.bgVid.autoplay = true;
                  B.bgVid.muted = true;
                  B.bgVid.playsInline = true;
                  B.bgVid.style.cssText = "position:fixed;width:2px;height:2px;opacity:0.01;pointer-events:none;";
                  P.document.body.appendChild(B.bgVid);
                }}
                B.bgVid.srcObject = B.stream;
                await B.bgVid.play();
                bkVid.srcObject = B.stream;
                bkVid.style.display = "block";
                B.nextCapAt = Date.now() + 1500;
                if (B.timer) P.clearInterval(B.timer);
                setTimeout(pushBrokerCapture, 1000);
                B.timer = P.setInterval(() => {{
                  if (!B.running) return;
                  B.nextCapAt = Date.now() + INTERVAL_MS;
                  pushBrokerCapture();
                }}, INTERVAL_MS);
                B.nextCapAt = Date.now() + INTERVAL_MS;
                B.stream.getVideoTracks()[0].onended = window.stopBrokerIntegration;
                await window.openFloatingHud();
              }} catch (e) {{
                bkSt.textContent = "⚠️ No se pudo conectar al bróker: " + e.message;
              }}
            }};

            window.stopBrokerIntegration = function() {{
              B.running = false;
              if (B.timer) P.clearInterval(B.timer);
              if (B.stream) B.stream.getTracks().forEach(t => t.stop());
              B.stream = null;
              bkVid.style.display = "none";
              if (P.document.pictureInPictureElement) {{
                P.document.exitPictureInPicture().catch(() => {{}});
              }}
              bkSt.textContent = "⏹️ ATLAS cerrada del bróker por el usuario.";
            }};

            if (B.running && B.stream) {{
              bkVid.srcObject = B.stream;
              bkVid.style.display = "block";
              bkSt.textContent = "🟢 ATLAS activa en tu bróker (burbuja persistente hasta que la cierres).";
            }}
            </script>
            """
            components.html(broker_html, height=340)
        else:
            tab_up, tab_cam, tab_live = st.tabs(["📁 Subir captura", "📷 Cámara del teléfono", "🖥️ Ver Pantalla en Vivo (Voz)"])
            with tab_up:
                uploaded = st.file_uploader("Captura del gráfico OTC (o se auto-carga desde Pantalla en Vivo)", type=["png", "jpg", "jpeg", "webp"], key="otc_live_uploader")
            with tab_cam:
                camera_img = st.camera_input("Escanear gráfico con cámara")
            with tab_live:
                st.caption("Comparte la pestaña o ventana de tu bróker y dile hablando **«¿Ves una operación?»** o presiona **«Capturar y Analizar ahora»**.")
                live_html = """
                <div style="background:rgba(13,17,28,0.95);border:1px solid rgba(56,189,248,0.35);border-radius:16px;padding:12px;color:#F8FAFC;font-family:Inter,sans-serif;">
                  <div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
                    <button id="btn_share" onclick="startShare()" style="background:#2563EB;color:#fff;border:none;border-radius:10px;padding:8px 14px;font-weight:700;cursor:pointer;">🖥️ Compartir Pantalla / Bróker</button>
                    <button id="btn_voice" onclick="toggleVoice()" style="background:#0F172A;color:#38BDF8;border:1px solid #38BDF8;border-radius:10px;padding:8px 14px;font-weight:700;cursor:pointer;">🎙️ Activar Voz ("¿Ves una operación?")</button>
                    <button id="btn_snap" onclick="captureAndSend('manual')" disabled style="background:#10B981;color:#052E16;border:none;border-radius:10px;padding:8px 14px;font-weight:800;cursor:pointer;opacity:0.5;">📸 Capturar y Analizar ahora</button>
                  </div>
                  <div id="live_status" style="font-size:12.5px;color:#93C5FD;margin-bottom:8px;">Esperando que compartas la pantalla del bróker...</div>
                  <video id="live_vid" autoplay playsinline muted style="width:100%;max-height:260px;background:#020617;border-radius:10px;object-fit:contain;display:none;"></video>
                  <canvas id="live_cv" style="display:none;"></canvas>
                </div>
                <script>
                let mediaStream = null, recog = null, voiceOn = false;
                const vid = document.getElementById("live_vid"), cv = document.getElementById("live_cv");
                const stEl = document.getElementById("live_status"), snapBtn = document.getElementById("btn_snap"), voiceBtn = document.getElementById("btn_voice");
                window.startShare = async function() {
                  try {
                    mediaStream = await navigator.mediaDevices.getDisplayMedia({ video: { cursor: "never" }, audio: false });
                    vid.srcObject = mediaStream; vid.style.display = "block";
                    snapBtn.disabled = false; snapBtn.style.opacity = "1";
                    stEl.textContent = "✅ Pantalla conectada en vivo. Di '¿Ves una operación?' o pulsa Capturar.";
                    mediaStream.getVideoTracks()[0].onended = () => { vid.style.display = "none"; snapBtn.disabled = true; snapBtn.style.opacity = "0.5"; stEl.textContent = "Pantalla desconectada."; };
                  } catch (e) { stEl.textContent = "No se pudo compartir pantalla: " + e.message; }
                };
                window.captureAndSend = function(reason) {
                  if (!vid.videoWidth || !vid.videoHeight) { stEl.textContent = "⚠️ Primero comparte la pantalla del bróker."; return; }
                  const scale = Math.min(1, 1280 / vid.videoWidth);
                  cv.width = Math.round(vid.videoWidth * scale); cv.height = Math.round(vid.videoHeight * scale);
                  cv.getContext("2d").drawImage(vid, 0, 0, cv.width, cv.height);
                  cv.toBlob((blob) => {
                    if (!blob) return;
                    const fname = "pantalla_en_vivo_" + Date.now() + ".jpg";
                    const file = new File([blob], fname, { type: "image/jpeg" });
                    try {
                      const inputs = window.parent.document.querySelectorAll('input[type="file"]');
                      let targetInput = null;
                      for (const inp of inputs) { if (inp.accept && (inp.accept.includes("jpg") || inp.accept.includes("png"))) targetInput = inp; }
                      if (targetInput) {
                        const dt = new DataTransfer(); dt.items.add(file); targetInput.files = dt.files;
                        targetInput.dispatchEvent(new Event("change", { bubbles: true }));
                        stEl.textContent = "🚀 Captura enviada (" + reason + "). ATLAS está analizando la operación...";
                        return;
                      }
                    } catch (err) {}
                  }, "image/jpeg", 0.9);
                };
                window.toggleVoice = function() {
                  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
                  if (!SR) { stEl.textContent = "⚠️ Usa Chrome/Edge para comandos de voz."; return; }
                  if (voiceOn && recog) { voiceOn = false; recog.stop(); voiceBtn.textContent = '🎙️ Activar Voz ("¿Ves una operación?")'; return; }
                  recog = new SR(); recog.lang = "es-ES"; recog.continuous = true; recog.interimResults = false;
                  recog.onresult = (ev) => {
                    const last = ev.results[ev.results.length - 1][0].transcript.toLowerCase().trim();
                    stEl.textContent = '🗣️ Escuchado: "' + last + '"';
                    if (last.includes("operaci") || last.includes("entrada") || last.includes("analiza") || last.includes("moneda") || last.includes("ves") || last.includes("compra") || last.includes("venta")) {
                      window.captureAndSend("voz: " + last);
                    }
                  };
                  recog.onend = () => { if (voiceOn) try { recog.start(); } catch(e) {} };
                  voiceOn = true; recog.start(); voiceBtn.textContent = "🟢 Escuchando tu voz... (toca para pausar)";
                };
                </script>
                """
                components.html(live_html, height=345)

        img_file = camera_img or uploaded
        if img_file is not None:
            image = Image.open(img_file)
            st.image(image, caption=f"Gráfico capturado ({img_file.name})", use_container_width=True)
            is_live_auto = img_file.name.startswith("pantalla_en_vivo_") and st.session_state.get("_last_live_name") != img_file.name
            scan_clicked = st.button("Escanear Gráfico OTC con ATLAS", type="primary", use_container_width=True)

            if scan_clicked or is_live_auto:
                if is_live_auto:
                    st.session_state["_last_live_name"] = img_file.name
                with st.spinner("ATLAS está inspeccionando lo que ve en pantalla (moneda, velas y entradas)..."):
                    res_vis = analyze_otc_image(
                        image=image,
                        pair_hint="",
                        user_email=user["email"],
                        api_key=api_key,
                        user_question=otc_q_hint,
                    )
                st.session_state["otc_last_analysis"] = res_vis["markdown"]
                st.session_state["otc_last_spoken"] = res_vis["spoken"]
                st.session_state["otc_last_hud"] = {
                    "pair": res_vis.get("pair", "OTC"),
                    "signal": res_vis.get("signal", "ESPERAR"),
                    "confidence": res_vis.get("confidence", 0),
                }
                st.session_state["_otc_speak_now"] = True
                log_trade_operation(
                    user_email=user["email"],
                    market_mode="OTC Visual",
                    asset=res_vis.get("pair", "OTC"),
                    timeframe="OTC",
                    direction=res_vis.get("signal", "ESPERAR"),
                    confidence=int(res_vis.get("confidence", 0)),
                    notes=res_vis.get("markdown", "")[:350],
                )

        if "otc_last_analysis" in st.session_state:
            st.markdown(st.session_state["otc_last_analysis"])
            spoken_otc = st.session_state.get("otc_last_spoken") or st.session_state["otc_last_analysis"][:550]
            speak_now = st.session_state.pop("_otc_speak_now", False)
            manual_otc_btn = st.button("🔊 Escuchar diagnóstico visual de Atlas", use_container_width=True)
            if speak_now or manual_otc_btn:
                speak_atlas(spoken_otc, autoplay=True, force=True)

            _hud_otc = st.session_state.get("otc_last_hud", {})
            _otc_pair_fb = _hud_otc.get("pair", "OTC")
            _otc_sig_fb = _hud_otc.get("signal", "ESPERAR")
            _otc_conf_fb = int(_hud_otc.get("confidence", 0) or 0)
            if _otc_conf_fb >= 76 and _otc_sig_fb in ("COMPRA", "VENTA"):
                st.markdown("**¿Cómo cerró esta operación OTC?** *(Entrena a ATLAS para que aprenda si ganó o por qué falló)*")
                _fb_col1, _fb_col2 = st.columns(2)
                with _fb_col1:
                    if st.button("🟢 POSITIVA (Ganó)", key="otc_fb_win", use_container_width=True):
                        _res_fb = learn_from_otc_outcome(
                            pair=_otc_pair_fb,
                            signal=_otc_sig_fb,
                            markdown_analysis=st.session_state["otc_last_analysis"],
                            is_win=True,
                            user_email=user["email"],
                            api_key=api_key,
                        )
                        st.session_state["otc_fb_feedback"] = _res_fb
                with _fb_col2:
                    if st.button("🔴 NEGATIVA (Perdió)", key="otc_fb_loss", use_container_width=True):
                        with st.spinner("ATLAS está analizando por qué falló para aprender del error..."):
                            _res_fb = learn_from_otc_outcome(
                                pair=_otc_pair_fb,
                                signal=_otc_sig_fb,
                                markdown_analysis=st.session_state["otc_last_analysis"],
                                is_win=False,
                                user_email=user["email"],
                                api_key=api_key,
                            )
                        st.session_state["otc_fb_feedback"] = _res_fb
            else:
                st.caption("ℹ️ Los botones de Positiva / Negativa se activan únicamente en operaciones claras con ≥ 76% de confianza.")

            if "otc_fb_feedback" in st.session_state:
                _fb_box = st.session_state["otc_fb_feedback"]
                if _fb_box.get("status") == "win":
                    st.success(f"✅ {_fb_box.get('message', '')}")
                else:
                    st.error(f"❌ **Por qué falló:** {_fb_box.get('message', '')}")
                    if _fb_box.get("rule"):
                        st.info(f"🧠 **Regla aprendida por ATLAS:** {_fb_box.get('rule')}")
        st.markdown("</div>", unsafe_allow_html=True)


# ==============================================================================
# TAB 3 & 4: SPOT Y FUTUROS (BENTO DASHBOARD COMPLETO)
# ==============================================================================
else:
    with st.expander("📡 Radar Automático Multi-Mercado (Escanear Mejores Entradas Ahora)", expanded=False):
        st.caption("Barre en paralelo los activos principales con el Cerebro Institucional ATLAS para ver dónde hay operación confirmada.")
        if st.button("⚡ Escanear Radar Multi-Mercado", key=f"radar_btn_{active_tab}", type="primary", use_container_width=True):
            from concurrent.futures import ThreadPoolExecutor as _TPE
            _radar_list = (
                ["BTC-USD", "ETH-USD", "SOL-USD", "EURUSD=X", "GBPUSD=X", "USDJPY=X", "AAPL", "NVDA"]
                if active_tab == "Spot"
                else ["BTC-USD", "ETH-USD", "GC=F", "CL=F", "NQ=F", "ES=F", "EURUSD=X", "GBPUSD=X"]
            )
            def _scan_one(sym: str):
                try:
                    _df, _reg, _rnk = cached_scan(sym, "6mo", "1d", "balanced")
                    _w = _rnk.iloc[0]
                    _lp = float(_df["Close"].iloc[-1])
                    _atr_s = ta.atr(_df["High"], _df["Low"], _df["Close"], length=14)
                    _av = float(_atr_s.iloc[-1]) if not _atr_s.dropna().empty else _lp * 0.02
                    _rsi_s = ta.rsi(_df["Close"], length=14)
                    _rn = float(_rsi_s.iloc[-1]) if not _rsi_s.dropna().empty else 50.0
                    _e20 = float(ta.ema(_df["Close"], length=20).iloc[-1])
                    _e50 = float(ta.ema(_df["Close"], length=50).iloc[-1])
                    _macd = ta.macd(_df["Close"])
                    _mh = float(_macd.iloc[-1, 1]) if _macd is not None and not _macd.dropna().empty else 0.0
                    _va = float(_df["Volume"].tail(20).mean()) or 1.0
                    _vr = float(_df["Volume"].iloc[-1]) / _va
                    _br = institutional_trade_brain(_df, sym, _reg, _w, _rn, _e20, _e50, _mh, _av, _vr, first_name, "ahora", user_email=user["email"])
                    _score = max(_br["bull_score"], _br["bear_score"])
                    _badge = "✅ COMPRAR" if _br["decision"] == "COMPRAR" else ("🔻 VENDER" if _br["decision"] == "VENDER" else "⏸️ ESPERAR")
                    return {
                        "Activo": sym,
                        "Precio": f"${_lp:,.2f}",
                        "Señal": _badge,
                        "Confluencia": _score,
                        "ADX": round(_br["adx"], 1),
                        "RSI": round(_rn, 1),
                        "Régimen": _reg["regime_label"],
                    }
                except Exception:
                    return None
            with st.spinner("Escaneando mercados en paralelo..."):
                with _TPE(max_workers=8) as _pool:
                    _res = [r for r in _pool.map(_scan_one, _radar_list) if r is not None]
            if _res:
                _rdf = pd.DataFrame(_res).sort_values(by="Confluencia", ascending=False)
                st.dataframe(_rdf, use_container_width=True, hide_index=True)

    catalog = SPOT_CATALOG if active_tab == "Spot" else FUTURES_CATALOG
    cat_col, asset_col, per_col, int_col, goal_col = st.columns([1.3, 1.5, 0.8, 0.8, 1.1])

    with cat_col:
        category = st.selectbox("Categoría", options=list(catalog.keys()), key=f"cat_{active_tab}")

    with asset_col:
        if "CCXT" in category:
            with st.spinner("Cargando monedas..."):
                global_pairs = cached_global_pairs(futures=(active_tab == "Futuros"))
            if global_pairs:
                selected_code = st.selectbox(
                    f"Moneda ({len(global_pairs)})",
                    options=global_pairs + ["CUSTOM"],
                    format_func=lambda k: "Otro (escribir ticker)" if k == "CUSTOM" else k,
                    key=f"sel_ccxt_{active_tab}",
                )
            else:
                selected_code = "CUSTOM"
        else:
            assets_dict = catalog[category]
            asset_options = list(assets_dict.keys()) + ["CUSTOM"]
            selected_code = st.selectbox(
                "Activo",
                options=asset_options,
                format_func=lambda k: "Otro (escribir ticker)" if k == "CUSTOM" else f"{k} — {assets_dict[k]}",
                key=f"sel_{active_tab}_{category}",
            )

    with per_col:
        period = st.selectbox("Historial", options=["6mo", "1y", "2y", "3y"], index=2, key=f"per_{active_tab}")
    with int_col:
        interval = st.selectbox(
            "Temporalidad (Binance / Mundo)",
            options=["15m", "1h", "4h", "1d", "1m", "3m", "5m", "30m", "2h", "6h", "8h", "12h", "3d", "1w", "1M"],
            index=1,
            key=f"int_{active_tab}",
        )
    with goal_col:
        goal = st.selectbox(
            "Objetivo",
            options=["balanced", "conservative", "aggressive"],
            format_func=lambda x: {"balanced": "Equilibrado", "conservative": "Conservador", "aggressive": "Agresivo"}[x],
            key=f"goal_{active_tab}",
        )

    ticker = (
        st.text_input("Escribe el ticker exacto", value="BTC-USD", key=f"custom_{active_tab}").strip().upper()
        if selected_code == "CUSTOM"
        else selected_code
    )

    sf_f_cols = st.columns(4)
    _sf_opts = [
        ("Automático", "⚡ Enfoque: Automático"),
        ("Impulso", "🚀 Enfoque: Impulso"),
        ("Reversión", "🔄 Enfoque: Reversión"),
        ("Ruptura", "💥 Enfoque: Ruptura"),
    ]
    for _sfi, (_sfv, _sfl) in enumerate(_sf_opts):
        with sf_f_cols[_sfi]:
            if st.button(
                _sfl,
                key=f"sf_focus_{active_tab}_{_sfv}",
                use_container_width=True,
                type="primary" if st.session_state["sf_focus"] == _sfv else "secondary",
            ):
                st.session_state["sf_focus"] = _sfv
                st.rerun()
    sf_focus = st.session_state["sf_focus"]

    if ticker:
        try:
            with st.spinner(f"ATLAS está escaneando {ticker}..."):
                df, regime, ranking = cached_scan(ticker, period, interval, goal)

            last_price = float(df["Close"].iloc[-1])
            live_src_tag = f"{interval} en vivo"
            if "/" in ticker or ticker.endswith("-USD"):
                _base_tk = ticker.split("/")[0].replace("-USD", "").strip().upper()
                _snap = fetch_binance_live_snapshot(_base_tk)
                if _snap:
                    _is_fut_tk = ":" in ticker or active_tab == "Futuros"
                    _lp = (_snap.get("futures_price") or _snap.get("spot_price")) if _is_fut_tk else (_snap.get("spot_price") or _snap.get("futures_price"))
                    if _lp and float(_lp) > 0:
                        last_price = float(_lp)
                        try:
                            df = df.copy()
                            df.iloc[-1, df.columns.get_loc("Close")] = last_price
                        except Exception:
                            pass
                        if _snap.get("exchange"):
                            live_src_tag = f"{interval} · {_snap['exchange']}"
            winner = ranking.iloc[0]
            support_20 = float(df["Low"].tail(20).min())
            resist_20 = float(df["High"].tail(20).max())
            atr_series = ta.atr(df["High"], df["Low"], df["Close"], length=14)
            atr_val = float(atr_series.iloc[-1]) if not atr_series.dropna().empty else last_price * 0.02

            st.markdown(
                f"""
<div class="bento-kpi-grid">
<div class="bento-kpi-white">
<div class="bento-kpi-top"><span class="bento-kpi-lbl">Precio Real ({ticker})</span><span class="bento-kpi-ico">💲</span></div>
<div class="bento-kpi-val">{_fmt_p(last_price)}</div>
<span class="bento-kpi-delta">{live_src_tag}</span>
</div>
<div class="bento-kpi-white">
<div class="bento-kpi-top"><span class="bento-kpi-lbl">Régimen Actual</span><span class="bento-kpi-ico">📊</span></div>
<div class="bento-kpi-val" style="font-size:1.15rem;">{regime['regime_label']}</div>
<span class="bento-kpi-delta">{regime['confidence']:.0%} conf.</span>
</div>
<div class="bento-kpi-white">
<div class="bento-kpi-top"><span class="bento-kpi-lbl">Soporte (20v)</span><span class="bento-kpi-ico">🛡️</span></div>
<div class="bento-kpi-val">{_fmt_p(support_20)}</div>
<span class="bento-kpi-delta">Techo {_fmt_p(resist_20)}</span>
</div>
<div class="bento-kpi-white">
<div class="bento-kpi-top"><span class="bento-kpi-lbl">Retorno (20v)</span><span class="bento-kpi-ico">⚡</span></div>
<div class="bento-kpi-val">{regime['recent_return_20d']:.2%}</div>
<span class="bento-kpi-delta">{winner['strategy']}</span>
</div>
</div>
""",
                unsafe_allow_html=True,
            )

            now_dt = datetime.now()
            next_window = (now_dt + timedelta(minutes=15)).strftime("%I:%M %p").lstrip("0")
            asset_spoken = ticker.split(":")[0].replace("/USDT", "").replace("-USD", "").replace("=X", "").replace("=F", "")
            ret_20 = regime["recent_return_20d"]

            rsi_series = ta.rsi(df["Close"], length=14)
            ema20_series = ta.ema(df["Close"], length=20)
            ema50_series = ta.ema(df["Close"], length=50)
            macd_df = ta.macd(df["Close"])
            macd_hist = float(macd_df.iloc[-1, 1]) if macd_df is not None and not macd_df.dropna().empty else 0.0
            rsi_now = float(rsi_series.iloc[-1]) if not rsi_series.dropna().empty else 50.0
            ema20_now = float(ema20_series.iloc[-1]) if not ema20_series.dropna().empty else last_price
            ema50_now = float(ema50_series.iloc[-1]) if not ema50_series.dropna().empty else last_price
            vol_avg = float(df["Volume"].tail(20).mean()) if df["Volume"].tail(20).mean() > 0 else 1.0
            vol_ratio = float(df["Volume"].iloc[-1]) / vol_avg

            brain = institutional_trade_brain(
                df=df,
                ticker=ticker,
                regime=regime,
                winner=winner,
                rsi_now=rsi_now,
                ema20_now=ema20_now,
                ema50_now=ema50_now,
                macd_hist=macd_hist,
                atr_val=atr_val,
                vol_ratio=vol_ratio,
                first_name=first_name,
                next_window=next_window,
                is_welcome=_pending_welcome,
                user_email=user["email"],
            )
            if _pending_welcome:
                st.session_state["welcome_spoken"] = True
            sig_cls = brain["sig_cls"]
            sig_txt = brain["sig_txt"]
            sig_voice = brain["sig_voice"]
            buy_pct = int(brain["buy_pct"])
            adx_val = float(brain["adx"])
            spoken_summary = brain["spoken_summary"]

            # Precisión v86 en Spot y Futuros: Anti-Serrucho + Enfoque Táctico + Checklist 6/6
            _sf_close = df["Close"].astype(float)
            _sf_open = df["Open"].astype(float)
            _sf_high = df["High"].astype(float)
            _sf_low = df["Low"].astype(float)
            _sf_rng = max(1e-9, float(_sf_high.iloc[-1]) - float(_sf_low.iloc[-1]))
            _sf_body_pct = abs(float(_sf_close.iloc[-1]) - float(_sf_open.iloc[-1])) / _sf_rng
            _sf_low_wick = (min(float(_sf_open.iloc[-1]), float(_sf_close.iloc[-1])) - float(_sf_low.iloc[-1])) / _sf_rng
            _sf_up_wick = (float(_sf_high.iloc[-1]) - max(float(_sf_open.iloc[-1]), float(_sf_close.iloc[-1]))) / _sf_rng
            _sf_recent = (_sf_close.tail(6) > _sf_open.tail(6)).tolist()
            _sf_flips = sum(1 for i in range(1, len(_sf_recent)) if _sf_recent[i] != _sf_recent[i - 1])
            _sf_dojis = sum(
                1 for idx_d in range(-4, 0)
                if abs(float(_sf_close.iloc[idx_d]) - float(_sf_open.iloc[idx_d])) / max(1e-9, float(_sf_high.iloc[idx_d]) - float(_sf_low.iloc[idx_d])) < 0.22
            ) if len(_sf_close) >= 4 else 0
            _is_serrucho_sf = (_sf_flips >= 5 and _sf_dojis >= 4)

            _prev12_hi_sf = float(_sf_high.iloc[-13:-1].max()) if len(_sf_high) >= 14 else float(_sf_high.max())
            _prev12_lo_sf = float(_sf_low.iloc[-13:-1].min()) if len(_sf_low) >= 14 else float(_sf_low.min())
            _brk_bull_sf = last_price > _prev12_hi_sf and _sf_body_pct >= 0.45
            _brk_bear_sf = last_price < _prev12_lo_sf and _sf_body_pct >= 0.45

            _vwap_v = float(brain.get("vwap", last_price) or last_price)
            _ofd_v = float(brain.get("of_delta", 0.0) or 0.0)
            _bias_bull_sf = buy_pct >= 50
            if _bias_bull_sf:
                _sf_chk = [
                    ("Tendencia EMA 20/50", (ema20_now > ema50_now) and (last_price >= ema20_now * 0.996)),
                    ("Nivel / Ruptura / OB", _brk_bull_sf or bool(brain.get("ob_bull")) or bool(brain.get("fvg_bull")) or (last_price <= support_20 * 1.015)),
                    ("Cuerpo / Mecha", (_sf_low_wick >= 0.30) or (_sf_body_pct >= 0.42 and float(_sf_close.iloc[-1]) > float(_sf_open.iloc[-1]))),
                    ("Momentum RSI / MACD", (rsi_now <= 36) or (48 <= rsi_now <= 68 and macd_hist > 0)),
                    ("Filtro Anti-Serrucho", not _is_serrucho_sf),
                    ("Flujo VWAP / ADX", (last_price >= _vwap_v * 0.998) or (_ofd_v > 0) or (adx_val >= 20)),
                ]
            else:
                _sf_chk = [
                    ("Tendencia EMA 20/50", (ema20_now < ema50_now) and (last_price <= ema20_now * 1.004)),
                    ("Nivel / Ruptura / OB", _brk_bear_sf or bool(brain.get("ob_bear")) or bool(brain.get("fvg_bear")) or (last_price >= resist_20 * 0.985)),
                    ("Cuerpo / Mecha", (_sf_up_wick >= 0.30) or (_sf_body_pct >= 0.42 and float(_sf_close.iloc[-1]) < float(_sf_open.iloc[-1]))),
                    ("Momentum RSI / MACD", (rsi_now >= 64) or (32 <= rsi_now <= 52 and macd_hist < 0)),
                    ("Filtro Anti-Serrucho", not _is_serrucho_sf),
                    ("Flujo VWAP / ADX", (last_price <= _vwap_v * 1.002) or (_ofd_v < 0) or (adx_val >= 20)),
                ]
            _sf_checks_ok = sum(1 for _, ok in _sf_chk if ok)

            if _is_serrucho_sf:
                sig_cls = "sig-badge-wait"
                sig_txt = f"⚠️ MERCADO SERRUCHO / LATERAL EN {ticker} ({interval}) — NO OPERAR · Confianza {_sf_checks_ok}/6"
                _sf_panorama = "Velas alternadas con dojis e indecisión. Evita abrir posición hasta que rompa el rango."
            elif sf_focus == "Ruptura" and (_brk_bull_sf or _brk_bear_sf) and _sf_checks_ok >= 4:
                if _brk_bull_sf:
                    sig_cls = "sig-badge-buy"
                    sig_txt = f"● RUPTURA ALCISTA CONFIRMADA ({ticker} · {interval}) · Confianza {_sf_checks_ok}/6"
                else:
                    sig_cls = "sig-badge-sell"
                    sig_txt = f"● RUPTURA BAJISTA CONFIRMADA ({ticker} · {interval}) · Confianza {_sf_checks_ok}/6"
                _sf_panorama = f"Quiebre limpio de rango de 12 velas con cuerpo decisivo ({_sf_checks_ok}/6)."
            elif sf_focus == "Reversión" and ((rsi_now <= 32 and _sf_low_wick >= 0.32) or (rsi_now >= 68 and _sf_up_wick >= 0.32)):
                if rsi_now <= 32:
                    sig_cls = "sig-badge-buy"
                    sig_txt = f"● REVERSIÓN ALCISTA EN EXTREMO ({ticker} · {interval}) · Confianza {_sf_checks_ok}/6"
                else:
                    sig_cls = "sig-badge-sell"
                    sig_txt = f"● REVERSIÓN BAJISTA EN EXTREMO ({ticker} · {interval}) · Confianza {_sf_checks_ok}/6"
                _sf_panorama = f"Rechazo con mecha en zona extrema de RSI(14)={rsi_now:.1f} ({_sf_checks_ok}/6)."
            else:
                _sf_panorama = f"Enfoque {sf_focus} · {_sf_checks_ok}/6 filtros institucionales alineados."

            bento_left, bento_right = st.columns([2.15, 1.0], gap="medium")
            with bento_left:
                st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
                _sf_tier = (
                    "🔥 FUERTE — ENTRAR" if (_sf_checks_ok >= 5 and not _is_serrucho_sf and abs(buy_pct - 50) >= 12)
                    else ("⚡ MEDIA — PRECAUCIÓN" if (_sf_checks_ok >= 4 and not _is_serrucho_sf)
                          else "⏭️ DÉBIL — SALTAR / REFRESCAR")
                )
                _sf_tcol = "#16A34A" if "FUERTE" in _sf_tier else ("#D97706" if "MEDIA" in _sf_tier else "#DC2626")
                st.markdown(
                    f'<div class="{sig_cls}">{sig_txt} <span style="margin-left:8px;padding:2px 8px;border-radius:999px;background:{_sf_tcol}22;color:{_sf_tcol};border:1px solid {_sf_tcol}66;font-size:11px;font-weight:800;">{_sf_tier}</span></div>',
                    unsafe_allow_html=True,
                )
                _is_long = any(k in sig_txt.upper() for k in ("LONG", "COMPRAR", "COMPRA"))
                _is_short = any(k in sig_txt.upper() for k in ("SHORT", "VENDER", "VENTA"))
                sl_val = (last_price - 1.5*atr_val) if _is_long else ((last_price + 1.5*atr_val) if _is_short else None)
                tp_val = (last_price + 2.5*atr_val) if _is_long else ((last_price - 2.5*atr_val) if _is_short else None)
                if _is_long or _is_short:
                    log_trade_operation(
                        user_email=user["email"],
                        market_mode=active_tab,
                        asset=ticker,
                        timeframe=interval,
                        direction="COMPRA" if _is_long else "VENTA",
                        entry_price=last_price,
                        stop_loss=sl_val or 0.0,
                        take_profit=tp_val or 0.0,
                        confidence=int(buy_pct if _is_long else (100 - buy_pct)),
                        notes=sig_txt[:300],
                    )
                render_live_asset_widget(ticker=ticker, initial_price=last_price, sl_price=sl_val, tp_price=tp_val, dark_mode=(st.session_state.get("theme_mode", "Oscuro") == "Oscuro"), is_futures=(active_tab == "Futuros"))
                _iv_secs_map = {"1m": 60, "3m": 180, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "2h": 7200, "4h": 14400, "6h": 21600, "8h": 28800, "12h": 43200, "1d": 86400}
                _iv_sec = _iv_secs_map.get(interval, 900)
                components.html(
                    f"""
                    <div style="font-family:Inter,system-ui,sans-serif;background:linear-gradient(90deg,#0f172a,#1e293b);border:1px solid rgba(56,189,248,0.30);border-radius:11px;padding:7px 12px;display:flex;align-items:center;justify-content:space-between;color:#f8fafc;margin:4px 0;">
                        <span style="font-size:11.5px;color:#cbd5e1;font-weight:600;">⏱️ Cierre de vela ({interval}) · Enfoque {sf_focus}</span>
                        <span id="sf-cd" style="font-size:13px;font-weight:800;color:#38bdf8;font-variant-numeric:tabular-nums;">--:--</span>
                    </div>
                    <script>
                    (function(){{
                        var period = {_iv_sec};
                        function upd(){{
                            var nowS = Math.floor(Date.now()/1000);
                            var rem = period - (nowS % period);
                            var h = Math.floor(rem / 3600);
                            var m = Math.floor((rem % 3600) / 60);
                            var s = rem % 60;
                            var el = document.getElementById('sf-cd');
                            if(!el) return;
                            el.textContent = (h>0?String(h).padStart(2,'0')+':':'') + String(m).padStart(2,'0') + ':' + String(s).padStart(2,'0');
                            el.style.color = rem <= 10 ? '#4ade80' : '#38bdf8';
                        }}
                        upd(); setInterval(upd, 500);
                    }})();
                    </script>
                    """,
                    height=46,
                )
                _vwap_v = float(brain.get("vwap", last_price) or last_price)
                _ofd_v = float(brain.get("of_delta", 0.0) or 0.0)
                _fvg_txt = "FVG Alcista" if brain.get("fvg_bull") else ("FVG Bajista" if brain.get("fvg_bear") else "Sin Imbalance")
                _z_v = float(brain.get("z_score", 0.0) or 0.0)
                _sq_txt = " · 🔥TTM Squeeze" if brain.get("ttm_squeeze") else ""
                _ob_txt = " · OB Alcista" if brain.get("ob_bull") else (" · OB Bajista" if brain.get("ob_bear") else "")
                _kelly_v = float(brain.get("kelly_pct", 1.5) or 1.5)
                st.caption(f"🧠 Ultra Sniper v89 · VWAP: {_fmt_p(_vwap_v)} · OF: {_ofd_v:+.2f} · Z: {_z_v:+.2f} · {_fvg_txt}{_ob_txt}{_sq_txt} · Kelly 1/4: {_kelly_v:.1f}% · ADX: {brain.get('adx', 0):.1f}")
                render_clean_area_chart(df, ticker, sl_price=sl_val, tp_price=tp_val)
                st.markdown("</div>", unsafe_allow_html=True)

            with bento_right:
                st.markdown('<div class="bento-black-card">', unsafe_allow_html=True)
                st.markdown(f"**Confianza {_sf_checks_ok}/6 · Presión**")
                render_ring_gauge(regime["confidence"] * 100)
                st.markdown(
                    f"""
<div style="padding:0.35rem 0.2rem;border-top:1px solid rgba(255,255,255,0.12);">
<div style="display:flex;justify-content:space-between;font-size:0.78rem;font-weight:700;margin-bottom:4px;">
<span style="color:#4ADE80;">▲ Alza {buy_pct}%</span>
<span style="color:#F87171;">▼ Baja {100 - buy_pct}%</span>
</div>
<div style="display:flex;height:6px;border-radius:999px;overflow:hidden;background:#1E293B;">
<div style="width:{buy_pct}%;background:#4ADE80;"></div>
<div style="width:{100 - buy_pct}%;background:#F87171;"></div>
</div>
</div>
<div style="display:flex;justify-content:space-between;padding:0.25rem 0.2rem;">
<span style="color:#9CA3AF;font-size:0.80rem;">Win Rate</span>
<span style="color:#FFFFFF;font-weight:700;">{winner['win_rate_pct']:.1f}%</span>
</div>
<div style="display:flex;justify-content:space-between;padding:0.25rem 0.2rem;">
<span style="color:#9CA3AF;font-size:0.80rem;">RSI (14)</span>
<span style="color:#FFFFFF;font-weight:700;">{rsi_now:.1f}</span>
</div>
<div style="display:flex;justify-content:space-between;padding:0.25rem 0.2rem;">
<span style="color:#9CA3AF;font-size:0.80rem;">Fuerza ADX (14)</span>
<span style="color:#FFFFFF;font-weight:700;">{adx_val:.1f}</span>
</div>
<div style="margin-top:0.35rem;border-top:1px solid rgba(255,255,255,0.10);padding-top:0.3rem;">
{''.join(f'<div style="display:flex;justify-content:space-between;padding:0.16rem 0.1rem;font-size:0.75rem;"><span style="color:#CBD5E1;">{lbl}</span><span style="font-weight:700;color:{"#4ADE80" if ok else "#F87171"};">{"✓ OK" if ok else "✕ NO"}</span></div>' for lbl, ok in _sf_chk)}
</div>
<div style="margin-top:0.4rem;padding:0.4rem;border-radius:8px;background:rgba(255,255,255,0.05);font-size:0.73rem;color:#CBD5E1;line-height:1.35;">
<b>Panorama:</b> {_sf_panorama}
</div>
""",
                    unsafe_allow_html=True,
                )
                st.markdown("</div>", unsafe_allow_html=True)

                with st.expander("💰 Gestión de Capital (R:R 1:1.85)", expanded=False):
                    _cap = st.number_input("Tu capital ($)", min_value=10.0, value=500.0, step=50.0, key=f"cap_{active_tab}")
                    _risk_pct = st.slider("Riesgo por operación (%)", 0.5, 5.0, 2.0, 0.5, key=f"rsk_{active_tab}")
                    _risk_usd = _cap * (_risk_pct / 100.0)
                    _tp_usd = _risk_usd * 1.85
                    _sl_pct = max(0.004, (1.5 * atr_val) / max(1e-9, last_price))
                    _pos_size = _risk_usd / _sl_pct
                    st.markdown(
                        f"- **Riesgo máximo:** `${_risk_usd:,.2f}`\n"
                        f"- **Ganancia esperada (TP):** `+${_tp_usd:,.2f}`\n"
                        f"- **Tamaño sugerido de posición:** `${_pos_size:,.2f}`"
                    )

            v_btn1, v_btn2 = st.columns([2, 1])
            with v_btn1:
                manual_listen = st.button("🔊 Escuchar diagnóstico de Atlas", use_container_width=True)
                if manual_listen or st.session_state.get("voice_auto"):
                    speak_atlas(spoken_summary, autoplay=True, force=manual_listen)
            with v_btn2:
                if st.button("☁️ Guardar en Nube", use_container_width=True):
                    add_memory(user["email"], active_tab, f"{ticker} ({interval})", sig_txt, outcome="pendiente")
                    st.success("Guardado en Nube.")

            c_bot1, c_bot2 = st.columns([1.4, 1.0], gap="medium")
            with c_bot1:
                with st.expander("Torneo de Estrategias (Out-of-Sample)", expanded=True):
                    cols = ["strategy", "score", "return_pct", "sharpe", "max_dd_pct", "win_rate_pct", "trades"]
                    display_df = ranking[cols].copy()
                    display_df.columns = ["Estrategia", "Puntaje", "Retorno %", "Sharpe", "Max DD %", "Win Rate %", "Trades"]
                    st.dataframe(
                        display_df.style.format(
                            {
                                "Puntaje": "{:.2f}",
                                "Retorno %": "{:.2f}%",
                                "Sharpe": "{:.2f}",
                                "Max DD %": "{:.2f}%",
                                "Win Rate %": "{:.1f}%",
                            }
                        ),
                        use_container_width=True,
                        hide_index=True,
                    )

            with c_bot2:
                with st.expander("💬 Pregúntale a ATLAS (con Memoria Nube)", expanded=True):
                    gemini_key = st.session_state.get("gemini_key") or _get_secret("GEMINI_API_KEY")
                    user_q = st.text_input("Pregunta", placeholder="¿Por qué ganó esta estrategia?", key=f"q_{active_tab}")
                    if st.button("Enviar a ATLAS", key=f"ask_{active_tab}", use_container_width=True) and user_q:
                        active_mkt_ctx = (
                            f"Escáner Activo ({active_tab}) -> Activo: {ticker} | Precio: {last_price:.4f} | "
                            f"Régimen: {regime['regime_label']} (confianza {regime['confidence']:.0%}) | "
                            f"Volatilidad anualizada: {regime['recent_volatility_annualized']:.1%} | "
                            f"RSI(14): {rsi_now:.1f} | EMA20: {ema20_now:.4f} | EMA50: {ema50_now:.4f} | "
                            f"Estrategia líder: {winner['strategy']} (Retorno OOS: {winner['return_pct']:.2f}%, "
                            f"Sharpe: {winner['sharpe']:.2f}, WinRate: {winner['win_rate_pct']:.1f}%) | "
                            f"Señal actual: {sig_txt}."
                        )
                        with st.spinner("ATLAS está analizando el mercado y pensando..."):
                            ans_m, srcs_m = ask_atlas_mind(
                                question=user_q,
                                user_name=first_name,
                                use_web_knowledge=st.session_state.get("web_knowledge", True),
                                gemini_key=gemini_key or "",
                                user_email=user["email"],
                                market_context=active_mkt_ctx,
                            )
                        if srcs_m:
                            ans_m += "\n\n**Fuentes:** " + " · ".join(srcs_m)
                        add_memory(user["email"], f"Chat {active_tab}", user_q[:100], ans_m[:350], outcome="Aprendido", is_global=True)
                        st.markdown(ans_m)
                        if st.session_state.get("voice_auto"):
                            speak_atlas(ans_m[:600], autoplay=True, force=True)

        except Exception as exc:
            st.error(f"No se pudo escanear {ticker}: {exc}")