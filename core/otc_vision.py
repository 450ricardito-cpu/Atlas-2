import re
import numpy as np
from PIL import Image, ImageOps

from core.memory import get_memory_context_text


def _ocr_detect_pair(image: Image.Image) -> str:
    """Intenta leer el nombre exacto de la moneda/activo en la parte superior del gráfico usando OCR."""
    try:
        import pytesseract
    except Exception:
        return ""

    try:
        w, h = image.size
        # Zona superior izquierda y superior central donde los brókers (IQ Option, Quotex, Pocket Option, TradingView) muestran el par
        crops = [
            image.crop((0, 0, int(w * 0.48), int(h * 0.25))),
            image.crop((0, 0, int(w * 0.85), int(h * 0.16))),
        ]
        texts = []
        for crop in crops:
            cw, ch = crop.size
            up = crop.resize((max(200, cw * 2), max(80, ch * 2)), Image.Resampling.BICUBIC)
            gray = ImageOps.grayscale(up)
            inv = ImageOps.invert(gray)
            for img_var in (gray, inv):
                try:
                    txt = pytesseract.image_to_string(img_var, config="--psm 6")
                    if txt:
                        texts.append(txt)
                except Exception:
                    pass

        joined = "\n".join(texts).upper()
        # 1. Par clásico tipo EUR/USD, GBP/JPY (OTC), USD/BRL OTC
        m = re.search(r"\b([A-Z]{3}\s*[/\-]\s*[A-Z]{3}(?:\s*\(?OTC\)?)?)\b", joined)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip()

        # 2. Pares pegados tipo EURUSD, GBPJPY, XAUUSD, BTCUSDT
        currencies = ("EUR", "USD", "GBP", "JPY", "AUD", "CAD", "CHF", "NZD", "BRL", "MXN", "INR", "TRY", "BTC", "ETH", "SOL", "XRP", "XAU", "BNB", "ADA", "DOGE")
        for c1 in currencies:
            for c2 in currencies:
                if c1 != c2:
                    m2 = re.search(rf"\b({c1}\s*{c2}(?:\s*\(?OTC\)?)?)\b", joined)
                    if m2:
                        otc_sfx = " (OTC)" if "OTC" in m2.group(1) else ""
                        return f"{c1}/{c2}{otc_sfx}"

        # 3. Índices o materias primas conocidas
        for sym in ("US100", "NAS100", "NASDAQ", "US30", "SPX500", "GOLD", "ORO", "SILVER", "OIL", "APPLE", "TESLA", "AMAZON", "NVDA", "GOOGLE"):
            if sym in joined:
                return sym
    except Exception:
        pass
    return ""


