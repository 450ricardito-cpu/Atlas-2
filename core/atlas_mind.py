"""Motor propio de conciencia e investigación profunda de ATLAS (Rojas Corporation).
Combina búsqueda web multi-fuente estilo Perplexity, lectura de páginas web reales,
Wikipedia extendida, DuckDuckGo, cálculo seguro y análisis de archivos e imágenes.
"""

from __future__ import annotations

import ast
import html
import io
import operator
import re
from typing import Any
from urllib.parse import unquote, urlparse, parse_qs

import numpy as np
import pandas as pd
import requests
from PIL import Image

WIKI_ES_API = "https://es.wikipedia.org/w/api.php"
WIKI_EN_API = "https://en.wikipedia.org/w/api.php"
DDG_HTML = "https://html.duckduckgo.com/html/"
DDG_INSTANT = "https://api.duckduckgo.com/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
}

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


def _strip_html_to_text(raw_html: str) -> str:
    cleaned = re.sub(r"(?is)<(script|style|noscript|header|footer|nav|aside)[^>]*>.*?</\1>", " ", raw_html)
    paragraphs = re.findall(r"(?is)<p[^>]*>(.*?)</p>", cleaned)
    texts = []
    for p in paragraphs:
        t = re.sub(r"(?is)<[^>]+>", " ", p)
        t = html.unescape(re.sub(r"\s+", " ", t)).strip()
        if len(t) > 65:
            texts.append(t)
    if not texts:
        plain = re.sub(r"(?is)<[^>]+>", " ", cleaned)
        plain = html.unescape(re.sub(r"\s+", " ", plain)).strip()
        return plain[:2200]
    return "\n\n".join(texts[:8])[:2600]


