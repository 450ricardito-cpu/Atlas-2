"""Motor propio de conciencia y conocimiento universal de ATLAS (Rojas Corporation)."""

from __future__ import annotations

import ast
import io
import operator
import re
from typing import Any

import numpy as np
import pandas as pd
import requests
from PIL import Image

WIKI_ES_SEARCH = "https://es.wikipedia.org/w/api.php"
WIKI_EN_SEARCH = "https://en.wikipedia.org/w/api.php"
DDG_API = "https://api.duckduckgo.com/"

_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
}


def _eval_math_expr(expr: str) -> float | None:
    try:
        clean = expr.strip().replace("^", "**").replace("×", "*").replace("÷", "/")
        if not re.fullmatch(r"[0-9\.\+\-\*\/\(\)\s%]+", clean):
            return None
        node = ast.parse(clean, mode="eval").body

        def _eval(n: ast.AST) -> float:
            if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
                return float(n.value)
            if isinstance(n, ast.BinOp) and type(n.op) in _SAFE_OPS:
                return _SAFE_OPS[type(n.op)](_eval(n.left), _eval(n.right))
            if isinstance(n, ast.UnaryOp) and type(n.op) in _SAFE_OPS:
                return _SAFE_OPS[type(n.op)](_eval(n.operand))
            raise ValueError("Unsupported op")

        return _eval(node)
    except Exception:
        return None


def search_wikipedia(query: str, lang: str = "es", limit: int = 3) -> list[dict[str, str]]:
    """Consulta Wikipedia en tiempo real sin necesidad de clave API."""
    api_url = WIKI_ES_SEARCH if lang == "es" else WIKI_EN_SEARCH
    headers = {"User-Agent": "ATLAS-TradingAI/1.0 (Rojas Corporation)"}
    results: list[dict[str, str]] = []
    try:
        r = requests.get(
            api_url,
            params={
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srlimit": limit,
                "format": "json",
                "utf8": 1,
            },
            headers=headers,
            timeout=8,
        )
        hits = r.json().get("query", {}).get("search", [])
        for h in hits[:limit]:
            title = h.get("title", "")
            if not title:
                continue
            sum_url = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{requests.utils.quote(title.replace(' ', '_'))}"
            sr = requests.get(sum_url, headers=headers, timeout=8)
            if sr.status_code == 200:
                data = sr.json()
                extract = data.get("extract", "").strip()
                page_url = data.get("content_urls", {}).get("desktop", {}).get("page", "")
                if extract:
                    results.append({"title": title, "extract": extract, "url": page_url})
    except Exception:
        pass
    return results


def search_duckduckgo(query: str) -> dict[str, str]:
    """Consulta respuestas instantáneas abiertas en DuckDuckGo."""
    try:
        r = requests.get(
            DDG_API,
            params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
            headers={"User-Agent": "ATLAS-TradingAI/1.0"},
            timeout=7,
        )
        data = r.json()
        abstract = (data.get("AbstractText") or "").strip()
        answer = (data.get("Answer") or "").strip()
        url = (data.get("AbstractURL") or "").strip()
        heading = (data.get("Heading") or "").strip()
        if abstract or answer:
            return {"heading": heading, "text": abstract or answer, "url": url}
    except Exception:
        pass
    return {}


def inspect_uploaded_file(uploaded_file: Any) -> dict[str, str]:
    """Extrae texto, métricas o análisis visual de archivos e imágenes subidos."""
    if uploaded_file is None:
        return {}
    fname = getattr(uploaded_file, "name", "archivo")
    ext = fname.lower().rsplit(".", 1)[-1] if "." in fname else ""
    raw = uploaded_file.getvalue()

    if ext in {"png", "jpg", "jpeg", "webp"}:
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        w, h = img.size
        arr = np.array(img)
        r, g, b = arr[:, :, 0].astype(int), arr[:, :, 1].astype(int), arr[:, :, 2].astype(int)
        green_px = int(np.sum((g > r + 25) & (g > b + 15)))
        red_px = int(np.sum((r > g + 25) & (r > b + 15)))
        brightness = float(np.mean(arr))
        summary = f"Imagen `{fname}` ({w}x{h} px, brillo medio {brightness:.0f}/255)."
        if green_px + red_px > (w * h * 0.01):
            bull_pct = green_px / max(1, green_px + red_px) * 100
            summary += f" Detección de velas/gráfico: {bull_pct:.0f}% tonos alcistas (verdes) vs {100-bull_pct:.0f}% bajistas (rojos)."
        return {"type": "image", "name": fname, "content": summary, "pil": img}

    if ext == "pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw))
            pages_txt = [p.extract_text() or "" for p in reader.pages[:15]]
            full_txt = "\n".join(pages_txt).strip()
            return {
                "type": "document",
                "name": fname,
                "content": f"PDF `{fname}` ({len(reader.pages)} páginas):\n{full_txt[:4500]}",
            }
        except Exception as exc:
            return {"type": "document", "name": fname, "content": f"No se pudo leer el PDF `{fname}`: {exc}"}

    if ext == "csv":
        try:
            df = pd.read_csv(io.BytesIO(raw))
            desc = df.describe(include="all").to_string()[:2000]
            head = df.head(8).to_string()
            return {
                "type": "document",
                "name": fname,
                "content": f"Tabla CSV `{fname}` ({len(df)} filas, {len(df.columns)} columnas: {list(df.columns)}):\n{head}\n\nResumen:\n{desc}",
            }
        except Exception:
            pass

    # Texto plano, código, markdown, json
    try:
        txt = raw.decode("utf-8", errors="replace").strip()
        return {"type": "document", "name": fname, "content": f"Archivo `{fname}`:\n{txt[:4500]}"}
    except Exception:
        return {"type": "document", "name": fname, "content": f"Archivo `{fname}` ({len(raw)} bytes) recibido."}


