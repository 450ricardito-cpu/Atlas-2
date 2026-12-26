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
    v_gender = st.session_state.get("voice_gender", "Mujer")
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
                    background: #02050A !important;
                    background-color: #02050A !important;
                }
                html body [data-testid="stMainBlockContainer"], html body .block-container { max-width: 100% !important; width: 100% !important; padding-left: 0.75rem !important; padding-right: 0.75rem !important; }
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
                    background: rgba(12, 14, 18, 0.96) !important;
                    backdrop-filter: blur(22px) !important;
                    -webkit-backdrop-filter: blur(22px) !important;
                    border: 1px solid rgba(255, 255, 255, 0.13) !important;
                    border-radius: 18px !important;
                    padding: 0.78rem 0.95rem 0.62rem 1.05rem !important;
                    width: 100% !important;
                    margin: 0.65rem auto 0 auto !important;
                    box-shadow: 0 20px 55px rgba(0, 0, 0, 0.78), inset 0 1px 0 rgba(255,255,255,0.05) !important;
                    transition: border-color 0.2s ease, box-shadow 0.2s ease !important;
                }
                .st-key-gemini_prompt_box:focus-within {
                    border-color: rgba(74, 222, 128, 0.45) !important;
                    box-shadow: 0 22px 60px rgba(0, 0, 0, 0.85), 0 0 0 1px rgba(74, 222, 128, 0.18) !important;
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
                    font-size: 0.98rem !important;
                    font-weight: 400 !important;
                    padding: 0.28rem 0.1rem 0.62rem 0.1rem !important;
                    border: none !important;
                    box-shadow: none !important;
                }
                .st-key-gemini_prompt_box input::placeholder {
                    color: #7C8494 !important;
                    opacity: 1 !important;
                }
                .st-key-gemini_prompt_box [data-testid="stPopover"] > button {
                    background: transparent !important;
                    border: none !important;
                    border-radius: 999px !important;
                    color: #CBD5E1 !important;
                    min-height: 30px !important;
                    height: 30px !important;
                    padding: 0 0.48rem !important;
                    white-space: nowrap !important;
                    font-size: 0.83rem !important;
                    font-weight: 600 !important;
                    box-shadow: none !important;
                }
                .st-key-gemini_prompt_box [data-testid="stPopover"] > button:hover {
                    background: rgba(255, 255, 255, 0.08) !important;
                    color: #FFFFFF !important;
                }
                .st-key-ag_plus_pop [data-testid="stPopover"] > button {
                    font-size: 1.25rem !important;
                    font-weight: 400 !important;
                    color: #94A3B8 !important;
                    padding: 0 0.35rem !important;
                }
                .st-key-ag_plus_pop [data-testid="stPopover"] > button svg {
                    display: none !important;
                }
                .st-key-hero_mic_inline button {
                    background: transparent !important;
                    border: none !important;
                    color: #94A3B8 !important;
                    min-height: 30px !important;
                    height: 30px !important;
                    padding: 0 0.3rem !important;
                    font-size: 0.95rem !important;
                    box-shadow: none !important;
                }
                .st-key-hero_mic_inline button:hover {
                    color: #4ADE80 !important;
                    background: rgba(255,255,255,0.06) !important;
                    border-radius: 999px !important;
                }
                .st-key-hero_send_btn button,
                .st-key-hero_send_btn button[kind="primary"] {
                    background: #FFFFFF !important;
                    background-color: #FFFFFF !important;
                    border: none !important;
                    border-radius: 999px !important;
                    color: #090A0D !important;
                    min-height: 32px !important;
                    height: 32px !important;
                    width: 32px !important;
                    min-width: 32px !important;
                    padding: 0 !important;
                    font-size: 1rem !important;
                    font-weight: 900 !important;
                    box-shadow: 0 4px 14px rgba(255,255,255,0.22) !important;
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
                    "Épale, voz venezolana activada. Soy ATLAS, listo para ingresar."
                    if announced_vg == "Hombre"
                    else "Épale, voz venezolana activada. Soy ATLAS, lista para ingresar."
                )
            elif not st.session_state.get("_atlas_greeted", False):
                st.session_state["_atlas_greeted"] = True
                greet_audio_txt = "Hola, soy ATLAS, listo para ingresar."

            # 2. Hero principal FULL-WIDTH estilo MailStrike: orbe 3D esmeralda gigante (sin el orbe viejo)
            if greet_audio_txt and st.session_state.get("voice_auto", True):
                speak_atlas(greet_audio_txt, autoplay=True, force=True, show_orb=False)

            components.html(
                """
                <!doctype html>
                <html>
                <head>
                  <meta charset="utf-8" />
                  <style>
                    * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }
                    html, body { background: transparent; overflow: hidden; width: 100%; height: 100%; }
                    .stage {
                      position: relative; width: 100%; height: 680px; border-radius: 14px;
                      background:
                        radial-gradient(ellipse 68% 60% at 72% 58%, rgba(14,165,233,0.16) 0%, rgba(4,20,42,0.45) 45%, #02050A 100%),
                        radial-gradient(circle at 12% 18%, rgba(56,189,248,0.10) 0%, transparent 42%),
                        linear-gradient(145deg, #020408 0%, #05101F 55%, #020408 100%);
                      border: 1px solid rgba(56,189,248,0.18);
                      overflow: hidden;
                      box-shadow: 0 36px 96px rgba(0,0,0,0.88), inset 0 1px 0 rgba(186,230,253,0.12);
                    }
                    canvas { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
                    .nav {
                      position: relative; z-index: 5;
                      display: flex; align-items: center; justify-content: space-between;
                      padding: 20px 34px;
                      border-bottom: 1px solid rgba(255,255,255,0.06);
                    }
                    .brand {
                      display: flex; align-items: center; gap: 10px;
                      font-size: 16px; font-weight: 800; letter-spacing: 0.04em; color: #F8FAFC;
                    }
                    .orb-mini {
                      position: relative; width: 22px; height: 22px; border-radius: 50%;
                      background: radial-gradient(circle at 32% 30%, #E0F2FE 0%, #38BDF8 40%, #0284C7 72%, #082F49 100%);
                      box-shadow: 0 0 14px rgba(56,189,248,0.65);
                      animation: orbPulse 2.6s ease-in-out infinite;
                    }
                    .orb-mini::after {
                      content: ''; position: absolute; inset: -3px; border-radius: 50%;
                      border: 1px solid rgba(56,189,248,0.48); border-top-color: transparent;
                      animation: orbSpin 4.2s linear infinite;
                    }
                    @keyframes orbPulse { 0%,100%{transform:scale(0.96);} 50%{transform:scale(1.06);} }
                    @keyframes orbSpin { from{transform:rotate(0deg);} to{transform:rotate(360deg);} }
                    .nav-links {
                      display: flex; gap: 22px; font-size: 11px; font-weight: 600;
                      letter-spacing: 0.09em; text-transform: uppercase; color: rgba(203,213,225,0.72);
                    }
                    .status-pill {
                      font-size: 10.5px; font-weight: 700; padding: 6px 13px; border-radius: 999px;
                      color: #7DD3FC; background: rgba(14,165,233,0.10);
                      border: 1px solid rgba(56,189,248,0.34); letter-spacing: 0.06em;
                    }
                    .content {
                      position: relative; z-index: 4;
                      max-width: 560px; padding: 78px 0 0 42px;
                    }
                    .eyebrow {
                      font-size: 11px; font-weight: 700; letter-spacing: 0.18em;
                      color: #38BDF8; text-transform: uppercase; margin-bottom: 16px;
                    }
                    .headline {
                      font-size: clamp(36px, 4.6vw, 58px); font-weight: 700; line-height: 1.04;
                      letter-spacing: -0.03em; color: #FFFFFF;
                      text-shadow: 0 10px 40px rgba(0,0,0,0.85);
                    }
                    .headline span {
                      background: linear-gradient(90deg, #E0F2FE 0%, #38BDF8 55%, #2DD4BF 100%);
                      -webkit-background-clip: text; -webkit-text-fill-color: transparent;
                    }
                    .sub {
                      margin-top: 18px; max-width: 440px;
                      font-size: 14.5px; line-height: 1.6; color: rgba(203,213,225,0.76);
                    }
                    .metrics {
                      margin-top: 32px; display: flex; gap: 26px;
                      padding-top: 18px; border-top: 1px solid rgba(255,255,255,0.08);
                    }
                    .mval { font-size: 20px; font-weight: 700; color: #F8FAFC; }
                    .mlbl { font-size: 10px; color: #64748B; text-transform: uppercase; letter-spacing: 0.08em; margin-top: 2px; }
                  </style>
                </head>
                <body>
                  <div class="stage">
                    <canvas id="dex_bg"></canvas>
                    <div class="nav">
                      <div class="brand"><span class="orb-mini"></span> ATLAS</div>
                      <div class="nav-links">
                        <span>Inicio</span><span>Motores</span><span>Estrategias</span><span>Mercados</span><span>Soporte</span>
                      </div>
                      <div class="status-pill">● SISTEMA ACTIVO</div>
                    </div>
                    <div class="content">
                      <div class="eyebrow">Rojas Corporation · Trading Quant</div>
                      <h1 class="headline">Trading Inteligente<br/>Potenciado por <span>IA</span></h1>
                      <p class="sub">
                        Análisis multi-factor en tiempo real, gestión disciplinada y control centralizado para Spot, Futuros y OTC desde una sola plataforma.
                      </p>
                      <div class="metrics">
                        <div><div class="mval">4K</div><div class="mlbl">Gráficos en vivo</div></div>
                        <div><div class="mval">24/7</div><div class="mlbl">Worker externo</div></div>
                        <div><div class="mval">3</div><div class="mlbl">Brokers integrados</div></div>
                      </div>
                    </div>
                  </div>
                  <script>
                    (function(){
                      const cv = document.getElementById("dex_bg");
                      const ctx = cv.getContext("2d");
                      let W = 0, H = 0, dpr = 1;
                      function resize(){
                        dpr = Math.max(window.devicePixelRatio || 1, 2);
                        const r = cv.getBoundingClientRect();
                        W = Math.max(300, r.width); H = Math.max(200, r.height);
                        cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
                        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
                      }
                      resize();
                      window.addEventListener("resize", resize);

                      // Subtle starfield / depth grid + animated sweeping neon data ribbon (DexCoders vibe)
                      const nodes = Array.from({length: 42}, (_, i) => ({
                        u: (i / 42),
                        speed: 0.045 + (i % 5) * 0.008,
                        size: 2.2 + (i % 3) * 1.1,
                      }));
                      const t0 = performance.now();

                      function draw(now){
                        const t = (now - t0) * 0.001;
                        ctx.clearRect(0, 0, W, H);

                        // Perspective floor grid lines
                        ctx.save();
                        ctx.strokeStyle = "rgba(56,189,248,0.06)";
                        ctx.lineWidth = 1;
                        for (let i = 0; i < 14; i++) {
                          const y = H * 0.45 + Math.pow(i / 13, 1.8) * (H * 0.56);
                          ctx.beginPath(); ctx.moveTo(W * 0.25, y); ctx.lineTo(W, y); ctx.stroke();
                        }
                        ctx.restore();

                        // Flowing multi-lane neon cyan/emerald ribbon sweeping right-to-bottom
                        for (let lane = 0; lane < 5; lane++) {
                          const offset = (lane - 2) * 14;
                          ctx.beginPath();
                          for (let s = 0; s <= 90; s++) {
                            const p = s / 90;
                            const x = W * (0.18 + p * 0.90);
                            const wave = Math.sin(p * 4.4 - t * 0.8 + lane * 0.12) * 44;
                            const y = H * 0.88 - Math.pow(p, 1.15) * (H * 0.52) + wave + offset * (0.5 + p * 0.7);
                            if (s === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
                          }
                          const g = ctx.createLinearGradient(W * 0.2, H, W, H * 0.25);
                          g.addColorStop(0, "rgba(14,165,233,0.02)");
                          g.addColorStop(0.5, lane === 2 ? "rgba(56,189,248,0.82)" : "rgba(45,212,191,0.28)");
                          g.addColorStop(1, "rgba(186,230,253,0.68)");
                          ctx.strokeStyle = g;
                          ctx.lineWidth = lane === 2 ? 2.6 : 1.1;
                          ctx.stroke();
                        }

                        // Travelling glowing order nodes along the track
                        nodes.forEach((n, i) => {
                          const p = (n.u + t * n.speed) % 1;
                          const lane = (i % 3) - 1;
                          const x = W * (0.18 + p * 0.90);
                          const wave = Math.sin(p * 4.4 - t * 0.8 + lane * 0.12) * 44;
                          const y = H * 0.88 - Math.pow(p, 1.15) * (H * 0.52) + wave + lane * 14 * (0.5 + p * 0.7);
                          ctx.fillStyle = i % 2 === 0 ? "rgba(125,211,252,0.92)" : "rgba(45,212,191,0.85)";
                          ctx.beginPath(); ctx.arc(x, y, n.size, 0, Math.PI * 2); ctx.fill();
                        });

                        // Floating holographic cube / terminal card on the right
                        const bx = W * 0.72, by = H * 0.44 + Math.sin(t * 1.1) * 7;
                        ctx.save();
                        ctx.translate(bx, by);
                        ctx.fillStyle = "rgba(7,18,36,0.78)";
                        ctx.strokeStyle = "rgba(56,189,248,0.45)";
                        ctx.lineWidth = 1.4;
                        ctx.beginPath(); ctx.roundRect(-102, -64, 204, 128, 16); ctx.fill(); ctx.stroke();
                        ctx.fillStyle = "#38BDF8"; ctx.font = "700 10px Inter,sans-serif";
                        ctx.fillText("ATLAS ENGINE · LIVE", -84, -40);
                        // Mini live bars inside floating glass terminal
                        for (let b = 0; b < 8; b++) {
                          const bh = 22 + Math.abs(Math.sin(t * 1.5 + b * 0.7)) * 42;
                          const gx = ctx.createLinearGradient(0, 40 - bh, 0, 40);
                          gx.addColorStop(0, "#7DD3FC"); gx.addColorStop(1, "rgba(14,165,233,0.18)");
                          ctx.fillStyle = gx;
                          ctx.beginPath(); ctx.roundRect(-80 + b * 21, 40 - bh, 12, bh, 3); ctx.fill();
                        }
                        ctx.restore();

                        requestAnimationFrame(draw);
                      }
                      requestAnimationFrame(draw);
                    })();
                  </script>
                </body>
                </html>
                """,
                height=690,
                scrolling=False,
            )

            # 3. Barra de comandos centrada estilo minimalista debajo del orbe (sin caja lateral ni botones extra)
            _, cmd_col, _ = st.columns([0.04, 0.92, 0.04])
            with cmd_col:
                with st.container(key="gemini_prompt_box"):
                    hero_q = st.text_input(
                        "Pregúntale a ATLAS",
                        placeholder="Pregúntale a ATLAS, @ para mencionar, / para acciones",
                        key="hero_atlas_q",
                        label_visibility="collapsed",
                        on_change=_queue_hero_submit,
                    )
                    b_plus, b_mod, b_sp, b_turbo, b_mic, b_send = st.columns(
                        [0.06, 0.30, 0.32, 0.16, 0.08, 0.08], vertical_alignment="center"
                    )
                    with b_plus:
                        with st.container(key="ag_plus_pop"):
                            with st.popover("+", help="Adjuntar archivo y opciones de voz"):
                                hero_file = st.file_uploader(
                                    "Adjuntar imagen o archivo",
                                    type=["png", "jpg", "jpeg", "webp", "pdf", "txt", "csv", "py", "json", "md"],
                                    key="hero_atlas_file",
                                )
                                prev_vg = st.session_state.get("voice_gender", "Hombre")
                                is_male_sw = st.toggle(
                                    "👨 Voz Hombre (VE)" if prev_vg == "Hombre" else "👩 Voz Mujer (VE)",
                                    value=(prev_vg == "Hombre"),
                                    key="hero_vox_switch",
                                )
                                new_vg = "Hombre" if is_male_sw else "Mujer"
                                if new_vg != prev_vg:
                                    st.session_state["voice_gender"] = new_vg
                                    st.session_state["_announce_voice_change"] = new_vg
                                    st.rerun()
                                st.caption(f"Voz activa: {st.session_state.get('_last_tts_source', 'pendiente')}")
                                if st.button("🧹 Limpiar chat", key="hero_clr_btn", use_container_width=True):
                                    st.session_state["public_chat_history"] = []
                                    _save_public_chat([])
                                    st.rerun()
                    with b_mod:
                        cur_mode = st.session_state.get("atlas_ai_mode", "ATLAS 4 Neon")
                        with st.popover(f"{cur_mode} · Medium", use_container_width=False):
                            for m_opt, m_desc in [
                                ("ATLAS 4 Carbon", "Máxima potencia cuantitativa"),
                                ("ATLAS 4 Neon", "Rápido para agentes y mercado"),
                                ("ATLAS 4 Hydrogen", "Equilibrado para libros y web"),
                                ("ATLAS 3.8 Flash", "Respuestas instantáneas"),
                            ]:
                                if st.button(f"{'✓ ' if cur_mode == m_opt else ''}{m_opt} · {m_desc}", key=f"mode_sel_{m_opt}", use_container_width=True):
                                    st.session_state["atlas_ai_mode"] = m_opt
                                    st.rerun()
                    with b_sp:
                        if hero_file is not None:
                            st.markdown(
                                f'<span class="prompt-chip">📎 {hero_file.name[:18]}</span>',
                                unsafe_allow_html=True,
                            )
                    with b_turbo:
                        cur_spd = st.session_state.get("atlas_speed_mode", "Turbo")
                        with st.popover(f"⛨ {cur_spd}", use_container_width=False):
                            for s_opt in ("Turbo", "Preciso", "Profundo"):
                                if st.button(f"{'✓ ' if cur_spd == s_opt else ''}{s_opt}", key=f"spd_sel_{s_opt}", use_container_width=True):
                                    st.session_state["atlas_speed_mode"] = s_opt
                                    st.rerun()
                    with b_mic:
                        with st.container(key="hero_mic_inline"):
                            mic_icon = "🎤" if st.session_state.get("voice_auto", True) else "🔇"
                            if st.button(mic_icon, key="hero_mic_btn", help="Activar / silenciar voz venezolana de ATLAS"):
                                st.session_state["voice_auto"] = not st.session_state.get("voice_auto", True)
                                st.rerun()
                    with b_send:
                        hero_send = st.button("→", key="hero_send_btn", type="primary")

                if hero_send and (hero_q.strip() or hero_file is not None):
                    st.session_state["_pending_hero_q"] = hero_q.strip()
                    st.session_state["_pending_hero_has_file"] = hero_file is not None
                    st.session_state["_clear_hero_q"] = True
                    st.rerun()

                # Mostrar respuesta centrada solo cuando el usuario ya hizo una pregunta
                hist_pub = st.session_state.get("public_chat_history", [])
                if len(hist_pub) > 0:
                    last_assistant = next((m["content"] for m in reversed(hist_pub) if m["role"] == "assistant"), "")
                    if last_assistant:
                        st.markdown(
                            f'<div style="margin-top:0.85rem;padding:0.85rem 1.15rem;border-radius:14px;background:rgba(12,14,18,0.88);border:1px solid rgba(255,255,255,0.09);color:#E2E8F0;font-size:0.94rem;line-height:1.55;">{last_assistant}</div>',
                            unsafe_allow_html=True,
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
if _pending_welcome and active_tab == "Nube":
    st.session_state["welcome_spoken"] = True
    speak_atlas(f"Hola {first_name}, qué gusto verte de nuevo en ATLAS. Tu nube y tus reglas ya están listas.", autoplay=True)

st.markdown(
    f"""
<div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:16px;padding:18px 22px;margin-bottom:12px;border-radius:18px;background:linear-gradient(115deg,#07101E 0%,#0D1B2A 48%,#0B2823 100%);background-size:180% 180%;border:1px solid rgba(148,163,184,0.18);box-shadow:0 14px 34px rgba(0,0,0,0.28);">
  <div style="display:flex;align-items:center;gap:14px;">
    {a_logo_64}
    <div>
      <div style="font-size:0.72rem;font-weight:700;letter-spacing:0.08em;color:#7DD3FC;text-transform:uppercase;">Mesa de Análisis · {active_tab}</div>
      <div style="font-size:1.55rem;font-weight:800;color:#F8FAFC;line-height:1.15;letter-spacing:-0.02em;">Bienvenido, {first_name}</div>
      <div style="font-size:0.82rem;color:#94A3B8;margin-top:2px;">Rojas Corporation · Operativa disciplinada basada en datos reales</div>
    </div>
  </div>
  <div style="display:flex;flex-direction:column;align-items:flex-end;gap:8px;max-width:340px;">
    <div style="display:flex;align-items:center;gap:8px;">
      <span style="display:inline-flex;align-items:center;gap:6px;padding:4px 11px;border-radius:999px;font-size:0.72rem;font-weight:700;background:rgba(16,185,129,0.14);color:#34D399;border:1px solid rgba(16,185,129,0.38);">● Web + Extensión en vivo · v12</span>
      <div class="bento-user-pill" style="margin:0;">{top_av}<span style="font-weight:600;font-size:0.82rem;color:#F8FAFC;">{user['name']}</span></div>
    </div>
    <div style="font-size:0.76rem;font-style:italic;color:#CBD5E1;text-align:right;line-height:1.3;">"El éxito en el trading no se trata de predecir, sino de estar preparado."</div>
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
              const dpr = Math.max(window.devicePixelRatio || 1, 3);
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
            f'<div style="font-size:1.35rem;font-weight:700;color:#F3F6EF;letter-spacing:-0.025em;">Mis BOTs</div>'
            f'<div style="font-size:0.78rem;color:#7E8A75;">{sum(1 for b in bots if b.get("estado")=="En marcha")} en marcha de {len(bots) if bots else 2} permitidos</div>'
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
    st.markdown(
        f"""<div style="display:flex;background:#0D1219;border:1px solid #1E2A3D;border-radius:12px;overflow:hidden;margin:4px 0 10px 0;">
          <div style="flex:1;padding:12px 16px;"><div style="font-size:0.72rem;color:#8A94A6;">Resultado de hoy <span style="font-size:0.62rem;font-weight:700;padding:1px 6px;border-radius:5px;background:rgba(94,160,255,0.16);color:#5EA0FF;">{mode_b}</span></div><div style="font-size:1.05rem;font-weight:700;color:{_pnl_col_b};">{pnl_b:+.2f} <span style="font-size:0.72rem;color:#8A94A6;">USD</span></div><div style="font-size:0.68rem;color:#5E6B7E;">{tot_b} operaciones cerradas</div></div>
          <div style="flex:1;padding:12px 16px;border-left:1px solid #1E2A3D;"><div style="font-size:0.72rem;color:#8A94A6;">En marcha</div><div style="font-size:1.05rem;font-weight:700;color:#FFFFFF;">{_n_run}</div><div style="height:4px;background:#22314A;border-radius:2px;margin-top:6px;"><div style="height:4px;width:{_run_pct}%;background:#4ADE80;border-radius:2px;"></div></div></div>
          <div style="flex:1;padding:12px 16px;border-left:1px solid #1E2A3D;"><div style="font-size:0.72rem;color:#8A94A6;">Necesitan atención</div><div style="font-size:1.05rem;font-weight:700;color:#FFFFFF;">{_n_att}</div><div style="font-size:0.68rem;color:#5E6B7E;">Todo en orden</div></div>
          <div style="flex:1;padding:12px 16px;border-left:1px solid #1E2A3D;"><div style="font-size:0.72rem;color:#8A94A6;">Detenidos</div><div style="font-size:1.05rem;font-weight:700;color:#FFFFFF;">{_n_stop}</div><div style="font-size:0.68rem;color:#5E6B7E;">de {len(bots)} BOTs</div></div>
          <div style="flex:1;padding:12px 16px;border-left:1px solid #1E2A3D;"><div style="font-size:0.72rem;color:#8A94A6;">Win rate · {mode_b}</div><div style="font-size:1.05rem;font-weight:700;color:#FFFFFF;">{_wr_disp}</div><div style="height:4px;background:#22314A;border-radius:2px;margin-top:6px;"><div style="height:4px;width:{wr_b:.0f}%;background:#5EA0FF;border-radius:2px;"></div></div></div>
        </div>""",
        unsafe_allow_html=True,
    )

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
    _ops_mode = [o for o in _ops_w if o.get("cuenta") == _mode_w]
    _pnl_w = sum(float(o.get("pnl", 0)) for o in _ops_mode)
    _wins_w = sum(1 for o in _ops_mode if float(o.get("pnl", 0)) > 0)
    _loss_w = sum(1 for o in _ops_mode if float(o.get("pnl", 0)) < 0)
    _wr_w = (_wins_w / (_wins_w + _loss_w) * 100.0) if (_wins_w + _loss_w) > 0 else 0.0
    _conn_w = [b for b in _brk_w if b.get("status") == "Conectada"]

    _wh1, _wh2 = st.columns([0.78, 0.22])
    with _wh1:
        st.markdown(
            '<div style="padding:2px 0 4px 0;">'
            '<div style="font-size:1.35rem;font-weight:700;color:#F3F6EF;letter-spacing:-0.025em;">Wallet</div>'
            '<div style="font-size:0.78rem;color:#7E8A75;">Cuentas y resultados de tu trading</div>'
            '</div>',
            unsafe_allow_html=True,
        )
    with _wh2:
        if st.button("+ Añadir conexión", key="wal_add_conn", use_container_width=True):
            st.session_state["active_view"] = "settings"
            st.rerun()

    _tab_res, _tab_mov, _tab_cta = st.tabs(["Resumen", "Movimientos", "Cuentas"])

    def _wallet_accounts_html():
        if not _brk_w:
            return '<div style="font-size:0.82rem;color:#8A94A6;padding:10px 2px;">No tienes cuentas de broker conectadas todavía. Pulsa <b>+ Añadir conexión</b> para vincular IQ Option, ExNova o Quotex.</div>'
        _pnl_real_w = sum(float(o.get("pnl", 0)) for o in _ops_w if o.get("cuenta") == "REAL")
        _pnl_demo_w = sum(float(o.get("pnl", 0)) for o in _ops_w if o.get("cuenta") == "DEMO")
        _rows = ""
        for br in _brk_w:
            _dot = "#4ADE80" if br.get("status") == "Conectada" else "#F87171"
            _ini_w = "".join(w[0].upper() for w in (br.get("alias") or "B").split()[:1]) or "B"
            _rows += (
                f'<div style="display:grid;grid-template-columns:1.6fr 1fr 1fr 0.9fr;gap:10px;align-items:center;padding:11px 2px;border-bottom:1px solid #1E2A3D;">'
                f'<div style="display:flex;gap:9px;align-items:center;"><span style="width:30px;height:30px;border-radius:8px;background:#3B2410;color:#FB923C;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:0.78rem;flex-shrink:0;">{_ini_w}</span>'
                f'<span><div style="font-size:0.86rem;font-weight:600;color:#FFFFFF;">{br["alias"]}</div>'
                f'<div style="font-size:0.72rem;color:#8A94A6;"><span style="color:{_dot};">●</span> {br.get("status", "—")} · {br["broker"]}<br/>Creada por la plataforma · {br.get("email_masked", "")}</div></span></div>'
                f'<div><div style="font-size:0.62rem;font-weight:800;color:#FBBF24;letter-spacing:0.05em;">REAL</div><div style="font-size:0.95rem;font-weight:700;color:{"#4ADE80" if _pnl_real_w >= 0 else "#F87171"};">{_pnl_real_w:+,.2f} <span style="font-size:0.7rem;color:#8A94A6;">USD</span></div></div>'
                f'<div><div style="font-size:0.62rem;font-weight:800;color:#5EA0FF;letter-spacing:0.05em;">DEMO</div><div style="font-size:0.95rem;font-weight:700;color:{"#FFFFFF" if _pnl_demo_w >= 0 else "#F87171"};">{_pnl_demo_w:+,.2f} <span style="font-size:0.7rem;color:#8A94A6;">USD</span></div></div>'
                f'<div style="font-size:0.78rem;font-weight:600;color:{_dot};text-align:right;">{br.get("mode", "DEMO")}</div></div>'
            )
        _rows += '<div style="font-size:0.72rem;color:#5E6B7E;padding:8px 2px 2px 2px;">Tu dinero está siempre en tu broker. REAL y DEMO se muestran por separado; los importes son el resultado registrado en ATLAS.</div>'
        return _rows

    with _tab_res:
        _wm1, _wm2, _ = st.columns([0.15, 0.15, 0.70])
        with _wm1:
            if st.button("DEMO", key="wal_mode_demo", use_container_width=True, type="primary" if _mode_w == "DEMO" else "secondary"):
                st.session_state["broker_acct_mode"] = "DEMO"
                st.rerun()
        with _wm2:
            if st.button("REAL", key="wal_mode_real", use_container_width=True, type="primary" if _mode_w == "REAL" else "secondary"):
                st.session_state["broker_acct_mode"] = "REAL"
                st.rerun()
        _wc1, _wc2 = st.columns([0.64, 0.36])
        with _wc1:
            _pnl_col_w = "#4ADE80" if _pnl_w >= 0 else "#F87171"
            _last_ops = list(reversed(_ops_mode))[-14:]
            _max_abs = max([abs(float(o.get("pnl", 0))) for o in _last_ops] + [1.0])
            _bars = ""
            for _o in _last_ops:
                _pv2 = float(_o.get("pnl", 0))
                _bh = max(8, round(abs(_pv2) / _max_abs * 100))
                _bc = "#4ADE80" if _pv2 >= 0 else "#F87171"
                _bars += f'<div style="flex:1;display:flex;align-items:flex-end;height:100%;justify-content:center;"><div style="width:60%;border-radius:3px 3px 0 0;height:{_bh}%;background:{_bc};"></div></div>'
            if not _bars:
                _bars = '<div style="font-size:0.80rem;color:#8A94A6;">Sin operaciones registradas en modo ' + _mode_w + ' todavía.</div>'
            st.markdown(
                f"""<div style="background:#0D1219;border:1px solid #1E2A3D;border-radius:12px;padding:16px 18px;">
                  <div style="font-size:0.72rem;color:#8A94A6;">Resultado registrado · {_mode_w}</div>
                  <div style="font-size:1.6rem;font-weight:700;color:{_pnl_col_w};margin:2px 0 10px 0;">{_pnl_w:+.2f} <span style="font-size:0.8rem;color:#8A94A6;">USD</span></div>
                  <div style="display:flex;gap:6px;height:52px;align-items:flex-end;border-bottom:1px solid #1E2A3D;padding-bottom:0;">{_bars}</div>
                  <div style="display:flex;gap:18px;margin-top:12px;font-size:0.76rem;color:#8A94A6;">
                    <div>Operaciones<br/><span style="color:#FFFFFF;font-weight:700;font-size:0.9rem;">{len(_ops_mode)}</span></div>
                    <div>Ganadas<br/><span style="color:#4ADE80;font-weight:700;font-size:0.9rem;">{_wins_w}</span></div>
                    <div>Perdidas<br/><span style="color:#F87171;font-weight:700;font-size:0.9rem;">{_loss_w}</span></div>
                    <div>Win rate<br/><span style="color:#FFFFFF;font-weight:700;font-size:0.9rem;">{_wr_w:.1f} %</span></div>
                  </div>
                </div>""",
                unsafe_allow_html=True,
            )
        with _wc2:
            st.markdown(
                f"""<div style="background:#0D1219;border:1px solid #1E2A3D;border-radius:12px;padding:16px 18px;margin-bottom:10px;">
                  <div style="display:flex;justify-content:space-between;align-items:center;"><span style="font-size:0.86rem;font-weight:700;color:#FFFFFF;">Cuentas</span><span style="font-size:0.74rem;color:#5EA0FF;">{len(_conn_w)} conectada(s) de {len(_brk_w)}</span></div>
                  {_wallet_accounts_html()}
                </div>""",
                unsafe_allow_html=True,
            )
            _ops_demo = sum(1 for o in _ops_w if o.get("cuenta") == "DEMO")
            _ops_real = sum(1 for o in _ops_w if o.get("cuenta") == "REAL")
            _tot_ops_w = _ops_demo + _ops_real
            _pd = round(_ops_demo / _tot_ops_w * 100) if _tot_ops_w > 0 else 0
            _pr = (100 - _pd) if _tot_ops_w > 0 else 0
            st.markdown(
                f"""<div style="background:#0D1219;border:1px solid #1E2A3D;border-radius:12px;padding:16px 18px;">
                  <div style="font-size:0.86rem;font-weight:700;color:#FFFFFF;margin-bottom:10px;">Reparto de operaciones</div>
                  <div style="display:flex;height:8px;border-radius:4px;overflow:hidden;background:#22314A;">
                    <div style="width:{_pd}%;background:#B8FF3C;"></div><div style="width:{_pr}%;background:#5EA0FF;"></div>
                  </div>
                  <div style="font-size:0.76rem;color:#8A94A6;margin-top:8px;">DEMO {_pd} % · REAL {_pr} % <span style="color:#5E6B7E;">({len(_ops_w)} operaciones)</span></div>
                </div>""",
                unsafe_allow_html=True,
            )
    with _tab_mov:
        if not _ops_w:
            st.info("Todavía no hay movimientos registrados. Guarda operaciones desde **Rendimiento** y aparecerán aquí.")
        else:
            _mrows = ""
            for o in list(reversed(_ops_w))[-15:]:
                _pv = float(o.get("pnl", 0))
                _pc = "#4ADE80" if _pv >= 0 else "#F87171"
                _mrows += (
                    f'<div style="display:grid;grid-template-columns:1.1fr 1.6fr 0.7fr 0.9fr 1fr;gap:10px;padding:9px 4px;border-bottom:1px solid #1E2A3D;font-size:0.82rem;align-items:center;">'
                    f'<div style="color:#8A94A6;">{o.get("fecha", "—")}</div>'
                    f'<div style="color:#FFFFFF;font-weight:600;">{o.get("activo", "—")} <span style="color:#8A94A6;font-weight:500;">{o.get("dir", "")} · {o.get("exp", "")}</span></div>'
                    f'<div style="color:#DCE4D5;">{o.get("estado", "—")}</div>'
                    f'<div style="color:#8A94A6;">{o.get("cuenta", "—")}</div>'
                    f'<div style="text-align:right;font-weight:700;color:{_pc};">{_pv:+.2f} USD</div></div>'
                )
            st.markdown(
                f"""<div style="background:#0D1219;border:1px solid #1E2A3D;border-radius:12px;padding:16px 18px;">
                  <div style="font-size:0.9rem;font-weight:700;color:#FFFFFF;margin-bottom:8px;">Últimos movimientos</div>
                  <div style="display:grid;grid-template-columns:1.1fr 1.6fr 0.7fr 0.9fr 1fr;gap:10px;padding:6px 4px;font-size:0.68rem;font-weight:700;color:#5E6B7E;text-transform:uppercase;letter-spacing:0.05em;">
                    <div>Fecha</div><div>Movimiento</div><div>Estado</div><div>Cuenta</div><div style="text-align:right;">Resultado</div>
                  </div>{_mrows}
                </div>""",
                unsafe_allow_html=True,
            )
    with _tab_cta:
        st.markdown(
            f'<div style="background:#0D1219;border:1px solid #1E2A3D;border-radius:12px;padding:16px 18px;"><div style="font-size:0.9rem;font-weight:700;color:#FFFFFF;margin-bottom:4px;">Cuentas conectadas</div>{_wallet_accounts_html()}</div>',
            unsafe_allow_html=True,
        )
        if st.button("⚙️ Ir a Configuración de Brokers", type="primary", use_container_width=True, key="wal_go_cfg"):
            st.session_state["active_view"] = "settings"
            st.rerun()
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
          *{{box-sizing:border-box;margin:0;padding:0;font-family:Inter,-apple-system,sans-serif;}}
          html,body{{background:transparent;color:#F8FAFC;overflow:hidden;}}
          .wrap{{
            border-radius:20px;padding:18px;
            background:
              radial-gradient(circle at 12% 10%, rgba(37,99,235,0.28) 0%, transparent 45%),
              radial-gradient(circle at 88% 85%, rgba(14,165,233,0.22) 0%, transparent 48%),
              linear-gradient(155deg, #07142D 0%, #030816 62%, #02050E 100%);
            border:1px solid rgba(59,130,246,0.28);
            box-shadow:0 28px 75px rgba(0,0,0,0.85);
            display:flex;flex-direction:column;gap:12px;
          }}
          .top-hdr{{display:flex;justify-content:space-between;align-items:center;font-size:13px;font-weight:700;color:#E2E8F0;padding-bottom:6px;border-bottom:1px solid rgba(59,130,246,0.14);}}
          .top-brand{{display:flex;align-items:center;gap:8px;}}
          .orb-sm{{position:relative;width:16px;height:16px;border-radius:50%;background:radial-gradient(circle at 32% 30%,#E0F2FE,#38BDF8 45%,#0369A1);box-shadow:0 0 10px rgba(56,189,248,0.65);animation:op 2.4s ease-in-out infinite;}}
          @keyframes op{{0%,100%{{transform:scale(0.94);}}50%{{transform:scale(1.08);}}}}
          .top-hdr span{{font-size:11px;color:#60A5FA;font-weight:600;}}
          .r1{{display:grid;grid-template-columns:1fr 1.15fr 0.9fr;gap:12px;}}
          .r2{{display:grid;grid-template-columns:1.35fr 0.95fr;gap:12px;}}
          .card{{background:rgba(4,12,30,0.78);border:1px solid rgba(59,130,246,0.18);border-radius:15px;padding:14px 16px;}}
          .ctitle{{font-size:11px;font-weight:700;color:#CBD5E1;display:flex;justify-content:space-between;margin-bottom:10px;}}
          .ov-grid{{display:flex;align-items:center;gap:16px;}}
          .ov-list{{flex:1;display:flex;flex-direction:column;gap:7px;font-size:11px;}}
          .ov-item{{display:flex;justify-content:space-between;color:#94A3B8;}}
          .ov-item b{{color:#F8FAFC;}}
          .bot-row{{display:flex;justify-content:space-between;align-items:center;padding:8px 0;border-bottom:1px solid rgba(59,130,246,0.12);font-size:11.2px;}}
          .bot-row:last-child{{border-bottom:none;}}
          .bpill{{font-size:9px;font-weight:700;padding:2px 8px;border-radius:999px;background:rgba(59,130,246,0.18);color:#60A5FA;border:1px solid rgba(59,130,246,0.34);}}
          .bpill.g{{background:rgba(16,185,129,0.18);color:#6EE7B7;border-color:rgba(16,185,129,0.35);}}
          .alloc-grid{{display:flex;align-items:center;gap:18px;}}
          table{{width:100%;border-collapse:collapse;font-size:10.5px;}}
          th{{text-align:left;color:#64748B;font-weight:700;padding-bottom:6px;border-bottom:1px solid rgba(59,130,246,0.16);}}
          td{{padding:7px 0;border-bottom:1px solid rgba(59,130,246,0.08);color:#E2E8F0;}}
          tr:last-child td{{border-bottom:none;}}
          .kpi-row{{display:flex;flex-direction:column;gap:9px;}}
          .kpi-box{{display:flex;justify-content:space-between;align-items:center;padding:9px 11px;border-radius:11px;background:rgba(15,29,60,0.45);border:1px solid rgba(59,130,246,0.14);font-size:11px;}}
        </style></head><body>
        <div class="wrap">
          <div class="top-hdr">
            <div class="top-brand"><span class="orb-sm"></span> ATLAS · Rendimiento</div>
            <span>Cuenta {pref_mode} · P/L Neto: <b style="color:{_pnl_col};">${net_pnl:+.2f}</b></span>
          </div>
          <div class="r1">
            <div class="card">
              <div class="ctitle"><span>Resumen</span><span style="color:#60A5FA;">{n_tot} Ops</span></div>
              <div class="ov-grid">
                <canvas id="ov_ring" width="380" height="380" style="width:94px;height:94px;"></canvas>
                <div class="ov-list">
                  <div class="ov-item"><span>● Win rate</span><b>{wr_pct:.1f}%</b></div>
                  <div class="ov-item"><span>● Ganadas</span><b style="color:#38BDF8;">{n_win}</b></div>
                  <div class="ov-item"><span>● Perdidas</span><b style="color:#F87171;">{n_loss}</b></div>
                  <div class="ov-item"><span>● Profit F.</span><b>{pf_val:.2f}</b></div>
                </div>
              </div>
            </div>
            <div class="card">
              <div class="ctitle"><span>Profit and Loss</span><span style="color:#60A5FA;">Últimas ops · {pref_mode}</span></div>
              <canvas id="pnl_bars" width="1280" height="390" style="width:100%;height:96px;display:block;"></canvas>
            </div>
            <div class="card">
              <div class="ctitle"><span>Active Bots</span><span style="color:#38BDF8;">{_brk_conn_n} Brokers</span></div>
              {_bot_rows_html}
            </div>
          </div>
          <div class="r2">
            <div class="card">
              <div class="ctitle"><span>Distribución por Activo</span><span style="color:#60A5FA;">{len(_by_asset)} Activos</span></div>
              <div class="alloc-grid">
                <canvas id="big_ring" width="520" height="520" style="width:124px;height:124px;"></canvas>
                <table>
                  <thead><tr><th>Activo</th><th>Ops</th><th>P/L</th><th>WR</th></tr></thead>
                  <tbody>{_asset_rows_html}</tbody>
                </table>
              </div>
            </div>
            <div class="card">
              <div class="ctitle"><span>Métricas Clave</span><span style="color:#60A5FA;">{pref_mode}</span></div>
              <div class="kpi-row">
                <div class="kpi-box"><span style="color:#94A3B8;">Ganancia bruta</span><b style="color:#38BDF8;">+${gross_w:.2f}</b></div>
                <div class="kpi-box"><span style="color:#94A3B8;">Pérdida bruta</span><b style="color:#F87171;">-${gross_l:.2f}</b></div>
                <div class="kpi-box"><span style="color:#94A3B8;">Brokers conectados</span><b>{_brk_conn_n} / {len(_brk_pf)}</b></div>
              </div>
            </div>
          </div>
        </div>
        <script>
          (function(){{
            const cv=document.getElementById("ov_ring"), c=cv.getContext("2d");
            c.scale(4,4);
            const w={n_win}, l={n_loss};
            if (w + l === 0) {{
              c.beginPath(); c.arc(47,47,36,0,Math.PI*2); c.strokeStyle="rgba(59,130,246,0.22)"; c.lineWidth=10; c.stroke();
            }} else {{
              const tot=w+l, cols=["#38BDF8","#1D4ED8"], vals=[w,l]; let a=-Math.PI/2;
              vals.forEach((v,i)=>{{ if(!v) return; const da=(v/tot)*Math.PI*2; c.beginPath(); c.arc(47,47,36,a,a+da-0.06); c.strokeStyle=cols[i]; c.lineWidth=10; c.lineCap="round"; c.stroke(); a+=da; }});
            }}
            c.fillStyle="#FFF"; c.font="bold 13px Inter,sans-serif"; c.textAlign="center"; c.fillText("{_gauge_pct:.0f}%",47,51);
          }})();
          (function(){{
            const vals={_bars_json};
            const cv=document.getElementById("pnl_bars"), c=cv.getContext("2d");
            c.scale(4,4);
            if (!vals.length) {{
              c.fillStyle="rgba(148,163,184,0.6)"; c.font="11px Inter,sans-serif"; c.textAlign="center";
              c.fillText("Sin operaciones cerradas aún",160,52);
              return;
            }}
            const mx=Math.max(...vals.map(v=>Math.abs(v)),1);
            const step=Math.min(54, 280/vals.length);
            vals.forEach((v,i)=>{{
              const x=20+i*step, h=Math.max(8,(Math.abs(v)/mx)*68), y=80-h;
              const g=c.createLinearGradient(0,y,0,80);
              if(v>=0){{g.addColorStop(0,"#60A5FA");g.addColorStop(1,"#1E3A8A");}}
              else{{g.addColorStop(0,"#FB7185");g.addColorStop(1,"#7F1D1D");}}
              c.fillStyle=g; c.beginPath(); c.roundRect(x,y,Math.max(12,step-14),h,5); c.fill();
            }});
          }})();
          (function(){{
            const segs={_segs_json};
            const cv=document.getElementById("big_ring"), c=cv.getContext("2d");
            c.scale(4,4);
            const cols=["#3B82F6","#22D3EE","#1D4ED8","#60A5FA"];
            const tot=segs.reduce((a,b)=>a+b,0)||1; let a=-Math.PI/2;
            segs.forEach((s,i)=>{{ const da=(s/tot)*Math.PI*2; c.beginPath(); c.arc(65,65,50,a,a+da-0.1); c.strokeStyle=cols[i%cols.length]; c.lineWidth=11; c.lineCap="round"; c.stroke(); a+=da; }});
            c.fillStyle="#FFF"; c.font="bold 13px Inter,sans-serif"; c.textAlign="center"; c.fillText("{n_tot} OPS",65,62);
            c.fillStyle="#60A5FA"; c.font="bold 9.5px Inter,sans-serif"; c.fillText("{len(_by_asset)} ACTIVOS",65,77);
          }})();
        </script>
        </body></html>
        """,
        height=448,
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
    st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
    st.subheader("Configuración y Personalización de ATLAS")

    _cfg_sections = ["Perfil", "Idioma y formatos", "Seguridad", "Cuenta", "Brokers", "Trading", "Notificaciones", "Apariencia"]
    _cfg_col_nav, _cfg_col_body = st.columns([0.24, 0.76], gap="medium")
    with _cfg_col_nav:
        cfg_section = st.radio("Configuración", _cfg_sections, key="cfg_section_radio", label_visibility="collapsed")
    with _cfg_col_body:
        if cfg_section == "Perfil":
            st.markdown("### Perfil")
            st.caption("Cómo te ve la plataforma")
            _ini_cfg = "".join(w[0].upper() for w in (user.get("name") or "A").split()[:2]) or "A"
            st.markdown(f'<div style="display:flex;gap:12px;align-items:center;padding:12px 14px;border-radius:12px;background:rgba(15,23,42,0.72);border:1px solid rgba(255,255,255,0.10);margin-bottom:12px;"><span style="width:44px;height:44px;border-radius:50%;background:#1E3A5F;color:#FFFFFF;display:flex;align-items:center;justify-content:center;font-weight:800;">{_ini_cfg}</span><span><b style="color:#FFFFFF;">{user.get("name", "Usuario")}</b><br/><span style="font-size:0.78rem;color:#94A3B8;">Operador independiente</span></span></div>', unsafe_allow_html=True)
            st.text_input("Nombre", value=user.get("name", ""), disabled=True, key="cfg_prof_name", help="No se usa para entrar: tu acceso es el correo.")
            st.text_input("Correo", value=user.get("email", ""), disabled=True, key="cfg_prof_email")
            st.caption(f"Miembro desde: {user.get('created_at') or '—'}")
        elif cfg_section == "Idioma y formatos":
            st.markdown("### Idioma y formatos")
            st.caption("Zona horaria, fechas y números")
            st.selectbox("Idioma", ["Español", "English"], key="cfg_lang")
            st.selectbox("Formato de fecha", ["24 de diciembre de 2026", "2026-12-24", "24/12/2026"], key="cfg_datefmt")
            st.selectbox("Moneda", ["USD", "EUR"], key="cfg_currency")
        elif cfg_section == "Seguridad":
            st.markdown("### Seguridad")
            st.caption("Acceso, contraseña y actividad de la cuenta")
            st.markdown(f"<div style=\"padding:12px 14px;border-radius:12px;background:rgba(15,23,42,0.72);border:1px solid rgba(255,255,255,0.10);margin-bottom:10px;\"><b style=\"color:#FFFFFF;\">Sesión activa</b><br/><span style=\"font-size:0.82rem;color:#94A3B8;\">{user.get('email', '')}</span></div>", unsafe_allow_html=True)
            st.info("Tu contraseña se guarda con PBKDF2 (hash con sal, 260.000 rondas) y nunca se muestra. Tras 5 intentos fallidos, el acceso se bloquea 5 minutos.")
            st.caption("SSID y contraseñas de broker: solo en memoria de esta sesión, nunca en el repositorio ni en anotaciones del código.")
            if st.button("Cerrar sesión en este dispositivo", key="cfg_logout_btn", use_container_width=True):
                st.session_state["user"] = None
                st.rerun()
        elif cfg_section == "Cuenta":
            st.markdown("### Cuenta")
            _brk_list_cfg = st.session_state.get("atlas_brokers", [])
            _conn_cfg = sum(1 for _b in _brk_list_cfg if _b.get("status") == "Conectada")
            st.markdown(f"- **Modo activo:** {st.session_state.get('broker_acct_mode', 'DEMO')}\n- **Conexiones de broker:** {_conn_cfg} conectada(s) de {len(_brk_list_cfg)}\n- **Correo de acceso:** {user.get('email', '')}", unsafe_allow_html=True)
            st.caption("El modo DEMO/REAL se cambia en Brokers y en tu Wallet.")
        elif cfg_section == "Brokers":
            st.markdown("---")
            st.markdown("### Brokers (IQ Option / ExNova / Quotex)")
            st.caption("Conecta tu cuenta solo en memoria de sesión (nunca se guarda en texto plano en el repositorio). Si el broker rechaza tus datos, ATLAS lo intenta **1 sola vez** para evitar bloqueos.")

            brokers_list = st.session_state.setdefault("atlas_brokers", [])
            cur_acct_mode = st.session_state.get("broker_acct_mode", "DEMO")
            c_bm1, c_bm2 = st.columns([0.55, 0.45])
            with c_bm1:
                new_mode = st.radio("Modo de cuenta activo", ["DEMO", "REAL"], index=0 if cur_acct_mode == "DEMO" else 1, horizontal=True, key="cfg_broker_mode_radio")
                st.session_state["broker_acct_mode"] = new_mode
            with c_bm2:
                st.caption("Recomendado operar y probar siempre en **DEMO** primero.")

            if brokers_list:
                for idx_b, br in enumerate(brokers_list):
                    st_col = "#4ADE80" if br["status"] == "Conectada" else ("#FBBF24" if br["status"] == "Desconectada" else "#F87171")
                    st.markdown(
                        f"""<div style="padding:10px 14px;margin:6px 0;border-radius:12px;background:rgba(15,23,42,0.72);border:1px solid rgba(255,255,255,0.10);display:flex;justify-content:space-between;align-items:center;">
                          <div><b>{br['alias']}</b> · <span style="color:#94A3B8;">{br['broker']}</span><br/><span style="font-size:0.78rem;color:#94A3B8;">{br['email_masked']} · Modo {br.get('mode','DEMO')}</span></div>
                          <div style="font-size:0.80rem;font-weight:800;color:{st_col};">● {br['status']}{' · ' + br.get('reason','') if br.get('reason') else ''}</div>
                        </div>""",
                        unsafe_allow_html=True,
                    )
                    bc1, bc2 = st.columns(2)
                    with bc1:
                        if br["status"] == "Conectada":
                            if st.button("Desconectar", key=f"br_disc_{idx_b}", use_container_width=True):
                                br["status"] = "Desconectada"
                                br["reason"] = ""
                                br["ssid"] = ""
                                st.rerun()
                        else:
                            if st.button("Conectar ahora", key=f"br_conn_{idx_b}", use_container_width=True):
                                br["status"] = "Desconectada"
                                br["reason"] = "Ingresa SSID o vuelve a añadir clave"
                                st.rerun()
                    with bc2:
                        if st.button("Desvincular", key=f"br_del_{idx_b}", use_container_width=True):
                            brokers_list.pop(idx_b)
                            st.session_state["atlas_brokers"] = brokers_list
                            st.rerun()

            with st.expander("Añadir conexión de broker (IQ Option / ExNova / Quotex)", expanded=(len(brokers_list) == 0)):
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
                                ssid_got = tok_q
                                os.environ["QUOTEX_SSID"] = tok_q
                                status_res = "Conectada"
                                reason_res = f"Sesión Quotex ({new_mode})"
                            else:
                                status_res = "Error"
                                reason_res = "SSID Quotex inválido"
                        else:
                            login_url = "https://auth.iqoption.com/api/v2/login" if br_name == "IQ Option" else "https://api.trade.exnova.com/v2/login"
                        if br_name != "Quotex":
                          try:
                              rr = requests.post(login_url, json={"identifier": br_email.strip(), "password": br_pass}, timeout=10)
                              if rr.status_code == 200:
                                  data_j = rr.json()
                                  ssid_got = str(data_j.get("ssid") or rr.cookies.get("ssid") or "").strip()
                                  if ssid_got:
                                      status_res = "Conectada"
                                      reason_res = f"Sesión {new_mode}"
                                      if br_name == "IQ Option":
                                          os.environ["IQ_OPTION_SSID"] = ssid_got
                                  else:
                                      status_res = "Error"
                                      reason_res = "2FA o sin SSID"
                              elif rr.status_code in (401, 403):
                                  status_res = "Error"
                                  reason_res = "Credenciales rechazadas (1 intento)"
                              else:
                                  status_res = "Error"
                                  reason_res = f"HTTP {rr.status_code}"
                          except Exception as exc:
                              status_res = "Error"
                              reason_res = "Sin respuesta del broker"
                        parts = br_email.strip().split("@")
                        masked = (parts[0][:2] + "***@" + parts[1]) if len(parts) == 2 else "***"
                        brokers_list.append({
                            "broker": br_name,
                            "alias": br_alias.strip(),
                            "email_masked": masked,
                            "mode": new_mode,
                            "status": status_res,
                            "reason": reason_res,
                            "ssid": ssid_got,
                        })
                        st.session_state["atlas_brokers"] = brokers_list
                        if status_res == "Conectada":
                            st.success(f"{br_alias.strip()} ({br_name}) conectada en modo {new_mode}.")
                        else:
                            st.error(f"No se pudo conectar: {reason_res}")
                        st.rerun()

        elif cfg_section == "Trading":
            st.markdown("### Preferencias de Trading")
            pt1, pt2, pt3 = st.columns(3)
            with pt1:
                st.session_state["pref_trade_amount"] = st.number_input("Monto por defecto ($)", min_value=1.0, max_value=10000.0, value=float(st.session_state.get("pref_trade_amount", 10.0)), step=1.0, key="cfg_pref_amt")
            with pt2:
                st.session_state["pref_expiry"] = st.selectbox("Expiración por defecto", ["1m", "2m", "5m", "15m", "30m", "60m"], index=0, key="cfg_pref_exp")
            with pt3:
                st.session_state["pref_confirm_trade"] = st.toggle("Confirmar antes de operar", value=st.session_state.get("pref_confirm_trade", True), key="cfg_pref_conf")

            with st.expander("Conexiones avanzadas (opcional)", expanded=False):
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

        elif cfg_section == "Notificaciones":
            st.markdown("### Notificaciones")
            st.caption("Avisos dentro de la aplicación")
            st.toggle("Señales de Bots", value=st.session_state.get("notif_signals", True), key="notif_signals")
            st.toggle("Cierres de operaciones", value=st.session_state.get("notif_closes", True), key="notif_closes")
            st.toggle("BOT necesita atención", value=st.session_state.get("notif_bots", True), key="notif_bots")
            st.toggle("Movimientos de Wallet", value=st.session_state.get("notif_wallet", False), key="notif_wallet")
            st.toggle("Accesos de seguridad", value=st.session_state.get("notif_security", True), key="notif_security")
        elif cfg_section == "Apariencia":
            st.markdown("### Apariencia")
            st.caption("Tema, colores y voz de ATLAS")
            theme_keys = list(ATLAS_THEMES.keys())
            cur_t = st.session_state.get("atlas_theme", "glassy")
            sel_theme = st.selectbox(
                "Tema y colores de la interfaz",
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
                "Voz automática (ATLAS habla por sí sola en saludos, escaneos y chat)",
                value=st.session_state.get("voice_auto", True),
            )
            st.session_state["voice_gender"] = st.radio(
                "Voz de ATLAS",
                options=["Mujer", "Hombre"],
                index=0 if st.session_state.get("voice_gender", "Mujer") == "Mujer" else 1,
                horizontal=True,
                key="settings_voice_gender_radio",
            )
            st.session_state["web_knowledge"] = st.toggle(
                "Conocimiento universal en vivo (libros del mundo y fuentes abiertas)",
                value=st.session_state.get("web_knowledge", True),
            )

            c_s1, c_s2 = st.columns(2)
            with c_s1:
                if st.button("Guardar ajustes y tema", type="primary", use_container_width=True):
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
    if cfg_section != "Apariencia":
        if st.button("Volver al Tablero", key="cfg_back_btn2", use_container_width=True):
            st.session_state["active_view"] = "dashboard"
            st.rerun()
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