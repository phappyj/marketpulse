#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
예측판 — 「한국 투표 vs 시장 확률」 주간 리포트 빌더
=====================================================================

  data/weekly.json          이번 주 리포트 데이터(계산 결과)
  data/weekly_history.json  주차별 기록(브라이어 점수 누적용, 기존 outcome 보존)
  weekly/{연도}-w{주차}.html  주차별 리포트 페이지
  weekly/index.html         주간 리포트 목록
  index.html                상단 '이번 주 리포트' 배너(마커 사이만 교체)
  sitemap.xml · rss.xml     주간 리포트 URL 포함(다른 빌더가 읽어 간다)

계산 규칙(고정)
  p_KR  = round(votes_yes / votes_total * 100)
  delta = p_KR - market_prob
  E     = round(100 / sqrt(votes_total))       # 표본오차(±%p)
  votes_total >= 30 이고 |delta| >  E  → '엇갈림'
  votes_total >= 30 이고 |delta| <= E  → '비슷'
  votes_total <  30                    → '표본 부족' (해석 대신 투표 참여 유도)

브라이어 점수는 해결(outcome 0/1)된 질문이 있을 때만 계산한다.
`data/weekly_history.json` 의 questions[].outcome 에 0 또는 1을 적으면 다음 실행부터
시장 확률·한국 투표 두 예측의 점수가 누적된다.

