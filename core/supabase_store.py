"""Conector ligero de Supabase (PostgREST) para persistencia permanente en la nube de ATLAS.
Usa `requests` directamente para evitar conflictos de dependencias en Streamlit Cloud.
Si SUPABASE_URL y SUPABASE_KEY no están configurados, retorna vacío de forma segura para usar respaldo local.
"""

from __future__ import annotations

import os
from typing import Any

import requests


def get_supabase_config() -> tuple[str, str]:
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


def sb_select(table: str, params: dict[str, str] | None = None, timeout: int = 6) -> list[dict[str, Any]]:
    url, key = get_supabase_config()
    if not url or not key:
        return []
    try:
        resp = requests.get(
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


def sb_insert(table: str, payload: dict[str, Any] | list[dict[str, Any]], timeout: int = 6) -> bool:
    url, key = get_supabase_config()
    if not url or not key:
        return False
    try:
        resp = requests.post(
            f"{url}/rest/v1/{table}",
            headers=_headers(key, prefer="return=minimal"),
            json=payload,
            timeout=timeout,
        )
        return resp.status_code in (200, 201, 204)
    except Exception:
        return False


def sb_update(table: str, values: dict[str, Any], filters: dict[str, str], timeout: int = 6) -> bool:
    url, key = get_supabase_config()
    if not url or not key:
        return False
    try:
        resp = requests.patch(
            f"{url}/rest/v1/{table}",
            headers=_headers(key, prefer="return=minimal"),
            params=filters,
            json=values,
            timeout=timeout,
        )
        return resp.status_code in (200, 204)
    except Exception:
        return False


def sb_delete(table: str, filters: dict[str, str], timeout: int = 6) -> bool:
    url, key = get_supabase_config()
    if not url or not key:
        return False
    try:
        resp = requests.delete(
            f"{url}/rest/v1/{table}",
            headers=_headers(key, prefer="return=minimal"),
            params=filters,
            timeout=timeout,
        )
        return resp.status_code in (200, 204)
    except Exception:
        return False
