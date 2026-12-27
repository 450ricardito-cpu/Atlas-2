import asyncio
import base64
from datetime import datetime, timedelta
from email.message import EmailMessage
import hashlib
import hmac
import secrets
import time as _time_mod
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
    <meta name="description" content="ATLAS Trading de Rojas Capital: Plataforma de análisis inteligente para trading Spot, Futuros y OTC con más de 107 pares, señales claras de compra/venta y escáner visual en vivo." />
    <meta name="keywords" content="trading IA, señales OTC, análisis Spot Futuros, ATLAS Trading, Rojas Capital, plataforma de trading Venezuela, señales compra venta EUR/USD OTC" />
    <meta name="robots" content="index, follow" />
    <meta property="og:title" content="ATLAS Trading | IA para Trading Spot, Futuros y OTC" />
    <meta property="og:description" content="Análisis cuantitativo y visual en tiempo real con más de 107 pares OTC, señales claras de compra/venta y seguimiento en la nube." />
    <meta property="og:type" content="website" />
    <script type="application/ld+json">
    {
      "@context": "https://schema.org",
      "@type": "SoftwareApplication",
      "name": "ATLAS Trading - Rojas Capital",
      "applicationCategory": "FinanceApplication",
      "operatingSystem": "Web",
      "description": "Inteligencia artificial de análisis técnico y visual para trading Spot, Futuros y OTC con más de 107 pares y alertas en tiempo real.",
      "areaServed": "VE",
      "url": "https://atlas-2-qfphrrr5pbib9uubspqfs5.streamlit.app",
      "publisher": {
        "@type": "Organization",
        "name": "Rojas Capital",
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


_PBKDF2_ITERS = 600_000  # OWASP 2023 para PBKDF2-HMAC-SHA256 (v154)


def _hash_pw(password: str) -> str:
    """Hash PBKDF2-HMAC-SHA256 con sal única por contraseña (v136)."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), _PBKDF2_ITERS)
    return f"pbkdf2_sha256${_PBKDF2_ITERS}${salt}${dk.hex()}"


def _verify_pw(password: str, stored: str) -> bool:
    """Verifica contra PBKDF2 y, por compatibilidad, hashes SHA-256 antiguos."""
    if not stored:
        return False
    if stored.startswith("pbkdf2_sha256$"):
        try:
            _, iters, salt, hexd = stored.split("$", 3)
            dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iters))
            return hmac.compare_digest(dk.hex(), hexd)
        except Exception:
            return False
    return hmac.compare_digest(hashlib.sha256(password.encode("utf-8")).hexdigest(), stored)


_LOGIN_FAILS: dict = {}


def _login_guard_load(ident: str):
    """Fallos de login persistentes en BD (sobreviven reinicios del servidor)."""
    try:
        with sqlite3.connect(DB_PATH, timeout=5) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS login_guard (ident TEXT PRIMARY KEY, fails TEXT NOT NULL)")
            row = conn.execute("SELECT fails FROM login_guard WHERE ident = ?", (ident,)).fetchone()
        return json.loads(row[0]) if row else []
    except Exception:
        return list(_LOGIN_FAILS.get(ident, []))


def _login_guard_save(ident: str, fails) -> None:
    try:
        with sqlite3.connect(DB_PATH, timeout=5) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS login_guard (ident TEXT PRIMARY KEY, fails TEXT NOT NULL)")
            conn.execute("INSERT OR REPLACE INTO login_guard (ident, fails) VALUES (?, ?)", (ident, json.dumps(list(fails))))
            conn.commit()
    except Exception:
        _LOGIN_FAILS[ident] = list(fails)


def _login_locked(ident: str) -> bool:
    now = _time_mod.time()
    fails = [ts for ts in _login_guard_load(ident) if now - ts < 600]
    return len(fails) >= 5 and (now - fails[-1] < 300)


def _login_note_fail(ident: str) -> None:
    now = _time_mod.time()
    fails = [ts for ts in _login_guard_load(ident) if now - ts < 600]
    fails.append(now)
    _login_guard_save(ident, fails)


def _login_clear(ident: str) -> None:
    _LOGIN_FAILS.pop(ident, None)
    try:
        with sqlite3.connect(DB_PATH, timeout=5) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS login_guard (ident TEXT PRIMARY KEY, fails TEXT NOT NULL)")
            conn.execute("DELETE FROM login_guard WHERE ident = ?", (ident,))
            conn.commit()
    except Exception:
        pass


def _backup_user_cloud(name: str, surname: str, email: str, pw_hash: str, phone: str = "", currency: str = "USD") -> bool:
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
            return bool(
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
            )
    except Exception:
        pass
    return False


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
        if _backup_user_cloud(name, surname, clean_email, pw_hash, phone, currency):
            return True, f"Cuenta creada en la nube ({exc.__class__.__name__})."
        return False, "No se pudo guardar la cuenta. Revisa la configuración de base de datos e inténtalo de nuevo."


SAVED_LOGIN_PATH = Path(__file__).parent / "data" / "saved_login.json"


def _load_saved_login() -> dict:
    # Seguridad: nunca leer contraseñas guardadas en disco compartido del servidor.
    # Si quedó un archivo antiguo saved_login.json, se elimina automáticamente.
    try:
        if SAVED_LOGIN_PATH.exists():
            SAVED_LOGIN_PATH.unlink()
    except Exception:
        pass
    return {"email": "", "password": "", "remember": False}


def _save_login_creds(email_or_user: str, password: str, remember: bool) -> None:
    # Seguridad: no guardar credenciales en texto plano/base64 en el servidor;
    # los usuarios pueden usar el gestor de contraseñas de su navegador.
    try:
        if SAVED_LOGIN_PATH.exists():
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
    if _login_locked(ident):
        return None
    row = None
    stored = ""
    try:
        with sqlite3.connect(DB_PATH, timeout=5) as conn:
            _ensure_users_schema(conn)
            row = conn.execute(
                "SELECT name, email, avatar, avatar_b64, created_at, theme, voice_auto, password_hash FROM users WHERE (LOWER(email) = ? OR LOWER(name) = ?)",
                (ident, ident),
            ).fetchone()
            if row:
                stored = row[7] or ""
    except Exception:
        row = None
    user_dict = None
    if row and _verify_pw(password, stored):
        user_dict = {
            "name": row[0],
            "email": row[1],
            "avatar": row[2] or "🦊",
            "avatar_b64": row[3] or "",
            "created_at": row[4] or "",
            "theme": row[5] if row[5] in ATLAS_THEMES else "crema",
            "voice_auto": True if row[6] is None else bool(row[6]),
        }
    else:
        cloud_u = _find_user_cloud(ident)
        if cloud_u and _verify_pw(password, cloud_u.get("password_hash", "")):
            stored = cloud_u.get("password_hash", "")
            user_dict = {
                "name": cloud_u.get("name", ident.split("@")[0]),
                "email": cloud_u.get("email", ident),
                "avatar": cloud_u.get("avatar", "🦊"),
                "avatar_b64": "",
                "created_at": "",
                "theme": cloud_u.get("theme", "glassy") if cloud_u.get("theme") in ATLAS_THEMES else "crema",
                "voice_auto": bool(cloud_u.get("voice_auto", True)),
            }
    if user_dict is None:
        _login_note_fail(ident)
        return None
    _login_clear(ident)
    # Migrar hashes antiguos SHA-256 a PBKDF2 al iniciar sesión correctamente.
    pw_store = stored if (stored.startswith("pbkdf2_sha256$") and int(stored.split("$")[1] or 0) >= _PBKDF2_ITERS) else _hash_pw(password)
    if row and pw_store != stored:
        try:
            with sqlite3.connect(DB_PATH, timeout=5) as conn:
                conn.execute("UPDATE users SET password_hash = ? WHERE email = ?", (pw_store, user_dict["email"]))
                conn.commit()
        except Exception:
            pass
    # Asegurar que la cuenta también exista en Supabase para no perderse en futuras actualizaciones
    try:
        if _find_user_cloud(user_dict["email"].strip().lower()) is None:
            _backup_user_cloud(user_dict["name"], "", user_dict["email"], pw_store)
    except Exception:
        pass
    return user_dict

def upsert_oauth_user(name: str, email: str) -> dict:
    clean_email = email.strip().lower()
    clean_name = (name or clean_email.split("@")[0]).strip()
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT name, email, avatar, avatar_b64, created_at, theme, voice_auto FROM users WHERE email = ?",
            (clean_email,),
        ).fetchone()
        if not row:
            rand_pw = _hash_pw(secrets.token_urlsafe(32))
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
        code = f"{secrets.randbelow(900000) + 100000}"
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
        msg["From"] = f"ATLAS - Rojas Capital <{smtp_email}>"
        msg["To"] = to_email
        msg.set_content(
            f"Hola,\n\nTu código de recuperación para ATLAS es: {code}\n\n"
            "Este código vence en 15 minutos.\n\n— Rojas Capital"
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
    rst_ident = f"rst:{clean_email}"
    if _login_locked(rst_ident):
        return False, "Demasiados intentos fallidos. Espera 5 minutos y solicita un código nuevo."
    new_hash = _hash_pw(new_password)
    user_name = ""
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT code, expires_at FROM password_resets WHERE email = ?",
            (clean_email,),
        ).fetchone()
        if not row:
            return False, "Primero solicita un código de recuperación."
        saved_code, expires_at = row
        if not hmac.compare_digest(str(saved_code), code.strip()):
            _login_note_fail(rst_ident)
            if _login_locked(rst_ident):
                conn.execute("DELETE FROM password_resets WHERE email = ?", (clean_email,))
                return False, "Demasiados intentos fallidos. El código fue invalidado; solicita uno nuevo."
            return False, "El código ingresado es incorrecto."
        if datetime.now() > datetime.fromisoformat(expires_at):
            conn.execute("DELETE FROM password_resets WHERE email = ?", (clean_email,))
            return False, "El código expiró. Solicita uno nuevo."
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE email = ?",
            (new_hash, clean_email),
        )
        name_row = conn.execute("SELECT name FROM users WHERE email = ?", (clean_email,)).fetchone()
        user_name = name_row[0] if name_row and name_row[0] else clean_email.split("@")[0]
        conn.execute("DELETE FROM password_resets WHERE email = ?", (clean_email,))
    _login_clear(rst_ident)
    _backup_user_cloud(user_name, "", clean_email, new_hash)
    return True, "Contraseña actualizada. Ya puedes iniciar sesión."


ELEVENLABS_VOICE_FEMALE = "ByzPpv6d6pT90CCpgb7k"
ELEVENLABS_VOICE_MALE = "uVQJkJyDYtxfcjY6IpMj"
ELEVENLABS_VOICE_ID = ELEVENLABS_VOICE_FEMALE


def _clean_display_text(raw: str) -> str:
    t = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", raw)
    t = re.sub(r"[#*_`>]+", " ", t)
    return " ".join(t.split())


def _clean_speech_text(raw: str) -> str:
    t = _clean_display_text(raw)
    # Quitar URLs para que la voz no deletree enlaces
    t = re.sub(r"https?://\S+", " ", t)
    # Quitar emojis y símbolos decorativos para lectura fluida
    t = re.sub(r"[🌐📊📈📉⚡🚀✅⚠️🎯🛡️📌💬🧹🎙️🔇📎✨🔥💡🎓🔧🤖🧠🪙💎]+", " ", t)
    # Quitar comas de miles estilo inglés (95,432.50 -> 95432.50) para que la voz lea el número completo
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    # Acortar decimales largos (>= 3 decimales en precios >= 1) para sonar más humano
    def _round_spoken_num(m: re.Match) -> str:
        s = m.group(0)
        try:
            v = float(s)
            if v >= 100:
                return f"{v:.0f}" if abs(v - round(v)) < 0.05 else f"{v:.2f}"
            if v >= 1:
                return f"{v:.2f}"
            return f"{v:.4f}".rstrip("0").rstrip(".")
        except Exception:
            return s
    t = re.sub(r"\b\d+\.\d{3,}\b", _round_spoken_num, t)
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
    # Ratios y términos técnicos a lenguaje hablado natural (español fluido)
    t = re.sub(r"\b(\d+)\s*x\s*[–\-]\s*(\d+)\s*x\b", r"de \1 a \2 equis", t, flags=re.I)
    t = re.sub(r"\b(\d+)\s*x\b", r"\1 equis", t, flags=re.I)
    t = re.sub(r"\b1\s*:\s*(\d+(?:\.\d+)?)\b", r"uno a \1", t)
    t = re.sub(r"\bR\s*:\s*R\b", "riesgo beneficio", t, flags=re.I)
    t = re.sub(r"\bP\s*/\s*L\b", "ganancia o pérdida", t, flags=re.I)
    t = re.sub(r"\bSL\b", "stop loss", t)
    t = re.sub(r"\bTP\s*1\b", "primer take profit", t, flags=re.I)
    t = re.sub(r"\bTP\s*2\b", "segundo take profit", t, flags=re.I)
    t = re.sub(r"\bTP\b", "take profit", t)
    t = re.sub(r"\bMACD\b", "mac de", t, flags=re.I)
    t = re.sub(r"\bEMA\s*200\b", "media de 200", t, flags=re.I)
    t = re.sub(r"\bEMA\s*50\b", "media de 50", t, flags=re.I)
    t = re.sub(r"\bEMA\s*20\b", "media de 20", t, flags=re.I)
    t = re.sub(r"\bRSI\s*(?:\(\s*\d+\s*\))?", "erre ese i", t, flags=re.I)
    t = re.sub(r"\bADX\s*(?:\(\s*\d+\s*\))?", "a de equis", t, flags=re.I)
    t = re.sub(r"\bATR\s*(?:\(\s*\d+\s*\))?", "a te erre", t, flags=re.I)
    t = re.sub(r"\bOTC\b", "o te ce", t)
    t = re.sub(r"\bSMC\b", "smart money", t)
    t = re.sub(r"(?:\ben\s+)?\b1D\b", "en gráfico diario", t)
    t = re.sub(r"(?:\ben\s+)?\b4H\b", "en cuatro horas", t)
    t = re.sub(r"(?:\ben\s+)?\b1H\b", "en una hora", t)
    t = re.sub(r"\bBTC\b", "bitcoin", t)
    t = re.sub(r"\bETH\b", "ethereum", t)
    t = t.replace("/", " contra ").replace("|", ". ").replace("•", ". ").replace("·", ", ").replace("=", " en ")
    t = t.replace("—", ", ").replace("–", ", ")
    # Pausas naturales entre frases para evitar lectura acelerada
    t = re.sub(r"\s*[;:]+\s*", ", ", t)
    t = re.sub(r"\.{2,}", ".", t)
    t = re.sub(r",\s*,+", ", ", t)
    t = re.sub(r"\.\s*,", ".", t)
    t = re.sub(r",\s*\.", ".", t)
    t = re.sub(r"\s+([.,])", r"\1", t)
    return " ".join(t.split()).strip()


def _render_voice_wave(audio_bytes: bytes, spoken_text: str = "", autoplay: bool = True, show_orb: bool = True):
    """Visualizador orbital 3D de partículas idéntico al estilo Obsidian LARP: esfera 3D de puntos, órbitas con satélites luminosos, picos radiales reactivos a la voz y subtítulo centrado."""
    import json as _json
    b64 = base64.b64encode(audio_bytes).decode("ascii")
    if not show_orb:
        auto_attr = "autoplay" if autoplay else ""
        components.html(
            f"""
            <audio id="atlas_hero_audio" {auto_attr} playsinline style="display:none;width:0;height:0;visibility:hidden;">
              <source src="data:audio/mp3;base64,{b64}" type="audio/mpeg">
            </audio>
            <script>
              (function(){{
                const a = document.getElementById("atlas_hero_audio");
                if (!a) return;
                const tryPlay = () => a.play().catch(() => {{}});
                tryPlay();
                try {{
                  window.parent.document.addEventListener("pointerdown", tryPlay, {{ once: true }});
                  window.parent.document.addEventListener("keydown", tryPlay, {{ once: true }});
                }} catch(e) {{}}
              }})();
            </script>
            """,
            height=0,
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


_EL_TTS_MEM_CACHE: dict[tuple[str, str, str], bytes] = {}

_VOICE_SPEED_PROFILES = {
    "Pausada": {"el_speed": 0.87, "edge_rate": "-18%", "edge_pitch": "-2Hz"},
    "Natural": {"el_speed": 0.92, "edge_rate": "-12%", "edge_pitch": "-2Hz"},
    "Ágil":    {"el_speed": 0.98, "edge_rate": "-5%",  "edge_pitch": "-1Hz"},
}


def _cached_tts_audio(
    speech_text: str,
    v_gender: str,
    el_key: str,
    el_voice_id: str,
    voice_speed: str = "Natural",
) -> tuple[bytes, str]:
    """Sintetiza audio TTS calmado y natural (ElevenLabs -> Edge Neural -> gTTS) con caché."""
    prof = _VOICE_SPEED_PROFILES.get(voice_speed, _VOICE_SPEED_PROFILES["Natural"])
    el_err = ""
    if el_key and el_voice_id:
        _ck = (el_voice_id, voice_speed, speech_text)
        if _ck in _EL_TTS_MEM_CACHE:
            return _EL_TTS_MEM_CACHE[_ck], f"elevenlabs:{el_voice_id}"
        try:
            url = f"https://api.elevenlabs.io/v1/text-to-speech/{el_voice_id}"
            headers = {
                "xi-api-key": el_key.strip(),
                "Content-Type": "application/json",
                "Accept": "audio/mpeg",
            }
            base_settings = {
                "stability": 0.62,
                "similarity_boost": 0.78,
                "style": 0.12,
                "use_speaker_boost": True,
            }
            payload = {
                "text": speech_text,
                "model_id": "eleven_multilingual_v2",
                "voice_settings": {**base_settings, "speed": prof["el_speed"]},
            }
            resp = requests.post(url, json=payload, headers=headers, timeout=14)
            if resp.status_code in (400, 422):
                # Respaldo si el plan/modelo de ElevenLabs no acepta el campo speed
                payload["voice_settings"] = base_settings
                resp = requests.post(url, json=payload, headers=headers, timeout=14)
            if resp.status_code == 200 and resp.content:
                _EL_TTS_MEM_CACHE[_ck] = resp.content
                return resp.content, f"elevenlabs:{el_voice_id}"
            else:
                el_err = f"HTTP {resp.status_code}"
                try:
                    detail = resp.json().get("detail", {})
                    if isinstance(detail, dict) and detail.get("message"):
                        el_err += f" ({detail['message'][:90]})"
                    elif isinstance(detail, str):
                        el_err += f" ({detail[:90]})"
                except Exception:
                    pass
                print(f"[ATLAS TTS] ElevenLabs falló: {el_err}")
        except Exception as exc:
            el_err = str(exc)[:80]
            print(f"[ATLAS TTS] ElevenLabs excepción: {el_err}")
    elif not el_key:
        el_err = "sin ELEVENLABS_API_KEY"

    try:
        import edge_tts
        from concurrent.futures import ThreadPoolExecutor

        async def _gen_edge_voice(voice_name: str) -> bytes:
            communicate = edge_tts.Communicate(
                speech_text,
                voice_name,
                rate=prof["edge_rate"],
                pitch=prof["edge_pitch"],
            )
            audio_chunks = bytearray()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_chunks.extend(chunk["data"])
            return bytes(audio_chunks)

        def _run_edge_sync() -> bytes:
            # Voz masculina cálida y pausada en español neutro/latino
            voice_pool = (
                "es-VE-SebastianNeural",
                "es-CO-GonzaloNeural",
                "es-MX-JorgeNeural",
                "es-US-AlonsoNeural",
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
                audio_bytes = pool.submit(_run_edge_sync).result(timeout=12)
        except RuntimeError:
            audio_bytes = _run_edge_sync()

        if audio_bytes:
            return audio_bytes, f"edge_fallback ({el_err})"
    except Exception:
        pass

    try:
        from gtts import gTTS

        buf = io.BytesIO()
        tts = gTTS(text=speech_text, lang="es", slow=False)
        tts.write_to_fp(buf)
        buf.seek(0)
        return buf.read(), f"gtts_fallback ({el_err})"
    except Exception:
        return b"", f"error ({el_err})"


def speak_atlas(text: str, autoplay: bool = True, force: bool = False, show_orb: bool = True):
    text = re.sub(r"\$([0-9][0-9,\.]*)", r"\1 dólares", str(text or "")).replace("$", " dólares ")
    """Genera audio natural y calmado en español (con caché) y lo muestra con el orbe."""
    if autoplay and not force:
        if st.session_state.get("_audio_emitted_this_run", False):
            return
        st.session_state["_audio_emitted_this_run"] = True

    display_text = _clean_display_text(text)
    speech_text = _clean_speech_text(text)
    if not speech_text:
        return
    el_key = (st.session_state.get("elevenlabs_key") or _get_secret("ELEVENLABS_API_KEY") or "").strip()
    v_gender = "Hombre"  # Voz masculina venezolana fija
    v_speed = str(st.session_state.get("voice_speed", "Natural"))
    active_el_voice = ELEVENLABS_VOICE_MALE if v_gender == "Hombre" else ELEVENLABS_VOICE_FEMALE
    audio_bytes, tts_src = _cached_tts_audio(speech_text, v_gender, el_key, active_el_voice, voice_speed=v_speed)
    st.session_state["_last_tts_source"] = tts_src
    if audio_bytes:
        _render_voice_wave(audio_bytes, spoken_text=display_text, autoplay=autoplay, show_orb=show_orb)

_init_db()
st.session_state["_audio_emitted_this_run"] = False

if "user" not in st.session_state:
    st.session_state["user"] = None
if "market_tab" not in st.session_state:
    st.session_state["market_tab"] = "Spot"
if "active_view" not in st.session_state:
    st.session_state["active_view"] = "home_ui"
if "voice_auto" not in st.session_state:
    st.session_state["voice_auto"] = True
if "voice_gender" not in st.session_state:
    st.session_state["voice_gender"] = "Hombre"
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
_qp_lt = (st.query_params.get("lt") or "").strip().lower()
if _qp_lt in {"inicio", "login", "register"}:
    st.session_state["landing_tab"] = _qp_lt
    try:
        del st.query_params["lt"]
    except Exception:
        pass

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
            .block-container { padding-top: 1.0rem; padding-bottom: 3rem; max-width: 100% !important; width: 100% !important; padding-left: 0.5rem !important; padding-right: 0.5rem !important; }
            [data-testid="stAppViewContainer"] {
                background: radial-gradient(circle at 20% 20%, rgba(16,232,138,0.10) 0%, transparent 45%),
                            radial-gradient(circle at 80% 10%, rgba(56,189,248,0.08) 0%, transparent 40%),
                            #0D0E14 !important;
            }
            .block-container { padding-top: 1.0rem; padding-bottom: 3rem; max-width: 100% !important; width: 100% !important; padding-left: 0.5rem !important; padding-right: 0.5rem !important; }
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
                background: #111827 !important;
                border: 1px solid #273244 !important;
                border-radius: 8px !important;
                color: #E5E7EB !important;
                font-weight: 600 !important;
                box-shadow: 0 1px 2px rgba(0, 0, 0, 0.35) !important;
                transition: background 0.14s ease, border-color 0.14s ease !important;
            }
            .stButton > button:hover {
                background: #1A2436 !important;
                border-color: #3B4B63 !important;
            }
            .stButton > button[kind="primary"] {
                background: #0284C7 !important;
                border: 1px solid #0369A1 !important;
                color: #FFFFFF !important;
                font-weight: 600 !important;
                box-shadow: 0 1px 2px rgba(0, 0, 0, 0.40), inset 0 1px 0 rgba(255, 255, 255, 0.12) !important;
            }
            .stButton > button[kind="primary"]:hover {
                background: #0369A1 !important;
                border-color: #0284C7 !important;
            }
            .stButton > button[kind="primary"] * { color: #FFFFFF !important; }
            .hero-badge {
                display:inline-flex;align-items:center;gap:8px;
                background:rgba(14,165,233,0.10);border:1px solid rgba(56,189,248,0.28);
                border-radius:6px;padding:0.28rem 0.85rem;font-size:0.78rem;font-weight:600;color:#BAE6FD !important;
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
            .shots-grid { display: grid; grid-template-columns: 1fr; gap: 1.8rem; margin-top: 1.4rem; }
            .shot-card {
                background: rgba(15, 21, 33, 0.96); border: 1px solid rgba(148, 163, 184, 0.16);
                border-radius: 14px; padding: 1.1rem; box-shadow: 0 10px 26px rgba(0, 0, 0, 0.40);
                transition: border-color 0.18s ease;
            }
            .shot-card:hover { border-color: rgba(148, 163, 184, 0.34); }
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
                background: #111827 !important;
                border: 1px solid #2B3A52 !important;
                border-radius: 8px !important;
                color: #F8FAFC !important;
                font-weight: 600 !important;
                font-size: 0.86rem !important;
                padding: 0.38rem 0.95rem !important;
                box-shadow: 0 1px 2px rgba(0,0,0,0.35) !important;
                transition: background 0.14s ease, border-color 0.14s ease !important;
            }
            .st-key-top_nav_login button:hover {
                background: #1E293B !important;
                border-color: #475569 !important;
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
                background: #0284C7 !important;
                border: 1px solid #0369A1 !important;
                color: #FFFFFF !important;
                border-radius: 8px !important;
                box-shadow: 0 1px 2px rgba(0,0,0,0.35) !important;
            }
            .st-key-top_nav_login button:hover {
                background: #0369A1 !important;
                border-color: #0284C7 !important;
                color: #FFFFFF !important;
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
        if cur_lt not in {"inicio", "login", "register"}:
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
            # --- 1. CSS pantalla completa + botones reales de auth flotantes sobre el navbar ---
            st.markdown(
                """
                <style>
                header[data-testid="stHeader"],
                [data-testid="stToolbar"],
                [data-testid="stDecoration"],
                [data-testid="stStatusWidget"],
                #MainMenu,
                footer {
                    display: none !important;
                    visibility: hidden !important;
                    height: 0 !important;
                    min-height: 0 !important;
                }
                html, body, [data-testid="stAppViewContainer"], .stApp, section.main {
                    background: #020608 !important;
                    background-color: #020608 !important;
                    overflow-x: hidden !important;
                    min-height: 100dvh !important;
                    width: 100% !important;
                    margin: 0 !important;
                    padding: 0 !important;
                }
                html body [data-testid="stMainBlockContainer"],
                html body .block-container {
                    max-width: 100% !important;
                    width: 100% !important;
                    padding: 0 !important;
                    margin: 0 !important;
                }
                /* v153: la pagina exterior se ve COMPLETA: el iframe ocupa el
                   alto real visible (100dvh) y su contenedor no deja el hueco
                   de 900px que cortaba el hero en pantallas altas/bajas. */
                .element-container:has(iframe[height="900"]) {
                    height: 100dvh !important;
                    min-height: 100dvh !important;
                }
                iframe[height="900"] {
                    position: fixed !important;
                    inset: 0 !important;
                    width: 100% !important;
                    height: 100dvh !important;
                    border: none !important;
                    display: block !important;
                    z-index: 100 !important;
                    background: #020608 !important;
                }
                /* Real Streamlit auth buttons positioned cleanly inside top-right navbar slot */
                .st-key-atlas_hero_auth_wrap {
                    position: fixed !important;
                    top: 22px !important;
                    right: 40px !important;
                    z-index: 2147483647 !important;
                    width: auto !important;
                    margin: 0 !important;
                    padding: 0 !important;
                    display: flex !important;
                    align-items: center !important;
                }
                .st-key-atlas_hero_auth_wrap [data-testid="stHorizontalBlock"] {
                    gap: 12px !important;
                    align-items: center !important;
                    flex-wrap: nowrap !important;
                    width: auto !important;
                }
                .st-key-atlas_hero_auth_wrap [data-testid="stColumn"] {
                    width: auto !important;
                    flex: 0 0 auto !important;
                    min-width: 0 !important;
                }
                .st-key-hero_btn_login button {
                    background: transparent !important;
                    border: none !important;
                    box-shadow: none !important;
                    color: #CBD5DC !important;
                    font-size: 10.5px !important;
                    font-weight: 600 !important;
                    letter-spacing: 0.11em !important;
                    text-transform: uppercase !important;
                    padding: 7px 10px !important;
                    min-height: 32px !important;
                    height: 32px !important;
                    white-space: nowrap !important;
                    transition: color 0.16s ease !important;
                }
                .st-key-hero_btn_login button:hover {
                    color: #FFFFFF !important;
                    background: transparent !important;
                }
                .st-key-hero_btn_login button p,
                .st-key-hero_btn_login button span {
                    color: inherit !important;
                    font-size: 10.5px !important;
                    font-weight: 600 !important;
                    letter-spacing: 0.11em !important;
                }
                .st-key-hero_btn_register button {
                    background: rgba(255, 255, 255, 0.06) !important;
                    border: 1px solid rgba(255, 255, 255, 0.24) !important;
                    border-radius: 4px !important;
                    box-shadow: inset 0 1px 0 rgba(255,255,255,0.12) !important;
                    color: #F4F7F9 !important;
                    font-size: 10.5px !important;
                    font-weight: 600 !important;
                    letter-spacing: 0.11em !important;
                    text-transform: uppercase !important;
                    padding: 7px 18px !important;
                    min-height: 32px !important;
                    height: 32px !important;
                    white-space: nowrap !important;
                    transition: all 0.18s ease !important;
                }
                .st-key-hero_btn_login button:active, .st-key-hero_btn_register button:active {
                    transform: scale(0.95) !important;
                    transition-duration: 0.08s !important;
                }
                .st-key-hero_btn_register button:hover {
                    background: rgba(255, 255, 255, 0.16) !important;
                    border-color: rgba(255, 255, 255, 0.55) !important;
                    color: #FFFFFF !important;
                }
                .st-key-hero_btn_register button p,
                .st-key-hero_btn_register button span {
                    color: inherit !important;
                    font-size: 10.5px !important;
                    font-weight: 600 !important;
                    letter-spacing: 0.11em !important;
                }
                @media (max-width: 900px) {
                    .st-key-atlas_hero_auth_wrap {
                        top: 14px !important;
                        right: 14px !important;
                    }
                    .st-key-hero_btn_register button {
                        padding: 6px 11px !important;
                    }
                }
                </style>
                """,
                unsafe_allow_html=True,
            )

            # Botones REALES de Streamlit (nunca bloqueados por sandbox de iframe)
            with st.container(key="atlas_hero_auth_wrap"):
                _ha1, _ha2 = st.columns([1, 1], vertical_alignment="center")
                with _ha1:
                    if st.button("INICIAR SESIÓN", key="hero_btn_login"):
                        st.session_state["landing_tab"] = "login"
                        st.rerun()
                with _ha2:
                    if st.button("REGISTRARSE", key="hero_btn_register"):
                        st.session_state["landing_tab"] = "register"
                        st.rerun()

            _ga_id = (_get_secret("GA_MEASUREMENT_ID") or "").strip()
            if _ga_id and _ga_id.startswith("G-"):
                components.html(
                    f"""<script async src="https://www.googletagmanager.com/gtag/js?id={_ga_id}"></script>
                    <script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}
                    gtag('js',new Date());gtag('config','{_ga_id}');</script>""",
                    height=0,
                )

            _wa_num = re.sub(r"\D", "", _get_secret("WHATSAPP_NUMBER") or "")
            _wa_href = f"https://wa.me/{_wa_num}?text=Hola%2C%20vengo%20de%20Atlas%20Cloud" if _wa_num else ""

            _hero_html = """<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet" />
  <style>
    :root {
      --bg: #030306;
      --surface: rgba(14, 14, 22, 0.72);
      --border: rgba(255, 255, 255, 0.10);
      --border-hi: rgba(167, 139, 250, 0.45);
      --violet: #A855F7;
      --lavender: #C4B5FD;
      --magenta: #D946EF;
      --text: #F8F8FC;
      --muted: #9898AC;
      --ease: cubic-bezier(0.22, 1, 0.36, 1);
    }
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }
    html, body {
      width: 100%; min-height: 100%; overflow-x: hidden; overflow-y: auto;
      background: var(--bg); color: var(--text);
      scroll-behavior: smooth;
      -webkit-font-smoothing: antialiased;
    }
    a { color: inherit; text-decoration: none; }

    /* Minimal Top Bar — leaves space top-right for parent Streamlit auth buttons */
    .topbar {
      position: fixed; top: 0; left: 0; right: 0; height: 68px; z-index: 100;
      display: flex; align-items: center; justify-content: space-between;
      padding: 0 320px 0 40px;
      background: rgba(3, 3, 6, 0.52);
      backdrop-filter: blur(18px);
      -webkit-backdrop-filter: blur(18px);
      border-bottom: 1px solid rgba(255, 255, 255, 0.06);
    }
    .brand { display: flex; align-items: center; gap: 10px; font-weight: 600; font-size: 0.96rem; letter-spacing: -0.015em; }
    .brand-mark {
      width: 26px; height: 26px; border-radius: 7px;
      background: linear-gradient(135deg, #1A1628, #0D0D14);
      border: 1px solid rgba(196, 181, 253, 0.34);
      display: flex; align-items: center; justify-content: center;
      box-shadow: 0 0 18px rgba(168, 85, 247, 0.28);
    }
    .nav-links { display: flex; align-items: center; gap: 28px; font-size: 0.80rem; color: var(--muted); font-weight: 400; letter-spacing: 0.01em; }
    .nav-links a { transition: color 0.2s var(--ease); }
    .nav-links a:hover { color: #fff; }

    /* Hero — Pure Jet-Black + 3D Sinusoidal Particle Wave */
    .hero {
      position: relative; min-height: 100vh; width: 100%;
      display: flex; flex-direction: column; align-items: center; justify-content: center;
      padding: 96px 28px 180px 28px; text-align: center;
      overflow: hidden;
      background:
        radial-gradient(680px 380px at 50% 62%, rgba(168, 85, 247, 0.20) 0%, rgba(3, 3, 6, 0) 70%),
        #030306;
    }
    #waveCanvas {
      position: absolute; inset: 0; width: 100%; height: 100%; z-index: 1; pointer-events: none;
    }
    .hero-inner {
      position: relative; z-index: 3; max-width: 720px; display: flex; flex-direction: column; align-items: center; gap: 18px;
      animation: fadeUp 0.9s var(--ease) both;
    }
    @keyframes fadeUp {
      from { opacity: 0; transform: translateY(18px); }
      to { opacity: 1; transform: translateY(0); }
    }
    .hero-kicker {
      font-size: 0.72rem; letter-spacing: 0.16em; text-transform: uppercase; color: var(--lavender);
      padding: 5px 14px; border-radius: 999px;
      border: 1px solid rgba(196, 181, 253, 0.24);
      background: rgba(168, 85, 247, 0.08);
    }
    .hero-title {
      font-size: clamp(2.8rem, 6vw, 4.9rem);
      font-weight: 500; line-height: 1.03; letter-spacing: -0.04em;
      background: linear-gradient(180deg, #FFFFFF 35%, #A5A5C2 100%);
      -webkit-background-clip: text; color: transparent;
    }
    .hero-sub {
      font-size: 0.96rem; line-height: 1.62; color: var(--muted); max-width: 470px; font-weight: 400;
    }
    .hero-actions { display: flex; align-items: center; gap: 12px; margin-top: 8px; flex-wrap: wrap; justify-content: center; }
    .btn-ghost-pill {
      display: inline-flex; align-items: center; gap: 8px;
      padding: 10px 22px; border-radius: 999px;
      background: rgba(255, 255, 255, 0.05); border: 1px solid rgba(255, 255, 255, 0.16);
      color: #fff; font-size: 0.82rem; font-weight: 500;
      transition: all 0.22s var(--ease);
    }
    .btn-ghost-pill:hover {
      background: rgba(168, 85, 247, 0.18); border-color: var(--border-hi);
      transform: translateY(-2px); box-shadow: 0 0 28px rgba(168, 85, 247, 0.28);
    }

    /* Section 2 — Visión / Misión with Center Vertical Particle Ribbon */
    .vm-sec {
      position: relative; min-height: 82vh; max-width: 1180px; margin: 0 auto;
      padding: 110px 44px;
      display: grid; grid-template-columns: 1fr 220px 1fr; align-items: center; gap: 28px;
      overflow: hidden;
    }
    .vm-col h2 {
      font-size: clamp(2.1rem, 3.8vw, 3.1rem); font-weight: 500; letter-spacing: -0.035em; margin-bottom: 14px;
    }
    .vm-col p {
      font-size: 0.90rem; line-height: 1.65; color: var(--muted); max-width: 340px;
    }
    .vm-left { align-self: start; padding-top: 16px; }
    .vm-right { align-self: end; justify-self: end; text-align: right; padding-bottom: 16px; }
    .vm-right p { margin-left: auto; }
    .vm-ribbon {
      position: relative; height: 420px; width: 100%;
    }
    #ribbonCanvas { width: 100%; height: 100%; display: block; }

    /* Section 3 — 3D Neon Violet Concentric Ring Portal */
    .portal-sec {
      position: relative; min-height: 88vh; max-width: 1180px; margin: 0 auto;
      padding: 96px 44px 104px 44px;
      display: flex; flex-direction: column; justify-content: flex-end;
      overflow: hidden;
    }
    .portal-stage {
      position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; pointer-events: none;
    }
    .p-glow {
      position: absolute; width: 380px; height: 380px; border-radius: 50%;
      background: radial-gradient(circle, rgba(217, 70, 239, 0.34) 0%, rgba(124, 58, 237, 0.24) 38%, rgba(3, 3, 6, 0) 70%);
      filter: blur(18px);
      animation: pPulse 5.2s ease-in-out infinite;
    }
    @keyframes pPulse { 0%,100% { transform: scale(1); opacity: 0.85; } 50% { transform: scale(1.09); opacity: 1; } }
    .p-ring-outer {
      position: absolute; width: 280px; height: 280px; border-radius: 50%;
      border: 22px solid transparent;
      background: linear-gradient(#030306, #030306) padding-box,
                  conic-gradient(from 0deg, #D946EF, #7C3AED, #F5F3FF, #A855F7, #D946EF) border-box;
      box-shadow: 0 0 60px rgba(168, 85, 247, 0.55), inset 0 0 38px rgba(217, 70, 239, 0.35);
      transform: rotateX(48deg) rotateY(-18deg);
      animation: ringSpin 11s linear infinite;
    }
    .p-ring-inner {
      position: absolute; width: 170px; height: 170px; border-radius: 50%;
      border: 10px solid transparent;
      background: linear-gradient(#030306, #030306) padding-box,
                  conic-gradient(from 180deg, #FFFFFF, #A855F7, #EC4899, #FFFFFF) border-box;
      box-shadow: 0 0 34px rgba(196, 181, 253, 0.5);
      transform: rotateX(52deg) rotateY(14deg);
      animation: ringSpinRev 7.5s linear infinite;
    }
    @keyframes ringSpin { from { transform: rotateX(48deg) rotateY(-18deg) rotateZ(0deg); } to { transform: rotateX(48deg) rotateY(-18deg) rotateZ(360deg); } }
    @keyframes ringSpinRev { from { transform: rotateX(52deg) rotateY(14deg) rotateZ(0deg); } to { transform: rotateX(52deg) rotateY(14deg) rotateZ(-360deg); } }

    .portal-bottom {
      position: relative; z-index: 4; display: flex; align-items: flex-end; justify-content: space-between; gap: 24px; flex-wrap: wrap;
    }
    .portal-title {
      font-size: clamp(1.9rem, 3.8vw, 3rem); font-weight: 500; letter-spacing: -0.025em; line-height: 1.08;
      text-transform: uppercase;
    }
    .portal-sub { font-size: 0.88rem; color: var(--muted); max-width: 420px; margin-top: 10px; line-height: 1.55; }

    /* Compact Cards Row (Spot / Futuros / OTC / Bots) */
    .grid-sec { max-width: 1120px; margin: 0 auto; padding: 64px 44px 86px 44px; }
    .cards-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin-top: 28px; }
    .glass-c {
      padding: 24px; border-radius: 16px; background: var(--surface); border: 1px solid var(--border);
      transition: transform 0.25s var(--ease), border-color 0.25s var(--ease);
    }
    .glass-c:hover { transform: translateY(-3px); border-color: var(--border-hi); }
    .glass-c h3 { font-size: 1rem; font-weight: 600; margin-bottom: 8px; }
    .glass-c p { font-size: 0.84rem; color: var(--muted); line-height: 1.58; }

    .reveal { opacity: 0; transform: translateY(24px); transition: opacity 0.7s var(--ease), transform 0.7s var(--ease); }
    .reveal.in { opacity: 1; transform: translateY(0); }

    footer {
      max-width: 1120px; margin: 0 auto; padding: 30px 44px 54px 44px;
      border-top: 1px solid rgba(255, 255, 255, 0.08);
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px;
      font-size: 0.78rem; color: var(--muted);
    }

    @media (max-width: 900px) {
      .topbar { padding: 0 20px; }
      .nav-links { display: none; }
      .vm-sec { grid-template-columns: 1fr; text-align: left; padding: 72px 24px; }
      .vm-right { text-align: left; justify-self: start; }
      .vm-right p { margin-left: 0; }
      .vm-ribbon { height: 180px; }
      .cards-3 { grid-template-columns: 1fr; }
      .portal-sec { padding: 80px 24px; }
      .grid-sec { padding: 48px 24px 64px 24px; }
    }
  </style>
</head>
<body>
  <header class="topbar">
    <a class="brand" href="#inicio">
      <span class="brand-mark">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none"><path d="M12 3L20 20H16.2L12 10.6L7.8 20H4L12 3Z" fill="#F5F3FF"/></svg>
      </span>
      <span>Atlas Cloud</span>
    </a>
    <nav class="nav-links">
      <a href="#vision">Visión</a>
      <a href="#portal">Mercados</a>
      <a href="#detalles">Detalles</a>
    </nav>
  </header>

  <section class="hero" id="inicio">
    <canvas id="waveCanvas"></canvas>
    <div class="hero-inner">
      <div class="hero-kicker">Atlas Cloud · Mercados en vivo</div>
      <h1 class="hero-title">El precio habla.<br/>Atlas lo traduce.</h1>
      <p class="hero-sub">Spot, Futuros y OTC en un solo lugar. Precios reales, lectura al cierre de vela y tus bots andando 24/7.</p>
      <div class="hero-actions">
        <a class="btn-ghost-pill" href="#vision">Explorar →</a>
        <a class="btn-ghost-pill" href="#detalles">Qué incluye</a>
      </div>
    </div>
  </section>

  <section class="vm-sec reveal" id="vision">
    <div class="vm-col vm-left">
      <h2>Visión</h2>
      <p>Que tengas un panel limpio y directo donde solo ves datos reales, sin pantallas recargadas ni números inventados.</p>
    </div>
    <div class="vm-ribbon">
      <canvas id="ribbonCanvas"></canvas>
    </div>
    <div class="vm-col vm-right">
      <h2>Misión</h2>
      <p>Reunir Spot, Futuros, OTC, Wallet, Bots y Perfil en una sola web rápida para que revises cada entrada al cierre de vela.</p>
    </div>
  </section>

  <section class="portal-sec reveal" id="portal">
    <div class="portal-stage">
      <div class="p-glow"></div>
      <div class="p-ring-outer"></div>
      <div class="p-ring-inner"></div>
    </div>
    <div class="portal-bottom">
      <div>
        <div class="portal-title">Más allá de<br/>un gráfico</div>
        <p class="portal-sub">Tus resultados reales en Wallet y Perfil, voz natural integrada al entrar y bots en DEMO o solo alerta revisando cada cierre de vela.</p>
      </div>
      <a class="btn-ghost-pill" href="#inicio">Volver arriba ↑</a>
    </div>
  </section>

  <section class="grid-sec reveal" id="detalles">
    <div class="cards-3">
      <div class="glass-c">
        <h3>Tus números, sin maquillaje</h3>
        <p>Precios directos de Binance y otros feeds públicos. Tu Wallet y Perfil arrancan en cero hasta que registras tus operaciones.</p>
      </div>
      <div class="glass-c">
        <h3>Al cierre de vela</h3>
        <p>Cada lectura se confirma cuando la vela cierra. Si el mercado está lateral o sin fuerza, te dice esperar.</p>
      </div>
      <div class="glass-c">
        <h3>Todo en una pantalla</h3>
        <p>Spot, Futuros, OTC, Wallet, Bots, Rendimiento y Perfil conectados sin andar saltando entre cinco apps.</p>
      </div>
    </div>
  </section>

  <footer>
    <span style="display:inline-flex;align-items:center;gap:10px;"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 380 84" height="24" style="vertical-align:middle;opacity:0.88;"><g fill="#B8BEC9"><path d="M8 10 H102 C112 10 116 17 112 27 L86 76 H70 L93 30 C95 26 93 23 88 23 H32 L8 10 Z"/><path d="M36 33 H78 C84 33 87 38 84 44 L66 76 H52 L67 47 C69 44 67 42 64 42 H49 L36 33 Z"/></g><text x="132" y="45" fill="#DCE1E8" font-family="Inter,Arial,sans-serif" font-size="38" font-weight="700" letter-spacing="5">ROJAS</text><text x="134" y="70" fill="#9AA3B2" font-family="Inter,Arial,sans-serif" font-size="14.5" font-weight="500" letter-spacing="11.5">CAPITAL</text></svg> <span style="color:#64748B;">· Atlas Cloud · v1.4</span></span>
    <span id="waFoot">Datos reales en vivo. No es asesoría financiera.</span>
  </footer>

  <script>
    // 3D Flowing Dot-Matrix Particle Wave (Hero)
    (function(){
      const c = document.getElementById('waveCanvas');
      if (!c) return;
      const ctx = c.getContext('2d');
      let w = 0, h = 0, dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      let mx = 0, my = 0;
      window.addEventListener('mousemove', e => {
        mx = (e.clientX / window.innerWidth - 0.5) * 0.6;
        my = (e.clientY / window.innerHeight - 0.5) * 0.4;
      }, {passive: true});
      function resize(){
        w = c.clientWidth; h = c.clientHeight;
        c.width = Math.floor(w * dpr); c.height = Math.floor(h * dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
      resize(); window.addEventListener('resize', resize);

      let t = 0;
      const cols = 64, rows = 20;
      function draw(){
        t += 0.018;
        ctx.clearRect(0, 0, w, h);
        const baseY = h * 0.66;
        for (let r = 0; r < rows; r++){
          const rz = r / (rows - 1);
          const persp = 0.55 + rz * 0.95;
          for (let i = 0; i < cols; i++){
            const nx = (i / (cols - 1)) * 2 - 1;
            const wave =
              Math.sin(nx * 3.1 + t + rz * 2.2) * 34 +
              Math.cos(nx * 5.2 - t * 0.8 + rz * 3.0) * 16 +
              my * 28;
            const x = w * 0.5 + (nx + mx * 0.25) * w * 0.58 * persp;
            const y = baseY + (rz - 0.4) * 145 * persp + wave * persp;
            const glow = Math.max(0.08, Math.min(0.95, 0.22 + (1 - Math.abs(nx)) * 0.55 * persp + Math.sin(nx*4 + t)*0.18));
            const rad = 0.85 + persp * 1.15;
            ctx.beginPath();
            ctx.arc(x, y, rad, 0, Math.PI * 2);
            const isViolet = (i + r) % 3 === 0;
            ctx.fillStyle = isViolet ? `rgba(192,132,252,${glow})` : `rgba(248,248,255,${glow * 0.88})`;
            ctx.fill();
          }
        }
        requestAnimationFrame(draw);
      }
      draw();
    })();

    // Vertical flowing particle ribbon (Visión / Misión center)
    (function(){
      const c = document.getElementById('ribbonCanvas');
      if (!c) return;
      const ctx = c.getContext('2d');
      let w = 0, h = 0, dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      function resize(){
        w = c.clientWidth; h = c.clientHeight;
        c.width = Math.floor(w * dpr); c.height = Math.floor(h * dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
      resize(); window.addEventListener('resize', resize);
      let t = 0;
      function draw(){
        t += 0.02;
        ctx.clearRect(0, 0, w, h);
        const rows = 28, cols = 9;
        for (let r = 0; r < rows; r++){
          const ry = r / (rows - 1);
          const y = ry * h;
          const sway = Math.sin(ry * 4.5 + t) * 28;
          for (let i = 0; i < cols; i++){
            const nx = i / (cols - 1) - 0.5;
            const x = w * 0.5 + sway + nx * (w * 0.55) + Math.cos(ry * 6 - t)*8;
            const a = 0.25 + (1 - Math.abs(nx)*2) * 0.65;
            ctx.beginPath();
            ctx.arc(x, y, 1.5, 0, Math.PI * 2);
            ctx.fillStyle = i % 2 === 0 ? `rgba(196,181,253,${a})` : `rgba(255,255,255,${a*0.85})`;
            ctx.fill();
          }
        }
        requestAnimationFrame(draw);
      }
      draw();
    })();

    // Scroll Reveal
    (function(){
      const io = new IntersectionObserver((ents) => {
        for (const en of ents) if (en.isIntersecting) en.target.classList.add('in');
      }, {threshold: 0.14});
      document.querySelectorAll('.reveal').forEach(el => io.observe(el));
    })();

    // Optional WhatsApp link injection
    (function(){
      const waHref = "__WA_HREF__";
      if (waHref) {
        const f = document.getElementById('waFoot');
        if (f) {
          const a = document.createElement('a');
          a.href = waHref; a.target = '_blank';
          a.textContent = 'Soporte WhatsApp →';
          a.style.cssText = 'color:#C4B5FD;font-weight:500;margin-left:12px;';
          f.appendChild(a);
        }
      }
    })();
  </script>
</body>
</html>
""".replace("__WA_HREF__", _wa_href)

            components.html(_hero_html, height=900, scrolling=True)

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
            import base64 as _b64_glv3
            from pathlib import Path as _Path_glv3
            _glv3_bg_uri = ""
            try:
                _glv3_p = _Path_glv3(__file__).parent / "static" / "atlas_login_v3_bg.webp"
                if _glv3_p.exists():
                    _glv3_bg_uri = "data:image/webp;base64," + _b64_glv3.b64encode(_glv3_p.read_bytes()).decode("ascii")
            except Exception:
                _glv3_bg_uri = ""
            _glv3_bg_css = (
                f"url('{_glv3_bg_uri}')"
                if _glv3_bg_uri
                else "radial-gradient(62% 55% at 18% 24%, rgba(56,189,248,0.28) 0%, transparent 70%), linear-gradient(140deg, #02040A 0%, #050C1B 48%, #02060F 100%)"
            )

            st.markdown(
                f"""
                <style>
                header[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer {{
                    display: none !important; height: 0 !important;
                }}
                html, body, [data-testid="stAppViewContainer"], .stApp {{
                    background-color: #02050B !important;
                    background-image: {_glv3_bg_css} !important;
                    background-size: cover !important;
                    background-position: center center !important;
                    background-repeat: no-repeat !important;
                    background-attachment: fixed !important;
                }}
                .block-container {{
                    max-width: 100% !important;
                    padding: 1.4rem 1rem 2rem 1rem !important;
                    min-height: 100vh !important;
                    display: flex !important;
                    flex-direction: column !important;
                    justify-content: center !important;
                }}
                @keyframes glv3MorphLogin {{
                    0% {{ opacity: 0; transform: perspective(1100px) rotateY(-24deg) scale(0.86); filter: blur(7px) brightness(1.45); }}
                    45% {{ opacity: 0.72; transform: perspective(1100px) rotateY(6deg) scale(1.015); filter: blur(1px) brightness(1.18); }}
                    100% {{ opacity: 1; transform: perspective(1100px) rotateY(0deg) scale(1); filter: blur(0px) brightness(1); }}
                }}
                @keyframes glv3MorphReg {{
                    0% {{ opacity: 0; transform: perspective(1100px) rotateY(24deg) scale(0.86); filter: blur(7px) brightness(1.45); }}
                    45% {{ opacity: 0.72; transform: perspective(1100px) rotateY(-6deg) scale(1.015); filter: blur(1px) brightness(1.18); }}
                    100% {{ opacity: 1; transform: perspective(1100px) rotateY(0deg) scale(1); filter: blur(0px) brightness(1); }}
                }}
                @keyframes glv3EmblemPulse {{
                    0%, 100% {{ box-shadow: 0 0 18px rgba(56,189,248,0.45), inset 0 0 12px rgba(56,189,248,0.28); transform: scale(1); }}
                    50% {{ box-shadow: 0 0 32px rgba(56,189,248,0.82), inset 0 0 18px rgba(186,230,253,0.45); transform: scale(1.05); }}
                }}
                .glv3-emblem {{
                    width: 48px; height: 48px; margin: 0 auto 14px auto;
                    border-radius: 13px;
                    display: flex; align-items: center; justify-content: center;
                    background: linear-gradient(145deg, rgba(14,165,233,0.34), rgba(2,132,199,0.18));
                    border: 1px solid rgba(125,211,252,0.62);
                    animation: glv3EmblemPulse 2.8s ease-in-out infinite;
                }}
                .glv3-divider {{
                    display: flex; align-items: center; gap: 10px;
                    margin: 14px 0 8px 0; color: #64748B; font-size: 0.70rem; letter-spacing: 0.08em; text-transform: uppercase;
                }}
                .glv3-divider::before, .glv3-divider::after {{
                    content: ""; flex: 1; height: 1px;
                    background: linear-gradient(90deg, transparent, rgba(56,189,248,0.28), transparent);
                }}
                /* Corner brackets inside card */
                .glv3-corners {{
                    position: absolute; inset: 10px; pointer-events: none; z-index: 2;
                    background:
                      linear-gradient(#38BDF8, #38BDF8) top left / 18px 2px no-repeat,
                      linear-gradient(#38BDF8, #38BDF8) top left / 2px 18px no-repeat,
                      linear-gradient(#38BDF8, #38BDF8) top right / 18px 2px no-repeat,
                      linear-gradient(#38BDF8, #38BDF8) top right / 2px 18px no-repeat,
                      linear-gradient(#38BDF8, #38BDF8) bottom left / 18px 2px no-repeat,
                      linear-gradient(#38BDF8, #38BDF8) bottom left / 2px 18px no-repeat,
                      linear-gradient(#38BDF8, #38BDF8) bottom right / 18px 2px no-repeat,
                      linear-gradient(#38BDF8, #38BDF8) bottom right / 2px 18px no-repeat;
                    opacity: 0.55;
                    border-radius: 12px;
                }}
                @keyframes glv3Shine {{
                    0% {{ transform: translateX(-140%) skewX(-22deg); opacity: 0; }}
                    18% {{ opacity: 0.28; }}
                    46% {{ opacity: 0; }}
                    100% {{ transform: translateX(220%) skewX(-22deg); opacity: 0; }}
                }}
                /* Top floating navbar subtle glass */
                .st-key-glassy_navbar {{
                    max-width: 440px !important;
                    margin: 0 auto 1.1rem auto !important;
                    background: rgba(6, 12, 24, 0.56) !important;
                    backdrop-filter: blur(18px) !important;
                    -webkit-backdrop-filter: blur(18px) !important;
                    border: 1px solid rgba(56, 189, 248, 0.24) !important;
                    border-radius: 14px !important;
                }}
                /* SINGLE CENTERED GLASSY LOGIN FORM v3 CARD */
                .st-key-gv2_card {{
                    position: relative !important;
                    width: 100% !important;
                    max-width: 440px !important;
                    margin: 0.8rem auto 0 auto !important;
                    padding: 36px 34px 28px 34px !important;
                    background: linear-gradient(165deg, rgba(10, 20, 38, 0.72) 0%, rgba(4, 9, 20, 0.82) 100%) !important;
                    backdrop-filter: blur(28px) saturate(165%) !important;
                    -webkit-backdrop-filter: blur(28px) saturate(165%) !important;
                    border: 1px solid rgba(125, 211, 252, 0.42) !important;
                    border-radius: 22px !important;
                    box-shadow:
                        0 0 0 1px rgba(56, 189, 248, 0.14),
                        0 0 46px rgba(14, 165, 233, 0.24),
                        0 30px 76px rgba(0, 0, 0, 0.78),
                        inset 0 1px 0 rgba(224, 242, 254, 0.42),
                        inset 0 -1px 0 rgba(56, 189, 248, 0.26) !important;
                    animation: {'glv3MorphReg' if cur_lt == 'register' else 'glv3MorphLogin'} 0.68s cubic-bezier(0.22, 1, 0.36, 1) both !important;
                    overflow: hidden !important;
                }}
                .st-key-gv2_card::before {{
                    content: "" !important;
                    position: absolute !important;
                    top: 0; left: 16%; right: 16%; height: 2px;
                    background: linear-gradient(90deg, transparent, #38BDF8, #E0F2FE, #38BDF8, transparent);
                    box-shadow: 0 0 14px rgba(56, 189, 248, 0.85);
                    pointer-events: none !important;
                    z-index: 4 !important;
                }}
                .st-key-gv2_card::after {{
                    content: "" !important;
                    position: absolute !important;
                    top: 0; bottom: 0; left: 0; width: 44%;
                    background: linear-gradient(90deg, transparent, rgba(186, 230, 253, 0.20), transparent);
                    pointer-events: none !important;
                    animation: glv3Shine 5.4s cubic-bezier(0.22, 1, 0.36, 1) infinite !important;
                    z-index: 3 !important;
                }}
                .glv3-title {{
                    font-size: 2.0rem !important;
                    font-weight: 700 !important;
                    letter-spacing: -0.03em !important;
                    color: #F8FAFC !important;
                    text-align: center !important;
                    line-height: 1.12 !important;
                    margin-bottom: 6px !important;
                    text-shadow: 0 0 24px rgba(56, 189, 248, 0.25) !important;
                }}
                .glv3-title span {{
                    color: #38BDF8 !important;
                }}
                .glv3-sub {{
                    font-size: 0.84rem !important;
                    color: #94A3B8 !important;
                    text-align: center !important;
                    margin-bottom: 22px !important;
                }}
                .glv3-lbl {{
                    font-size: 0.72rem !important;
                    font-weight: 600 !important;
                    color: #94A3B8 !important;
                    margin: 8px 0 4px 2px !important;
                    letter-spacing: 0.02em !important;
                }}
                /* Dark frosted inputs with glowing cyan focus */
                .st-key-gv2_card .stTextInput input {{
                    background: rgba(3, 8, 18, 0.72) !important;
                    border: 1px solid rgba(148, 163, 184, 0.24) !important;
                    border-radius: 10px !important;
                    color: #F8FAFC !important;
                    padding: 0.68rem 0.90rem !important;
                    font-size: 0.88rem !important;
                    transition: border-color 0.2s ease, box-shadow 0.2s ease, background 0.2s ease !important;
                }}
                .st-key-gv2_card .stTextInput input::placeholder {{
                    color: #64748B !important;
                }}
                .st-key-gv2_card .stTextInput input:focus {{
                    border-color: #38BDF8 !important;
                    background: rgba(6, 15, 30, 0.92) !important;
                    box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.26), 0 0 20px rgba(56, 189, 248, 0.18) !important;
                }}
                .st-key-gv2_card .stCheckbox label {{
                    color: #94A3B8 !important;
                    font-size: 0.80rem !important;
                }}
                /* Primary glowing cyan submit button */
                .st-key-btn_login_submit button,
                .st-key-btn_reg_submit button {{
                    margin-top: 10px !important;
                    height: 46px !important;
                    background: linear-gradient(90deg, #0284C7 0%, #38BDF8 50%, #0EA5E9 100%) !important;
                    border: 1px solid rgba(186, 230, 253, 0.65) !important;
                    border-radius: 10px !important;
                    color: #030A14 !important;
                    font-weight: 700 !important;
                    font-size: 0.92rem !important;
                    letter-spacing: 0.01em !important;
                    box-shadow: 0 10px 30px rgba(14, 165, 233, 0.48), inset 0 1px 0 rgba(255, 255, 255, 0.50) !important;
                    transition: transform 0.18s cubic-bezier(0.22, 1, 0.36, 1), box-shadow 0.22s ease, filter 0.22s ease !important;
                }}
                .st-key-btn_login_submit button *,
                .st-key-btn_reg_submit button * {{
                    color: #030A14 !important;
                    font-weight: 700 !important;
                }}
                .st-key-btn_login_submit button:hover,
                .st-key-btn_reg_submit button:hover {{
                    filter: brightness(1.08) !important;
                    transform: translateY(-2px) !important;
                    box-shadow: 0 14px 36px rgba(56, 189, 248, 0.62), inset 0 1px 0 rgba(255, 255, 255, 0.62) !important;
                }}
                .st-key-btn_login_submit button:active,
                .st-key-btn_reg_submit button:active {{
                    transform: scale(0.96) !important;
                }}
                /* Subtle secondary link button (switch Login <-> Register) */
                .st-key-gv2_btm_reg button,
                .st-key-gv2_btm_login button {{
                    margin-top: 8px !important;
                    background: rgba(255, 255, 255, 0.04) !important;
                    border: 1px solid rgba(148, 163, 184, 0.22) !important;
                    border-radius: 10px !important;
                    color: #CBD5E1 !important;
                    font-size: 0.82rem !important;
                    font-weight: 500 !important;
                    height: 38px !important;
                    transition: all 0.2s ease !important;
                }}
                .st-key-gv2_btm_reg button:hover,
                .st-key-gv2_btm_login button:hover {{
                    background: rgba(56, 189, 248, 0.12) !important;
                    border-color: rgba(56, 189, 248, 0.45) !important;
                    color: #E0F2FE !important;
                }}
                /* Frameless Forgot Password text link aligned right next to Remember me */
                .st-key-btn_toggle_rst button {{
                    background: transparent !important;
                    border: none !important;
                    box-shadow: none !important;
                    padding: 2px 0 !important;
                    min-height: 0 !important;
                    height: auto !important;
                    justify-content: flex-end !important;
                    color: #94A3B8 !important;
                    font-size: 0.78rem !important;
                    font-weight: 500 !important;
                }}
                .st-key-btn_toggle_rst button:hover {{
                    color: #38BDF8 !important;
                    background: transparent !important;
                    text-decoration: underline !important;
                }}
                .st-key-glv3_rst_box {{
                    margin: 6px 0 8px 0 !important;
                    padding: 12px !important;
                    background: rgba(3, 8, 18, 0.65) !important;
                    border: 1px solid rgba(56, 189, 248, 0.24) !important;
                    border-radius: 10px !important;
                }}
                .st-key-gv2_card div[data-testid="stExpander"] {{
                    margin-top: 10px !important;
                    background: rgba(4, 10, 22, 0.45) !important;
                    border: 1px solid rgba(148, 163, 184, 0.18) !important;
                    border-radius: 10px !important;
                }}
                .st-key-gv2_card div[data-testid="stExpander"] summary {{
                    color: #94A3B8 !important;
                    font-size: 0.80rem !important;
                }}
                @media (max-width: 520px) {{
                    .st-key-gv2_card {{ padding: 28px 22px 22px 22px !important; border-radius: 18px !important; }}
                    .glv3-title {{ font-size: 1.68rem !important; }}
                }}
                </style>
                """,
                unsafe_allow_html=True,
            )

            online_cnt, total_cnt = touch_and_count_online(st.session_state["_sid"])
            with st.container(key="gv2_card"):
                st.markdown('<div class="glv3-corners"></div>', unsafe_allow_html=True)
                if cur_lt == "register":
                    st.markdown(
                        '<div class="glv3-emblem"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#E0F2FE" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><line x1="19" y1="8" x2="19" y2="14"/><line x1="22" y1="11" x2="16" y2="11"/></svg></div>'
                        '<div class="glv3-title">Crear <span>cuenta</span></div>'
                        '<div class="glv3-sub">Regístrate para entrar a Atlas Cloud</div>',
                        unsafe_allow_html=True,
                    )
                    st.markdown('<div class="glv3-lbl">Nombre completo</div>', unsafe_allow_html=True)
                    name = st.text_input("Nombre", key="reg_name", placeholder="Tu nombre", label_visibility="collapsed")
                    st.markdown('<div class="glv3-lbl">Correo electrónico</div>', unsafe_allow_html=True)
                    email = st.text_input("Correo", key="reg_email", placeholder="tu@correo.com", label_visibility="collapsed")
                    st.markdown('<div class="glv3-lbl">Contraseña</div>', unsafe_allow_html=True)
                    password = st.text_input("Contraseña", type="password", key="reg_pw", placeholder="Mínimo 8 caracteres", label_visibility="collapsed")
                    terms_ok = st.checkbox("Acepto Términos y Declaración de Riesgo", value=True, key="reg_terms")

                    if st.button("Crear cuenta", key="btn_reg_submit", use_container_width=True):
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

                    st.markdown('<div class="glv3-divider">o</div>', unsafe_allow_html=True)
                    if st.button("¿Ya tienes cuenta? Inicia sesión", key="gv2_btm_login", use_container_width=True):
                        st.session_state["landing_tab"] = "login"
                        st.rerun()
                else:
                    st.markdown(
                        '<div class="glv3-emblem"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#E0F2FE" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg></div>'
                        '<div class="glv3-title">Bienvenido <span>de vuelta</span></div>'
                        '<div class="glv3-sub">Ingresa tus datos para entrar</div>',
                        unsafe_allow_html=True,
                    )
                    saved_creds = _load_saved_login()
                    if "login_email" not in st.session_state and saved_creds.get("email"):
                        st.session_state["login_email"] = saved_creds["email"]
                    if "login_pw" not in st.session_state and saved_creds.get("password"):
                        st.session_state["login_pw"] = saved_creds["password"]

                    st.markdown('<div class="glv3-lbl">Correo o usuario</div>', unsafe_allow_html=True)
                    email_in = st.text_input("Usuario o correo", key="login_email", placeholder="tu@correo.com", label_visibility="collapsed")
                    st.markdown('<div class="glv3-lbl">Contraseña</div>', unsafe_allow_html=True)
                    pw_in = st.text_input("Contraseña", type="password", key="login_pw", placeholder="••••••••", label_visibility="collapsed")
                    _rm_col, _fg_col = st.columns([0.46, 0.54], vertical_alignment="center")
                    with _rm_col:
                        remember_me = st.checkbox("Recuérdame", value=bool(saved_creds.get("email")), key="login_remember")
                    with _fg_col:
                        if st.button("¿Olvidaste tu contraseña?", key="btn_toggle_rst", use_container_width=True):
                            st.session_state["show_reset_box"] = not st.session_state.get("show_reset_box", False)
                            st.rerun()
                    if st.session_state.get("show_reset_box", False):
                        with st.container(key="glv3_rst_box"):
                            rst_email = st.text_input("Tu correo registrado", key="rst_email", placeholder="tu@correo.com")
                            if st.button("Enviar código", key="btn_send_rst", use_container_width=True):
                                if "@" not in rst_email:
                                    _show_auth_alert("Escribe un correo válido.", "error")
                                else:
                                    ok_code, res_code = create_password_reset_code(rst_email)
                                    if not ok_code:
                                        _show_auth_alert(res_code, "error")
                                    else:
                                        sent_ok, sent_msg = send_reset_email(rst_email.strip().lower(), res_code)
                                        _show_auth_alert(sent_msg, "success" if sent_ok else "error")
                            rst_code = st.text_input("Código de 6 dígitos", key="rst_code", placeholder="123456")
                            rst_new_pw = st.text_input("Nueva contraseña", type="password", key="rst_new_pw", placeholder="Mínimo 8 caracteres")
                            if st.button("Cambiar contraseña", key="btn_apply_rst", use_container_width=True):
                                if len(rst_new_pw) < 8 or not rst_code.strip():
                                    _show_auth_alert("Ingresa el código de 6 dígitos y una nueva contraseña (mínimo 8 caracteres).", "error")
                                else:
                                    ok_r, msg_r = reset_password_with_code(rst_email, rst_code, rst_new_pw)
                                    _show_auth_alert(msg_r, "success" if ok_r else "error")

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
                                _show_auth_alert("No hay una cuenta registrada con ese correo o usuario. Crea tu cuenta abajo.", "error")
                            else:
                                _show_auth_alert("Contraseña incorrecta. Inténtalo de nuevo o usa '¿Olvidaste tu contraseña?'.", "error")

                    st.markdown('<div class="glv3-divider">o</div>', unsafe_allow_html=True)
                    if st.button("¿No tienes cuenta? Crear cuenta", key="gv2_btm_reg", use_container_width=True):
                        st.session_state["landing_tab"] = "register"
                        st.rerun()



            st.markdown(
                f'<div style="text-align:center;color:#64748B;font-size:0.75rem;margin-top:1.1rem;">🟢 {online_cnt} conectados · {total_cnt} registrados</div>',
                unsafe_allow_html=True,
            )
            st.markdown(
                '<div style="text-align:center;margin-top:0.9rem;display:flex;align-items:center;justify-content:center;gap:10px;"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 380 84" height="24" style="vertical-align:middle;opacity:0.88;"><g fill="#B8BEC9"><path d="M8 10 H102 C112 10 116 17 112 27 L86 76 H70 L93 30 C95 26 93 23 88 23 H32 L8 10 Z"/><path d="M36 33 H78 C84 33 87 38 84 44 L66 76 H52 L67 47 C69 44 67 42 64 42 H49 L36 33 Z"/></g><text x="132" y="45" fill="#DCE1E8" font-family="Inter,Arial,sans-serif" font-size="38" font-weight="700" letter-spacing="5">ROJAS</text><text x="134" y="70" fill="#9AA3B2" font-family="Inter,Arial,sans-serif" font-size="14.5" font-weight="500" letter-spacing="11.5">CAPITAL</text></svg></div>',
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
        padding: 1.5rem clamp(14px, 2vw, 34px) 2rem clamp(14px, 2vw, 34px) !important;
        box-shadow: 0 30px 80px rgba(0, 0, 0, 0.40) !important;
        /* v153: pagina completa en pantallas grandes (antes cortada a 1180px) */
        max-width: 100% !important;
        width: calc(100% - 24px) !important;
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
    .main .stButton > button {{
        transition: transform 0.14s ease, border-color 0.18s ease, box-shadow 0.18s ease !important;
    }}
    .main .stButton > button:hover {{
        border-color: rgba(74, 222, 128, 0.55) !important;
        box-shadow: 0 4px 16px rgba(16, 185, 129, 0.18) !important;
        transform: translateY(-1px) !important;
    }}
    .main .stButton > button[kind="primary"] {{
        background: linear-gradient(135deg, #10B981 0%, #059669 100%) !important;
        border-color: rgba(74, 222, 128, 0.72) !important;
        color: #022C16 !important;
        font-weight: 800 !important;
        box-shadow: 0 6px 20px rgba(16, 185, 129, 0.28) !important;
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

a_logo_64 = '<svg viewBox="0 0 120 120" width="64" height="64" xmlns="http://www.w3.org/2000/svg" style="border-radius:16px;flex-shrink:0;box-shadow:0 6px 18px rgba(0,0,0,0.18);"><rect x="0" y="0" width="120" height="120" rx="24" fill="#111216"/><polygon points="56,17 64,17 86,74 75,74" fill="#F4F1EA"/><path d="M 58 19 L 35 70 C 33 76 39 78 42 72 C 51 54 78 52 88 68 C 96 82 86 101 68 102 C 56 103 48 96 46 90" fill="none" stroke="#F4F1EA" stroke-width="2.4" stroke-linecap="round"/><circle cx="46" cy="90" r="3.4" fill="#F4F1EA"/><text x="60" y="84" text-anchor="middle" font-family="Inter, sans-serif" font-size="5.2" font-weight="600" letter-spacing="1.8" fill="#F4F1EA">ROJAS CAPITAL</text></svg>'

a_logo_44 = '<svg viewBox="0 0 120 120" width="46" height="46" xmlns="http://www.w3.org/2000/svg" style="display:block;margin:0 auto 0.6rem auto;border-radius:12px;"><rect x="0" y="0" width="120" height="120" rx="24" fill="#111216"/><polygon points="56,17 64,17 86,74 75,74" fill="#F4F1EA"/><path d="M 58 19 L 35 70 C 33 76 39 78 42 72 C 51 54 78 52 88 68 C 96 82 86 101 68 102 C 56 103 48 96 46 90" fill="none" stroke="#F4F1EA" stroke-width="2.4" stroke-linecap="round"/><circle cx="46" cy="90" r="3.4" fill="#F4F1EA"/><text x="60" y="84" text-anchor="middle" font-family="Inter, sans-serif" font-size="5.2" font-weight="600" letter-spacing="1.8" fill="#F4F1EA">ROJAS CAPITAL</text></svg>'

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
    /* Rail blanco eliminado en v130 */
    section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
        position: relative;
        z-index: 2;
    }
    /* Espacio para el rail blanco en controles del sidebar */
    section[data-testid="stSidebar"] div[data-baseweb="input"],
    section[data-testid="stSidebar"] .stButton {
        padding-right: 0 !important;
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
    /* Esquinas blancas del botón activo eliminadas en v130 */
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
        padding: 4px 6px 10px 2px;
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
        color: rgba(255, 255, 255, 0.56) !important; margin: 10px 0 4px 4px; padding-right: 0;
    }
    .gsb-rail-top-icon { display: none !important; 
        position: fixed; right: 14px; top: 20px; width: 24px; height: 24px; border-radius: 8px;
        background: #2563EB; color: #FFFFFF !important; display: flex; align-items: center; justify-content: center;
        font-size: 12px; font-weight: 800; z-index: 5; pointer-events: none;
        box-shadow: 0 4px 10px rgba(37, 99, 235, 0.40);
    }
    .gsb-rail-vert { display: none !important; 
        position: fixed; right: 17px; bottom: 26px; writing-mode: vertical-rl; transform: rotate(180deg);
        font-size: 9px; font-weight: 800; letter-spacing: 2px; text-transform: uppercase;
        color: #94A3B8 !important; z-index: 5; pointer-events: none;
    }
    .gsb-user-card {
        display: flex; align-items: center; gap: 8px; margin-top: 10px;
        padding: 7px 8px; margin-right: 0; border-radius: 14px;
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
    # Rail blanco y cabecera ATLAS/Rojas Workspace eliminados en v130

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

    st.markdown('<div class="gsb-lbl" style="margin-top:8px;">MENÚ</div>', unsafe_allow_html=True)

    is_home_in = st.session_state["active_view"] == "home_ui"
    if st.button("Inicio", key="sb_home_ui", use_container_width=True, type="primary" if is_home_in else "secondary"):
        st.session_state["active_view"] = "home_ui"
        st.rerun()

    is_perf = st.session_state["active_view"] == "performance"
    if st.button("Rendimiento", key="sb_perf", use_container_width=True, type="primary" if is_perf else "secondary"):
        st.session_state["active_view"] = "performance"
        st.rerun()

    for tab_id, tab_lbl in [("Spot", "Spot"), ("Futuros", "Futuros")]:
        is_active = active_tab == tab_id and st.session_state["active_view"] == "dashboard"
        if st.button(tab_lbl, key=f"sb_{tab_id}", use_container_width=True, type="primary" if is_active else "secondary"):
            st.session_state["market_tab"] = tab_id
            st.session_state["active_view"] = "dashboard"
            st.rerun()

    is_bots_v = st.session_state["active_view"] == "bots"
    if st.button("Bots", key="sb_bots", use_container_width=True, type="primary" if is_bots_v else "secondary"):
        st.session_state["active_view"] = "bots"
        st.rerun()

    is_cfg = st.session_state["active_view"] == "settings"
    if st.button("Configuración", key="sb_cfg", use_container_width=True, type="primary" if is_cfg else "secondary"):
        st.session_state["active_view"] = "settings"
        st.rerun()

    is_wal = st.session_state["active_view"] == "wallet"
    if st.button("Wallet", key="sb_wallet", use_container_width=True, type="primary" if is_wal else "secondary"):
        st.session_state["active_view"] = "wallet"
        st.rerun()

    st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)
    st.markdown('<div class="gsb-lbl">CUENTA</div>', unsafe_allow_html=True)

    is_prof = st.session_state["active_view"] == "profile"
    if st.button("Mi perfil", key="sb_prof", use_container_width=True, type="primary" if is_prof else "secondary"):
        st.session_state["active_view"] = "profile"
        st.rerun()

    if st.button("Salir", key="sb_exit", use_container_width=True, type="secondary"):
        st.session_state["user"] = None
        st.session_state["landing_tab"] = "inicio"
        st.session_state["active_view"] = "home_ui"
        st.session_state["welcome_spoken"] = False
        st.session_state.pop("top_orb_sig_key", None)
        try:
            st.query_params.pop("lt", None)
        except Exception:
            pass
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
if _pending_welcome:
    st.session_state["welcome_spoken"] = True
    st.session_state["_play_banner_greet"] = True

if st.session_state.get("active_view") in ("home_ui", "dashboard"):
    from datetime import timezone as _tz_v, timedelta as _td_v
    _vh = datetime.now(_tz_v(_td_v(hours=-4))).hour
    _vg = "buenos días" if _vh < 12 else ("buenas tardes" if _vh < 19 else "buenas noches")
    if st.session_state.get("active_view") == "home_ui":
        _banner_greet_txt = f"Épale {first_name} {_vg} soy ATLAS todo listo por aquí para operar"
    else:
        _banner_greet_txt = st.session_state.get(
            "top_orb_spoken_text",
            "Analizando el par seleccionado ahorita.",
        )
    _el_key_b = (st.session_state.get("elevenlabs_key") or _get_secret("ELEVENLABS_API_KEY") or "").strip()
    _banner_speed = str(st.session_state.get("voice_speed", "Natural"))
    _banner_greet_txt = re.sub(r"\$([0-9][0-9,\.]*)", r"\1 dólares", str(_banner_greet_txt)).replace("$", " dólares ")
    _banner_audio_bytes, _ = _cached_tts_audio(_banner_greet_txt, "Hombre", _el_key_b, ELEVENLABS_VOICE_MALE, voice_speed=_banner_speed)
    _banner_b64 = base64.b64encode(_banner_audio_bytes).decode("ascii") if _banner_audio_bytes else ""
    _banner_autoplay = "true" if (st.session_state.pop("_play_banner_greet", False) and st.session_state.get("voice_auto", True) and _banner_b64) else "false"

    _banner_html = f"""<!doctype html>
    <html>
    <head><meta charset="utf-8"/>
    <style>
      * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: Inter, -apple-system, BlinkMacSystemFont, sans-serif; }}
      html, body {{ background: transparent; overflow: hidden; }}
      .bar {{
        display: grid;
        grid-template-columns: 1fr auto 1fr;
        align-items: center;
        gap: 16px;
        padding: 12px 22px;
        height: 108px;
        border-radius: 18px;
        background: linear-gradient(115deg, #07101E 0%, #0D1B2A 48%, #0B2823 100%);
        border: 1px solid rgba(148,163,184,0.18);
        box-shadow: 0 14px 34px rgba(0,0,0,0.28);
      }}
      .left {{ display: flex; align-items: center; gap: 14px; min-width: 0; }}
      .eyebrow {{ font-size: 11px; font-weight: 700; letter-spacing: 0.08em; color: #7DD3FC; text-transform: uppercase; }}
      .title {{ font-size: 24px; font-weight: 800; color: #F8FAFC; line-height: 1.15; letter-spacing: -0.02em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
      .sub {{ font-size: 12.5px; color: #94A3B8; margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
      .center {{ position: relative; display: flex; flex-direction: column; align-items: center; justify-content: center; }}
      .orb-btn {{
        background: transparent; border: none; padding: 0; margin: 0; cursor: pointer;
        width: 84px; height: 84px; display: flex; align-items: center; justify-content: center; outline: none;
      }}
      .orb-status {{
        position: absolute; bottom: -2px; display: flex; align-items: center; gap: 4px;
        font-size: 9px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: #94A3B8;
        white-space: nowrap; pointer-events: none;
      }}
      .orb-dot {{ width: 5px; height: 5px; border-radius: 50%; background: #10E88A; box-shadow: 0 0 6px #10E88A; }}
      .right {{ display: flex; flex-direction: column; align-items: flex-end; gap: 7px; min-width: 0; }}
      .pills {{ display: flex; align-items: center; gap: 8px; }}
      .live-pill {{
        display: inline-flex; align-items: center; gap: 6px; padding: 4px 11px; border-radius: 999px;
        font-size: 11px; font-weight: 700; background: rgba(16,185,129,0.14); color: #34D399;
        border: 1px solid rgba(16,185,129,0.38); white-space: nowrap;
      }}
      .user-pill {{
        display: inline-flex; align-items: center; gap: 7px; padding: 3px 11px 3px 5px; border-radius: 999px;
        background: rgba(15,23,42,0.85); border: 1px solid rgba(148,163,184,0.22);
        color: #F8FAFC; font-size: 12.5px; font-weight: 600; white-space: nowrap;
      }}
      .quote {{ font-size: 11.5px; font-style: italic; color: #CBD5E1; text-align: right; line-height: 1.25; max-width: 310px; }}
      @media (max-width: 820px) {{
        .bar {{ grid-template-columns: 1fr auto; height: auto; }}
        .right {{ display: none; }}
      }}
    </style>
    </head>
    <body>
      <div class="bar">
        <div class="left">
          <div style="flex-shrink:0;">{a_logo_64}</div>
          <div style="min-width:0;">
            <div class="title">Bienvenido, {first_name}</div>
            <div class="sub" style="display:flex;align-items:center;gap:8px;"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 380 84" height="15" style="vertical-align:middle;opacity:0.88;"><g fill="#B8BEC9"><path d="M8 10 H102 C112 10 116 17 112 27 L86 76 H70 L93 30 C95 26 93 23 88 23 H32 L8 10 Z"/><path d="M36 33 H78 C84 33 87 38 84 44 L66 76 H52 L67 47 C69 44 67 42 64 42 H49 L36 33 Z"/></g><text x="132" y="45" fill="#DCE1E8" font-family="Inter,Arial,sans-serif" font-size="38" font-weight="700" letter-spacing="5">ROJAS</text><text x="134" y="70" fill="#9AA3B2" font-family="Inter,Arial,sans-serif" font-size="14.5" font-weight="500" letter-spacing="11.5">CAPITAL</text></svg></div>
          </div>
        </div>

        <div class="center">
          <button class="orb-btn" id="bOrbBtn" title="Toca para oír o repetir a ATLAS">
            <canvas id="bOrbCv" width="220" height="220" style="width:84px;height:84px;display:block;"></canvas>
          </button>
          <div class="orb-status"><span class="orb-dot" id="bOrbDot"></span><span id="bOrbSt">ATLAS</span></div>
          <audio id="bOrbAu" playsinline preload="auto" style="display:none;">
            {"<source src='data:audio/mp3;base64," + _banner_b64 + "' type='audio/mpeg'>" if _banner_b64 else ""}
          </audio>
        </div>

        <div class="right"></div>
      </div>

      <script>
      (function(){{
        const audio = document.getElementById("bOrbAu");
        const cv = document.getElementById("bOrbCv");
        const ctx = cv.getContext("2d");
        const btn = document.getElementById("bOrbBtn");
        const stEl = document.getElementById("bOrbSt");
        const dotEl = document.getElementById("bOrbDot");

        // EXACT 3D Fibonacci Particle Sphere Orb (same as original Futuros orb!)
        const N = 160;
        const pts = [];
        const ga = Math.PI * (3 - Math.sqrt(5));
        for (let i = 0; i < N; i++) {{
          const y = 1 - (i / (N - 1)) * 2;
          const r = Math.sqrt(Math.max(0, 1 - y * y));
          const th = ga * i;
          pts.push({{ x: Math.cos(th) * r, y, z: Math.sin(th) * r }});
        }}

        let actx = null, analyser = null, data = null, wired = false;
        function wire(){{
          if (wired || !audio) return;
          try {{
            const AC = window.AudioContext || window.webkitAudioContext;
            if (!AC) return;
            actx = new AC();
            const src = actx.createMediaElementSource(audio);
            analyser = actx.createAnalyser();
            analyser.fftSize = 64;
            src.connect(analyser);
            analyser.connect(actx.destination);
            data = new Uint8Array(analyser.frequencyBinCount);
            wired = true;
          }} catch(e) {{}}
        }}

        function tryPlay(){{
          if (!audio || !audio.querySelector("source")) return;
          wire();
          if (actx && actx.state === "suspended") actx.resume().catch(()=>{{}});
          audio.play().then(() => {{
            stEl.textContent = "HABLANDO";
            dotEl.style.background = "#10E88A";
            dotEl.style.boxShadow = "0 0 8px #10E88A";
          }}).catch(() => {{
            stEl.textContent = "TOCA";
            dotEl.style.background = "#FBBF24";
            dotEl.style.boxShadow = "0 0 8px #FBBF24";
          }});
        }}

        btn.addEventListener("click", () => {{
          if (!audio) return;
          if (!audio.paused && !audio.ended) {{
            audio.pause();
            stEl.textContent = "ATLAS";
          }} else {{
            try {{ audio.currentTime = 0; }} catch(e) {{}}
            tryPlay();
          }}
        }});

        if (audio) {{
          audio.addEventListener("ended", () => {{
            stEl.textContent = "ATLAS";
            dotEl.style.background = "#10E88A";
          }});
          audio.addEventListener("playing", () => {{
            stEl.textContent = "HABLANDO";
            dotEl.style.background = "#10E88A";
          }});
        }}

        let t = 0;
        function draw(){{
          requestAnimationFrame(draw);
          t += 0.018;
          const w = cv.width, h = cv.height, cx = w / 2, cy = h / 2;
          ctx.clearRect(0, 0, w, h);

          let amp = 0;
          const playing = audio && !audio.paused && !audio.ended;
          if (playing && analyser && data) {{
            analyser.getByteFrequencyData(data);
            let s = 0;
            for (let i = 0; i < data.length; i++) s += data[i];
            amp = (s / (data.length * 255));
          }} else if (playing) {{
            amp = 0.25 + 0.2 * Math.sin(t * 7);
          }}

          // Subtle inner halo
          const rad = 64 + amp * 16;
          const halo = ctx.createRadialGradient(cx, cy, 8, cx, cy, rad + 26);
          halo.addColorStop(0, playing ? "rgba(56,189,248,0.28)" : "rgba(56,189,248,0.16)");
          halo.addColorStop(1, "rgba(0,0,0,0)");
          ctx.fillStyle = halo;
          ctx.beginPath(); ctx.arc(cx, cy, rad + 26, 0, Math.PI * 2); ctx.fill();

          // Orbiting rings with luminous satellites
          ctx.save();
          ctx.translate(cx, cy);
          ctx.rotate(t * 0.55);
          ctx.strokeStyle = "rgba(186,230,253,0.28)";
          ctx.lineWidth = 1.6;
          ctx.beginPath(); ctx.ellipse(0, 0, rad + 18, (rad + 18) * 0.36, 0.35, 0, Math.PI * 2); ctx.stroke();
          const sx1 = Math.cos(t * 1.9) * (rad + 18);
          const sy1 = Math.sin(t * 1.9) * (rad + 18) * 0.36;
          ctx.fillStyle = "#E0F2FE";
          ctx.beginPath(); ctx.arc(sx1, sy1, 3.6, 0, Math.PI * 2); ctx.fill();
          ctx.restore();

          // 3D Fibonacci Particle Sphere
          const cosY = Math.cos(t * 0.7), sinY = Math.sin(t * 0.7);
          const cosX = Math.cos(0.32), sinX = Math.sin(0.32);
          for (const p of pts) {{
            const x1 = p.x * cosY - p.z * sinY;
            const z1 = p.x * sinY + p.z * cosY;
            const y2 = p.y * cosX - z1 * sinX;
            const z2 = p.y * sinX + z1 * cosX;
            const depth = (z2 + 1.2) / 2.2;
            const px = cx + x1 * rad;
            const py = cy + y2 * rad;
            const sz = 1.2 + depth * 1.9;
            const op = (0.16 + depth * 0.80) * (playing ? 1.0 : 0.88);
            ctx.fillStyle = `rgba(248,250,252,${{op.toFixed(2)}})`;
            ctx.beginPath(); ctx.arc(px, py, sz, 0, Math.PI * 2); ctx.fill();
          }}
        }}
        draw();

        // Guard: stop any previous banner orb audio instance before playing a new one
        try {{
          const _prevAu = window.parent.__atlasActiveOrbAudio;
          if (_prevAu && _prevAu !== audio) {{
            _prevAu.pause();
            try {{ _prevAu.currentTime = 0; }} catch(e) {{}}
          }}
          window.parent.__atlasActiveOrbAudio = audio;
        }} catch(e) {{}}

        if ({_banner_autoplay}) {{
          try {{
            const pr = audio && audio.play ? audio.play() : null;
            if (pr && typeof pr.catch === "function") {{
              pr.catch(() => {{
                try {{
                  window.parent.document.addEventListener("pointerdown", () => {{
                    if (audio && audio.paused) {{ try {{ audio.play(); }} catch(e) {{}} }}
                  }}, {{ once: true }});
                }} catch(e) {{}}
              }});
            }}
          }} catch(e) {{}}
        }}
      }})();
      </script>
    </body>
    </html>
    """
    components.html(_banner_html, height=116, scrolling=False)


if st.session_state.get("active_view") in ("home_ui", "dashboard"):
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
    /* === ATLAS v126 — GLOBAL OBSIDIAN + ACID LIME INNER THEME === */
    :root {{
        --atlas-bg: #050605;
        --atlas-surface: #0B0D0A;
        --atlas-surface-2: #10130E;
        --atlas-border: rgba(255,255,255,0.075);
        --atlas-lime: #B8FF3C;
        --atlas-lime-soft: rgba(184,255,60,0.14);
        --atlas-text: #F3F6EF;
        --atlas-muted: #829078;
    }}
    .stApp, [data-testid="stAppViewContainer"], [data-testid="stAppViewContainer"] > .main {{
        background:
            radial-gradient(ellipse at 52% -8%, rgba(184,255,60,0.075) 0%, transparent 45%),
            radial-gradient(ellipse at 95% 88%, rgba(124,196,42,0.045) 0%, transparent 40%),
            #050605 !important;
        color: var(--atlas-text) !important;
    }}
    header[data-testid="stHeader"] {{
        background: rgba(5,6,5,0.82) !important;
        backdrop-filter: blur(12px) !important;
        border-bottom: 1px solid rgba(255,255,255,0.05) !important;
    }}
    /* === Floating Black Expandable Pill Dock (v129 · inspired by reference animation) === */
    html body section[data-testid="stSidebar"] {{
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        width: 236px !important;
        min-width: 72px !important;
        max-width: 236px !important;
        padding: 12px 10px !important;
        overflow: visible !important;
    }}
    @media (min-width: 900px) {{
        html body section[data-testid="stSidebar"] {{
            width: 76px !important;
            min-width: 76px !important;
            transition: width 0.34s cubic-bezier(0.22, 1, 0.36, 1), min-width 0.34s cubic-bezier(0.22, 1, 0.36, 1) !important;
        }}
        html body section[data-testid="stSidebar"]:hover {{
            width: 232px !important;
            min-width: 232px !important;
        }}
        /* Hide theme pill iframe cleanly when collapsed so it never slices off */
        html body section[data-testid="stSidebar"]:not(:hover) iframe {{
            opacity: 0 !important;
            max-height: 0 !important;
            height: 0 !important;
            pointer-events: none !important;
            transition: opacity 0.15s ease, max-height 0.2s ease !important;
        }}
        html body section[data-testid="stSidebar"]:not(:hover) [data-testid="stElementContainer"]:has(iframe) {{
            max-height: 0 !important;
            min-height: 0 !important;
            margin: 0 !important;
            padding: 0 !important;
            overflow: hidden !important;
        }}
        html body section[data-testid="stSidebar"]:hover iframe {{
            opacity: 1 !important;
            max-height: 60px !important;
            height: 54px !important;
            pointer-events: auto !important;
            transition: opacity 0.25s ease 0.08s !important;
        }}
        /* Hide MENÚ / CUENTA section labels completely when collapsed (no CUEN/TA wrap) */
        html body section[data-testid="stSidebar"]:not(:hover) .gsb-lbl {{
            opacity: 0 !important;
            max-height: 0 !important;
            height: 0 !important;
            margin: 0 !important;
            padding: 0 !important;
            overflow: hidden !important;
            white-space: nowrap !important;
        }}
        html body section[data-testid="stSidebar"]:hover .gsb-lbl {{
            opacity: 1 !important;
            max-height: 30px !important;
            white-space: nowrap !important;
            transition: opacity 0.25s ease 0.08s !important;
        }}
        /* Center nav pills as clean 40x40 rounded tiles when collapsed */
        html body section[data-testid="stSidebar"]:not(:hover) > div:first-child {{
            padding: 12px 6px !important;
            align-items: center !important;
        }}
        html body section[data-testid="stSidebar"]:not(:hover) .stButton > button,
        html body section[data-testid="stSidebar"]:not(:hover) .stButton > button[kind="primary"],
        html body section[data-testid="stSidebar"]:not(:hover) .stButton > button[kind="secondary"] {{
            width: 42px !important;
            min-width: 42px !important;
            height: 40px !important;
            min-height: 40px !important;
            padding: 0 !important;
            margin: 0 auto !important;
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
            border-radius: 12px !important;
        }}
        html body section[data-testid="stSidebar"]:not(:hover) .stButton > button p {{
            font-size: 0.72rem !important;
            font-weight: 700 !important;
            letter-spacing: 0.02em !important;
            white-space: nowrap !important;
            overflow: hidden !important;
            text-overflow: clip !important;
            max-width: 30px !important;
            margin: 0 auto !important;
            text-align: center !important;
            line-height: 1 !important;
        }}
        /* Center user avatar R cleanly with zero clipping when collapsed */
        html body section[data-testid="stSidebar"]:not(:hover) .gsb-user-card {{
            width: 42px !important;
            height: 42px !important;
            padding: 0 !important;
            margin: 8px auto 0 !important;
            gap: 0 !important;
            justify-content: center !important;
            border-radius: 14px !important;
        }}
        html body section[data-testid="stSidebar"]:not(:hover) .gsb-user-card > div:not(.gsb-user-ini) {{
            display: none !important;
            width: 0 !important;
            overflow: hidden !important;
        }}
        html body section[data-testid="stSidebar"]:not(:hover) .gsb-user-ini {{
            margin: 0 auto !important;
            width: 28px !important;
            height: 28px !important;
        }}
        html body section[data-testid="stSidebar"]:not(:hover) [data-testid="stMarkdownContainer"] p,
        html body section[data-testid="stSidebar"]:not(:hover) [data-testid="stCaptionContainer"] {{
            opacity: 0 !important;
            max-height: 0 !important;
            overflow: hidden !important;
            transition: opacity 0.16s ease !important;
        }}
        html body section[data-testid="stSidebar"]:hover [data-testid="stMarkdownContainer"] p,
        html body section[data-testid="stSidebar"]:hover [data-testid="stCaptionContainer"] {{
            opacity: 1 !important;
            max-height: 120px !important;
            transition: opacity 0.28s ease 0.08s !important;
        }}
    }}
    html body section[data-testid="stSidebar"] > div:first-child {{
        background: linear-gradient(180deg, #0B0D0A 0%, #050605 100%) !important;
        border: 1px solid rgba(255,255,255,0.09) !important;
        border-radius: 26px !important;
        box-shadow: 0 22px 54px rgba(0,0,0,0.88), inset 0 1px 0 rgba(255,255,255,0.06) !important;
        padding: 12px 8px !important;
        height: calc(100vh - 24px) !important;
        overflow-x: hidden !important;
        overflow-y: auto !important;
        scrollbar-width: none !important;
        -ms-overflow-style: none !important;
    }}
    html body section[data-testid="stSidebar"] > div:first-child::-webkit-scrollbar {{
        width: 0px !important;
        height: 0px !important;
        display: none !important;
    }}
    html body section[data-testid="stSidebar"] ::-webkit-scrollbar {{
        width: 0px !important;
        display: none !important;
    }}
    html body section[data-testid="stSidebar"] * {{
        color: #D7E2CE !important;
    }}
    html body section[data-testid="stSidebar"] .stButton > button {{
        background: rgba(255,255,255,0.025) !important;
        border: 1px solid rgba(255,255,255,0.055) !important;
        color: #C7D4BD !important;
        border-radius: 14px !important;
        font-weight: 600 !important;
        min-height: 38px !important;
        padding: 0.35rem 0.55rem !important;
        box-shadow: none !important;
        justify-content: flex-start !important;
        white-space: nowrap !important;
        overflow: hidden !important;
        transition: all 0.2s cubic-bezier(0.22, 1, 0.36, 1) !important;
    }}
    html body section[data-testid="stSidebar"] .stButton > button:hover {{
        background: rgba(184,255,60,0.10) !important;
        border-color: rgba(184,255,60,0.38) !important;
        color: #F3F6EF !important;
        transform: translateX(2px);
    }}
    html body section[data-testid="stSidebar"] .stButton > button[kind="primary"] {{
        background: var(--atlas-lime) !important;
        border-color: var(--atlas-lime) !important;
        color: #050605 !important;
        font-weight: 800 !important;
        box-shadow: 0 8px 22px rgba(184,255,60,0.24) !important;
    }}
    html body section[data-testid="stSidebar"] .stButton > button[kind="primary"] * {{
        color: #050605 !important;
    }}
    /* All Cards across Rendimiento, Spot, Futuros, Bot, Config, Wallet, Perfil */
    .bento-white-card, .bento-kpi-white, .bento-black-card, .bento-user-pill {{
        background: var(--atlas-surface) !important;
        color: var(--atlas-text) !important;
        border: 1px solid var(--atlas-border) !important;
        border-radius: 16px !important;
        box-shadow: 0 12px 32px rgba(0,0,0,0.45), inset 0 1px 0 rgba(255,255,255,0.04) !important;
        font-variant-numeric: tabular-nums;
        transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease !important;
    }}
    .bento-kpi-white:hover, .bento-white-card:hover, .bento-black-card:hover {{
        transform: translateY(-2px);
        border-color: rgba(184,255,60,0.32) !important;
        box-shadow: 0 16px 36px rgba(0,0,0,0.6), 0 0 0 1px rgba(184,255,60,0.12) !important;
    }}
    .bento-kpi-num, .metric-val {{
        color: var(--atlas-text) !important;
        font-variant-numeric: tabular-nums !important;
        letter-spacing: -0.025em !important;
    }}
    /* Session Strip */
    .session-strip {{
        display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;
        background: var(--atlas-surface) !important;
        border: 1px solid var(--atlas-border) !important;
        border-radius: 14px !important;
        padding: 0.48rem 0.9rem;
        margin: -0.25rem 0 0.85rem 0;
    }}
    /* Main Content Typography */
    .main h1, .main h2, .main h3, .main h4, [data-testid="stAppViewContainer"] h1, [data-testid="stAppViewContainer"] h2, [data-testid="stAppViewContainer"] h3 {{
        color: var(--atlas-text) !important;
        letter-spacing: -0.02em !important;
    }}
    [data-testid="stMetric"] {{
        background: var(--atlas-surface-2) !important;
        border: 1px solid var(--atlas-border) !important;
        border-radius: 13px !important;
        padding: 10px 14px !important;
    }}
    [data-testid="stMetricLabel"] * {{
        color: var(--atlas-muted) !important;
        font-weight: 600 !important;
    }}
    [data-testid="stMetricValue"] {{
        color: var(--atlas-text) !important;
        font-variant-numeric: tabular-nums !important;
    }}
    /* Global Buttons inside Workspace */
    .main .stButton > button[kind="primary"], [data-testid="stAppViewContainer"] .stDownloadButton > button {{
        background: #B8FF3C !important;
        border: 1px solid rgba(184,255,60,0.85) !important;
        color: #070907 !important;
        font-weight: 600 !important;
        font-size: 0.84rem !important;
        letter-spacing: -0.01em !important;
        border-radius: 9px !important;
        padding: 0.42rem 0.9rem !important;
        box-shadow: inset 0 1px 0 rgba(255,255,255,0.35), 0 1px 2px rgba(0,0,0,0.45) !important;
        transition: background 0.14s ease, opacity 0.14s ease !important;
    }}
    .main .stButton > button[kind="primary"] *, [data-testid="stAppViewContainer"] .stDownloadButton > button * {{
        color: #070907 !important;
    }}
    .main .stButton > button[kind="primary"]:hover {{
        background: #C6FF5C !important;
    }}
    .main .stButton > button[kind="secondary"], .main .stButton > button:not([kind="primary"]) {{
        background: #10130F !important;
        border: 1px solid rgba(255,255,255,0.09) !important;
        color: #E2E8DC !important;
        font-weight: 500 !important;
        font-size: 0.84rem !important;
        border-radius: 9px !important;
        padding: 0.42rem 0.85rem !important;
        box-shadow: inset 0 1px 0 rgba(255,255,255,0.04) !important;
        transition: background 0.14s ease, border-color 0.14s ease !important;
    }}
    .main .stButton > button:hover {{
        background: #151913 !important;
        border-color: rgba(255,255,255,0.20) !important;
    }}
    .main .stButton > button:disabled {{
        opacity: 0.38 !important;
        cursor: not-allowed !important;
    }}
    /* Inputs, Selects, Tabs & Expanders */
    .stTextInput input, .stNumberInput input, .stTextArea textarea, [data-baseweb="select"] > div {{
        background: #0D100C !important;
        border: 1px solid rgba(255,255,255,0.10) !important;
        color: var(--atlas-text) !important;
        border-radius: 10px !important;
    }}
    .stTabs [data-baseweb="tab-list"] {{
        gap: 6px;
        background: transparent !important;
        border-bottom: 1px solid rgba(255,255,255,0.07) !important;
    }}
    .stTabs [data-baseweb="tab"] {{
        background: rgba(255,255,255,0.025) !important;
        border: 1px solid rgba(255,255,255,0.06) !important;
        border-radius: 10px 10px 0 0 !important;
        color: #9AA690 !important;
        font-weight: 600 !important;
    }}
    .stTabs [aria-selected="true"] {{
        background: var(--atlas-lime-soft) !important;
        border-color: rgba(184,255,60,0.42) !important;
        color: var(--atlas-lime) !important;
    }}
    div[data-testid="stExpander"] {{
        background: var(--atlas-surface) !important;
        border: 1px solid var(--atlas-border) !important;
        border-radius: 13px !important;
    }}
    /* === ATLAS v132 — Botones y menú estilo plano oscuro (patrón tipo BotsStrike) ===
       Filas planas sin brillo ni bordes; opción activa en azul grisáceo;
       botones secundarios en pizarra oscura, radio 10px. Se mantiene
       el verde lima de Atlas solo como acento del botón primario. */
    html body section[data-testid="stSidebar"] .stButton > button {{
        background: transparent !important;
        border: 1px solid transparent !important;
        border-radius: 10px !important;
        box-shadow: none !important;
        color: #A7B0BE !important;
        font-weight: 500 !important;
        font-size: 0.85rem !important;
        min-height: 38px !important;
        padding: 0.42rem 0.7rem !important;
        transform: none !important;
    }}
    html body section[data-testid="stSidebar"] .stButton > button:hover {{
        background: rgba(255,255,255,0.06) !important;
        border-color: transparent !important;
        color: #FFFFFF !important;
        transform: none !important;
    }}
    html body section[data-testid="stSidebar"] .stButton > button[kind="primary"] {{
        background: #26334D !important;
        border: 1px solid transparent !important;
        border-radius: 10px !important;
        width: 100% !important;
        box-shadow: none !important;
        color: #FFFFFF !important;
        font-weight: 600 !important;
        transform: none !important;
    }}
    html body section[data-testid="stSidebar"] .stButton > button[kind="primary"] * {{
        color: #FFFFFF !important;
    }}
    html body section[data-testid="stSidebar"] .gsb-lbl {{
        color: rgba(255,255,255,0.36) !important;
    }}
    html body section[data-testid="stSidebar"] .gsb-user-card {{
        background: #141C2B !important;
        border: 1px solid #26334D !important;
        border-radius: 10px !important;
        box-shadow: none !important;
    }}
    .main .stButton > button[kind="secondary"], .main .stButton > button:not([kind="primary"]) {{
        background: #161E2A !important;
        border: 1px solid #273449 !important;
        border-radius: 10px !important;
        box-shadow: none !important;
        color: #E6EDF7 !important;
    }}
    .main .stButton > button[kind="secondary"]:hover, .main .stButton > button:not([kind="primary"]):hover {{
        background: #1D2839 !important;
        border-color: #34465F !important;
    }}
    .main .stButton > button[kind="primary"] {{
        border-radius: 10px !important;
        box-shadow: none !important;
    }}
    .stTabs [data-baseweb="tab-list"] {{
        background: transparent !important;
        border-bottom: 1px solid rgba(255,255,255,0.07) !important;
        gap: 18px !important;
    }}
    .stTabs [data-baseweb="tab"] {{
        background: transparent !important;
        border: none !important;
        border-bottom: 2px solid transparent !important;
        border-radius: 0 !important;
        color: #8A94A6 !important;
        padding: 8px 2px !important;
    }}
    .stTabs [aria-selected="true"] {{
        background: transparent !important;
        border-bottom: 2px solid var(--atlas-lime) !important;
        color: #FFFFFF !important;
    }}
    /* === FIN ATLAS v132 === */
    </style>
    <div class="session-strip">
      <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
        <span style="font-size:0.75rem;font-weight:800;color:{T['text_muted']};margin-right:4px;">SESIONES EN VIVO:</span>
        {_sess_pills}
      </div>

    </div>
    """,
        unsafe_allow_html=True,
    )
    render_live_market_tape(dark_mode=(st.session_state.get("theme_mode", "Oscuro") == "Oscuro"))


    # --- VISTA DE PERFIL ---

if st.session_state["active_view"] == "profile":
    import html as _html_p
    _p_av_b64 = user.get("avatar_b64", "")
    _p_av_em = user.get("avatar", "🦊")
    if _p_av_b64:
        _p_av_html = f'<img src="data:image/png;base64,{_p_av_b64}" style="width:74px;height:74px;border-radius:999px;object-fit:cover;border:1px solid #2A2D35;"/>'
    else:
        _p_av_html = f'<div style="width:74px;height:74px;border-radius:999px;display:flex;align-items:center;justify-content:center;font-size:2.1rem;background:#16181D;border:1px solid #2A2D35;">{_p_av_em}</div>'

    _p_created = _html_p.escape(str(user.get("created_at", "—"))[:10])
    _p_name = _html_p.escape(str(user.get("name", "Trader")))
    _p_email = _html_p.escape(str(user.get("email", "")))
    _p_mode = st.session_state.get("broker_acct_mode", "DEMO")
    _p_ops_raw = list(st.session_state.get("atlas_ops_log", []))

    # Merge any settled DEMO trades from bot_worker bots if available
    try:
        from core.bot_worker import load_bots as _lb_p
        _p_bots = _lb_p(user.get("email", ""))
    except Exception:
        _p_bots = st.session_state.get("atlas_bots", [])
    _p_bot_closes = []
    for _bt in _p_bots:
        for _cv in (_bt.get("closes") or []):
            _p_bot_closes.append({
                "activo": _bt.get("par", "BTCUSDT"),
                "cuenta": _bt.get("cuenta", "DEMO"),
                "pnl": float(_cv),
                "fecha": _bt.get("last_refreshed", "—"),
                "estado": "BOT DEMO" if str(_bt.get("cuenta", "DEMO")).upper() == "DEMO" else "BOT",
                "tf": _bt.get("tf", "5m"),
            })
    _p_all_ops = list(reversed(_p_ops_raw)) + _p_bot_closes
    _p_total = len(_p_all_ops)
    _p_wins = [float(o.get("pnl", 0)) for o in _p_all_ops if float(o.get("pnl", 0)) > 0]
    _p_losses = [abs(float(o.get("pnl", 0))) for o in _p_all_ops if float(o.get("pnl", 0)) < 0]
    _p_decided = len(_p_wins) + len(_p_losses)
    _p_wr = (len(_p_wins) / _p_decided * 100.0) if _p_decided > 0 else 0.0
    _p_avg_win = (sum(_p_wins) / len(_p_wins)) if _p_wins else 0.0
    _p_avg_loss = (sum(_p_losses) / len(_p_losses)) if _p_losses else 0.0
    _p_net = sum(float(o.get("pnl", 0)) for o in _p_all_ops)
    _p_avg_ret = (_p_net / _p_total) if _p_total > 0 else 0.0
    _p_rr = (_p_avg_win / _p_avg_loss) if _p_avg_loss > 0 else (2.0 if _p_avg_win > 0 else 0.0)

    # Compute 5-axis radar values normalized 0..1 (honest baseline when 0 trades)
    import math as _math_p
    _r_trades = min(1.0, _p_total / 50.0)
    _r_rr = min(1.0, _p_rr / 3.0)
    _r_dd = max(0.08, 1.0 - min(0.92, _p_avg_loss / max(1.0, _p_avg_win + _p_avg_loss))) if _p_decided else 0.15
    _r_wr = (_p_wr / 100.0) if _p_decided else 0.15
    _r_ret = max(0.10, min(1.0, 0.5 + (_p_avg_ret / 50.0))) if _p_total else 0.15
    _radar_vals = [_r_trades if _p_total else 0.15, _r_rr if _p_decided else 0.15, _r_dd, _r_wr, _r_ret]

    def _pent_pts(vals, radius=74.0, cx=120.0, cy=108.0):
        pts = []
        for idx, v in enumerate(vals):
            ang = -_math_p.pi / 2 + idx * (2 * _math_p.pi / 5)
            pts.append(f"{cx + _math_p.cos(ang) * radius * v:.1f},{cy + _math_p.sin(ang) * radius * v:.1f}")
        return " ".join(pts)

    _grid_1 = _pent_pts([1.0] * 5)
    _grid_2 = _pent_pts([0.66] * 5)
    _grid_3 = _pent_pts([0.33] * 5)
    _data_poly = _pent_pts(_radar_vals)
    _axes_svg = ""
    for _idx in range(5):
        _ang = -_math_p.pi / 2 + _idx * (2 * _math_p.pi / 5)
        _x2 = 120.0 + _math_p.cos(_ang) * 74.0
        _y2 = 108.0 + _math_p.sin(_ang) * 74.0
        _axes_svg += f'<line x1="120" y1="108" x2="{_x2:.1f}" y2="{_y2:.1f}" stroke="#23262E" stroke-width="1"/>'

    st.markdown(
        """
        <style>
        .tt-shell {
            background: #0A0B0D;
            border: 1px solid #1E2026;
            border-radius: 16px;
            padding: 22px 24px;
            color: #F3F4F6;
        }
        .tt-badge {
            display: inline-flex; align-items: center; gap: 5px;
            padding: 3px 9px; border-radius: 5px;
            background: #15171C; border: 1px solid #262932;
            font-size: 0.68rem; font-weight: 600; color: #C9CDD6;
            letter-spacing: 0.04em; text-transform: uppercase;
        }
        .tt-card {
            background: #101114; border: 1px solid #1F2229;
            border-radius: 12px; padding: 14px 16px; margin-bottom: 10px;
        }
        .tt-stat {
            background: #101114; border: 1px solid #1F2229;
            border-radius: 10px; padding: 13px 15px;
        }
        .tt-stat-lbl { font-size: 0.66rem; font-weight: 600; letter-spacing: 0.08em; color: #7C828E; text-transform: uppercase; }
        .tt-stat-val { font-size: 1.25rem; font-weight: 700; color: #F9FAFB; margin-top: 4px; font-variant-numeric: tabular-nums; }
        .tt-track { position: relative; height: 6px; background: #1B1D24; border-radius: 999px; margin-top: 10px; overflow: hidden; }
        .tt-fill { height: 100%; border-radius: 999px; background: #E5E7EB; }
        .tt-fill-g { height: 100%; border-radius: 999px; background: #22C55E; }
        .tt-fill-r { height: 100%; border-radius: 999px; background: #EF4444; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown('<div class="tt-shell">', unsafe_allow_html=True)
    _pc_left, _pc_right = st.columns([0.62, 0.38], gap="large")

    with _pc_left:
        st.markdown(
            f"""<div style="display:flex;align-items:center;gap:18px;margin-bottom:18px;">
              {_p_av_html}
              <div>
                <div style="font-size:1.45rem;font-weight:700;color:#FFFFFF;letter-spacing:-0.02em;">{_p_name}</div>
                <div style="font-size:0.80rem;color:#7C828E;margin-top:2px;">{_p_email} · Miembro desde {_p_created}</div>
                <div style="display:flex;gap:7px;flex-wrap:wrap;margin-top:9px;">
                  <span class="tt-badge">Atlas Cloud</span>
                  <span class="tt-badge">{_p_mode}</span>
                  <span class="tt-badge">{_p_total} Trades</span>
                </div>
              </div>
            </div>""",
            unsafe_allow_html=True,
        )

        _tab_trades, _tab_edit = st.tabs(["Mis Trades", "Editar perfil"])
        with _tab_trades:
            _pf_col1, _pf_col2, _pf_col3, _ = st.columns([0.22, 0.24, 0.26, 0.28])
            _p_flt = st.session_state.get("profile_trade_flt", "Recientes")
            with _pf_col1:
                if st.button("Recientes", key="pf_flt_rec", type="primary" if _p_flt == "Recientes" else "secondary", use_container_width=True):
                    st.session_state["profile_trade_flt"] = "Recientes"; st.rerun()
            with _pf_col2:
                if st.button("Rentables", key="pf_flt_win", type="primary" if _p_flt == "Rentables" else "secondary", use_container_width=True):
                    st.session_state["profile_trade_flt"] = "Rentables"; st.rerun()
            with _pf_col3:
                if st.button("Con pérdida", key="pf_flt_los", type="primary" if _p_flt == "Con pérdida" else "secondary", use_container_width=True):
                    st.session_state["profile_trade_flt"] = "Con pérdida"; st.rerun()

            _filtered_ops = _p_all_ops
            if _p_flt == "Rentables":
                _filtered_ops = [o for o in _p_all_ops if float(o.get("pnl", 0)) > 0]
            elif _p_flt == "Con pérdida":
                _filtered_ops = [o for o in _p_all_ops if float(o.get("pnl", 0)) < 0]

            if not _filtered_ops:
                st.markdown(
                    '<div class="tt-card" style="text-align:center;padding:28px 18px;color:#7C828E;">'
                    '<div style="font-size:0.95rem;color:#D1D5DB;font-weight:600;margin-bottom:4px;">Sin operaciones registradas en este filtro</div>'
                    '<div style="font-size:0.78rem;">Activa un BOT en DEMO o guarda una operación en Rendimiento para construir tu historial y el gráfico radar.</div>'
                    '</div>',
                    unsafe_allow_html=True,
                )
            else:
                for _op in _filtered_ops[:8]:
                    _sym_o = _html_p.escape(str(_op.get("activo", "BTCUSDT")))
                    _pnl_o = float(_op.get("pnl", 0))
                    _dt_o = _html_p.escape(str(_op.get("fecha", "—")))
                    _st_o = _html_p.escape(str(_op.get("estado", _op.get("cuenta", "CERRADA"))))
                    _col_o = "#22C55E" if _pnl_o >= 0 else "#EF4444"
                    _pts_o = "0,30 18,26 36,28 54,18 72,20 90,10 110,8" if _pnl_o >= 0 else "0,10 18,14 36,12 54,22 72,19 90,28 110,32"
                    _ico_txt = _sym_o.replace("/", "")[:3].upper()
                    st.markdown(
                        f"""<div class="tt-card" style="display:flex;align-items:center;justify-content:space-between;gap:14px;">
                          <div style="display:flex;align-items:center;gap:12px;">
                            <div style="width:32px;height:32px;border-radius:8px;background:#181A20;border:1px solid #2A2E38;display:flex;align-items:center;justify-content:center;font-size:0.65rem;font-weight:700;color:#E5E7EB;">{_ico_txt}</div>
                            <div>
                              <div style="font-size:0.94rem;font-weight:700;color:#F9FAFB;">{_sym_o}</div>
                              <div style="font-size:0.74rem;color:#7C828E;font-variant-numeric:tabular-nums;">{_dt_o} · <span style="color:{_col_o};font-weight:600;">{_pnl_o:+.2f} USD</span></div>
                            </div>
                          </div>
                          <div style="display:flex;align-items:center;gap:16px;">
                            <svg viewBox="0 0 110 38" width="96" height="34" style="display:block;">
                              <polyline points="{_pts_o}" fill="none" stroke="{_col_o}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
                            </svg>
                            <span class="tt-badge">{_st_o}</span>
                          </div>
                        </div>""",
                        unsafe_allow_html=True,
                    )

        with _tab_edit:
            st.markdown('<div class="tt-card">', unsafe_allow_html=True)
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
                if st.button("Volver al Inicio", use_container_width=True):
                    st.session_state["active_view"] = "home_ui"
                    st.rerun()
            st.markdown("</div>", unsafe_allow_html=True)

    with _pc_right:
        _radar_note = "Datos reales" if _p_decided > 0 else "Sin historial aún"
        st.markdown(
            f"""<div class="tt-card" style="padding:16px 16px 10px 16px;">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
                <span style="font-size:0.74rem;color:#9CA3AF;">Perfil de desempeño</span>
                <span style="font-size:0.68rem;color:#6B7280;">{_radar_note}</span>
              </div>
              <svg viewBox="0 0 240 216" width="100%" style="max-height:220px;display:block;margin:0 auto;">
                <polygon points="{_grid_1}" fill="none" stroke="#22252E" stroke-width="1"/>
                <polygon points="{_grid_2}" fill="none" stroke="#1B1E25" stroke-width="1"/>
                <polygon points="{_grid_3}" fill="none" stroke="#1B1E25" stroke-width="1"/>
                {_axes_svg}
                <polygon points="{_data_poly}" fill="rgba(229,231,235,0.14)" stroke="#E5E7EB" stroke-width="1.5"/>
                <text x="120" y="20" text-anchor="middle" fill="#6B7280" font-size="8.2" font-weight="600">TRADES TOTALES</text>
                <text x="206" y="84" text-anchor="middle" fill="#6B7280" font-size="8.2" font-weight="600">RIESGO/BEN.</text>
                <text x="184" y="188" text-anchor="middle" fill="#6B7280" font-size="8.2" font-weight="600">DRAWDOWN</text>
                <text x="58" y="188" text-anchor="middle" fill="#6B7280" font-size="8.2" font-weight="600">WIN RATE</text>
                <text x="34" y="84" text-anchor="middle" fill="#6B7280" font-size="8.2" font-weight="600">RETORNO</text>
              </svg>
            </div>""",
            unsafe_allow_html=True,
        )

        _c1, _c2 = st.columns(2, gap="small")
        with _c1:
            st.markdown(f'<div class="tt-stat"><div class="tt-stat-lbl">Avg. Win</div><div class="tt-stat-val" style="color:#4ADE80;">${_p_avg_win:,.2f}</div></div>', unsafe_allow_html=True)
        with _c2:
            st.markdown(f'<div class="tt-stat"><div class="tt-stat-lbl">Avg. Loss</div><div class="tt-stat-val" style="color:#F87171;">${_p_avg_loss:,.2f}</div></div>', unsafe_allow_html=True)

        _ret_pct_bar = max(4, min(100, round(50 + _p_avg_ret))) if _p_total else 0
        _ret_cls = "tt-fill-g" if _p_avg_ret >= 0 else "tt-fill-r"
        st.markdown(
            f'<div class="tt-stat" style="margin-top:8px;">'
            f'<div class="tt-stat-lbl">Avg. Return</div>'
            f'<div class="tt-stat-val">{_p_avg_ret:+.2f} USD</div>'
            f'<div class="tt-track"><div class="{_ret_cls}" style="width:{_ret_pct_bar}%;"></div></div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="tt-stat" style="margin-top:8px;">'
            f'<div class="tt-stat-lbl">Win Rate</div>'
            f'<div class="tt-stat-val">{_p_wr:.2f}%</div>'
            f'<div class="tt-track"><div class="tt-fill" style="width:{_p_wr:.1f}%;"></div></div>'
            f'</div>',
            unsafe_allow_html=True,
        )

    st.markdown('</div>', unsafe_allow_html=True)
    st.stop()


# --- VISTA INTERNA: INICIO (1-TO-1 OBSIDIAN MONITOR LAYOUT · v128) ---
if st.session_state["active_view"] == "home_ui":
    import json as _json_vx
    from datetime import datetime as _dt_vx

    _BINANCE_HOSTS = (
        "https://data-api.binance.vision",
        "https://api.binance.com",
        "https://api1.binance.com",
    )

    def _bget(path, params, timeout=5):
        for host in _BINANCE_HOSTS:
            try:
                r = requests.get(host + path, params=params, timeout=timeout)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                continue
        return None

    @st.cache_data(ttl=20, show_spinner=False)
    def _fetch_vx_live():
        candles = []
        vols = []
        tickers = {}
        rk = _bget("/api/v3/klines", {"symbol": "BTCUSDT", "interval": "1h", "limit": 64}, timeout=6)
        if rk:
            for row in rk:
                dt_lbl = _dt_vx.utcfromtimestamp(int(row[0]) / 1000.0).strftime("%d %b %H:%M")
                candles.append([float(row[1]), float(row[4]), float(row[3]), float(row[2]), dt_lbl])
                vols.append(float(row[5]))
        syms = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT", "ADAUSDT", "AVAXUSDT")
        batch = _bget("/api/v3/ticker/24hr", {"symbols": _json_vx.dumps(list(syms), separators=(",", ":"))}, timeout=6)
        if isinstance(batch, list):
            for dj in batch:
                sym = dj.get("symbol")
                if sym in syms:
                    tickers[sym] = {
                        "price": float(dj.get("lastPrice", 0)),
                        "chg": float(dj.get("priceChangePercent", 0)),
                        "chgAbs": float(dj.get("priceChange", 0)),
                        "high": float(dj.get("highPrice", 0)),
                        "low": float(dj.get("lowPrice", 0)),
                        "qvol": float(dj.get("quoteVolume", 0)),
                    }
        return candles, vols, tickers

    _vx_candles, _vx_vols, _vx_ticks = _fetch_vx_live()
    _init_json = _json_vx.dumps({
        "candles": _vx_candles,
        "vols": _vx_vols,
        "ticks": _vx_ticks,
    })

    components.html(
        f"""
        <!doctype html>
        <html><head><meta charset="utf-8"/>
        <style>
          *{{box-sizing:border-box;margin:0;padding:0;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;}}
          html,body{{background:transparent;color:#E5E7EB;overflow:hidden;}}
          .shell{{
            background:#070B14;
            border:1px solid #182235;
            border-radius:16px;
            padding:12px;
            box-shadow:0 20px 50px rgba(0,0,0,0.65);
          }}
          .chart-card{{
            background:#050811;
            border:1px solid #162033;
            border-radius:12px;
            overflow:hidden;
          }}
          .toolbar{{
            display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;
            padding:8px 12px;border-bottom:1px solid #131C2E;background:#080D18;
          }}
          .tb-group{{display:flex;align-items:center;gap:5px;}}
          .sym-pill{{
            display:inline-flex;align-items:center;gap:7px;padding:4px 10px;border-radius:6px;
            background:#0F172A;border:1px solid #223047;color:#F8FAFC;font-size:12px;font-weight:700;
          }}
          .tf-btn{{
            padding:4px 8px;border-radius:5px;font-size:11px;font-weight:600;color:#8292AC;
            background:transparent;border:1px solid transparent;cursor:pointer;
          }}
          .tf-btn:hover{{color:#E5E7EB;background:#11192A;}}
          .tf-btn.on{{color:#FFFFFF;background:#162238;border-color:#263754;}}
          .sep{{width:1px;height:16px;background:#1A2438;margin:0 4px;}}
          .px-info{{display:flex;align-items:baseline;gap:8px;font-variant-numeric:tabular-nums;}}
          .px-big{{font-size:16px;font-weight:700;color:#F8FAFC;}}
          .px-chg{{font-size:11px;font-weight:600;}}
          .up{{color:#4ADE80;}} .dn{{color:#F87171;}}
          .live-dot{{font-size:10px;font-weight:600;color:#4ADE80;letter-spacing:0.04em;}}

          .chart-body{{display:flex;height:360px;}}
          .rail{{
            width:38px;border-right:1px solid #131C2E;background:#070B14;
            display:flex;flex-direction:column;align-items:center;padding:10px 0;gap:10px;
          }}
          .rail-btn{{
            width:26px;height:26px;border-radius:6px;border:1px solid transparent;background:transparent;
            color:#6B7A94;font-size:12px;font-weight:600;cursor:pointer;display:flex;align-items:center;justify-content:center;
          }}
          .rail-btn:hover{{color:#E5E7EB;background:#111827;}}
          .rail-btn.on{{color:#38BDF8;background:#0F1E33;border-color:#1E3A5F;}}
          .cv-wrap{{position:relative;flex:1;min-width:0;}}
          #tip{{
            display:none;position:absolute;top:10px;left:12px;pointer-events:none;
            background:rgba(7,11,20,0.94);border:1px solid #24324B;border-radius:7px;
            padding:5px 10px;font-size:10.5px;color:#E2E8F0;font-variant-numeric:tabular-nums;
          }}

          .deck{{display:grid;grid-template-columns:1.55fr 1fr;gap:12px;margin-top:12px;}}
          .panel{{
            background:#050811;border:1px solid #162033;border-radius:12px;padding:12px 14px;
          }}
          .panel-head{{
            display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;
          }}
          .panel-title{{font-size:12.5px;font-weight:700;color:#F8FAFC;display:flex;align-items:center;gap:7px;}}
          table.wl{{width:100%;border-collapse:collapse;font-size:11.5px;font-variant-numeric:tabular-nums;}}
          table.wl th{{
            text-align:left;font-size:10px;font-weight:600;color:#64748B;text-transform:uppercase;
            letter-spacing:0.05em;padding:5px 6px 7px 6px;border-bottom:1px solid #131C2E;
          }}
          table.wl th.r, table.wl td.r{{text-align:right;}}
          table.wl tr.wrow{{cursor:pointer;border-bottom:1px solid #0E1525;}}
          table.wl tr.wrow:hover{{background:#0C1322;}}
          table.wl tr.wrow.active{{background:#101B30;}}
          table.wl td{{padding:7px 6px;color:#CBD5E1;}}
          .ico{{
            width:20px;height:20px;border-radius:999px;display:inline-flex;align-items:center;justify-content:center;
            font-size:9px;font-weight:800;color:#FFF;margin-right:7px;vertical-align:middle;
          }}
          .hex-legend{{display:flex;justify-content:center;gap:12px;font-size:10px;color:#6B7A94;margin-top:4px;}}
          .hex-legend span{{display:inline-flex;align-items:center;gap:4px;}}
          .ldot{{width:7px;height:7px;border-radius:50%;display:inline-block;}}
        </style></head><body>
        <div class="shell">
          <div class="chart-card">
            <div class="toolbar">
              <div class="tb-group">
                <span class="sym-pill" id="sym_pill">BTC / USDT</span>
                <span class="sep"></span>
                <button class="tf-btn" data-tf="1m">1M</button>
                <button class="tf-btn" data-tf="5m">5M</button>
                <button class="tf-btn" data-tf="15m">15M</button>
                <button class="tf-btn on" data-tf="1h">1H</button>
                <button class="tf-btn" data-tf="4h">4H</button>
                <button class="tf-btn" data-tf="1d">1D</button>
                <span class="sep"></span>
                <button class="tf-btn on" id="btn_mode_candle" title="Velas">Velas</button>
                <button class="tf-btn" id="btn_mode_line" title="Línea">Línea</button>
                <button class="tf-btn on" id="btn_ema" title="EMA 20/50">f EMA</button>
              </div>
              <div class="px-info">
                <span class="px-big" id="main_px">—</span>
                <span class="px-chg up" id="main_chg">+0.00%</span>
                <span class="live-dot" id="feed_lbl">● LIVE</span>
              </div>
            </div>
            <div class="chart-body">
              <div class="rail">
                <button class="rail-btn on" id="r_cross" title="Cursor">+</button>
                <button class="rail-btn on" id="r_ema" title="EMA 20/50">ƒ</button>
                <button class="rail-btn" id="r_sr" title="Soporte / Resistencia">≡</button>
                <button class="rail-btn on" id="r_vol" title="Volumen">▮</button>
                <button class="rail-btn" id="r_mode" title="Cambiar velas/línea">∿</button>
                <button class="rail-btn" id="r_refresh" title="Actualizar">↻</button>
              </div>
              <div class="cv-wrap">
                <canvas id="jc" style="width:100%;height:360px;display:block;"></canvas>
                <div id="tip"></div>
              </div>
            </div>
          </div>

          <div class="deck">
            <div class="panel">
              <div class="panel-head">
                <div class="panel-title">Watchlist <span style="font-size:10px;color:#64748B;font-weight:500;">(clic para cambiar gráfico)</span></div>
                <span style="font-size:10px;color:#64748B;">Binance 24h</span>
              </div>
              <table class="wl">
                <thead>
                  <tr><th>Symbol</th><th class="r">Last</th><th class="r">Change</th><th class="r">Change %</th></tr>
                </thead>
                <tbody id="wl_body"></tbody>
              </table>
            </div>

            <div class="panel" style="display:flex;flex-direction:column;justify-content:space-between;">
              <div class="panel-head">
                <div class="panel-title" id="hex_title">BTC · Mapa de calor</div>
                <span style="font-size:10px;color:#64748B;">64 velas</span>
              </div>
              <canvas id="hexcv" style="width:100%;height:205px;display:block;"></canvas>
              <div class="hex-legend">
                <span><i class="ldot" style="background:#FACC15;"></i>+Fuerte</span>
                <span><i class="ldot" style="background:#F97316;"></i>+Mod</span>
                <span><i class="ldot" style="background:#DC2626;"></i>Mixto</span>
                <span><i class="ldot" style="background:#4C1D95;"></i>-Mod</span>
                <span><i class="ldot" style="background:#1E293B;"></i>-Bajo</span>
              </div>
            </div>
          </div>
        </div>

        <script>
          (function(){{
            const INIT = {_init_json};
            const HOSTS = ["https://data-api.binance.vision", "https://api.binance.com"];
            const SYMS = [
              {{sym:"BTCUSDT", short:"BTC", name:"Bitcoin", dec:2, col:"#F59E0B", ico:"₿"}},
              {{sym:"ETHUSDT", short:"ETH", name:"Ethereum", dec:2, col:"#6366F1", ico:"Ξ"}},
              {{sym:"SOLUSDT", short:"SOL", name:"Solana", dec:2, col:"#14B8A6", ico:"S"}},
              {{sym:"BNBUSDT", short:"BNB", name:"BNB", dec:2, col:"#EAB308", ico:"B"}},
              {{sym:"XRPUSDT", short:"XRP", name:"Ripple", dec:4, col:"#64748B", ico:"X"}},
              {{sym:"DOGEUSDT", short:"DOGE", name:"Dogecoin", dec:4, col:"#A16207", ico:"Ð"}},
              {{sym:"ADAUSDT", short:"ADA", name:"Cardano", dec:4, col:"#2563EB", ico:"A"}},
              {{sym:"AVAXUSDT", short:"AVAX", name:"Avalanche", dec:2, col:"#DC2626", ico:"Λ"}}
            ];
            let activeSym = "BTCUSDT", activeTf = "1h";
            let chartMode = "candle", showEma = true, showSR = false, showVol = true;
            let candles = INIT.candles || [], vols = INIT.vols || [], ticks = INIT.ticks || {{}};

            const fmtP = (v, d=2) => (v > 0 ? v.toLocaleString("en-US", {{minimumFractionDigits:d, maximumFractionDigits:d}}) : "—");
            const metaOf = s => SYMS.find(x => x.sym === s) || SYMS[0];

            async function bFetch(p) {{
              for (const h of HOSTS) {{
                try {{ const r = await fetch(h + p, {{cache:"no-store"}}); if (r.ok) return await r.json(); }} catch(e) {{}}
              }}
              return null;
            }}

            function fit(el) {{
              const rect = el.getBoundingClientRect();
              const dpr = Math.min(window.devicePixelRatio || 1, 2);
              const w = Math.max(60, Math.round(rect.width)), h = Math.max(40, Math.round(rect.height));
              if (el.width !== Math.round(w * dpr) || el.height !== Math.round(h * dpr)) {{
                el.width = Math.round(w * dpr); el.height = Math.round(h * dpr);
              }}
              const ctx = el.getContext("2d");
              ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
              return {{ctx, W:w, H:h}};
            }}

            function emaArr(vals, len) {{
              const k = 2 / (len + 1), out = [];
              let prev = vals[0];
              for (let i = 0; i < vals.length; i++) {{
                prev = i === 0 ? vals[i] : vals[i] * k + prev * (1 - k);
                out.push(prev);
              }}
              return out;
            }}

            function drawChart(hi) {{
              const cv = document.getElementById("jc");
              const {{ctx, W, H}} = fit(cv);
              const pL = 10, pR = 74, pT = 18, pB = 26;
              const pW = W - pL - pR, pH = H - pT - pB;
              ctx.clearRect(0, 0, W, H);
              if (!candles.length) return;

              let mn = Infinity, mx = -Infinity;
              candles.forEach(d => {{ if (d[2] < mn) mn = d[2]; if (d[3] > mx) mx = d[3]; }});
              const pad = (mx - mn) * 0.08 || 1;
              mn -= pad; mx += pad;
              const rng = Math.max(1e-6, mx - mn);
              const sy = v => pT + (1 - (v - mn) / rng) * pH;
              const cw = pW / candles.length;
              const meta = metaOf(activeSym);

              // Subtle dashed vertical + horizontal grid (Image 2 aesthetic)
              ctx.save();
              ctx.strokeStyle = "rgba(148,163,184,0.065)";
              ctx.setLineDash([2, 5]);
              ctx.fillStyle = "#64748B";
              ctx.font = "500 10px Inter,sans-serif";
              for (let i = 0; i <= 5; i++) {{
                const y = pT + (pH * i) / 5, val = mx - (rng * i) / 5;
                ctx.beginPath(); ctx.moveTo(pL, y); ctx.lineTo(W - pR, y); ctx.stroke();
                ctx.fillText(fmtP(val, meta.dec === 4 ? 4 : 2), W - pR + 7, y + 3);
              }}
              const vstep = Math.max(1, Math.floor(candles.length / 8));
              for (let i = 0; i < candles.length; i += vstep) {{
                const x = pL + i * cw + cw * 0.5;
                ctx.beginPath(); ctx.moveTo(x, pT); ctx.lineTo(x, pT + pH); ctx.stroke();
                ctx.fillText((candles[i][4] || "").slice(0, 11), x - 18, H - 8);
              }}
              ctx.restore();

              // Optional volume histogram at bottom
              if (showVol && vols.length === candles.length) {{
                const maxV = Math.max(...vols, 1e-6);
                vols.forEach((v, i) => {{
                  const bh = (v / maxV) * (pH * 0.18);
                  const bull = candles[i][1] >= candles[i][0];
                  ctx.fillStyle = bull ? "rgba(34,197,94,0.16)" : "rgba(239,68,68,0.16)";
                  ctx.fillRect(pL + i * cw + cw * 0.18, pT + pH - bh, Math.max(2, cw * 0.64), bh);
                }});
              }}

              // Optional Support / Resistance dashed lines
              if (showSR) {{
                const hiSR = Math.max(...candles.slice(-40).map(d => d[3]));
                const loSR = Math.min(...candles.slice(-40).map(d => d[2]));
                ctx.save(); ctx.setLineDash([5, 5]); ctx.lineWidth = 1.2;
                ctx.strokeStyle = "rgba(248,113,113,0.55)"; ctx.beginPath(); ctx.moveTo(pL, sy(hiSR)); ctx.lineTo(W - pR, sy(hiSR)); ctx.stroke();
                ctx.strokeStyle = "rgba(74,222,128,0.55)"; ctx.beginPath(); ctx.moveTo(pL, sy(loSR)); ctx.lineTo(W - pR, sy(loSR)); ctx.stroke();
                ctx.restore();
              }}

              // Candlesticks or Line
              if (chartMode === "candle") {{
                const bw = Math.max(3, Math.min(11, cw * 0.58));
                candles.forEach((d, i) => {{
                  const [o, c, l, h] = d, x = pL + i * cw + cw * 0.5, bull = c >= o;
                  const col = bull ? "#22C55E" : "#EF4444";
                  ctx.save();
                  if (bull) {{ ctx.shadowColor = "rgba(34,197,94,0.42)"; ctx.shadowBlur = hi === i ? 14 : 9; }}
                  ctx.strokeStyle = col; ctx.lineWidth = hi === i ? 1.8 : 1.2;
                  ctx.beginPath(); ctx.moveTo(x, sy(h)); ctx.lineTo(x, sy(l)); ctx.stroke();
                  const y1 = sy(Math.max(o, c)), y2 = sy(Math.min(o, c));
                  ctx.fillStyle = bull ? (hi === i ? "#4ADE80" : "#22C55E") : (hi === i ? "#F87171" : "#DC2626");
                  ctx.fillRect(x - bw/2, y1, bw, Math.max(2, y2 - y1));
                  ctx.restore();
                }});
              }} else {{
                ctx.beginPath();
                candles.forEach((d, i) => {{
                  const x = pL + i * cw + cw * 0.5, y = sy(d[1]);
                  i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
                }});
                ctx.strokeStyle = "#4ADE80"; ctx.lineWidth = 2; ctx.stroke();
              }}

              // Optional EMA 20 / EMA 50 overlays
              if (showEma && candles.length > 20) {{
                const closes = candles.map(d => d[1]);
                const drawE = (arr, col) => {{
                  ctx.beginPath();
                  arr.forEach((v, i) => {{ const x = pL + i * cw + cw * 0.5, y = sy(v); i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y); }});
                  ctx.strokeStyle = col; ctx.lineWidth = 1.25; ctx.stroke();
                }};
                drawE(emaArr(closes, 20), "rgba(56,189,248,0.75)");
                drawE(emaArr(closes, 50), "rgba(251,191,36,0.68)");
              }}

              // Crosshair
              if (hi >= 0 && hi < candles.length) {{
                const hx = pL + hi * cw + cw * 0.5;
                ctx.save(); ctx.strokeStyle = "rgba(148,163,184,0.35)"; ctx.setLineDash([3,3]);
                ctx.beginPath(); ctx.moveTo(hx, pT); ctx.lineTo(hx, pT + pH); ctx.stroke();
                ctx.restore();
              }}

              // Last price pill
              const lc = candles[candles.length - 1][1], ly = sy(lc);
              ctx.save(); ctx.setLineDash([3, 4]); ctx.strokeStyle = "rgba(74,222,128,0.45)";
              ctx.beginPath(); ctx.moveTo(pL, ly); ctx.lineTo(W - pR, ly); ctx.stroke(); ctx.restore();
              ctx.fillStyle = "#16A34A"; ctx.beginPath(); ctx.roundRect(W - pR + 3, ly - 9, 68, 18, 4); ctx.fill();
              ctx.fillStyle = "#FFFFFF"; ctx.font = "600 10px Inter,sans-serif";
              ctx.fillText(fmtP(lc, meta.dec === 4 ? 4 : 2), W - pR + 7, ly + 3.5);
            }}

            function drawHexMap() {{
              const cv = document.getElementById("hexcv");
              const {{ctx, W, H}} = fit(cv);
              ctx.clearRect(0, 0, W, H);
              const rets = [];
              for (let i = 1; i < candles.length; i++) {{
                rets.push((candles[i][1] - candles[i-1][1]) / Math.max(1e-9, candles[i-1][1]) * 100);
              }}
              const cx = W / 2, cy = H / 2, r = Math.min(W, H) / 14.5;
              const rings = 4;
              const cells = [];
              for (let q = -rings; q <= rings; q++) {{
                for (let s = -rings; s <= rings; s++) {{
                  const t = -q - s;
                  if (Math.max(Math.abs(q), Math.abs(s), Math.abs(t)) <= rings) {{
                    const dist = Math.max(Math.abs(q), Math.abs(s), Math.abs(t));
                    const x = cx + r * 1.72 * (q + s / 2);
                    const y = cy + r * 1.50 * s;
                    cells.push({{x, y, dist}});
                  }}
                }}
              }}
              // Sort by distance from center so newest/strongest returns sit in the core
              cells.sort((a, b) => a.dist - b.dist);
              const heatColor = (ret) => {{
                if (ret > 0.7) return "#FACC15";
                if (ret > 0.25) return "#F97316";
                if (ret > 0.0) return "#DC2626";
                if (ret > -0.25) return "#7E22CE";
                if (ret > -0.6) return "#3B0764";
                return "#1E293B";
              }};
              cells.forEach((cell, i) => {{
                const ret = rets.length ? rets[(rets.length - 1 - (i % rets.length))] : (cell.dist === 0 ? 0.8 : -0.1);
                ctx.beginPath();
                for (let k = 0; k < 6; k++) {{
                  const ang = (Math.PI / 180) * (60 * k - 30);
                  const px = cell.x + (r - 1.2) * Math.cos(ang);
                  const py = cell.y + (r - 1.2) * Math.sin(ang);
                  k === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py);
                }}
                ctx.closePath();
                ctx.fillStyle = heatColor(ret);
                ctx.fill();
                ctx.strokeStyle = "#050811";
                ctx.lineWidth = 1.6;
                ctx.stroke();
              }});
            }}

            function renderUI() {{
              const meta = metaOf(activeSym);
              const tk = ticks[activeSym] || {{price:0, chg:0, chgAbs:0}};
              document.getElementById("sym_pill").textContent = `${{meta.short}} / USDT`;
              document.getElementById("hex_title").textContent = `${{meta.short}} · Mapa de calor`;
              document.getElementById("main_px").textContent = fmtP(tk.price, meta.dec);
              const ch = document.getElementById("main_chg");
              ch.textContent = `${{tk.chg >= 0 ? "+" : ""}}${{tk.chg.toFixed(2)}}%`;
              ch.className = "px-chg " + (tk.chg >= 0 ? "up" : "dn");
              document.getElementById("feed_lbl").textContent = (candles.length && tk.price > 0) ? `● LIVE · ${{activeTf.toUpperCase()}}` : "● CONECTANDO";

              const tbody = document.getElementById("wl_body");
              tbody.innerHTML = SYMS.map(m => {{
                const t = ticks[m.sym] || {{price:0, chg:0, chgAbs:0}};
                const bull = t.chg >= 0;
                const on = m.sym === activeSym ? "active" : "";
                return `<tr class="wrow ${{on}}" data-sym="${{m.sym}}">
                  <td><span class="ico" style="background:${{m.col}};">${{m.ico}}</span><b style="color:#F8FAFC;">${{m.short}}</b> <span style="color:#64748B;font-size:10px;">${{m.name}}</span></td>
                  <td class="r" style="color:#F8FAFC;font-weight:600;">${{fmtP(t.price, m.dec)}}</td>
                  <td class="r" style="color:${{bull ? '#4ADE80' : '#F87171'}};">${{bull ? '+' : ''}}${{fmtP(Math.abs(t.chgAbs || 0), m.dec).replace(/^/, t.chgAbs < 0 ? '-' : '')}}</td>
                  <td class="r" style="color:${{bull ? '#4ADE80' : '#F87171'}};font-weight:600;">${{bull ? '+' : ''}}${{t.chg.toFixed(2)}}%</td>
                </tr>`;
              }}).join("");
              tbody.querySelectorAll(".wrow").forEach(tr => tr.addEventListener("click", () => {{
                activeSym = tr.dataset.sym;
                loadCandles();
              }}));

              drawChart(-1);
              drawHexMap();
            }}

            let _klineWs = null, _tickWs = null, _pollTimer = null;
            function _closeStreams() {{
              try {{ if (_klineWs) {{ _klineWs.close(); _klineWs = null; }} }} catch(e) {{}}
              try {{ if (_tickWs) {{ _tickWs.close(); _tickWs = null; }} }} catch(e) {{}}
              if (_pollTimer) {{ clearInterval(_pollTimer); _pollTimer = null; }}
            }}
            function _startLiveStream(sym, tf) {{
              _closeStreams();
              const ls = sym.toLowerCase();
              const ltf = tf.toLowerCase();
              let wsAlive = false;
              try {{
                _klineWs = new WebSocket(`wss://stream.binance.com:9443/ws/${{ls}}@kline_${{ltf}}`);
                _klineWs.onopen = () => {{ wsAlive = true; }};
                _klineWs.onmessage = (ev) => {{
                  try {{
                    const msg = JSON.parse(ev.data);
                    const k = msg.k;
                    if (!k) return;
                    const o = parseFloat(k.o), c = parseFloat(k.c), l = parseFloat(k.l), h = parseFloat(k.h), v = parseFloat(k.v);
                    const lbl = new Date(k.t).toISOString().slice(11, 16);
                    if (candles.length) {{
                      const lastLbl = candles[candles.length - 1][4];
                      if (k.x || lastLbl !== lbl) {{
                        if (lastLbl === lbl) {{
                          candles[candles.length - 1] = [o, c, l, h, lbl];
                          vols[vols.length - 1] = v;
                        }} else {{
                          candles.push([o, c, l, h, lbl]);
                          vols.push(v);
                          if (candles.length > 64) {{ candles.shift(); vols.shift(); }}
                        }}
                      }} else {{
                        candles[candles.length - 1] = [o, c, l, h, lbl];
                        vols[vols.length - 1] = v;
                      }}
                    }}
                    if (!ticks[sym]) ticks[sym] = {{ price: c, chg: 0, chgAbs: 0 }};
                    ticks[sym].price = c;
                    if (sym === activeSym) {{
                      const meta = SYMS.find(s => s.sym === activeSym) || SYMS[0];
                      const pxEl = document.getElementById("main_px");
                      if (pxEl) pxEl.textContent = fmtP(c, meta.dec);
                      drawChart(-1);
                    }}
                  }} catch(e) {{}}
                }};
                _klineWs.onerror = () => {{ wsAlive = false; }};
              }} catch(e) {{ wsAlive = false; }}

              try {{
                _tickWs = new WebSocket(`wss://stream.binance.com:9443/ws/${{ls}}@ticker`);
                _tickWs.onmessage = (ev) => {{
                  try {{
                    const dj = JSON.parse(ev.data);
                    const pr = parseFloat(dj.c || 0);
                    const pc = parseFloat(dj.P || 0);
                    const pa = parseFloat(dj.p || 0);
                    if (pr > 0) {{
                      ticks[sym] = {{ price: pr, chg: pc, chgAbs: pa }};
                      if (sym === activeSym) {{
                        const ch = document.getElementById("main_chg");
                        if (ch) {{
                          ch.textContent = `${{pc >= 0 ? "+" : ""}}${{pc.toFixed(2)}}%`;
                          ch.className = "px-chg " + (pc >= 0 ? "up" : "dn");
                        }}
                      }}
                    }}
                  }} catch(e) {{}}
                }};
              }} catch(e) {{}}

              // Smooth 2.5s REST fallback if WebSocket is blocked by network/firewall
              _pollTimer = setInterval(async () => {{
                if (wsAlive) return;
                const rk = await bFetch(`/api/v3/klines?symbol=${{activeSym}}&interval=${{activeTf}}&limit=64`);
                if (Array.isArray(rk) && rk.length) {{
                  candles = rk.map(r => [parseFloat(r[1]), parseFloat(r[4]), parseFloat(r[3]), parseFloat(r[2]), new Date(r[0]).toISOString().slice(11, 16)]);
                  vols = rk.map(r => parseFloat(r[5]));
                  const lc = candles[candles.length - 1][1];
                  if (ticks[activeSym]) ticks[activeSym].price = lc;
                  renderUI();
                }}
              }}, 2500);
            }}

            async function loadCandles() {{
              const rk = await bFetch(`/api/v3/klines?symbol=${{activeSym}}&interval=${{activeTf}}&limit=64`);
              if (Array.isArray(rk) && rk.length) {{
                candles = rk.map(r => [parseFloat(r[1]), parseFloat(r[4]), parseFloat(r[3]), parseFloat(r[2]), new Date(r[0]).toISOString().slice(11, 16)]);
                vols = rk.map(r => parseFloat(r[5]));
                renderUI();
              }}
              _startLiveStream(activeSym, activeTf);
            }}

            async function refreshAll() {{
              const sp = encodeURIComponent(JSON.stringify(SYMS.map(s => s.sym)));
              const batch = await bFetch(`/api/v3/ticker/24hr?symbols=${{sp}}`);
              if (Array.isArray(batch)) batch.forEach(dj => {{
                ticks[dj.symbol] = {{
                  price: parseFloat(dj.lastPrice || 0),
                  chg: parseFloat(dj.priceChangePercent || 0),
                  chgAbs: parseFloat(dj.priceChange || 0),
                }};
              }});
              await loadCandles();
            }}

            document.querySelectorAll(".tf-btn[data-tf]").forEach(el => el.addEventListener("click", () => {{
              activeTf = el.dataset.tf;
              document.querySelectorAll(".tf-btn[data-tf]").forEach(x => x.classList.toggle("on", x.dataset.tf === activeTf));
              loadCandles();
            }}));
            const toggleMode = (m) => {{
              chartMode = m;
              document.getElementById("btn_mode_candle").classList.toggle("on", m === "candle");
              document.getElementById("btn_mode_line").classList.toggle("on", m === "line");
              drawChart(-1);
            }};
            document.getElementById("btn_mode_candle").onclick = () => toggleMode("candle");
            document.getElementById("btn_mode_line").onclick = () => toggleMode("line");
            document.getElementById("r_mode").onclick = () => toggleMode(chartMode === "candle" ? "line" : "candle");
            const toggleEma = () => {{
              showEma = !showEma;
              document.getElementById("btn_ema").classList.toggle("on", showEma);
              document.getElementById("r_ema").classList.toggle("on", showEma);
              drawChart(-1);
            }};
            document.getElementById("btn_ema").onclick = toggleEma;
            document.getElementById("r_ema").onclick = toggleEma;
            document.getElementById("r_sr").onclick = (e) => {{ showSR = !showSR; e.currentTarget.classList.toggle("on", showSR); drawChart(-1); }};
            document.getElementById("r_vol").onclick = (e) => {{ showVol = !showVol; e.currentTarget.classList.toggle("on", showVol); drawChart(-1); }};
            document.getElementById("r_refresh").onclick = () => refreshAll();

            const jc = document.getElementById("jc"), tip = document.getElementById("tip");
            jc.addEventListener("mousemove", e => {{
              if (!candles.length) return;
              const r = jc.getBoundingClientRect(), x = e.clientX - r.left;
              const idx = Math.floor((x - 10) / ((r.width - 84) / candles.length));
              if (idx >= 0 && idx < candles.length) {{
                drawChart(idx);
                const [o, c, l, h, dt] = candles[idx];
                const meta = metaOf(activeSym);
                tip.style.display = "block";
                tip.innerHTML = `<b style="color:${{c>=o?'#4ADE80':'#F87171'}}">${{dt}}</b> · O:${{fmtP(o,meta.dec)}} · H:${{fmtP(h,meta.dec)}} · L:${{fmtP(l,meta.dec)}} · C:${{fmtP(c,meta.dec)}}`;
              }}
            }});
            jc.addEventListener("mouseleave", () => {{ drawChart(-1); tip.style.display = "none"; }});

            renderUI();
            refreshAll();
            window.addEventListener("resize", () => renderUI());
            setInterval(refreshAll, 15000);
          }})();
        </script>
        </body></html>
        """,
        height=725,
        scrolling=False,
    )
    st.stop()


# --- VISTA: MIS BOTS (v131 · VIDEO 1:1 + BLOQUEO SIN BROKER + QUOTEX) ---
if st.session_state["active_view"] == "bots":
    bots = st.session_state.setdefault("atlas_bots", [])
    # v136: trabajador en segundo plano + bots persistidos (siguen con la web cerrada)
    _sync_bots = None
    _wstat = {"running": False, "heartbeat_age_s": None}
    try:
        from core.bot_worker import load_bots as _load_bots_p, sync_bots as _sync_bots_p, start_worker as _start_worker_p, worker_status as _worker_status_p
        _sync_bots = _sync_bots_p
        _start_worker_p()
        _wstat = _worker_status_p()
        # v153: la BD es la fuente de verdad mientras corre el worker. Sin esto,
        # la sesion mostraba la copia vieja y parecia que el BOT "no hacia nada".
        _db_bots = {str(_pb.get("id")): _pb for _pb in _load_bots_p(user["email"])}
        for _bi in range(len(bots)):
            _bid = str(bots[_bi].get("id"))
            if _bid in _db_bots:
                bots[_bi] = _db_bots.pop(_bid)
        for _pb in _db_bots.values():
            bots.append(_pb)
    except Exception:
        _sync_bots = None

    def _persist_bots():
        if _sync_bots is not None:
            try:
                _sync_bots(user["email"], bots)
            except Exception:
                pass

    # v153: botones del menu BOT planos y profesionales (sin neon, sin rebotes,
    # sin degradados brillantes): fondo solido, borde fino, hover sobrio.
    st.markdown(
        """
        <style>
        .st-key-btn_bot_new button, .st-key-btn_bot_otc button,
        .st-key-btn_bot_quick button, .st-key-bot_go_cfg button,
        .st-key-nb_create button, .st-key-nb_cancel button {
            background: #111827 !important;
            border: 1px solid #2B3A52 !important;
            color: #E5E7EB !important;
            border-radius: 8px !important;
            box-shadow: none !important;
            font-weight: 600 !important;
            min-height: 38px !important;
            transition: background 0.15s ease, border-color 0.15s ease !important;
        }
        .st-key-btn_bot_new button:hover, .st-key-btn_bot_otc button:hover,
        .st-key-nb_cancel button:hover {
            background: #1F2937 !important; border-color: #475569 !important; transform: none !important;
        }
        .st-key-btn_bot_new button:hover *, .st-key-btn_bot_otc button:hover *,
        .st-key-nb_cancel button:hover * { color: #FFFFFF !important; }
        .st-key-btn_bot_quick button, .st-key-nb_create button,
        .st-key-bot_go_cfg button {
            background: #0284C7 !important; border: 1px solid #0369A1 !important; color: #FFFFFF !important;
        }
        .st-key-btn_bot_quick button:hover, .st-key-nb_create button:hover,
        .st-key-bot_go_cfg button:hover {
            background: #0369A1 !important; border-color: #0284C7 !important; transform: none !important;
        }
        .st-key-btn_bot_quick button *, .st-key-nb_create button *,
        .st-key-bot_go_cfg button * { color: #FFFFFF !important; }
        .st-key-btn_bot_new button:active, .st-key-btn_bot_quick button:active,
        .st-key-btn_bot_otc button:active, .st-key-nb_create button:active,
        .st-key-nb_cancel button:active { transform: none !important; filter: brightness(0.94) !important; }
        [class*="st-key-bot_flt_"] button, [class*="st-key-stake_chip_"] button {
            background: #111827 !important; border: 1px solid #263244 !important; color: #CBD5E1 !important;
            border-radius: 7px !important; box-shadow: none !important; font-weight: 600 !important;
            transition: background 0.14s ease, border-color 0.14s ease !important;
        }
        [class*="st-key-bot_flt_"] button:hover, [class*="st-key-stake_chip_"] button:hover {
            background: #1F2937 !important; border-color: #475569 !important; transform: none !important;
        }
        [class*="st-key-bot_flt_"] button[kind="primary"] {
            background: #0284C7 !important; border-color: #0369A1 !important; color: #FFFFFF !important;
        }
        [class*="st-key-bot_flt_"] button[kind="primary"] * { color: #FFFFFF !important; }
        [data-testid="stDialog"] [data-testid="stVerticalBlock"] { gap: 0.4rem !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    brokers = st.session_state.get("atlas_brokers", [])
    conn_brokers = [b for b in brokers if b.get("status") == "Conectada"]
    has_conn = len(conn_brokers) > 0
    ops_b = st.session_state.get("atlas_ops_log", [])
    mode_b = st.session_state.get("broker_acct_mode", "DEMO")
    pnl_b = sum(float(o.get("pnl", 0)) for o in ops_b if o.get("cuenta", mode_b) == mode_b)
    wins_b = sum(1 for o in ops_b if float(o.get("pnl", 0)) > 0)
    tot_b = sum(1 for o in ops_b if float(o.get("pnl", 0)) != 0)
    wr_b = (wins_b / tot_b * 100.0) if tot_b > 0 else 0.0

    # Sin broker: solo se detienen los bots Autónomo (necesitan conexión para ejecutar).
    # Los de "Solo señales" siguen analizando con el trabajador en segundo plano.
    _gate_changed = False
    if not has_conn:
        for _bt in bots:
            # v153: DEMO (simulacion) y "Solo senales" SI trabajan sin broker.
            # Solo se frena REAL + autonomo sin conexion, y queda el motivo escrito.
            if _bt.get("estado") == "En marcha" and _bt.get("exec") == "Autónomo" and str(_bt.get("cuenta", "DEMO")).upper() == "REAL":
                _bt["estado"] = "Detenido"
                _bt["last_detail"] = "REAL sin broker conectado en esta sesion: en espera segura. Conecta el broker para ejecutar."
                _gate_changed = True
    if _gate_changed:
        _persist_bots()

    # Top Header (exact video layout)
    h1, h2, h3, h4, h5 = st.columns([0.50, 0.15, 0.16, 0.17, 0.02])
    with h1:
        st.markdown(
            f'<div style="padding:2px 0 8px 0;">'
            f'<div style="font-size:1.42rem;font-weight:700;color:#F8FAFC;letter-spacing:-0.03em;">Mis BOTs</div>'
            f'<div style="font-size:0.78rem;color:#94A3B8;font-variant-numeric:tabular-nums;">{sum(1 for b in bots if b.get("estado")=="En marcha")} en marcha de {len(bots) if bots else 2} permitidos</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
    with h2:
        if st.button("Estrategias", key="btn_bot_otc", use_container_width=True):
            st.session_state["market_tab"] = "OTC"
            st.session_state["active_view"] = "dashboard"
            st.rerun()
    with h3:
        if st.button("+ Nuevo BOT", key="btn_bot_new", use_container_width=True):
            # v153: abre ventana (st.dialog) en vez del panel pegado a la pagina
            st.session_state["bot_dialog_open"] = True
            st.session_state["bot_dialog_mode"] = "new"
            st.rerun()
    with h4:
        if st.button("BOT rápido", key="btn_bot_quick", use_container_width=True, type="primary"):
            st.session_state["bot_dialog_open"] = True
            st.session_state["bot_dialog_mode"] = "quick"
            st.rerun()
    with h5:
        with st.popover("⋮", use_container_width=True):
            if st.button("Detener todos", key="bots_stop_all", use_container_width=True):
                for _bt in bots:
                    if _bt.get("estado") == "En marcha":
                        _bt["estado"] = "Pausado"
                _persist_bots()
                st.rerun()
            if st.button("Actualizar datos del trabajador", key="bots_refresh", use_container_width=True):
                st.rerun()
            if st.button("Activar todos", key="bots_start_all", use_container_width=True):
                for _bt in bots:
                    if _bt.get("estado") == "En marcha":
                        continue
                    if _bt.get("exec") == "Autónomo" and not has_conn and str(_bt.get("cuenta", "DEMO")).upper() == "REAL":
                        continue
                    _bt["estado"] = "En marcha"
                    _bt["last_candle_ts"] = ""
                    _bt["last_check_ts"] = 0
                _persist_bots()
                st.rerun()

    # Mandatory Broker Connection Gate Banner
    if not has_conn:
        gb1, gb2 = st.columns([0.76, 0.24])
        with gb1:
            st.warning("Cuenta de broker no conectada. Vincula **IQ Option**, **ExNova** o **Quotex** en Configuración antes de activar un BOT.")
        with gb2:
            if st.button("Conectar broker", key="bot_go_cfg", use_container_width=True, type="primary"):
                st.session_state["active_view"] = "settings"
                st.rerun()

    # Estado del trabajador en segundo plano (v136)
    _n_run = sum(1 for b in bots if b.get("estado") == "En marcha")
    _wage = _wstat.get("heartbeat_age_s") if isinstance(_wstat, dict) else None
    _wlabel = "activo" if (_wstat.get("running") and _wage is not None and _wage < 90) else "arrancando"
    _n_sig = sum(int(_b.get("signals", 0) or 0) for _b in bots)
    st.caption(f"Trabajador en segundo plano: {_wlabel} · {_n_run} en marcha · {_n_sig} senales historicas. Analiza en cada vela cerrada aunque cierres la pestana (servidor despierto). DEMO = operacion simulada con precio real; REAL solo genera senal hasta conectar el broker en la sesion.")

    # KPI strip estilo BotsStrike: una sola tarjeta dividida en segmentos
    _n_att = sum(1 for b in bots if b.get("estado") == "Atención")
    _n_stop = sum(1 for b in bots if b.get("estado") in ("Detenido", "Pausado"))
    _run_pct = round(_n_run / len(bots) * 100) if bots else 0
    _wr_disp = f"{wr_b:.1f} %" if tot_b > 0 else "—"
    _pnl_col_b = "#4ADE80" if pnl_b >= 0 else "#F87171"
    _bkpi_html = (
        f'<div style="display:flex;flex-wrap:wrap;background:rgba(11,17,29,0.82);backdrop-filter:blur(18px);border:1px solid rgba(148,163,184,0.14);border-radius:14px;overflow:hidden;margin:6px 0 14px 0;box-shadow:0 14px 34px rgba(0,0,0,0.44),inset 0 1px 0 rgba(255,255,255,0.06);font-variant-numeric:tabular-nums;">'
        f'<div style="flex:1;min-width:140px;padding:14px 18px;"><div style="font-size:0.71rem;font-weight:600;color:#94A3B8;display:flex;align-items:center;gap:6px;">Resultado de hoy <span style="font-size:0.60rem;font-weight:700;padding:1px 7px;border-radius:999px;background:rgba(56,189,248,0.14);color:#7DD3FC;border:1px solid rgba(56,189,248,0.28);">{mode_b}</span></div><div style="font-size:1.18rem;font-weight:700;color:{_pnl_col_b};margin-top:3px;letter-spacing:-0.02em;">{pnl_b:+.2f} <span style="font-size:0.72rem;color:#64748B;font-weight:600;">USD</span></div><div style="font-size:0.69rem;color:#64748B;margin-top:2px;">{tot_b} operaciones cerradas</div></div>'
        f'<div style="flex:1;min-width:110px;padding:14px 18px;border-left:1px solid rgba(148,163,184,0.10);"><div style="font-size:0.71rem;font-weight:600;color:#94A3B8;">En marcha</div><div style="font-size:1.18rem;font-weight:700;color:#F8FAFC;margin-top:3px;">{_n_run}</div><div style="height:4px;background:rgba(148,163,184,0.14);border-radius:999px;margin-top:8px;overflow:hidden;"><div style="height:4px;width:{_run_pct}%;background:linear-gradient(90deg,#10B981,#38BDF8);border-radius:999px;"></div></div></div>'
        f'<div style="flex:1;min-width:120px;padding:14px 18px;border-left:1px solid rgba(148,163,184,0.10);"><div style="font-size:0.71rem;font-weight:600;color:#94A3B8;">Necesitan atención</div><div style="font-size:1.18rem;font-weight:700;color:#F8FAFC;margin-top:3px;">{_n_att}</div><div style="font-size:0.69rem;color:#64748B;margin-top:2px;">{"Todo en orden" if _n_att == 0 else "Revisar estado"}</div></div>'
        f'<div style="flex:1;min-width:110px;padding:14px 18px;border-left:1px solid rgba(148,163,184,0.10);"><div style="font-size:0.71rem;font-weight:600;color:#94A3B8;">Detenidos</div><div style="font-size:1.18rem;font-weight:700;color:#F8FAFC;margin-top:3px;">{_n_stop}</div><div style="font-size:0.69rem;color:#64748B;margin-top:2px;">de {len(bots)} BOTs</div></div>'
        f'<div style="flex:1;min-width:130px;padding:14px 18px;border-left:1px solid rgba(148,163,184,0.10);"><div style="font-size:0.71rem;font-weight:600;color:#94A3B8;">Win rate · {mode_b}</div><div style="font-size:1.18rem;font-weight:700;color:#F8FAFC;margin-top:3px;">{_wr_disp}</div><div style="height:4px;background:rgba(148,163,184,0.14);border-radius:999px;margin-top:8px;overflow:hidden;"><div style="height:4px;width:{wr_b:.0f}%;background:linear-gradient(90deg,#38BDF8,#EC4899);border-radius:999px;"></div></div></div>'
        f'</div>'
    )
    st.markdown(_bkpi_html, unsafe_allow_html=True)

    # v153: la creacion es una VENTANA real (st.dialog), no un panel inline.
    # "+ Nuevo BOT" y "BOT rapido" la abren; dentro va el mismo resumen en vivo.
    @st.dialog("Nuevo BOT", width="large")
    def _new_bot_dialog(_mode="new"):
        _pairs_all = [
            "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT",
            "EURUSD-OTC", "GBPUSD-OTC", "USDJPY-OTC", "AUDUSD-OTC", "EURGBP-OTC",
            "EURJPY-OTC", "GBPJPY-OTC", "USDCAD-OTC", "USDCHF-OTC", "AUDCAD-OTC",
            "AUDJPY-OTC", "AUDCHF-OTC", "AUDNZD-OTC", "NZDUSD-OTC", "CADCHF-OTC",
            "CADJPY-OTC", "CHFJPY-OTC", "EURAUD-OTC", "EURCAD-OTC", "EURCHF-OTC",
            "EURNZD-OTC", "GBPAUD-OTC", "GBPCAD-OTC", "GBPCHF-OTC", "GBPNZD-OTC",
            "NZDCAD-OTC", "NZDJPY-OTC", "USDBRL-OTC", "USDINR-OTC", "USDTRY-OTC",
            "USDMXN-OTC", "USDZAR-OTC", "XAUUSD-OTC", "XAGUSD-OTC",
        ]
        _strats = ["Atlas Auto · Ensemble", "Rechazo OHLC v2", "Estallido de rango", "Extremos de fuerza", "Pulso de rango"]
        _brk_choices = [f"{b['alias']} ({b['broker']})" for b in conn_brokers] if has_conn else ["Sin broker conectado"]

        _dc1, _dc2 = st.columns([0.62, 0.38], gap="medium")
        with _dc1:
            st.markdown("**Mercado**")
            b_pair = st.selectbox("Activo", _pairs_all, key="nb_pair")
            b_acct = st.radio("Cuenta", ["DEMO", "REAL"], horizontal=True, index=0 if mode_b == "DEMO" else 1, key="nb_acct")
            b_brk_sel = st.selectbox("Conexion", _brk_choices, key="nb_conn", disabled=not has_conn)
            b_exec = st.selectbox("Tipo de ejecucion", ["Solo señales", "Autónomo"], key="nb_exec")
            _real_auto_sin_broker = (b_acct == "REAL" and b_exec == "Autónomo" and not has_conn)
            if _real_auto_sin_broker:
                st.caption("REAL + Autonomo necesita el broker conectado en Configuracion para ejecutar ordenes reales. Puedes crearlo *Detenido* y activarlo al conectar; mientras tanto no ejecutara nada (por seguridad).")
            elif b_acct == "DEMO":
                st.caption("DEMO: el BOT abrira operaciones **simuladas** con precio real de mercado y las liquidara al vencimiento. Eso es lo que veras moverse en la tabla (ops, P/L, win rate).")
            else:
                st.caption("Solo señales: analiza y registra senales; no ejecuta ordenes en el broker.")

            st.markdown("**Estrategia y tiempo**")
            b_strat = st.selectbox("Estrategia", _strats, key="nb_strat", help="Atlas Auto combina tendencia, MACD, RSI, Bollinger, estocastico, vela y temporalidad superior. El resto pondera un factor principal.")
            _dt1, _dt2 = st.columns(2)
            with _dt1:
                b_tf = st.selectbox("Temporalidad", ["1 min", "2 min", "5 min", "15 min", "1H"], index=2, key="nb_tf")
            with _dt2:
                b_exp = st.selectbox("Vencimiento", ["1 min", "2 min", "5 min", "15 min", "30 min", "1 h"], index=2, key="nb_exp")

            st.markdown("**Importe y limites**")
            _chip_cols = st.columns(5)
            for _ci, _cv in enumerate([1, 5, 10, 25, 50]):
                with _chip_cols[_ci]:
                    if st.button(str(_cv), key=f"stake_chip_{_cv}", use_container_width=True):
                        st.session_state["nb_stake"] = float(_cv)
                        st.rerun()
            _di1, _di2 = st.columns(2)
            with _di1:
                b_stake = st.number_input("Importe por operacion (USD)", min_value=1.0, max_value=10000.0, value=5.0, step=1.0, key="nb_stake")
            with _di2:
                b_maxloss = st.number_input("Perdida maxima diaria (0 = sin limite)", min_value=0.0, max_value=50000.0, value=0.0, step=5.0, key="nb_maxloss")
            b_payout = st.number_input("Pago si aciertas (%) — solo simulacion DEMO", min_value=10.0, max_value=95.0, value=80.0, step=5.0, key="nb_payout",
                                       help="En la simulacion DEMO, si acierta cobras este % del importe; si falla pierdes el importe. Ajustalo al payout real de tu broker para que el ensayo sea fiel.")

            if _mode == "new":
                st.markdown("**Martingala (opcional)**")
                _mg1, _mg2, _mg3 = st.columns(3)
                with _mg1:
                    b_mg = st.selectbox("Modo", ["Desactivada", "Tras perder", "Tras ganar"], key="nb_mg")
                with _mg2:
                    b_mg_steps = st.number_input("Pasos max.", min_value=0, max_value=10, value=2, step=1, key="nb_mg_s", disabled=(b_mg == "Desactivada"))
                with _mg3:
                    b_mg_mult = st.number_input("Multiplicador", min_value=1.2, max_value=4.0, value=2.0, step=0.1, key="nb_mg_m", disabled=(b_mg == "Desactivada"))
                b_name = st.text_input("Nombre del BOT", placeholder="Ej. Rechazo EURUSD 2m", key="nb_name")
            else:
                b_mg, b_mg_steps, b_mg_mult = "Desactivada", 0, 1.0
                b_name = ""
            b_start_now = st.checkbox(
                "Activar al crearlo",
                value=not _real_auto_sin_broker,
                disabled=_real_auto_sin_broker,
                key="nb_start",
                help="v153: en DEMO y en Solo señales el BOT nace En marcha y analiza en la siguiente vela cerrada. Antes quedaba Detenido sin broker aunque fuera DEMO: ese era el fallo.",
            )

        with _dc2:
            st.markdown(
                f"""<div style="background:#0B111D;border:1px solid rgba(148,163,184,0.18);border-radius:12px;padding:14px;">
                  <div style="font-size:0.84rem;font-weight:700;color:#F1F5F9;margin-bottom:10px;">Resumen</div>
                  <div style="font-size:0.80rem;line-height:2.0;color:#E2E8F0;">
                    <div style="display:flex;justify-content:space-between;"><span style="color:#8A9BB0;">Activo</span><span>{b_pair}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#8A9BB0;">Cuenta</span><span>{b_acct}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#8A9BB0;">Conexion</span><span>{b_brk_sel}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#8A9BB0;">Ejecucion</span><span>{b_exec}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#8A9BB0;">Estrategia</span><span>{b_strat}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#8A9BB0;">Temporalidad</span><span>{b_tf}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#8A9BB0;">Vencimiento</span><span>{b_exp}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#8A9BB0;">Importe</span><span>${b_stake:,.2f}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#8A9BB0;">Pago DEMO</span><span>{b_payout:.0f} %</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#8A9BB0;">Perdida max.</span><span>{'Sin limite' if b_maxloss==0 else f'${b_maxloss:,.2f}'}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#8A9BB0;">Martingala</span><span>{b_mg if b_mg=='Desactivada' else f'{b_mg_steps}x{b_mg_mult}'}</span></div>
                    <div style="font-size:0.72rem;color:#8A9BB0;margin-top:8px;">{"Arranca En marcha: analiza en la siguiente vela cerrada." if b_start_now else "Nace Detenido: lo activas con el interruptor cuando quieras."}</div>
                  </div>
                </div>""",
                unsafe_allow_html=True,
            )
            st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
            _bcx1, _bcx2 = st.columns(2)
            with _bcx1:
                if st.button("Cancelar", use_container_width=True, key="nb_cancel"):
                    st.session_state["bot_dialog_open"] = False
                    st.rerun()
            with _bcx2:
                if st.button("Crear BOT", type="primary", use_container_width=True, key="nb_create"):
                    _new_id = f"bot_{int(_time_mod.time()*1000)}_{b_pair}_{random.randint(100,999)}"
                    bots.append({
                        "id": _new_id,
                        "nombre": ((b_name or "").strip() or f"{b_strat} · {b_pair}"),
                        "par": b_pair,
                        "estrategia": b_strat,
                        "tf": b_tf,
                        "vencimiento": b_exp,
                        "cuenta": b_acct,
                        "stake": float(b_stake),
                        "next_stake": float(b_stake),
                        "payout_pct": float(b_payout),
                        "maxloss": float(b_maxloss),
                        "exec": b_exec,
                        "mg": b_mg,
                        "mg_steps": int(b_mg_steps),
                        "mg_mult": float(b_mg_mult),
                        "mg_level": 0,
                        "estado": ("En marcha" if b_start_now else "Detenido"),
                        "broker": b_brk_sel,
                        "ops": 0,
                        "wr": None,
                        "pnl": 0.0,
                        "pnl_day": 0.0,
                        "pnl_day_stamp": _time_mod.strftime("%Y-%m-%d"),
                        "signals": 0,
                        "signals_day": 0,
                        "pending": None,
                        "closes": [],
                        "last_signal": "—",
                        "last_detail": ("Creado En marcha (v153): esperando la siguiente vela cerrada para analizar." if b_start_now else "Creado Detenido."),
                        "last_score": 0,
                        "last_candle_ts": "",
                        "last_check_ts": 0,
                    })
                    _persist_bots()
                    st.session_state["bot_dialog_open"] = False
                    st.session_state["bot_modal"] = None
                    st.rerun()

    if st.session_state.get("bot_dialog_open"):
        _new_bot_dialog(st.session_state.get("bot_dialog_mode", "new"))

    # Filter bar estilo BotsStrike: botones con conteo + buscador
    b_flt = st.session_state.setdefault("bot_flt_sel", "Todos")
    _fc1, _fc2, _fc3, _fc4, _fc5 = st.columns([0.15, 0.15, 0.15, 0.15, 0.40])
    _flt_defs = [("Todos", len(bots)), ("En marcha", _n_run), ("Atención", _n_att), ("Detenidos", _n_stop)]
    for _fi, (_flbl, _fn) in enumerate(_flt_defs):
        _fcol = [_fc1, _fc2, _fc3, _fc4][_fi]
        with _fcol:
            if st.button(f"{_flbl} · {_fn}", key=f"bot_flt_{_fi}", use_container_width=True, type="primary" if b_flt == _flbl else "secondary"):
                st.session_state["bot_flt_sel"] = _flbl
                st.rerun()
    with _fc5:
        b_q = st.text_input("Buscar BOT", placeholder="Buscar BOT", label_visibility="collapsed", key="bot_q").strip().lower()

    shown = []
    for idx_b, bt in enumerate(bots):
        if b_flt == "En marcha" and bt.get("estado") != "En marcha":
            continue
        if b_flt == "Atención" and bt.get("estado") != "Atención":
            continue
        if b_flt == "Detenidos" and bt.get("estado") not in ("Detenido", "Pausado"):
            continue
        if b_q and b_q not in bt.get("nombre", "").lower() and b_q not in bt.get("par", "").lower():
            continue
        shown.append((idx_b, bt))

    if not shown:
        st.markdown(
            '<div style="background:#0B0D0A;border:1px solid rgba(255,255,255,0.06);border-radius:12px;padding:24px;text-align:center;color:#7E8A75;font-size:0.86rem;">'
            'No hay BOTs todavía. Pulsa <b>Nuevo BOT</b> para configurar el primero.'
            '</div>',
            unsafe_allow_html=True,
        )
    else:
        # Compact video-style table header
        st.markdown(
            '<div style="display:grid;grid-template-columns:1.9fr 1.1fr 1.05fr 1.15fr 0.85fr 0.8fr 0.65fr;padding:6px 14px;font-size:0.72rem;font-weight:600;color:#737E6B;text-transform:uppercase;letter-spacing:0.04em;">'
            '<div>BOT</div><div>Estrategia</div><div>Estado</div><div>Últimos cierres</div><div>Hoy</div><div>Win rate</div><div>Encendido</div></div>',
            unsafe_allow_html=True,
        )
        for idx_b, bt in shown:
            st_col = "#B8FF3C" if bt["estado"] == "En marcha" else ("#FBBF24" if bt["estado"] == "Atención" else "#8B9584")
            _closes = bt.get("closes") or []
            _cum_b = []
            _acc_b = 0.0
            for _cv in _closes:
                _acc_b += float(_cv)
                _cum_b.append(_acc_b)
            _closes_plot = _cum_b
            if len(_closes_plot) >= 2:
                _mn, _mx = min(_closes_plot), max(_closes_plot)
                _rng = (_mx - _mn) or 1.0
                _pts = " ".join(f"{i * 100 / (len(_closes_plot) - 1):.0f},{26 - (v - _mn) / _rng * 22:.0f}" for i, v in enumerate(_closes_plot))
                _spark_col = "#4ADE80" if _closes_plot[-1] >= _closes_plot[0] else "#F87171"
                _spark = f'<svg width="110" height="28" viewBox="0 0 100 28" preserveAspectRatio="none"><polyline points="{_pts}" fill="none" stroke="{_spark_col}" stroke-width="2"/></svg>'
            else:
                _spark = '<span style="color:#5E6B7E;">—</span>'
            _ini_b = "".join(w[0].upper() for w in (bt.get("nombre") or "B").split()[:1]) or "B"
            _wr_v = float(bt.get('wr') or 0) if bt.get('wr') is not None else 0.0
            _pnl_day_v = float(bt.get('pnl_day', 0) or 0) if str(bt.get('pnl_day_stamp', '')) == _time_mod.strftime('%Y-%m-%d') else 0.0
            _last_sig = bt.get("last_signal") or "—"
            _last_det = (bt.get("last_detail") or "").replace("<", "&lt;")
            if len(_last_det) > 110:
                _last_det = _last_det[:110] + "…"
            _pend = bt.get("pending")
            _pend_txt = ""
            if _pend:
                _vence = _time_mod.strftime("%H:%M", _time_mod.localtime(float(_pend.get("expiry_ts", 0) or 0)))
                _pend_txt = f'<br/><span style="font-size:0.66rem;font-weight:700;color:#7DD3FC;">SIMULACION DEMO ABIERTA · vence {_vence}</span>'
            _score_txt = f" · Score {float(bt.get('last_score', 0) or 0):.0f}/100" if bt.get("last_score") else ""
            rc1, rc2, rc3 = st.columns([0.80, 0.11, 0.09])
            with rc1:
                st.markdown(
                    f"""<div style="display:grid;grid-template-columns:1.9fr 1.1fr 1.05fr 1.15fr 0.85fr 0.8fr 0.65fr;align-items:center;background:#0B0D0A;border:1px solid rgba(255,255,255,0.065);border-radius:10px;padding:10px 14px;font-size:0.82rem;">
                      <div style="display:flex;gap:9px;align-items:center;"><span style="width:30px;height:30px;border-radius:50%;background:#2A2118;color:#FBBF24;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:0.78rem;flex-shrink:0;">{_ini_b}</span><span><b style="color:#F3F6EF;">{bt['nombre']}</b><br/><span style="font-size:0.72rem;color:#737E6B;">{bt['par']} · {bt['broker']} <span style="font-size:0.62rem;font-weight:700;padding:1px 6px;border-radius:5px;background:rgba(56,189,248,0.14);color:#7DD3FC;">{bt['cuenta']}</span><span style="color:#5B6B82;"> · {int(bt.get('signals', 0) or 0)} señales</span></span></span></div>
                      <div style="color:#DCE4D5;">{bt['estrategia']}<br/><span style="font-size:0.72rem;color:#737E6B;">{bt['tf']} · {bt.get('exec','')}</span></div>
                      <div><span style="font-weight:600;color:{st_col};">● {bt['estado']}</span><br/><span style="font-size:0.7rem;color:#737E6B;">{_last_sig}{_score_txt}</span>{_pend_txt}<br/><span style="font-size:0.64rem;color:#5B6B82;line-height:1.35;display:block;max-width:260px;">{_last_det}</span></div>
                      <div>{_spark}</div>
                      <div><span style="color:{'#4ADE80' if _pnl_day_v >= 0 else '#F87171'};font-weight:700;">{_pnl_day_v:+.2f} USD</span><br/><span style="font-size:0.7rem;color:#737E6B;">hoy · {bt['ops']} ops totales</span></div>
                      <div><span style="color:#DCE4D5;font-weight:600;">{f"{bt['wr']:.1f} %" if bt.get('wr') is not None else "—"}</span><div style="height:4px;background:#22314A;border-radius:2px;margin-top:5px;width:64px;"><div style="height:4px;width:{_wr_v:.0f}%;background:#5EA0FF;border-radius:2px;"></div></div></div>
                      <div></div>
                    </div>""",
                    unsafe_allow_html=True,
                )
            with rc2:
                st.markdown('<div style="font-size:0.66rem;color:#737E6B;text-align:center;">Encendido</div>', unsafe_allow_html=True)
                _enc = bt["estado"] == "En marcha"
                # v153: sin broker solo se bloquea REAL + Autonomo (sin conexion
                # no puede ejecutar). DEMO/Solo senales encienden igual.
                _tg_disabled = (not has_conn and not _enc and bt.get("exec") == "Autónomo" and str(bt.get("cuenta", "DEMO")).upper() == "REAL")
                _tg = st.toggle("Encendido", value=_enc, key=f"bt_tg_{idx_b}", disabled=_tg_disabled, label_visibility="collapsed")
                if _tg != _enc:
                    if _tg:
                        bots[idx_b]["estado"] = "En marcha"
                        # analisis inmediato en la siguiente vela cerrada (sin esperar al ciclo largo)
                        bots[idx_b]["last_candle_ts"] = ""
                        bots[idx_b]["last_check_ts"] = 0
                        bots[idx_b]["last_detail"] = "Recien activado (v153): analizando la siguiente vela cerrada…"
                    else:
                        bots[idx_b]["estado"] = "Pausado"
                    _persist_bots()
                    st.rerun()
            with rc3:
                with st.popover("⋮", use_container_width=True):
                    if st.button("Duplicar", key=f"bt_dup_{idx_b}", use_container_width=True):
                        _cp = dict(bt)
                        _cp["nombre"] = bt["nombre"] + " (copia)"
                        _cp["estado"] = "Detenido"
                        _cp["ops"] = 0
                        _cp["wr"] = None
                        _cp["pnl"] = 0.0
                        _cp["last_signal"] = "—"
                        _cp["last_detail"] = "Copia creada Detenida."
                        _cp["pending"] = None
                        _cp["signals"] = 0
                        _cp["signals_day"] = 0
                        _cp["pnl_day"] = 0.0
                        _cp["mg_level"] = 0
                        _cp["next_stake"] = float(_cp.get("stake", 5) or 5)
                        _cp["last_candle_ts"] = ""
                        _cp["closes"] = []
                        _cp["id"] = f"{bt['id']}_copy{idx_b}"
                        bots.append(_cp)
                        _persist_bots()
                        st.rerun()
                    if st.button("Eliminar", key=f"bt_del_{idx_b}", use_container_width=True):
                        bots.pop(idx_b)
                        _persist_bots()
                        st.rerun()
    st.stop()


# --- VISTA: WALLET (v155 · estilo Finexis Wealth Portal) ---
if st.session_state["active_view"] == "wallet":
    import html as _html_w
    _mode_w = st.session_state.get("broker_acct_mode", "DEMO")
    _ops_w = st.session_state.get("atlas_ops_log", [])
    _brk_w = st.session_state.get("atlas_brokers", [])
    try:
        from core.bot_worker import load_bots as _lb_w
        _bots_w = _lb_w(user.get("email", ""))
    except Exception:
        _bots_w = st.session_state.get("atlas_bots", [])

    _ops_mode = [o for o in _ops_w if str(o.get("cuenta", "DEMO")).upper() == _mode_w]
    _bots_mode = [b for b in _bots_w if str(b.get("cuenta", "DEMO")).upper() == _mode_w]
    _pnl_ops = sum(float(o.get("pnl", 0)) for o in _ops_mode)
    _pnl_bots = sum(float(b.get("pnl", 0)) for b in _bots_mode)
    _pnl_w = _pnl_ops + _pnl_bots
    _base_cap = float(st.session_state.get("wallet_base_capital", 10000.0 if _mode_w == "DEMO" else 0.0))
    _total_bal = max(0.0, _base_cap + _pnl_w) if _mode_w == "DEMO" else _pnl_w
    _pct_chg = (_pnl_w / _base_cap * 100.0) if (_base_cap > 0 and _mode_w == "DEMO") else 0.0
    _in_bots = sum(float(b.get("stake", 0) or 0) for b in _bots_mode if b.get("estado") == "En marcha")
    _in_spot = sum(abs(float(o.get("monto", 0) or 0)) for o in _ops_mode if "spot" in str(o.get("mercado", "")).lower())
    _in_fut = sum(abs(float(o.get("monto", 0) or 0)) for o in _ops_mode if "fut" in str(o.get("mercado", "")).lower())
    _in_otc = sum(abs(float(o.get("monto", 0) or 0)) for o in _ops_mode if "otc" in str(o.get("mercado", "")).lower())
    _avail = max(0.0, _total_bal - _in_bots)
    _conn_w = [b for b in _brk_w if b.get("status") == "Conectada"]
    _range_w = st.session_state.get("wal_range_sel", "1M")

    # Stacked dot-matrix bar chart (pure HTML/CSS, reflects real cumulative equity progression)
    _series_vals = []
    _acc_w = _base_cap if _mode_w == "DEMO" else 0.0
    for _o in _ops_mode[-26:]:
        _acc_w += float(_o.get("pnl", 0))
        _series_vals.append(_acc_w)
    for _b in _bots_mode:
        for _cv in (_b.get("closes") or [])[-12:]:
            _acc_w += float(_cv)
            _series_vals.append(_acc_w)
    if len(_series_vals) < 12:
        _series_vals = [_total_bal] * 24
    else:
        _series_vals = _series_vals[-24:]
    _smin, _smax = min(_series_vals), max(_series_vals)
    _sspan = (_smax - _smin) if (_smax - _smin) > 0 else 1.0
    _dot_cols_html = ""
    for _i_d, _v_d in enumerate(_series_vals):
        _rows_n = 4 if (_smax == _smin) else max(2, min(11, round(2 + ((_v_d - _smin) / _sspan) * 9)))
        _cells = ""
        for _r_d in range(_rows_n):
            _alpha = 0.25 + (_r_d / max(1, _rows_n)) * 0.65
            _bg_dot = f"rgba(232, 121, 169, {_alpha:.2f})" if _i_d >= len(_series_vals) - 4 else f"rgba(196, 181, 209, {_alpha * 0.72:.2f})"
            _cells += f'<span style="display:block;width:100%;height:7px;border-radius:2px;background:{_bg_dot};"></span>'
        _dot_cols_html += f'<div style="flex:1;display:flex;flex-direction:column-reverse;gap:3px;">{_cells}</div>'

    # Live prices for Ideas de inversión (real Binance 24h feed, cached)
    @st.cache_data(ttl=30, show_spinner=False)
    def _wal_live_ideas():
        out = []
        meta = [
            ("BTCUSDT", "BTC", "Bitcoin", "Cripto · Spot / Futuros", "#F59E0B", "₿"),
            ("ETHUSDT", "ETH", "Ethereum", "Cripto · Smart Contracts", "#6366F1", "Ξ"),
            ("SOLUSDT", "SOL", "Solana", "Cripto · Alta velocidad", "#14B8A6", "S"),
            ("BNBUSDT", "BNB", "BNB Chain", "Cripto · Exchange", "#EAB308", "B"),
        ]
        try:
            r = requests.get(
                "https://data-api.binance.vision/api/v3/ticker/24hr",
                params={"symbols": '["BTCUSDT","ETHUSDT","SOLUSDT","BNBUSDT"]'},
                timeout=4,
            )
            data = {d["symbol"]: d for d in r.json()} if r.status_code == 200 else {}
        except Exception:
            data = {}
        for sym, short, name, sub, col, ico in meta:
            d = data.get(sym, {})
            out.append({
                "sym": short, "name": name, "sub": sub, "col": col, "ico": ico,
                "price": float(d.get("lastPrice", 0) or 0),
                "chg": float(d.get("priceChangePercent", 0) or 0),
            })
        return out

    _ideas = _wal_live_ideas()
    _ideas_html = ""
    for _it in _ideas:
        _bull = _it["chg"] >= 0
        _px_txt = f'${_it["price"]:,.2f}' if _it["price"] > 0 else "—"
        _cg_txt = f'{"+" if _bull else ""}{_it["chg"]:.2f}%'
        _cg_col = "#4ADE80" if _bull else "#F87171"
        _ideas_html += (
            f'<div class="fx-idea">'
            f'<div style="display:flex;align-items:center;gap:12px;">'
            f'<span style="width:32px;height:32px;border-radius:9px;background:{_it["col"]};display:flex;align-items:center;justify-content:center;font-weight:800;font-size:0.85rem;color:#FFF;">{_it["ico"]}</span>'
            f'<div><div style="font-size:0.88rem;font-weight:600;color:#F8FAFC;">{_it["name"]} <span style="color:#64748B;font-weight:500;">{_it["sym"]}</span></div>'
            f'<div style="font-size:0.72rem;color:#7C828E;">{_it["sub"]}</div></div></div>'
            f'<div style="text-align:right;font-variant-numeric:tabular-nums;">'
            f'<div style="font-size:0.90rem;font-weight:600;color:#F8FAFC;">{_px_txt}</div>'
            f'<div style="font-size:0.72rem;font-weight:600;color:{_cg_col};">{_cg_txt}</div></div></div>'
        )

    st.markdown(
        """
        <style>
        .fx-shell {
            background: #0B0D12; border: 1px solid #1C2029;
            border-radius: 16px; padding: 20px 22px; color: #F8FAFC;
        }
        .fx-hero {
            background: radial-gradient(ellipse 68% 72% at 32% 0%, rgba(190, 82, 134, 0.24) 0%, transparent 65%), #11131A;
            border: 1px solid #262936; border-radius: 14px; padding: 20px 22px;
        }
        .fx-card {
            background: #11131A; border: 1px solid #202430;
            border-radius: 14px; padding: 18px 20px;
        }
        .fx-brk-row {
            display: flex; align-items: center; justify-content: space-between;
            padding: 11px 0; border-bottom: 1px solid #1B1E28; font-variant-numeric: tabular-nums;
        }
        .fx-brk-row:last-child { border-bottom: none; padding-bottom: 2px; }
        .fx-idea {
            display: flex; align-items: center; justify-content: space-between;
            padding: 11px 12px; border-radius: 10px; border: 1px solid #1C202B;
            background: #0D0F15; margin-bottom: 8px;
        }
        .fx-idea:last-child { margin-bottom: 0; }
        .fx-calc-box {
            background: #0D0F15; border: 1px solid #222633;
            border-radius: 12px; padding: 14px 16px; text-align: center;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # Header row
    _wh1, _wh2, _wh3, _wh4 = st.columns([0.50, 0.14, 0.14, 0.22], vertical_alignment="center")
    with _wh1:
        st.markdown(
            f'<div style="display:flex;align-items:baseline;gap:10px;">'
            f'<span style="font-size:1.25rem;font-weight:700;color:#F8FAFC;letter-spacing:-0.02em;">Wallet</span>'
            f'<span style="font-size:0.76rem;color:#7C828E;">{_mode_w} · {len(_conn_w)} bróker(es) conectado(s)</span></div>',
            unsafe_allow_html=True,
        )
    with _wh2:
        if st.button("DEMO", key="wal_mode_demo", use_container_width=True, type="primary" if _mode_w == "DEMO" else "secondary"):
            st.session_state["broker_acct_mode"] = "DEMO"; st.rerun()
    with _wh3:
        if st.button("REAL", key="wal_mode_real", use_container_width=True, type="primary" if _mode_w == "REAL" else "secondary"):
            st.session_state["broker_acct_mode"] = "REAL"; st.rerun()
    with _wh4:
        if st.button("+ Conectar bróker", key="wal_add_conn", type="primary", use_container_width=True):
            st.session_state["active_view"] = "settings"; st.session_state["cfg_active_tab"] = "Brokers"; st.rerun()

    st.markdown('<div class="fx-shell">', unsafe_allow_html=True)

    # ROW 1: Portfolio Dot-Matrix Card (65%) | Asset Breakdown (35%)
    _wr1_l, _wr1_r = st.columns([0.65, 0.35], gap="medium")
    with _wr1_l:
        _sub_lbl = "Portafolio DEMO (base simulada + P/L real)" if _mode_w == "DEMO" else "P/L acumulado REAL registrado"
        _chg_color = "#4ADE80" if _pnl_w >= 0 else "#F87171"
        _chg_badge = f"{_pct_chg:+.2f}%" if _mode_w == "DEMO" else f"{len(_ops_mode)} ops"
        st.markdown(
            f"""<div class="fx-hero">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:10px;">
                <div>
                  <div style="font-size:0.78rem;color:#9CA3AF;">{_sub_lbl}</div>
                  <div style="display:flex;align-items:baseline;gap:10px;margin-top:4px;font-variant-numeric:tabular-nums;">
                    <span style="font-size:2.15rem;font-weight:700;letter-spacing:-0.03em;color:#FFFFFF;">${_total_bal:,.2f}</span>
                    <span style="font-size:0.74rem;font-weight:600;color:{_chg_color};background:rgba(255,255,255,0.06);border:1px solid rgba(255,255,255,0.10);padding:2px 8px;border-radius:6px;">{_chg_badge}</span>
                  </div>
                </div>
                <div style="font-size:0.72rem;color:#9CA3AF;border:1px solid #2A2E3D;border-radius:6px;padding:3px 9px;">{_range_w}</div>
              </div>
              <div style="display:flex;align-items:flex-end;gap:5px;height:126px;margin-top:22px;padding-bottom:2px;">
                {_dot_cols_html}
              </div>
            </div>""",
            unsafe_allow_html=True,
        )
        _rc = st.columns(6)
        for _ri, _rv in enumerate(["1D", "7D", "1M", "3M", "1Y", "ALL"]):
            with _rc[_ri]:
                if st.button(_rv, key=f"fx_rng_{_rv}", use_container_width=True, type="primary" if _range_w == _rv else "secondary"):
                    st.session_state["wal_range_sel"] = _rv; st.rerun()

    with _wr1_r:
        _brk_items = [
            ("Disponible", _avail, "#E5E7EB"),
            ("En BOTs", _in_bots, "#38BDF8"),
            ("Spot", _in_spot, "#22C55E"),
            ("Futuros", _in_fut, "#F59E0B"),
            ("OTC", _in_otc, "#E879A9"),
        ]
        _brk_rows_html = "".join(
            f'<div class="fx-brk-row">'
            f'<span style="display:flex;align-items:center;gap:9px;font-size:0.84rem;color:#CBD5E1;">'
            f'<span style="width:8px;height:8px;border-radius:2px;background:{col};"></span>{lbl}</span>'
            f'<span style="font-size:0.88rem;font-weight:600;color:#F8FAFC;">${val:,.2f}</span></div>'
            for lbl, val, col in _brk_items
        )
        st.markdown(
            f'<div class="fx-card" style="height:100%;">'
            f'<div style="font-size:0.86rem;font-weight:600;color:#F8FAFC;margin-bottom:8px;">Distribución ({_mode_w})</div>'
            f'{_brk_rows_html}</div>',
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:14px;'></div>", unsafe_allow_html=True)

    # ROW 2: Investment Ideas (65%) | Quick Actions + Position Calculator (35%)
    _wr2_l, _wr2_r = st.columns([0.65, 0.35], gap="medium")
    with _wr2_l:
        _ih1, _ih2 = st.columns([0.74, 0.26], vertical_alignment="center")
        with _ih1:
            st.markdown('<div style="font-size:0.96rem;font-weight:600;color:#F8FAFC;">Mercados en seguimiento</div>', unsafe_allow_html=True)
        with _ih2:
            if st.button("Ver gráfico →", key="fx_go_home", use_container_width=True):
                st.session_state["active_view"] = "home_ui"; st.rerun()
        st.markdown(_ideas_html, unsafe_allow_html=True)

    with _wr2_r:
        st.markdown('<div style="font-size:0.96rem;font-weight:600;color:#F8FAFC;margin-bottom:8px;">Acciones rápidas</div>', unsafe_allow_html=True)
        _qa1, _qa2 = st.columns(2, gap="small")
        with _qa1:
            if st.button("Mis BOTs", key="fx_qa_bots", use_container_width=True):
                st.session_state["active_view"] = "bots"; st.rerun()
            if st.button("Watchlist", key="fx_qa_watch", use_container_width=True):
                st.session_state["active_view"] = "home_ui"; st.rerun()
        with _qa2:
            if st.button("Rendimiento", key="fx_qa_perf", use_container_width=True):
                st.session_state["active_view"] = "performance"; st.rerun()
            if st.button("Perfil", key="fx_qa_prof", use_container_width=True):
                st.session_state["active_view"] = "profile"; st.rerun()

        _amt_w = float(st.session_state.get("pref_trade_amount", 10.0))
        _est_win = _amt_w * 0.80
        st.markdown(
            f'<div class="fx-calc-box" style="margin-top:10px;">'
            f'<div style="font-size:0.70rem;color:#7C828E;text-transform:uppercase;letter-spacing:0.06em;">Importe rápido por operación</div>'
            f'<div style="font-size:1.75rem;font-weight:700;color:#FFFFFF;font-variant-numeric:tabular-nums;margin:4px 0;">${_amt_w:,.2f}</div>'
            f'<div style="font-size:0.72rem;color:#4ADE80;">Pago est. (80%): +${_est_win:,.2f}</div></div>',
            unsafe_allow_html=True,
        )
        _sc1, _sc2, _sc3, _sc4 = st.columns(4, gap="small")
        for _col_s, _sv in zip((_sc1, _sc2, _sc3, _sc4), (5.0, 10.0, 25.0, 50.0)):
            with _col_s:
                if st.button(f"${int(_sv)}", key=f"fx_amt_{int(_sv)}", use_container_width=True, type="primary" if _amt_w == _sv else "secondary"):
                    st.session_state["pref_trade_amount"] = _sv; st.rerun()

    st.markdown('</div>', unsafe_allow_html=True)

    with st.expander("Movimientos y Cuentas conectadas", expanded=False):
        _t_m, _t_c = st.tabs(["Movimientos", "Cuentas"])
        with _t_m:
            if not _ops_w and not _bots_mode:
                st.info("Todavía no hay movimientos registrados. Guarda operaciones desde **Rendimiento** o activa un **BOT en DEMO**.")
            else:
                for o in list(reversed(_ops_w))[-15:]:
                    _pv = float(o.get("pnl", 0))
                    st.markdown(f"**{o.get('activo','—')}** · {o.get('cuenta','—')} · `{_pv:+.2f} USD` ({o.get('fecha','—')})")
                for _bt in _bots_mode:
                    if _bt.get("ops"):
                        st.markdown(f"**BOT {_html_w.escape(str(_bt.get('par','')))}** ({_bt.get('cuenta','DEMO')}) · `{float(_bt.get('pnl',0)):+.2f} USD` · {int(_bt.get('ops',0))} ops")
        with _t_c:
            if not _brk_w:
                st.info("No hay cuentas de broker vinculadas todavía.")
            else:
                for br in _brk_w:
                    st.markdown(f"**{br['alias']}** ({br['broker']}) — `{br.get('status','—')}` · {br.get('mode','DEMO')}")
    st.stop()


# --- VISTA DE RENDIMIENTO Y OPERACIONES (v119) ---# --- VISTA DE RENDIMIENTO Y OPERACIONES (v119) ---
if st.session_state["active_view"] == "performance":
    st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
    st.subheader("Rendimiento y Registro de Operaciones")

    ops_log = st.session_state.setdefault("atlas_ops_log", [])
    pref_mode = st.session_state.get("broker_acct_mode", "DEMO")
    c_f1, c_f2, c_f3 = st.columns([0.4, 0.35, 0.25])
    with c_f1:
        flt_mode = st.selectbox("Cuenta", ["TODAS", "DEMO", "REAL"], index=0, key="perf_flt_mode")
    with c_f2:
        flt_dir = st.selectbox("Dirección", ["TODAS", "CALL", "PUT"], index=0, key="perf_flt_dir")
    with c_f3:
        if ops_log:
            _df_exp = pd.DataFrame(ops_log)
            st.download_button(
                "Exportar CSV",
                data=_df_exp.to_csv(index=False).encode("utf-8"),
                file_name="atlas_operaciones.csv",
                mime="text/csv",
                use_container_width=True,
            )

    filtered_ops = [
        o for o in ops_log
        if (flt_mode == "TODAS" or o.get("cuenta") == flt_mode)
        and (flt_dir == "TODAS" or o.get("dir") == flt_dir)
    ]
    n_tot = len(filtered_ops)
    n_win = sum(1 for o in filtered_ops if float(o.get("pnl", 0)) > 0)
    n_loss = sum(1 for o in filtered_ops if float(o.get("pnl", 0)) < 0)
    net_pnl = sum(float(o.get("pnl", 0)) for o in filtered_ops)
    gross_w = sum(float(o.get("pnl", 0)) for o in filtered_ops if float(o.get("pnl", 0)) > 0)
    gross_l = abs(sum(float(o.get("pnl", 0)) for o in filtered_ops if float(o.get("pnl", 0)) < 0))
    wr_pct = (n_win / (n_win + n_loss) * 100.0) if (n_win + n_loss) > 0 else 0.0
    pf_val = (gross_w / gross_l) if gross_l > 0 else (gross_w if gross_w > 0 else 0.0)

    import json as _json_pf
    _gauge_pct = round(wr_pct, 1) if (n_win + n_loss) > 0 else 0.0
    _pnl_col = "#38BDF8" if net_pnl >= 0 else "#F87171"
    _bots_pf = st.session_state.get("atlas_bots", [])
    _brk_pf = st.session_state.get("atlas_brokers", [])
    _brk_conn_n = sum(1 for b in _brk_pf if b.get("status") == "Conectada")

    # Build real per-asset distribution from filtered_ops
    _by_asset = {}
    for _o in filtered_ops:
        _k = str(_o.get("activo") or _o.get("par") or "OTRO")
        _by_asset[_k] = _by_asset.get(_k, {"n": 0, "pnl": 0.0, "w": 0})
        _by_asset[_k]["n"] += 1
        _pv = float(_o.get("pnl", 0))
        _by_asset[_k]["pnl"] += _pv
        if _pv > 0:
            _by_asset[_k]["w"] += 1

    _asset_rows_html = ""
    _seg_vals = []
    if _by_asset:
        for _ak, _av in sorted(_by_asset.items(), key=lambda x: x[1]["n"], reverse=True)[:4]:
            _awr = (_av["w"] / _av["n"] * 100.0) if _av["n"] else 0.0
            _share = round(_av["n"] / max(1, n_tot) * 100)
            _seg_vals.append(_share)
            _ac = "#38BDF8" if _av["pnl"] >= 0 else "#F87171"
            _asset_rows_html += (
                f'<tr><td><b>{_ak}</b></td><td>{_av["n"]}</td>'
                f'<td style="color:{_ac};">{_av["pnl"]:+.2f}</td><td>{_awr:.0f}%</td></tr>'
            )
    else:
        _asset_rows_html = '<tr><td colspan="4" style="color:#64748B;">Sin operaciones registradas todavía</td></tr>'
        _seg_vals = [100]

    # Real recent PnL bars
    _recent_pnls = [float(o.get("pnl", 0)) for o in filtered_ops[-6:]]
    _bars_json = _json_pf.dumps(_recent_pnls)
    _segs_json = _json_pf.dumps(_seg_vals)

    # Real active bots / brokers rows
    _bot_rows_html = ""
    if _bots_pf:
        for _bt in _bots_pf[:3]:
            _bc = "g" if _bt.get("estado") == "En marcha" else ""
            _bot_rows_html += f'<div class="bot-row"><span>{_bt.get("nombre","BOT")}</span><span class="bpill {_bc}">{_bt.get("estado","Detenido")}</span></div>'
    elif _brk_pf:
        for _br in _brk_pf[:3]:
            _bc = "g" if _br.get("status") == "Conectada" else ""
            _bot_rows_html += f'<div class="bot-row"><span>{_br.get("alias","Broker")} ({_br.get("broker","")})</span><span class="bpill {_bc}">{_br.get("status","—")}</span></div>'
    else:
        _bot_rows_html = '<div class="bot-row"><span style="color:#64748B;">Sin bots ni brokers activos</span><span class="bpill">En espera</span></div>'

    components.html(
        f"""
        <!doctype html><html><head><meta charset="utf-8"/>
        <style>
          *{{box-sizing:border-box;margin:0;padding:0;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;}}
          html,body{{background:transparent;color:#F8FAFC;overflow:hidden;-webkit-font-smoothing:antialiased;}}
          @keyframes pFade{{from{{opacity:0;transform:translateY(14px);}}to{{opacity:1;transform:translateY(0);}}}}
          .r1 .card:nth-child(1){{animation:pFade 0.52s cubic-bezier(0.22,1,0.36,1) 0.04s both;}}
          .r1 .card:nth-child(2){{animation:pFade 0.52s cubic-bezier(0.22,1,0.36,1) 0.10s both;}}
          .r1 .card:nth-child(3){{animation:pFade 0.52s cubic-bezier(0.22,1,0.36,1) 0.16s both;}}
          .r2 .card:nth-child(1){{animation:pFade 0.52s cubic-bezier(0.22,1,0.36,1) 0.22s both;}}
          .r2 .card:nth-child(2){{animation:pFade 0.52s cubic-bezier(0.22,1,0.36,1) 0.28s both;}}
          .card{{transition:transform 0.24s cubic-bezier(0.34,1.28,0.64,1), border-color 0.20s cubic-bezier(0.22,1,0.36,1);}}
          .card:hover{{transform:translateY(-3px);border-color:rgba(244,114,182,0.38);}}
          .top-hdr,.kpi-box,.ov-item b{{font-variant-numeric:tabular-nums;}}
          .wrap{{
            width:100%;min-height:650px;
            border-radius:22px;padding:24px 26px;
            background:
              radial-gradient(ellipse 55% 45% at 10% 8%, rgba(37,99,235,0.34) 0%, transparent 56%),
              radial-gradient(ellipse 50% 45% at 92% 88%, rgba(14,165,233,0.26) 0%, transparent 58%),
              linear-gradient(155deg, #071636 0%, #030A1B 58%, #020612 100%);
            border:1px solid rgba(59,130,246,0.32);
            box-shadow:0 28px 80px rgba(0,0,0,0.85), inset 0 1px 0 rgba(147,197,253,0.14);
            display:flex;flex-direction:column;gap:18px;
            animation:pFade 0.35s ease-out both;
          }}
          .top-hdr{{display:flex;justify-content:space-between;align-items:center;font-size:17px;font-weight:750;color:#F8FAFC;padding-bottom:12px;border-bottom:1px solid rgba(59,130,246,0.18);}}
          .top-brand{{display:flex;align-items:center;gap:10px;}}
          .orb-sm{{position:relative;width:20px;height:20px;border-radius:50%;background:radial-gradient(circle at 32% 30%,#E0F2FE,#38BDF8 45%,#0369A1);box-shadow:0 0 14px rgba(56,189,248,0.75);animation:op 2.4s ease-in-out infinite;}}
          @keyframes op{{0%,100%{{transform:scale(0.94);}}50%{{transform:scale(1.08);}}}}
          .top-hdr span{{font-size:13px;color:#93C5FD;font-weight:600;}}
          .r1{{display:grid;grid-template-columns:1.05fr 1.25fr 0.9fr;gap:16px;}}
          .r2{{display:grid;grid-template-columns:1.4fr 0.9fr;gap:16px;flex:1;}}
          .card{{background:rgba(5,16,38,0.84);border:1px solid rgba(59,130,246,0.22);border-radius:18px;padding:18px 20px;display:flex;flex-direction:column;}}
          .ctitle{{font-size:13.5px;font-weight:700;color:#E2E8F0;display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;}}
          .ov-grid{{display:flex;align-items:center;gap:22px;flex:1;}}
          .ov-list{{flex:1;display:flex;flex-direction:column;gap:11px;font-size:13px;}}
          .ov-item{{display:flex;justify-content:space-between;color:#A5B4CF;}}
          .ov-item b{{color:#F8FAFC;font-size:14px;}}
          .bot-row{{display:flex;justify-content:space-between;align-items:center;padding:11px 0;border-bottom:1px solid rgba(59,130,246,0.14);font-size:13px;color:#E2E8F0;}}
          .bot-row:last-child{{border-bottom:none;}}
          .bpill{{font-size:11px;font-weight:700;padding:4px 10px;border-radius:999px;background:rgba(59,130,246,0.20);color:#93C5FD;border:1px solid rgba(59,130,246,0.38);}}
          .bpill.g{{background:rgba(16,185,129,0.20);color:#6EE7B7;border-color:rgba(16,185,129,0.38);}}
          .alloc-grid{{display:flex;align-items:center;gap:24px;flex:1;}}
          table{{width:100%;border-collapse:collapse;font-size:12.5px;}}
          th{{text-align:left;color:#7D93B8;font-weight:700;padding-bottom:10px;border-bottom:1px solid rgba(59,130,246,0.18);text-transform:uppercase;font-size:11px;letter-spacing:0.06em;}}
          td{{padding:10px 0;border-bottom:1px solid rgba(59,130,246,0.10);color:#E2E8F0;}}
          tr:last-child td{{border-bottom:none;}}
          .kpi-row{{display:flex;flex-direction:column;gap:12px;justify-content:center;flex:1;}}
          .kpi-box{{display:flex;justify-content:space-between;align-items:center;padding:15px 16px;border-radius:14px;background:rgba(15,34,74,0.55);border:1px solid rgba(59,130,246,0.18);font-size:13.5px;}}
          .kpi-box b{{font-size:15.5px;}}
          canvas{{display:block;}}
        </style></head><body>
        <div class="wrap">
          <div class="top-hdr">
            <div class="top-brand"><span class="orb-sm"></span> ATLAS · Rendimiento</div>
            <span>Cuenta {pref_mode} · P/L Neto: <b style="color:{_pnl_col};font-size:15px;">${net_pnl:+.2f}</b></span>
          </div>
          <div class="r1">
            <div class="card" style="min-height:230px;">
              <div class="ctitle"><span>Resumen</span><span style="color:#60A5FA;">{n_tot} Ops</span></div>
              <div class="ov-grid">
                <canvas id="ov_ring" style="width:136px;height:136px;flex-shrink:0;"></canvas>
                <div class="ov-list">
                  <div class="ov-item"><span>● Win rate</span><b>{wr_pct:.1f}%</b></div>
                  <div class="ov-item"><span>● Ganadas</span><b style="color:#38BDF8;">{n_win}</b></div>
                  <div class="ov-item"><span>● Perdidas</span><b style="color:#F87171;">{n_loss}</b></div>
                  <div class="ov-item"><span>● Profit F.</span><b>{pf_val:.2f}</b></div>
                </div>
              </div>
            </div>
            <div class="card" style="min-height:230px;">
              <div class="ctitle"><span>Profit and Loss</span><span style="color:#60A5FA;">Últimas ops · {pref_mode}</span></div>
              <div style="flex:1;display:flex;align-items:center;">
                <canvas id="pnl_bars" style="width:100%;height:155px;"></canvas>
              </div>
            </div>
            <div class="card" style="min-height:230px;">
              <div class="ctitle"><span>Active Bots</span><span style="color:#38BDF8;">{_brk_conn_n} Brokers</span></div>
              <div style="flex:1;display:flex;flex-direction:column;justify-content:center;">{_bot_rows_html}</div>
            </div>
          </div>
          <div class="r2">
            <div class="card" style="min-height:285px;">
              <div class="ctitle"><span>Distribución por Activo</span><span style="color:#60A5FA;">{len(_by_asset)} Activos</span></div>
              <div class="alloc-grid">
                <canvas id="big_ring" style="width:176px;height:176px;flex-shrink:0;"></canvas>
                <div style="flex:1;overflow:hidden;">
                  <table>
                    <thead><tr><th>Activo</th><th>Ops</th><th>P/L</th><th>WR</th></tr></thead>
                    <tbody>{_asset_rows_html}</tbody>
                  </table>
                </div>
              </div>
            </div>
            <div class="card" style="min-height:285px;">
              <div class="ctitle"><span>Métricas Clave</span><span style="color:#60A5FA;">{pref_mode}</span></div>
              <div class="kpi-row">
                <div class="kpi-box"><span style="color:#A5B4CF;">Ganancia bruta</span><b style="color:#38BDF8;">+${gross_w:.2f}</b></div>
                <div class="kpi-box"><span style="color:#A5B4CF;">Pérdida bruta</span><b style="color:#F87171;">-${gross_l:.2f}</b></div>
                <div class="kpi-box"><span style="color:#A5B4CF;">Brokers conectados</span><b>{_brk_conn_n} / {len(_brk_pf)}</b></div>
              </div>
            </div>
          </div>
        </div>
        <script>
          function prep(id){{
            const cv=document.getElementById(id);
            const r=cv.getBoundingClientRect();
            const dpr=Math.min(window.devicePixelRatio||1,2);
            cv.width=Math.round(r.width*dpr);
            cv.height=Math.round(r.height*dpr);
            const c=cv.getContext("2d");
            c.setTransform(dpr,0,0,dpr,0,0);
            return {{c,w:r.width,h:r.height}};
          }}
          (function(){{
            const {{c,w,h}}=prep("ov_ring");
            const cx=w/2, cy=h/2, rad=Math.min(w,h)*0.40;
            const win={n_win}, loss={n_loss};
            if(win+loss===0){{
              c.beginPath(); c.arc(cx,cy,rad,0,Math.PI*2);
              c.strokeStyle="rgba(59,130,246,0.28)"; c.lineWidth=13; c.stroke();
            }}else{{
              const tot=win+loss, cols=["#38BDF8","#1D4ED8"], vals=[win,loss]; let a=-Math.PI/2;
              vals.forEach((v,i)=>{{if(!v)return;const da=(v/tot)*Math.PI*2;c.beginPath();c.arc(cx,cy,rad,a,a+da-0.06);c.strokeStyle=cols[i];c.lineWidth=13;c.lineCap="round";c.stroke();a+=da;}});
            }}
            c.fillStyle="#FFFFFF"; c.font="800 22px Inter,sans-serif"; c.textAlign="center"; c.textBaseline="middle";
            c.fillText("{_gauge_pct:.0f}%",cx,cy);
          }})();
          (function(){{
            const vals={_bars_json};
            const {{c,w,h}}=prep("pnl_bars");
            if(!vals.length){{
              c.strokeStyle="rgba(59,130,246,0.16)"; c.lineWidth=1;
              c.beginPath(); c.moveTo(16,h-24); c.lineTo(w-16,h-24); c.stroke();
              c.fillStyle="rgba(165,180,207,0.72)"; c.font="500 13.5px Inter,sans-serif"; c.textAlign="center"; c.textBaseline="middle";
              c.fillText("Sin operaciones cerradas aún",w/2,h/2-6);
              return;
            }}
            const mx=Math.max(...vals.map(v=>Math.abs(v)),1);
            const pad=20, uw=w-pad*2, step=uw/vals.length, bw=Math.min(38,step*0.62);
            vals.forEach((v,i)=>{{
              const x=pad+i*step+(step-bw)/2, bh=Math.max(10,(Math.abs(v)/mx)*(h-36)), y=h-18-bh;
              const g=c.createLinearGradient(0,y,0,h-18);
              if(v>=0){{g.addColorStop(0,"#60A5FA");g.addColorStop(1,"#1E3A8A");}}
              else{{g.addColorStop(0,"#FB7185");g.addColorStop(1,"#7F1D1D");}}
              c.fillStyle=g; c.beginPath(); if(c.roundRect)c.roundRect(x,y,bw,bh,6); else c.rect(x,y,bw,bh); c.fill();
            }});
          }})();
          (function(){{
            const segs={_segs_json};
            const {{c,w,h}}=prep("big_ring");
            const cx=w/2, cy=h/2, rad=Math.min(w,h)*0.40;
            const cols=["#38BDF8","#EC4899","#2563EB","#22D3EE"];
            const tot=segs.reduce((a,b)=>a+b,0)||1; let a=-Math.PI/2;
            segs.forEach((s,i)=>{{const da=(s/tot)*Math.PI*2;c.beginPath();c.arc(cx,cy,rad,a,a+da-0.08);c.strokeStyle=cols[i%cols.length];c.lineWidth=15;c.lineCap="round";c.stroke();a+=da;}});
            c.fillStyle="#FFFFFF"; c.font="800 20px Inter,sans-serif"; c.textAlign="center"; c.textBaseline="middle";
            c.fillText("{n_tot} OPS",cx,cy-10);
            c.fillStyle="#60A5FA"; c.font="700 12px Inter,sans-serif";
            c.fillText("{len(_by_asset)} ACTIVOS",cx,cy+14);
          }})();
        </script>
        </body></html>
        """,
        height=680,
        scrolling=False,
    )

    if filtered_ops:
        cum = []
        acc = 0.0
        for idx, o in enumerate(filtered_ops, 1):
            acc += float(o.get("pnl", 0))
            cum.append({"Op": idx, "P/L Acumulado ($)": round(acc, 2)})
        st.area_chart(pd.DataFrame(cum).set_index("Op"), use_container_width=True, color="#10B981")
        st.dataframe(pd.DataFrame(reversed(filtered_ops)), use_container_width=True, hide_index=True)
    else:
        st.info("Aún no tienes operaciones registradas en esta sesión. Las operaciones de tus BOTs y del escáner aparecerán aquí automáticamente.")


    if st.button("← Volver al Tablero", use_container_width=True, key="perf_back_btn"):
        st.session_state["active_view"] = "dashboard"
        st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)
    st.stop()


# --- VISTA DE CONFIGURACIÓN ---
if st.session_state["active_view"] == "settings":
    st.markdown(
        """
        <style>
        .bs-cfg-hdr { margin-bottom: 18px; }
        .bs-cfg-title { font-size: 1.55rem; font-weight: 700; color: #F8FAFC; letter-spacing: -0.02em; margin: 0; }
        .bs-cfg-sub { font-size: 0.84rem; color: #8A98AC; margin-top: 3px; }
        .bs-rail-lbl {
            font-size: 0.68rem; font-weight: 700; letter-spacing: 0.11em;
            text-transform: uppercase; color: #64748B;
            padding: 12px 10px 4px 10px;
        }
        .bs-card {
            background: #101620;
            border: 1px solid rgba(255,255,255,0.08);
            border-radius: 12px;
            padding: 16px 18px;
            margin-bottom: 12px;
        }
        .bs-row {
            display: flex; align-items: center; justify-content: space-between;
            padding: 10px 0;
            border-bottom: 1px solid rgba(255,255,255,0.05);
        }
        .bs-row:last-child { border-bottom: none; padding-bottom: 0; }
        .bs-row-k { font-size: 0.86rem; font-weight: 600; color: #E2E8F0; }
        .bs-row-d { font-size: 0.76rem; color: #7C8CA3; margin-top: 2px; }
        .bs-row-v { font-size: 0.84rem; color: #CBD5E1; font-weight: 500; }
        .bs-badge-blue {
            background: rgba(37,99,235,0.18); color: #60A5FA;
            border: 1px solid rgba(59,130,246,0.38);
            border-radius: 999px; padding: 3px 10px; font-size: 0.72rem; font-weight: 700;
        }
        .bs-badge-ok {
            background: rgba(16,185,129,0.14); color: #34D399;
            border: 1px solid rgba(16,185,129,0.32);
            border-radius: 999px; padding: 3px 10px; font-size: 0.72rem; font-weight: 700;
        }
        .st-key-bs_cfg_rail .stButton > button {
            text-align: left !important;
            justify-content: flex-start !important;
            background: transparent !important;
            border: 1px solid transparent !important;
            border-left: 2px solid transparent !important;
            border-radius: 8px !important;
            color: #94A3B8 !important;
            font-size: 0.85rem !important;
            font-weight: 500 !important;
            padding: 0.45rem 0.75rem !important;
            min-height: 36px !important;
            height: 36px !important;
            box-shadow: none !important;
            transition: all 0.14s ease !important;
        }
        .st-key-bs_cfg_rail .stButton > button:hover {
            background: rgba(255,255,255,0.04) !important;
            color: #F1F5F9 !important;
        }
        .st-key-bs_cfg_rail .stButton > button[kind="primary"] {
            background: rgba(37, 99, 235, 0.14) !important;
            border: 1px solid rgba(59, 130, 246, 0.24) !important;
            border-left: 3px solid #3B82F6 !important;
            color: #FFFFFF !important;
            font-weight: 600 !important;
        }
        .st-key-bs_cfg_body .stButton > button[kind="primary"] {
            background: #2563EB !important;
            border: 1px solid #3B82F6 !important;
            color: #FFFFFF !important;
            border-radius: 8px !important;
            font-weight: 600 !important;
        }
        .st-key-bs_cfg_body .stButton > button[kind="primary"]:hover {
            background: #1D4ED8 !important;
        }
        .st-key-bs_cfg_body .stToggle label p,
        .st-key-bs_cfg_body [data-testid="stToggle"] label p {
            color: #E2E8F0 !important;
            font-size: 0.86rem !important;
        }
        .bs-theme-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin: 10px 0 14px 0; }
        .bs-theme-opt {
            border-radius: 10px; padding: 12px; border: 1px solid rgba(255,255,255,0.10);
            background: #0B1018; text-align: center; font-size: 0.80rem; font-weight: 600; color: #CBD5E1;
        }
        .bs-theme-opt.active { border-color: #3B82F6; box-shadow: 0 0 0 1px rgba(59,130,246,0.35); color: #FFFFFF; }
        .bs-mini-bar { height: 28px; border-radius: 6px; margin-bottom: 8px; display: flex; gap: 4px; padding: 5px; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    if "cfg_active_tab" not in st.session_state or st.session_state.get("cfg_active_tab") == "Perfil":
        st.session_state["cfg_active_tab"] = "Idioma y formatos"
    cfg_section = st.session_state["cfg_active_tab"]

    _hc1, _hc2 = st.columns([0.78, 0.22], vertical_alignment="center")
    with _hc1:
        st.markdown(
            '<div class="bs-cfg-hdr">'
            '<div class="bs-cfg-title">Configuración</div>'
            '<div class="bs-cfg-sub">Tu cuenta, tus brokers y cómo se ve la aplicación</div>'
            '</div>',
            unsafe_allow_html=True,
        )
    with _hc2:
        if st.button("← Volver al Tablero", key="cfg_top_back", use_container_width=True):
            st.session_state["active_view"] = "dashboard"
            st.rerun()

    _cfg_groups = [
        ("CUENTA", ["Idioma y formatos", "Seguridad"]),
        ("OPERAR", ["Cuenta", "Brokers", "Trading"]),
        ("LA APLICACIÓN", ["Notificaciones", "Apariencia"]),
    ]

    _col_rail, _col_body = st.columns([0.21, 0.79], gap="large")
    with _col_rail:
        with st.container(key="bs_cfg_rail"):
            for _grp_name, _grp_items in _cfg_groups:
                st.markdown(f'<div class="bs-rail-lbl">{_grp_name}</div>', unsafe_allow_html=True)
                for _item in _grp_items:
                    if st.button(
                        _item,
                        key=f"bs_nav_{_item}",
                        use_container_width=True,
                        type="primary" if cfg_section == _item else "secondary",
                    ):
                        st.session_state["cfg_active_tab"] = _item
                        st.rerun()

    with _col_body:
        with st.container(key="bs_cfg_body"):
            if cfg_section == "Idioma y formatos":
                st.markdown('<div style="font-size:1.15rem;font-weight:700;color:#F8FAFC;">Idioma y formatos</div><div style="font-size:0.8rem;color:#7C8CA3;margin-bottom:12px;">Zona horaria, fechas y números</div>', unsafe_allow_html=True)
                st.markdown('<div class="bs-card">', unsafe_allow_html=True)
                c1, c2 = st.columns(2)
                with c1:
                    st.selectbox("Idioma", ["Español", "English"], key="cfg_lang")
                    st.selectbox("Moneda", ["USD", "EUR"], key="cfg_currency")
                with c2:
                    st.selectbox("Formato de fecha", ["24 de diciembre de 2026", "2026-12-24", "24/12/2026"], key="cfg_datefmt")
                    st.selectbox("Zona horaria", ["Automática (dispositivo)", "America/Caracas (UTC-4)", "UTC"], key="cfg_tz")
                st.markdown('</div>', unsafe_allow_html=True)

            elif cfg_section == "Seguridad":
                st.markdown('<div style="font-size:1.15rem;font-weight:700;color:#F8FAFC;">Seguridad</div><div style="font-size:0.8rem;color:#7C8CA3;margin-bottom:12px;">Acceso, contraseña y actividad de la cuenta</div>', unsafe_allow_html=True)
                st.markdown(
                    f"""<div class="bs-card">
                      <div class="bs-row"><div><div class="bs-row-k">Contraseña</div><div class="bs-row-d">Protegida con PBKDF2 (hash con sal, 260.000 rondas). Bloqueo temporal tras 5 intentos fallidos.</div></div><span class="bs-badge-ok">Protegida</span></div>
                      <div class="bs-row"><div><div class="bs-row-k">Sesión activa</div><div class="bs-row-d">{user.get('email', '')}</div></div><span class="bs-badge-blue">Este dispositivo</span></div>
                      <div class="bs-row"><div><div class="bs-row-k">Credenciales de brokers</div><div class="bs-row-d">SSID y claves viven solo en memoria de sesión, nunca en texto plano en el repositorio.</div></div><span class="bs-badge-ok">Aisladas</span></div>
                    </div>""",
                    unsafe_allow_html=True,
                )
                if st.button("Cerrar sesión en este dispositivo", key="cfg_logout_btn", use_container_width=False):
                    st.session_state["user"] = None
                    st.session_state["landing_tab"] = "inicio"
                    st.session_state["active_view"] = "home_ui"
                    st.session_state["welcome_spoken"] = False
                    st.session_state.pop("top_orb_sig_key", None)
                    try:
                        st.query_params.pop("lt", None)
                    except Exception:
                        pass
                    st.rerun()

            elif cfg_section == "Cuenta":
                _brk_list_cfg = st.session_state.get("atlas_brokers", [])
                _conn_cfg = sum(1 for _b in _brk_list_cfg if _b.get("status") == "Conectada")
                _cur_m = st.session_state.get("broker_acct_mode", "DEMO")
                st.markdown('<div style="font-size:1.15rem;font-weight:700;color:#F8FAFC;">Cuenta</div><div style="font-size:0.8rem;color:#7C8CA3;margin-bottom:12px;">Elige en qué modo operas. También puedes cambiarlo desde Wallet o Brokers.</div>', unsafe_allow_html=True)
                _dm_cls = "bs-badge-blue" if _cur_m == "DEMO" else "bs-row-v"
                _rl_cls = "bs-badge-ok" if _cur_m == "REAL" else "bs-row-v"
                st.markdown(
                    f"""<div class="bs-card">
                      <div class="bs-row"><div><div class="bs-row-k">Cuenta DEMO · Práctica</div><div class="bs-row-d">Ideal para probar bots y estrategias sin riesgo</div></div><span class="{_dm_cls}">{'Activa' if _cur_m=='DEMO' else 'Disponible'}</span></div>
                      <div class="bs-row"><div><div class="bs-row-k">Cuenta REAL</div><div class="bs-row-d">Requiere broker conectado y verificación de riesgo</div></div><span class="{_rl_cls}">{'Activa' if _cur_m=='REAL' else 'Disponible'}</span></div>
                      <div class="bs-row"><div><div class="bs-row-k">Brokers conectados</div><div class="bs-row-d">{user.get('email', '')}</div></div><div class="bs-row-v">{_conn_cfg} de {len(_brk_list_cfg)}</div></div>
                    </div>""",
                    unsafe_allow_html=True,
                )

            elif cfg_section == "Brokers":
                st.markdown('<div style="font-size:1.15rem;font-weight:700;color:#F8FAFC;">Brokers</div><div style="font-size:0.8rem;color:#7C8CA3;margin-bottom:12px;">Tus conexiones con IQ Option, ExNova y Quotex (1 solo intento seguro para evitar bloqueos)</div>', unsafe_allow_html=True)
                brokers_list = st.session_state.setdefault("atlas_brokers", [])
                cur_acct_mode = st.session_state.get("broker_acct_mode", "DEMO")
                c_bm1, c_bm2 = st.columns([0.55, 0.45])
                with c_bm1:
                    new_mode = st.radio("Modo de cuenta activo", ["DEMO", "REAL"], index=0 if cur_acct_mode == "DEMO" else 1, horizontal=True, key="cfg_broker_mode_radio")
                    st.session_state["broker_acct_mode"] = new_mode
                with c_bm2:
                    st.caption("Recomendado probar siempre en **DEMO** primero.")

                if brokers_list:
                    for idx_b, br in enumerate(brokers_list):
                        st_col = "#34D399" if br["status"] == "Conectada" else ("#FBBF24" if br["status"] == "Desconectada" else "#F87171")
                        st.markdown(
                            f"""<div class="bs-card" style="display:flex;justify-content:space-between;align-items:center;">
                              <div><b style="color:#F8FAFC;">{br['alias']}</b> · <span style="color:#94A3B8;">{br['broker']}</span><br/><span style="font-size:0.78rem;color:#7C8CA3;">{br['email_masked']} · Modo {br.get('mode','DEMO')}</span></div>
                              <div style="font-size:0.80rem;font-weight:700;color:{st_col};">● {br['status']}{' · ' + br.get('reason','') if br.get('reason') else ''}</div>
                            </div>""",
                            unsafe_allow_html=True,
                        )
                        bc1, bc2 = st.columns(2)
                        with bc1:
                            if br["status"] == "Conectada":
                                if st.button("Desconectar", key=f"br_disc_{idx_b}", use_container_width=True):
                                    br["status"] = "Desconectada"; br["reason"] = ""; br["ssid"] = ""; os.environ.pop("QUOTEX_SSID", None); os.environ.pop("IQ_OPTION_SSID", None); st.rerun()
                            else:
                                if st.button("Conectar ahora", key=f"br_conn_{idx_b}", use_container_width=True):
                                    br["status"] = "Desconectada"; br["reason"] = "Ingresa SSID o clave"; st.rerun()
                        with bc2:
                            if st.button("Desvincular", key=f"br_del_{idx_b}", use_container_width=True):
                                brokers_list.pop(idx_b); st.session_state["atlas_brokers"] = brokers_list; st.rerun()

                with st.expander("+ Añadir conexión de broker (IQ Option / ExNova / Quotex)", expanded=(len(brokers_list) == 0)):
                    ab1, ab2 = st.columns(2)
                    with ab1:
                        br_name = st.selectbox("Broker", ["IQ Option", "ExNova", "Quotex"], key="add_br_name")
                        br_email = st.text_input("Correo del broker", key="add_br_email")
                    with ab2:
                        br_alias = st.text_input("Apodo (ej: Principal, Demo 1)", max_chars=40, key="add_br_alias")
                        br_pass = st.text_input("SSID de sesión (Quotex)" if br_name == "Quotex" else "Contraseña (no se guarda ni se muestra)", type="password", key="add_br_pass")
                    if st.button("Guardar y conectar (1 intento seguro)", type="primary", use_container_width=True, key="add_br_save"):
                        same_br = sum(1 for x in brokers_list if x["broker"] == br_name)
                        if not br_alias.strip() or not br_email.strip() or not br_pass:
                            st.warning("Completa apodo, correo y contraseña.")
                        elif any(x["alias"].lower() == br_alias.strip().lower() for x in brokers_list):
                            st.warning("Ese apodo ya existe. Elige otro.")
                        elif same_br >= 5:
                            st.warning(f"Límite de 5 conexiones alcanzado para {br_name}.")
                        elif float(st.session_state.get("br_last_fail_ts", 0) or 0) > 0 and (_time_mod.time() - float(st.session_state.get("br_last_fail_ts", 0) or 0)) < 60:
                            st.warning("Espera 60 segundos tras un intento fallido antes de reintentar (protección anti-bloqueo del broker).")
                        else:
                            status_res, reason_res, ssid_got = "Error", "", ""
                            if br_name == "Quotex":
                                tok_q = br_pass.strip()
                                if len(tok_q) >= 12 and " " not in tok_q:
                                    ssid_got = tok_q  # solo en la sesión del usuario, nunca en variables del proceso
                                    status_res = "Conectada"; reason_res = f"Sesión Quotex ({new_mode})"
                                else:
                                    status_res = "Error"; reason_res = "SSID Quotex inválido"
                            else:
                                login_url = "https://auth.iqoption.com/api/v2/login" if br_name == "IQ Option" else "https://api.trade.exnova.com/v2/login"
                                try:
                                    rr = requests.post(login_url, json={"identifier": br_email.strip(), "password": br_pass}, timeout=10)
                                    if rr.status_code == 200:
                                        data_j = rr.json()
                                        ssid_got = str(data_j.get("ssid") or rr.cookies.get("ssid") or "").strip()
                                        if ssid_got:
                                            status_res = "Conectada"; reason_res = f"Sesión {new_mode}"  # SSID solo en sesion (aislamiento por usuario)
                                        else:
                                            status_res = "Error"; reason_res = "2FA o sin SSID"
                                    elif rr.status_code in (401, 403):
                                        status_res = "Error"; reason_res = "Credenciales rechazadas (1 intento)"
                                    else:
                                        status_res = "Error"; reason_res = f"HTTP {rr.status_code}"
                                except Exception:
                                    status_res = "Error"; reason_res = "Sin respuesta del broker"
                            parts = br_email.strip().split("@")
                            masked = (parts[0][:2] + "***@" + parts[1]) if len(parts) == 2 else "***"
                            brokers_list.append({
                                "broker": br_name, "alias": br_alias.strip(), "email_masked": masked,
                                "mode": new_mode, "status": status_res, "reason": reason_res, "ssid": ssid_got,
                            })
                            st.session_state["atlas_brokers"] = brokers_list
                            if status_res == "Conectada":
                                st.session_state["br_last_fail_ts"] = 0
                                st.success(f"{br_alias.strip()} ({br_name}) conectada en modo {new_mode}.")
                            else:
                                st.session_state["br_last_fail_ts"] = _time_mod.time()
                                st.error(f"No se pudo conectar: {reason_res}")
                            st.rerun()

            elif cfg_section == "Trading":
                st.markdown('<div style="font-size:1.15rem;font-weight:700;color:#F8FAFC;">Trading</div><div style="font-size:0.8rem;color:#7C8CA3;margin-bottom:12px;">Valores con los que abre una operación manual</div>', unsafe_allow_html=True)
                st.markdown('<div class="bs-card">', unsafe_allow_html=True)
                _cur_amt = float(st.session_state.get("pref_trade_amount", 10.0))
                st.session_state["pref_trade_amount"] = st.number_input("Importe por defecto ($)", min_value=1.0, max_value=10000.0, value=_cur_amt, step=1.0, key="cfg_pref_amt")
                _qcols = st.columns(5)
                for _qi, _qv in enumerate([1, 5, 10, 25, 50]):
                    with _qcols[_qi]:
                        if st.button(f"${_qv}", key=f"cfg_qamt_{_qv}", use_container_width=True, type="primary" if int(_cur_amt)==_qv else "secondary"):
                            st.session_state["pref_trade_amount"] = float(_qv)
                            st.rerun()
                st.session_state["pref_expiry"] = st.selectbox("Vencimiento por defecto", ["1m", "2m", "5m", "15m", "30m", "60m"], index=0, key="cfg_pref_exp")
                st.session_state["pref_confirm_trade"] = st.toggle("Pedir confirmación antes de operar (en REAL se pide siempre)", value=st.session_state.get("pref_confirm_trade", True), key="cfg_pref_conf")
                st.markdown('</div>', unsafe_allow_html=True)

                with st.expander("Conexiones avanzadas (API keys opcionales)", expanded=False):
                    st.session_state["elevenlabs_key"] = st.text_input("ElevenLabs (voz personalizada)", value=st.session_state.get("elevenlabs_key", _get_secret("ELEVENLABS_API_KEY")), type="password")
                    st.session_state["gemini_key"] = st.text_input("Gemini (IA multimodal)", value=st.session_state.get("gemini_key", _get_secret("GEMINI_API_KEY")), type="password")
                    st.session_state["perplexity_key"] = st.text_input("Perplexity Sonar (investigación en vivo)", value=st.session_state.get("perplexity_key", _get_secret("PERPLEXITY_API_KEY")), type="password")

            elif cfg_section == "Notificaciones":
                st.markdown('<div style="font-size:1.15rem;font-weight:700;color:#F8FAFC;">Notificaciones</div><div style="font-size:0.8rem;color:#7C8CA3;margin-bottom:12px;">Controla qué alertas aparecen dentro de la app</div>', unsafe_allow_html=True)
                st.markdown('<div class="bs-card">', unsafe_allow_html=True)
                st.toggle("Señales de Bots — Cuando se confirma una señal", value=st.session_state.get("notif_signals", True), key="notif_signals")
                st.toggle("Cierres de operaciones — Resultado al expirar", value=st.session_state.get("notif_closes", True), key="notif_closes")
                st.toggle("BOT necesita atención — Pausa o límite alcanzado", value=st.session_state.get("notif_bots", True), key="notif_bots")
                st.toggle("Movimientos de Wallet — Cambios de saldo", value=st.session_state.get("notif_wallet", False), key="notif_wallet")
                st.toggle("Accesos de seguridad — Inicios de sesión", value=st.session_state.get("notif_security", True), key="notif_security")
                st.markdown('</div>', unsafe_allow_html=True)

            elif cfg_section == "Apariencia":
                st.markdown('<div style="font-size:1.15rem;font-weight:700;color:#F8FAFC;">Apariencia</div><div style="font-size:0.8rem;color:#7C8CA3;margin-bottom:12px;">Cómo se ve tu cuenta en todos tus dispositivos</div>', unsafe_allow_html=True)
                theme_keys = list(ATLAS_THEMES.keys())
                cur_t = st.session_state.get("atlas_theme", "glassy")
                _ap_left, _ap_right = st.columns([0.62, 0.38], gap="medium")
                with _ap_left:
                    st.markdown(
                        """<div class="bs-card">
                          <div style="font-size:0.80rem;font-weight:700;color:#E2E8F0;margin-bottom:6px;">Tema y color</div>
                          <div class="bs-theme-grid">
                            <div class="bs-theme-opt active"><div class="bs-mini-bar" style="background:#0B1220;border:1px solid rgba(59,130,246,0.4);"><span style="width:12px;background:#1E293B;border-radius:3px;"></span><span style="flex:1;background:#2563EB;opacity:0.4;border-radius:3px;"></span></div>Oscuro</div>
                            <div class="bs-theme-opt"><div class="bs-mini-bar" style="background:#E2E8F0;"><span style="width:12px;background:#94A3B8;border-radius:3px;"></span><span style="flex:1;background:#2563EB;opacity:0.5;border-radius:3px;"></span></div>Claro</div>
                            <div class="bs-theme-opt"><div class="bs-mini-bar" style="background:linear-gradient(90deg,#0B1220 50%,#E2E8F0 50%);"></div>Automático</div>
                          </div>
                        </div>""",
                        unsafe_allow_html=True,
                    )
                    sel_theme = st.selectbox(
                        "Paleta de la interfaz",
                        options=theme_keys,
                        index=theme_keys.index(cur_t) if cur_t in theme_keys else 0,
                        format_func=lambda k: ATLAS_THEMES[k]["label"],
                    )
                    new_voice_auto = st.toggle("Voz automática de ATLAS", value=st.session_state.get("voice_auto", True))
                    _speed_opts = ["Pausada", "Natural", "Ágil"]
                    _cur_spd = st.session_state.get("voice_speed", "Natural")
                    new_voice_speed = st.selectbox(
                        "Ritmo de la voz",
                        options=_speed_opts,
                        index=_speed_opts.index(_cur_spd) if _cur_spd in _speed_opts else 1,
                        help="Pausada = más lenta y calmada. Natural = equilibrada y ejecutiva. Ágil = un poco más rápida.",
                        key="cfg_voice_speed",
                    )
                    st.session_state["voice_speed"] = new_voice_speed
                    st.session_state["voice_gender"] = "Hombre"
                    st.caption("Voz activa: **Masculina · Acento venezolano suave** · Ritmo: **" + new_voice_speed + "**")
                    st.session_state["web_knowledge"] = st.toggle("Conocimiento universal en vivo", value=st.session_state.get("web_knowledge", True))

                    if st.button("Guardar ajustes y tema", type="primary", use_container_width=True):
                        st.session_state["atlas_theme"] = sel_theme
                        st.session_state["theme_manually_picked"] = True
                        st.session_state["voice_auto"] = new_voice_auto
                        st.session_state["user"]["theme"] = sel_theme
                        st.session_state["user"]["voice_auto"] = new_voice_auto
                        update_user_preferences(user["email"], sel_theme, new_voice_auto)
                        st.success("Personalización guardada.")
                        st.rerun()

                with _ap_right:
                    sw = ATLAS_THEMES[sel_theme]
                    st.markdown(
                        f"""<div class="bs-card">
                          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
                            <span style="font-size:0.78rem;color:#94A3B8;">Vista previa</span>
                            <span class="bs-badge-blue">Chat BOT</span>
                          </div>
                          <div style="font-size:0.74rem;color:#7C8CA3;">Tema activo</div>
                          <div style="font-size:1.15rem;font-weight:800;color:#F8FAFC;margin-bottom:8px;">{sw['label']}</div>
                          <div style="display:flex;gap:8px;margin-bottom:12px;">
                            <span style="width:22px;height:22px;border-radius:50%;background:{sw['main_bg']};border:1px solid {sw['card_border']};"></span>
                            <span style="width:22px;height:22px;border-radius:50%;background:{sw['sidebar_bg']};border:1px solid #475569;"></span>
                            <span style="width:22px;height:22px;border-radius:50%;background:{sw['accent']};"></span>
                          </div>
                          <svg viewBox="0 0 180 62" width="100%" style="display:block;">
                            <rect x="8" y="34" width="6" height="16" rx="1" fill="#10B981"/><line x1="11" y1="28" x2="11" y2="54" stroke="#10B981" stroke-width="1.2"/>
                            <rect x="24" y="28" width="6" height="14" rx="1" fill="#EF4444"/><line x1="27" y1="22" x2="27" y2="48" stroke="#EF4444" stroke-width="1.2"/>
                            <rect x="40" y="22" width="6" height="20" rx="1" fill="#10B981"/><line x1="43" y1="16" x2="43" y2="46" stroke="#10B981" stroke-width="1.2"/>
                            <rect x="56" y="18" width="6" height="16" rx="1" fill="#10B981"/><line x1="59" y1="12" x2="59" y2="38" stroke="#10B981" stroke-width="1.2"/>
                            <rect x="72" y="24" width="6" height="15" rx="1" fill="#EF4444"/><line x1="75" y1="19" x2="75" y2="44" stroke="#EF4444" stroke-width="1.2"/>
                            <rect x="88" y="16" width="6" height="18" rx="1" fill="#10B981"/><line x1="91" y1="10" x2="91" y2="38" stroke="#10B981" stroke-width="1.2"/>
                            <rect x="104" y="14" width="6" height="16" rx="1" fill="#10B981"/><line x1="107" y1="8" x2="107" y2="34" stroke="#10B981" stroke-width="1.2"/>
                            <rect x="120" y="20" width="6" height="12" rx="1" fill="#EF4444"/><line x1="123" y1="14" x2="123" y2="36" stroke="#EF4444" stroke-width="1.2"/>
                            <rect x="136" y="10" width="6" height="18" rx="1" fill="#10B981"/><line x1="139" y1="4" x2="139" y2="32" stroke="#10B981" stroke-width="1.2"/>
                            <rect x="152" y="6" width="6" height="14" rx="1" fill="#10B981"/><line x1="155" y1="2" x2="155" y2="26" stroke="#10B981" stroke-width="1.2"/>
                          </svg>
                          <div style="font-size:0.70rem;color:#64748B;margin-top:6px;">Vista de referencia visual</div>
                        </div>""",
                        unsafe_allow_html=True,
                    )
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
        height=430,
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
        st.markdown(
            """
            <div style="background:linear-gradient(145deg,#0B1120,#111827);border:1.5px solid rgba(74,222,128,0.45);border-radius:20px;padding:22px 24px;margin-bottom:14px;box-shadow:0 16px 40px rgba(0,0,0,0.38);">
                <div style="display:flex;align-items:center;gap:12px;margin-bottom:10px;">
                    <div style="width:42px;height:42px;border-radius:50%;background:radial-gradient(circle at 30% 30%,#86EFAC,#22C55E 65%,#14532D 100%);display:flex;align-items:center;justify-content:center;font-weight:900;font-size:20px;color:#052E16;box-shadow:0 0 18px rgba(74,222,128,0.5);">A</div>
                    <div>
                        <div style="font-size:1.25rem;font-weight:900;color:#F8FAFC;line-height:1.15;">ATLAS OTC v12 (Ecosistema Conectado) (Extensión Brave / Chrome)</div>
                        <div style="font-size:0.82rem;color:#4ADE80;font-weight:700;">Cero SSID · Cero cookies vencidas · Lee las velas exactas de Quotex, IQ Option y Pocket Option</div>
                    </div>
                </div>
                <div style="font-size:0.88rem;color:#CBD5E1;line-height:1.55;margin-bottom:14px;">
                    Para eliminar para siempre los errores de cookies expiradas y los desfases de precios OTC, el análisis en vivo de pares y temporalidades ahora corre directamente sobre tu pestaña abierta del bróker con la extensión <b>ATLAS Super Analyst v4</b>:
                </div>
                <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:8px;margin-bottom:14px;">
                    <div style="background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.12);border-radius:12px;padding:10px 12px;font-size:0.80rem;color:#E2E8F0;">🧠 <b>Motor Super Analyst v4</b><br/><span style="color:#94A3B8;">EMA 5/12, RSI real, BOS, Envolventes, Pin Bar, 3 Soldados/Cuervos y Doji</span></div>
                    <div style="background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.12);border-radius:12px;padding:10px 12px;font-size:0.80rem;color:#E2E8F0;">⏱️ <b>Control Total</b><br/><span style="color:#94A3B8;">Cuadrícula 5s · 15s · 30s · 1m · 2m · 5m · 15m · 1hr y cuenta regresiva exacta</span></div>
                    <div style="background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.12);border-radius:12px;padding:10px 12px;font-size:0.80rem;color:#E2E8F0;">🛡️ <b>Anti-Serrucho + S/R</b><br/><span style="color:#94A3B8;">Checklist 6/6, filtro de rango sucio, marcador G/P y alerta sonora</span></div>
                </div>
                <div style="background:rgba(15,23,42,0.85);border:1px solid rgba(148,163,184,0.22);border-radius:12px;padding:12px 14px;font-size:0.82rem;color:#E2E8F0;line-height:1.6;">
                    <b>Cómo instalarla o actualizarla en Brave (una sola vez):</b><br/>
                    1. Descarga <code>atlas_otc_extension_v12.zip</code> y descomprímelo en <code>~/atlas_extension</code>:<br/>
                    <code style="display:block;background:#020617;padding:7px 10px;border-radius:8px;margin:5px 0;color:#4ADE80;">unzip -o "$(ls -t ~/Descargas/atlas_otc_extension_v12*.zip | head -n1)" -d ~/atlas_extension</code>
                    2. Abre <code>brave://extensions</code> → activa <b>Modo de desarrollador</b> → pulsa <b>Cargar descomprimida</b> (o <b>↻ Recargar</b> si ya la tenías) y elige <code>~/atlas_extension</code>.<br/>
                    3. Recarga tu pestaña de <b>Quotex / IQ Option / Pocket Option</b> con <b>F5</b>. ¡Listo para operar sin vencimientos!
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.info("💡 También puedes usar la pestaña **📸 Escáner Visual (Captura / Pantalla)** si quieres analizar una foto puntual con Gemini Vision.")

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
                <button id="bk_start" onclick="startBrokerIntegration()" style="background:#059669;color:#FFFFFF;border:1px solid #047857;border-radius:8px;padding:9px 16px;font-weight:600;cursor:pointer;box-shadow:0 1px 2px rgba(0,0,0,0.35);">Conectar y activar ATLAS en bróker</button>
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
    with st.expander("Radar Automático Multi-Mercado (Escanear Mejores Entradas Ahora)", expanded=False):
        st.caption("Barre en paralelo los activos principales con el Cerebro Institucional ATLAS para ver dónde hay operación confirmada.")
        if st.button("Escanear Radar Multi-Mercado", key=f"radar_btn_{active_tab}", type="primary", use_container_width=True):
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
                    _badge = "COMPRAR" if _br["decision"] == "COMPRAR" else ("VENDER" if _br["decision"] == "VENDER" else "ESPERAR")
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
    st.markdown(
        """<style>
        .st-key-sf_cmd_bar {
            background: rgba(8, 13, 24, 0.86);
            backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px);
            border: 1px solid rgba(148, 163, 184, 0.14);
            border-radius: 16px;
            padding: 12px 16px 12px 16px;
            margin: 6px 0 10px 0;
            box-shadow: 0 14px 36px rgba(0,0,0,0.42), inset 0 1px 0 rgba(255,255,255,0.05);
        }
        .st-key-sf_cmd_bar [data-baseweb="select"] > div {
            background: rgba(4, 8, 16, 0.90) !important;
            border: 1px solid rgba(148, 163, 184, 0.18) !important;
            border-radius: 10px !important;
            min-height: 38px !important;
            font-size: 0.83rem !important;
            font-weight: 600 !important;
            color: #F8FAFC !important;
        }
        .st-key-sf_cmd_bar [data-baseweb="select"] > div:focus-within {
            border-color: #38BDF8 !important;
            box-shadow: 0 0 0 2px rgba(56,189,248,0.18) !important;
        }
        .st-key-sf_cmd_bar .sf-chip-lbl {
            font-size: 0.65rem; font-weight: 700; letter-spacing: 0.08em;
            text-transform: uppercase; color: #64748B; padding-top: 8px;
        }
        .st-key-sf_cmd_bar button {
            border-radius: 999px !important;
            height: 32px !important;
            min-height: 32px !important;
            padding: 0 8px !important;
            font-size: 0.76rem !important;
            font-weight: 600 !important;
            transition: all 0.18s cubic-bezier(0.22, 1, 0.36, 1) !important;
        }
        .st-key-sf_cmd_bar button[kind="secondary"] {
            background: rgba(15, 23, 40, 0.55) !important;
            border: 1px solid rgba(148, 163, 184, 0.14) !important;
            color: #94A3B8 !important;
            box-shadow: none !important;
        }
        .st-key-sf_cmd_bar button[kind="secondary"]:hover {
            border-color: rgba(56, 189, 248, 0.36) !important;
            color: #E2E8F0 !important;
        }
        .st-key-sf_cmd_bar button[kind="primary"] {
            background: linear-gradient(135deg, rgba(56,189,248,0.28), rgba(14,165,233,0.16)) !important;
            border: 1px solid rgba(56,189,248,0.58) !important;
            color: #F8FAFC !important;
            box-shadow: 0 0 14px rgba(56,189,248,0.22) !important;
        }
        .st-key-sf_cmd_bar button[kind="primary"] * { color: #F8FAFC !important; }
        </style>""",
        unsafe_allow_html=True,
    )
    with st.container(key="sf_cmd_bar"):
        _r1_cat, _r1_par, _r1_tf = st.columns([1.35, 1.45, 1.85], gap="small")
        with _r1_cat:
            category = st.selectbox("Categoría", options=list(catalog.keys()), key=f"cat_{active_tab}", label_visibility="collapsed")
        with _r1_par:
            if "CCXT" in category:
                with st.spinner("Cargando monedas..."):
                    global_pairs = cached_global_pairs(futures=(active_tab == "Futuros"))
                if global_pairs:
                    selected_code = st.selectbox(
                        f"Moneda ({len(global_pairs)})",
                        options=global_pairs + ["CUSTOM"],
                        format_func=lambda k: "Otro (escribir ticker)" if k == "CUSTOM" else k,
                        key=f"sel_ccxt_{active_tab}",
                        label_visibility="collapsed",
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
                    label_visibility="collapsed",
                )
        with _r1_tf:
            _tf_key = f"sf_tf_sel_{active_tab}"
            if _tf_key not in st.session_state:
                st.session_state[_tf_key] = "1h"
            _tf_opts = ["1m", "5m", "15m", "1h", "4h", "1d"]
            _tf_cols = st.columns(len(_tf_opts), gap="small")
            for _ti, _tv in enumerate(_tf_opts):
                with _tf_cols[_ti]:
                    if st.button(_tv, key=f"tf_p_{active_tab}_{_tv}", use_container_width=True,
                                 type="primary" if st.session_state[_tf_key] == _tv else "secondary"):
                        st.session_state[_tf_key] = _tv
                        st.rerun()
            interval = st.session_state[_tf_key]

        _r2_lbl1, _r2_gl, _r2_sp, _r2_lbl2, _r2_pr = st.columns([0.52, 1.85, 0.25, 0.52, 1.45], gap="small")
        with _r2_lbl1:
            st.markdown('<div class="sf-chip-lbl">Perfil</div>', unsafe_allow_html=True)
        with _r2_gl:
            _gl_key = f"sf_gl_sel_{active_tab}"
            if _gl_key not in st.session_state:
                st.session_state[_gl_key] = "balanced"
            _gl_opts = [("balanced", "Equilibrado"), ("conservative", "Conservador"), ("aggressive", "Agresivo")]
            _gl_cols = st.columns(3, gap="small")
            for _gi, (_gv, _gn) in enumerate(_gl_opts):
                with _gl_cols[_gi]:
                    if st.button(_gn, key=f"gl_p_{active_tab}_{_gv}", use_container_width=True,
                                 type="primary" if st.session_state[_gl_key] == _gv else "secondary"):
                        st.session_state[_gl_key] = _gv
                        st.rerun()
            goal = st.session_state[_gl_key]
        with _r2_lbl2:
            st.markdown('<div class="sf-chip-lbl">Rango</div>', unsafe_allow_html=True)
        with _r2_pr:
            _pr_key = f"sf_pr_sel_{active_tab}"
            if _pr_key not in st.session_state:
                st.session_state[_pr_key] = "2y"
            _pr_opts = [("6mo", "6M"), ("1y", "1A"), ("2y", "2A"), ("3y", "3A")]
            _pr_cols = st.columns(4, gap="small")
            for _pi, (_pv, _pn) in enumerate(_pr_opts):
                with _pr_cols[_pi]:
                    if st.button(_pn, key=f"pr_p_{active_tab}_{_pv}", use_container_width=True,
                                 type="primary" if st.session_state[_pr_key] == _pv else "secondary"):
                        st.session_state[_pr_key] = _pv
                        st.rerun()
            period = st.session_state[_pr_key]

    ticker = (
        st.text_input("Escribe el ticker exacto", value="BTC-USD", key=f"custom_{active_tab}").strip().upper()
        if selected_code == "CUSTOM"
        else selected_code
    )

    st.markdown(
        """<style>
        .st-key-sf_pill_bar {
            background: rgba(11, 17, 29, 0.72);
            border: 1px solid rgba(148, 163, 184, 0.14);
            border-radius: 999px;
            padding: 5px 7px;
            margin: 6px 0 12px 0;
            backdrop-filter: blur(14px);
        }
        .st-key-sf_pill_bar button {
            border-radius: 999px !important;
            height: 36px !important;
            font-size: 0.81rem !important;
            font-weight: 600 !important;
            letter-spacing: -0.01em !important;
            transition: all 0.2s cubic-bezier(0.22, 1, 0.36, 1) !important;
        }
        .st-key-sf_pill_bar button[kind="secondary"] {
            background: transparent !important;
            border: 1px solid transparent !important;
            color: #94A3B8 !important;
            box-shadow: none !important;
        }
        .st-key-sf_pill_bar button[kind="secondary"]:hover {
            background: rgba(255, 255, 255, 0.05) !important;
            color: #E2E8F0 !important;
            border-color: rgba(148, 163, 184, 0.18) !important;
        }
        .st-key-sf_pill_bar button[kind="primary"] {
            background: linear-gradient(135deg, rgba(56,189,248,0.24), rgba(14,165,233,0.14)) !important;
            border: 1px solid rgba(56,189,248,0.52) !important;
            color: #F8FAFC !important;
            box-shadow: 0 4px 16px rgba(56,189,248,0.22), inset 0 1px 0 rgba(255,255,255,0.18) !important;
        }
        .st-key-sf_pill_bar button[kind="primary"] * {
            color: #F8FAFC !important;
        }
        </style>""",
        unsafe_allow_html=True,
    )
    with st.container(key="sf_pill_bar"):
        sf_f_cols = st.columns(4, gap="small")
        _sf_opts = [
            ("Automático", "Automático"),
            ("Impulso", "Impulso"),
            ("Reversión", "Reversión"),
            ("Ruptura", "Ruptura"),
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
<div class="bento-kpi-top"><span class="bento-kpi-lbl">Precio Real ({ticker})</span><span class="bento-kpi-ico"></span></div>
<div class="bento-kpi-val">{_fmt_p(last_price)}</div>
<span class="bento-kpi-delta">{live_src_tag}</span>
</div>
<div class="bento-kpi-white">
<div class="bento-kpi-top"><span class="bento-kpi-lbl">Régimen Actual</span><span class="bento-kpi-ico"></span></div>
<div class="bento-kpi-val" style="font-size:1.15rem;">{regime['regime_label']}</div>
<span class="bento-kpi-delta">{regime['confidence']:.0%} conf.</span>
</div>
<div class="bento-kpi-white">
<div class="bento-kpi-top"><span class="bento-kpi-lbl">Soporte (20v)</span><span class="bento-kpi-ico"></span></div>
<div class="bento-kpi-val">{_fmt_p(support_20)}</div>
<span class="bento-kpi-delta">Techo {_fmt_p(resist_20)}</span>
</div>
<div class="bento-kpi-white">
<div class="bento-kpi-top"><span class="bento-kpi-lbl">Retorno (20v)</span><span class="bento-kpi-ico"></span></div>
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
                sig_txt = f"MERCADO SERRUCHO / LATERAL EN {ticker} ({interval}) — NO OPERAR · Confianza {_sf_checks_ok}/6"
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
            elif _sf_checks_ok <= 3:
                sig_cls = "sig-badge-wait"
                sig_txt = f"ESPERAR EN {ticker} ({interval}) — CONFLUENCIA INSUFICIENTE ({_sf_checks_ok}/6) · Sin entrada, sin registro"
                _sf_panorama = "Menos de 4 de 6 filtros alineados: la IA queda en espera. Mejor perder una oportunidad que forzar una entrada."
            else:
                _sf_panorama = f"Enfoque {sf_focus} · {_sf_checks_ok}/6 filtros institucionales alineados."

            bento_left, bento_right = st.columns([2.15, 1.0], gap="medium")
            with bento_left:
                st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
                _sf_tier = (
                    "FUERTE — ENTRAR" if (_sf_checks_ok >= 5 and not _is_serrucho_sf and abs(buy_pct - 50) >= 12)
                    else ("MEDIA — PRECAUCIÓN" if (_sf_checks_ok >= 4 and not _is_serrucho_sf)
                          else "DÉBIL — SALTAR / REFRESCAR")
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
                if (_is_long or _is_short) and _sf_checks_ok >= 5 and not _is_serrucho_sf:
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
                        <span style="font-size:11.5px;color:#cbd5e1;font-weight:600;">Cierre de vela ({interval}) · Enfoque {sf_focus}</span>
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
                _sq_txt = " · TTM Squeeze" if brain.get("ttm_squeeze") else ""
                _ob_txt = " · OB Alcista" if brain.get("ob_bull") else (" · OB Bajista" if brain.get("ob_bear") else "")
                _kelly_v = float(brain.get("kelly_pct", 1.5) or 1.5)
                st.caption(f"Ultra Sniper v89 · VWAP: {_fmt_p(_vwap_v)} · OF: {_ofd_v:+.2f} · Z: {_z_v:+.2f} · {_fvg_txt}{_ob_txt}{_sq_txt} · Kelly 1/4: {_kelly_v:.1f}% · ADX: {brain.get('adx', 0):.1f}")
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
<b>Panorama:</b> {_sf_panorama} · <b>Torneo 9E:</b> {winner["strategy"]} ({float(winner["win_rate_pct"]):.0f}% WR) · {int(ranking["last_entry"].sum())} alza / {int(ranking["last_exit"].sum())} baja
</div>
""",
                    unsafe_allow_html=True,
                )
                st.markdown("</div>", unsafe_allow_html=True)

                with st.expander("Gestión de Capital (R:R 1:1.85)", expanded=False):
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

            # Voz 100% sincronizada con la tarjeta REAL de abajo (SHORT/LONG/ESPERAR) y decimales exactos por moneda
            from datetime import timezone as _tz_v, timedelta as _td_v
            _ve_now = datetime.now(_tz_v(_td_v(hours=-4))).strftime("%I:%M %p").lstrip("0")
            _tk_say = ticker.replace("/", " ").replace("-USD", "").replace(":USDT", "").strip()
            def _fmt_say(val):
                v = float(val or 0)
                if v >= 100:
                    return f"{v:,.2f}"
                if v >= 1:
                    return f"{v:,.4f}"
                return f"{v:,.6f}"
            _sl_up = str(sig_txt or "").upper()
            _tp_safe = float(tp_val if ("tp_val" in locals() and tp_val is not None) else (brain.get("tp1_p") or brain.get("tp") or 0) or 0)
            _sl_safe = float(sl_val if ("sl_val" in locals() and sl_val is not None) else (brain.get("sl_p") or brain.get("sl") or 0) or 0)
            _is_short = any(k in _sl_up for k in ("SHORT", "VENTA", "SELL")) or str(sig_cls) == "sig-badge-sell"
            _is_long = any(k in _sl_up for k in ("LONG", "COMPRA", "BUY")) or str(sig_cls) == "sig-badge-buy"
            if _is_short and not _is_long:
                _new_say = f"Te veo una venta en {_tk_say} a las {_ve_now}. Estos son los TP y SL: TP en {_fmt_say(_tp_safe)} dólares y SL en {_fmt_say(_sl_safe)} dólares."
            elif _is_long and not _is_short:
                _new_say = f"Te veo una compra en {_tk_say} a las {_ve_now}. Estos son los TP y SL: TP en {_fmt_say(_tp_safe)} dólares y SL en {_fmt_say(_sl_safe)} dólares."
            else:
                _new_say = f"No te veo una operación clara en {_tk_say} ahorita."
            _sig_key = f"{active_tab}|{ticker}|{interval}|{sf_focus}|{sig_cls}"
            st.session_state["top_orb_spoken_text"] = _new_say
            if st.session_state.get("top_orb_sig_key") != _sig_key:
                st.session_state["top_orb_sig_key"] = _sig_key
                if st.session_state.get("voice_auto", True):
                    st.session_state["_play_banner_greet"] = True
                st.rerun()

            with st.container():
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

        except Exception as exc:
            st.error(f"No se pudo escanear {ticker}: {exc}")