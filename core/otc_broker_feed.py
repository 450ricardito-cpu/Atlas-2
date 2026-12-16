import json
import time
from datetime import datetime, timezone
import pandas as pd

try:
    import websocket
except Exception:
    websocket = None


_TF_TO_SEC = {
    "5s": 5,
    "15s": 15,
    "30s": 30,
    "1min": 60,
    "2min": 120,
    "3min": 180,
    "4min": 240,
    "5min": 300,
    "10min": 600,
    "15min": 900,
    "1hr": 3600,
}

# Mapeo de tickers ATLAS -> símbolos OTC en Pocket Option / Quotex y Active IDs OTC en IQ Option
_IQ_OTC_IDS = {
    "EURUSD=X": 76,
    "GBPUSD=X": 77,
    "USDJPY=X": 78,
    "AUDUSD=X": 79,
    "USDCAD=X": 80,
    "EURGBP=X": 81,
    "EURJPY=X": 82,
    "GBPJPY=X": 83,
    "NZDUSD=X": 84,
    "USDCHF=X": 85,
    "EURCHF=X": 86,
    "GC=F": 215,
    "BTC-USD": 816,
    "ETH-USD": 817,
}

_PO_QX_SYMBOLS = {
    "EURUSD=X": "EURUSD_otc",
    "GBPUSD=X": "GBPUSD_otc",
    "USDJPY=X": "USDJPY_otc",
    "AUDUSD=X": "AUDUSD_otc",
    "USDCAD=X": "USDCAD_otc",
    "USDCHF=X": "USDCHF_otc",
    "NZDUSD=X": "NZDUSD_otc",
    "EURGBP=X": "EURGBP_otc",
    "EURJPY=X": "EURJPY_otc",
    "GBPJPY=X": "GBPJPY_otc",
    "AUDJPY=X": "AUDJPY_otc",
    "CADJPY=X": "CADJPY_otc",
    "EURCHF=X": "EURCHF_otc",
    "EURAUD=X": "EURAUD_otc",
    "GBPAUD=X": "GBPAUD_otc",
    "BTC-USD": "BTCUSD_otc",
    "ETH-USD": "ETHUSD_otc",
    "SOL-USD": "SOLUSD_otc",
    "GC=F": "XAUUSD_otc",
    "SI=F": "XAGUSD_otc",
    "^GSPC": "SP500_otc",
    "^NDX": "NAS100_otc",
    "^DJI": "US30_otc",
}


