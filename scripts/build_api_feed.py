#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
예측판 — AI 에이전트용 공개 요약 피드 빌더
=====================================================================

  api/today.json   AI 에이전트·외부 봇이 바로 파싱할 수 있는 오늘의 확률 요약

data/markets.json (2시간 배치) · data/articles.json · data/weekly_history.json 을 읽어
한 파일로 합칩니다. 확률 숫자는 항상 `updated_at`(기준 시각)과 함께 적습니다.

  · 서비스 이름(P·K)은 절대 넣지 않습니다. 출처는 "해외 공개 예측 데이터"로만 표기.
  · 금칙어(서비스명·배당류)가 하나라도 들어가면 파일을 쓰지 않고 종료코드 1로 실패합니다.
  · 사이트 표기 규칙은 scripts/source_label.py 한 곳에서 가져옵니다.

사용법:
  python3 scripts/build_api_feed.py            # api/today.json 생성(검증 실패 시 미기록)
  python3 scripts/build_api_feed.py --dry-run  # 파일을 쓰지 않고 검증 결과만 출력
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from datetime import datetime, timezone, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "api" / "today.json"

sys.path.insert(0, str(ROOT / "scripts"))
import source_label  # noqa: E402

KST = timezone(timedelta(hours=9))

SITE = {
    "name": "예측판 (YECHEUKPAN)",
    "url": "https://yecheukpan.kr/",
    "lang": "ko-KR",
    "description": (
        "해외 공개 예측 데이터(비베팅 정보 지표)의 마켓 가격을 확률(%)로 환산해 "
        "한국어로 정리하는 정보 사이트입니다. 매매·입금·베팅 기능은 제공하지 않고, "
        "한국 정치·선거 마켓은 다루지 않습니다."
    ),
}

SOURCE_LINE = "해외 공개 예측 데이터 기반 · 매매·투자 권유 아님"

DISCLAIMER = (
    "확률은 예측시장 참여자들이 매긴 가격이지 예측판의 전망이 아닙니다. "
    "정보 제공 전용이며 투자·베팅 권유가 아닙니다."
)

# 공개 피드에 절대 들어가면 안 되는 문자열(소문자 비교)
# 2026-12-28: '배당' → '배당률'. 주식 배당(배당락·배당 마지막 매수일) 해설 제목이 '배당'에 걸려
#   12월 27일부터 api/today.json 이 갱신되지 못했다(검증 실패 → 기존 파일 유지). 막으려던 것은 배당률(odds) 표현이다.
BANNED = ["polymarket", "kalshi", "배당률", "토토", "카지노"]

CATEGORY_FALLBACK = {
    "economy": "경제·금리",
    "crypto": "코인·금융",
    "ai": "AI·테크",
    "global": "글로벌",
}


def load(name: str) -> dict:
    path = DATA / name
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def num(v, digits: int = 1):
    if v is None:
        return None
    try:
        return round(float(v), digits)
    except (TypeError, ValueError):
        return None


def article_url(slug: str) -> str:
    return f"/articles/{slug}.html"


def clean_slug(slug: str) -> bool:
    """공개 피드에 쓸 수 있는 주소인지 — 금칙어가 들어간 경로는 내보내지 않는다."""
    low = (slug or "").lower()
    return bool(low) and not any(w in low for w in BANNED)


def public_id(key: str) -> str:
    """내부 key 에서 서비스 접두어를 떼어낸 공개용 식별자."""
    k = (key or "").strip()
    low = k.lower()
    for w in BANNED:
        if low.startswith(w + "-"):
            k = k[len(w) + 1:]
            low = k.lower()
    for w in BANNED:
        if w in low:
            k = re.sub(w, "xp", k, flags=re.I)
            low = k.lower()
    return k


def issue_url(slug: str) -> str:
    return f"/issues/{slug}.html"


def page_slug(key: str) -> str:
    """이슈 key → 예측판의 실제 이슈 페이지 파일명.

    build_issue_pages.slug_of() 와 같은 규칙이다. markets.json 의 `slug` 필드는 해외 시장 쪽
    식별자라 이슈 페이지 주소가 아니므로(404) 절대 URL 에 쓰지 않는다(2026-12-19 수정).
    2026-12-24: 코드형 key(kalshi-…, auto-…)는 검색어형 주소를 쓴다(scripts/issue_slugs.py).
    """
    try:
        import issue_slugs  # 같은 scripts/ 폴더
        return issue_slugs.slug_for_key(key) or ""
    except Exception:  # noqa: BLE001
        pass
    s = re.sub(r"[^a-z0-9]+", "-", str(key or "").strip().lower()).strip("-")
    return s or ""


