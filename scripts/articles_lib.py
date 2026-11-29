#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
예측판(YECHEUKPAN) — 검색 아티클(/articles/) 공용 데이터 로더
=====================================================================

`data/articles.json` 을 읽어 아티클 목록을 돌려주고, sitemap.xml 에 넣을
아티클 URL 목록을 만든다. `build_articles.py`(아티클 페이지 생성)와
`build_issue_pages.py`(sitemap.xml 생성)가 함께 쓴다.

- build_issue_pages.py 가 sitemap.xml 을 통째로 다시 쓰기 때문에, 아티클 URL 은
  여기서 만들어 넘겨야 데이터 갱신 때마다 사라지지 않는다.
- 표준 라이브러리만 사용한다(GitHub Actions에서 추가 설치 없이 실행).
"""

from __future__ import annotations

import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
ARTICLES_PATH = ROOT / "data" / "articles.json"
ARTICLES_DIR = ROOT / "articles"
SITE = "https://yecheukpan.kr"

CAT_LABEL = {"economy": "경제·금리", "crypto": "코인·금융", "ai": "AI·테크", "global": "글로벌"}
CAT_ICON = {"economy": "📉", "crypto": "🪙", "ai": "🤖", "global": "🌍"}


def load() -> dict:
    """articles.json 전체를 읽는다. 파일이 없으면 빈 목록."""
    try:
        return json.loads(ARTICLES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"articles": []}


def articles() -> list:
    """발행된 아티클 목록(최신 우선). slug 가 없는 항목은 버린다."""
    doc = load()
    items = [a for a in (doc.get("articles") or []) if str(a.get("slug") or "").strip()]
    items.sort(key=lambda a: (str(a.get("published") or ""), str(a.get("slug"))), reverse=True)
    return items


def slug_of(key: str) -> str:
    """이슈 key → 파일명. build_issue_pages.slug_of() 와 같은 규칙."""
    s = re.sub(r"[^a-z0-9]+", "-", str(key or "").strip().lower()).strip("-")
    return s or "issue-0"


def sitemap_entries() -> list:
    """[(loc, changefreq, priority, lastmod)] — /articles/ 와 각 아티클."""
    items = articles()
    if not items:
        return []
    last = max(str(a.get("updated") or a.get("published") or "") for a in items)[:10]
    out = [(SITE + "/articles/", "weekly", "0.7", last)]
    for a in items:
        mod = str(a.get("updated") or a.get("published") or "")[:10]
        out.append((f"{SITE}/articles/{a['slug']}.html", "monthly", "0.7", mod))
    return out