def search_web_sources(query: str, max_results: int = 4) -> list[dict[str, str]]:
    """Busca en la web abierta (DuckDuckGo HTML) y extrae el contenido real de cada página."""
    found: list[dict[str, str]] = []
    try:
        resp = requests.post(DDG_HTML, data={"q": query, "kl": "wt-wt"}, headers=HEADERS, timeout=10)
        links = re.findall(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', resp.text, re.S)
        snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', resp.text, re.S)
        for idx, (href, raw_title) in enumerate(links[: max_results + 2]):
            if len(found) >= max_results:
                break
            title = html.unescape(re.sub(r"<[^>]+>", "", raw_title)).strip()
            snippet = html.unescape(re.sub(r"<[^>]+>", "", snippets[idx])).strip() if idx < len(snippets) else ""
            real_url = href
            if "uddg=" in href:
                qs = parse_qs(urlparse(href).query)
                if qs.get("uddg"):
                    real_url = unquote(qs["uddg"][0])
            if not real_url.startswith("http") or "duckduckgo.com" in real_url:
                continue
            page_text = snippet
            try:
                pr = requests.get(real_url, headers=HEADERS, timeout=7)
                if pr.status_code == 200 and "text/html" in pr.headers.get("Content-Type", ""):
                    extracted = _strip_html_to_text(pr.text)
                    if len(extracted) > len(page_text):
                        page_text = extracted
            except Exception:
                pass
            if page_text:
                found.append({"title": title or real_url, "url": real_url, "content": page_text})
    except Exception:
        pass
    return found


def search_wikipedia_deep(query: str, lang: str = "es", limit: int = 2) -> list[dict[str, str]]:
    """Obtiene artículos extensos (no solo resúmenes cortos) desde Wikipedia."""
    api_url = WIKI_ES_API if lang == "es" else WIKI_EN_API
    results: list[dict[str, str]] = []
    try:
        r = requests.get(
            api_url,
            params={"action": "query", "list": "search", "srsearch": query, "srlimit": limit, "format": "json", "utf8": 1},
            headers={"User-Agent": "ATLAS-TradingAI/2.0 (Rojas Corporation)"},
            timeout=8,
        )
        hits = r.json().get("query", {}).get("search", [])
        for h in hits[:limit]:
            title = h.get("title", "")
            if not title:
                continue
            full_r = requests.get(
                api_url,
                params={
                    "action": "query",
                    "prop": "extracts|info",
                    "inprop": "url",
                    "explaintext": 1,
                    "exchars": 2600,
                    "titles": title,
                    "format": "json",
                    "utf8": 1,
                },
                headers={"User-Agent": "ATLAS-TradingAI/2.0 (Rojas Corporation)"},
                timeout=8,
            )
            pages = full_r.json().get("query", {}).get("pages", {})
            for pdata in pages.values():
                ext = (pdata.get("extract") or "").strip()
                purl = pdata.get("fullurl") or f"https://{lang}.wikipedia.org/wiki/{requests.utils.quote(title.replace(' ', '_'))}"
                if ext:
                    results.append({"title": title, "content": ext, "url": purl})
    except Exception:
        pass
    return results


def search_duckduckgo_instant(query: str) -> dict[str, str]:
    try:
        r = requests.get(
            DDG_INSTANT,
            params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
            headers={"User-Agent": "ATLAS-TradingAI/2.0"},
            timeout=6,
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


def inspect_uploaded_file(uploaded_file: Any) -> dict[str, Any]:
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
        summary = f"Imagen `{fname}` ({w}x{h} px, luminosidad {brightness:.0f}/255)."
        if green_px + red_px > (w * h * 0.01):
            bull_pct = green_px / max(1, green_px + red_px) * 100
            summary += f" Lectura de velas/gráfico: {bull_pct:.0f}% presión alcista (verde) frente a {100-bull_pct:.0f}% bajista (rojo)."
        return {"type": "image", "name": fname, "content": summary, "pil": img}

    if ext == "pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw))
            pages_txt = [p.extract_text() or "" for p in reader.pages[:20]]
            full_txt = "\n".join(pages_txt).strip()
            return {"type": "document", "name": fname, "content": f"PDF `{fname}` ({len(reader.pages)} páginas):\n{full_txt[:6000]}"}
        except Exception as exc:
            return {"type": "document", "name": fname, "content": f"No se pudo leer el PDF `{fname}`: {exc}"}

    if ext == "csv":
        try:
            df = pd.read_csv(io.BytesIO(raw))
            desc = df.describe(include="all").to_string()[:2500]
            head = df.head(10).to_string()
            return {
                "type": "document",
                "name": fname,
                "content": f"CSV `{fname}` ({len(df)} filas, columnas {list(df.columns)}):\n{head}\n\nEstadísticas:\n{desc}",
            }
        except Exception:
            pass

    try:
        txt = raw.decode("utf-8", errors="replace").strip()
        return {"type": "document", "name": fname, "content": f"Archivo `{fname}`:\n{txt[:6000]}"}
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
    """Motor de investigación profunda de ATLAS: múltiples fuentes web + Wikipedia extendida + archivos + Gemini opcional."""
    q = (question or "").strip()
    q_low = q.lower()
    sources: list[str] = []
    file_info = inspect_uploaded_file(uploaded_file)

    if any(k in q_low for k in ["quien eres", "quién eres", "que eres", "qué eres", "quien te creo", "quién te creó"]):
        reply = (
            f"Hola {user_name}, soy **ATLAS**, una inteligencia artificial autónoma creada por **Rojas Corporation** (2026).\n\n"
            "Investigo en tiempo real en múltiples páginas web abiertas y enciclopedias como Wikipedia, analizo documentos e imágenes "
            "que me compartas y ejecuto análisis cuantitativo avanzado para mercados Spot, Futuros y OTC."
        )
        return reply, sources

    web_hits: list[dict[str, str]] = []
    wiki_hits: list[dict[str, str]] = []
    ddg_hit: dict[str, str] = {}

    if use_web_knowledge and q:
        clean_q = re.sub(r"^(que es|qué es|quien es|quién es|explicame|explícame|dime sobre|hablame de|háblame de|investiga sobre)\s+", "", q_low).strip(" ?¿!¡")
        search_term = clean_q or q
        web_hits = search_web_sources(q, max_results=4)
        wiki_hits = search_wikipedia_deep(search_term, lang="es", limit=2)
        if not wiki_hits:
            wiki_hits = search_wikipedia_deep(search_term, lang="en", limit=1)
        ddg_hit = search_duckduckgo_instant(search_term)

        for wh in web_hits:
            sources.append(f"[{wh['title'][:65]}]({wh['url']})")
        for wk in wiki_hits:
            sources.append(f"[{wk['title']} (Wikipedia)]({wk['url']})")
        if ddg_hit.get("url"):
            sources.append(f"[{ddg_hit.get('heading') or 'Referencia'}]({ddg_hit['url']})")

    # Si hay Gemini en Secrets, sintetiza extensamente toda la investigación web + archivo
    if gemini_key:
        try:
            from google import genai

            client = genai.Client(api_key=gemini_key)
            ctx_parts = [
                f"Eres ATLAS, una IA de investigación profunda creada por Rojas Corporation. Responde en español de forma EXTENSA, detallada, bien estructurada y fluida para {user_name}.",
            ]
            if chat_history:
                ctx_parts.append("Historial:\n" + "\n".join(f"{m['role']}: {m['content'][:300]}" for m in chat_history[-6:]))
            if web_hits:
                ctx_parts.append("Fuentes web en tiempo real:\n" + "\n\n".join(f"### {w['title']} ({w['url']})\n{w['content'][:1500]}" for w in web_hits))
            if wiki_hits:
                ctx_parts.append("Wikipedia extendida:\n" + "\n\n".join(f"### {w['title']}\n{w['content'][:1800]}" for w in wiki_hits))
            if file_info and file_info.get("type") == "document":
                ctx_parts.append(f"Archivo adjunto:\n{file_info['content']}")
            ctx_parts.append(f"Pregunta del usuario: {q or 'Analiza detalladamente el archivo/imagen adjunto.'}")

            contents: Any = "\n\n".join(ctx_parts)
            if file_info and file_info.get("type") == "image" and file_info.get("pil") is not None:
                contents = [contents, file_info["pil"]]

            ans = client.models.generate_content(model="gemini-2.5-flash", contents=contents)
            if ans and ans.text:
                return ans.text.strip(), sources
        except Exception:
            pass

    # Síntesis extensa autónoma multi-fuente (sin API externa)
    sections: list[str] = []

    if file_info:
        sections.append(f"### 📎 Análisis del archivo `{file_info['name']}`\n{file_info['content'][:2500]}")

    math_res = _eval_math_expr(q)
    if math_res is not None:
        val_str = f"{int(math_res)}" if math_res.is_integer() else f"{math_res:,.6f}".rstrip("0").rstrip(".")
        sections.append(f"### 🧮 Cálculo exacto\nEl resultado de `{q}` es **{val_str}**.")

    if wiki_hits:
        sections.append(f"### 📌 Concepto Principal — {wiki_hits[0]['title']}\n{wiki_hits[0]['content'][:2200]}")

    if web_hits:
        web_blocks = []
        for idx, wh in enumerate(web_hits[:3], 1):
            web_blocks.append(f"**{idx}. {wh['title']}**\n{wh['content'][:1100]}")
        sections.append("### 🌐 Investigación Multi-Fuente en la Web\n" + "\n\n".join(web_blocks))
    elif ddg_hit and ddg_hit.get("text"):
        sections.append(f"### 🌐 Referencia Directa\n{ddg_hit['text']}")

    if len(wiki_hits) > 1:
        sections.append(f"### 📚 Contexto Complementario — {wiki_hits[1]['title']}\n{wiki_hits[1]['content'][:1200]}")

    if not sections:
        if any(g in q_low for g in ["hola", "buenos dias", "buenas tardes", "buenas noches", "como estas", "qué tal", "que tal"]):
            sections.append(
                f"¡Hola {user_name}! Estoy activa y conectada a la web. Pregúntame lo que quieras: puedo investigar noticias, "
                "ciencia, historia, tecnología, finanzas o analizar documentos e imágenes que me subas."
            )
        else:
            sections.append(
                f"He buscado sobre **\"{q}\"**, pero no encontré suficientes párrafos abiertos con esa frase exacta. "
                "Prueba formulando la pregunta con palabras clave más específicas o adjunta un archivo para analizarlo a fondo."
            )

    return "\n\n".join(sections), sources