def _local_otc_cv_analysis(image: Image.Image, pair_hint: str = "", user_question: str = "") -> dict:
    """Análisis visual local detallado por estructura de velas, tendencia, soportes/resistencias y rechazo."""
    rgb = image.convert("RGB")
    w, h = rgb.size
    arr = np.array(rgb)

    # Recortar área central del gráfico (evitando barras de menú arriba/izquierda/abajo del bróker)
    y0, y1 = int(h * 0.14), int(h * 0.86)
    x0, x1 = int(w * 0.08), int(w * 0.92)
    plot = arr[y0:y1, x0:x1, :]
    ph, pw, _ = plot.shape

    r = plot[:, :, 0].astype(np.int16)
    g = plot[:, :, 1].astype(np.int16)
    b = plot[:, :, 2].astype(np.int16)

    bull_mask = (g > r + 20) & (g > b + 12) & (g > 75)
    bear_mask = (r > g + 20) & (r > b + 12) & (r > 75)

    # Dividir el gráfico en 24 columnas para leer evolución de velas
    n_cols = 24
    col_w = max(1, pw // n_cols)
    col_bull = []
    col_bear = []
    col_cy = []
    for i in range(n_cols):
        xs = i * col_w
        xe = min(pw, (i + 1) * col_w)
        bm = bull_mask[:, xs:xe]
        rm = bear_mask[:, xs:xe]
        bc = int(np.sum(bm))
        rc = int(np.sum(rm))
        col_bull.append(bc)
        col_bear.append(rc)
        both = bm | rm
        ys = np.where(both)[0]
        col_cy.append(float(np.mean(ys)) / max(1, ph) if len(ys) > 4 else np.nan)

    mid_y = np.nanmean(col_cy[6:15]) if not np.all(np.isnan(col_cy[6:15])) else 0.5
    rec_y = np.nanmean(col_cy[15:24]) if not np.all(np.isnan(col_cy[15:24])) else 0.5
    slope = mid_y - rec_y  # > 0 => precio subiendo; < 0 => precio bajando

    recent_bull = sum(col_bull[17:24])
    recent_bear = sum(col_bear[17:24])
    tot_rec = max(1, recent_bull + recent_bear)
    bull_pct = recent_bull / tot_rec * 100.0
    bear_pct = 100.0 - bull_pct

    last_bull = sum(col_bull[21:24])
    last_bear = sum(col_bear[21:24])

    row_activity = np.sum(bull_mask | bear_mask, axis=1)
    top_band = float(np.mean(row_activity[: max(1, ph // 3)]))
    bot_band = float(np.mean(row_activity[max(1, 2 * ph // 3) :]))

    # Detectar divisa REAL: 1) OCR en la imagen, 2) pregunta del usuario, 3) hint explícito (nunca asumir EURUSD por defecto)
    ocr_pair = _ocr_detect_pair(rgb)
    q_pair = ""
    if user_question:
        m = re.search(r"([A-Z]{3,5}\s*/\s*[A-Z]{3,5}(?:\s*\(?OTC\)?)?)", user_question.upper())
        if m:
            q_pair = m.group(1).replace(" ", "")

    pair_detected = ocr_pair or q_pair or (pair_hint.strip() if pair_hint.strip() else "")
    pair_spoken = pair_detected if pair_detected else "el gráfico que estás compartiendo"
    pair_label = pair_detected if pair_detected else "No visible en OCR (escribe el par arriba o activa GEMINI_API_KEY)"

    if slope > 0.045 and bull_pct >= 60 and last_bull > last_bear * 1.15:
        has_trade = True
        signal = "COMPRA"
        verdict_line = "✅ **HAY OPERACIÓN — COMPRA (CALL)**"
        entry_desc = (
            "Entrada sugerida **al alza (1 a 3 minutos)** aprovechando impulso alcista limpio "
            "tras ruptura/continuación en las últimas velas. **Invalidación:** si la vela actual cierra por debajo del mínimo previo."
        )
        spoken_core = (
            f"Sí, veo una operación clara de compra en {pair_spoken}. "
            f"La estructura viene subiendo con {bull_pct:.0f} por ciento de presión alcista en las últimas velas. "
            "Puedes buscar compra de uno a tres minutos si mantiene el soporte."
        )
    elif slope < -0.045 and bear_pct >= 60 and last_bear > last_bull * 1.15:
        has_trade = True
        signal = "VENTA"
        verdict_line = "✅ **HAY OPERACIÓN — VENTA (PUT)**"
        entry_desc = (
            "Entrada sugerida **a la baja (1 a 3 minutos)** por continuidad bajista y presión vendedora dominante. "
            "**Invalidación:** si el precio recupera con fuerza el máximo de la vela anterior."
        )
        spoken_core = (
            f"Sí, veo una operación clara de venta en {pair_spoken}. "
            f"El gráfico viene cayendo con {bear_pct:.0f} por ciento de presión vendedora reciente. "
            "Busca venta de uno a tres minutos siempre que no rompa el techo inmediato."
        )
    elif rec_y < 0.30 and bear_pct >= 52 and top_band > bot_band:
        has_trade = True
        signal = "VENTA"
        verdict_line = "✅ **HAY OPERACIÓN — VENTA POR RECHAZO EN TECHO (PUT)**"
        entry_desc = (
            "El precio está tocando la zona alta del gráfico con entrada de velas rojas. "
            "Posible entrada **a la baja (1 a 2 minutos)** al confirmar rechazo en resistencia."
        )
        spoken_core = (
            f"Sí, veo una posible venta por rechazo en resistencia en {pair_spoken}. "
            "El precio está en zona alta y empiezan a dominar velas rojas."
        )
    elif rec_y > 0.70 and bull_pct >= 52 and bot_band > top_band:
        has_trade = True
        signal = "COMPRA"
        verdict_line = "✅ **HAY OPERACIÓN — COMPRA POR REBOTE EN SOPORTE (CALL)**"
        entry_desc = (
            "El precio está apoyado en la zona baja del gráfico con reacción alcista. "
            "Posible entrada **al alza (1 a 2 minutos)** si la vela actual confirma rebote."
        )
        spoken_core = (
            f"Sí, veo una posible compra por rebote en soporte en {pair_spoken}. "
            "El precio tocó zona baja y están entrando velas verdes."
        )
    else:
        has_trade = False
        signal = "ESPERAR"
        verdict_line = "⛔ **NO HAY OPERACIÓN EN ESTE MOMENTO (ESPERAR)**"
        entry_desc = (
            "Las velas recientes están mezcladas o en rango lateral sin ruptura ni rechazo limpio. "
            "Espera una vela de confirmación clara sobre soporte o resistencia antes de entrar."
        )
        spoken_core = (
            f"En este momento no hay operación clara en {pair_spoken}. "
            f"Las velas están divididas con {bull_pct:.0f} por ciento verdes y {bear_pct:.0f} por ciento rojas. "
            "Te recomiendo esperar una ruptura o rechazo más limpio."
        )

    trend_txt = "Alcista" if slope > 0.03 else ("Bajista" if slope < -0.03 else "Lateral / Rango")
    markdown = (
        f"### 🔎 Escáner Visual OTC Detallado\n"
        f"- **🪙 Moneda / Activo:** `{pair_label}`\n"
        f"- **🚦 Veredicto:** {verdict_line}\n"
        f"- **🎯 Posible Entrada:** {entry_desc}\n"
        f"- **📊 Estructura detectada:** Tendencia **{trend_txt}** | Zona reciente: **{bull_pct:.0f}% alcista / {bear_pct:.0f}% bajista**."
    )
    return {
        "pair": pair_label,
        "has_trade": has_trade,
        "signal": signal,
        "markdown": markdown,
        "spoken": spoken_core,
    }


def analyze_otc_image(
    image: Image.Image,
    pair_hint: str = "",
    user_email: str = "",
    api_key: str = "",
    user_question: str = "",
) -> dict:
    """Analiza una captura OTC de forma detallada: detecta moneda real, si hay operación o no, y entradas exactas."""
    if not api_key:
        return _local_otc_cv_analysis(image, pair_hint=pair_hint, user_question=user_question)

    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        mem_ctx = get_memory_context_text(user_email, max_items=10)
        q_extra = f"\nPregunta específica del usuario: {user_question}" if user_question else ""
        hint_extra = f"\nReferencia opcional del usuario: {pair_hint}" if pair_hint else ""

        prompt = (
            "Eres ATLAS, una IA analista técnica experta en gráficos OTC (IQ Option, Quotex, Pocket Option, TradingView). "
            f"Conocimiento aprendido en la Nube Global:\n{mem_ctx}\n{hint_extra}{q_extra}\n\n"
            "Observa la imagen CON MÁXIMO DETALLE (esquina superior izquierda para leer el nombre EXACTO de la moneda/par/activo que está en el gráfico, nunca inventes EUR/USD si dice otro par, temporalidad, últimas 5 a 10 velas, mechas de rechazo, soportes, resistencias y medias móviles).\n"
            "Responde EXACTAMENTE con este formato en español:\n"
            "MONEDA: <nombre exacto del par o activo que ves en la imagen, ej. GBP/JPY (OTC), USD/BRL (OTC), BTC/USD, o 'No visible' si está recortado>\n"
            "OPERACION: <escribe exactamente 'HAY OPERACIÓN: COMPRA (CALL)', 'HAY OPERACIÓN: VENTA (PUT)' o 'NO HAY OPERACIÓN (ESPERAR)'>\n"
            "ENTRADA: <explica la entrada exacta, temporalidad sugerida 1m/2m/5m, punto de gatillo e invalidación; si no hay operación, explica qué debe ocurrir para entrar>\n"
            "DETALLE: <lectura técnica detallada de tendencia, últimas velas, mechas, soportes/resistencias>\n"
            "VOZ: <resumen hablado natural de 2 a 3 frases respondiendo directo si hay operación o no, qué moneda es y por qué>"
        )
        resp = client.models.generate_content(model="gemini-2.5-flash", contents=[prompt, image])
        raw = (resp.text or "").strip()

        def _extract(tag: str, default: str = "") -> str:
            m = re.search(rf"^{tag}:\s*(.+?)(?=\n[A-ZÁÉÍÓÚ]+:|\Z)", raw, flags=re.MULTILINE | re.DOTALL | re.IGNORECASE)
            return m.group(1).strip() if m else default

        pair_out = _extract("MONEDA", pair_hint or "No visible")
        op_out = _extract("OPERACION", "NO HAY OPERACIÓN (ESPERAR)")
        entry_out = _extract("ENTRADA", raw[:260])
        detail_out = _extract("DETALLE", raw)
        spoken_out = _extract("VOZ", f"En {pair_out}: {op_out}. {entry_out[:180]}")

        op_up = op_out.upper()
        has_trade = "HAY OPERACIÓN" in op_up and "NO HAY OPERACIÓN" not in op_up
        signal = "COMPRA" if "COMPRA" in op_up else ("VENTA" if "VENTA" in op_up else "ESPERAR")
        badge = "✅" if has_trade else "⛔"

        markdown = (
            f"### 🔎 Escáner Visual OTC Detallado\n"
            f"- **🪙 Moneda / Activo:** `{pair_out}`\n"
            f"- **🚦 Veredicto:** {badge} **{op_out}**\n"
            f"- **🎯 Posible Entrada:** {entry_out}\n"
            f"- **📊 Lectura Detallada:** {detail_out}"
        )
        return {
            "pair": pair_out,
            "has_trade": has_trade,
            "signal": signal,
            "markdown": markdown,
            "spoken": spoken_out,
        }
    except Exception:
        return _local_otc_cv_analysis(image, pair_hint=pair_hint, user_question=user_question)
