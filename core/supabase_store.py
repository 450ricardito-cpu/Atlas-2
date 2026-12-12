"""Conector ligero de Supabase (PostgREST) para persistencia permanente en la nube de ATLAS.
Usa `requests.Session` con keep-alive para máxima velocidad y baja latencia en Streamlit Cloud.
Si SUPABASE_URL y SUPABASE_KEY no están configurados, retorna vacío de forma segura para usar respaldo local.
"""

from __future__ import annotations

import os
from typing import Any

import requests

_SB_SESSION = requests.Session()
_SB_CFG_CACHE: tuple[str, str] | None = None


def get_supabase_config() -> tuple[str, str]:
    global _SB_CFG_CACHE
    if _SB_CFG_CACHE is not None and _SB_CFG_CACHE[0] and _SB_CFG_CACHE[1]:
        return _SB_CFG_CACHE
    url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    key = os.environ.get("SUPABASE_KEY", "").strip()
    if not url or not key:
        try:
            import streamlit as st

            if not url and "SUPABASE_URL" in st.secrets:
                url = str(st.secrets["SUPABASE_URL"]).strip().rstrip("/")
            if not key and "SUPABASE_KEY" in st.secrets:
                key = str(st.secrets["SUPABASE_KEY"]).strip()
        except Exception:
            pass
    if url and key:
        _SB_CFG_CACHE = (url, key)
    return url, key


def is_supabase_configured() -> bool:
    url, key = get_supabase_config()
    return bool(url.startswith("http") and len(key) > 20)


def _headers(key: str, prefer: str = "") -> dict[str, str]:
    h = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    if prefer:
        h["Prefer"] = prefer
    return h


def sb_select(table: str, params: dict[str, str] | None = None, timeout: float = 6.0) -> list[dict[str, Any]]:
    url, key = get_supabase_config()
    if not url or not key:
        return []
    try:
        resp = _SB_SESSION.get(
            f"{url}/rest/v1/{table}",
            headers=_headers(key),
            params=params or {},
            timeout=timeout,
        )
        if resp.status_code == 200:
            data = resp.json()
            return data if isinstance(data, list) else []
    except Exception:
        pass
    return []


def sb_insert(table: str, payload: dict[str, Any] | list[dict[str, Any]], timeout: float = 6.0) -> bool:
    url, key = get_supabase_config()
    if not url or not key:
        return False
    try:
        resp = _SB_SESSION.post(
            f"{url}/rest/v1/{table}",
            headers=_headers(key, prefer="return=minimal"),
            json=payload,
            timeout=timeout,
        )
        return resp.status_code in (200, 201, 204)
    except Exception:
        return False


def sb_update(table: str, values: dict[str, Any], filters: dict[str, str], timeout: float = 6.0) -> bool:
    url, key = get_supabase_config()
    if not url or not key:
        return False
    try:
        resp = _SB_SESSION.patch(
            f"{url}/rest/v1/{table}",
            headers=_headers(key, prefer="return=minimal"),
            params=filters,
            json=values,
            timeout=timeout,
        )
        return resp.status_code in (200, 204)
    except Exception:
        return False


def sb_delete(table: str, filters: dict[str, str], timeout: float = 6.0) -> bool:
    url, key = get_supabase_config()
    if not url or not key:
        return False
    try:
        resp = _SB_SESSION.delete(
            f"{url}/rest/v1/{table}",
            headers=_headers(key, prefer="return=minimal"),
            params=filters,
            timeout=timeout,
        )
        return resp.status_code in (200, 204)
    except Exception:
        return False


def test_supabase_connection() -> tuple[bool, str]:
    url, key = get_supabase_config()
    if not url or not key:
        return False, "Faltan SUPABASE_URL o SUPABASE_KEY en Secrets."
    try:
        resp = _SB_SESSION.get(
            f"{url}/rest/v1/atlas_memory",
            headers=_headers(key),
            params={"select": "id", "limit": "1"},
            timeout=5.0,
        )
        if resp.status_code == 200:
            return True, "Conexión real verificada con tabla atlas_memory."
        return False, f"Supabase respondió HTTP {resp.status_code}: {resp.text[:140]}"
    except Exception as exc:
        return False, f"Error de red con Supabase: {exc}"
