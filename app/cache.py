# app/cache.py

from functools import lru_cache
from typing import List

from .supabase import sb_select


@lru_cache(maxsize=64)
def fetch_groups() -> List[dict]:
    return sb_select("faq_groups", {
        "select": 'id,name,slug,description,"order"',
        "order": "order.desc.nullslast"
    })


@lru_cache(maxsize=256)
def fetch_faqs_by_group(group_id: int) -> List[dict]:
    return sb_select("faqs", {
        "select": "id,question,answer,group_id",
        "group_id": f"eq.{group_id}",
        "is_active": "eq.true",
        "order": "created_at.asc"
    })


def clear_caches():
    fetch_groups.cache_clear()
    fetch_faqs_by_group.cache_clear()
