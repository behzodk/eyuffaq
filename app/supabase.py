# app/supabase.py

import json
from typing import List, Dict, Any
import requests
from .config import SUPABASE_URL, HEADERS_READ, HEADERS_WRITE, SUPABASE_SERVICE_ROLE


def _url(path: str) -> str:
    return f"{SUPABASE_URL}/rest/v1/{path}"


def sb_select(path: str, params: Dict[str, Any]) -> List[dict]:
    r = requests.get(_url(path), headers=HEADERS_READ, params=params, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Supabase SELECT {path} → {r.status_code}: {r.text}")
    return r.json()


def sb_select_sr(path: str, params: Dict[str, Any]) -> List[dict]:
    r = requests.get(_url(path), headers=HEADERS_WRITE, params=params, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Supabase SELECT(SR) {path} → {r.status_code}: {r.text}")
    return r.json()


def sb_insert(table: str, payload: Dict[str, Any]) -> List[dict]:
    if not SUPABASE_SERVICE_ROLE:
        raise RuntimeError("Missing SUPABASE_SERVICE_ROLE for writes")
    r = requests.post(_url(table), headers=HEADERS_WRITE, data=json.dumps(payload), timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Supabase INSERT {table} → {r.status_code}: {r.text}")
    return r.json()


def sb_update(table: str, match: Dict[str, Any], payload: Dict[str, Any]) -> List[dict]:
    if not SUPABASE_SERVICE_ROLE:
        raise RuntimeError("Missing SUPABASE_SERVICE_ROLE for writes")
    params = {k: f"eq.{v}" for k, v in match.items()}
    r = requests.patch(_url(table), headers=HEADERS_WRITE, params=params, data=json.dumps(payload), timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"Supabase UPDATE {table} → {r.status_code}: {r.text}")
    return r.json()