사용법:  python3 scripts/build_weekly.py [--dry-run] [--no-banner]
"""

from __future__ import annotations

import argparse
import html
import json
import math
import pathlib
import re
import sys
from datetime import date, datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import source_label as SL  # noqa: E402

SITE = "https://yecheukpan.kr"
KST = timezone(timedelta(hours=9))
WEEKLY_DIR = ROOT / "weekly"
DATA = ROOT / "data" / "weekly.json"
HISTORY = ROOT / "data" / "weekly_history.json"
CONFIG = ROOT / "assets" / "config.js"
MARKETS = ROOT / "data" / "markets.json"
INDEX = ROOT / "index.html"

MIN_VOTES = 30
E = html.escape
ISSUES_DIR = ROOT / "issues"


def slug_of_key(key: str) -> str:
    """이슈 key → 파일명. build_issue_pages.slug_of() 와 같은 규칙(‘.’ → ‘-’)."""
    s = re.sub(r"[^a-z0-9]+", "-", str(key or "").strip().lower()).strip("-")
    return s or "issue-0"


def page_of_key(key: str) -> str:
    """이슈 key → 지금 이슈 페이지 주소(코드형 key 는 검색어형 주소, scripts/issue_slugs.py)."""
    try:
        import issue_slugs  # 같은 scripts/ 폴더
        return issue_slugs.slug_for_key(key) or slug_of_key(key)
    except Exception:  # noqa: BLE001
        return slug_of_key(key)


def _is_stub_file(path: pathlib.Path) -> bool:
    try:
        return 'name="yp-redirect-target"' in path.read_text(encoding="utf-8", errors="replace")[:4000]
    except OSError:
        return False


def resolve_issue_href(url: str) -> str | None:
    """'/issues/<slug>.html' → 실제로 열리는 주소. 페이지가 없으면 None(링크 대신 글자로).

    - 슬러그의 ‘.’와 ‘-’를 같은 것으로 정규화한다(keys 의 $40,000.00 같은 마침표).
    - 구 주소 안내(stub) 페이지면 넘기는 새 주소를 따라간다. 대상이 없으면 /issues/ 로.
    """
    if not url.startswith("/issues/"):
        return None
    raw = url[len("/issues/"):].split("#")[0].split("?")[0]
    if not raw.endswith(".html"):
        return None
    slug = slug_of_key(raw[:-5])
    p = ISSUES_DIR / f"{slug}.html"
    if not p.exists():
        return None
    if _is_stub_file(p):
        try:
            doc = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return "/issues/"
        m = re.search(r'<meta name="yp-redirect-target" content="([^"]*)"', doc)
        tgt = m.group(1) if m else ""
        if tgt and (ISSUES_DIR / tgt).exists() and not _is_stub_file(ISSUES_DIR / tgt):
            return f"/issues/{tgt}"
        return "/issues/"
    return f"/issues/{slug}.html"


def issue_anchor(url: str, label: str) -> str:
    """내부 이슈 링크 — 갈 곳이 없으면 404 대신 글자만 남긴다."""
    href = resolve_issue_href(url)
    if href:
        return f'<a href="{E(href)}">{E(label)}</a>'
    return f'<span class="wk-nolink" title="목록에서 내려간 질문입니다">{E(label)}</span>'


ISSUE_LINK_RE = re.compile(r'<a href="(/issues/[^"#?]+\.html)">([^<]*)</a>')


def repair_weekly_html(doc: str) -> tuple[str, int, int]:
    """주간 리포트 안의 이슈 링크를 지금 존재하는 페이지 주소로 고친다.

    반환: (고친 문서, 주소를 바꿔 살린 링크 수, 내려간 이슈라 글자로 바꾼 링크 수)
    """
    fixed = unlinked = 0

    def sub(m: re.Match) -> str:
        nonlocal fixed, unlinked
        href, label = m.group(1), m.group(2)
        target = resolve_issue_href(href)
        if target:
            if target != href:
                fixed += 1
            return f'<a href="{E(target)}">{label}</a>'
        unlinked += 1
        return f'<span class="wk-nolink" title="목록에서 내려간 질문입니다">{label}</span>'

    return ISSUE_LINK_RE.sub(sub, doc), fixed, unlinked


def repair_archive(verbose: bool = True) -> tuple[int, int, int]:
    """weekly/20*.html 기존 호를 다시 쓰지 않고도 깨진 이슈 링크만 제자리에서 고친다."""
    pages = fixed = unlinked = 0
    for p in sorted(WEEKLY_DIR.glob("20*.html")):
        try:
            doc = p.read_text(encoding="utf-8")
        except OSError:
            continue
        new, f1, u1 = repair_weekly_html(doc)
        # 2026-12-27: 구독 칸이 생기기 전에 만든 호에도 같은 칸을 한 번만 넣는다.
        new, _added = subscribe_box.inject(new, "weekly")
        if new != doc:
            p.write_text(new, encoding="utf-8")
            pages += 1
        fixed += f1
        unlinked += u1
    if verbose and (fixed or unlinked or pages):
        print(f"  · 주간 리포트 기존 호 링크 정리: 페이지 {pages}개 · 주소 정규화 {fixed}건 · 내려간 이슈 링크 제거 {unlinked}건")
    apply_index_policy(verbose)
    return pages, fixed, unlinked


# ---------------------------------------------------------------------------
# 색인 정책(2026-12-21) — 제목이 약속한 비교가 실제로 있을 때만 색인한다.
#   '한국 투표 vs 시장 확률'은 30표 이상 모인 질문(판정)이 1개 이상일 때만 성립한다.
#   판정이 0개인 호는 '시장 확률 1주 변동' 제목으로 바꾸고 noindex,follow 로 둔다
#   (sitemap 에서도 빠진다 — scripts/build_issue_pages.py). 판정이 생기면 그 호부터 다시 색인된다.
# ---------------------------------------------------------------------------
ROBOTS_INDEX = "index,follow"
ROBOTS_NOINDEX = "noindex,follow"
H1_COMPARE = "한국 투표 vs 시장 확률"
H1_MOVES = "이번 주 시장 확률 변동"


def week_indexable(summary: dict | None) -> bool:
    return bool((summary or {}).get("judged"))


def any_week_indexable(weeks: list[dict]) -> bool:
    return any(week_indexable(w.get("summary")) for w in weeks or [])


def week_headline(w: dict) -> str:
    label = w.get("week_label") or w.get("week") or ""
    if week_indexable(w.get("summary")):
        return f"{H1_COMPARE} — {label}"
    return f"시장 확률 1주 변동 — {label}"


def week_meta(w: dict) -> tuple[str, str, str, str]:
    """(title, description, h1, robots) — 새 호 렌더링과 기존 호 정리에 같이 쓴다."""
    s = w.get("summary") or {}
    label = w.get("week_label") or w.get("week") or ""
    per = w.get("period") or {}
    start, end = per.get("start", ""), per.get("end", "")
    if week_indexable(s):
        title = f"{label} 한국 투표 vs 시장 확률 — 예측판 주간 리포트"
        desc = (f"{start}~{end} 예측판 방문자 투표 {s.get('votes_total', 0)}표와 "
                f"해외 공개 예측 데이터 {s.get('questions', 0)}개 질문을 같은 기준으로 비교했습니다."
                + (f" {tally_txt(s)}." if tally_txt(s) else ""))
        return title, desc, H1_COMPARE, ROBOTS_INDEX
    title = f"{label} 시장 확률 1주 변동 리포트 — 예측판 주간 리포트"
    desc = (f"{start}~{end} 해외 공개 예측 데이터 {s.get('questions', 0)}개 질문의 1주 확률 변동을 정리했습니다. "
            f"예측판 방문자 투표는 아직 {MIN_VOTES}표가 모인 질문이 없어 시장 확률과 비교하지 않았습니다.")
    return title, desc, H1_MOVES, ROBOTS_NOINDEX


def archive_meta(weeks: list[dict]) -> tuple[str, str, str]:
    title = "주간 리포트 — 시장 확률 변동과 한국 투표 비교 | 예측판"
    desc = ("매주 해외 공개 예측 데이터의 1주 확률 변동을 정리하고, 예측판 방문자 투표가 "
            f"{MIN_VOTES}표 이상 모인 질문은 시장 확률과 비교합니다.")
    return title, desc, (ROBOTS_INDEX if any_week_indexable(weeks) else ROBOTS_NOINDEX)


def _set_head(doc: str, title: str, desc: str, robots: str) -> str:
    t, d = E(title), E(desc)
    doc = re.sub(r"<title>.*?</title>", lambda m: f"<title>{t}</title>", doc, count=1, flags=re.S)
    doc = re.sub(r'<meta name="description" content="[^"]*">', lambda m: f'<meta name="description" content="{d}">', doc, count=1)
    doc = re.sub(r'<meta name="robots" content="[^"]*">', lambda m: f'<meta name="robots" content="{E(robots)}">', doc, count=1)
    doc = re.sub(r'<meta property="og:title" content="[^"]*">', lambda m: f'<meta property="og:title" content="{t}">', doc, count=1)
    doc = re.sub(r'<meta property="og:description" content="[^"]*">', lambda m: f'<meta property="og:description" content="{d}">', doc, count=1)
    return doc


def apply_index_policy(verbose: bool = True) -> int:
    """이미 발행된 호(weekly/20*.html)와 목록(weekly/index.html)의 제목·robots 를 정책에 맞춘다."""
    try:
        weeks = load_history().get("weeks", [])
    except Exception:  # noqa: BLE001
        return 0
    by_week = {w.get("week"): w for w in weeks}
    changed = 0
    for p in sorted(WEEKLY_DIR.glob("20*.html")):
        w = by_week.get(p.stem)
        if not w:
            continue
        try:
            doc = p.read_text(encoding="utf-8")
        except OSError:
            continue
        title, desc, h1, robots = week_meta(w)
        new = _set_head(doc, title, desc, robots)
        new = re.sub(r"<h1>(?:%s|%s)</h1>" % (re.escape(H1_COMPARE), re.escape(H1_MOVES)),
                     f"<h1>{E(h1)}</h1>", new, count=1)
        if new != doc:
            p.write_text(new, encoding="utf-8")
            changed += 1
    ip = WEEKLY_DIR / "index.html"
    if ip.exists():
        doc = ip.read_text(encoding="utf-8")
        title, desc, robots = archive_meta(weeks)
        new = _set_head(doc, title, desc, robots)
        new = new.replace(f"<h1>{H1_COMPARE}</h1>", "<h1>주간 리포트</h1>", 1)
        for w in weeks:
            pat = r'(<a href="/weekly/%s\.html">.*?<b>)(.*?)(</b>)' % re.escape(str(w.get("week")))
            new = re.sub(pat, lambda m, w=w: m.group(1) + E(week_headline(w)) + m.group(3), new, count=1, flags=re.S)
        if new != doc:
            ip.write_text(new, encoding="utf-8")
            changed += 1
    if verbose and changed:
        print(f"  · 주간 리포트 색인 정책 반영: 페이지 {changed}개")
    return changed


CAT_LABEL = {"economy": "경제·금리", "crypto": "코인·금융", "ai": "AI·테크", "global": "글로벌"}
CAT_ICON = {"economy": "📉", "crypto": "🪙", "ai": "🤖", "global": "🌍"}

VERDICT = {
    "gap": ("엇갈림", "gap"),
    "similar": ("비슷", "similar"),
    "insufficient": ("표본 부족", "low"),
}

HEAD = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>__TITLE__</title>
<meta name="description" content="__DESC__">
<link rel="canonical" href="__CANONICAL__">
<meta name="robots" content="__ROBOTS__">
<meta name="theme-color" content="#F3F5F8">
<meta name="google-site-verification" content="ThA5brScxksH1QMuJqSvX_Ec9ifUwkPqka6uS9mI-PQ" />
<meta name="naver-site-verification" content="cc59fdda09927e7f07209eee2b067ef3844a3022" />
<meta property="og:type" content="article">
<meta property="og:site_name" content="예측판">
<meta property="og:title" content="__TITLE__">
<meta property="og:description" content="__DESC__">
<meta property="og:url" content="__CANONICAL__">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700;800&display=swap">
<link rel="stylesheet" href="/assets/style.css?v=20261219a">
<link rel="stylesheet" href="/assets/weekly.css?v=20261219a">
<!-- Google AdSense -->
<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-3318185141094112" crossorigin="anonymous"></script>
<!-- Google tag (gtag.js) — GA4 -->
<script async src="https://www.googletagmanager.com/gtag/js?id=G-D0QGKN71ZE"></script>
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){dataLayer.push(arguments);}
  gtag('js', new Date());
  gtag('config', 'G-D0QGKN71ZE');
</script>
</head>
<body>

<header class="site-header">
  <div class="wrap hd-top">
    <a class="logo" href="/" aria-label="예측판 홈">
      <span class="logo-mark" aria-hidden="true">예</span>
      <span class="logo-txt"><b>예측판</b><i>YECHEUKPAN</i></span>
    </a>
    <nav class="hd-tabs" aria-label="예측판 메뉴">
      <a class="tab" href="/#/live">오늘의 확률</a>
      <a class="tab on" href="/weekly/">주간 리포트</a>
      <a class="tab" href="/articles/">확률 리포트</a>
      <a class="tab" href="/#/talk">자유 수다방</a>
      <a class="tab" href="/#/guide">이슈 해설</a>
    </nav>
    <div class="hd-right">
      <a class="btn sm" href="/">홈으로</a>
    </div>
  </div>
</header>
"""