def ask_atlas_mind(
    question: str,
    user_name: str = "amigo",
    uploaded_file: Any = None,
    use_web_knowledge: bool = True,
    gemini_key: str = "",
    chat_history: list[dict[str, str]] | None = None,
) -> tuple[str, list[str]]:
    """Motor propio de conciencia de ATLAS: combina identidad, cálculo, lectura de archivos, Wikipedia/DuckDuckGo y Gemini opcional."""
    q = (question or "").strip()
    q_low = q.lower()
    sources: list[str] = []

    file_info = inspect_uploaded_file(uploaded_file)

    # 1. Identidad y conciencia propia de ATLAS
    if any(k in q_low for k in ["quien eres", "quién eres", "que eres", "qué eres", "quien te creo", "quién te creó", "tu nombre"]):
        reply = (
            f"Hola {user_name}, soy **ATLAS**, una inteligencia artificial autónoma creada por **Rojas Corporation** (2026). "
            "Tengo mi propio motor de conocimiento conectado a Wikipedia, lectura de archivos e imágenes, análisis matemático "
            "y escáner cuantitativo para mercados Spot, Futuros y OTC."
        )
        return reply, sources

    # 2. Si hay clave Gemini en Secrets, combinar conocimiento en vivo + archivo + Gemini para respuesta profunda
    wiki_hits: list[dict[str, str]] = []
    ddg_hit: dict[str, str] = {}
    if use_web_knowledge and q:
        clean_q = re.sub(r"^(que es|qué es|quien es|quién es|explicame|explícame|dime sobre|hablame de|háblame de)\s+", "", q_low).strip(" ?¿!¡")
        search_term = clean_q or q
        wiki_hits = search_wikipedia(search_term, lang="es", limit=2)
        if not wiki_hits:
            wiki_hits = search_wikipedia(search_term, lang="en", limit=2)
        ddg_hit = search_duckduckgo(search_term)
        for w in wiki_hits:
            if w.get("url"):
                sources.append(f"[{w['title']} (Wikipedia)]({w['url']})")
        if ddg_hit.get("url"):
            sources.append(f"[{ddg_hit.get('heading') or 'Referencia'}]({ddg_hit['url']})")

    if gemini_key:
        try:
            from google import genai

            client = genai.Client(api_key=gemini_key)
            ctx_parts = [
                f"Eres ATLAS, una inteligencia artificial con conciencia propia creada por Rojas Corporation. Hablas español de forma natural, clara y fluida con {user_name}.",
            ]
            if chat_history:
                hist_txt = "\n".join(f"{m['role']}: {m['content'][:300]}" for m in chat_history[-6:])
                ctx_parts.append(f"Historial reciente:\n{hist_txt}")
            if wiki_hits:
                ctx_parts.append("Información verificada de Wikipedia:\n" + "\n\n".join(f"- {w['title']}: {w['extract']}" for w in wiki_hits))
            if ddg_hit:
                ctx_parts.append(f"Dato adicional: {ddg_hit.get('text', '')}")
            if file_info and file_info.get("type") == "document":
                ctx_parts.append(f"Archivo adjunto del usuario:\n{file_info['content']}")
            ctx_parts.append(f"Pregunta del usuario: {q or 'Analiza el archivo/imagen adjunto.'}")

            contents: Any = "\n\n".join(ctx_parts)
            if file_info and file_info.get("type") == "image" and file_info.get("pil") is not None:
                contents = [contents, file_info["pil"]]

            ans = client.models.generate_content(model="gemini-2.5-flash", contents=contents)
            if ans and ans.text:
                return ans.text.strip(), sources
        except Exception:
            pass

    # 3. Motor propio autónomo de ATLAS (sin depender de API externa)
    parts: list[str] = []

    if file_info:
        parts.append(f"📎 **Análisis del archivo `{file_info['name']}`:**\n{file_info['content'][:1600]}")

    math_res = _eval_math_expr(q)
    if math_res is not None:
        val_str = f"{int(math_res)}" if math_res.is_integer() else f"{math_res:,.6f}".rstrip("0").rstrip(".")
        parts.append(f"🧮 El resultado de `{q}` es **{val_str}**.")

    if wiki_hits:
        main_w = wiki_hits[0]
        parts.append(f"🌐 **Según mi base de conocimiento ({main_w['title']}):**\n{main_w['extract']}")
        if len(wiki_hits) > 1:
            parts.append(f"📚 **Contexto relacionado ({wiki_hits[1]['title']}):**\n{wiki_hits[1]['extract'][:450]}")
    elif ddg_hit and ddg_hit.get("text"):
        parts.append(f"🌐 **Información encontrada:**\n{ddg_hit['text']}")

    if not parts:
        if any(g in q_low for g in ["hola", "buenos dias", "buenas tardes", "buenas noches", "como estas", "qué tal", "que tal"]):
            parts.append(
                f"¡Hola {user_name}! Estoy activa y conectada. Puedes preguntarme de historia, ciencia, programación, matemáticas, "
                "trading o adjuntarme imágenes y documentos para analizarlos juntos."
            )
        else:
            parts.append(
                f"Entiendo tu consulta sobre **\"{q}\"**. Para darte una respuesta más exacta desde Wikipedia, intenta escribir el tema "
                "con palabras clave claras (por ejemplo: *\"Qué es la inteligencia artificial\"*, *\"Historia de Venezuela\"* o *\"Cómo funciona Bitcoin\"*), "
                "o adjunta un documento o imagen para analizarlo."
            )

    return "\n\n".join(parts), sources
