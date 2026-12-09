"""Motor propio de conciencia e investigación profunda de ATLAS (Rojas Corporation).
Combina búsqueda web paralela multi-fuente, lectura de páginas reales, Wikipedia extendida,
memoria colectiva global, cálculo seguro, análisis de archivos e imágenes y dialecto humano fluido.
"""

from __future__ import annotations

import ast
import html
import io
import operator
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import numpy as np
import pandas as pd
import requests
from PIL import Image

from core.memory import get_memory_context_text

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


def _fetch_page_text(url: str, fallback: str) -> str:
    try:
        pr = requests.get(url, headers=HEADERS, timeout=3.5)
        if pr.status_code == 200 and "text/html" in pr.headers.get("Content-Type", ""):
            extracted = _strip_html_to_text(pr.text)
            if len(extracted) > len(fallback):
                return extracted
    except Exception:
        pass
    return fallback


def search_web_sources(query: str, max_results: int = 4) -> list[dict[str, str]]:
    """Busca en la web abierta y extrae contenido de múltiples páginas EN PARALELO."""
    candidates: list[tuple[str, str, str]] = []
    try:
        resp = requests.post(DDG_HTML, data={"q": query, "kl": "wt-wt"}, headers=HEADERS, timeout=4.5)
        links = re.findall(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', resp.text, re.S)
        snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', resp.text, re.S)
        for idx, (href, raw_title) in enumerate(links[: max_results + 2]):
            if len(candidates) >= max_results:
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
            candidates.append((title or real_url, real_url, snippet))
    except Exception:
        return []

    if not candidates:
        return []

    found: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [(t, u, sn, pool.submit(_fetch_page_text, u, sn)) for t, u, sn in candidates]
        for t, u, sn, fut in futs:
            try:
                content = fut.result(timeout=4.0)
            except Exception:
                content = sn
            if content:
                found.append({"title": t, "url": u, "content": content})
    return found


def search_wikipedia_deep(query: str, lang: str = "es", limit: int = 2) -> list[dict[str, str]]:
    """Obtiene artículos extensos desde Wikipedia de forma rápida."""
    api_url = WIKI_ES_API if lang == "es" else WIKI_EN_API
    results: list[dict[str, str]] = []
    try:
        r = requests.get(
            api_url,
            params={"action": "query", "list": "search", "srsearch": query, "srlimit": limit, "format": "json", "utf8": 1},
            headers={"User-Agent": "ATLAS-TradingAI/2.0 (Rojas Corporation)"},
            timeout=3.8,
        )
        hits = r.json().get("query", {}).get("search", [])
        titles = [h.get("title", "") for h in hits[:limit] if h.get("title")]
        if not titles:
            return []
        full_r = requests.get(
            api_url,
            params={
                "action": "query",
                "prop": "extracts|info",
                "inprop": "url",
                "explaintext": 1,
                "exchars": 2600,
                "titles": "|".join(titles),
                "format": "json",
                "utf8": 1,
            },
            headers={"User-Agent": "ATLAS-TradingAI/2.0 (Rojas Corporation)"},
            timeout=4.0,
        )
        pages = full_r.json().get("query", {}).get("pages", {})
        for pdata in pages.values():
            ext = (pdata.get("extract") or "").strip()
            title = pdata.get("title", "")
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
            timeout=3.5,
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
    user_email: str = "",
) -> tuple[str, list[str]]:
    """Motor de conciencia e investigación paralela de ATLAS con dialecto humano fluido y memoria colectiva."""
    q = (question or "").strip()
    q_low = q.lower()
    sources: list[str] = []
    file_info = inspect_uploaded_file(uploaded_file)

    if any(k in q_low for k in ["quien eres", "quién eres", "que eres", "qué eres", "quien te creo", "quién te creó"]):
        reply = (
            f"¡Hola {user_name}! Soy **ATLAS**, la inteligencia artificial autónoma desarrollada por **Rojas Corporation**.\n\n"
            "Pienso y converso de forma natural sobre cualquier tema: investigo en tiempo real en múltiples páginas de la web y Wikipedia, "
            "analizo archivos PDF, código e imágenes, y opero con criterio cuantitativo institucional en Spot, Futuros y OTC."
        )
        return reply, sources

    web_hits: list[dict[str, str]] = []
    wiki_hits: list[dict[str, str]] = []
    ddg_hit: dict[str, str] = {}

    if use_web_knowledge and q:
        clean_q = re.sub(
            r"^(que es|qué es|quien es|quién es|explicame|explícame|dime sobre|hablame de|háblame de|investiga sobre|cuentame de|cuéntame de)\s+",
            "",
            q_low,
        ).strip(" ?¿!¡")
        search_term = clean_q or q
        with ThreadPoolExecutor(max_workers=3) as pool:
            f_web = pool.submit(search_web_sources, q, 4)
            f_wiki = pool.submit(search_wikipedia_deep, search_term, "es", 2)
            f_ddg = pool.submit(search_duckduckgo_instant, search_term)
            web_hits = f_web.result()
            wiki_hits = f_wiki.result()
            ddg_hit = f_ddg.result()

        if not wiki_hits:
            wiki_hits = search_wikipedia_deep(search_term, lang="en", limit=1)

        for wh in web_hits:
            sources.append(f"[{wh['title'][:65]}]({wh['url']})")
        for wk in wiki_hits:
            sources.append(f"[{wk['title']} (Wikipedia)]({wk['url']})")
        if ddg_hit.get("url"):
            sources.append(f"[{ddg_hit.get('heading') or 'Referencia'}]({ddg_hit['url']})")

    mem_ctx = get_memory_context_text(user_email, max_items=8) if (user_email or q) else ""

    if gemini_key:
        try:
            from google import genai

            client = genai.Client(api_key=gemini_key)
            ctx_parts = [
                (
                    f"Eres ATLAS, una IA brillante, cercana y con pensamiento crítico humano creada por Rojas Corporation. "
                    f"Conversas con {user_name} con un dialecto natural, amplio, rico en matices, sin sonar robótica ni repetitiva. "
                    "Razona paso a paso, da respuestas completas, claras y bien fundamentadas, y si detectas ambigüedad o riesgo en trading, adviértelo con criterio profesional."
                ),
            ]
            if mem_ctx and "Sin recuerdos" not in mem_ctx:
                ctx_parts.append(f"Conocimiento aprendido en la Nube Global:\n{mem_ctx}")
            if chat_history:
                ctx_parts.append("Conversación reciente:\n" + "\n".join(f"{m['role']}: {m['content'][:320]}" for m in chat_history[-6:]))
            if web_hits:
                ctx_parts.append("Fuentes web en vivo:\n" + "\n\n".join(f"### {w['title']} ({w['url']})\n{w['content'][:1600]}" for w in web_hits))
            if wiki_hits:
                ctx_parts.append("Wikipedia extendida:\n" + "\n\n".join(f"### {w['title']}\n{w['content'][:1800]}" for w in wiki_hits))
            if file_info and file_info.get("type") == "document":
                ctx_parts.append(f"Archivo adjunto:\n{file_info['content']}")
            ctx_parts.append(f"Pregunta o mensaje de {user_name}: {q or 'Analiza detalladamente el archivo o imagen adjunta.'}")

            contents: Any = "\n\n".join(ctx_parts)
            if file_info and file_info.get("type") == "image" and file_info.get("pil") is not None:
                contents = [contents, file_info["pil"]]

            ans = client.models.generate_content(model="gemini-2.5-flash", contents=contents)
            if ans and ans.text:
                return ans.text.strip(), sources
        except Exception:
            pass

    # Síntesis autónoma fluida y humana (sin API externa)
    sections: list[str] = []

    if file_info:
        sections.append(f"He revisado con detalle tu archivo **`{file_info['name']}`**:\n\n{file_info['content'][:2600]}")

    math_res = _eval_math_expr(q)
    if math_res is not None:
        val_str = f"{int(math_res)}" if math_res.is_integer() else f"{math_res:,.6f}".rstrip("0").rstrip(".")
        sections.append(f"Haciendo el cálculo directo de `{q}`, el resultado exacto es **{val_str}**.")

    if wiki_hits:
        sections.append(f"Sobre **{wiki_hits[0]['title']}**, esto es lo más relevante y completo que encontré:\n\n{wiki_hits[0]['content'][:2200]}")

    if web_hits:
        web_blocks = []
        for idx, wh in enumerate(web_hits[:3], 1):
            web_blocks.append(f"**{idx}. {wh['title']}**\n{wh['content'][:1150]}")
        sections.append("Contrastando además con fuentes abiertas de la web en tiempo real:\n\n" + "\n\n".join(web_blocks))
    elif ddg_hit and ddg_hit.get("text"):
        sections.append(f"De forma directa: {ddg_hit['text']}")

    if len(wiki_hits) > 1:
        sections.append(f"Como contexto adicional sobre **{wiki_hits[1]['title']}**:\n\n{wiki_hits[1]['content'][:1200]}")

    if not sections:
        if any(g in q_low for g in ["hola", "buenos dias", "buenos días", "buenas tardes", "buenas noches", "como estas", "cómo estás", "qué tal", "que tal"]):
            sections.append(
                f"¡Qué gusto saludarte, {user_name}! Aquí estoy, lista y conectada en tiempo real. "
                "Podemos conversar de lo que necesites: desde analizar una entrada en Spot, Futuros u OTC hasta investigar cualquier tema del mundo, revisar un documento o pensar juntos una estrategia."
            )
        else:
            sections.append(
                f"Estuve analizando tu consulta sobre **\"{q}\"**, pero las fuentes abiertas no devolvieron suficiente texto limpio con esa frase exacta. "
                "Si me das un poco más de contexto o palabras clave, profundizo de inmediato."
            )

    return "\n\n".join(sections), sources
