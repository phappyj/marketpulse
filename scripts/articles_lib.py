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
from datetime import date, timedelta
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import source_label as SL  # noqa: E402  (제공처 이름 표기 규칙)

ROOT = pathlib.Path(__file__).resolve().parents[1]
ARTICLES_PATH = ROOT / "data" / "articles.json"
ARTICLES_DIR = ROOT / "articles"
SITE = "https://yecheukpan.kr"

CAT_LABEL = {"economy": "경제·금리", "crypto": "코인·금융", "ai": "AI·테크", "global": "글로벌"}
CAT_ICON = {"economy": "📉", "crypto": "🪙", "ai": "🤖", "global": "🌍"}


def load() -> dict:
    """articles.json 전체를 읽는다. 파일이 없으면 빈 목록."""
    try:
        doc = json.loads(ARTICLES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"articles": []}
    # 공개 화면에는 제공처 이름을 쓰지 않는다(scripts/source_label.py) — 원본 JSON 은 그대로 두고
    # 읽는 단계에서 정리해, 손으로 쓴 글에 이름이 섞여도 생성 페이지·RSS 에는 나오지 않게 한다.
    return SL.neutralize_obj(doc)


def articles() -> list:
    """발행된 아티클 목록(최신 우선). slug 가 없는 항목은 버린다."""
    doc = load()
    items = [a for a in (doc.get("articles") or []) if str(a.get("slug") or "").strip()]
    items.sort(key=lambda a: (str(a.get("published") or ""), str(a.get("slug"))), reverse=True)
    return items


def slug_of(key: str) -> str:
    """이슈 key → 파일명. build_issue_pages.slug_of() 와 같은 주소(scripts/issue_slugs.py)."""
    try:
        import issue_slugs  # 같은 scripts/ 폴더
        return issue_slugs.slug_for_key(key) or "issue-0"
    except Exception:  # noqa: BLE001
        s = re.sub(r"[^a-z0-9]+", "-", str(key or "").strip().lower()).strip("-")
        return s or "issue-0"


# ---------------------------------------------------------------------------
# 하루 시황 기록(일일 시황) 규칙 — 2026-12-19 AdSense '가치가 별로 없는 콘텐츠' 대응
# ---------------------------------------------------------------------------
# 비트코인·코스피처럼 매일 같은 골격으로 쓰는 하루짜리 시황 글은 서로 비슷해 보이기 쉽다.
# 그래서 이런 글은
#   1) 개별 페이지를 noindex,follow 로 두고 sitemap 에서 뺀다(주소·내용은 그대로 남긴다),
#   2) 주(월~일) 단위 "시황 기록 묶음" 페이지(/articles/week-YYYY-wNN.html)에 날짜별 핵심 숫자·요약을
#      모아 그 묶음 페이지를 색인한다.
# 판정 순서
#   - articles.json 항목에 "daily": true/false 가 있으면 그 값을 그대로 쓴다(운영자가 직접 지정).
#   - format 이 guide 면 하루 기록이 아니다. format 이 flash(속보형)면 하루 기록이다.
#   - slug 가 시장 이름으로 시작하고(bitcoin-, kospi-, nasdaq- …) 가격 숫자나 날짜(12월 18일 등)를
#     담고 있으면 하루 기록이다. 예: bitcoin-44472-december-18-2026-…, kospi-5150-december-18-2026-…
#   - 금리 확률 일일 점검(fed-…-hike-odds-…-december-14-2026)처럼 날짜가 박힌 확률 점검 글도 하루 기록이다.
# 새 일일 시황 글을 articles.json 에 추가하면 build_articles.py 가 위 규칙을 자동으로 적용한다.
MONTHS = ("january|february|march|april|may|june|july|august|september|october|november|december")
DAY_DATE_RE = re.compile(rf"-(?:{MONTHS})-\d{{1,2}}-20\d\d(?:-|$)")
MARKET_PREFIX_RE = re.compile(r"^(?:bitcoin|btc|ethereum|eth|kospi|kosdaq|nasdaq|phlx|sp500|dow|nikkei)-")
ODDS_CHECK_RE = re.compile(r"^(?:fed|fomc)-.*-odds-")
PRICE_TOKEN_RE = re.compile(r"(?:^|-)(\d{3,6})(?=-|$)")

DIGEST_MIN = 3          # 하루 기록이 이보다 적은 주의 묶음 페이지는 noindex,follow (sitemap 제외)


def _has_price_token(slug: str) -> bool:
    for m in PRICE_TOKEN_RE.finditer(slug):
        n = m.group(1)
        if not (len(n) == 4 and n.startswith("20")):   # 2026 같은 연도는 가격 숫자가 아니다
            return True
    return False