def _candles_to_df(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["Datetime"] = pd.to_datetime(df["ts"], unit="s", utc=True).dt.tz_convert(None)
    df = df.sort_values("Datetime").drop_duplicates("Datetime").set_index("Datetime")
    for col in ("Open", "High", "Low", "Close", "Volume"):
        if col not in df.columns:
            df[col] = 0.0
        df[col] = df[col].astype(float)
    return df[["Open", "High", "Low", "Close", "Volume"]]


def _fetch_iq_option(ticker: str, tf_label: str, ssid: str, count: int = 120) -> tuple[pd.DataFrame, str]:
    if websocket is None:
        return pd.DataFrame(), "Falta librería websocket-client."
    active_id = _IQ_OTC_IDS.get(ticker)
    if not active_id:
        return pd.DataFrame(), f"Par {ticker} sin ID OTC mapeado en IQ Option."
    sec = _TF_TO_SEC.get(tf_label, 60)
    ws = None
    try:
        ws = websocket.create_connection(
            "wss://iqoption.com/echo/websocket",
            timeout=6,
            origin="https://iqoption.com",
            header=["User-Agent: Mozilla/5.0"],
        )
        ws.send(json.dumps({"name": "ssid", "msg": ssid.strip()}))
        req_id = str(int(time.time() * 1000))
        to_ts = int(time.time())
        deadline = time.time() + 6.0
        sent_req = False
        while time.time() < deadline:
            raw = ws.recv()
            if not raw:
                continue
            msg = json.loads(raw)
            name = msg.get("name", "")
            if name == "profile" and not sent_req:
                if not msg.get("msg"):
                    return pd.DataFrame(), "SSID de IQ Option inválido o expirado."
                ws.send(json.dumps({
                    "name": "sendMessage",
                    "request_id": req_id,
                    "msg": {
                        "name": "get-candles",
                        "version": "2.0",
                        "body": {
                            "active_id": active_id,
                            "size": sec,
                            "to": to_ts,
                            "count": count,
                            "only_closed": False,
                        },
                    },
                }))
                sent_req = True
            elif name == "candles" and str(msg.get("request_id", "")) == req_id:
                candles = msg.get("msg", {}).get("candles", [])
                rows = [
                    {
                        "ts": int(c.get("from", 0)),
                        "Open": float(c.get("open", 0)),
                        "High": float(c.get("max", 0)),
                        "Low": float(c.get("min", 0)),
                        "Close": float(c.get("close", 0)),
                        "Volume": float(c.get("volume", 0)),
                    }
                    for c in candles
                    if c.get("from")
                ]
                df = _candles_to_df(rows)
                if not df.empty:
                    return df, f"✅ Feed OTC en vivo de IQ Option ({len(df)} velas)"
                return pd.DataFrame(), "IQ Option devolvió 0 velas para este activo."
        return pd.DataFrame(), "Tiempo agotado esperando velas de IQ Option."
    except Exception as exc:
        return pd.DataFrame(), f"No se pudo conectar a IQ Option: {str(exc)[:90]}"
    finally:
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass


def _fetch_socketio_broker(broker_name: str, url: str, origin: str, ticker: str, tf_label: str, ssid: str, count: int = 120) -> tuple[pd.DataFrame, str]:
    if websocket is None:
        return pd.DataFrame(), "Falta librería websocket-client."
    sym = _PO_QX_SYMBOLS.get(ticker)
    if not sym:
        return pd.DataFrame(), f"Par {ticker} sin símbolo OTC mapeado en {broker_name}."
    sec = _TF_TO_SEC.get(tf_label, 60)
    ws = None
    try:
        ws = websocket.create_connection(
            url,
            timeout=6,
            origin=origin,
            header=["User-Agent: Mozilla/5.0"],
        )
        ws.send("40")
        raw_ssid = ssid.strip()
        if raw_ssid.startswith("42["):
            auth_payload = raw_ssid
        elif broker_name == "Pocket Option":
            auth_payload = f'42["auth",{{"session":"{raw_ssid}","isDemo":1,"uid":0,"platform":2}}]'
        else:
            auth_payload = f'42["authorization",{{"session":"{raw_ssid}","isDemo":1}}]'

        ws.send(auth_payload)
        now_ts = int(time.time())
        if broker_name == "Pocket Option":
            hist_req = f'42["loadHistoryPeriod",{{"asset":"{sym}","index":{now_ts},"time":{now_ts},"offset":{count * sec},"period":{sec}}}]'
        else:
            hist_req = f'42["history/load",{{"asset":"{sym}","period":{sec},"time":{now_ts},"offset":{count * sec}}}]'
        ws.send(hist_req)

        deadline = time.time() + 6.0
        while time.time() < deadline:
            raw = ws.recv()
            if not raw:
                continue
            if raw == "2":
                ws.send("3")
                continue
            if raw.startswith("42"):
                try:
                    data = json.loads(raw[2:])
                except Exception:
                    continue
                if isinstance(data, list) and len(data) >= 2:
                    ev = str(data[0])
                    payload = data[1]
                    candles_raw = []
                    if isinstance(payload, dict):
                        candles_raw = payload.get("data") or payload.get("candles") or payload.get("history") or []
                    elif isinstance(payload, list):
                        candles_raw = payload
                    if ("history" in ev.lower() or "candle" in ev.lower()) and isinstance(candles_raw, list) and candles_raw:
                        rows = []
                        for c in candles_raw:
                            if isinstance(c, dict):
                                rows.append({
                                    "ts": int(c.get("time", c.get("ts", 0))),
                                    "Open": float(c.get("open", c.get("o", 0))),
                                    "High": float(c.get("high", c.get("h", 0))),
                                    "Low": float(c.get("low", c.get("l", 0))),
                                    "Close": float(c.get("close", c.get("c", 0))),
                                    "Volume": float(c.get("volume", 0)),
                                })
                            elif isinstance(c, list) and len(c) >= 5:
                                rows.append({
                                    "ts": int(c[0]),
                                    "Open": float(c[1]),
                                    "Close": float(c[2]),
                                    "High": float(c[3]),
                                    "Low": float(c[4]),
                                    "Volume": 0.0,
                                })
                        df = _candles_to_df(rows)
                        if not df.empty:
                            return df, f"✅ Feed OTC en vivo de {broker_name} ({len(df)} velas)"
        return pd.DataFrame(), f"{broker_name} bloqueó la conexión desde la nube o el SSID expiró (usando estructura subyacente)."
    except Exception as exc:
        return pd.DataFrame(), f"{broker_name} no respondió ({str(exc)[:75]}). Usando estructura subyacente."
    finally:
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass


def fetch_broker_otc_candles(broker: str, ticker: str, tf_label: str, ssid: str, count: int = 120) -> tuple[pd.DataFrame, str]:
    """Intenta obtener velas OTC en vivo directamente del bróker (IQ Option, Pocket Option o Quotex) usando el SSID del usuario."""
    if not ssid or not ssid.strip():
        return pd.DataFrame(), ""
    b = (broker or "").lower()
    if "iq" in b:
        return _fetch_iq_option(ticker, tf_label, ssid, count=count)
    if "pocket" in b:
        return _fetch_socketio_broker(
            "Pocket Option",
            "wss://api-eu.po.market/socket.io/?EIO=4&transport=websocket",
            "https://pocketoption.com",
            ticker,
            tf_label,
            ssid,
            count=count,
        )
    if "quotex" in b:
        return _fetch_socketio_broker(
            "Quotex",
            "wss://ws2.qxbroker.com/socket.io/?EIO=3&transport=websocket",
            "https://qxbroker.com",
            ticker,
            tf_label,
            ssid,
            count=count,
        )
    return pd.DataFrame(), f"Conector directo disponible para IQ Option, Pocket Option y Quotex (seleccionado: {broker})."
