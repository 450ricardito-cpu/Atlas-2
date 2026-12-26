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


_PBKDF2_ITERS = 260_000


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


def _login_locked(ident: str) -> bool:
    now = _time_mod.time()
    fails = [ts for ts in _LOGIN_FAILS.get(ident, []) if now - ts < 600]
    _LOGIN_FAILS[ident] = fails
    return len(fails) >= 5 and (now - fails[-1] < 300)


def _login_note_fail(ident: str) -> None:
    _LOGIN_FAILS.setdefault(ident, []).append(_time_mod.time())


def _login_clear(ident: str) -> None:
    _LOGIN_FAILS.pop(ident, None)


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
    pw_store = stored if stored.startswith("pbkdf2_sha256$") else _hash_pw(password)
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
ELEVENLABS_VOICE_MALE = "uVQJkJyDYtxfcjY6IpMj"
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


_EL_TTS_MEM_CACHE: dict[tuple[str, str], bytes] = {}

def _cached_tts_audio(speech_text: str, v_gender: str, el_key: str, el_voice_id: str) -> tuple[bytes, str]:
    """Sintetiza audio TTS y lo cachea 1 hora incluyendo el voice_id real en la clave."""
    el_err = ""
    if el_key and el_voice_id:
        _ck = (el_voice_id, speech_text)
        if _ck in _EL_TTS_MEM_CACHE:
            return _EL_TTS_MEM_CACHE[_ck], f"elevenlabs:{el_voice_id}"
        try:
            url = f"https://api.elevenlabs.io/v1/text-to-speech/{el_voice_id}"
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
            resp = requests.post(url, json=payload, headers=headers, timeout=12)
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
            communicate = edge_tts.Communicate(speech_text, voice_name, rate="-4%", pitch="-1Hz")
            audio_chunks = bytearray()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_chunks.extend(chunk["data"])
            return bytes(audio_chunks)

        def _run_edge_sync() -> bytes:
            # Solo voz masculina fluida con acento venezolano suave
            voice_pool = ("es-VE-SebastianNeural", "es-CO-GonzaloNeural", "es-MX-JorgeNeural")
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
    v_gender = "Hombre"  # Voz masculina venezolana fija
    active_el_voice = ELEVENLABS_VOICE_MALE if v_gender == "Hombre" else ELEVENLABS_VOICE_FEMALE
    audio_bytes, tts_src = _cached_tts_audio(speech_text, v_gender, el_key, active_el_voice)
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
        if cur_lt != "inicio":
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
                    overflow: hidden !important;
                    height: 100vh !important;
                    width: 100vw !important;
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
                iframe[height="900"] {
                    position: fixed !important;
                    inset: 0 !important;
                    width: 100vw !important;
                    height: 100vh !important;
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
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }
    html, body {
      width: 100%; height: 100%; overflow: hidden;
      background: #020608; color: #F4F7F9;
      -webkit-font-smoothing: antialiased;
    }
    .stage {
      position: relative; width: 100vw; height: 100vh; overflow: hidden;
      background:
        radial-gradient(ellipse 46% 52% at 6% 4%, rgba(72, 118, 128, 0.28) 0%, rgba(22, 46, 54, 0.14) 44%, transparent 74%),
        radial-gradient(ellipse 52% 46% at 64% 72%, rgba(44, 112, 130, 0.22) 0%, rgba(8, 28, 36, 0.12) 48%, transparent 78%),
        #020608;
    }
    .hero-bg-img {
      position: absolute; inset: 0; width: 100%; height: 100%;
      object-fit: cover; object-position: 60% 56%;
      pointer-events: none; user-select: none;
      filter: contrast(1.04) brightness(0.96);
    }
    .hero-bg-vignette {
      position: absolute; inset: 0; pointer-events: none;
      background:
        radial-gradient(ellipse 46% 52% at 8% 6%, rgba(68, 114, 124, 0.24) 0%, transparent 65%),
        linear-gradient(90deg, rgba(2,6,8,0.82) 0%, rgba(2,6,8,0.28) 38%, rgba(2,6,8,0.02) 64%, rgba(2,6,8,0.22) 100%),
        linear-gradient(180deg, rgba(2,6,8,0.40) 0%, transparent 24%, transparent 80%, rgba(2,6,8,0.52) 100%);
    }
    .lap-sheen {
      position: absolute; right: 15%; bottom: 16%; width: 34vw; height: 34vw;
      background: radial-gradient(circle, rgba(165, 224, 240, 0.18) 0%, transparent 62%);
      pointer-events: none;
      animation: sheenPulse 4.4s ease-in-out infinite;
      will-change: transform, opacity;
    }
    .track-sweep {
      position: absolute; inset: 0; pointer-events: none; overflow: hidden;
    }
    .track-sweep::before {
      content: "";
      position: absolute; top: 38%; left: -30%; width: 26%; height: 68%;
      background: linear-gradient(105deg, transparent 0%, rgba(210, 244, 252, 0.12) 50%, transparent 100%);
      transform: skewX(-18deg);
      animation: trackSweep 5.8s cubic-bezier(0.35, 0, 0.25, 1) infinite;
      will-change: transform;
    }
    @keyframes trackSweep {
      0% { transform: translateX(0) skewX(-18deg); opacity: 0; }
      20% { opacity: 1; }
      75% { opacity: 0.9; }
      100% { transform: translateX(520%) skewX(-18deg); opacity: 0; }
    }
    @keyframes sheenPulse {
      0%, 100% { opacity: 0.45; transform: scale(0.96); }
      50% { opacity: 0.92; transform: scale(1.05); }
    }
    canvas#scene {
      position: absolute; inset: 0; width: 100%; height: 100%;
      display: block; pointer-events: none;
      transform: translateZ(0);
    }

    /* EXACT DEXCODERS TOP NAVBAR WITH ATLAS CLOUD + OLD DOCK LOGO */
    .nav {
      position: fixed; top: 0; left: 0; right: 0; z-index: 30;
      display: flex; align-items: center; justify-content: space-between;
      padding: 20px 42px;
      pointer-events: none;
    }
    .nav-left, .nav-pill { pointer-events: auto; }
    .brand {
      display: flex; align-items: center; gap: 10px;
      font-size: 19px; letter-spacing: -0.02em; color: #FFFFFF;
      cursor: pointer; user-select: none; white-space: nowrap;
    }
    .brand strong { font-weight: 700; color: #FFFFFF; }
    .brand span.thin { font-weight: 300; color: #B6C5CB; }
    .brand svg { display: block; flex-shrink: 0; border-radius: 7px; }

    .nav-pill {
      position: absolute; left: 50%; transform: translateX(-50%);
      display: flex; align-items: center; gap: 6px;
      padding: 6px 14px; border-radius: 999px;
      background: rgba(12, 19, 23, 0.72);
      border: 1px solid rgba(255, 255, 255, 0.11);
      box-shadow: inset 0 1px 0 rgba(255,255,255,0.06), 0 12px 30px rgba(0,0,0,0.45);
    }
    .nav-btn {
      position: relative;
      appearance: none; border: none; background: transparent;
      color: rgba(203, 215, 220, 0.62);
      font-size: 9.5px; font-weight: 600; letter-spacing: 0.14em; text-transform: uppercase;
      padding: 8px 13px; cursor: pointer;
      transition: color 0.18s ease;
    }
    .nav-btn:hover { color: #FFFFFF; }
    .nav-btn.on { color: #FFFFFF; }
    .nav-btn.on::before {
      content: '';
      position: absolute; top: 1px; left: 50%; transform: translateX(-50%);
      width: 3px; height: 3px; border-radius: 50%;
      background: #FFFFFF;
      box-shadow: 0 0 8px rgba(255,255,255,0.95);
    }
    /* Empty right spacer so center pill aligns cleanly alongside real Streamlit auth buttons */
    .nav-right-spacer { width: 250px; flex-shrink: 0; }

    /* VIEWS */
    .views { position: relative; z-index: 10; width: 100%; height: 100%; }
    .view {
      position: absolute; inset: 0;
      display: none; opacity: 0;
      padding: 108px 56px 40px 56px;
      overflow-y: auto;
      scrollbar-width: thin;
      scrollbar-color: rgba(148,180,190,0.28) transparent;
    }
    .view.active {
      display: flex; opacity: 1;
      animation: fadeUp 0.24s ease-out both;
    }
    :root {
      --ease-out: cubic-bezier(0.22, 1, 0.36, 1);
      --ease-spring: cubic-bezier(0.34, 1.28, 0.64, 1);
      --c-cyan: #7DD3FC;
      --c-pink: #F472B6;
      --r-card: 14px;
      --r-btn: 8px;
    }
    @keyframes fadeUp {
      from { opacity: 0; transform: translateY(14px); }
      to { opacity: 1; transform: translateY(0); }
    }
    @keyframes heroSettle {
      0% { opacity: 0; transform: translateY(18px); }
      100% { opacity: 1; transform: translateY(0); }
    }
    /* Staggered cascade (60ms per sibling) */
    #view-inicio.active .headline {
      animation: heroSettle 0.72s var(--ease-out) 0.06s both;
    }
    #view-inicio.active .sub {
      animation: heroSettle 0.72s var(--ease-out) 0.14s both;
    }
    .panel-wrap > * {
      animation: heroSettle 0.56s var(--ease-out) both;
    }
    .panel-wrap > *:nth-child(2) { animation-delay: 0.06s; }
    .panel-wrap > *:nth-child(3) { animation-delay: 0.12s; }
    .panel-wrap > *:nth-child(4) { animation-delay: 0.18s; }
    /* Anticipation press + follow-through settle */
    .nav-btn {
      transition: color 0.18s var(--ease-out), transform 0.16s var(--ease-spring) !important;
    }
    .nav-btn:active { transform: scale(0.94); transition-duration: 0.08s !important; }
    .nav-btn.on::before {
      background: linear-gradient(90deg, var(--c-cyan), var(--c-pink)) !important;
      box-shadow: 0 0 10px rgba(244, 114, 182, 0.85), 0 0 14px rgba(125, 211, 252, 0.65) !important;
    }
    .card {
      border-radius: var(--r-card) !important;
      transition: border-color 0.22s var(--ease-out), transform 0.28s var(--ease-spring), box-shadow 0.22s var(--ease-out) !important;
    }
    .card:hover {
      transform: translateY(-4px) scale(1.01) !important;
      border-color: rgba(125, 211, 252, 0.42) !important;
      box-shadow: 0 22px 46px rgba(0, 0, 0, 0.55), 0 0 24px rgba(244, 114, 182, 0.10) !important;
    }
    .card-tag {
      border-radius: var(--r-btn) !important;
      color: var(--c-cyan) !important;
      border-color: rgba(125, 211, 252, 0.24) !important;
      background: linear-gradient(90deg, rgba(56, 189, 248, 0.12), rgba(244, 114, 182, 0.08)) !important;
    }

    /* INICIO: EXACT DEXCODERS LEFT TYPOGRAPHY */
    #view-inicio {
      flex-direction: column;
      justify-content: flex-start;
      padding-top: 29vh;
      padding-left: 56px;
      overflow: hidden;
    }
    .hero-box { max-width: 620px; }
    .headline {
      font-size: clamp(32px, 3.85vw, 54px);
      font-weight: 300;
      line-height: 1.16;
      letter-spacing: -0.015em;
      color: #8E9EA4;
      text-shadow: 0 8px 34px rgba(0,0,0,0.85);
    }
    .headline .hi {
      font-weight: 450;
      background: linear-gradient(95deg, #FFFFFF 0%, #BAE6FD 62%, #F9A8D4 100%);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
    }
    .sub {
      margin-top: 20px;
      max-width: 390px;
      font-size: 14px;
      line-height: 1.55;
      font-weight: 300;
      color: #8A9BA2;
    }

    /* INNER GLASS SECTIONS */
    .panel-wrap {
      width: 100%; max-width: 1080px; margin: 0 auto;
      display: flex; flex-direction: column; gap: 22px;
    }
    .sec-eyebrow {
      font-size: 10px; font-weight: 700; letter-spacing: 0.16em; text-transform: uppercase; color: #9CC6D0;
    }
    .sec-title {
      font-size: clamp(26px, 3.2vw, 38px); font-weight: 400; letter-spacing: -0.02em; color: #F4F7F9; margin-top: 4px;
    }
    .sec-sub {
      font-size: 14px; line-height: 1.6; color: #8A9BA2; max-width: 640px; margin-top: 6px;
    }
    .grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; }
    .grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
    .card {
      background: rgba(7, 13, 17, 0.88);
      border: 1px solid rgba(255, 255, 255, 0.11);
      border-radius: 12px; padding: 24px;
      box-shadow: 0 18px 40px rgba(0,0,0,0.48);
      transition: border-color 0.18s ease, transform 0.18s ease;
    }
    .card:hover { border-color: rgba(160, 210, 224, 0.36); transform: translateY(-2px); }
    .card-tag {
      display: inline-block; font-size: 9.5px; font-weight: 600; letter-spacing: 0.12em;
      text-transform: uppercase; color: #B8D4DC; margin-bottom: 12px;
      padding: 4px 10px; border-radius: 4px;
      background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.10);
    }
    .card h3 { font-size: 17px; font-weight: 600; color: #F4F7F9; margin-bottom: 8px; }
    .card p { font-size: 13px; line-height: 1.6; color: #8EA0A7; }
    .card ul { margin-top: 12px; padding-left: 16px; color: #B8C7CC; font-size: 12.5px; line-height: 1.75; }

    .faq-item {
      background: rgba(7, 13, 17, 0.88);
      border: 1px solid rgba(255,255,255,0.10);
      border-radius: 10px; overflow: hidden;
    }
    .faq-q {
      width: 100%; text-align: left; appearance: none; border: none; background: transparent;
      color: #F4F7F9; font-size: 14px; font-weight: 500; padding: 16px 20px;
      display: flex; justify-content: space-between; align-items: center; cursor: pointer;
    }
    .faq-q span.ico { color: #9CC6D0; font-size: 18px; font-weight: 300; }
    .faq-a {
      display: none; padding: 0 20px 16px 20px;
      font-size: 13px; line-height: 1.62; color: #8EA0A7;
    }
    .faq-item.open .faq-a { display: block; }
    .faq-item.open { border-color: rgba(160,210,224,0.34); }

    @media (max-width: 980px) {
      .nav { padding: 16px 18px; }
      .nav-pill { top: 62px; max-width: calc(100vw - 24px); overflow-x: auto; justify-content: flex-start; }
      .nav-right-spacer { width: 140px; }
      #view-inicio { padding: 148px 22px 40px 22px; }
      .view { padding: 138px 20px 36px 20px; }
      .grid-3, .grid-2 { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="stage">
    <img class="hero-bg-img" src="data:image/webp;base64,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" alt="Atlas Cloud 3D Trading Engine" />
    <div class="hero-bg-vignette"></div>
    <div class="lap-sheen"></div>
    <div class="track-sweep"></div>
    <canvas id="scene"></canvas>

    <!-- EXACT DEXCODERS HEADER WITH ATLAS CLOUD + ORIGINAL DOCK LOGO -->
    <nav class="nav">
      <div class="nav-left brand" data-go="inicio">
        <svg viewBox="0 0 120 120" width="26" height="26" xmlns="http://www.w3.org/2000/svg"><rect x="0" y="0" width="120" height="120" rx="24" fill="#111216"/><polygon points="56,17 64,17 86,74 75,74" fill="#F4F1EA"/><path d="M 58 19 L 35 70 C 33 76 39 78 42 72 C 51 54 78 52 88 68 C 96 82 86 101 68 102 C 56 103 48 96 46 90" fill="none" stroke="#F4F1EA" stroke-width="2.4" stroke-linecap="round"/><circle cx="46" cy="90" r="3.4" fill="#F4F1EA"/></svg>
        <div><strong>Atlas</strong><span class="thin"> Cloud</span></div>
      </div>

      <div class="nav-pill">
        <button class="nav-btn on" data-go="inicio">Inicio</button>
        <button class="nav-btn" data-go="planes">Planes</button>
        <button class="nav-btn" data-go="motores">Motores</button>
        <button class="nav-btn" data-go="compania">Compañía</button>
        <button class="nav-btn" data-go="faq">FAQ</button>
        <button class="nav-btn" data-go="soporte">Soporte</button>
      </div>

      <div class="nav-right-spacer"></div>
    </nav>

    <div class="views">
      <!-- 1. INICIO -->
      <section class="view active" id="view-inicio">
        <div class="hero-box">
          <h1 class="headline">
            Super Inteligente <span class="hi">IA</span><br/>
            Potenciado <span class="hi">Trading BOT</span>
          </h1>
          <p class="sub">
            Trading simple, seguro y líquido en Spot, Futuros y OTC con el motor cuantitativo de Atlas Cloud.
          </p>
        </div>
      </section>

      <!-- 2. PLANES -->
      <section class="view" id="view-planes">
        <div class="panel-wrap">
          <div>
            <div class="sec-eyebrow">Acceso y modos</div>
            <h2 class="sec-title">Planes Atlas Cloud</h2>
            <p class="sec-sub">Empieza probando en modo DEMO sin riesgo y escala cuando tu estrategia y tu Worker estén listos.</p>
          </div>
          <div class="grid-3">
            <div class="card">
              <div class="card-tag">Inicio</div>
              <h3>Demo Sandbox</h3>
              <p>Ideal para validar señales en vivo, calibrar parámetros y probar el panel de rendimiento con datos reales de mercado.</p>
              <ul>
                <li>Acceso a Spot y Futuros en vivo</li>
                <li>Worker en modo `dry_run: true`</li>
                <li>Sin arriesgar capital real</li>
              </ul>
            </div>
            <div class="card">
              <div class="card-tag">Activo</div>
              <h3>Atlas Pro</h3>
              <p>Configuración completa de bots multi-confluencia con conexión a IQ Option, ExNova o Quotex (SSID en memoria).</p>
              <ul>
                <li>Gestión de riesgo diaria estricta</li>
                <li>Métricas honestas de historial</li>
                <li>Extensión OTC v15 sincronizada</li>
              </ul>
            </div>
            <div class="card">
              <div class="card-tag">24/7</div>
              <h3>Worker Dedicado</h3>
              <p>Ejecución continua e independiente en tu PC o VPS sin depender de tener pestañas del navegador abiertas.</p>
              <ul>
                <li>Baja latencia de análisis M1 / M5</li>
                <li>Logs transparentes en tiempo real</li>
                <li>Control total de tus llaves</li>
              </ul>
            </div>
          </div>
        </div>
      </section>

      <!-- 3. MOTORES -->
      <section class="view" id="view-motores">
        <div class="panel-wrap">
          <div>
            <div class="sec-eyebrow">Arquitectura</div>
            <h2 class="sec-title">Motores Cuantitativos</h2>
            <p class="sec-sub">Tres módulos separados para lectura de liquidez, filtros de tendencia y ejecución automatizada.</p>
          </div>
          <div class="grid-3">
            <div class="card">
              <div class="card-tag">Spot</div>
              <h3>Live Feed Dual</h3>
              <p>Lectura de velas japonesas y ticker en tiempo real usando <code>data-api.binance.vision</code> más respaldo directo en navegador.</p>
            </div>
            <div class="card">
              <div class="card-tag">Futuros</div>
              <h3>Estructura Intradía</h3>
              <p>Filtros de momentum (RSI, EMA, MACD, Bollinger) y rupturas de volatilidad con control de riesgo/beneficio.</p>
            </div>
            <div class="card">
              <div class="card-tag">OTC</div>
              <h3>Confluencia & Worker</h3>
              <p>Evaluación multi-confluencia de velas en <code>atlas_worker.py</code> separada de la interfaz web para máxima estabilidad.</p>
            </div>
          </div>
          <div style="margin-top:8px;">
            <div class="sec-eyebrow">Mercados y brókers integrados</div>
            <div class="grid-3" style="margin-top:10px;">
              <div class="card"><div class="card-tag">Directo</div><h3>IQ Option</h3><p>Opciones Binarias · Digitales · Modo DEMO y REAL separado.</p></div>
              <div class="card"><div class="card-tag">Directo</div><h3>ExNova</h3><p>Conexión rápida de 1 solo intento seguro en memoria.</p></div>
              <div class="card"><div class="card-tag">SSID</div><h3>Quotex & Binance</h3><p>Sesión Quotex en memoria y datos públicos Binance Live.</p></div>
            </div>
          </div>
        </div>
      </section>

      <!-- 4. COMPAÑÍA -->
      <section class="view" id="view-compania">
        <div class="panel-wrap">
          <div>
            <div class="sec-eyebrow">Rojas Corporation</div>
            <h2 class="sec-title">Atlas Cloud</h2>
            <p class="sec-sub">Construimos herramientas de trading directas, rápidas y transparentes. Sin tasas de éxito inventadas ni promesas falsas.</p>
          </div>
          <div class="grid-2">
            <div class="card">
              <div class="card-tag">Transparencia</div>
              <h3>Métricas 100% reales</h3>
              <p>Cada número del panel de Rendimiento y Wallet proviene exclusivamente de operaciones registradas. Cuando no hay datos, muestra `0`.</p>
            </div>
            <div class="card">
              <div class="card-tag">Seguridad</div>
              <h3>Sesiones aisladas</h3>
              <p>Las credenciales y tokens SSID de Quotex se mantienen en memoria y nunca se muestran en texto público.</p>
            </div>
          </div>
        </div>
      </section>

      <!-- 5. FAQ -->
      <section class="view" id="view-faq">
        <div class="panel-wrap">
          <div>
            <div class="sec-eyebrow">Preguntas frecuentes</div>
            <h2 class="sec-title">Respuestas Directas</h2>
          </div>
          <div class="faq-item open">
            <button class="faq-q">¿Cómo entro a iniciar sesión o registrarme? <span class="ico">−</span></button>
            <div class="faq-a">Haz clic en <b>INICIAR SESIÓN</b> o <b>REGISTRARSE</b> en la esquina superior derecha para abrir tu acceso real de Atlas Cloud.</div>
          </div>
          <div class="faq-item">
            <button class="faq-q">¿El bot opera con la web cerrada? <span class="ico">+</span></button>
            <div class="faq-a">Sí, mediante el <b>Worker 24/7 independiente</b> (`atlas_worker.py`) corriendo en tu PC o servidor VPS.</div>
          </div>
          <div class="faq-item">
            <button class="faq-q">¿Qué brókers son compatibles? <span class="ico">+</span></button>
            <div class="faq-a">IQ Option, ExNova (login directo) y Quotex mediante token SSID en memoria.</div>
          </div>
        </div>
      </section>

      <!-- 6. SOPORTE -->
      <section class="view" id="view-soporte">
        <div class="panel-wrap">
          <div>
            <div class="sec-eyebrow">Soporte</div>
            <h2 class="sec-title">Asistencia Técnica</h2>
            <p class="sec-sub">Ayuda directa con la instalación del Worker, la extensión OTC v15 y la configuración de tu workspace.</p>
          </div>
          <div class="grid-2">
            <div class="card">
              <div class="card-tag">Acceso</div>
              <h3>Tu cuenta Atlas Cloud</h3>
              <p>Usa los botones superiores derechos <b>INICIAR SESIÓN</b> o <b>REGISTRARSE</b> para entrar al panel completo.</p>
            </div>
            <div class="card" id="supportWaCard">
              <div class="card-tag">Contacto</div>
              <h3>Canal directo</h3>
              <p>Soporte para despliegue en Linux, Windows y sincronización con GitHub.</p>
            </div>
          </div>
        </div>
      </section>
    </div>
  </div>

  <script>
    (function(){
      // --- 1. SPA TABS ---
      const views = document.querySelectorAll('.view');
      const navBtns = document.querySelectorAll('.nav-btn');
      function goView(name){
        views.forEach(v => v.classList.toggle('active', v.id === 'view-' + name));
        navBtns.forEach(b => b.classList.toggle('on', b.dataset.go === name));
      }
      document.querySelectorAll('[data-go]').forEach(el => {
        el.addEventListener('click', () => goView(el.dataset.go));
      });
      document.querySelectorAll('.faq-q').forEach(btn => {
        btn.addEventListener('click', () => {
          const item = btn.parentElement;
          const isOpen = item.classList.toggle('open');
          btn.querySelector('.ico').textContent = isOpen ? '−' : '+';
        });
      });

      const waHref = "__WA_HREF__";
      if (waHref) {
        const c = document.getElementById('supportWaCard');
        if (c) {
          const a = document.createElement('a');
          a.href = waHref; a.target = '_blank';
          a.textContent = 'Abrir WhatsApp →';
          a.style.cssText = 'display:inline-block;margin-top:14px;color:#B8DCE4;font-size:13px;font-weight:600;text-decoration:none;border:1px solid rgba(255,255,255,0.22);padding:8px 16px;border-radius:4px;';
          c.appendChild(a);
        }
      }

      // --- 2. ULTRA-LIGHT 60FPS SPARKS & GLASS PARTICLES OVER 8K WEBP BACKDROP ---
      const cv = document.getElementById("scene");
      const ctx = cv.getContext("2d", { alpha: true });
      let W = 0, H = 0, dpr = 1;
      function resize(){
        dpr = Math.min(window.devicePixelRatio || 1, 1.5);
        W = Math.max(320, window.innerWidth);
        H = Math.max(240, window.innerHeight);
        cv.width = Math.round(W * dpr);
        cv.height = Math.round(H * dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
      resize();
      let rt = null;
      window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(resize, 90); });

      // Subtle drifting translucent data particles rising from the laptop screen area
      const sparks = Array.from({ length: 22 }, (_, i) => ({
        phase: i / 22,
        spread: (Math.sin(i * 3.7) * 0.5),
        speed: 0.08 + (i % 5) * 0.018,
        size: 1.8 + (i % 3) * 1.1,
        isCube: i % 4 === 0
      }));

      let rafId = null, paused = false;
      const t0 = performance.now();
      function frame(now){
        if (paused) return;
        const t = (now - t0) * 0.001;
        ctx.clearRect(0, 0, W, H);

        // Anchor roughly over the laptop screen in the WebP backdrop
        const lx = W * 0.65;
        const ly = H * 0.55;

        for (let i = 0; i < sparks.length; i++) {
          const sp = sparks[i];
          const life = (sp.phase + t * sp.speed) % 1;
          const x = lx + sp.spread * W * 0.16 + Math.sin(t * 0.8 + i) * 12;
          const y = ly + H * 0.05 - life * H * 0.24;
          const a = Math.sin(life * Math.PI) * 0.72;
          ctx.globalAlpha = a;
          if (sp.isCube) {
            ctx.strokeStyle = "rgba(220, 245, 252, 0.85)";
            ctx.fillStyle = "rgba(180, 228, 240, 0.16)";
            ctx.lineWidth = 0.9;
            const s = sp.size * 1.8;
            ctx.fillRect(x - s/2, y - s/2, s, s);
            ctx.strokeRect(x - s/2, y - s/2, s, s);
          } else {
            ctx.fillStyle = "rgba(235, 248, 255, 0.9)";
            ctx.fillRect(x, y, sp.size, sp.size);
          }
        }
        ctx.globalAlpha = 1;
        rafId = requestAnimationFrame(frame);
      }

      document.addEventListener("visibilitychange", () => {
        if (document.hidden) {
          paused = true;
          if (rafId) cancelAnimationFrame(rafId);
        } else {
          paused = false;
          rafId = requestAnimationFrame(frame);
        }
      });
      rafId = requestAnimationFrame(frame);

      // Silky 60fps mouse parallax (GPU translate3d only)
      const bgImg = document.querySelector('.hero-bg-img');
      if (bgImg) {
        let tx = 0, ty = 0;
        window.addEventListener('mousemove', (e) => {
          const rx = (e.clientX / Math.max(1, W)) - 0.5;
          const ry = (e.clientY / Math.max(1, H)) - 0.5;
          tx = -rx * 14; ty = -ry * 10;
          bgImg.style.transform = `scale(1.04) translate3d(${tx.toFixed(1)}px, ${ty.toFixed(1)}px, 0)`;
        }, { passive: true });
      }
    })();
  </script>
</body>
</html>
""".replace("__WA_HREF__", _wa_href)

            components.html(_hero_html, height=900, scrolling=False)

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
                header[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer {
                    display: none !important; height: 0 !important;
                }
                html, body, [data-testid="stAppViewContainer"], .stApp {
                    background-color: #2548E8 !important;
                    background-image:
                        radial-gradient(ellipse 60% 70% at 15% 20%, rgba(37,84,255,0.45) 0%, transparent 60%),
                        radial-gradient(ellipse 55% 65% at 88% 82%, rgba(123,47,247,0.48) 0%, transparent 60%),
                        url("data:image/webp;base64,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") !important;
                    background-size: cover !important;
                    background-position: center center !important;
                    background-attachment: fixed !important;
                }
                /* Minimal top glass navbar on auth pages */
                .st-key-glassy_navbar {
                    background: rgba(255, 255, 255, 0.08) !important;
                    backdrop-filter: blur(18px) !important;
                    -webkit-backdrop-filter: blur(18px) !important;
                    border: 1px solid rgba(255, 255, 255, 0.20) !important;
                    box-shadow: 0 12px 32px rgba(15, 23, 42, 0.22) !important;
                }
                @keyframes gv2CardIn {
                    0% { opacity: 0; transform: translateY(18px) scale(0.985); }
                    100% { opacity: 1; transform: translateY(0) scale(1); }
                }
                .st-key-gv2_card {
                    max-width: 840px !important;
                    margin: 2.2rem auto 0 auto !important;
                    background: rgba(255, 255, 255, 0.11) !important;
                    backdrop-filter: blur(26px) saturate(140%) !important;
                    -webkit-backdrop-filter: blur(26px) saturate(140%) !important;
                    border: 1px solid rgba(255, 255, 255, 0.30) !important;
                    border-radius: 26px !important;
                    padding: 0 !important;
                    box-shadow: 0 36px 90px rgba(16, 12, 54, 0.42), inset 0 1px 0 rgba(255, 255, 255, 0.34) !important;
                    overflow: hidden !important;
                    animation: gv2CardIn 0.56s cubic-bezier(0.22, 1, 0.36, 1) both !important;
                }
                .st-key-gv2_card [data-testid="stHorizontalBlock"] { gap: 0 !important; }
                .st-key-gv2_form_L, .st-key-gv2_form_R {
                    padding: 2.6rem 2.4rem !important;
                    min-height: 460px !important;
                    display: flex !important; flex-direction: column !important; justify-content: center !important;
                    background: rgba(18, 16, 56, 0.26) !important;
                }
                .st-key-gv2_panel_L, .st-key-gv2_panel_R {
                    background: linear-gradient(155deg, rgba(255,255,255,0.16) 0%, rgba(255,255,255,0.04) 100%) !important;
                    padding: 3.0rem 2.4rem !important;
                    min-height: 460px !important;
                    display: flex !important; flex-direction: column !important; justify-content: center !important;
                    border-left: 1px solid rgba(255,255,255,0.18) !important;
                    border-right: 1px solid rgba(255,255,255,0.18) !important;
                }
                /* Crisp WHITE pill inputs matching the reference shot */
                .st-key-gv2_card div[data-baseweb="input"],
                .st-key-gv2_card div[data-baseweb="input"] > div,
                .st-key-gv2_card div[data-baseweb="base-input"] {
                    background: rgba(255, 255, 255, 0.96) !important;
                    background-color: rgba(255, 255, 255, 0.96) !important;
                    border: 1px solid rgba(255, 255, 255, 0.9) !important;
                    border-radius: 999px !important;
                    box-shadow: 0 8px 20px rgba(15, 23, 42, 0.14) !important;
                    padding: 0 6px !important;
                }
                .st-key-gv2_card div[data-baseweb="input"] input {
                    color: #0F172A !important;
                    font-size: 0.90rem !important;
                    font-weight: 500 !important;
                    background: transparent !important;
                }
                .st-key-gv2_card div[data-baseweb="input"] input::placeholder {
                    color: #64748B !important;
                    opacity: 1 !important;
                }
                .st-key-gv2_card div[data-baseweb="input"] svg {
                    color: #475569 !important;
                    fill: #475569 !important;
                }
                .st-key-gv2_card label p,
                .st-key-gv2_card [data-testid="stCheckbox"] label p {
                    color: rgba(255, 255, 255, 0.90) !important;
                    font-size: 0.84rem !important;
                }
                /* Luminous WHITE pill primary buttons */
                .st-key-gv2_card .stButton > button {
                    background: rgba(255, 255, 255, 0.95) !important;
                    border: 1px solid #FFFFFF !important;
                    border-radius: 999px !important;
                    color: #1E1B4B !important;
                    font-weight: 700 !important;
                    min-height: 42px !important;
                    box-shadow: 0 12px 28px rgba(15, 23, 42, 0.22) !important;
                    transition: transform 0.18s cubic-bezier(0.34, 1.28, 0.64, 1), box-shadow 0.20s ease, background 0.18s ease !important;
                }
                .st-key-gv2_card .stButton > button:hover {
                    background: #FFFFFF !important;
                    transform: translateY(-2px) !important;
                    box-shadow: 0 18px 36px rgba(15, 23, 42, 0.30) !important;
                }
                .st-key-gv2_card .stButton > button:active {
                    transform: scale(0.95) !important;
                    transition-duration: 0.08s !important;
                }
                .st-key-gv2_card .stButton > button * { color: #1E1B4B !important; }
                /* Subtle link buttons underneath */
                .st-key-gv2_btm_reg button,
                .st-key-gv2_btm_login button {
                    background: transparent !important;
                    border: none !important;
                    box-shadow: none !important;
                    min-height: 28px !important;
                    padding: 4px 0 !important;
                }
                .st-key-gv2_btm_reg button *,
                .st-key-gv2_btm_login button * {
                    color: rgba(255, 255, 255, 0.92) !important;
                    font-size: 0.84rem !important;
                    font-weight: 500 !important;
                }
                .st-key-gv2_btm_reg button:hover,
                .st-key-gv2_btm_login button:hover {
                    background: transparent !important;
                    text-decoration: underline !important;
                    transform: none !important;
                    box-shadow: none !important;
                }
                .gv2-title { font-size: 2.2rem; font-weight: 800; line-height: 1.08; color: #FFFFFF; letter-spacing: -0.025em; margin-bottom: 0.7rem; }
                .gv2-sub { font-size: 0.92rem; color: rgba(241, 245, 249, 0.86); line-height: 1.55; margin-bottom: 1.5rem; max-width: 290px; }
                .gv2-ftitle { font-size: 1.75rem; font-weight: 800; color: #FFFFFF; text-align: center; letter-spacing: 0.04em; text-transform: uppercase; margin-bottom: 1.25rem; }
                /* === ATLAS v152 · AGENCY-GRADE OBSIDIAN GLASS SYSTEM === */
    :root {{
        --v152-bg: #05080F;
        --v152-surface: rgba(11, 17, 29, 0.80);
        --v152-surface-2: rgba(15, 23, 40, 0.72);
        --v152-border: rgba(148, 163, 184, 0.14);
        --v152-border-hi: rgba(56, 189, 248, 0.36);
        --v152-cyan: #38BDF8;
        --v152-cyan-soft: #7DD3FC;
        --v152-rose: #EC4899;
        --v152-emerald: #10B981;
        --v152-text: #F8FAFC;
        --v152-muted: #94A3B8;
        --v152-ease: cubic-bezier(0.22, 1, 0.36, 1);
    }}
    @keyframes v152CardIn {{
        0% {{ opacity: 0; transform: translateY(10px) scale(0.992); }}
        100% {{ opacity: 1; transform: translateY(0) scale(1); }}
    }}
    /* Sidebar active & hover polish (replaces legacy lime) */
    html body section[data-testid="stSidebar"] .stButton > button[kind="primary"] {{
        background: linear-gradient(135deg, rgba(56,189,248,0.22) 0%, rgba(14,165,233,0.14) 100%) !important;
        border: 1px solid rgba(56,189,248,0.48) !important;
        color: #F8FAFC !important;
        font-weight: 700 !important;
        border-radius: 9px !important;
        box-shadow: 0 6px 20px rgba(56,189,248,0.18), inset 0 1px 0 rgba(255,255,255,0.14) !important;
        transition: all 0.22s var(--v152-ease) !important;
    }}
    html body section[data-testid="stSidebar"] .stButton > button[kind="primary"] * {{
        color: #F8FAFC !important;
    }}
    html body section[data-testid="stSidebar"] .stButton > button:not([kind="primary"]) {{
        border-radius: 9px !important;
        transition: all 0.20s var(--v152-ease) !important;
    }}
    html body section[data-testid="stSidebar"] .stButton > button:not([kind="primary"]):hover {{
        background: rgba(56,189,248,0.08) !important;
        border-color: rgba(56,189,248,0.26) !important;
        transform: translateX(2px);
    }}
    /* Unified Cards across Spot, Futuros, Bots, Perfil */
    .bento-white-card, .bento-kpi-white, .bento-black-card, .bento-user-pill {{
        background: var(--v152-surface) !important;
        backdrop-filter: blur(20px) saturate(140%) !important;
        -webkit-backdrop-filter: blur(20px) saturate(140%) !important;
        color: var(--v152-text) !important;
        border: 1px solid var(--v152-border) !important;
        border-radius: 14px !important;
        box-shadow: 0 14px 36px rgba(0,0,0,0.46), inset 0 1px 0 rgba(255,255,255,0.06) !important;
        font-variant-numeric: tabular-nums !important;
        animation: v152CardIn 0.42s var(--v152-ease) both;
        transition: transform 0.24s var(--v152-ease), box-shadow 0.24s var(--v152-ease), border-color 0.24s var(--v152-ease) !important;
    }}
    .bento-kpi-white:hover, .bento-white-card:hover, .bento-black-card:hover {{
        transform: translateY(-2px);
        border-color: var(--v152-border-hi) !important;
        box-shadow: 0 18px 42px rgba(0,0,0,0.58), 0 0 0 1px rgba(56,189,248,0.14), inset 0 1px 0 rgba(255,255,255,0.09) !important;
    }}
    /* Metrics (Spot, Futuros, Bots) */
    [data-testid="stMetric"] {{
        background: var(--v152-surface-2) !important;
        backdrop-filter: blur(14px) !important;
        border: 1px solid var(--v152-border) !important;
        border-radius: 14px !important;
        padding: 12px 16px !important;
        box-shadow: inset 0 1px 0 rgba(255,255,255,0.05) !important;
        transition: transform 0.22s var(--v152-ease), border-color 0.22s var(--v152-ease) !important;
    }}
    [data-testid="stMetric"]:hover {{
        transform: translateY(-1px);
        border-color: rgba(56,189,248,0.32) !important;
    }}
    [data-testid="stMetricLabel"] * {{
        color: var(--v152-muted) !important;
        font-size: 0.76rem !important;
        font-weight: 600 !important;
        letter-spacing: 0.02em !important;
    }}
    [data-testid="stMetricValue"] {{
        color: var(--v152-text) !important;
        font-variant-numeric: tabular-nums !important;
        letter-spacing: -0.025em !important;
    }}
    /* Primary & Secondary Buttons (Obsidian + Celeste, anticipation press) */
    .main .stButton > button[kind="primary"],
    [data-testid="stAppViewContainer"] .stDownloadButton > button {{
        background: linear-gradient(135deg, #38BDF8 0%, #0EA5E9 100%) !important;
        border: 1px solid rgba(125,211,252,0.55) !important;
        color: #040914 !important;
        font-weight: 700 !important;
        font-size: 0.84rem !important;
        letter-spacing: -0.01em !important;
        border-radius: 8px !important;
        padding: 0.46rem 0.96rem !important;
        box-shadow: 0 8px 22px rgba(56,189,248,0.22), inset 0 1px 0 rgba(255,255,255,0.35) !important;
        transition: transform 0.16s var(--v152-ease), box-shadow 0.20s var(--v152-ease), filter 0.20s var(--v152-ease) !important;
    }}
    .main .stButton > button[kind="primary"] *,
    [data-testid="stAppViewContainer"] .stDownloadButton > button * {{
        color: #040914 !important;
    }}
    .main .stButton > button[kind="primary"]:hover {{
        filter: brightness(1.07) !important;
        box-shadow: 0 10px 26px rgba(56,189,248,0.32), 0 0 0 1px rgba(236,72,153,0.22), inset 0 1px 0 rgba(255,255,255,0.45) !important;
        transform: translateY(-1px) !important;
    }}
    .main .stButton > button[kind="primary"]:active {{
        transform: scale(0.95) !important;
    }}
    .main .stButton > button[kind="secondary"],
    .main .stButton > button:not([kind="primary"]) {{
        background: rgba(15, 23, 40, 0.72) !important;
        border: 1px solid var(--v152-border) !important;
        color: #E2E8F0 !important;
        font-weight: 500 !important;
        font-size: 0.84rem !important;
        border-radius: 8px !important;
        padding: 0.44rem 0.88rem !important;
        box-shadow: inset 0 1px 0 rgba(255,255,255,0.04) !important;
        transition: transform 0.16s var(--v152-ease), background 0.18s var(--v152-ease), border-color 0.18s var(--v152-ease) !important;
    }}
    .main .stButton > button[kind="secondary"]:hover,
    .main .stButton > button:not([kind="primary"]):hover {{
        background: rgba(24, 36, 58, 0.88) !important;
        border-color: rgba(56,189,248,0.32) !important;
    }}
    .main .stButton > button:active {{
        transform: scale(0.96) !important;
    }}
    /* Inputs, Selects, Tabs & Expanders */
    .stTextInput input, .stNumberInput input, .stTextArea textarea, [data-baseweb="select"] > div {{
        background: rgba(9, 14, 24, 0.86) !important;
        border: 1px solid var(--v152-border) !important;
        border-radius: 8px !important;
        color: var(--v152-text) !important;
        font-variant-numeric: tabular-nums !important;
        transition: border-color 0.18s var(--v152-ease), box-shadow 0.18s var(--v152-ease) !important;
    }}
    .stTextInput input:focus, .stNumberInput input:focus, .stTextArea textarea:focus, [data-baseweb="select"] > div:focus-within {{
        border-color: var(--v152-cyan) !important;
        box-shadow: 0 0 0 2px rgba(56,189,248,0.18) !important;
    }}
    div[data-testid="stExpander"] {{
        background: var(--v152-surface) !important;
        border: 1px solid var(--v152-border) !important;
        border-radius: 14px !important;
        overflow: hidden !important;
        box-shadow: inset 0 1px 0 rgba(255,255,255,0.04) !important;
    }}
    [data-baseweb="tab-list"] {{
        gap: 6px !important;
        border-bottom: 1px solid var(--v152-border) !important;
    }}
    [data-baseweb="tab"] {{
        border-radius: 8px 8px 0 0 !important;
        color: var(--v152-muted) !important;
        font-weight: 600 !important;
        transition: color 0.18s var(--v152-ease), background 0.18s var(--v152-ease) !important;
    }}
    [data-baseweb="tab"][aria-selected="true"] {{
        color: var(--v152-cyan-soft) !important;
        background: rgba(56,189,248,0.08) !important;
    }}
    [data-testid="stDataFrame"] {{
        border: 1px solid var(--v152-border) !important;
        border-radius: 14px !important;
        overflow: hidden !important;
        font-variant-numeric: tabular-nums !important;
    }}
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
    _banner_greet_txt = f"Épale {first_name} {_vg} soy ATLAS todo listo por aquí para operar"
    _el_key_b = (st.session_state.get("elevenlabs_key") or _get_secret("ELEVENLABS_API_KEY") or "").strip()
    _banner_audio_bytes, _ = _cached_tts_audio(_banner_greet_txt, "Hombre", _el_key_b, ELEVENLABS_VOICE_MALE)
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
            <div class="eyebrow">Mesa de Análisis · {active_tab}</div>
            <div class="title">Bienvenido, {first_name}</div>
            <div class="sub">Rojas Corporation · Operativa disciplinada basada en datos reales</div>
          </div>
        </div>

        <div class="center">
          <button class="orb-btn" id="bOrbBtn" title="Toca para oír o repetir a ATLAS">
            <canvas id="bOrbCv" width="220" height="220" style="width:84px;height:84px;display:block;"></canvas>
          </button>
          <div class="orb-status"><span class="orb-dot" id="bOrbDot"></span><span id="bOrbSt">ATLAS</span></div>
          <audio id="bOrbAu" autoplay playsinline style="display:none;">
            {"<source src='data:audio/mp3;base64," + _banner_b64 + "' type='audio/mpeg'>" if _banner_b64 else ""}
          </audio>
        </div>

        <div class="right">
          <div class="pills">
            <span class="live-pill">● Web + Extensión en vivo · v12</span>
            <div class="user-pill">{top_av}<span>{user['name']}</span></div>
          </div>
          <div class="quote">"El éxito en el trading no se trata de predecir, sino de estar preparado."</div>
        </div>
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

        if ({_banner_autoplay}) {{
          tryPlay();
          setTimeout(tryPlay, 180);
          // Fallback on first user click anywhere on page if browser blocked autoplay
          try {{
            window.parent.document.addEventListener("pointerdown", () => {{
              if (audio && audio.paused) tryPlay();
            }}, {{ once: true }});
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
        html body section[data-testid="stSidebar"]:not(:hover) .stButton > button p {{
            font-size: 0.72rem !important;
            font-weight: 600 !important;
            white-space: nowrap !important;
            overflow: hidden !important;
            text-overflow: clip !important;
            max-width: 44px !important;
            margin: 0 auto !important;
            text-align: center !important;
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
      <div style="font-size:0.75rem;font-weight:700;color:{T['text_muted']};">
        🕒 {_utc_now.strftime('%H:%M')} UTC · ☁️ Conectado · ATLAS v134 / Ext v15
      </div>
    </div>
    """,
        unsafe_allow_html=True,
    )
    render_live_market_tape(dark_mode=(st.session_state.get("theme_mode", "Oscuro") == "Oscuro"))


    # --- VISTA DE PERFIL ---

if st.session_state["active_view"] == "profile":
    _p_av_b64 = user.get("avatar_b64", "")
    _p_av_em = user.get("avatar", "🦊")
    if _p_av_b64:
        _p_av_html = f'<img src="data:image/png;base64,{_p_av_b64}" style="width:62px;height:62px;border-radius:999px;object-fit:cover;border:2px solid rgba(56,189,248,0.45);box-shadow:0 0 24px rgba(56,189,248,0.22);"/>'
    else:
        _p_av_html = f'<div style="width:62px;height:62px;border-radius:999px;display:flex;align-items:center;justify-content:center;font-size:1.85rem;background:linear-gradient(135deg,rgba(56,189,248,0.22),rgba(236,72,153,0.18));border:1px solid rgba(56,189,248,0.38);">{_p_av_em}</div>'
    _p_created = user.get("created_at", "—")
    _p_hdr = f'<div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:14px;padding:18px 22px;margin-bottom:14px;border-radius:14px;background:linear-gradient(135deg,rgba(11,17,29,0.92),rgba(15,24,42,0.82));border:1px solid rgba(148,163,184,0.16);box-shadow:0 16px 40px rgba(0,0,0,0.48),inset 0 1px 0 rgba(255,255,255,0.06);"><div style="display:flex;align-items:center;gap:16px;">{_p_av_html}<div><div style="font-size:0.68rem;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;color:#38BDF8;margin-bottom:2px;">Perfil · Atlas Cloud</div><div style="font-size:1.32rem;font-weight:700;color:#F8FAFC;letter-spacing:-0.025em;">{user["name"]}</div><div style="font-size:0.80rem;color:#94A3B8;font-variant-numeric:tabular-nums;">{user["email"]} · Miembro desde {_p_created}</div></div></div><div style="padding:5px 12px;border-radius:999px;font-size:0.72rem;font-weight:600;color:#7DD3FC;background:rgba(56,189,248,0.10);border:1px solid rgba(56,189,248,0.30);">Cuenta Activa · Rojas Corporation</div></div>'
    st.markdown(_p_hdr, unsafe_allow_html=True)
    st.markdown('<div class="bento-white-card" style="padding:18px 22px;">', unsafe_allow_html=True)
    st.subheader("Personalización de Avatar y Cuenta")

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
        rk = _bget("/api/v3/klines", {"symbol": "BTCUSDT", "interval": "1h", "limit": 60}, timeout=6)
        if rk:
            for row in rk:
                dt_lbl = _dt_vx.utcfromtimestamp(int(row[0]) / 1000.0).strftime("%d %b %H:%M")
                candles.append([float(row[1]), float(row[4]), float(row[3]), float(row[2]), dt_lbl])
                vols.append(float(row[5]))
        syms = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT")
        batch = _bget("/api/v3/ticker/24hr", {"symbols": _json_vx.dumps(list(syms), separators=(",", ":"))}, timeout=6)
        if isinstance(batch, list):
            for dj in batch:
                sym = dj.get("symbol")
                if sym in syms:
                    tickers[sym] = {
                        "price": float(dj.get("lastPrice", 0)),
                        "chg": float(dj.get("priceChangePercent", 0)),
                        "high": float(dj.get("highPrice", 0)),
                        "low": float(dj.get("lowPrice", 0)),
                        "qvol": float(dj.get("quoteVolume", 0)),
                    }
        return candles, vols, tickers

    @st.cache_data(ttl=45, show_spinner=False)
    def _fetch_vx_sparks():
        sp = {}
        for sym in ("ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT"):
            rs = _bget("/api/v3/klines", {"symbol": sym, "interval": "1h", "limit": 20}, timeout=4)
            if isinstance(rs, list) and len(rs) > 1:
                sp[sym] = [float(r[4]) for r in rs]
        return sp

    _vx_candles, _vx_vols, _vx_ticks = _fetch_vx_live()
    _vx_sparks = _fetch_vx_sparks()
    _ops_h = st.session_state.get("atlas_ops_log", [])
    _wins_h = sum(1 for o in _ops_h if float(o.get("pnl", 0)) > 0)
    _losses_h = sum(1 for o in _ops_h if float(o.get("pnl", 0)) < 0)
    _has_ops = (_wins_h + _losses_h) > 0
    _wr_pct = round((_wins_h / (_wins_h + _losses_h)) * 100.0, 1) if _has_ops else 0.0

    _init_json = _json_vx.dumps({
        "candles": _vx_candles,
        "vols": _vx_vols[-22:],
        "ticks": _vx_ticks,
        "sparks": _vx_sparks,
        "hasOps": _has_ops,
        "wins": _wins_h,
        "losses": _losses_h,
        "wr": _wr_pct,
    })

    components.html(
        f"""
        <!doctype html>
        <html><head><meta charset="utf-8"/>
        <style>
          *{{box-sizing:border-box;margin:0;padding:0;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;}}
          html,body{{background:transparent;color:#F3F5EF;overflow:hidden;}}
          .monitor{{
            border-radius:18px;padding:16px 18px 15px 18px;
            background:
              radial-gradient(ellipse at 50% -15%, rgba(184,255,60,0.08) 0%, transparent 48%),
              #040504;
            border:1px solid rgba(255,255,255,0.075);
            box-shadow:0 26px 65px rgba(0,0,0,0.92), inset 0 1px 0 rgba(255,255,255,0.05);
          }}
          .top-row{{
            display:flex;justify-content:space-between;align-items:flex-end;margin-bottom:8px;
          }}
          .lbl{{font-size:10.5px;color:#737D6C;font-weight:700;letter-spacing:0.05em;text-transform:uppercase;display:flex;align-items:center;gap:8px;}}
          .live-dot{{color:#B8FF3C;font-size:9.5px;font-weight:800;letter-spacing:0.06em;}}
          @keyframes atlasB{{0%,100%{{transform:scale(0.92);}}50%{{transform:scale(1.1);}}}}
          .px-line{{display:flex;align-items:baseline;gap:10px;margin-top:2px;}}
          .px{{font-size:30px;font-weight:700;letter-spacing:-0.03em;color:#F6F9F2;}}
          .chg{{font-size:11px;font-weight:800;padding:2px 8px;border-radius:999px;}}
          .up{{color:#B8FF3C;background:rgba(184,255,60,0.11);border:1px solid rgba(184,255,60,0.26);}}
          .dn{{color:#FB7185;background:rgba(244,63,94,0.12);border:1px solid rgba(244,63,94,0.26);}}
          .tfs{{display:flex;gap:5px;align-items:center;}}
          .tf{{
            font-size:10px;font-weight:700;padding:4px 10px;border-radius:999px;cursor:pointer;
            background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.07);color:#86907E;
          }}
          .tf.on{{background:#F3F5EF;color:#050605;border-color:#F3F5EF;}}
          .chart-box{{position:relative;width:100%;height:268px;}}
          #tip{{
            display:none;position:absolute;top:6px;left:8px;pointer-events:none;
            background:rgba(8,10,8,0.94);border:1px solid rgba(184,255,60,0.3);
            border-radius:8px;padding:4px 9px;font-size:10px;color:#E7EFE0;
          }}
          /* Bright white pill slider directly under hero chart (exact photo detail) */
          .slider{{margin:8px 0 14px 0;height:4px;border-radius:999px;background:rgba(255,255,255,0.06);position:relative;}}
          .thumb{{position:absolute;left:36%;width:28%;height:100%;border-radius:999px;background:#F3F5EF;box-shadow:0 0 12px rgba(243,245,239,0.55);}}

          /* Exact 4-column lower deck from the monitor photo */
          .deck{{display:grid;grid-template-columns:1.12fr 1fr 1.05fr 0.98fr;gap:11px;}}
          .col-stack{{display:flex;flex-direction:column;gap:9px;}}
          .card{{
            background:#0A0C09;border:1px solid rgba(255,255,255,0.06);
            border-radius:12px;padding:11px 12px;overflow:hidden;
          }}
          .ct{{font-size:10px;color:#737D6C;font-weight:700;display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;}}
          .ac-row{{display:flex;justify-content:space-between;align-items:center;}}
          .ac-l{{display:flex;align-items:center;gap:7px;font-size:11.5px;font-weight:700;color:#EEF2EA;}}
          .ico{{width:20px;height:20px;border-radius:5px;background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.09);color:#B8FF3C;font-size:9.5px;font-weight:800;display:inline-flex;align-items:center;justify-content:center;}}
          .ac-px{{font-size:14px;font-weight:700;color:#F3F5EF;margin-top:2px;letter-spacing:-0.02em;}}
          .kv{{font-size:19px;font-weight:700;color:#F3F5EF;letter-spacing:-0.02em;}}
          .gwrap{{display:flex;flex-direction:column;align-items:center;justify-content:center;}}
          .gpct{{font-size:20px;font-weight:800;color:#F3F5EF;margin-top:-22px;letter-spacing:-0.02em;}}
          .gsub{{font-size:9.5px;color:#737D6C;font-weight:600;margin-top:2px;}}
          .hl2{{display:grid;grid-template-columns:1fr 1fr;gap:7px;width:100%;margin-top:12px;}}
          .hp{{background:rgba(255,255,255,0.025);border:1px solid rgba(255,255,255,0.055);border-radius:8px;padding:6px 7px;text-align:center;}}
          .hpl{{font-size:9px;color:#6E7867;font-weight:600;}}
          .hpv{{font-size:11px;color:#EBF2E4;font-weight:700;margin-top:2px;}}
          .wrow{{display:flex;justify-content:space-between;align-items:center;padding:8px 0;border-bottom:1px solid rgba(255,255,255,0.048);cursor:pointer;}}
          .wrow:last-child{{border-bottom:none;padding-bottom:2px;}}
          .wrow:hover{{opacity:0.9;}}
          .wl{{display:flex;align-items:center;gap:8px;}}
          .ws{{font-size:11.2px;font-weight:700;color:#EEF2EA;}}
          .wn{{font-size:9px;color:#687260;}}
          .wr{{text-align:right;}}
          .wp{{font-size:11.2px;font-weight:700;color:#F3F5EF;}}
        </style></head><body>
        <div class="monitor">
          <!-- TOP: FULL-WIDTH JAPANESE CANDLESTICK CHART -->
          <div class="top-row">
            <div>
              <div class="lbl"><span style="width:14px;height:14px;border-radius:50%;display:inline-block;background:radial-gradient(circle at 32% 30%,#E0F2FE,#38BDF8 45%,#0369A1);box-shadow:0 0 10px rgba(56,189,248,0.65);animation:atlasB 2.4s ease-in-out infinite;"></span> <span id="sym_title">BTC / USDT</span> <span class="live-dot" id="feed_lbl">● CONECTANDO...</span></div>
              <div class="px-line">
                <span class="px" id="main_px">—</span>
                <span class="chg up" id="main_chg">+0.00%</span>
              </div>
            </div>
            <div class="tfs" id="tfs">
              <span class="tf" data-tf="15m">15m</span>
              <span class="tf on" data-tf="1h">1H</span>
              <span class="tf" data-tf="4h">4H</span>
              <span class="tf" data-tf="1d">1D</span>
            </div>
          </div>

          <div class="chart-box">
            <canvas id="jc" width="1120" height="268" style="width:100%;height:268px;display:block;"></canvas>
            <div id="tip"></div>
          </div>
          <div class="slider"><div class="thumb"></div></div>

          <!-- BOTTOM: EXACT 4-COLUMN DECK FROM THE PHOTO -->
          <div class="deck">
            <!-- Col 1: 3 stacked asset sparkline cards -->
            <div class="col-stack">
              <div class="card">
                <div class="ac-row"><span class="ac-l"><span class="ico">E</span> ETH</span><span id="c_eth" class="chg up">+0%</span></div>
                <div class="ac-px" id="p_eth">—</div>
                <canvas id="sp_eth" width="220" height="28" style="width:100%;height:26px;margin-top:3px;"></canvas>
              </div>
              <div class="card">
                <div class="ac-row"><span class="ac-l"><span class="ico">S</span> SOL</span><span id="c_sol" class="chg up">+0%</span></div>
                <div class="ac-px" id="p_sol">—</div>
                <canvas id="sp_sol" width="220" height="28" style="width:100%;height:26px;margin-top:3px;"></canvas>
              </div>
              <div class="card">
                <div class="ac-row"><span class="ac-l"><span class="ico">X</span> XRP</span><span id="c_xrp" class="chg up">+0%</span></div>
                <div class="ac-px" id="p_xrp">—</div>
                <canvas id="sp_xrp" width="220" height="28" style="width:100%;height:26px;margin-top:3px;"></canvas>
              </div>
            </div>

            <!-- Col 2: Volume bars + Volatility range wave -->
            <div class="col-stack">
              <div class="card" style="flex:1;">
                <div class="ct"><span>Volumen 24h</span><span style="color:#B8FF3C;">LIVE</span></div>
                <div class="kv" id="v_kpi">—</div>
                <canvas id="vbars" width="220" height="72" style="width:100%;height:70px;margin-top:6px;display:block;"></canvas>
              </div>
              <div class="card" style="flex:1;">
                <div class="ct"><span>Rango 24h</span><span>Máx–Mín</span></div>
                <div class="kv" id="r_kpi">—</div>
                <canvas id="sp_bnb" width="220" height="50" style="width:100%;height:48px;margin-top:6px;display:block;"></canvas>
              </div>
            </div>

            <!-- Col 3: Double-arc radial gauge + 2 mini boxes -->
            <div class="card" style="display:flex;flex-direction:column;justify-content:space-between;">
              <div class="ct"><span id="g_title">Posición 24h</span><span style="color:#B8FF3C;">●</span></div>
              <div class="gwrap">
                <canvas id="gauge" width="200" height="112" style="width:190px;height:106px;display:block;"></canvas>
                <div class="gpct" id="g_pct">50.0%</div>
                <div class="gsub" id="g_sub">Precio vs rango 24h</div>
                <div class="hl2">
                  <div class="hp"><div class="hpl" id="g_ll">Mín 24h</div><div class="hpv" id="g_lv">—</div></div>
                  <div class="hp"><div class="hpl" id="g_rl">Máx 24h</div><div class="hpv" id="g_rv">—</div></div>
                </div>
              </div>
            </div>

            <!-- Col 4: Watchlist -->
            <div class="card">
              <div class="ct"><span>Watchlist</span><span>24H</span></div>
              <div id="wlist"></div>
            </div>
          </div>
        </div>

        <script>
          (function(){{
            const INIT = {_init_json};
            const HOSTS = ["https://data-api.binance.vision", "https://api.binance.com"];
            const SYMS = [
              {{sym:"BTCUSDT", short:"BTC", name:"Bitcoin", dec:2, ico:"₿"}},
              {{sym:"ETHUSDT", short:"ETH", name:"Ethereum", dec:2, ico:"E"}},
              {{sym:"SOLUSDT", short:"SOL", name:"Solana", dec:2, ico:"S"}},
              {{sym:"BNBUSDT", short:"BNB", name:"BNB Chain", dec:2, ico:"B"}},
              {{sym:"XRPUSDT", short:"XRP", name:"Ripple", dec:4, ico:"X"}}
            ];
            let activeSym = "BTCUSDT", activeTf = "1h";
            let candles = INIT.candles || [], vols = INIT.vols || [], ticks = INIT.ticks || {{}}, sparks = INIT.sparks || {{}};
            const fmtP = (v, d=2) => (v > 0 ? "$" + v.toLocaleString("en-US", {{minimumFractionDigits:d, maximumFractionDigits:d}}) : "—");
            const fmtB = v => (v >= 1e9 ? "$" + (v/1e9).toFixed(2) + "B" : (v >= 1e6 ? "$" + (v/1e6).toFixed(1) + "M" : "—"));
            const metaOf = s => SYMS.find(x => x.sym === s) || SYMS[0];

            async function bFetch(p) {{
              for (const h of HOSTS) {{
                try {{ const r = await fetch(h + p, {{cache:"no-store"}}); if (r.ok) return await r.json(); }} catch(e) {{}}
              }}
              return null;
            }}

            function fit4K(el) {{
              const rect = el.getBoundingClientRect();
              const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
              const w = Math.max(60, Math.round(rect.width));
              const h = Math.max(24, Math.round(rect.height));
              if (el.width !== Math.round(w * dpr) || el.height !== Math.round(h * dpr)) {{
                el.width = Math.round(w * dpr);
                el.height = Math.round(h * dpr);
              }}
              const ctx = el.getContext("2d");
              ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
              ctx.imageSmoothingEnabled = true;
              ctx.imageSmoothingQuality = "high";
              return {{ ctx, W: w, H: h }};
            }}

            function drawCandles(hi) {{
              const cv = document.getElementById("jc");
              const {{ ctx, W, H }} = fit4K(cv);
              const pL = 8, pR = 76, pT = 14, pB = 22;
              const pW = W - pL - pR, pH = H - pT - pB;
              ctx.clearRect(0, 0, W, H);
              if (!candles.length) return;
              let mn = Infinity, mx = -Infinity;
              candles.forEach(d => {{ if(d[2] < mn) mn = d[2]; if(d[3] > mx) mx = d[3]; }});
              const rng = Math.max(1e-6, mx - mn), sy = v => pT + (1 - (v - mn) / rng) * pH;
              const meta = metaOf(activeSym);

              // ZERO vertical stripes — ONLY whisper-thin horizontal price lines
              ctx.save(); ctx.strokeStyle = "rgba(255,255,255,0.045)"; ctx.setLineDash([3, 6]);
              ctx.fillStyle = "#687260"; ctx.font = "600 9.5px Inter,sans-serif";
              for (let i = 0; i <= 4; i++) {{
                const y = pT + (pH * i) / 4, val = mx - (rng * i) / 4;
                ctx.beginPath(); ctx.moveTo(pL, y); ctx.lineTo(W - pR, y); ctx.stroke();
                ctx.fillText(val.toLocaleString("en-US", {{maximumFractionDigits: meta.dec === 4 ? 4 : 0}}), W - pR + 8, y + 3);
              }}
              ctx.restore();

              const cw = pW / candles.length, bw = Math.max(4, Math.min(12, cw * 0.56));
              candles.forEach((d, i) => {{
                const [o, c, l, h] = d, x = pL + i * cw + cw * 0.5, bull = c >= o;
                const col = bull ? "#B8FF3C" : "#F43F5E";
                ctx.strokeStyle = col; ctx.lineWidth = hi === i ? 2 : 1.3;
                ctx.beginPath(); ctx.moveTo(x, sy(h)); ctx.lineTo(x, sy(l)); ctx.stroke();
                const y1 = sy(Math.max(o, c)), y2 = sy(Math.min(o, c));
                ctx.fillStyle = bull ? (hi === i ? "#DBFF8A" : "#B8FF3C") : (hi === i ? "#FB7185" : "#E11D48");
                ctx.beginPath(); ctx.roundRect(x - bw/2, y1, bw, Math.max(2.5, y2 - y1), 1.8); ctx.fill();
              }});

              const lc = candles[candles.length - 1][1], ly = sy(lc);
              ctx.save(); ctx.setLineDash([4, 4]); ctx.strokeStyle = "rgba(184,255,60,0.45)";
              ctx.beginPath(); ctx.moveTo(pL, ly); ctx.lineTo(W - pR, ly); ctx.stroke(); ctx.restore();
              ctx.fillStyle = "#F3F5EF"; ctx.beginPath(); ctx.roundRect(W - pR + 4, ly - 9, 68, 18, 5); ctx.fill();
              ctx.fillStyle = "#050605"; ctx.font = "bold 10px Inter,sans-serif";
              ctx.fillText(lc.toLocaleString("en-US", {{maximumFractionDigits: meta.dec === 4 ? 4 : 1}}), W - pR + 8, ly + 3.5);

              ctx.fillStyle = "#5F6858"; ctx.font = "600 9px Inter,sans-serif";
              const st = Math.max(1, Math.floor(candles.length / 6));
              for (let i = 0; i < candles.length; i += st) ctx.fillText(candles[i][4] || "", pL + i * cw + cw * 0.5 - 18, H - 5);
            }}

            function drawSpark(id, arr, bull) {{
              const el = document.getElementById(id); if (!el || !arr || arr.length < 2) return;
              const {{ ctx: c, W: w, H: h }} = fit4K(el); c.clearRect(0, 0, w, h);
              const mn = Math.min(...arr), mx = Math.max(...arr), r = Math.max(1e-6, mx - mn);
              c.beginPath();
              arr.forEach((v, i) => {{ const x = (i / (arr.length - 1)) * w, y = h - 3 - ((v - mn) / r) * (h - 6); i === 0 ? c.moveTo(x, y) : c.lineTo(x, y); }});
              const col = bull ? "#B8FF3C" : "#F43F5E";
              c.strokeStyle = col; c.lineWidth = 1.7; c.stroke();
              c.lineTo(w, h); c.lineTo(0, h); c.closePath();
              const g = c.createLinearGradient(0, 0, 0, h);
              g.addColorStop(0, bull ? "rgba(184,255,60,0.18)" : "rgba(244,63,94,0.18)"); g.addColorStop(1, "rgba(0,0,0,0)");
              c.fillStyle = g; c.fill();
            }}

            function drawBars() {{
              const vb = document.getElementById("vbars"); if (!vb || !vols.length) return;
              const {{ ctx: c, W: w, H: h }} = fit4K(vb); c.clearRect(0, 0, w, h);
              const mx = Math.max(...vols, 1e-6), bw = w / vols.length;
              vols.forEach((v, i) => {{
                const bh = Math.max(4, (v / mx) * (h - 8));
                c.fillStyle = i >= vols.length - 4 ? "#B8FF3C" : "rgba(255,255,255,0.15)";
                c.beginPath(); c.roundRect(i * bw + 1.5, h - bh, Math.max(3, bw - 3.5), bh, 1.5); c.fill();
              }});
            }}

            function drawGauge(pct) {{
              const gv = document.getElementById("gauge"); if (!gv) return;
              const {{ ctx: c, W: w, H: h }} = fit4K(gv); c.clearRect(0, 0, w, h);
              const cx = w / 2, cy = h - 10, rOut = Math.min(cx - 10, h - 18), rIn = rOut - 13;
              const endA = Math.PI + (Math.max(0, Math.min(100, pct)) / 100) * Math.PI;
              c.lineCap = "round";
              c.beginPath(); c.arc(cx, cy, rOut, Math.PI, 2 * Math.PI); c.strokeStyle = "rgba(255,255,255,0.08)"; c.lineWidth = 2.8; c.stroke();
              c.beginPath(); c.arc(cx, cy, rOut, Math.PI, endA); c.strokeStyle = "#F3F5EF"; c.lineWidth = 2.8; c.stroke();
              c.beginPath(); c.arc(cx, cy, rIn, Math.PI, 2 * Math.PI); c.strokeStyle = "rgba(255,255,255,0.07)"; c.lineWidth = 8.5; c.stroke();
              c.beginPath(); c.arc(cx, cy, rIn, Math.PI, endA); c.strokeStyle = "#B8FF3C"; c.lineWidth = 8.5; c.stroke();
            }}

            function renderUI() {{
              const meta = metaOf(activeSym), tk = ticks[activeSym] || {{price:0, chg:0, high:0, low:0, qvol:0}};
              document.getElementById("sym_title").textContent = `${{meta.short}} / USDT`;
              document.getElementById("main_px").textContent = fmtP(tk.price, meta.dec);
              const ch = document.getElementById("main_chg");
              ch.textContent = `${{tk.chg>=0?'▲':'▼'}} ${{tk.chg>=0?'+':''}}${{tk.chg.toFixed(2)}}%`;
              ch.className = "chg " + (tk.chg >= 0 ? "up" : "dn");
              document.getElementById("feed_lbl").textContent = (candles.length && tk.price > 0) ? `● EN VIVO · ${{activeTf.toUpperCase()}}` : "● CONECTANDO...";
              document.getElementById("v_kpi").textContent = fmtB(tk.qvol);
              const rngP = tk.low > 0 ? ((tk.high - tk.low) / tk.low * 100) : 0;
              document.getElementById("r_kpi").textContent = rngP > 0 ? rngP.toFixed(2) + "%" : "—";

              [["eth","ETHUSDT",2],["sol","SOLUSDT",2],["xrp","XRPUSDT",4]].forEach(([k,s,d]) => {{
                const t = ticks[s] || {{price:0, chg:0}};
                document.getElementById("p_" + k).textContent = fmtP(t.price, d);
                const el = document.getElementById("c_" + k);
                el.textContent = `${{t.chg>=0?'+':''}}${{t.chg.toFixed(2)}}%`;
                el.className = "chg " + (t.chg >= 0 ? "up" : "dn");
                drawSpark("sp_" + k, sparks[s], t.chg >= 0);
              }});
              drawSpark("sp_bnb", sparks.BNBUSDT, (ticks.BNBUSDT?.chg || 0) >= 0);

              if (INIT.hasOps) {{
                document.getElementById("g_title").textContent = "Win Rate";
                document.getElementById("g_pct").textContent = INIT.wr.toFixed(1) + "%";
                document.getElementById("g_sub").textContent = "Sesión actual";
                document.getElementById("g_ll").textContent = "Ganadas"; document.getElementById("g_lv").textContent = String(INIT.wins);
                document.getElementById("g_rl").textContent = "Perdidas"; document.getElementById("g_rv").textContent = String(INIT.losses);
                drawGauge(INIT.wr);
              }} else {{
                const pos = (tk.high > tk.low && tk.price > 0) ? Math.max(0, Math.min(100, (tk.price - tk.low) / (tk.high - tk.low) * 100)) : 50;
                document.getElementById("g_title").textContent = "Posición 24h";
                document.getElementById("g_pct").textContent = pos.toFixed(1) + "%";
                document.getElementById("g_sub").textContent = `${{meta.short}} vs rango 24h`;
                document.getElementById("g_ll").textContent = "Mín 24h"; document.getElementById("g_lv").textContent = fmtP(tk.low, meta.dec === 4 ? 4 : 0);
                document.getElementById("g_rl").textContent = "Máx 24h"; document.getElementById("g_rv").textContent = fmtP(tk.high, meta.dec === 4 ? 4 : 0);
                drawGauge(pos);
              }}

              const wl = document.getElementById("wlist");
              wl.innerHTML = SYMS.map(m => {{
                const t = ticks[m.sym] || {{price:0, chg:0}}, bull = t.chg >= 0;
                return `<div class="wrow" data-sym="${{m.sym}}">
                  <div class="wl"><span class="ico">${{m.ico}}</span><div><div class="ws">${{m.short}}</div><div class="wn">${{m.name}}</div></div></div>
                  <div class="wr"><div class="wp">${{fmtP(t.price, m.dec === 4 ? 4 : 0)}}</div><div style="font-size:9.5px;font-weight:700;color:${{bull?'#B8FF3C':'#FB7185'}};">${{bull?'+':''}}${{t.chg.toFixed(2)}}%</div></div>
                </div>`;
              }}).join("");
              wl.querySelectorAll(".wrow").forEach(el => el.addEventListener("click", () => {{ activeSym = el.dataset.sym; loadCandles(); }}));

              drawCandles(-1);
              drawBars();
            }}

            async function loadCandles() {{
              const rk = await bFetch(`/api/v3/klines?symbol=${{activeSym}}&interval=${{activeTf}}&limit=60`);
              if (Array.isArray(rk) && rk.length) {{
                candles = rk.map(r => [parseFloat(r[1]), parseFloat(r[4]), parseFloat(r[3]), parseFloat(r[2]), new Date(r[0]).toISOString().slice(5, 16).replace("T", " ")]);
                vols = rk.slice(-22).map(r => parseFloat(r[5]));
                renderUI();
              }}
            }}

            async function refreshAll() {{
              const sp = encodeURIComponent(JSON.stringify(SYMS.map(s => s.sym)));
              const batch = await bFetch(`/api/v3/ticker/24hr?symbols=${{sp}}`);
              if (Array.isArray(batch)) batch.forEach(dj => {{
                ticks[dj.symbol] = {{price:parseFloat(dj.lastPrice||0), chg:parseFloat(dj.priceChangePercent||0), high:parseFloat(dj.highPrice||0), low:parseFloat(dj.lowPrice||0), qvol:parseFloat(dj.quoteVolume||0)}};
              }});
              await loadCandles();
              SYMS.forEach(async m => {{
                if (!sparks[m.sym] || sparks[m.sym].length < 2) {{
                  const rs = await bFetch(`/api/v3/klines?symbol=${{m.sym}}&interval=1h&limit=20`);
                  if (Array.isArray(rs)) {{ sparks[m.sym] = rs.map(r => parseFloat(r[4])); renderUI(); }}
                }}
              }});
            }}

            document.querySelectorAll("#tfs .tf").forEach(el => el.addEventListener("click", () => {{
              activeTf = el.dataset.tf;
              document.querySelectorAll("#tfs .tf").forEach(x => x.classList.toggle("on", x.dataset.tf === activeTf));
              loadCandles();
            }}));

            const jc = document.getElementById("jc"), tip = document.getElementById("tip");
            jc.addEventListener("mousemove", e => {{
              if (!candles.length) return;
              const r = jc.getBoundingClientRect(), x = e.clientX - r.left;
              const idx = Math.floor((x - 8) / ((r.width - 84) / candles.length));
              if (idx >= 0 && idx < candles.length) {{
                drawCandles(idx);
                const [o, c, l, h, dt] = candles[idx];
                tip.style.display = "block";
                tip.innerHTML = `<b style="color:${{c>=o?'#B8FF3C':'#FB7185'}}">${{dt}}</b> · O:$${{o.toFixed(2)}} · H:$${{h.toFixed(2)}} · L:$${{l.toFixed(2)}} · C:$${{c.toFixed(2)}}`;
              }}
            }});
            jc.addEventListener("mouseleave", () => {{ drawCandles(-1); tip.style.display = "none"; }});

            renderUI();
            refreshAll();
            window.addEventListener("resize", () => renderUI());
            setInterval(refreshAll, 12000);
          }})();
        </script>
        </body></html>
        """,
        height=690,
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
        _ids_local = {str(_b.get("id")) for _b in bots}
        for _pb in _load_bots_p(user["email"]):
            if str(_pb.get("id")) not in _ids_local:
                bots.append(_pb)
                _ids_local.add(str(_pb.get("id")))
    except Exception:
        _sync_bots = None

    def _persist_bots():
        if _sync_bots is not None:
            try:
                _sync_bots(user["email"], bots)
            except Exception:
                pass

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
    if not has_conn:
        for _bt in bots:
            if _bt.get("estado") == "En marcha" and _bt.get("exec") == "Autónomo":
                _bt["estado"] = "Detenido"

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
            st.session_state["bot_modal"] = "new"
    with h4:
        if st.button("BOT rápido", key="btn_bot_quick", use_container_width=True, type="primary"):
            st.session_state["bot_modal"] = "quick"
    with h5:
        with st.popover("⋮", use_container_width=True):
            if st.button("Detener todos", key="bots_stop_all", use_container_width=True):
                for _bt in bots:
                    if _bt.get("estado") == "En marcha":
                        _bt["estado"] = "Pausado"
                _persist_bots()
                st.rerun()
            if st.button("Activar todos", key="bots_start_all", use_container_width=True):
                for _bt in bots:
                    if _bt.get("estado") != "En marcha" and _bt.get("exec") != "Autónomo":
                        _bt["estado"] = "En marcha"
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
    _wage = _wstat.get("heartbeat_age_s") if isinstance(_wstat, dict) else None
    _wlabel = "activo" if (_wstat.get("running") and _wage is not None and _wage < 90) else "arrancando"
    st.caption(f"Trabajador en segundo plano: {_wlabel}. Tus BOTs siguen analizando señales aunque cierres esta pestaña, mientras el servidor esté despierto.")

    # KPI strip estilo BotsStrike: una sola tarjeta dividida en segmentos
    _n_run = sum(1 for b in bots if b.get("estado") == "En marcha")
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

    # Creation Panel (Video two-column modal style with live Resumen on right)
    modal_mode = st.session_state.get("bot_modal")
    if modal_mode in ("quick", "new"):
        st.markdown('<div class="bento-white-card" style="padding:16px 18px;margin:10px 0;">', unsafe_allow_html=True)
        mh1, mh2 = st.columns([0.86, 0.14])
        with mh1:
            st.markdown(f"**{'BOT rápido' if modal_mode=='quick' else 'Nuevo BOT'}**")
        with mh2:
            if st.button("Cerrar", key="bot_close_modal", use_container_width=True):
                st.session_state["bot_modal"] = None
                st.rerun()

        col_cfg, col_sum = st.columns([0.67, 0.33])
        _pairs_all = [
            "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
            "EURUSD-OTC", "GBPUSD-OTC", "USDJPY-OTC", "AUDUSD-OTC", "EURGBP-OTC",
        ]
        _strats = ["Rechazo OHLC v2", "Estallido de rango", "Extremos de fuerza", "Pulso de rango"]
        _brk_choices = [f"{b['alias']} ({b['broker']})" for b in conn_brokers] if has_conn else ["Sin broker conectado"]

        with col_cfg:
            st.caption("Mercado")
            c1, c2 = st.columns(2)
            with c1:
                b_pair = st.selectbox("Activo", _pairs_all, key="nb_pair")
                b_acct = st.radio("Cuenta", ["DEMO", "REAL"], horizontal=True, index=0 if mode_b == "DEMO" else 1, key="nb_acct")
            with c2:
                b_brk_sel = st.selectbox("Conexión", _brk_choices, key="nb_conn", disabled=not has_conn)
                b_exec = st.selectbox("Tipo de ejecución", ["Solo señales", "Autónomo"], key="nb_exec")

            st.caption("Estrategia y tiempo")
            c3, c4 = st.columns(2)
            with c3:
                b_strat = st.selectbox("Estrategia", _strats, key="nb_strat")
            with c4:
                b_tf = st.selectbox("Temporalidad", ["1 min", "2 min", "5 min", "15 min", "1H"], index=2, key="nb_tf")
                b_exp = st.selectbox("Vencimiento", ["1 min", "2 min", "5 min", "15 min", "30 min", "1 h"], index=2, key="nb_exp")

            st.caption("Importe y límites")
            c5, c6 = st.columns(2)
            with c5:
                _chip_cols = st.columns(5)
                for _ci, _cv in enumerate([1, 5, 10, 25, 50]):
                    with _chip_cols[_ci]:
                        if st.button(str(_cv), key=f"stake_chip_{_cv}", use_container_width=True):
                            st.session_state["nb_stake"] = float(_cv)
                            st.rerun()
                b_stake = st.number_input("Importe por operación (USD)", min_value=1.0, max_value=10000.0, value=5.0, step=1.0, key="nb_stake")
            with c6:
                b_maxloss = st.number_input("Pérdida máxima diaria (0 = sin límite)", min_value=0.0, max_value=50000.0, value=0.0, step=5.0, key="nb_maxloss")

            if modal_mode == "new":
                st.caption("Martingala")
                m1, m2, m3 = st.columns(3)
                with m1:
                    b_mg = st.selectbox("Modo", ["Desactivada", "Tras perder", "Tras ganar"], key="nb_mg")
                with m2:
                    b_mg_steps = st.number_input("Pasos máx.", min_value=0, max_value=10, value=2, step=1, key="nb_mg_s", disabled=(b_mg == "Desactivada"))
                with m3:
                    b_mg_mult = st.number_input("Multiplicador", min_value=1.2, max_value=4.0, value=2.0, step=0.1, key="nb_mg_m", disabled=(b_mg == "Desactivada"))
                b_name = st.text_input("Nombre del BOT", placeholder="Ej. Rechazo EURUSD 2m", key="nb_name")
                b_start_now = st.checkbox("Activar al crearlo", value=has_conn, disabled=not has_conn, key="nb_start")
            else:
                b_mg, b_mg_steps, b_mg_mult = "Desactivada", 0, 1.0
                b_exp = st.session_state.get("nb_exp", "5 min")
                b_name = f"{b_strat.split()[0]} · {b_pair}"
                b_start_now = has_conn

        with col_sum:
            st.markdown(
                f"""<div style="background:#080A08;border:1px solid rgba(255,255,255,0.08);border-radius:12px;padding:14px;">
                  <div style="font-size:0.84rem;font-weight:700;color:#F3F6EF;margin-bottom:10px;">Resumen</div>
                  <div style="font-size:0.80rem;line-height:2.0;color:#DCE4D5;">
                    <div style="display:flex;justify-content:space-between;"><span style="color:#7E8A75;">Activo</span><span>{b_pair}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#7E8A75;">Cuenta</span><span>{b_acct}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#7E8A75;">Conexión</span><span>{b_brk_sel}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#7E8A75;">Estrategia</span><span>{b_strat}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#7E8A75;">Temporalidad</span><span>{b_tf}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#7E8A75;">Vencimiento</span><span>{b_exp}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#7E8A75;">Importe</span><span>${b_stake:,.2f}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#7E8A75;">Pérdida máx.</span><span>{'Sin límite' if b_maxloss==0 else f'${b_maxloss:,.2f}'}</span></div>
                    <div style="display:flex;justify-content:space-between;"><span style="color:#7E8A75;">Martingala</span><span>{b_mg if b_mg=='Desactivada' else f'{b_mg_steps}x{b_mg_mult}'}</span></div>
                    <div style="font-size:0.72rem;color:#7E8A75;margin-top:8px;">{"Arranca en marcha al crearlo." if b_start_now else "Nace detenido: lo activas cuando quieras."}</div>
                  </div>
                </div>""",
                unsafe_allow_html=True,
            )
            st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
            _bcx1, _bcx2 = st.columns(2)
            with _bcx1:
                if st.button("Cancelar", use_container_width=True, key="nb_cancel"):
                    st.session_state["bot_modal"] = None
                    st.rerun()
            with _bcx2:
              if st.button("Crear BOT", type="primary", use_container_width=True, key="nb_create"):
                bots.append({
                    "id": f"bot_{len(bots)+1}_{b_pair}",
                    "nombre": (b_name.strip() or f"{b_strat} · {b_pair}"),
                    "par": b_pair,
                    "estrategia": b_strat,
                    "tf": b_tf,
                    "vencimiento": b_exp,
                    "cuenta": b_acct,
                    "stake": float(b_stake),
                    "maxloss": float(b_maxloss),
                    "exec": b_exec,
                    "mg": b_mg,
                    "mg_steps": int(b_mg_steps),
                    "mg_mult": float(b_mg_mult),
                    "estado": ("En marcha" if b_start_now else "Detenido"),
                    "broker": b_brk_sel,
                    "ops": 0,
                    "wr": None,
                    "pnl": 0.0,
                    "closes": [],
                    "last_signal": "—",
                    "last_check_ts": 0,
                })
                _persist_bots()
                st.session_state["bot_modal"] = None
                st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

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
            if len(_closes) >= 2:
                _mn, _mx = min(_closes), max(_closes)
                _rng = (_mx - _mn) or 1.0
                _pts = " ".join(f"{i * 100 / (len(_closes) - 1):.0f},{26 - (v - _mn) / _rng * 22:.0f}" for i, v in enumerate(_closes))
                _spark_col = "#4ADE80" if _closes[-1] >= _closes[0] else "#F87171"
                _spark = f'<svg width="110" height="28" viewBox="0 0 100 28" preserveAspectRatio="none"><polyline points="{_pts}" fill="none" stroke="{_spark_col}" stroke-width="2"/></svg>'
            else:
                _spark = '<span style="color:#5E6B7E;">—</span>'
            _ini_b = "".join(w[0].upper() for w in (bt.get("nombre") or "B").split()[:1]) or "B"
            _wr_v = float(bt.get('wr') or 0) if bt.get('wr') is not None else 0.0
            _last_sig = bt.get("last_signal") or "—"
            rc1, rc2, rc3 = st.columns([0.80, 0.11, 0.09])
            with rc1:
                st.markdown(
                    f"""<div style="display:grid;grid-template-columns:1.9fr 1.1fr 1.05fr 1.15fr 0.85fr 0.8fr 0.65fr;align-items:center;background:#0B0D0A;border:1px solid rgba(255,255,255,0.065);border-radius:10px;padding:10px 14px;font-size:0.82rem;">
                      <div style="display:flex;gap:9px;align-items:center;"><span style="width:30px;height:30px;border-radius:50%;background:#2A2118;color:#FBBF24;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:0.78rem;flex-shrink:0;">{_ini_b}</span><span><b style="color:#F3F6EF;">{bt['nombre']}</b><br/><span style="font-size:0.72rem;color:#737E6B;">{bt['par']} · {bt['broker']} <span style="font-size:0.62rem;font-weight:700;padding:1px 6px;border-radius:5px;background:rgba(184,255,60,0.14);color:#B8FF3C;">{bt['cuenta']}</span></span></span></div>
                      <div style="color:#DCE4D5;">{bt['estrategia']}<br/><span style="font-size:0.72rem;color:#737E6B;">{bt['tf']} · {bt.get('exec','')}</span></div>
                      <div><span style="font-weight:600;color:{st_col};">● {bt['estado']}</span><br/><span style="font-size:0.7rem;color:#737E6B;">{_last_sig}</span></div>
                      <div>{_spark}</div>
                      <div><span style="color:{'#4ADE80' if float(bt.get('pnl', 0) or 0) >= 0 else '#F87171'};font-weight:700;">{float(bt.get('pnl', 0) or 0):+.2f} USD</span><br/><span style="font-size:0.7rem;color:#737E6B;">{bt['ops']} ops</span></div>
                      <div><span style="color:#DCE4D5;font-weight:600;">{f"{bt['wr']:.1f} %" if bt.get('wr') is not None else "—"}</span><div style="height:4px;background:#22314A;border-radius:2px;margin-top:5px;width:64px;"><div style="height:4px;width:{_wr_v:.0f}%;background:#5EA0FF;border-radius:2px;"></div></div></div>
                      <div></div>
                    </div>""",
                    unsafe_allow_html=True,
                )
            with rc2:
                st.markdown('<div style="font-size:0.66rem;color:#737E6B;text-align:center;">Encendido</div>', unsafe_allow_html=True)
                _enc = bt["estado"] == "En marcha"
                _tg_disabled = (not has_conn and not _enc and bt.get("exec") == "Autónomo")
                _tg = st.toggle("Encendido", value=_enc, key=f"bt_tg_{idx_b}", disabled=_tg_disabled, label_visibility="collapsed")
                if _tg != _enc:
                    bots[idx_b]["estado"] = "En marcha" if _tg else "Pausado"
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


# --- VISTA: WALLET (v133, estilo BotsStrike) ---
if st.session_state["active_view"] == "wallet":
    _mode_w = st.session_state.get("broker_acct_mode", "DEMO")
    _ops_w = st.session_state.get("atlas_ops_log", [])
    _brk_w = st.session_state.get("atlas_brokers", [])
    _bots_w = st.session_state.get("atlas_bots_list", [])
    _ops_mode = [o for o in _ops_w if o.get("cuenta") == _mode_w]
    _pnl_w = sum(float(o.get("pnl", 0)) for o in _ops_mode)
    _gross_w = sum(float(o.get("pnl", 0)) for o in _ops_mode if float(o.get("pnl", 0)) > 0)
    _gross_l = abs(sum(float(o.get("pnl", 0)) for o in _ops_mode if float(o.get("pnl", 0)) < 0))
    _wins_w = sum(1 for o in _ops_mode if float(o.get("pnl", 0)) > 0)
    _loss_w = sum(1 for o in _ops_mode if float(o.get("pnl", 0)) < 0)
    _wr_w = (_wins_w / (_wins_w + _loss_w) * 100.0) if (_wins_w + _loss_w) > 0 else 0.0
    _conn_w = [b for b in _brk_w if b.get("status") == "Conectada"]
    _in_pos = sum(abs(float(o.get("monto", 0))) for o in _ops_mode if o.get("estado") in ("Abierta", "En curso"))
    _in_bots = float(st.session_state.get("pref_trade_amount", 0.0)) * max(0, len([b for b in _bots_w if b.get("estado") == "En marcha"]))

    # Donut ring math (100% honest real ratios)
    _tot_ring = max(1.0, abs(_pnl_w) + _gross_w + _gross_l)
    _c_circ = 2 * 3.14159 * 48
    if (_wins_w + _loss_w) == 0:
        _len_cyan = _c_circ * 0.45
        _len_green = _c_circ * 0.30
        _len_pink = _c_circ * 0.25
    else:
        _len_cyan = max(6.0, _c_circ * (abs(_pnl_w) / _tot_ring))
        _len_green = max(6.0, _c_circ * (_gross_w / _tot_ring))
        _len_pink = max(6.0, _c_circ - _len_cyan - _len_green)

    # Sparkline bars from real ops (or calm baseline)
    _last_ops = list(reversed(_ops_mode))[-7:]
    _max_abs = max([abs(float(o.get("pnl", 0))) for o in _last_ops] + [1.0])
    _mini_bars = ""
    if _last_ops:
        for _o in _last_ops:
            _bh = max(18, round(abs(float(_o.get("pnl", 0))) / _max_abs * 100))
            _mini_bars += f'<span style="width:4px;height:{_bh}%;background:rgba(255,255,255,0.68);border-radius:3px;"></span>'
    else:
        for _bh in [22, 34, 28, 42, 38, 52, 60]:
            _mini_bars += f'<span style="width:4px;height:{_bh}%;background:rgba(255,255,255,0.28);border-radius:3px;"></span>'

    # SVG line chart points from real cumulative PnL
    _cum = []
    _acc = 0.0
    for _o in _ops_mode[-12:]:
        _acc += float(_o.get("pnl", 0))
        _cum.append(_acc)
    if len(_cum) < 2:
        _cum = [0, 0, 0, 0, 0, 0, 0]
    _mn, _mx = min(_cum), max(_cum)
    _span = (_mx - _mn) if (_mx - _mn) > 0 else 1.0
    _pts_svg = []
    for _i, _v in enumerate(_cum):
        _px = 12 + (_i / max(1, len(_cum) - 1)) * 396
        _py = 94 - ((_v - _mn) / _span) * 68
        _pts_svg.append(f"{_px:.1f},{_py:.1f}")
    _poly_line = " ".join(_pts_svg)
    _poly_area = f"12,108 {_poly_line} 408,108"

    # Bots cards (real bots or connected brokers, honest fallback)
    _bot_cards_html = ""
    if _bots_w:
        for _bi, _bt in enumerate(_bots_w[:3]):
            _is_hi = (_bi == 1)
            _cls = "ab-bot-hi" if _is_hi else "ab-bot-row"
            _bname = _bt.get("nombre", "BOT ATLAS")
            _basset = _bt.get("activo", "BTC-USDT")
            _bstate = _bt.get("estado", "Detenido")
            _bcol = "#4ADE80" if _bstate == "En marcha" else "#F472B6"
            _bot_cards_html += (
                f'<div class="{_cls}">'
                f'<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:6px;">'
                f'<div style="display:flex;align-items:center;gap:9px;">'
                f'<span style="width:28px;height:28px;border-radius:8px;background:rgba(255,255,255,0.12);display:flex;align-items:center;justify-content:center;font-size:0.78rem;font-weight:800;color:#FFF;">◈</span>'
                f'<div><div style="font-size:0.86rem;font-weight:700;color:#FFF;">{_basset}</div>'
                f'<div style="font-size:0.68rem;color:rgba(226,232,240,0.68);">{_bname}</div></div></div>'
                f'<span style="font-size:0.74rem;font-weight:700;color:{_bcol};">{_bstate}</span></div>'
                f'<div style="display:flex;justify-content:space-between;font-size:0.74rem;color:rgba(226,232,240,0.75);">'
                f'<span>Modo <b>{_mode_w}</b></span><span>Ops <b>{len(_ops_mode)}</b></span></div></div>'
            )
    else:
        for _bi, (_bpair, _bdesc, _bico, _bbg, _bhi) in enumerate([
            ("BTC - USDT", "Spot · Live Feed", "₿", "#5B6478", False),
            ("ETH - USDT", "Confluencia Multi-TF", "◆", "#F07167", True),
            ("EUR - USD", "OTC · Worker 24/7", "€", "#3B82F6", False),
        ]):
            _cls = "ab-bot-hi" if _bhi else "ab-bot-row"
            _bot_cards_html += (
                f'<div class="{_cls}">'
                f'<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:6px;">'
                f'<div style="display:flex;align-items:center;gap:9px;">'
                f'<span style="width:28px;height:28px;border-radius:8px;background:{_bbg};display:flex;align-items:center;justify-content:center;font-size:0.82rem;font-weight:800;color:#FFF;">{_bico}</span>'
                f'<div><div style="font-size:0.86rem;font-weight:700;color:#FFF;">{_bpair}</div>'
                f'<div style="font-size:0.68rem;color:rgba(226,232,240,0.68);">{_bdesc}</div></div></div>'
                f'<span style="font-size:0.78rem;font-weight:700;color:{"#F472B6" if _bhi else "#94A3B8"};">${_pnl_w:+.2f}</span></div>'
                f'<div style="display:flex;justify-content:space-between;font-size:0.72rem;color:rgba(226,232,240,0.72);">'
                f'<span>Amount <b style="color:#FFF;">{float(st.session_state.get("pref_trade_amount", 10.0)):.2f}</b></span>'
                f'<span>P&L <b style="color:{"#34D399" if _pnl_w>=0 else "#F472B6"};">{_wr_w:.1f}%</b></span></div></div>'
            )

    _tf_w = st.session_state.get("wal_tf_sel", "Week")

    st.markdown(
        """
        <style>
        @keyframes abFadeUp {
            from { opacity: 0; transform: translateY(10px); }
            to { opacity: 1; transform: translateY(0); }
        }
        @keyframes abDraw {
            from { stroke-dashoffset: 600; }
            to { stroke-dashoffset: 0; }
        }
        .ab-shell {
            background: linear-gradient(145deg, #1E2438 0%, #161B2B 100%);
            border: 1px solid rgba(255,255,255,0.09);
            border-radius: 26px;
            padding: 22px 24px 24px 24px;
            box-shadow: 0 24px 60px rgba(0,0,0,0.55);
            animation: abFadeUp 0.35s ease-out both;
        }
        .ab-hero-pink {
            background: linear-gradient(135deg, #433B57 0%, #7C3565 42%, #D63C82 88%, #EC4899 100%);
            border-radius: 20px;
            padding: 20px 22px;
            color: #FFFFFF;
            box-shadow: 0 18px 40px rgba(236,72,153,0.22);
            position: relative;
            overflow: hidden;
        }
        .ab-hero-pink::after {
            content: "";
            position: absolute; top: -40%; right: -20%; width: 70%; height: 140%;
            background: radial-gradient(circle, rgba(255,255,255,0.22) 0%, transparent 65%);
            pointer-events: none;
        }
        .ab-bot-row {
            background: rgba(30, 38, 58, 0.56);
            border: 1px solid rgba(255,255,255,0.07);
            border-radius: 14px;
            padding: 12px 14px;
            margin-bottom: 10px;
            transition: transform 0.16s ease, border-color 0.16s ease;
        }
        .ab-bot-row:hover { transform: translateY(-2px); border-color: rgba(34,211,238,0.38); }
        .ab-bot-hi {
            background: linear-gradient(135deg, rgba(64, 72, 102, 0.88) 0%, rgba(44, 52, 78, 0.94) 100%);
            border: 1px solid rgba(255,255,255,0.18);
            border-radius: 16px;
            padding: 14px 16px;
            margin-bottom: 10px;
            box-shadow: 0 16px 36px rgba(0,0,0,0.42);
            transform: scale(1.015);
        }
        .ab-slider-track {
            position: relative; height: 16px; border-radius: 4px;
            background: rgba(255,255,255,0.06);
            border: 1px solid rgba(255,255,255,0.08);
            overflow: hidden; margin: 10px 0 8px 0;
        }
        .ab-slider-long {
            position: absolute; left: 36%; width: 26%; top: 0; bottom: 0;
            background: linear-gradient(90deg, #8B5CF6 0%, #22D3EE 45%, #10B981 100%);
            display: flex; align-items: center; justify-content: flex-end; padding-right: 6px;
            font-size: 0.68rem; font-weight: 700; color: #022C22;
        }
        .ab-slider-short {
            position: absolute; left: 46%; width: 24%; top: 0; bottom: 0;
            background: linear-gradient(90deg, #6366F1 0%, #A855F7 50%, #EC4899 100%);
            display: flex; align-items: center; justify-content: flex-end; padding-right: 6px;
            font-size: 0.68rem; font-weight: 700; color: #FFFFFF;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # Top controls row (DEMO/REAL + add connection)
    _wc_top1, _wc_top2, _wc_top3, _wc_top4 = st.columns([0.46, 0.14, 0.14, 0.26], vertical_alignment="center")
    with _wc_top1:
        st.markdown('<div style="display:flex;align-items:center;gap:10px;"><span style="font-size:1.15rem;font-weight:800;color:#F8FAFC;letter-spacing:-0.02em;">Atlas<span style="color:#60A5FA;">Wallet</span></span><span style="font-size:0.74rem;color:#94A3B8;">'+_mode_w+' · '+str(len(_conn_w))+' conectada(s)</span></div>', unsafe_allow_html=True)
    with _wc_top2:
        if st.button("DEMO", key="wal_mode_demo", use_container_width=True, type="primary" if _mode_w == "DEMO" else "secondary"):
            st.session_state["broker_acct_mode"] = "DEMO"; st.rerun()
    with _wc_top3:
        if st.button("REAL", key="wal_mode_real", use_container_width=True, type="primary" if _mode_w == "REAL" else "secondary"):
            st.session_state["broker_acct_mode"] = "REAL"; st.rerun()
    with _wc_top4:
        if st.button("+ Añadir conexión", key="wal_add_conn", use_container_width=True):
            st.session_state["active_view"] = "settings"; st.session_state["cfg_active_tab"] = "Brokers"; st.rerun()

    st.markdown('<div class="ab-shell">', unsafe_allow_html=True)

    # TOP ROW: Pink Hero Card | Donut Ring | Timeframe + KPIs + Area Line Chart
    _tr1, _tr2, _tr3 = st.columns([0.36, 0.24, 0.40], gap="medium")
    with _tr1:
        st.markdown(
            f"""<div class="ab-hero-pink">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;">
                <div>
                  <div style="font-size:0.78rem;color:rgba(255,255,255,0.78);font-weight:500;">Total ({_mode_w})</div>
                  <div style="display:flex;align-items:baseline;gap:10px;margin-top:2px;">
                    <span style="font-size:2.1rem;font-weight:800;letter-spacing:-0.03em;">${_pnl_w:+,.2f}</span>
                    <span style="font-size:0.76rem;font-weight:700;background:rgba(255,255,255,0.16);padding:2px 8px;border-radius:999px;">{"↑" if _pnl_w>=0 else "↓"} {_wr_w:.1f}%</span>
                  </div>
                </div>
                <div style="display:flex;gap:3px;align-items:flex-end;height:30px;">{_mini_bars}</div>
              </div>
              <div style="font-size:0.74rem;color:rgba(255,255,255,0.75);margin:14px 0 12px 0;">Atlas Cloud · {len(_conn_w)} de {len(_brk_w)} brokers conectados</div>
              <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;border-top:1px solid rgba(255,255,255,0.18);padding-top:12px;">
                <div><div style="font-size:0.68rem;color:rgba(255,255,255,0.72);">Available</div><div style="font-size:0.96rem;font-weight:700;">${_pnl_w:,.2f}</div></div>
                <div><div style="font-size:0.68rem;color:rgba(255,255,255,0.72);">In Bots</div><div style="font-size:0.96rem;font-weight:700;">${_in_bots:,.2f}</div></div>
                <div><div style="font-size:0.68rem;color:rgba(255,255,255,0.72);">In positions</div><div style="font-size:0.96rem;font-weight:700;">${_in_pos:,.2f}</div></div>
              </div>
            </div>""",
            unsafe_allow_html=True,
        )

    with _tr2:
        st.markdown(
            f"""<div style="display:flex;align-items:center;justify-content:center;gap:14px;height:100%;padding:8px 0;">
              <div style="position:relative;width:136px;height:136px;flex-shrink:0;">
                <svg viewBox="0 0 120 120" width="136" height="136" style="transform:rotate(-90deg);">
                  <circle cx="60" cy="60" r="48" fill="none" stroke="rgba(255,255,255,0.06)" stroke-width="8"/>
                  <circle cx="60" cy="60" r="48" fill="none" stroke="#22D3EE" stroke-width="8" stroke-linecap="round"
                    stroke-dasharray="{_len_cyan:.1f} {_c_circ:.1f}" stroke-dashoffset="0"/>
                  <circle cx="60" cy="60" r="48" fill="none" stroke="#10B981" stroke-width="8" stroke-linecap="round"
                    stroke-dasharray="{_len_green:.1f} {_c_circ:.1f}" stroke-dashoffset="-{_len_cyan:.1f}"/>
                  <circle cx="60" cy="60" r="48" fill="none" stroke="#EC4899" stroke-width="8" stroke-linecap="round"
                    stroke-dasharray="{_len_pink:.1f} {_c_circ:.1f}" stroke-dashoffset="-{_len_cyan+_len_green:.1f}"/>
                </svg>
                <div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;">
                  <div style="font-size:0.70rem;color:#94A3B8;"><span style="color:#22D3EE;">●</span> ${_pnl_w:,.0f} <span style="font-size:0.62rem;">Net</span></div>
                  <div style="font-size:0.70rem;color:#94A3B8;margin:2px 0;"><span style="color:#10B981;">●</span> ${_gross_w:,.0f} <span style="font-size:0.62rem;">Profit</span></div>
                  <div style="font-size:0.70rem;color:#94A3B8;"><span style="color:#EC4899;">●</span> ${_gross_l:,.0f} <span style="font-size:0.62rem;">Loss</span></div>
                </div>
              </div>
            </div>""",
            unsafe_allow_html=True,
        )

    with _tr3:
        _tf_btns = ["Day", "Week", "Month", "Year"]
        _tf_cols = st.columns(4)
        for _ti, _tv in enumerate(_tf_btns):
            with _tf_cols[_ti]:
                if st.button(_tv, key=f"ab_tf_{_tv}", use_container_width=True, type="primary" if _tf_w == _tv else "secondary"):
                    st.session_state["wal_tf_sel"] = _tv; st.rerun()
        st.markdown(
            f"""<div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:8px;">
              <div>
                <div style="font-size:0.72rem;color:#94A3B8;">Bot Profit</div>
                <div style="font-size:1.75rem;font-weight:800;color:#F8FAFC;line-height:1.1;">{_wr_w:+.1f} <span style="font-size:0.95rem;color:#94A3B8;">%</span></div>
                <div style="font-size:0.72rem;color:#94A3B8;margin-top:2px;">{_gross_w:,.2f} USDT</div>
              </div>
              <div style="border-left:1px solid rgba(255,255,255,0.08);padding-left:12px;">
                <div style="font-size:0.72rem;color:#94A3B8;">Operaciones</div>
                <div style="font-size:1.75rem;font-weight:800;color:#F8FAFC;line-height:1.1;">{len(_ops_mode)} <span style="font-size:0.95rem;color:#94A3B8;">ops</span></div>
                <div style="font-size:0.72rem;color:#94A3B8;margin-top:2px;">{_wins_w}W · {_loss_w}L</div>
              </div>
            </div>""",
            unsafe_allow_html=True,
        )

    # BOTTOM ROW: Bots Card List | Equity Area Chart + Long/Short Range Bars
    _br1, _br2 = st.columns([0.36, 0.64], gap="large")
    with _br1:
        _bh1, _bh2 = st.columns([0.65, 0.35], vertical_alignment="center")
        with _bh1:
            st.markdown('<div style="font-size:1.05rem;font-weight:700;color:#F8FAFC;">Bots</div>', unsafe_allow_html=True)
        with _bh2:
            if st.button("Add +", key="ab_add_bot", use_container_width=True):
                st.session_state["active_view"] = "bots"; st.rerun()
        st.markdown(_bot_cards_html, unsafe_allow_html=True)

    with _br2:
        _br2_html = (
            f'<div style="margin-top:4px;">'
            f'<svg viewBox="0 0 420 116" width="100%" style="display:block;">'
            f'<defs><linearGradient id="abAreaGrad" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0%" stop-color="#3B82F6" stop-opacity="0.34"/>'
            f'<stop offset="100%" stop-color="#3B82F6" stop-opacity="0.0"/>'
            f'</linearGradient></defs>'
            f'<line x1="12" y1="26" x2="408" y2="26" stroke="rgba(255,255,255,0.06)" stroke-width="1"/>'
            f'<line x1="12" y1="60" x2="408" y2="60" stroke="rgba(255,255,255,0.06)" stroke-width="1"/>'
            f'<line x1="12" y1="94" x2="408" y2="94" stroke="rgba(255,255,255,0.06)" stroke-width="1"/>'
            f'<polygon points="{_poly_area}" fill="url(#abAreaGrad)"/>'
            f'<polyline points="{_poly_line}" fill="none" stroke="#3B82F6" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" style="stroke-dasharray:600;animation:abDraw 1.1s ease-out both;"/>'
            f'</svg>'
            f'<div style="display:flex;justify-content:space-between;font-size:0.70rem;color:#64748B;padding:0 12px 16px 12px;">'
            f'<span>Jan</span><span>Feb</span><span>Mar</span><span>Apr</span><span>May</span><span>Jun</span></div>'
            f'<div style="text-align:center;font-size:0.86rem;font-weight:700;color:#F8FAFC;">Long</div>'
            f'<div class="ab-slider-track"><div class="ab-slider-long">{_wins_w} W</div></div>'
            f'<div style="display:flex;justify-content:space-between;font-size:0.68rem;color:#94A3B8;margin-bottom:16px;">'
            f'<span>Liquidation · —</span><span>Stop Loss · —</span><span>Open · {_mode_w}</span><span>Target · —</span></div>'
            f'<div style="text-align:center;font-size:0.86rem;font-weight:700;color:#F8FAFC;">Short</div>'
            f'<div class="ab-slider-track"><div class="ab-slider-short">{_loss_w} L</div></div>'
            f'<div style="display:flex;justify-content:space-between;font-size:0.68rem;color:#94A3B8;">'
            f'<span>Target · —</span><span>Open · {_mode_w}</span><span>Stop · —</span><span>Liquidation · —</span></div>'
            f'</div>'
        )
        st.markdown(_br2_html, unsafe_allow_html=True)

    st.markdown('</div>', unsafe_allow_html=True)

    with st.expander("Movimientos y Cuentas conectadas", expanded=False):
        _t_m, _t_c = st.tabs(["Movimientos", "Cuentas"])
        with _t_m:
            if not _ops_w:
                st.info("Todavía no hay movimientos registrados. Guarda operaciones desde **Rendimiento** y aparecerán aquí.")
            else:
                for o in list(reversed(_ops_w))[-15:]:
                    _pv = float(o.get("pnl", 0))
                    st.markdown(f"**{o.get('activo','—')}** · {o.get('cuenta','—')} · `{_pv:+.2f} USD` ({o.get('fecha','—')})")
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

    if "cfg_active_tab" not in st.session_state:
        st.session_state["cfg_active_tab"] = "Perfil"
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
        ("CUENTA", ["Perfil", "Idioma y formatos", "Seguridad"]),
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
            if cfg_section == "Perfil":
                _u_name = user.get("name") or "Operador"
                _u_email = user.get("email") or "—"
                _u_created = user.get("created_at") or "—"
                _ini_cfg = "".join(w[0].upper() for w in _u_name.split()[:2]) or "A"
                st.markdown('<div style="font-size:1.15rem;font-weight:700;color:#F8FAFC;">Perfil</div><div style="font-size:0.8rem;color:#7C8CA3;margin-bottom:12px;">Cómo te ve la plataforma</div>', unsafe_allow_html=True)
                st.markdown(
                    f"""<div class="bs-card" style="display:flex;align-items:center;justify-content:space-between;gap:14px;">
                      <div style="display:flex;align-items:center;gap:14px;">
                        <div style="width:46px;height:46px;border-radius:50%;background:linear-gradient(135deg,#1E3A5F,#2563EB);color:#FFF;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:1rem;">{_ini_cfg}</div>
                        <div>
                          <div style="font-size:0.98rem;font-weight:700;color:#F8FAFC;">{_u_name}</div>
                          <div style="font-size:0.78rem;color:#7C8CA3;">Operador independiente · Atlas Cloud</div>
                        </div>
                      </div>
                      <span class="bs-badge-blue">Cuenta activa</span>
                    </div>""",
                    unsafe_allow_html=True,
                )
                st.markdown(
                    f"""<div class="bs-card">
                      <div style="font-size:0.82rem;font-weight:700;color:#F8FAFC;margin-bottom:8px;">Datos de la cuenta</div>
                      <div class="bs-row"><div><div class="bs-row-k">Nombre</div><div class="bs-row-d">Visible dentro de tu workspace</div></div><div class="bs-row-v">{_u_name}</div></div>
                      <div class="bs-row"><div><div class="bs-row-k">Correo</div><div class="bs-row-d">Usado para iniciar sesión</div></div><div class="bs-row-v">{_u_email}</div></div>
                      <div class="bs-row"><div><div class="bs-row-k">Miembro desde</div></div><div class="bs-row-v">{_u_created}</div></div>
                    </div>""",
                    unsafe_allow_html=True,
                )

            elif cfg_section == "Idioma y formatos":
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
                                    br["status"] = "Desconectada"; br["reason"] = ""; br["ssid"] = ""; st.rerun()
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
                        else:
                            status_res, reason_res, ssid_got = "Error", "", ""
                            if br_name == "Quotex":
                                tok_q = br_pass.strip()
                                if len(tok_q) >= 12:
                                    ssid_got = tok_q; os.environ["QUOTEX_SSID"] = tok_q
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
                                            status_res = "Conectada"; reason_res = f"Sesión {new_mode}"
                                            if br_name == "IQ Option":
                                                os.environ["IQ_OPTION_SSID"] = ssid_got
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
                                st.success(f"{br_alias.strip()} ({br_name}) conectada en modo {new_mode}.")
                            else:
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
                    st.session_state["voice_gender"] = "Hombre"
                    st.caption("Voz activa: **Masculina · Acento venezolano suave (Sebastián)**")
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
        ("Automático", "Enfoque: Automático"),
        ("Impulso", "Enfoque: Impulso"),
        ("Reversión", "Enfoque: Reversión"),
        ("Ruptura", "Enfoque: Ruptura"),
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
<b>Panorama:</b> {_sf_panorama}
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

            v_btn1, v_btn2 = st.columns([2, 1])
            with v_btn1:
                manual_listen = st.button("Escuchar diagnóstico de Atlas", use_container_width=True)
                if manual_listen or st.session_state.get("voice_auto"):
                    speak_atlas(spoken_summary, autoplay=True, force=manual_listen)
            with v_btn2:
                if st.button("Guardar en Nube", use_container_width=True):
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
                with st.expander("Pregúntale a ATLAS (con Memoria Nube)", expanded=True):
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