def is_daily(a: dict) -> bool:
    """하루 시황 기록인지(위 규칙)."""
    flag = a.get("daily")
    if isinstance(flag, bool):
        return flag
    fmt = a.get("format")
    if fmt == "guide":
        return False
    if fmt == "flash":
        return True
    slug = str(a.get("slug") or "")
    if MARKET_PREFIX_RE.match(slug) and (DAY_DATE_RE.search(slug) or _has_price_token(slug)):
        return True
    if ODDS_CHECK_RE.match(slug) and DAY_DATE_RE.search(slug):
        return True
    return False


# ---------------------------------------------------------------------------
# 지난 날짜형 시황 글 색인 규칙 — 2026-12-24 AdSense 재심사 전 색인 정리
# ---------------------------------------------------------------------------
# 날짜가 박힌 뉴스·시황 해설은 그 일이 지나면 검색에서 찾을 이유가 줄고, 쌓이면 사이트 전체가
# '지난 시황 모음'처럼 보인다. 그래서 하루 기록(is_daily)이 아닌 글도 아래 기간이 지나면
#   1) 개별 페이지를 noindex,follow 로 바꾸고 sitemap 에서 뺀다(주소·내용·링크는 그대로 남긴다),
#   2) 오래 두고 읽을 해설(가이드)만 계속 색인한다.
# 판정 순서
#   - "evergreen": true/false 가 있으면 그 값(운영자 지정). format 이 guide 면 상시 색인.
#   - "index_until": "YYYY-MM-DD" 가 있으면 그날까지 색인(운영자 지정).
#   - 아니면 '사건 날짜' + NEWS_FRESH_DAYS 일까지 색인한다. 사건 날짜는 다음 중 가장 늦은 날:
#       발행일 · "event_date" · slug 의 날짜(december-21-2026) · year-end-2026(→ 12월 31일)
#       · week-ahead-…(→ 그 주 일요일)
# 2시간 갱신(fetch_markets.py → build_articles.sync_robots)이 날짜가 지난 글의 robots 를 바꾸므로
# 새로 올리는 시황 글도 따로 손대지 않아도 같은 규칙을 따른다.
NEWS_FRESH_DAYS = 3     # 사건 날짜 뒤 이만큼(일) 색인을 유지
DIGEST_FRESH_DAYS = 7   # 주간 시황 기록 묶음은 그 주가 끝난 뒤 이만큼(일)까지만 색인
FULL_DATE_RE = re.compile(rf"(?:^|-)({MONTHS})-(\d{{1,2}})-(20\d\d)(?=-|$)")
YEAR_END_RE = re.compile(r"(?:^|-)year-end-(20\d\d)(?=-|$)")
_MONTH_NO = {m: i + 1 for i, m in enumerate(MONTHS.split("|"))}


def _kst_today() -> date:
    from datetime import datetime, timezone
    return datetime.now(timezone(timedelta(hours=9))).date()


def _iso(v) -> date | None:
    try:
        return date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return None


def is_evergreen(a: dict) -> bool:
    flag = a.get("evergreen")
    if isinstance(flag, bool):
        return flag
    return a.get("format") == "guide"


def event_day(a: dict) -> date | None:
    """글이 다루는 일의 날짜(가장 늦은 후보). 못 정하면 발행일."""
    slug = str(a.get("slug") or "")
    cands = [d for d in (_iso(a.get("published")), _iso(a.get("event_date"))) if d]
    for m in FULL_DATE_RE.finditer(slug):
        try:
            d = date(int(m.group(3)), _MONTH_NO[m.group(1)], int(m.group(2)))
        except ValueError:
            continue
        if slug.startswith("week-ahead-"):
            d = d + timedelta(days=6 - d.weekday())     # 그 주 일요일까지
        cands.append(d)
    for m in YEAR_END_RE.finditer(slug):
        cands.append(date(int(m.group(1)), 12, 31))
    return max(cands) if cands else None


def index_until(a: dict) -> date | None:
    """색인을 유지하는 마지막 날(KST). None = 기한 없음(상시 색인)."""
    if is_evergreen(a):
        return None
    d = _iso(a.get("index_until"))
    if d:
        return d
    ev = event_day(a)
    return ev + timedelta(days=NEWS_FRESH_DAYS) if ev else None


# 2026-12-28 AdSense '가치가 별로 없는 콘텐츠' 2차 대응: 날짜가 박힌 자동 시황 글은 기간과 상관없이
# 색인하지 않는다(noindex,follow · sitemap·홈·목록에서 제외). 색인·목록에는 심층 가이드만 남긴다.
# 새 글도 build_articles.py 가 같은 규칙으로 robots 를 쓰고, 2시간 갱신(sync_robots)이 이미 쓰인 페이지를 맞춘다.
# (index_until · event_day 는 운영 참고용으로 남겨 두되 색인 판정에는 쓰지 않는다.)
GUIDES_ONLY = True