import subscribe_box  # noqa: E402  (주간 리포트 구독 칸, 2026-12-27)

FOOT = subscribe_box.bar("weekly") + """
<footer class="site-footer">
  <div class="wrap footer-inner">
    <div class="footer-top">
      <div class="footer-brand">
        <a class="logo" href="/">
          <span class="logo-mark" aria-hidden="true">예</span>
          <span class="logo-txt"><b>예측판</b><i>YECHEUKPAN</i></span>
        </a>
        <p>시장이 매긴 확률 데이터를 한국어 해설과 함께 정리하는 정보 커뮤니티입니다.
          베팅·거래·투자 권유를 목적으로 하지 않습니다.</p>
      </div>
      <nav class="footer-links" aria-label="사이트 정보">
        <a href="/">홈</a>
        <a href="/issues/">이슈 전체</a>
        <a href="/weekly/">주간 리포트</a>
        <a href="/articles/">확률 리포트</a>
        <a href="/about.html">서비스 소개</a>
        <a href="/contact.html">문의하기</a>
        <a href="/privacy.html">개인정보처리방침</a>
        <a href="/terms.html">이용약관</a>
        <a href="/disclaimer.html">면책 고지</a>
      </nav>
    </div>
    <div class="footer-legal">
      <p><strong>데이터 출처</strong> · 해외 공개 예측 데이터(비베팅 정보 지표). 확률은 해당 시장 참가자들이 매긴 값이며,
        예측판이 계산하거나 보증하는 값이 아닙니다. 이 콘텐츠는 정보 제공용이며, 투자나 베팅·특정 서비스 이용을 권유하지 않습니다.</p>
      <p><strong>투표 해석</strong> · ‘한국 투표’는 예측판 방문자가 자발적으로 누른 한줄 투표 집계로, 모집단을 대표하는
        여론조사가 아닙니다. 표본이 작을 때는 해석하지 않고 ‘표본 부족’으로 표시합니다.</p>
      <p>© 2026 YECHEUKPAN. All rights reserved.</p>
    </div>
  </div>
</footer>

""" + subscribe_box.SCRIPTS + """</body>
</html>
"""


# ---------------------------------------------------------------------------
# 계산
# ---------------------------------------------------------------------------
def round_half_up(x: float) -> int:
    return int(math.floor(x + 0.5))


def brier(forecast: float | None, outcome: int | None) -> float | None:
    """브라이어 점수 = (예측확률/100 - 결과)^2. 낮을수록 정확하다."""
    if forecast is None or outcome is None:
        return None
    p = max(0.0, min(1.0, float(forecast) / 100.0))
    return (p - float(outcome)) ** 2


def supabase_config() -> tuple[str, str]:
    js = CONFIG.read_text(encoding="utf-8")
    url = re.search(r'url:\s*"([^"]+)"', js)
    key = re.search(r'key:\s*"([^"]+)"', js)
    if not url or not key:
        raise SystemExit("assets/config.js 에서 Supabase 주소/키를 찾지 못했습니다.")
    return url.group(1), key.group(1)


