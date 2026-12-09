import asyncio
import base64
from datetime import datetime, timedelta
from email.message import EmailMessage
import hashlib
import io
import os
import random
import smtplib
import sqlite3
import ssl
import tempfile
from pathlib import Path
from urllib.parse import urlencode

from core import indicators as ta
import plotly.graph_objects as go
import requests
import streamlit as st
from PIL import Image

from core.data_loader import list_all_crypto_pairs, load_market_data, load_resampled_intraday
from core.memory import add_memory, get_memories, get_memory_context_text, init_memory_db, update_memory_outcome
from core.regime import detect_market_regime
from core.tournament import run_strategy_tournament
from strategies.otc_scripts import evaluate_otc_strategies, get_script_code

st.set_page_config(
    page_title="Atlas | Tu IA para el trading",
    page_icon="🌐",
    layout="wide",
    initial_sidebar_state="expanded",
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
    header {visibility: hidden;}
    </style>
    """,
    unsafe_allow_html=True,
)

# --- CATÁLOGO GLOBAL DE ACTIVOS ---
SPOT_CATALOG = {
    "🌐 Todas las Criptos del Mundo (CCXT)": {},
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
    "🌐 Todos los Futuros Cripto del Mundo (CCXT)": {},
    "Índices Bursátiles": {
        "ES=F": "Futuro S&P 500",
        "NQ=F": "Futuro Nasdaq 100",
        "YM=F": "Futuro Dow Jones",
        "RTY=F": "Futuro Russell 2000",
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
    "EURUSD=X": "EUR/USD",
    "GBPUSD=X": "GBP/USD",
    "USDJPY=X": "USD/JPY",
    "AUDUSD=X": "AUD/USD",
    "USDCAD=X": "USD/CAD",
    "USDCHF=X": "USD/CHF",
    "NZDUSD=X": "NZD/USD",
    "EURGBP=X": "EUR/GBP",
    "EURJPY=X": "EUR/JPY",
    "GBPJPY=X": "GBP/JPY",
    "AUDJPY=X": "AUD/JPY",
    "CADJPY=X": "CAD/JPY",
    "EURCHF=X": "EUR/CHF",
    "EURAUD=X": "EUR/AUD",
    "GBPAUD=X": "GBP/AUD",
    "USDMXN=X": "USD/MXN",
    "USDBRL=X": "USD/BRL",
    "BTC-USD": "BTC/USD",
    "ETH-USD": "ETH/USD",
    "SOL-USD": "SOL/USD",
    "XRP-USD": "XRP/USD",
    "BNB-USD": "BNB/USD",
    "DOGE-USD": "DOGE/USD",
    "LTC-USD": "LTC/USD",
    "GC=F": "Oro (XAU/USD)",
    "SI=F": "Plata (XAG/USD)",
    "CL=F": "Petróleo WTI",
}

OTC_TIMEFRAMES = ["1min", "2min", "3min", "4min", "5min", "10min", "15min", "1hr"]

AVATAR_OPTIONS = ["🦊", "🦁", "🐺", "🦅", "🐉", "🤖", "💎", "⚡", "🌐", "🧠"]

ATLAS_THEMES = {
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

# --- BASE DE DATOS DE USUARIOS (SQLite) ---
DB_PATH = Path(__file__).parent / "data" / "users.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def _init_db():
    with sqlite3.connect(DB_PATH) as conn:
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
        for ddl in [
            "ALTER TABLE users ADD COLUMN avatar TEXT DEFAULT '🦊'",
            "ALTER TABLE users ADD COLUMN avatar_b64 TEXT DEFAULT ''",
            "ALTER TABLE users ADD COLUMN theme TEXT DEFAULT 'crema'",
            "ALTER TABLE users ADD COLUMN voice_auto INTEGER DEFAULT 1",
        ]:
            try:
                conn.execute(ddl)
            except sqlite3.OperationalError:
                pass
    init_memory_db()


def _hash_pw(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def register_user(name: str, email: str, password: str) -> tuple[bool, str]:
    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                "INSERT INTO users (name, email, password_hash, avatar, avatar_b64, theme, voice_auto) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (name.strip(), email.strip().lower(), _hash_pw(password), "🦊", "", "crema", 1),
            )
        return True, "Cuenta creada correctamente."
    except sqlite3.IntegrityError:
        return False, "Ese correo ya está registrado. Inicia sesión en la otra pestaña."


def authenticate_user(email: str, password: str) -> dict | None:
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT name, email, avatar, avatar_b64, created_at, theme, voice_auto FROM users WHERE email = ? AND password_hash = ?",
            (email.strip().lower(), _hash_pw(password)),
        ).fetchone()
    if row:
        return {
            "name": row[0],
            "email": row[1],
            "avatar": row[2] or "🦊",
            "avatar_b64": row[3] or "",
            "created_at": row[4] or "",
            "theme": row[5] if row[5] in ATLAS_THEMES else "crema",
            "voice_auto": True if row[6] is None else bool(row[6]),
        }
    return None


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


ELEVENLABS_VOICE_ID = "ByzPpv6d6pT90CCpgb7k"


def speak_atlas(text: str, autoplay: bool = True):
    """Genera audio natural en español usando ElevenLabs (voz elegida) o edge-tts."""
    el_key = st.session_state.get("elevenlabs_key") or _get_secret("ELEVENLABS_API_KEY")
    if el_key:
        try:
            url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"
            headers = {
                "xi-api-key": el_key.strip(),
                "Content-Type": "application/json",
                "Accept": "audio/mpeg",
            }
            payload = {
                "text": text,
                "model_id": "eleven_multilingual_v2",
                "voice_settings": {
                    "stability": 0.45,
                    "similarity_boost": 0.80,
                    "style": 0.25,
                    "use_speaker_boost": True,
                },
            }
            resp = requests.post(url, json=payload, headers=headers, timeout=25)
            if resp.status_code == 200:
                st.audio(resp.content, format="audio/mp3", autoplay=autoplay)
                return
            st.warning(f"ElevenLabs respondió ({resp.status_code}): usando voz de respaldo.")
        except Exception as exc:
            st.warning(f"Error con ElevenLabs ({exc}): usando voz de respaldo.")

    try:
        import edge_tts

        async def _gen_edge() -> bytes:
            communicate = edge_tts.Communicate(text, "es-VE-PaolaNeural")
            audio_chunks = bytearray()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_chunks.extend(chunk["data"])
            return bytes(audio_chunks)

        audio_bytes = asyncio.run(_gen_edge())
        if audio_bytes:
            st.audio(audio_bytes, format="audio/mp3", autoplay=autoplay)
            return
    except Exception:
        pass

    try:
        from gtts import gTTS

        buf = io.BytesIO()
        tts = gTTS(text=text, lang="es", slow=False)
        tts.write_to_fp(buf)
        buf.seek(0)
        st.audio(buf.read(), format="audio/mp3", autoplay=autoplay)
    except ImportError:
        st.info("Para activar la voz natural, ejecuta: `pip install edge-tts` o configura tu clave de ElevenLabs.")
    except Exception as exc:
        st.warning(f"No se pudo generar el audio: {exc}")


_init_db()

if "user" not in st.session_state:
    st.session_state["user"] = None
if "market_tab" not in st.session_state:
    st.session_state["market_tab"] = "Spot"
if "active_view" not in st.session_state:
    st.session_state["active_view"] = "dashboard"
if "voice_auto" not in st.session_state:
    st.session_state["voice_auto"] = True
if "otc_tf" not in st.session_state:
    st.session_state["otc_tf"] = "1min"
if "atlas_theme" not in st.session_state:
    st.session_state["atlas_theme"] = "crema"
if "gemini_key" not in st.session_state:
    st.session_state["gemini_key"] = _get_secret("GEMINI_API_KEY")


auth_shell = st.empty()
if "landing_tab" not in st.session_state:
    st.session_state["landing_tab"] = "login"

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
                        st.session_state["atlas_theme"] = st.session_state["user"].get("theme", "crema")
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
                    st.session_state["atlas_theme"] = st.session_state["user"].get("theme", "crema")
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
                    st.session_state["atlas_theme"] = st.session_state["user"].get("theme", "crema")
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

# --- PANTALLA 1: REGISTRO / LOGIN + PANEL SUPERIOR "CÓMO ES ATLAS" ---
if st.session_state["user"] is None:
    with auth_shell.container():
        st.markdown(
            """
            <style>
            section[data-testid="stSidebar"] { display: none !important; }
            .stApp {
                background: #F4F1EA !important;
                color: #2B2B2B !important;
            }
            .stApp p, .stApp label, .stApp span, .stApp h1, .stApp h2, .stApp h3 {
                color: #2B2B2B !important;
            }
            .block-container { padding-top: 1.4rem; padding-bottom: 3.5rem; max-width: 1120px; }
            div[data-testid="stForm"] {
                background: rgba(255, 255, 255, 0.55) !important;
                backdrop-filter: blur(22px) saturate(160%) !important;
                -webkit-backdrop-filter: blur(22px) saturate(160%) !important;
                border: 1px solid rgba(255, 255, 255, 0.85) !important;
                border-radius: 22px !important;
                padding: 1.7rem 1.7rem 1.4rem 1.7rem !important;
                box-shadow: 0 20px 50px rgba(0, 0, 0, 0.06), inset 0 1px 0 rgba(255, 255, 255, 0.85) !important;
            }
            div[data-baseweb="input"] > div {
                background: rgba(255, 255, 255, 0.88) !important;
                border: 1px solid #D6D1C4 !important;
                border-radius: 12px !important;
                color: #1F2937 !important;
            }
            .stButton > button {
                background: #FFFFFF !important;
                border: 1px solid #DEDAD0 !important;
                border-radius: 999px !important;
                color: #2B2B2B !important;
                font-weight: 600 !important;
            }
            .stButton > button[kind="primary"] {
                background: #2B2B2B !important;
                border-color: #2B2B2B !important;
                color: #FFFFFF !important;
            }
            .stButton > button[kind="primary"] * {
                color: #FFFFFF !important;
            }
            .atlas-about-box {
                background: #FFFFFF; border: 1px solid #E2DFD7; border-radius: 22px;
                padding: 1.6rem 1.8rem; margin-top: 1.3rem;
                box-shadow: 0 12px 32px rgba(0,0,0,0.05);
            }
            .preview-img-card {
                background: #FFFFFF; border: 1px solid #E2DFD7; border-radius: 18px;
                padding: 0.85rem; box-shadow: 0 10px 26px rgba(0,0,0,0.05);
                margin-bottom: 0.8rem;
            }
            .oauth-row { display:flex; gap:10px; margin-top:0.5rem; }
            .oauth-btn {
                flex:1; display:flex; align-items:center; justify-content:center; gap:8px;
                background:#FFFFFF; border:1px solid #D6D1C4; border-radius:999px;
                padding:0.55rem 0.8rem; font-size:0.84rem; font-weight:700; color:#1F2937 !important;
                text-decoration:none !important; box-shadow:0 2px 8px rgba(0,0,0,0.04);
            }
            .oauth-btn:hover { background:#F9FAFB; border-color:#111827; }
            </style>
            """,
            unsafe_allow_html=True,
        )

        _, nav_l, nav_r, _ = st.columns([1.4, 1, 1, 1.4])
        with nav_l:
            if st.button(
                "🔐 Iniciar Sesión",
                use_container_width=True,
                type="primary" if st.session_state["landing_tab"] == "login" else "secondary",
            ):
                st.session_state["landing_tab"] = "login"
                st.rerun()
        with nav_r:
            if st.button(
                "✨ Cómo es ATLAS",
                use_container_width=True,
                type="primary" if st.session_state["landing_tab"] == "preview" else "secondary",
            ):
                st.session_state["landing_tab"] = "preview"
                st.rerun()

        st.write("")

        if st.session_state["landing_tab"] == "preview":
            st.markdown(
                """
<div style="text-align:center;font-size:2.05rem;font-weight:900;color:#1F2937;margin-top:0.4rem;">Así es ATLAS por dentro</div>
<div style="text-align:center;font-size:0.96rem;color:#4B5563;margin-bottom:1.4rem;">Inteligencia artificial de trading creada para analizar mercados reales en segundos</div>
""",
                unsafe_allow_html=True,
            )

            assets_dir = Path(__file__).parent / "assets"
            p_cols = st.columns(3, gap="medium")
            previews = [
                (assets_dir / "preview_dashboard.jpg", "📊 Tablero Principal y Velas Japonesas", "Gráficos reales con velas japonesas, indicadores institucionales, soporte/techo y medidor de confianza en vivo."),
                (assets_dir / "preview_otc.jpg", "⚡ Escáner OTC y Scripts Listos", "Temporalidades de 1min a 1hr para cualquier bróker con scripts listos para IQ Option y TradingView."),
                (assets_dir / "preview_nube.jpg", "☁️ Nube Adaptativa y Voz en Español", "Aprende de tus videos, recuerda tus reglas y te habla automáticamente con voz natural."),
            ]
            for col, (img_p, title_p, desc_p) in zip(p_cols, previews):
                with col:
                    st.markdown('<div class="preview-img-card">', unsafe_allow_html=True)
                    if img_p.exists():
                        st.image(str(img_p), use_container_width=True)
                    st.markdown(
                        f'<div style="font-weight:800;font-size:0.98rem;margin-top:0.45rem;color:#111827;">{title_p}</div>'
                        f'<div style="font-size:0.83rem;color:#4B5563;margin-top:0.2rem;">{desc_p}</div></div>',
                        unsafe_allow_html=True,
                    )

            st.markdown(
                """
<div class="atlas-about-box">
<div style="font-size:1.25rem;font-weight:800;color:#111827;margin-bottom:0.45rem;">🌐 ¿Qué es ATLAS y quién la creó?</div>
<div style="font-size:0.93rem;color:#374151;line-height:1.6;">
<strong>ATLAS</strong> es una plataforma autónoma de inteligencia cuantitativa para el trading en <strong>Spot, Futuros y Opciones OTC</strong>. Combina datos reales de mercado en vivo, análisis multi-indicador con velas japonesas, detección de régimen de mercado, aprendizaje en la Nube y voz neural en español para ayudarte a tomar decisiones con disciplina y sin ruido.
<br><br>
Fue creada y desarrollada por <strong>Rojas Corporation</strong> (Venezuela, 2026) con la misión de poner herramientas de análisis de nivel institucional al alcance de cualquier trader desde su PC o celular.
</div>
</div>
""",
                unsafe_allow_html=True,
            )
        else:
            login_svg_logo = '<svg viewBox="0 0 360 120" width="440" xmlns="http://www.w3.org/2000/svg" style="display:block;max-width:100%;margin-bottom:0.8rem;"><circle cx="48" cy="24" r="4.5" fill="none" stroke="#2B2B2B" stroke-width="2.4"/><polyline points="52.5,24 115,24 126,15 162,15" fill="none" stroke="#2B2B2B" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/><polyline points="174,15 244,15 256,24 307.5,24" fill="none" stroke="#2B2B2B" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/><circle cx="312" cy="24" r="4.5" fill="none" stroke="#2B2B2B" stroke-width="2.4"/><polyline points="105,10 154,10 160,15" fill="none" stroke="#2B2B2B" stroke-width="2" stroke-linecap="round"/><polyline points="186,10 248,10 242,15" fill="none" stroke="#2B2B2B" stroke-width="2" stroke-linecap="round"/><text x="180" y="79" text-anchor="middle" font-family="Inter, Arial Black, sans-serif" font-weight="900" font-size="60" letter-spacing="3" fill="#2B2B2B">ATLAS</text><circle cx="48" cy="96" r="4.5" fill="none" stroke="#2B2B2B" stroke-width="2.4"/><polyline points="52.5,96 115,96 126,105 198,105" fill="none" stroke="#2B2B2B" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/><polyline points="210,105 244,105 256,96 307.5,96" fill="none" stroke="#2B2B2B" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/><circle cx="312" cy="96" r="4.5" fill="none" stroke="#2B2B2B" stroke-width="2.4"/><polyline points="108,110 165,110 172,105" fill="none" stroke="#2B2B2B" stroke-width="2" stroke-linecap="round"/><polyline points="202,110 236,110 230,105" fill="none" stroke="#2B2B2B" stroke-width="2" stroke-linecap="round"/></svg>'

            col_brand, col_auth = st.columns([1.1, 1.1], gap="large")

            with col_brand:
                st.markdown(
                    f"""
<div style="padding:2.0rem 1rem 1rem 0.2rem;">
{login_svg_logo}
<div style="font-size:2.4rem;font-weight:800;color:#2B2B2B;line-height:1.15;margin-top:0.5rem;">
Tu IA para el trading
</div>
<div style="font-size:0.95rem;color:#57534E;margin-top:0.75rem;max-width:420px;line-height:1.5;">
Velas japonesas en tiempo real, escáner OTC multi-bróker, memoria en la nube y voz neural en español.
</div>
</div>
""",
                    unsafe_allow_html=True,
                )

            with col_auth:
                tab_login, tab_reg = st.tabs(["Iniciar sesión", "Crear cuenta"])

                with tab_login:
                    with st.form("login_form"):
                        email_in = st.text_input("Correo", key="login_email", placeholder="tu@correo.com")
                        pw_in = st.text_input("Contraseña", type="password", key="login_pw", placeholder="Tu contraseña")
                        submit_login = st.form_submit_button("Entrar a ATLAS", type="primary", use_container_width=True)

                    if submit_login:
                        if not email_in.strip() or not pw_in:
                            _show_auth_alert("Escribe tu correo y tu contraseña para continuar.", "error")
                        else:
                            user = authenticate_user(email_in, pw_in)
                            if user:
                                st.session_state["user"] = user
                                st.session_state["atlas_theme"] = user.get("theme", "crema")
                                st.session_state["voice_auto"] = user.get("voice_auto", True)
                                st.session_state["welcome_spoken"] = False
                                st.rerun()
                            else:
                                _show_auth_alert("Correo o contraseña incorrectos. Verifica tus datos o usa '¿Olvidaste tu contraseña?'.", "error")

                    with st.expander("🔑 ¿Olvidaste tu contraseña?"):
                        rst_email = st.text_input("Tu correo registrado", key="rst_email", placeholder="tu@correo.com")
                        if st.button("Enviar código de recuperación al correo", key="btn_send_rst", use_container_width=True):
                            if "@" not in rst_email:
                                _show_auth_alert("Ingresa un correo válido.", "error")
                            else:
                                ok_code, res_code = create_password_reset_code(rst_email)
                                if not ok_code:
                                    _show_auth_alert(res_code, "error")
                                else:
                                    sent_ok, sent_msg = send_reset_email(rst_email.strip().lower(), res_code)
                                    _show_auth_alert(sent_msg, "success" if sent_ok else "info")

                        rst_code = st.text_input("Código de 6 dígitos recibido", key="rst_code", placeholder="123456")
                        rst_new_pw = st.text_input("Nueva contraseña", type="password", key="rst_new_pw", placeholder="Mínimo 6 caracteres")
                        if st.button("Cambiar contraseña", key="btn_apply_rst", type="primary", use_container_width=True):
                            if len(rst_new_pw) < 6:
                                _show_auth_alert("La nueva contraseña debe tener al menos 6 caracteres.", "error")
                            else:
                                ok_r, msg_r = reset_password_with_code(rst_email, rst_code, rst_new_pw)
                                _show_auth_alert(msg_r, "success" if ok_r else "error")

                with tab_reg:
                    with st.form("register_form"):
                        name = st.text_input("Nombre", placeholder="Tu nombre")
                        email = st.text_input("Correo", placeholder="tu@correo.com")
                        password = st.text_input("Contraseña", type="password", placeholder="Mínimo 6 caracteres")
                        submit_reg = st.form_submit_button("Crear cuenta y entrar", type="primary", use_container_width=True)

                    if submit_reg:
                        if len(name.strip()) < 2 or "@" not in email or len(password) < 6:
                            _show_auth_alert("Ingresa tu nombre, un correo válido y una contraseña de al menos 6 caracteres.", "error")
                        else:
                            ok, msg = register_user(name, email, password)
                            if ok:
                                st.session_state["user"] = {
                                    "name": name.strip(),
                                    "email": email.strip().lower(),
                                    "avatar": "🦊",
                                    "avatar_b64": "",
                                    "theme": "crema",
                                    "voice_auto": True,
                                    "created_at": datetime.now().strftime("%Y-%m-%d"),
                                }
                                st.session_state["atlas_theme"] = "crema"
                                st.session_state["voice_auto"] = True
                                st.session_state["welcome_spoken"] = False
                                st.rerun()
                            else:
                                _show_auth_alert(msg, "error")

                # Opciones de inicio rápido con Google, Facebook y X
                st.markdown(
                    '<div style="text-align:center;color:#6B7280;font-size:0.82rem;font-weight:600;margin:0.9rem 0 0.45rem 0;">— o continúa con —</div>',
                    unsafe_allow_html=True,
                )
                base_url = _get_secret("APP_BASE_URL")
                g_id = _get_secret("GOOGLE_CLIENT_ID")
                f_id = _get_secret("FACEBOOK_APP_ID")
                x_id = _get_secret("X_CLIENT_ID")

                oc1, oc2, oc3 = st.columns(3)
                with oc1:
                    if g_id and base_url:
                        g_url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
                            "client_id": g_id, "redirect_uri": base_url, "response_type": "code",
                            "scope": "openid email profile", "state": "google",
                        })
                        st.link_button("🔵 Google", g_url, use_container_width=True)
                    else:
                        if st.button("🔵 Google", key="oauth_g_btn", use_container_width=True):
                            _show_auth_alert("Para activar el acceso con Google, agrega GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET y APP_BASE_URL en Streamlit Secrets.", "info")
                with oc2:
                    if f_id and base_url:
                        f_url = "https://www.facebook.com/v19.0/dialog/oauth?" + urlencode({
                            "client_id": f_id, "redirect_uri": base_url,
                            "scope": "email,public_profile", "state": "facebook",
                        })
                        st.link_button("🔷 Facebook", f_url, use_container_width=True)
                    else:
                        if st.button("🔷 Facebook", key="oauth_f_btn", use_container_width=True):
                            _show_auth_alert("Para activar el acceso con Facebook, agrega FACEBOOK_APP_ID, FACEBOOK_APP_SECRET y APP_BASE_URL en Streamlit Secrets.", "info")
                with oc3:
                    if x_id and base_url:
                        x_url = "https://twitter.com/i/oauth2/authorize?" + urlencode({
                            "response_type": "code", "client_id": x_id, "redirect_uri": base_url,
                            "scope": "tweet.read users.read", "state": "x",
                            "code_challenge": "atlas_pkce_verifier", "code_challenge_method": "plain",
                        })
                        st.link_button("✖️ X", x_url, use_container_width=True)
                    else:
                        if st.button("✖️ X", key="oauth_x_btn", use_container_width=True):
                            _show_auth_alert("Para activar el acceso con X, agrega X_CLIENT_ID, X_CLIENT_SECRET y APP_BASE_URL en Streamlit Secrets.", "info")

        st.markdown(
            """
<div style="text-align:center;color:#6B7280;font-size:0.84rem;font-weight:500;margin-top:3.5rem;">
Copyright © Rojas Corporation 2026
</div>
""",
            unsafe_allow_html=True,
        )

    st.stop()

auth_shell.empty()

# --- PANTALLA 2: BENTO DASHBOARD CREMA/BLANCO + TARJETA NEGRA + BARRA LATERAL FINA ---
user = st.session_state["user"]
active_tab = st.session_state["market_tab"]
first_name = user["name"].strip().split()[0]

theme_key = st.session_state.get("atlas_theme") or user.get("theme", "crema")
if theme_key not in ATLAS_THEMES:
    theme_key = "crema"
T = ATLAS_THEMES[theme_key]

st.markdown(
    f"""
    <style>
    .stApp {{
        background: {T['outer_bg']} !important;
        background-attachment: fixed;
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
        background-color: {T['sidebar_bg']} !important;
        color: #FFFFFF !important;
        width: 150px !important;
        min-width: 150px !important;
        max-width: 150px !important;
        border-radius: 24px !important;
        margin: 16px 0 16px 16px !important;
        height: calc(100vh - 32px) !important;
        border: 1px solid rgba(255, 255, 255, 0.08) !important;
        box-shadow: 0 25px 60px rgba(0, 0, 0, 0.45) !important;
    }}
    section[data-testid="stSidebar"] > div:first-child {{
        background-color: transparent !important;
        padding: 0.85rem 0.55rem !important;
    }}
    section[data-testid="stSidebar"] * {{ color: #E5E7EB !important; }}
    section[data-testid="stSidebar"] .stButton > button {{
        background: transparent !important;
        border: 1px solid transparent !important;
        border-radius: 14px !important;
        color: #9CA3AF !important;
        font-size: 0.82rem !important;
        font-weight: 600 !important;
        padding: 0.45rem 0.55rem !important;
        justify-content: flex-start !important;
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
    .bento-kpi-white {{
        background: {T['card_bg']}; border: 1px solid {T['card_border']}; border-radius: 18px;
        padding: 1rem 1.15rem; box-shadow: 0 4px 16px rgba(0, 0, 0, 0.03);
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

# --- BARRA LATERAL NEGRA ULTRA FINA ---
with st.sidebar:
    st.markdown(a_logo_44, unsafe_allow_html=True)

    for tab_id, tab_lbl in [("Spot", "⚡ Spot"), ("Futuros", "📈 Futuros"), ("OTC", "📷 OTC"), ("Nube", "☁️ Nube")]:
        is_active = active_tab == tab_id and st.session_state["active_view"] == "dashboard"
        if st.button(tab_lbl, use_container_width=True, type="primary" if is_active else "secondary"):
            st.session_state["market_tab"] = tab_id
            st.session_state["active_view"] = "dashboard"
            st.rerun()

    st.markdown("<div style='height:95px;'></div>", unsafe_allow_html=True)
    st.divider()

    if st.button("⚙️ Config", use_container_width=True):
        st.session_state["active_view"] = "settings"
        st.rerun()
    if st.button("🚪 Salir", use_container_width=True):
        st.session_state["user"] = None
        st.rerun()

    if user.get("avatar_b64"):
        sb_av = f'<div class="avatar-circle" style="margin:0.5rem auto;"><img src="data:image/png;base64,{user["avatar_b64"]}" /></div>'
    else:
        sb_av = f'<div class="avatar-circle" style="margin:0.5rem auto;">{user.get("avatar", "🦊")}</div>'
    st.markdown(sb_av, unsafe_allow_html=True)
    if st.button("👤 Perfil", use_container_width=True):
        st.session_state["active_view"] = "profile"
        st.rerun()


# --- CABECERA PRINCIPAL CON EL MONOGRAMA A JUNTO A LA BIENVENIDA ---
if user.get("avatar_b64"):
    top_av = f'<div class="avatar-circle" style="width:34px;height:34px;font-size:1rem;"><img src="data:image/png;base64,{user["avatar_b64"]}" /></div>'
else:
    top_av = f'<div class="avatar-circle" style="width:34px;height:34px;font-size:1rem;">{user.get("avatar", "🦊")}</div>'

if st.session_state.get("voice_auto", True) and not st.session_state.get("welcome_spoken", False):
    st.session_state["welcome_spoken"] = True
    speak_atlas(f"Hola {first_name}, bienvenida de nuevo a ATLAS. Ya estoy conectada y lista para analizar el mercado contigo.", autoplay=True)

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
    cur_t = st.session_state.get("atlas_theme", "crema")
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
        "🔊 Voz automática (ATLAS habla por sí sola al analizar)",
        value=st.session_state.get("voice_auto", True),
    )

    st.session_state["elevenlabs_key"] = st.text_input(
        "Clave API ElevenLabs (voz personalizada)",
        value=st.session_state.get("elevenlabs_key", _get_secret("ELEVENLABS_API_KEY")),
        type="password",
    )
    st.session_state["gemini_key"] = st.text_input(
        "Clave API Gemini (chat, OTC visual y estudio de videos)",
        value=st.session_state.get("gemini_key", _get_secret("GEMINI_API_KEY")),
        type="password",
    )

    c_s1, c_s2 = st.columns(2)
    with c_s1:
        if st.button("💾 Guardar ajustes y tema", type="primary", use_container_width=True):
            st.session_state["atlas_theme"] = sel_theme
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
@st.cache_data(ttl=3600, show_spinner=False)
def cached_global_pairs(futures: bool) -> list[str]:
    return list_all_crypto_pairs(futures=futures)


@st.cache_data(ttl=300, show_spinner=False)
def cached_scan(ticker: str, period: str, interval: str, goal: str):
    df = load_market_data(ticker=ticker, period=period, interval=interval)
    regime = detect_market_regime(df)
    ranking = run_strategy_tournament(df, goal=goal)
    return df, regime, ranking


@st.cache_data(ttl=60, show_spinner=False)
def cached_otc_scan(ticker: str, tf_label: str):
    return load_resampled_intraday(ticker=ticker, tf_label=tf_label)


def render_clean_area_chart(df, ticker: str, sl_price: float | None = None, tp_price: float | None = None):
    sub = df.tail(90).copy()
    sub["EMA20"] = ta.ema(df["Close"], length=20).tail(90)
    sub["EMA50"] = ta.ema(df["Close"], length=50).tail(90)
    t_cfg = ATLAS_THEMES.get(st.session_state.get("atlas_theme", "crema"), ATLAS_THEMES["crema"])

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
    st.plotly_chart(fig, use_container_width=True)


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
    st.plotly_chart(fig, use_container_width=True)


# ==============================================================================
# TAB 1: NUBE (MEMORIA ADAPTATIVA DE ATLAS + ESTUDIO DE VIDEOS)
# ==============================================================================
if active_tab == "Nube":
    memories = get_memories(user["email"], limit=100)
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
        st.caption("Sube un video de trading (.mp4, .mov, .webm) o pega un enlace/tema para que Atlas extraiga reglas y las guarde en su memoria.")

        gemini_key = st.text_input(
            "Clave API de Gemini (necesaria para estudiar videos)",
            value=st.session_state.get("gemini_key", _get_secret("GEMINI_API_KEY")),
            type="password",
            key="nube_gemini_key",
        )
        video_file = st.file_uploader("Sube un video para estudiar", type=["mp4", "mov", "webm", "mkv"])
        yt_link = st.text_input("O pega un enlace de YouTube / notas de estudio", placeholder="https://youtu.be/...")

        if st.button("🧠 Estudiar y Guardar en Memoria", type="primary", use_container_width=True):
            if not gemini_key:
                st.warning("Ingresa tu clave gratuita de Gemini API arriba para que Atlas estudie el video.")
            elif video_file is None and not yt_link.strip():
                st.warning("Sube un video o pega un enlace para que Atlas lo estudie.")
            else:
                try:
                    from google import genai

                    client = genai.Client(api_key=gemini_key)
                    study_prompt = (
                        "Eres Atlas, una IA de trading que está estudiando este material para mejorar sus entradas. "
                        "Extrae en español de forma clara y accionable:\n"
                        "1. Estrategia o patrón principal enseñado.\n"
                        "2. Condiciones exactas de entrada (COMPRA / VENTA) y temporalidad.\n"
                        "3. Reglas de gestión de riesgo o errores que evitar."
                    )
                    with st.spinner("ATLAS está viendo y estudiando el material..."):
                        if video_file is not None:
                            suffix = Path(video_file.name).suffix or ".mp4"
                            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                                tmp.write(video_file.read())
                                tmp_path = tmp.name
                            uploaded_v = client.files.upload(file=tmp_path)
                            resp = client.models.generate_content(
                                model="gemini-2.5-flash",
                                contents=[uploaded_v, study_prompt],
                            )
                            title_mem = f"Estudio de video: {video_file.name}"
                        else:
                            resp = client.models.generate_content(
                                model="gemini-2.5-flash",
                                contents=f"{study_prompt}\nMaterial / enlace: {yt_link}",
                            )
                            title_mem = f"Estudio: {yt_link[:45]}"

                    add_memory(user["email"], "Estudio Video", title_mem, resp.text, outcome="Aprendido")
                    st.success("¡Estudiado y guardado en la memoria de ATLAS!")
                    st.markdown(resp.text)
                except ImportError:
                    st.error("Ejecuta `pip install google-genai` en tu terminal.")
                except Exception as exc:
                    st.error(f"Error al estudiar el material: {exc}")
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
# TAB 2: OTC (PARES DE TODOS LOS BRÓKERS + BOTONES DE TIEMPO + ESCÁNER FOTO)
# ==============================================================================
elif active_tab == "OTC":
    otc_mode_pair, otc_mode_scripts, otc_mode_photo = st.tabs(["📊 Pares y Temporalidades (Todos los Brókers)", "📜 Scripts y Efectividad", "📷 Escáner Visual (Foto / Cámara)"])

    with otc_mode_pair:
        st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
        b_col, p_col = st.columns([1, 1.4])
        with b_col:
            broker = st.selectbox("Bróker", options=OTC_BROKERS, key="otc_broker")
        with p_col:
            all_ccxt = cached_global_pairs(futures=False)
            pair_keys = list(OTC_PAIRS.keys()) + [p for p in all_ccxt if p not in OTC_PAIRS] + ["CUSTOM"]
            sel_pair = st.selectbox(
                f"Moneda / Par ({len(pair_keys)-1} disponibles)",
                options=pair_keys,
                format_func=lambda k: "Otro (escribir par)" if k == "CUSTOM" else (f"{OTC_PAIRS[k]} ({k})" if k in OTC_PAIRS else k),
                key="otc_pair_sel",
            )

        otc_ticker = (
            st.text_input("Escribe el par exacto", value="EURUSD=X", key="otc_custom_pair").strip().upper()
            if sel_pair == "CUSTOM"
            else sel_pair
        )

        st.markdown("**Selecciona la temporalidad de entrada:**")
        tf_cols = st.columns(8)
        for idx, tf_lbl in enumerate(OTC_TIMEFRAMES):
            with tf_cols[idx]:
                if st.button(
                    tf_lbl,
                    key=f"tf_btn_{tf_lbl}",
                    use_container_width=True,
                    type="primary" if st.session_state["otc_tf"] == tf_lbl else "secondary",
                ):
                    st.session_state["otc_tf"] = tf_lbl
                    st.rerun()

        selected_tf = st.session_state["otc_tf"]
        st.caption(
            f"Bróker: **{broker}** · Par: **{otc_ticker}** · Tiempo: **{selected_tf}** "
            "(En OTC privados sin API pública, Atlas analiza la estructura real subyacente del par en esa temporalidad exacta)."
        )

        try:
            with st.spinner(f"ATLAS está buscando entrada en {otc_ticker} ({selected_tf})..."):
                df_otc = cached_otc_scan(otc_ticker, selected_tf)

            last_p = float(df_otc["Close"].iloc[-1])
            rsi7 = float(ta.rsi(df_otc["Close"], length=7).iloc[-1])
            ema9 = float(ta.ema(df_otc["Close"], length=9).iloc[-1])
            ema21 = float(ta.ema(df_otc["Close"], length=21).iloc[-1])
            stoch = ta.stoch(df_otc["High"], df_otc["Low"], df_otc["Close"], k=5, d=3)
            stoch_k = float(stoch.iloc[-1, 0]) if stoch is not None and not stoch.dropna().empty else 50.0
            bb = ta.bbands(df_otc["Close"], length=14, std=2.0)
            bb_low = float(bb[[c for c in bb.columns if c.startswith("BBL_")][0]].iloc[-1])
            bb_up = float(bb[[c for c in bb.columns if c.startswith("BBU_")][0]].iloc[-1])

            # Lógica multi-confluencia para buscar entrada precisa en el tiempo pedido
            bull_score = 0
            bear_score = 0
            if ema9 > ema21:
                bull_score += 30
            else:
                bear_score += 30
            if rsi7 <= 35:
                bull_score += 30
            elif rsi7 >= 65:
                bear_score += 30
            if stoch_k <= 25:
                bull_score += 20
            elif stoch_k >= 75:
                bear_score += 20
            if last_p <= bb_low:
                bull_score += 20
            elif last_p >= bb_up:
                bear_score += 20

            next_min = (datetime.now() + timedelta(minutes=2)).strftime("%I:%M %p").lstrip("0")
            pair_spoken = OTC_PAIRS.get(otc_ticker, otc_ticker).replace("/", " ")

            if bull_score >= 60:
                otc_cls = "sig-badge-buy"
                otc_msg = f"● ENTRADA ENCONTRADA: COMPRAR / CALL ({otc_ticker}) a {selected_tf} • Hora: {next_min} ({bull_score}% confluencia)"
                otc_voice = (
                    f"Hola {first_name}, en {pair_spoken} a {selected_tf} encontré entrada de compra fuerte. "
                    f"Te recomiendo comprar alrededor de las {next_min} con expiración a {selected_tf}."
                )
                conf_pct = float(bull_score)
            elif bear_score >= 60:
                otc_cls = "sig-badge-sell"
                otc_msg = f"● ENTRADA ENCONTRADA: VENDER / PUT ({otc_ticker}) a {selected_tf} • Hora: {next_min} ({bear_score}% confluencia)"
                otc_voice = (
                    f"Hola {first_name}, en {pair_spoken} a {selected_tf} encontré entrada de venta fuerte. "
                    f"Te recomiendo vender alrededor de las {next_min} con expiración a {selected_tf}."
                )
                conf_pct = float(bear_score)
            else:
                otc_cls = "sig-badge-wait"
                otc_msg = f"● NO HAY ENTRADA CLARA EN {otc_ticker} ({selected_tf}) — Esperar mejor confluencia"
                otc_voice = (
                    f"Hola {first_name}, en {pair_spoken} a {selected_tf} por ahora no hay operación visible. "
                    f"Espera una mejor confirmación antes de entrar."
                )
                conf_pct = float(max(bull_score, bear_score))

            c_otc_l, c_otc_r = st.columns([2.1, 1.0], gap="medium")
            with c_otc_l:
                st.markdown(f'<div class="{otc_cls}">{otc_msg}</div>', unsafe_allow_html=True)
                render_clean_area_chart(df_otc, f"{otc_ticker} ({selected_tf})")
            with c_otc_r:
                st.markdown('<div class="bento-black-card">', unsafe_allow_html=True)
                st.markdown(f"**Confluencia {selected_tf}**")
                render_ring_gauge(conf_pct)
                st.markdown(
                    f"""
<div style="display:flex;justify-content:space-between;padding:0.35rem 0.2rem;border-top:1px solid rgba(255,255,255,0.12);">
<span style="color:#9CA3AF;font-size:0.80rem;">Precio</span>
<span style="color:#FFFFFF;font-weight:700;">{last_p:,.5f}</span>
</div>
<div style="display:flex;justify-content:space-between;padding:0.25rem 0.2rem;">
<span style="color:#9CA3AF;font-size:0.80rem;">RSI (7)</span>
<span style="color:#4ADE80;font-weight:700;">{rsi7:.1f}</span>
</div>
<div style="display:flex;justify-content:space-between;padding:0.25rem 0.2rem;">
<span style="color:#9CA3AF;font-size:0.80rem;">Estocástico</span>
<span style="color:#FFFFFF;font-weight:700;">{stoch_k:.1f}</span>
</div>
""",
                    unsafe_allow_html=True,
                )
                st.markdown("</div>", unsafe_allow_html=True)

            if st.session_state.get("voice_auto") or st.button("🔊 Escuchar entrada OTC de Atlas", use_container_width=True):
                speak_atlas(otc_voice, autoplay=True)

            if st.button("☁️ Guardar este análisis OTC en la Nube", use_container_width=True):
                add_memory(user["email"], f"OTC {broker}", f"{otc_ticker} ({selected_tf})", otc_msg, outcome="pendiente")
                st.success("Guardado en tu Nube para que ATLAS aprenda de este resultado.")

        except Exception as exc:
            st.error(f"No se pudo escanear {otc_ticker} en {selected_tf}: {exc}")

        st.markdown("</div>", unsafe_allow_html=True)

    with otc_mode_scripts:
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

    with otc_mode_photo:
        st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
        st.subheader("Escáner Visual OTC")
        st.caption("Captura o sube la imagen de cualquier gráfico OTC de tu bróker y ATLAS leerá la estructura y señal.")

        api_key = st.text_input(
            "Clave API de Gemini (gratis en aistudio.google.com)",
            value=st.session_state.get("gemini_key", _get_secret("GEMINI_API_KEY")),
            type="password",
        )

        tab_up, tab_cam = st.tabs(["Subir captura", "Cámara del teléfono"])
        with tab_up:
            uploaded = st.file_uploader("Captura del gráfico OTC", type=["png", "jpg", "jpeg", "webp"])
        with tab_cam:
            camera_img = st.camera_input("Escanear gráfico con cámara")

        img_file = camera_img or uploaded
        if img_file is not None:
            image = Image.open(img_file)
            st.image(image, caption="Gráfico capturado", use_container_width=True)

            if st.button("Escanear Gráfico OTC con ATLAS", type="primary", use_container_width=True):
                if not api_key:
                    st.warning("Ingresa tu clave de Gemini API arriba para activar el escáner visual.")
                else:
                    try:
                        from google import genai

                        client = genai.Client(api_key=api_key)
                        mem_ctx = get_memory_context_text(user["email"], max_items=8)
                        prompt = (
                            f"Eres Atlas, una IA analista técnica cuantitativa. Reglas y memoria aprendida del usuario:\n{mem_ctx}\n\n"
                            "Analiza esta captura de un gráfico OTC y responde en español de forma clara y directa:\n"
                            "1. Tendencia dominante y estructura.\n"
                            "2. Patrones de velas y zonas de soporte/resistencia.\n"
                            "3. Señal sugerida (COMPRAR, VENDER o ESPERAR) y nivel de invalidación."
                        )
                        with st.spinner("ATLAS está escaneando el gráfico..."):
                            resp = client.models.generate_content(model="gemini-2.5-flash", contents=[prompt, image])
                        st.session_state["otc_last_analysis"] = resp.text
                        add_memory(user["email"], "OTC Visual", "Análisis de captura", resp.text[:300], outcome="pendiente")
                    except ImportError:
                        st.error("Falta instalar el SDK de Gemini: ejecuta `pip install google-genai` en tu terminal.")
                    except Exception as exc:
                        st.error(f"No se pudo analizar la imagen: {exc}")

        if "otc_last_analysis" in st.session_state:
            st.markdown(st.session_state["otc_last_analysis"])
            if st.session_state.get("voice_auto") or st.button("🔊 Escuchar análisis visual de Atlas", use_container_width=True):
                speak_atlas(st.session_state["otc_last_analysis"][:600], autoplay=True)
        st.markdown("</div>", unsafe_allow_html=True)


# ==============================================================================
# TAB 3 & 4: SPOT Y FUTUROS (BENTO DASHBOARD COMPLETO)
# ==============================================================================
else:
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
        interval = st.selectbox("Velas", options=["1d", "1h", "15m"], index=0, key=f"int_{active_tab}")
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

    if ticker:
        try:
            with st.spinner(f"ATLAS está escaneando {ticker}..."):
                df, regime, ranking = cached_scan(ticker, period, interval, goal)

            last_price = float(df["Close"].iloc[-1])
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
<div class="bento-kpi-val">${last_price:,.2f}</div>
<span class="bento-kpi-delta">{interval} en vivo</span>
</div>
<div class="bento-kpi-white">
<div class="bento-kpi-top"><span class="bento-kpi-lbl">Régimen Actual</span><span class="bento-kpi-ico">📊</span></div>
<div class="bento-kpi-val" style="font-size:1.15rem;">{regime['regime_label']}</div>
<span class="bento-kpi-delta">{regime['confidence']:.0%} conf.</span>
</div>
<div class="bento-kpi-white">
<div class="bento-kpi-top"><span class="bento-kpi-lbl">Soporte (20v)</span><span class="bento-kpi-ico">🛡️</span></div>
<div class="bento-kpi-val">${support_20:,.2f}</div>
<span class="bento-kpi-delta">Techo ${resist_20:,.2f}</span>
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

            bull_trend = last_price > ema20_now and ema20_now > ema50_now and macd_hist >= 0
            bear_trend = last_price < ema20_now and ema20_now < ema50_now and macd_hist <= 0

            if (winner["last_entry"] and macd_hist >= 0) or (bull_trend and 50 <= rsi_now <= 68):
                pressure_phrase = "fuerte compra con entrada de volumen y poca venta" if vol_ratio > 1.15 else "poca venta y fuerte compra"
                reason_phrase = f"La estrategia {winner['strategy']} lidera con {winner['return_pct']:.1f}% de retorno y el RSI está en {rsi_now:.0f} puntos"
                action_phrase = f"te recomiendo que compres alrededor de las {next_window}"
                sig_cls = "sig-badge-buy"
                sig_txt = f"● COMPRAR ({ticker}) — Hora: {next_window} | SL: ${last_price - 1.5*atr_val:,.2f} | TP: ${last_price + 2.5*atr_val:,.2f}"
                sig_voice = f"comprar alrededor de las {next_window}"
                buy_pct = 78
            elif rsi_now >= 72:
                pressure_phrase = "fuerte compra, pero ya entró en zona de sobrecompra"
                reason_phrase = f"El RSI subió a {rsi_now:.0f} y podría corregir pronto"
                action_phrase = f"te recomiendo asegurar ganancias o esperar retroceso antes de las {next_window}"
                sig_cls = "sig-badge-sell"
                sig_txt = f"● SOBRECOMPRA / ASEGURAR ({ticker}) — {next_window}"
                sig_voice = "asegurar ganancias por sobrecompra"
                buy_pct = 62
            elif (winner["last_exit"] and macd_hist <= 0) or (bear_trend and 32 <= rsi_now <= 48):
                pressure_phrase = "poca compra y fuerte venta"
                reason_phrase = f"Está por debajo de sus medias móviles con RSI en {rsi_now:.0f} y presión bajista"
                action_phrase = f"te recomiendo que vendas o protejas capital alrededor de las {next_window}"
                sig_cls = "sig-badge-sell"
                sig_txt = f"● VENDER ({ticker}) — Hora: {next_window} | SL: ${last_price + 1.5*atr_val:,.2f} | TP: ${last_price - 2.5*atr_val:,.2f}"
                sig_voice = f"vender alrededor de las {next_window}"
                buy_pct = 24
            elif rsi_now <= 28:
                pressure_phrase = "fuerte venta, pero está tocando zona de sobreventa"
                reason_phrase = f"El RSI cayó a {rsi_now:.0f}, cerca de un posible rebote técnico"
                action_phrase = f"vigila una posible entrada de rebote alrededor de las {next_window}"
                sig_cls = "sig-badge-wait"
                sig_txt = f"● ZONA DE REBOTE ({ticker}) — Vigilar {next_window}"
                sig_voice = f"vigilar posible rebote a las {next_window}"
                buy_pct = 38
            else:
                if ret_20 > 0.025:
                    pressure_phrase = "algo más de compra que venta, aunque sin gatillo claro"
                    buy_pct = 58
                elif ret_20 < -0.025:
                    pressure_phrase = "debilidad compradora y ligera presión vendedora"
                    buy_pct = 42
                else:
                    pressure_phrase = "equilibrio entre compra y venta en un mercado lateral"
                    buy_pct = 50
                reason_phrase = f"El régimen actual es {regime['regime_label']} con RSI en {rsi_now:.0f}"
                action_phrase = "por ahora no hay operación visible"
                sig_cls = "sig-badge-wait"
                sig_txt = f"● NO HAY OPERACIÓN VISIBLE ({ticker})"
                sig_voice = "no hay operación visible"

            spoken_summary = (
                f"Hola {first_name}, mi análisis de hoy es que {asset_spoken} tiene {pressure_phrase}. "
                f"{reason_phrase}, así que {action_phrase}."
            )

            bento_left, bento_right = st.columns([2.15, 1.0], gap="medium")
            with bento_left:
                st.markdown('<div class="bento-white-card">', unsafe_allow_html=True)
                st.markdown(f'<div class="{sig_cls}">{sig_txt}</div>', unsafe_allow_html=True)
                sl_val = (last_price - 1.5*atr_val) if "COMPRAR" in sig_txt else ((last_price + 1.5*atr_val) if "VENDER" in sig_txt else None)
                tp_val = (last_price + 2.5*atr_val) if "COMPRAR" in sig_txt else ((last_price - 2.5*atr_val) if "VENDER" in sig_txt else None)
                render_clean_area_chart(df, ticker, sl_price=sl_val, tp_price=tp_val)
                st.markdown("</div>", unsafe_allow_html=True)

            with bento_right:
                st.markdown('<div class="bento-black-card">', unsafe_allow_html=True)
                st.markdown("**Confianza & Presión**")
                render_ring_gauge(regime["confidence"] * 100)
                st.markdown(
                    f"""
<div style="display:flex;justify-content:space-between;padding:0.35rem 0.2rem;border-top:1px solid rgba(255,255,255,0.12);">
<span style="color:#9CA3AF;font-size:0.80rem;">Compra</span>
<span style="color:#4ADE80;font-weight:700;">{buy_pct}%</span>
</div>
<div style="display:flex;justify-content:space-between;padding:0.25rem 0.2rem;">
<span style="color:#9CA3AF;font-size:0.80rem;">Win Rate</span>
<span style="color:#FFFFFF;font-weight:700;">{winner['win_rate_pct']:.1f}%</span>
</div>
<div style="display:flex;justify-content:space-between;padding:0.25rem 0.2rem;">
<span style="color:#9CA3AF;font-size:0.80rem;">RSI (14)</span>
<span style="color:#FFFFFF;font-weight:700;">{rsi_now:.1f}</span>
</div>
""",
                    unsafe_allow_html=True,
                )
                st.markdown("</div>", unsafe_allow_html=True)

            v_btn1, v_btn2 = st.columns([2, 1])
            with v_btn1:
                if st.session_state.get("voice_auto") or st.button("🔊 Escuchar diagnóstico de Atlas", use_container_width=True):
                    speak_atlas(spoken_summary, autoplay=True)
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
                    gemini_key = st.text_input(
                        "Clave API de Gemini",
                        value=st.session_state.get("gemini_key", _get_secret("GEMINI_API_KEY")),
                        type="password",
                        key=f"gem_key_{active_tab}",
                        placeholder="Pega tu API key de Gemini",
                    )
                    user_q = st.text_input("Pregunta", placeholder="¿Por qué ganó esta estrategia?", key=f"q_{active_tab}")
                    if st.button("Enviar a ATLAS", key=f"ask_{active_tab}", use_container_width=True) and user_q:
                        if not gemini_key:
                            st.warning("Ingresa tu clave gratuita de Gemini API (aistudio.google.com).")
                        else:
                            try:
                                from google import genai

                                client = genai.Client(api_key=gemini_key)
                                mem_ctx = get_memory_context_text(user["email"], max_items=10)
                                ctx = (
                                    f"Eres Atlas, una IA de trading cuantitativo. Responde en español al usuario {first_name}.\n"
                                    f"Memoria y reglas aprendidas en Nube:\n{mem_ctx}\n\n"
                                    f"Activo: {ticker} | Precio: {last_price:.4f} | Régimen: {regime['regime_label']} "
                                    f"(confianza {regime['confidence']:.0%}) | Volatilidad: {regime['recent_volatility_annualized']:.1%}.\n"
                                    f"Estrategia ganadora: {winner['strategy']} | Retorno OOS: {winner['return_pct']:.2f}% | "
                                    f"Sharpe: {winner['sharpe']:.2f} | Señal actual: {sig_voice}.\n"
                                    f"Pregunta del usuario: {user_q}"
                                )
                                with st.spinner("ATLAS está pensando..."):
                                    ans = client.models.generate_content(model="gemini-2.5-flash", contents=ctx)
                                st.markdown(ans.text)
                                if st.session_state.get("voice_auto"):
                                    speak_atlas(ans.text[:600], autoplay=True)
                            except ImportError:
                                st.error("Ejecuta `pip install google-genai` en tu terminal.")
                            except Exception as exc:
                                st.error(f"Error al consultar a ATLAS: {exc}")

        except Exception as exc:
            st.error(f"No se pudo escanear {ticker}: {exc}")