def is_indexable(a: dict, today: date | None = None) -> bool:
    """개별 아티클 페이지를 색인할지(robots index + sitemap) — 심층 가이드만."""
    if is_daily(a):
        return False
    if is_evergreen(a):
        return True
    if GUIDES_ONLY:
        return False
    until = index_until(a)
    if until is None:
        return False   # 날짜를 못 읽는 뉴스형 글은 보수적으로 색인하지 않는다
    return (today or _kst_today()) <= until


def guides(items: list | None = None) -> list:
    """색인·목록에 남는 심층 가이드(최신 우선)."""
    items = articles() if items is None else items
    return [a for a in items if is_indexable(a)]


SERIES = [
    # (id, 이름, slug 접두어)
    ("coin", "비트코인·코인", ("bitcoin-", "btc-", "ethereum-", "eth-")),
    ("stocks", "코스피·증시", ("kospi-", "kosdaq-", "nasdaq-", "phlx-", "sp500-", "dow-", "nikkei-")),
    ("rates", "미국 금리 확률", ("fed-", "fomc-")),
]


def series_of(a: dict) -> tuple[str, str]:
    slug = str(a.get("slug") or "")
    for sid, name, prefixes in SERIES:
        if slug.startswith(prefixes):
            return sid, name
    return "etc", "기타 시황"


def _day(a: dict) -> date | None:
    try:
        return date.fromisoformat(str(a.get("published") or "")[:10])
    except ValueError:
        return None


def week_id(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-w{w:02d}"


def daily_weeks(items: list | None = None) -> list:
    """하루 기록을 주(월~일) 단위로 묶는다. 최신 주가 먼저.

    [{"id": "2026-w51", "start": date, "end": date, "items": [아티클…(날짜 오름차순)],
      "indexable": bool}]
    """
    items = articles() if items is None else items
    weeks: dict[str, dict] = {}
    for a in items:
        if not is_daily(a):
            continue
        d = _day(a)
        if d is None:
            continue
        wid = week_id(d)
        start = d - timedelta(days=d.weekday())
        w = weeks.setdefault(wid, {"id": wid, "start": start, "end": start + timedelta(days=6),
                                   "items": []})
        w["items"].append(a)
    out = sorted(weeks.values(), key=lambda w: w["id"], reverse=True)
    for w in out:
        w["items"].sort(key=lambda a: (str(a.get("published") or ""), str(a.get("data_as_of") or ""),
                                       str(a.get("slug"))))
        # 하루 기록이 충분하고, 그 주가 끝난 지 DIGEST_FRESH_DAYS 일이 안 지난 묶음만 색인(2026-12-24)
        # 2026-12-28: 하루 기록을 모은 주간 묶음도 날짜형 자동 글이라 색인하지 않는다(GUIDES_ONLY).
        w["indexable"] = (not GUIDES_ONLY and len(w["items"]) >= DIGEST_MIN
                          and _kst_today() <= w["end"] + timedelta(days=DIGEST_FRESH_DAYS))
    return out


def digest_slug(wid: str) -> str:
    return f"week-{wid}"


def digest_of(a: dict) -> str | None:
    """하루 기록이 속한 주간 묶음 페이지 slug(하루 기록이 아니면 None)."""
    if not is_daily(a):
        return None
    d = _day(a)
    return digest_slug(week_id(d)) if d else None


def sitemap_entries() -> list:
    """[(loc, changefreq, priority, lastmod)] — /articles/, 색인 아티클, 주간 시황 묶음.

    하루 시황 기록(is_daily)은 noindex,follow 라 넣지 않고, 대신 주간 묶음 페이지를 넣는다.
    지난 날짜형 시황 글(is_indexable 거짓)도 넣지 않는다.
    """
    items = articles()
    if not items:
        return []
    last = max(str(a.get("updated") or a.get("published") or "") for a in items)[:10]
    out = [(SITE + "/articles/", "weekly", "0.7", last)]
    today = _kst_today()
    for a in items:
        if not is_indexable(a, today):
            continue   # 하루 기록·지난 날짜형 시황 글(noindex,follow)은 넣지 않는다
        mod = str(a.get("updated") or a.get("published") or "")[:10]
        out.append((f"{SITE}/articles/{a['slug']}.html", "monthly", "0.7", mod))
    for w in daily_weeks(items):
        if not w["indexable"]:
            continue
        mod = max(str(a.get("updated") or a.get("published") or "") for a in w["items"])[:10]
        out.append((f"{SITE}/articles/{digest_slug(w['id'])}.html", "weekly", "0.6", mod))
    return out