def fetch_votes() -> list[dict]:
    import urllib.request

    url, key = supabase_config()
    req = urllib.request.Request(
        url + "/rest/v1/yp_votes?select=issue_key,choice,created_at&limit=5000&order=created_at.desc",
        headers={"apikey": key, "Authorization": "Bearer " + key, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def tally(votes: list[dict]) -> dict:
    out: dict[str, dict] = {}
    for v in votes:
        k = v.get("issue_key")
        if not k:
            continue
        d = out.setdefault(k, {"yes": 0, "no": 0, "last": ""})
        if v.get("choice") == "yes":
            d["yes"] += 1
        elif v.get("choice") == "no":
            d["no"] += 1
        ts = str(v.get("created_at") or "")
        if ts > d["last"]:
            d["last"] = ts
    return out


def week_of(d: date) -> tuple[str, date, date]:
    iso = d.isocalendar()
    year, week = iso[0], iso[1]
    monday = d - timedelta(days=d.weekday())
    return f"{year}-w{week:02d}", monday, monday + timedelta(days=6)


def judge(votes_total: int, p_kr: int | None, market: float | None) -> tuple[str, float | None, int | None]:
    if not votes_total or p_kr is None or market is None:
        return "insufficient", None, None
    delta = round(p_kr - float(market), 1)
    e = round_half_up(100 / math.sqrt(votes_total))
    if votes_total < MIN_VOTES:
        return "insufficient", delta, e
    if abs(delta) > e:
        return "gap", delta, e
    return "similar", delta, e


def build_questions(markets: dict, tally_: dict, period_start: date, period_end: date) -> tuple[list[dict], dict]:
    rows = []
    votes_period = 0
    for it in markets.get("items", []):
        key = it.get("key")
        t = tally_.get(key) or {"yes": 0, "no": 0}
        total = t["yes"] + t["no"]
        p_kr = round_half_up(t["yes"] / total * 100) if total else None
        try:
            market = round(float(it.get("yes")), 1) if it.get("yes") is not None else None
        except (TypeError, ValueError):
            market = None
        verdict, delta, e = judge(total, p_kr, market)
        rows.append({
            "key": key,
            "title": it.get("title") or key,
            "category": it.get("category") or "",
            "cat_label": CAT_LABEL.get(it.get("category"), "기타"),
            "market_prob": market,
            "votes_yes": t["yes"],
            "votes_total": total,
            "p_kr": p_kr,
            "delta": delta,
            "margin": e,
            "verdict": verdict,
            "change_1w": it.get("change_1w"),
            "change_24h": it.get("change_24h"),
            "source": SL.tag(it.get("source")),
            "url": f"/issues/{page_of_key(key)}.html",
        })
    order_rank = {"gap": 0, "similar": 1, "insufficient": 2}
    rows.sort(key=lambda r: (order_rank[r["verdict"]],
                             -r["votes_total"],
                             -(abs(r["delta"]) if r["delta"] is not None else -1),
                             r["title"]))
    summary = {
        "questions": len(rows),
        "gap":	sum(1 for r in rows if r["verdict"] == "gap"),
        "similar": sum(1 for r in rows if r["verdict"] == "similar"),
        "insufficient": sum(1 for r in rows if r["verdict"] == "insufficient"),
        "votes_total": sum(r["votes_total"] for r in rows),
    }
    summary["judged"] = summary["gap"] + summary["similar"]
    return rows, summary


def market_movers(markets: dict, n: int = 5) -> dict:
    items = [it for it in markets.get("items", []) if isinstance(it.get("change_1w"), (int, float))]
    up = sorted(items, key=lambda x: -float(x["change_1w"]))[:n]
    down = sorted(items, key=lambda x: float(x["change_1w"]))[:n]
    def row(x):
        return {"key": x["key"], "title": x.get("title") or x["key"],
                "yes": x.get("yes"), "change_1w": x.get("change_1w"),
                "cat_label": CAT_LABEL.get(x.get("category"), "기타")}
    return {"up": [row(x) for x in up if float(x["change_1w"]) > 0],
            "down": [row(x) for x in down if float(x["change_1w"]) < 0]}


def rates_indicator(markets: dict) -> dict:
    """금리 관련 질문만 모아 '금리 선물 기반 지표' 자리에 놓을 준비를 한다.

    CME FedWatch는 제공처 이용약관이 자동 수집을 금지해 직접 가져오지 않는다.
    계약된 피드가 생기면 `rates` 목록에 source='fedwatch' 항목을 더하면 같은 표로 출력된다.
    """
    out = []
    for it in markets.get("items", []):
        key = str(it.get("key") or "")
        title = str(it.get("title") or "")
        if it.get("category") != "economy":
            continue
        if not re.search(r"FOMC|금리|연준|Fed|기준금리", title):
            continue
        out.append({"key": key, "title": title, "yes": it.get("yes"),
                    "change_1w": it.get("change_1w"), "source": SL.tag(it.get("source"))})
    return {"items": out[:6], "external": None,
            "note": "CME FedWatch는 제공처 이용약관이 자동 수집을 금지해 직접 가져오지 않습니다. "
                    "금리 선물 기반 확률은 계약된 데이터 제공처가 생기면 같은 표에 함께 표시합니다."}


def load_history() -> dict:
    if HISTORY.exists():
        try:
            return json.loads(HISTORY.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"schema": 1, "weeks": []}


def merge_history(history: dict, week: str, record: dict) -> dict:
    weeks = history.setdefault("weeks", [])
    for i, w in enumerate(weeks):
        if w.get("week") == week:
            # 기존에 손으로 적어 둔 outcome 은 보존한다.
            old = {q.get("key"): q.get("outcome") for q in w.get("questions", [])}
            for q in record["questions"]:
                if old.get(q["key"]) is not None:
                    q["outcome"] = old[q["key"]]
            weeks[i] = record
            break
    else:
        weeks.append(record)
    weeks.sort(key=lambda w: w.get("week", ""))
    return history


def brier_stats(history: dict) -> dict:
    rows = []
    for w in history.get("weeks", []):
        for q in w.get("questions", []):
            o = q.get("outcome")
            if o not in (0, 1):
                continue
            rows.append({
                "week": w.get("week"),
                "key": q.get("key"),
                "title": q.get("title"),
                "market": brier(q.get("market_prob"), o),
                "korea": brier(q.get("p_kr"), o),
            })
    if not rows:
        return {"resolved": 0, "market": None, "korea": None, "rows": []}
    m = sum(r["market"] for r in rows if r["market"] is not None)
    n_m = sum(1 for r in rows if r["market"] is not None)
    k = sum(r["korea"] for r in rows if r["korea"] is not None)
    n_k = sum(1 for r in rows if r["korea"] is not None)
    return {"resolved": len(rows),
            "market": round(m / n_m, 4) if n_m else None,
            "korea": round(k / n_k, 4) if n_k else None,
            "rows": rows}


# ---------------------------------------------------------------------------
# 렌더
# ---------------------------------------------------------------------------
def fill_head(tpl: str, title: str, desc: str, canonical: str, robots: str = "index,follow") -> str:
    return (tpl.replace("__TITLE__", E(title))
               .replace("__DESC__", E(desc))
               .replace("__CANONICAL__", E(canonical))
               .replace("__ROBOTS__", E(robots)))


def fmt(v, unit="%", digits=1) -> str:
    if v is None:
        return "—"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "—"
    if unit == "%" and digits == 0:
        return f"{int(round(f))}%"
    return f"{f:.{digits}f}{unit}"


def delta_txt(v) -> str:
    if v is None:
        return "—"
    f = float(v)
    if abs(f) < 0.05:
        return "0.0%p"
    return ("+" if f > 0 else "−") + f"{abs(f):.1f}%p"


def badge(v: str) -> str:
    label, cls = VERDICT[v]
    return f'<span class="wk-badge {cls}">{label}</span>'


def summary_cards(rec: dict) -> str:
    s = rec["summary"]
    return f"""
    <div class="wk-cards">
      <div class="wk-card"><span class="k">이번 주 질문</span><b>{s['questions']}<small>개</small></b>
        <span class="s">누적 투표 {s['votes_total']}표 · 이번 주 +{s.get('votes_in_period', 0)}표</span></div>
      <div class="wk-card"><span class="k">엇갈림</span><b class="gap">{s['gap']}<small>개</small></b>
        <span class="s">표본오차보다 크게 벌어진 질문</span></div>
      <div class="wk-card"><span class="k">비슷</span><b class="similar">{s['similar']}<small>개</small></b>
        <span class="s">시장과 사실상 같은 방향</span></div>
      <div class="wk-card"><span class="k">표본 부족</span><b class="low">{s['insufficient']}<small>개</small></b>
        <span class="s">30표 미만 — 해석 보류</span></div>
    </div>"""


def verdict_table(rows: list[dict], in_period: int = 0, off_site: int = 0) -> str:
    body = []
    for r in rows:
        p = f"{r['p_kr']}%" if r["p_kr"] is not None else "—"
        d = delta_txt(r["delta"]) if r["delta"] is not None else "—"
        e = f"±{r['margin']}%p" if r["margin"] else "—"
        body.append(
            f'<tr class="v-{r["verdict"]}">'
            f'<td class="q">{issue_anchor(r["url"], r["title"])}'
            f'<span class="cat">{E(r["cat_label"])}</span></td>'
            f'<td class="num">{fmt(r["market_prob"])}</td>'
            f'<td class="num"><b>{p}</b><span class="n">{r["votes_total"]}표</span></td>'
            f'<td class="num">{d}</td>'
            f'<td class="num muted">{e}</td>'
            f'<td class="vd">{badge(r["verdict"])}</td>'
            f"</tr>")
    return f"""
    <div class="wk-tablewrap">
      <table class="wk-table">
        <thead><tr>
          <th>질문</th><th>시장 확률</th><th>한국 투표(누적)</th><th>차이</th><th>표본오차</th><th>판정</th>
        </tr></thead>
        <tbody>{''.join(body)}</tbody>
      </table>
    </div>
    <p class="wk-fine">‘시장 확률’은 해외 공개 예측 데이터의 YES 값을 소수 첫째 자리에서 반올림한 값, ‘한국 투표’는
      예측판 개설 이후 <strong>누적</strong> 한줄 투표입니다(이번 주 신규 {in_period}표). 차이 = 한국 투표 − 시장 확률,
      표본오차 = 100/√(누적 투표 수). 이번 주 사이트에 없는(=목록에서 내려간) 질문의 투표 {off_site}표는 비교표에서 빠졌습니다.</p>"""


def low_box(rows: list[dict]) -> str:
    low = [r for r in rows if r["verdict"] == "insufficient"]
    if not low:
        return ""
    top = sorted(low, key=lambda r: -r["votes_total"])[:5]
    lis = "".join(
        f'<li>{issue_anchor(r["url"], r["title"])}'
        f'<span>{(str(r["votes_total"]) + "표") if r["votes_total"] else "0표"}</span></li>'
        for r in top)
    return f"""
    <div class="wk-low">
      <h2>아직 30표에 못 미친 질문 {len(low)}개</h2>
      <p>표본이 작으면 한 사람의 클릭으로 확률이 몇 %p씩 뛰어 해석이 어렵습니다. 예측판은 <strong>30표 미만이면
        판정하지 않고 ‘표본 부족’</strong>으로 둡니다. 아래 질문은 투표가 가장 많이 모인 순서입니다.</p>
      <ul class="wk-lowlist">{lis}</ul>
      <p class="wk-fine">투표는 이슈 카드의 <strong>👍 YES / 👎 NO</strong> 버튼에서 한 번만 누르면 됩니다.
        다음 호에서 30표를 넘기면 시장과의 차이를 계산해 ‘엇갈림 / 비슷’으로 판정합니다.</p>
    </div>"""


def movers_block(mv: dict) -> str:
    def row(x, up: bool):
        cls = "up" if up else "down"
        href = "/issues/" + page_of_key(x["key"]) + ".html"  # 3.11 호환: f-string 안에 같은 따옴표 금지
        return (f'<li>{issue_anchor(href, x["title"])}'
                f'<span class="mv {cls}">{delta_txt(x["change_1w"])}</span>'
                f'<span class="pv">{fmt(x["yes"])}</span></li>')
    ups = "".join(row(x, True) for x in mv["up"]) or '<li class="empty">1주 새 오른 질문이 없습니다.</li>'
    downs = "".join(row(x, False) for x in mv["down"]) or '<li class="empty">1주 새 내린 질문이 없습니다.</li>'
    return f"""
    <div class="wk-move">
      <div class="col">
        <h3>1주 새 오른 질문</h3>
        <ul class="wk-movelist">{ups}</ul>
      </div>
      <div class="col">
        <h3>1주 새 내린 질문</h3>
        <ul class="wk-movelist">{downs}</ul>
      </div>
    </div>"""


def rates_block(r: dict) -> str:
    if not r["items"]:
        return ""
    rows = "".join(
        f'<tr><td class="q">{issue_anchor("/issues/" + page_of_key(x["key"]) + ".html", x["title"])}</td>'
        f'<td class="num">{fmt(x["yes"])}</td>'
        f'<td class="num">{delta_txt(x["change_1w"])}</td>'
        f'<td class="muted">{E(x["source"])}</td></tr>'
        for x in r["items"])
    return f"""
    <div class="wk-rates">
      <h2>금리 기대 — 같은 표에 놓을 다른 지표</h2>
      <p>금리 기대는 <strong>금리 선물 가격</strong>으로도 매겨집니다. 예측판은 예측시장 확률과
        <strong>비베팅 지표</strong>(금리 선물 기반 확률)를 같은 표에 나란히 놓을 수 있게 맞춰 두었습니다.
        아래는 이번 주 금리 질문을 예측 데이터 기준으로 정리한 것이고, 선물 기반 확률은 데이터 제공처와
        계약이 끝나는 대로 같은 줄에 추가됩니다.</p>
      <div class="wk-tablewrap">
        <table class="wk-table small">
          <thead><tr><th>금리 질문</th><th>현재 확률</th><th>1주 변동</th><th>구분</th></tr></thead>
          <tbody>{rows}</tbody>
        </table>
      </div>
      <p class="wk-fine">{E(r["note"])}</p>
    </div>"""


def brier_block(b: dict) -> str:
    if not b["resolved"]:
        return """
    <div class="wk-brier">
      <h2>브라이어 점수 — 아직 채점할 결과가 없습니다</h2>
      <p>브라이어 점수는 <strong>(예측확률 − 실제 결과)²</strong>의 평균입니다. 0에 가까울수록 정확하고,
        0.25는 늘 50%라고 답한 것과 같습니다. 시장 확률과 한국 투표를 같은 질문에 나란히 채점해
        <strong>어느 쪽이 덜 틀렸는지</strong>를 주차별로 쌓습니다.</p>
      <p class="wk-fine">이번 호에 실린 질문은 아직 마감 전이라 채점할 결과가 없습니다. 질문이 마감돼
        결과가 확정되면 다음 호부터 두 예측의 점수가 함께 쌓입니다.</p>
    </div>"""
    m = "—" if b["market"] is None else f'{b["market"]:.3f}'
    k = "—" if b["korea"] is None else f'{b["korea"]:.3f}'
    return f"""
    <div class="wk-brier">
      <h2>브라이어 점수 — 채점된 질문 {b['resolved']}개</h2>
      <div class="wk-cards">
        <div class="wk-card"><span class="k">시장 확률</span><b>{m}</b><span class="s">낮을수록 정확</span></div>
        <div class="wk-card"><span class="k">한국 투표</span><b>{k}</b><span class="s">낮을수록 정확</span></div>
      </div>
      <p class="wk-fine">0에 가까울수록 정확합니다. 0.25는 ‘항상 50%’라고 답한 것과 같습니다.</p>
    </div>"""


def tally_txt(s: dict) -> str:
    """'판정 N개 · 표본 부족 M개' — 판정이 0개면 빈 결과처럼 보이므로 아예 숨긴다."""
    if not s.get("judged"):
        return ""
    return f"판정 {s['judged']}개 · 표본 부족 {s.get('insufficient', 0)}개"


def render_week(rec: dict, weeks: list[dict]) -> str:
    rows = rec["questions"]
    b = rec["brier"]
    title, desc, h1, robots = week_meta(rec)
    canonical = f"{SITE}/weekly/{rec['week']}.html"
    if week_indexable(rec.get("summary")):
        dek = ("같은 질문에 <strong>해외 예측시장 참가자</strong>와 <strong>예측판 방문자</strong>가 "
               "각각 몇 %로 답했는지, 차이가 표본오차보다 큰지 계산했습니다.")
    else:
        dek = ("해외 공개 예측 데이터가 <strong>1주 동안</strong> 어떻게 움직였는지 정리했습니다. "
               f"예측판 방문자 투표는 {MIN_VOTES}표가 모인 질문부터 시장 확률과 비교합니다.")
    body = f"""
<main class="wrap">
  <nav class="ip-crumb" aria-label="페이지 위치">
    <a href="/">예측판 홈</a><span aria-hidden="true">›</span><a href="/weekly/">주간 리포트</a>
    <span aria-hidden="true">›</span><em>{E(rec['week_label'])}</em>
  </nav>

  <article class="page wk-page">
    <div class="page-in">
      <header class="wk-head">
        <span class="wk-pill">주간 리포트 · {E(rec['week_label'])}</span>
        <h1>{E(h1)}</h1>
        <p class="wk-dek">{dek}</p>
        <p class="ip-meta-line">
          <span>발행 주간 <b>{rec['period']['start']} ~ {rec['period']['end']}</b></span>
          <span>이번 주 신규 투표 <b>{rec['summary'].get('votes_in_period', 0)}표</b></span>
          <span>시장 데이터 <b>{E(rec['market_as_of'])}</b></span>
          <span>투표 집계 <b>{E(rec['votes_as_of'])}</b></span>
          <span>출처 <b>{E(SL.LABEL)}</b></span>
        </p>
      </header>

{summary_cards(rec)}

      <div class="wk-note-lead">
        <p><strong>이번 호 한 줄</strong> — {E(rec['lead_line'])}</p>
      </div>

      <section class="wk-sec" id="table">
        <h2>이번 주 비교표</h2>
        {verdict_table(rows, rec['summary'].get('votes_in_period', 0), rec['summary'].get('votes_off_site', 0))}
      </section>

{low_box(rows)}

      <section class="wk-sec">
        <h2>시장은 이번 주 어디로 움직였나</h2>
        <p>한국 투표와 무관하게, 해외 공개 예측 데이터가 <strong>1주 동안</strong> 크게 바뀐 질문입니다.
          시장이 먼저 움직인 곳을 보면 다음 주 투표의 배경을 잡기 쉽습니다.</p>
        {movers_block(rec['movers'])}
      </section>

{rates_block(rec['rates'])}

      <section class="wk-sec" id="method">
        <h2>계산 방식</h2>
        <div class="wk-method">
          <table class="wk-table small">
            <tbody>
              <tr><th>한국 투표 확률</th><td><code>p_KR = round(찬성표 / 전체표 × 100)</code></td></tr>
              <tr><th>차이</th><td><code>delta = p_KR − 시장 확률</code></td></tr>
              <tr><th>표본오차</th><td><code>E = round(100 / √전체표)</code></td></tr>
              <tr><th>엇갈림</th><td>전체표 ≥ 30 이고 <code>|delta| &gt; E</code></td></tr>
              <tr><th>비슷</th><td>전체표 ≥ 30 이고 <code>|delta| ≤ E</code></td></tr>
              <tr><th>표본 부족</th><td>전체표 &lt; 30 — 판정하지 않음</td></tr>
            </tbody>
          </table>
          <p class="wk-fine">‘한국 투표’는 예측판에 들어온 방문자가 자발적으로 누른 결과라 모집단을 대표하지 않습니다.
            같은 사람이 한 질문에 한 번만 투표할 수 있고, 회원가입은 없습니다. 그래서 표본이 작을 때는
            해석 대신 ‘표본 부족’으로 두고 투표 참여를 안내합니다. 시장 확률은 결과를 보장하지 않습니다.</p>
        </div>
      </section>

{brier_block(b)}

      <p class="wk-nav">
        {rec.get('prev_html', '')}
        <a class="btn" href="/weekly/">주간 리포트 전체</a>
        {rec.get('next_html', '')}
      </p>

      <div class="ip-note">
        <p><strong>안내</strong> · 이 리포트는 정보 제공용이며, 투자나 베팅·특정 서비스 이용을 권유하지 않습니다.
          예측판은 매매·입금 기능이 없는 정보 사이트입니다. 자세한 기준은
          <a href="/disclaimer.html">면책 고지</a>를 참고하세요.</p>
      </div>
    </div>
  </article>
</main>
"""
    return fill_head(HEAD, title, desc, canonical, robots) + body + FOOT


def render_archive(weeks: list[dict]) -> str:
    items = []
    for w in sorted(weeks, key=lambda x: x.get("week", ""), reverse=True):
        s = w.get("summary", {})
        items.append(
            f'<li><a href="/weekly/{E(w["week"])}.html">'
            f'<span class="wk a-wk">{E(w.get("week_label") or w["week"])}</span>'
            f'<b>{E(week_headline(w))}</b>'
            f'<span class="a-meta">질문 {s.get("questions", 0)}개'
            + (f' · {tally_txt(s)}' if tally_txt(s) else '') + '</span></a></li>')
    title, desc, robots = archive_meta(weeks)
    body = f"""
<main class="wrap">
  <nav class="ip-crumb" aria-label="페이지 위치">
    <a href="/">예측판 홈</a><span aria-hidden="true">›</span><em>주간 리포트</em>
  </nav>
  <article class="page wk-page">
    <div class="page-in">
      <header class="wk-head">
        <span class="wk-pill">주간 리포트</span>
        <h1>주간 리포트</h1>
        <p class="wk-dek">매주 같은 질문에 대해 <strong>예측판 방문자의 투표</strong>와
          <strong>해외 공개 예측 데이터</strong>가 얼마나 다른지 계산합니다.
          30표가 모이면 ‘엇갈림 / 비슷’으로 판정하고, 브라이어 점수로 두 예측을 함께 채점합니다.</p>
      </header>
      <ul class="wk-archive">{''.join(items) or '<li class="empty">아직 발행된 리포트가 없습니다.</li>'}</ul>
      <div class="ip-note">
        <p><strong>안내</strong> · 이 리포트는 정보 제공용이며, 투자나 베팅·특정 서비스 이용을 권유하지 않습니다.</p>
      </div>
    </div>
  </article>
</main>
"""
    return fill_head(HEAD, title, desc, f"{SITE}/weekly/", robots) + body + FOOT


def banner(rec: dict) -> str:
    s = rec["summary"]
    # 판정이 0개인 주에는 판정 숫자를 아예 숨긴다(첫 화면에서 빈 결과처럼 보인다).
    tally = tally_txt(s)
    return f"""<!-- WEEKLY_BANNER_START -->
        <a class="wk-banner" href="/weekly/{E(rec['week'])}.html">
          <span class="lb">이번 주 리포트</span>
          <b>{E(week_headline(rec))}</b>
          <span class="sub">질문 {s['questions']}개{(' · ' + tally) if tally else ''}
            · 시장 1주 변동 최대 {E(rec['max_move_txt'])}</span>
          <span class="go">읽기 →</span>
        </a>
        <!-- WEEKLY_BANNER_END -->"""


def update_index(rec: dict) -> None:
    src = INDEX.read_text(encoding="utf-8")
    new = banner(rec)
    if "<!-- WEEKLY_BANNER_START -->" in src:
        src = re.sub(r"<!-- WEEKLY_BANNER_START -->.*?<!-- WEEKLY_BANNER_END -->", new, src, flags=re.S)
    else:
        # 처음 한 번은 히어로 아래에 끼워 넣는다.
        anchor = '        <div class="topline" aria-label="오늘의 주요 예측">'
        if anchor not in src:
            print("  ! index.html 배너 위치를 찾지 못했습니다.", file=sys.stderr)
            return
        src = src.replace(anchor, new + "\n\n" + anchor, 1)
    INDEX.write_text(src, encoding="utf-8")


# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-banner", action="store_true")
    ap.add_argument("--no-sitemap", action="store_true")
    ap.add_argument("--repair-archive", action="store_true",
                    help="기존 주간 리포트 호의 깨진 이슈 링크만 정리하고 끝낸다")
    ap.add_argument("--no-link-check", action="store_true",
                    help="빌드 후 내부 링크 404 검사 스텝을 건너뜄다")
    args = ap.parse_args()

    if args.repair_archive:
        repair_archive()
        return 0

    now = datetime.now(KST)
    week, w_start, w_end = week_of(now.date())
    week_label = f"{now.year}년 {int(week.split('-w')[1])}주차"

    markets = json.loads(MARKETS.read_text(encoding="utf-8"))
    votes = fetch_votes()
    tally_ = tally(votes)
    rows, summary = build_questions(markets, tally_, w_start, w_end)
    votes_period = sum(1 for v in votes if str(v.get("created_at") or "")[:10] >= w_start.isoformat()
                       and str(v.get("created_at") or "")[:10] <= w_end.isoformat())
    summary["votes_in_period"] = votes_period
    market_keys = {it.get("key") for it in markets.get("items", [])}
    summary["votes_off_site"] = sum(1 for v in votes if v.get("issue_key") not in market_keys)
    summary["votes_recent7"] = sum(1 for v in votes
                                   if str(v.get("created_at") or "")[:10] >= (now.date() - timedelta(days=6)).isoformat())

    mv = market_movers(markets)
    max_move = max([abs(float(x["change_1w"])) for x in markets.get("items", [])
                    if isinstance(x.get("change_1w"), (int, float))] or [0])

    judged = summary["judged"]
    if judged:
        lead = (f"30표가 모인 질문 {judged}개 중 엇갈림 {summary['gap']}개·비슷 {summary['similar']}개. "
                f"나머지 {summary['insufficient']}개는 표본 부족으로 판정을 미뤘습니다.")
    else:
        lead = (f"이번 주에는 30표를 넘긴 질문이 없어 전부 ‘표본 부족’입니다. "
                f"가장 많이 모인 질문도 {max((r['votes_total'] for r in rows), default=0)}표라, "
                f"시장과의 차이를 판정하지 않았습니다. 대신 시장이 1주 새 크게 움직인 질문을 정리했습니다.")

    rec = {
        "schema": 1,
        "week": week,
        "week_label": week_label,
        "period": {"start": w_start.isoformat(), "end": w_end.isoformat()},
        "generated_at": now.isoformat(timespec="seconds"),
        "market_as_of": markets.get("updated_label") or "",
        "votes_as_of": now.strftime("%Y-%m-%d %H:%M") + " (KST)",
        "summary": summary,
        "lead_line": lead,
        "max_move_txt": f"{max_move:.1f}%p",
        "questions": rows,
        "movers": mv,
        "rates": rates_indicator(markets),
        "headline": "",
    }

    rec["headline"] = week_headline(rec)
    history = load_history()
    rec["brier"] = brier_stats(merge_history(history, week, {
        "week": week, "week_label": week_label, "period": rec["period"],
        "generated_at": rec["generated_at"], "summary": summary,
        "questions": [{k: q[k] for k in ("key", "title", "market_prob", "p_kr", "votes_total", "verdict")}
                      for q in rows],
    }))
    history["updated_at"] = rec["generated_at"]

    weeks = history.get("weeks", [])
    idx = [w["week"] for w in weeks].index(week) if week in [w["week"] for w in weeks] else -1
    if idx > 0:
        prev = weeks[idx - 1]
        rec["prev_html"] = f'<a class="btn ghost" href="/weekly/{E(prev["week"])}.html">← {E(prev.get("week_label") or prev["week"])}</a>'
    if 0 <= idx < len(weeks) - 1:
        nxt = weeks[idx + 1]
        rec["next_html"] = f'<a class="btn ghost" href="/weekly/{E(nxt["week"])}.html">{E(nxt.get("week_label") or nxt["week"])} →</a>'
    rec["prev_html"] = rec.get("prev_html", "")
    rec["next_html"] = rec.get("next_html", "")

    page = render_week(rec, weeks)
    archive = render_archive(weeks)

    if args.dry_run:
        print(lead)
        for r in rows[:25]:
            print(f"  {r['verdict']:12s} {r['title'][:40]:42s} 시장 {r['market_prob']} vs 투표 {r['p_kr']} "
                  f"({r['votes_total']}표) delta={r['delta']} E={r['margin']}")
        return 0

    WEEKLY_DIR.mkdir(exist_ok=True)
    (WEEKLY_DIR / f"{week}.html").write_text(page, encoding="utf-8")
    (WEEKLY_DIR / "index.html").write_text(archive, encoding="utf-8")
    DATA.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
    if not args.no_banner:
        update_index(rec)

    print(f"주간 리포트 {week} → weekly/{week}.html · 질문 {summary['questions']}개 "
          f"(판정 {summary['judged']} / 표본 부족 {summary['insufficient']}) · 투표 {summary['votes_total']}표")

    # 지난 호(2026-w50·w51 …)에 남은 깨진 이슈 링크도 같은 규칙으로 정리한다.
    repair_archive()

    if not args.no_sitemap:
        import subprocess
        script = pathlib.Path(__file__).resolve().parent / "build_issue_pages.py"
        r = subprocess.run([sys.executable, str(script), "--sitemap-only"], cwd=str(ROOT))
        if r.returncode:
            print("  ! sitemap 갱신 실패", file=sys.stderr)
        r = subprocess.run([sys.executable, str(pathlib.Path(__file__).resolve().parent / "build_rss.py")],
                           cwd=str(ROOT))
        if r.returncode:
            print("  ! rss 갱신 실패", file=sys.stderr)

    # 빌드 후 내부 링크 404 검사 스텝 — 깨진 링크가 0건인지 확인한다.
    if not args.no_link_check:
        import subprocess
        checker = pathlib.Path(__file__).resolve().parent / "check_internal_links.py"
        if checker.exists():
            r = subprocess.run([sys.executable, str(checker)], cwd=str(ROOT))
            if r.returncode:
                print("  ! 내부 링크 검사에서 깨진 링크가 발견됐습니다(위 목록 확인).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
