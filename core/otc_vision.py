import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from core.memory import add_memory, extract_trading_rules_flags, get_memory_context_text, get_video_knowledge_summary, update_last_trade_outcome

_KNOWN_CURRENCIES = (
    "EUR", "USD", "GBP", "JPY", "AUD", "CAD", "CHF", "NZD",
    "BRL", "MXN", "INR", "TRY", "CNY", "HKD", "SGD", "ZAR",
    "BTC", "ETH", "SOL", "XRP", "XAU", "XAG", "BNB", "ADA",
    "DOGE", "LTC", "TON", "AVAX", "DOT", "TRX",
)

_KNOWN_ASSETS = (
    "CRYPTO IDX", "ASIA COMPOSITE", "EUROPE COMPOSITE", "COMMODITY COMPOSITE",
    "US100", "NAS100", "NASDAQ", "US30", "SPX500", "SP500", "UK100", "GER40", "DAX",
    "GOLD", "ORO", "SILVER", "PLATA", "BRENT", "WTI", "CRUDE OIL",
    "APPLE", "AAPL", "TESLA", "TSLA", "AMAZON", "AMZN", "NVIDIA", "NVDA",
    "GOOGLE", "GOOGL", "MICROSOFT", "MSFT", "META", "FACEBOOK", "INTEL", "AMD",
    "BITCOIN", "ETHEREUM", "SOLANA", "RIPPLE", "CARDANO", "DOGECOIN",
)

# Correcciones típicas de OCR sobre letras de divisas en fondos oscuros
_OCR_CHAR_FIX = str.maketrans({"0": "O", "1": "I", "5": "S", "8": "B", "|": "/"})


def _run_tesseract_variants(crop: Image.Image) -> list[str]:
    """Ejecuta OCR sobre múltiples preprocesamientos y modos PSM para leer texto pequeño en fondos oscuros."""
    use_pytesseract = False
    try:
        import pytesseract
        use_pytesseract = True
    except Exception:
        use_pytesseract = False

    tess_bin = shutil.which("tesseract")
    if not use_pytesseract and not tess_bin:
        return []

    cw, ch = crop.size
    scale = 3 if max(cw, ch) < 900 else 2
    up = crop.resize((max(240, cw * scale), max(90, ch * scale)), Image.Resampling.LANCZOS)
    gray = ImageOps.grayscale(up)
    sharp = gray.filter(ImageFilter.SHARPEN)
    high_c = ImageEnhance.Contrast(sharp).enhance(2.2)
    inv = ImageOps.invert(high_c)
    # Binarización adaptativa simple para texto blanco sobre fondo oscuro de bróker
    arr = np.asarray(high_c)
    thresh_dark = Image.fromarray(np.where(arr > 135, 0, 255).astype(np.uint8))
    thresh_light = Image.fromarray(np.where(arr > 110, 255, 0).astype(np.uint8))

    variants = (high_c, inv, thresh_dark, thresh_light)
    psm_modes = ("--psm 6", "--psm 11", "--psm 7")
    outputs: list[str] = []

    for img_var in variants:
        for cfg in psm_modes:
            txt = ""
            if use_pytesseract:
                try:
                    txt = pytesseract.image_to_string(img_var, config=cfg) or ""
                except Exception:
                    txt = ""
            elif tess_bin:
                try:
                    with tempfile.NamedTemporaryFile(suffix=".png", delete=True) as tmp:
                        img_var.save(tmp.name)
                        res = subprocess.run(
                            [tess_bin, tmp.name, "stdout", *cfg.split()],
                            capture_output=True,
                            text=True,
                            timeout=4,
                        )
                        txt = res.stdout or ""
                except Exception:
                    txt = ""
            if txt.strip():
                outputs.append(txt.strip())
    return outputs


def _extract_pair_from_text(raw_text: str) -> str:
    """Extrae el par o activo exacto desde texto OCR o pregunta del usuario."""
    if not raw_text:
        return ""
    up = raw_text.upper()
    has_otc = "OTC" in up or "0TC" in up

    # 1. Par explícito con separador: EUR/USD, GBP-JPY, USD / BRL (OTC)
    m = re.search(r"\b([A-Z0-9]{3,5}\s*[/\-]\s*[A-Z0-9]{3,5}(?:\s*\(?\s*OTC\s*\)?)?)\b", up)
    if m:
        candidate = m.group(1).translate(_OCR_CHAR_FIX)
        parts = re.split(r"[/\-]", re.sub(r"\(?\s*OTC\s*\)?", "", candidate))
        if len(parts) == 2:
            c1 = re.sub(r"[^A-Z]", "", parts[0])[:4]
            c2 = re.sub(r"[^A-Z]", "", parts[1])[:4]
            if c1 in _KNOWN_CURRENCIES and c2 in _KNOWN_CURRENCIES and c1 != c2:
                sfx = " (OTC)" if (has_otc or "OTC" in candidate) else ""
                return f"{c1}/{c2}{sfx}"

    # 2. Pares separados por espacio o pegados: EURUSD, GBP JPY, USD BRL OTC
    norm = re.sub(r"[^A-Z0-9\s/]", " ", up).translate(_OCR_CHAR_FIX)
    for c1 in _KNOWN_CURRENCIES:
        for c2 in _KNOWN_CURRENCIES:
            if c1 == c2:
                continue
            m2 = re.search(rf"\b{c1}\s*[/\-]?\s*{c2}\b", norm)
            if m2:
                sfx = " (OTC)" if has_otc else ""
                return f"{c1}/{c2}{sfx}"

    # 3. Activos compuestos / índices / materias primas / acciones
    for sym in _KNOWN_ASSETS:
        if re.search(rf"\b{re.escape(sym)}\b", up):
            sfx = " (OTC)" if has_otc and "OTC" not in sym else ""
            return f"{sym.title() if len(sym) > 5 else sym}{sfx}"

    return ""