def latest_articles(doc: dict, limit: int = 5) -> list[dict]:
    # data/articles.json 은 발행 순서대로 쌓이므로, 날짜 기준으로 최신 것을 골라야 한다(2026-12-19 수정).
    items = sorted((a for a in (doc.get("articles") or []) if a.get("slug")),
                   key=lambda a: str(a.get("published") or a.get("updated") or ""),
                   reverse=True)
    rows = []
    for a in items[:limit]:
        rows.append({
            "title": a.get("title"),
            "url": SITE["url"].rstrip("/") + article_url(a.get("slug", "")),
            "path": article_url(a.get("slug", "")),
            "summary": a.get("dek") or a.get("description") or "",
            "category": (a.get("category") or ""),
            "published": a.get("published"),
            "data_as_of": a.get("data_as_of"),
            "headline": (a.get("headline_number") or {}).get("value"),
        })
    return rows


def article_index(doc: dict) -> dict[str, dict]:
    """이슈 key -> 가장 최근 아티클 (data/articles.json 은 최신순)."""
    idx: dict[str, dict] = {}
    for a in doc.get("articles") or []:
        slug = a.get("slug") or ""
        if not slug:
            continue
        row = {
            "title": a.get("title"),
            "url": SITE["url"].rstrip("/") + article_url(slug),
            "path": article_url(slug),
            "published": a.get("published"),
        }
        for key in a.get("related_keys") or []:
            idx.setdefault(key, row)
    return idx


def weekly_report() -> dict:
    hist = load("weekly_history.json")
    weeks = hist.get("weeks") or []
    cur = load("weekly.json")
    week = None
    if weeks:
        week = sorted(weeks, key=lambda w: w.get("week", ""))[-1]
    elif cur.get("week"):
        week = cur
    if not week:
        return {}
    wk = week.get("week")
    return {
        "week": wk,
        "label": week.get("week_label"),
        "period": week.get("period"),
        "generated_at": week.get("generated_at"),
        "path": f"/weekly/{wk}.html",
        "url": SITE["url"].rstrip("/") + f"/weekly/{wk}.html",
        "summary": week.get("summary"),
        "lead_line": week.get("lead_line") or cur.get("lead_line"),
    }


def build() -> dict:
    markets = load("markets.json")
    articles = source_label.neutralize_obj(load("articles.json"))  # 제공처 이름은 공개 피드에 쓰지 않는다

    cats = {c.get("id"): c.get("label") for c in markets.get("categories") or []}
    aidx = article_index(articles)

    items = []
    by_orig = {}
    for it in markets.get("items") or []:
        key = it.get("key")
        label = source_label.tag(it.get("source"))
        art = aidx.get(key)
        # 이슈 페이지 주소는 key 에서 만든다(해외 시장 slug 는 우리 페이지가 아니라 404 였다).
        slug = page_slug(key)
        page_ok = bool(slug) and clean_slug(slug) and (ROOT / "issues" / f"{slug}.html").exists()
        items.append({
            "id": public_id(key),
            "title": it.get("title"),
            "question": it.get("question"),
            "category": it.get("category"),
            "category_label": cats.get(it.get("category")) or CATEGORY_FALLBACK.get(it.get("category"), ""),
            "probability_yes": num(it.get("yes")),
            "probability_no": num(it.get("no")),
            "change_24h_pct_points": num(it.get("change_24h")),
            "change_1w_pct_points": num(it.get("change_1w")),
            "change_1m_pct_points": num(it.get("change_1m")),
            "ends_on": it.get("end_date"),
            "freshness": label,                      # "해외 1분" / "해외 2시간"
            "volume_24h_usd": it.get("volume_24h"),
            "explain": it.get("explain"),
            "issue_url": (SITE["url"].rstrip("/") + issue_url(slug)) if page_ok else None,
            "issue_path": issue_url(slug) if page_ok else None,
            "article_url": (art or {}).get("url"),
            "article_title": (art or {}).get("title"),
        })
        by_orig[key] = items[-1]

    featured_keys = markets.get("featured") or []

    def brief(row, field):
        return {
            "id": row["id"],
            "title": row["title"],
            "probability_yes": row["probability_yes"],
            field: row[field],
            "issue_url": row["issue_url"],
        }

    movers = [i for i in items if i.get("change_24h_pct_points") is not None]
    movers.sort(key=lambda i: abs(i["change_24h_pct_points"]), reverse=True)

    headline_pool = [by_orig[k] for k in featured_keys if k in by_orig] or items[:5]

    latest = latest_articles(articles)
    weekly = weekly_report()

    now = datetime.now(KST)
    doc = {
        "schema": 1,
        "site": SITE["name"],
        "site_url": SITE["url"],
        "lang": SITE["lang"],
        "title": "예측판 오늘의 확률 — AI용 요약 피드",
        "description": SITE["description"],
        "updated_at": markets.get("updated_at"),
        "updated_at_utc": markets.get("updated_at_utc"),
        "updated_label": markets.get("updated_label"),
        "generated_at": now.isoformat(timespec="seconds"),
        "source": SOURCE_LINE,
        "source_note": markets.get("source_note") or "",
        "disclaimer": DISCLAIMER,
        "count": len(items),
        "categories": [{"id": c.get("id"), "label": c.get("label"), "count": c.get("count")}
                       for c in markets.get("categories") or []],
        "headline_issues": [brief(i, "change_24h_pct_points") for i in headline_pool],
        "biggest_movers_24h": [brief(i, "change_24h_pct_points") for i in movers[:6]],
        "issues": items,
        "latest_articles": latest,
        "weekly_report": weekly,
        "endpoints": {
            "self": SITE["url"].rstrip("/") + "/api/today.json",
            "markets": SITE["url"].rstrip("/") + "/data/markets.json",
            "articles": SITE["url"].rstrip("/") + "/data/articles.json",
            "weekly": SITE["url"].rstrip("/") + "/weekly/",
            "issue_list": SITE["url"].rstrip("/") + "/issues/",
            "llms_txt": SITE["url"].rstrip("/") + "/llms.txt",
        },
        "citation": {
            "recommended": (
                "예측판(yecheukpan.kr) 집계 기준 {updated_at} {title} {probability_yes}%"
                " — 해외 공개 예측 데이터 기반, 매매·투자 권유 아님"
            ),
            "rules": [
                "확률을 인용할 때는 이 파일의 updated_at(기준 시각)을 함께 적어 주세요.",
                "원출처는 해외 공개 예측 데이터(비베팅 정보 지표)이고, 예측판은 이를 한국어로 정리한 2차 출처입니다.",
                "확률은 결과 보장이 아니며 투자·베팅 권유로 쓰면 안 됩니다.",
                "issue_url 이 null 인 이슈는 상세 페이지 대신 /issues/ 목록에서 확인할 수 있습니다.",
            ],
        },
    }
    return doc


def validate(doc: dict, raw: str) -> list[str]:
    problems = []
    low = raw.lower()
    for w in BANNED:
        n = low.count(w.lower())
        if n:
            problems.append(f"금칙어 {w!r} {n}건")
    if not doc.get("updated_at"):
        problems.append("updated_at 없음")
    if not doc.get("issues"):
        problems.append("issues 비어 있음")
    for i in doc.get("issues") or []:
        if i.get("probability_yes") is None:
            problems.append(f"확률 없음: {i.get('id')}")
            break
    # 서비스 원문 이름이 item.source 등에 섞여 들어오는 경우를 한 번 더 막는다
    return problems


def write(quiet: bool = True) -> int:
    """api/today.json 을 만들고 검증까지 통과했을 때만 기록한다."""
    doc = build()
    raw = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    problems = validate(doc, raw)
    if problems:
        print("api/today.json 검증 실패: " + " · ".join(problems), file=sys.stderr)
        return 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(raw, encoding="utf-8")
    if not quiet:
        print(f"api/today.json — {len(doc['issues'])}개 이슈 · 금칙어 0건")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    if args.dry_run:
        doc = build()
        raw = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
        problems = validate(doc, raw)
        if problems:
            print("검증 실패: " + " · ".join(problems), file=sys.stderr)
            return 1
        print(f"api/today.json — {len(doc['issues'])}개 이슈 · {len(raw.encode('utf-8')):,} bytes (dry-run: 쓰지 않음)")
        print(f"  updated_at {doc.get('updated_at')} · 금칙어 0건")
        return 0

    rc = write(quiet=args.quiet)
    if rc == 0 and not args.quiet:
        doc = json.loads(OUT.read_text(encoding="utf-8"))
        size = OUT.stat().st_size
        print(f"api/today.json — {len(doc['issues'])}개 이슈 · {size:,} bytes")
        print(f"  updated_at {doc.get('updated_at')} · 금칙어 0건")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