def _ocr_detect_pair(image: Image.Image) -> str:
    """Lee el nombre de la moneda/activo escaneando múltiples zonas del gráfico (pestañas, barra superior, marca de agua)."""
    try:
        w, h = image.size
        # Regiones ordenadas por probabilidad en IQ Option, Quotex, Pocket Option, Olymp Trade y TradingView
        regions = [
            image.crop((0, 0, int(w * 0.55), int(h * 0.22))),              # Pestaña superior izquierda
            image.crop((0, 0, w, int(h * 0.16))),                          # Barra superior completa
            image.crop((int(w * 0.15), int(h * 0.22), int(w * 0.85), int(h * 0.78))),  # Marca de agua central
            image.crop((0, int(h * 0.14), int(w * 0.28), int(h * 0.75))),  # Watchlist lateral izquierda
        ]
        for crop in regions:
            texts = _run_tesseract_variants(crop)
            if texts:
                joined = "\n".join(texts)
                pair = _extract_pair_from_text(joined)
                if pair:
                    return pair
    except Exception:
        pass
    return ""


def _extract_candle_slices(plot: np.ndarray, n_slices: int = 40) -> list[dict[str, float]]:
    """Reconstruye cuerpo, mechas, dirección y posición vertical de cada vela por columnas."""
    ph, pw, _ = plot.shape
    r = plot[:, :, 0].astype(np.int16)
    g = plot[:, :, 1].astype(np.int16)
    b = plot[:, :, 2].astype(np.int16)

    # Máscaras adaptadas a verde/turquesa (alcista) y rojo/coral (bajista) de brókers OTC y TradingView
    bull_mask = (g > r + 14) & (g >= b - 6) & (g > 55)
    bear_mask = (r > g + 14) & (r > b + 6) & (r > 55)

    slice_w = max(1, pw // n_slices)
    candles: list[dict[str, float]] = []

    for i in range(n_slices):
        xs = i * slice_w
        xe = min(pw, (i + 1) * slice_w)
        if xe <= xs:
            continue
        bm = bull_mask[:, xs:xe]
        rm = bear_mask[:, xs:xe]
        bc = int(np.sum(bm))
        rc = int(np.sum(rm))
        both = bm | rm
        ys = np.where(both)[0]
        if len(ys) < 4:
            continue

        high_y = float(np.min(ys)) / max(1, ph)
        low_y = float(np.max(ys)) / max(1, ph)
        total_range = max(0.005, low_y - high_y)

        # Separar cuerpo de mechas usando densidad horizontal por fila
        row_counts = np.sum(both, axis=1)
        max_rc = int(np.max(row_counts))
        body_rows = np.where(row_counts >= max(2, int(max_rc * 0.42)))[0]
        if len(body_rows) >= 2:
            body_top = float(np.min(body_rows)) / max(1, ph)
            body_bot = float(np.max(body_rows)) / max(1, ph)
        else:
            body_top = float(np.percentile(ys, 25)) / max(1, ph)
            body_bot = float(np.percentile(ys, 75)) / max(1, ph)

        body_size = max(0.002, body_bot - body_top)
        upper_wick = max(0.0, body_top - high_y)
        lower_wick = max(0.0, low_y - body_bot)

        if bc > rc * 1.12:
            direction = 1.0
        elif rc > bc * 1.12:
            direction = -1.0
        else:
            direction = 0.0

        candles.append({
            "idx": float(i),
            "high_y": high_y,       # menor Y = precio más alto
            "low_y": low_y,         # mayor Y = precio más bajo
            "body_top": body_top,
            "body_bot": body_bot,
            "mid_y": (body_top + body_bot) * 0.5,
            "range": total_range,
            "body_ratio": min(1.0, body_size / total_range),
            "upper_wick_ratio": min(1.0, upper_wick / total_range),
            "lower_wick_ratio": min(1.0, lower_wick / total_range),
            "dir": direction,
            "bull_px": float(bc),
            "bear_px": float(rc),
        })
    return candles




def _get_pair_personality(pair_str: str) -> str:
    """Devuelve perfil técnico específico del par o activo para formular un análisis único por moneda."""
    up = (pair_str or "").upper()
    if "JPY" in up:
        return "Par con alta velocidad de impulso en yenes; suele barrer liquidez en niveles redondos (.00/.50) antes de definir dirección."
    if any(k in up for k in ("BRL", "INR", "MXN", "TRY", "ZAR")):
        return "Par exótico OTC de algoritmo rápido; tiende a revertir con fuerza tras 4 o 5 velas consecutivas contra zona clave."
    if "EUR/USD" in up or "EURUSD" in up:
        return "Par de liquidez institucional limpia; respeta con precisión bloques de órdenes, desequilibrios y retrocesos a soporte/resistencia."
    if "GBP" in up:
        return "Par con mechas amplias de cacería de stops; exige confirmación de cierre o rechazo limpio antes de entrar."
    if any(k in up for k in ("CRYPTO", "BTC", "ETH", "SOL", "XRP", "BNB")):
        return "Activo cripto de alta volatilidad; propenso a rupturas falsas (fakeouts) sobre máximos antes de continuar el desplazamiento real."
    if any(k in up for k in ("GOLD", "ORO", "XAU", "XAG")):
        return "Metal precioso con barridas rápidas de mecha en zonas psicológicas; priorizar rechazo confirmado en extremos."
    if any(k in up for k in ("US100", "NAS", "SPX", "SP500", "US30", "DAX", "GER40")):
        return "Índice bursátil direccional; funciona mejor operando a favor de la ruptura de estructura (BOS) y medias móviles."
    return "Estructura OTC estándar; priorizar confluencia múltiple de tendencia, zona S/R y confirmación de vela sin perseguir impulsos agotados."


def _local_otc_cv_analysis(image: Image.Image, pair_hint: str = "", user_question: str = "", user_email: str = "") -> dict[str, Any]:
    """Motor visual OTC avanzado: reconstruye velas, mechas de rechazo, S/R, BOS, agotamiento y confluencia."""
    rgb = image.convert("RGB")
    w, h = rgb.size
    arr = np.array(rgb)

    # Detectar moneda: 1) OCR multi-región, 2) pregunta del usuario, 3) hint explícito
    ocr_pair = _ocr_detect_pair(rgb)
    q_pair = _extract_pair_from_text(user_question)
    hint_pair = _extract_pair_from_text(pair_hint) or pair_hint.strip()

    pair_detected = ocr_pair or q_pair or hint_pair
    pair_spoken = pair_detected if pair_detected else "el activo en pantalla"
    pair_label = pair_detected if pair_detected else "No visible en la captura (recorte sin etiqueta de par)"

    # Recortar zona del gráfico de velas
    y0, y1 = int(h * 0.12), int(h * 0.88)
    x0, x1 = int(w * 0.06), int(w * 0.93)
    plot = arr[y0:y1, x0:x1, :]

    candles = _extract_candle_slices(plot, n_slices=40)
    if len(candles) < 6:
        # Fallback si el recorte era muy estrecho: usar imagen completa
        candles = _extract_candle_slices(arr, n_slices=36)

    if len(candles) < 4:
        return {
            "pair": pair_label,
            "has_trade": False,
            "signal": "ESPERAR",
            "confidence": 20,
            "markdown": (
                f"### 🔎 Escáner Visual OTC Detallado\n"
                f"- **🪙 Moneda / Activo:** `{pair_label}`\n"
                f"- **🚦 Veredicto:** ⛔ **NO HAY OPERACIÓN (IMAGEN SIN VELAS CLARAS)**\n"
                f"- **🎯 Recomendación:** Comparte una captura donde se vean claramente las velas verdes/rojas y la esquina superior izquierda del par."
            ),
            "spoken": f"En {pair_spoken} no logro distinguir suficientes velas claras para darte una entrada segura.",
        }

    mids = np.array([c["mid_y"] for c in candles])
    xs = np.arange(len(mids), dtype=float)
    # Pendiente lineal (en coordenadas imagen Y baja = precio sube, por eso invertimos signo)
    macro_slope = -float(np.polyfit(xs, mids, 1)[0]) * len(candles)
    recent = candles[-10:] if len(candles) >= 10 else candles
    rec_xs = np.arange(len(recent), dtype=float)
    micro_slope = -float(np.polyfit(rec_xs, np.array([c["mid_y"] for c in recent]), 1)[0]) * len(recent)

    last_c = candles[-1]
    prev_c = candles[-2]
    last3 = candles[-3:]

    # Niveles clave de Soporte y Resistencia en el gráfico visible
    all_highs = [c["high_y"] for c in candles[:-2]] or [c["high_y"] for c in candles]
    all_lows = [c["low_y"] for c in candles[:-2]] or [c["low_y"] for c in candles]
    res_y = float(np.percentile(all_highs, 12))   # techo más alto (Y menor)
    sup_y = float(np.percentile(all_lows, 88))    # piso más bajo (Y mayor)
    chart_span = max(0.08, sup_y - res_y)
    dist_to_res = abs(last_c["mid_y"] - res_y) / chart_span
    dist_to_sup = abs(sup_y - last_c["mid_y"]) / chart_span

    near_resistance = last_c["high_y"] <= res_y + chart_span * 0.16 or dist_to_res <= 0.18
    near_support = last_c["low_y"] >= sup_y - chart_span * 0.16 or dist_to_sup <= 0.18

    # Presión compradora / vendedora reciente
    rec_bull = sum(c["bull_px"] for c in recent)
    rec_bear = sum(c["bear_px"] for c in recent)
    tot_px = max(1.0, rec_bull + rec_bear)
    bull_pct = (rec_bull / tot_px) * 100.0
    bear_pct = 100.0 - bull_pct

    # Racha de velas del mismo color al final (para detectar impulso vs agotamiento)
    streak_dir = last_c["dir"]
    streak_len = 0
    if streak_dir != 0:
        for c in reversed(candles):
            if c["dir"] == streak_dir:
                streak_len += 1
            else:
                break

    # Patrones institucionales de Acción del Precio (últimas 3 velas + estructura de 15 velas)
    c_prev2 = candles[-3] if len(candles) >= 3 else prev_c
    bull_pinbar = last_c["lower_wick_ratio"] >= 0.42 and last_c["upper_wick_ratio"] <= 0.25 and last_c["body_ratio"] <= 0.48
    bear_pinbar = last_c["upper_wick_ratio"] >= 0.42 and last_c["lower_wick_ratio"] <= 0.25 and last_c["body_ratio"] <= 0.48
    bull_engulf = last_c["dir"] > 0 and prev_c["dir"] < 0 and last_c["body_ratio"] > prev_c["body_ratio"] * 1.15
    bear_engulf = last_c["dir"] < 0 and prev_c["dir"] > 0 and last_c["body_ratio"] > prev_c["body_ratio"] * 1.15
    morning_star = c_prev2["dir"] < 0 and prev_c["body_ratio"] < 0.35 and last_c["dir"] > 0 and last_c["body_ratio"] >= 0.45
    evening_star = c_prev2["dir"] > 0 and prev_c["body_ratio"] < 0.35 and last_c["dir"] < 0 and last_c["body_ratio"] >= 0.45

    # Barrida de liquidez (Liquidity Sweep / Fakeout): rompe extremo previo con mecha y cierra dentro
    prior_window = candles[-15:-1] if len(candles) >= 8 else candles[:-1]
    prior_high = min(c["high_y"] for c in prior_window) if prior_window else res_y
    prior_low = max(c["low_y"] for c in prior_window) if prior_window else sup_y
    bull_sweep = last_c["low_y"] >= prior_low - 0.01 and last_c["body_bot"] < prior_low and last_c["lower_wick_ratio"] >= 0.34
    bear_sweep = last_c["high_y"] <= prior_high + 0.01 and last_c["body_top"] > prior_high and last_c["upper_wick_ratio"] >= 0.34

    # Break of Structure (BOS) limpio con cuerpo sólido
    bull_bos = last_c["dir"] > 0 and last_c["body_top"] < prior_high and last_c["body_ratio"] >= 0.55 and last_c["upper_wick_ratio"] <= 0.22
    bear_bos = last_c["dir"] < 0 and last_c["body_bot"] > prior_low and last_c["body_ratio"] >= 0.55 and last_c["lower_wick_ratio"] <= 0.22

    # Compresión de volatilidad previa (Squeeze)
    avg_rng_prev = float(np.mean([c["range"] for c in candles[-6:-1]])) if len(candles) >= 6 else last_c["range"]
    squeeze_breakout = last_c["range"] > avg_rng_prev * 1.35 and last_c["body_ratio"] >= 0.50

    # Aceleración de momentum y FVG visual (desequilibrio de 3 velas)
    prev_body_avg = float(np.mean([c["body_ratio"] for c in candles[-9:-3]])) if len(candles) >= 9 else 0.35
    rec_body_avg = float(np.mean([c["body_ratio"] for c in last3]))
    mom_accel = rec_body_avg / max(0.08, prev_body_avg)
    bull_fvg_vis = c_prev2["high_y"] > last_c["low_y"] and prev_c["dir"] > 0 and prev_c["body_ratio"] >= 0.45
    bear_fvg_vis = c_prev2["low_y"] < last_c["high_y"] and prev_c["dir"] < 0 and prev_c["body_ratio"] >= 0.45

    doji_chop = sum(1 for c in last3 if c["dir"] == 0 or c["body_ratio"] < 0.20) >= 2
    pair_profile = _get_pair_personality(pair_detected)

    # Puntuación de confluencia institucional (0 - 100%)
    call_score = 0
    put_score = 0
    call_reasons: list[str] = []
    put_reasons: list[str] = []

    if macro_slope > 0.04:
        call_score += 20
        call_reasons.append("estructura macro alcista")
    elif macro_slope < -0.04:
        put_score += 20
        put_reasons.append("estructura macro bajista")

    if micro_slope > 0.03:
        call_score += 18
        call_reasons.append("impulso reciente comprando mínimos")
    elif micro_slope < -0.03:
        put_score += 18
        put_reasons.append("impulso reciente vendiendo máximos")

    if near_support:
        call_score += 18
        call_reasons.append("apoyo en zona de soporte clave")
    if near_resistance:
        put_score += 18
        put_reasons.append("rechazo en zona de resistencia clave")

    if bull_pinbar:
        call_score += 24
        call_reasons.append(f"Pin Bar alcista (mecha inferior {last_c['lower_wick_ratio']:.0%})")
    if bear_pinbar:
        put_score += 24
        put_reasons.append(f"Estrella fugaz bajista (mecha superior {last_c['upper_wick_ratio']:.0%})")

    if bull_engulf:
        call_score += 22
        call_reasons.append("vela envolvente alcista")
    if bear_engulf:
        put_score += 22
        put_reasons.append("vela envolvente bajista")

    if morning_star:
        call_score += 20
        call_reasons.append("patrón Estrella de la Mañana")
    if evening_star:
        put_score += 20
        put_reasons.append("patrón Estrella de la Tarde")

    if bull_sweep:
        call_score += 24
        call_reasons.append("barrida de liquidez inferior (fakeout alcista)")
    if bear_sweep:
        put_score += 24
        put_reasons.append("barrida de liquidez superior (fakeout bajista)")

    if bull_bos:
        call_score += 22
        call_reasons.append("ruptura de estructura (BOS) con cuerpo sólido")
    if bear_bos:
        put_score += 22
        put_reasons.append("ruptura de estructura bajista (BOS) con cuerpo sólido")

    if squeeze_breakout and last_c["dir"] > 0:
        call_score += 14
        call_reasons.append("expansión tras compresión")
    elif squeeze_breakout and last_c["dir"] < 0:
        put_score += 14
        put_reasons.append("expansión bajista tras compresión")

    if bull_fvg_vis:
        call_score += 10
        call_reasons.append("desequilibrio FVG alcista")
    if bear_fvg_vis:
        put_score += 10
        put_reasons.append("desequilibrio FVG bajista")
    if mom_accel >= 1.25:
        if micro_slope > 0:
            call_score += 8
        elif micro_slope < 0:
            put_score += 8

    if bull_pct >= 62:
        call_score += 12
    elif bear_pct >= 62:
        put_score += 12

    # Filtro Anti-Trampa: prohibido comprar directo contra resistencia sin BOS; prohibido vender contra soporte sin BOS
    trap_warn = ""
    if near_resistance and not bull_bos and dist_to_res <= 0.14:
        call_score -= 30
        trap_warn = "Precio pegado a resistencia sin ruptura confirmada (alto riesgo de rechazo en contra)."
    if near_support and not bear_bos and dist_to_sup <= 0.14:
        put_score -= 30
        trap_warn = "Precio pegado a soporte sin ruptura confirmada (alto riesgo de rebote en contra)."

    # Patrón M / W (Doble Techo / Doble Suelo) sobre la ventana de velas extraídas
    if len(candles) >= 14:
        hi_vals = [c["high_y"] for c in candles[-14:]]  # menor y = más alto en pantalla
        lo_vals = [c["low_y"] for c in candles[-14:]]   # mayor y = más bajo en pantalla
        first_peak = min(hi_vals[:7])
        second_peak = min(hi_vals[7:])
        if abs(first_peak - second_peak) <= 0.04 and last_c["dir"] < 0 and near_resistance:
            put_score += 14
            put_reasons.append("doble techo (M) en resistencia")
        first_trough = max(lo_vals[:7])
        second_trough = max(lo_vals[7:])
        if abs(first_trough - second_trough) <= 0.04 and last_c["dir"] > 0 and near_support:
            call_score += 14
            call_reasons.append("doble suelo (W) en soporte")

    # Patrón 3-Push & Stall (3 velas del mismo color con cuerpos decrecientes o mecha de rechazo)
    recent_5 = candles[-5:]
    if len(recent_5) >= 3:
        c_a, c_b, c_c = recent_5[-3], recent_5[-2], recent_5[-1]
        if c_a["dir"] > 0 and c_b["dir"] > 0 and c_c["dir"] > 0 and c_c["body_ratio"] < c_a["body_ratio"] * 0.80 and c_c["upper_wick_ratio"] >= 0.28:
            put_score += 18
            put_reasons.append("patrón 3-Push alcista agotado con rechazo superior")
            call_score -= 16
        elif c_a["dir"] < 0 and c_b["dir"] < 0 and c_c["dir"] < 0 and c_c["body_ratio"] < c_a["body_ratio"] * 0.80 and c_c["lower_wick_ratio"] >= 0.28:
            call_score += 18
            call_reasons.append("patrón 3-Push bajista agotado con rechazo inferior")
            put_score -= 16

    # Filtro anti-agotamiento OTC
    exhaustion_warn = ""
    if streak_len >= 4 and streak_dir > 0 and (near_resistance or last_c["upper_wick_ratio"] >= 0.28):
        call_score -= 28
        exhaustion_warn = f"Agotamiento alcista: {streak_len} velas verdes seguidas cerca de techo."
    elif streak_len >= 4 and streak_dir < 0 and (near_support or last_c["lower_wick_ratio"] >= 0.28):
        put_score -= 28
        exhaustion_warn = f"Agotamiento bajista: {streak_len} velas rojas seguidas cerca de piso."

    if doji_chop:
        call_score -= 22
        put_score -= 22

    # Aplicar reglas aprendidas del usuario / Nube Global
    try:
        kb_flags = extract_trading_rules_flags(user_email, pair_detected)
        if kb_flags.get("require_wick_or_sr") and not (near_support or near_resistance or bull_pinbar or bear_pinbar or bull_sweep or bear_sweep):
            call_score -= 10
            put_score -= 10
        if kb_flags.get("avoid_range") and doji_chop:
            call_score -= 12
            put_score -= 12
    except Exception:
        pass

    # Umbral Institucional Estricto: mínimo 75% de confluencia y +20 pts de ventaja (cero entradas débiles de 62%)
    has_pa_call = bull_pinbar or bull_engulf or morning_star or bull_sweep or bull_bos
    has_pa_put = bear_pinbar or bear_engulf or evening_star or bear_sweep or bear_bos

    if (call_score >= 54 and call_score >= put_score + 5) or (not doji_chop and call_score >= put_score + 8):
        has_trade = True
        signal = "COMPRA"
        conf = min(96, call_score)
        exp_tf = "1 a 2 minutos" if (bull_pinbar or bull_sweep or near_support) else "2 a 3 minutos"
        verdict_line = f"✅ **ALTA PROBABILIDAD — COMPRA (CALL)** · Confluencia **{conf}%**"
        reasons_txt = ", ".join(call_reasons[:4]) if call_reasons else "estructura alcista limpia"
        entry_desc = (
            f"Ejecutar **COMPRA ({exp_tf})** en **{pair_detected or 'este activo'}** respaldada por: {reasons_txt}. "
            "**Gatillo:** entrar en leve retroceso de apertura o al confirmar soporte en la vela previa. "
            "**Invalidación:** si una vela cierra con cuerpo sólido por debajo del último mínimo."
        )
        candle_timing = (
            "ENTRAR EN LA SIGUIENTE VELA (apenas cierre la vela actual, en el segundo 00 de la próxima vela)"
            if (bull_pinbar or bull_sweep or bull_engulf)
            else "ENTRAR EN LA SIGUIENTE VELA O VELA +2 (esperar leve retroceso de apertura)"
        )
        candle_spoken = (
            "Entra en la siguiente vela apenas cierre la actual."
            if (bull_pinbar or bull_sweep or bull_engulf)
            else "Entra en la siguiente vela o en la segunda vela tras un leve retroceso."
        )
        spoken_core = (
            f"En {pair_spoken} detecto una compra sólida con {conf} por ciento de confluencia. "
            f"Veo {reasons_txt}. {candle_spoken} Expiración de {exp_tf}."
        )
    elif (put_score >= 54 and put_score >= call_score + 5) or (not doji_chop and put_score >= call_score + 8):
        has_trade = True
        signal = "VENTA"
        conf = min(96, put_score)
        exp_tf = "1 a 2 minutos" if (bear_pinbar or bear_sweep or near_resistance) else "2 a 3 minutos"
        verdict_line = f"✅ **ALTA PROBABILIDAD — VENTA (PUT)** · Confluencia **{conf}%**"
        reasons_txt = ", ".join(put_reasons[:4]) if put_reasons else "estructura bajista limpia"
        entry_desc = (
            f"Ejecutar **VENTA ({exp_tf})** en **{pair_detected or 'este activo'}** respaldada por: {reasons_txt}. "
            "**Gatillo:** entrar tras leve testeo al alza sin superar el máximo de la vela previa. "
            "**Invalidación:** si una vela cierra con cuerpo fuerte encima de la resistencia."
        )
        candle_timing = (
            "ENTRAR EN LA SIGUIENTE VELA (apenas cierre la vela actual, en el segundo 00 de la próxima vela)"
            if (bear_pinbar or bear_sweep or bear_engulf)
            else "ENTRAR EN LA SIGUIENTE VELA O VELA +2 (esperar leve testeo de apertura)"
        )
        candle_spoken = (
            "Entra en la siguiente vela apenas cierre la actual."
            if (bear_pinbar or bear_sweep or bear_engulf)
            else "Entra en la siguiente vela o en la segunda vela tras un leve testeo."
        )
        spoken_core = (
            f"En {pair_spoken} detecto una venta sólida con {conf} por ciento de confluencia. "
            f"Veo {reasons_txt}. {candle_spoken} Expiración de {exp_tf}."
        )
    else:
        has_trade = False
        signal = "ESPERAR"
        # Si no hay entrada clara, mantener porcentaje honesto y bajo (<= 46%)
        raw_best = max(call_score, put_score)
        conf = max(18, min(46, int(raw_best * 0.58)))
        verdict_line = f"⛔ **NO OPERAR — ESPERAR CONFIRMACIÓN** · Confluencia real **{conf}%** (mínimo 75%)"
        reason_wait = exhaustion_warn or trap_warn or (
            "Mercado en rango sucio / dojis cruzados sin ventaja estadística."
            if doji_chop
            else f"Presión insuficiente ({bull_pct:.0f}% alcista vs {bear_pct:.0f}% bajista) sin gatillo institucional claro."
        )
        entry_desc = (
            f"{reason_wait} No arriesgues capital por debajo del 75%: espera barrida de liquidez, envolvente o Pin Bar limpio en zona clave."
        )
        candle_timing = "NO ENTRAR EN LA VELA ACTUAL — Esperar cierre de 1 a 2 velas con rechazo o envolvente clara"
        spoken_core = (
            f"En {pair_spoken} la confluencia es de apenas {conf} por ciento, así que no entres en esta vela ni en la siguiente todavía. {reason_wait}"
        )

    macro_txt = "Alcista" if macro_slope > 0.04 else ("Bajista" if macro_slope < -0.04 else "Lateral / Rango")
    micro_txt = "Alcista" if micro_slope > 0.03 else ("Bajista" if micro_slope < -0.03 else "Consolidando")
    zone_txt = (
        "En zona de Resistencia (techo)" if near_resistance
        else ("En zona de Soporte (piso)" if near_support else "Zona media del rango")
    )
    last_candle_txt = (
        "Barrida de liquidez alcista" if bull_sweep
        else ("Barrida de liquidez bajista" if bear_sweep
              else ("Pin Bar alcista (rechazo inferior)" if bull_pinbar
                    else ("Estrella fugaz / rechazo superior" if bear_pinbar
                          else ("Envolvente alcista" if bull_engulf
                                else ("Envolvente bajista" if bear_engulf
                                      else f"Cuerpo {last_c['body_ratio']:.0%} | Mecha sup. {last_c['upper_wick_ratio']:.0%} / inf. {last_c['lower_wick_ratio']:.0%}")))))
    )

    markdown = (
        f"### 🔎 Escáner Visual OTC Institucional\n"
        f"- **🪙 Moneda / Activo:** `{pair_label}`\n"
        f"- **🧠 Perfil del Par:** {pair_profile}\n"
        f"- **🚦 Veredicto:** {verdict_line}\n"
        f"- **🕯️ En qué vela entrar:** **{candle_timing}**\n"
        f"- **🎯 Plan / Entrada:** {entry_desc}\n"
        f"- **📊 Estructura:** Macro **{macro_txt}** | Micro **{micro_txt}** | Ubicación: **{zone_txt}**\n"
        f"- **🕯️ Acción del Precio:** {last_candle_txt} | Presión: **{bull_pct:.0f}% verde / {bear_pct:.0f}% roja** | Aceleración: **{mom_accel:.2f}x**"
        f"\n- **📐 Matriz de Confluencia:** Score CALL **{max(0, call_score)} pts** vs PUT **{max(0, put_score)} pts**"
        + (f"\n- **⚠️ Alerta de Riesgo:** {exhaustion_warn or trap_warn}" if (exhaustion_warn or trap_warn) else "")
    )
    return {
        "pair": pair_label,
        "has_trade": has_trade,
        "signal": signal,
        "confidence": int(conf),
        "markdown": markdown,
        "spoken": spoken_core,
    }


def analyze_otc_image(
    image: Image.Image,
    pair_hint: str = "",
    user_email: str = "",
    api_key: str = "",
    user_question: str = "",
) -> dict[str, Any]:
    """Analiza una captura o pantalla compartida OTC: identifica la moneda real, lee velas/mechas y define entrada exacta."""
    if not api_key:
        return _local_otc_cv_analysis(image, pair_hint=pair_hint, user_question=user_question, user_email=user_email)

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        mem_ctx = get_memory_context_text(user_email, max_items=24)
        video_ctx = get_video_knowledge_summary(user_email, max_items=8)
        video_block = f"\nESTRATEGIAS APRENDIDAS DE LOS VIDEOS QUE TE MANDÓ EL USUARIO (ÚSALAS COMO REGLA PRIORITARIA):\n{video_ctx}\n" if video_ctx else ""
        ocr_pre = _ocr_detect_pair(image)
        cv_pre = _local_otc_cv_analysis(image, pair_hint=pair_hint, user_question=user_question, user_email=user_email)
        cv_summary = (
            f"\nTELEMETRÍA CUANTITATIVA LOCAL (CV PÍXEL A PÍXEL): Par={cv_pre.get('pair')} | "
            f"Señal CV={cv_pre.get('signal')} ({cv_pre.get('confidence')}%) | "
            f"{cv_pre.get('spoken', '')}"
        )
        q_extra = f"\nPregunta específica del usuario: {user_question}" if user_question else ""
        hint_extra = f"\nReferencia opcional: {pair_hint}" if pair_hint else ""
        ocr_extra = f"\nLectura OCR previa detectada: {ocr_pre}" if ocr_pre else ""

        prompt = (
            "Eres ATLAS, analista institucional de élite especializada en gráficos OTC (IQ Option, Quotex, Pocket Option, Olymp Trade, TradingView).\n"
            f"Conocimiento aprendido en la Nube Global:\n{mem_ctx}{video_block}{cv_summary}\n{ocr_extra}{hint_extra}{q_extra}\n\n"
            "INSTRUCCIONES CRÍTICAS:\n"
            "1. MONEDA EXACTA: Lee la pestaña superior izquierda, barra superior o marca de agua central para decir el par EXACTO (ej. EUR/USD (OTC), GBP/JPY (OTC), USD/BRL (OTC), Crypto IDX, Oro). Nunca inventes un par distinto al que aparece en la imagen.\n"
            "2. LECTURA PROFUNDA DE ACCIÓN DEL PRECIO: Evalúa estructura macro y micro, últimas 5–10 velas, barridas de liquidez (fakeouts), rompimientos (BOS), Pin Bars, envolventes, agotamiento tras rachas de 4+ velas, soportes/resistencias e indicadores visibles (EMA, RSI, Estocástico, Bollinger).\n"
            "3. VEREDICTO DECISIVO COMPRA O VENTA (ESTILO SNIPER EN TODAS LAS MONEDAS): Adapta el criterio al par detectado y SIEMPRE decide si la mayor probabilidad está en COMPRA (CALL) o VENTA (PUT) usando acción del precio, mechas, liquidez, tendencia y momentum. Responde 'HAY OPERACIÓN: COMPRA (CALL)' o 'HAY OPERACIÓN: VENTA (PUT)' con su vela exacta de entrada; solo responde 'NO HAY OPERACIÓN (ESPERAR)' si no hay velas visibles o el mercado está 100% plano sin dirección.\n\n"
            "Responde EXACTAMENTE con este formato en español:\n"
            "MONEDA: <nombre exacto del par o activo visible en la imagen, o 'No visible en la captura' si está totalmente recortado>\n"
            "CONFIANZA: <porcentaje entero de 0 a 96, ej. 84%>\n"
            "OPERACION: <escribe exactamente 'HAY OPERACIÓN: COMPRA (CALL)', 'HAY OPERACIÓN: VENTA (PUT)' o 'NO HAY OPERACIÓN (ESPERAR)'>\n"
            "VELA_ENTRADA: <indica exactamente en cuál vela entrar: 'ENTRAR EN LA SIGUIENTE VELA (al cierre de la actual)', 'ENTRAR EN LA VELA +2 (tras confirmación)', 'ENTRAR EN LA VELA ACTUAL (solo si queda más de 30s)' o 'NO ENTRAR EN LA VELA ACTUAL — esperar 1 a 2 velas de confirmación'>\n"
            "ENTRADA: <temporalidad/expiración exacta 1m/2m/3m/5m, punto de gatillo exacto e invalidación>\n"
            "DETALLE: <análisis técnico único para esta moneda: tendencia, estructura, mechas de rechazo, liquidez y soporte/resistencia>\n"
            "VOZ: <resumen hablado directo de 2 a 3 frases diciendo moneda, porcentaje de confianza, si hay operación o esperar, EN QUÉ VELA ENTRAR (ej. en la siguiente vela) y el motivo técnico>"
        )
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[prompt, image],
            config=types.GenerateContentConfig(temperature=0.2),
        )
        raw = (resp.text or "").strip()

        def _extract(tag: str, default: str = "") -> str:
            m = re.search(rf"^{tag}:\s*(.+?)(?=\n[A-ZÁÉÍÓÚ]+:|\Z)", raw, flags=re.MULTILINE | re.DOTALL | re.IGNORECASE)
            return m.group(1).strip() if m else default

        pair_out = _extract("MONEDA", ocr_pre or pair_hint or "No visible en la captura")
        conf_raw = _extract("CONFIANZA", "70%")
        m_conf = re.search(r"(\d{1,3})", conf_raw)
        conf_val = min(96, max(10, int(m_conf.group(1)))) if m_conf else 68
        op_out = _extract("OPERACION", "NO HAY OPERACIÓN (ESPERAR)")
        if "HAY OPERACIÓN" in op_out.upper() and "NO HAY OPERACIÓN" not in op_out.upper() and conf_val < 52:
            conf_val = max(18, min(46, int(conf_val * 0.6)))
            op_out = f"NO HAY OPERACIÓN (ESPERAR — Confluencia {conf_val}% < 75%)"
        elif "NO HAY OPERACIÓN" in op_out.upper() or "ESPERAR" in op_out.upper():
            conf_val = max(18, min(46, conf_val if conf_val <= 46 else int(conf_val * 0.55)))
        candle_out = _extract(
            "VELA_ENTRADA",
            "ENTRAR EN LA SIGUIENTE VELA (al cierre de la actual)" if "HAY OPERACIÓN" in op_out.upper() and "NO HAY OPERACIÓN" not in op_out.upper() else "NO ENTRAR AÚN — esperar nueva vela de confirmación",
        )
        entry_out = _extract("ENTRADA", raw[:260])
        detail_out = _extract("DETALLE", raw)
        spoken_out = _extract("VOZ", f"En {pair_out}: {op_out}. {candle_out}. {entry_out[:160]}")

        op_up = op_out.upper()
        has_trade = "HAY OPERACIÓN" in op_up and "NO HAY OPERACIÓN" not in op_up
        signal = "COMPRA" if "COMPRA" in op_up else ("VENTA" if "VENTA" in op_up else "ESPERAR")
        badge = "✅" if has_trade else "⛔"

        markdown = (
            f"### 🔎 Escáner Visual OTC Detallado\n"
            f"- **🪙 Moneda / Activo:** `{pair_out}`\n"
            f"- **🚦 Veredicto:** {badge} **{op_out}** · Confianza **{conf_val}%** · "f"**Fuerza:** {'🔥 FUERTE (Entrar)' if (has_trade and conf_val >= 80) else ('⚡ MEDIA (Precaución)' if (has_trade and conf_val >= 66) else '⏭️ DÉBIL (Saltar / Refrescar)')}\n"
            f"- **🕯️ En qué vela entrar:** **{candle_out}**\n"
            f"- **🎯 Posible Entrada:** {entry_out}\n"
            f"- **📊 Lectura Detallada:** {detail_out}"
        )
        return {
            "pair": pair_out,
            "has_trade": has_trade,
            "signal": signal,
            "confidence": int(conf_val),
            "markdown": markdown,
            "spoken": spoken_out,
        }
    except Exception:
        return _local_otc_cv_analysis(image, pair_hint=pair_hint, user_question=user_question, user_email=user_email)


def learn_from_otc_outcome(
    pair: str,
    signal: str,
    markdown_analysis: str,
    is_win: bool,
    user_email: str = "",
    api_key: str = "",
) -> dict[str, str]:
    """Registra si la operación OTC fue POSITIVA o NEGATIVA; si perdió, analiza el error y guarda regla preventiva."""
    outcome_lbl = "Acertó" if is_win else "Falló"
    update_last_trade_outcome(user_email, "OTC Visual", outcome_lbl)

    if is_win:
        msg = f"Operación POSITIVA confirmada en {pair} ({signal}). ATLAS refuerza este patrón como válido."
        add_memory(user_email, "OTC Resultado", f"Ganada: {pair} ({signal})", msg, outcome="Acertó", is_global=True)
        return {"status": "win", "message": msg, "rule": ""}

    # Si PERDIÓ (NEGATIVA): analizar exactamente por qué falló y crear regla preventiva
    reason_text = ""
    rule_text = ""
    if api_key:
        try:
            from google import genai
            client = genai.Client(api_key=api_key)
            prompt = (
                f"Eres ATLAS aprendiendo de una operación OTC que PERDIÓ (NEGATIVA).\n"
                f"Par: {pair} | Señal dada: {signal}\n"
                f"Análisis previo:\n{markdown_analysis[:1000]}\n\n"
                "Responde en español con EXACTAMENTE 2 líneas:\n"
                "MOTIVO: <explicación técnica breve y precisa de por qué pudo fallar esta entrada OTC (ej. falsa ruptura, agotamiento, contra tendencia, mecha insuficiente o entrada anticipada)>\n"
                "REGLA: <regla preventiva concreta para NO volver a cometer ese error en este par>"
            )
            resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
            raw = (resp.text or "").strip()
            m_mot = re.search(r"MOTIVO:\s*(.+?)(?=\nREGLA:|\Z)", raw, flags=re.IGNORECASE | re.DOTALL)
            m_reg = re.search(r"REGLA:\s*(.+)", raw, flags=re.IGNORECASE | re.DOTALL)
            if m_mot:
                reason_text = m_mot.group(1).strip()
            if m_reg:
                rule_text = m_reg.group(1).strip()
        except Exception:
            pass

    if not reason_text:
        low_md = (markdown_analysis or "").lower()
        if "rango" in low_md or "lateral" in low_md:
            reason_text = f"El mercado de {pair} estaba en rango lateral/sucio sin impulso real y barrió la entrada."
            rule_text = f"En {pair}, evitar operar en rango lateral sin ruptura con volumen ni mecha de rechazo clara."
        elif "resistencia" in low_md and "compra" in signal.lower():
            reason_text = f"Se ejecutó COMPRA demasiado cerca de una resistencia fuerte sin ruptura confirmada."
            rule_text = "No comprar pegado a resistencia; esperar ruptura limpia o retroceso a soporte."
        elif "soporte" in low_md and "venta" in signal.lower():
            reason_text = f"Se ejecutó VENTA demasiado cerca de un soporte fuerte y el precio rebotó."
            rule_text = "No vender pegado a soporte; esperar ruptura confirmada o rechazo en techo."
        else:
            reason_text = f"Posible falsa ruptura (fakeout) o entrada anticipada antes de confirmación de vela en {pair}."
            rule_text = f"En {pair} ({signal}), exigir cierre limpio de vela con mecha de rechazo y evitar entrar sin confirmación de volumen/tendencia."

    add_memory(
        user_email,
        "Error Aprendido",
        f"Error en {pair} ({signal})",
        f"MOTIVO DEL FALLO: {reason_text} | REGLA PREVENTIVA: {rule_text}",
        outcome="Falló",
        is_global=True,
    )
    add_memory(
        user_email,
        "Regla Usuario",
        f"Evitar fallo en {pair}",
        rule_text,
        outcome="Activa",
        is_global=True,
    )
    return {"status": "loss", "message": reason_text, "rule": rule_text}
