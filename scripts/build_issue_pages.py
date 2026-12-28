#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
예측판(YECHEUKPAN) — 이슈별 정적 SEO 페이지 + sitemap.xml 생성 스크립트
=====================================================================

data/markets.json 을 읽어 이슈마다 검색 유입용 정적 페이지를 만든다.

  issues/{slug}.html   이슈 상세 페이지 (제목·설명·canonical·OG·GA4·AdSense·해설·내부 링크)
  issues/index.html    이슈 전체 목록(허브) — 크롤러가 모든 상세 페이지로 들어오는 경로
  sitemap.xml          홈·안내 페이지 + 이슈 허브 + 모든 이슈 페이지

- 표준 라이브러리만 사용한다(GitHub Actions에서 추가 설치 없이 실행).
- 사라진 이슈의 HTML 파일은 지우지 않고, 같은 이슈의 새 주소(또는 /issues/ 목록)로
  넘기는 안내 페이지로 바꾼다. 검색·블로그·X에 남은 구 주소가 404가 되지 않게 한다.
- 베팅·도박 유도 표현은 쓰지 않는다. 공개 확률·해설·내부 링크만 담는다.

사용법:  python3 scripts/build_issue_pages.py [--dry-run]
"""

from __future__ import annotations

import argparse
import html
import json
import pathlib
import re
import sys
from datetime import date, datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]

# 사생활·성추문·가십성 스캔들 필터(scripts/content_filter.py) — 수집 스크립트와 같은 기준.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from content_filter import blocked_reason  # noqa: E402
from title_ko import has_raw_english, konglish, repair_label  # noqa: E402
try:  # 검색 아티클(/articles/) URL — data/articles.json 이 없으면 빈 목록
    import articles_lib  # noqa: E402
except Exception:  # noqa: BLE001
    articles_lib = None
try:  # 주제별 참고 자산(코인·국내주·미국주) 표
    import asset_refs  # noqa: E402
except Exception:  # noqa: BLE001
    asset_refs = None
import issue_history  # noqa: E402  (data/issue_history.json — 이슈별 하루 한 점 확률 기록)
import issue_families as FAM  # noqa: E402  (같은 주제 이슈 묶음 · 이슈별 고유 문장)
import issue_depth as DEPTH  # noqa: E402  (대표 이슈·허브 정책과 심층 보강 문장)
import issue_slugs  # noqa: E402  (코드형 key → 검색어형 주소 · 검색형 제목, 2026-12-24)
DATA_PATH = ROOT / "data" / "markets.json"
ISSUES_DIR = ROOT / "issues"
OG_DIR = ROOT / "og"
INDEX_PATH = ROOT / "index.html"
SITEMAP_PATH = ROOT / "sitemap.xml"

# 이슈별 OG 이미지 생성기(scripts/og_image.py) — Pillow·Pretendard 가 없으면 조용히 건너뛴다.
try:
    import og_image  # noqa: E402
except Exception:  # noqa: BLE001
    og_image = None

SITE = "https://yecheukpan.kr"
SITE_NAME = "예측판 YECHEUKPAN"

import source_label as SL

# 출처별 갱신 주기 — 실시간(1분)과 저장값(2시간)을 섞지 않는다.
#   공개 화면에는 서비스 이름을 쓰지 않고 "해외 공개 예측 데이터"로만 표기한다.
FRESH_TXT = {"Kalshi": SL.fresh("Kalshi"), "Polymarket": SL.fresh("Polymarket")}
GA_ID = "G-D0QGKN71ZE"
ADSENSE = "ca-pub-3318185141094112"
SHARE_VER = "20261207sh1"          # assets/share.css · assets/share.js
VOTE_VER = "20261216v1"            # assets/issue-vote.js (이슈 페이지 1클릭 투표)

CAT_ICON = {"economy": "📉", "crypto": "🪙", "ai": "🤖", "global": "🌍"}
CAT_LABEL = {"economy": "경제·금리", "crypto": "코인·금융", "ai": "AI·테크", "global": "글로벌"}
CAT_ORDER = ["economy", "crypto", "ai", "global"]

E = html.escape


# ---------------------------------------------------------------------------
# 값 포맷
# ---------------------------------------------------------------------------
def money(n) -> str:
    """app.js의 money()와 같은 표기($9.3M)."""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "—"
    if n >= 1e9:
        return "$" + ("%.1f" % (n / 1e9) if n >= 1e10 else "%.2f" % (n / 1e9)).rstrip("0").rstrip(".") + "B"
    if n >= 1e6:
        return "$" + ("%.1f" % (n / 1e6) if n >= 1e7 else "%.2f" % (n / 1e6)).rstrip("0").rstrip(".") + "M"
    if n >= 1e3:
        return "$" + ("%.1f" % (n / 1e3)).rstrip("0").rstrip(".") + "K"
    return "$" + str(round(n))


def vol_txt(n, it: dict) -> str:
    """거래량 표기 — 저장값 항목은 계약 수, 실시간 항목은 금액."""
    if (it or {}).get("source") == "Kalshi":
        try:
            n = float(n)
        except (TypeError, ValueError):
            return "—"
        if n >= 1e8:
            return f"{n / 1e8:.1f}".rstrip("0").rstrip(".") + "억계약"
        if n >= 1e4:
            return f"{n / 1e4:.1f}".rstrip("0").rstrip(".") + "만계약"
        return f"{round(n):,}계약"
    return money(n)


def source_of(it: dict) -> str:
    return (it or {}).get("source") or "Polymarket"


def src_tag(it: dict) -> str:
    """카드·상세에 붙는 출처 배지 — 서비스 이름 대신 '해외 1분/해외 2시간'."""
    s = source_of(it)
    return (f'<span class="src-tag {SL.cls(s)}" title="{E(SL.tip(s))}">'
            f'{E(SL.tag(s))}</span>')


def num1(v) -> str:
    try:
        return "%.1f" % float(v)
    except (TypeError, ValueError):
        return "—"


def delta_txt(v) -> str:
    """+3.0%p / -1.2%p / 데이터 없음"""
    if v is None:
        return "데이터 없음"
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "데이터 없음"
    if abs(v) < 0.05:
        return "변동 없음"
    return ("+" if v > 0 else "−") + num1(abs(v)) + "%p"


def delta_cls(v) -> str:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "na"
    if v > 0.05:
        return "up"
    if v < -0.05:
        return "down"
    return "flat"


def end_kr(iso: str) -> str:
    """2026-12-09 → 2026년 12월 9일"""
    if not iso:
        return "—"
    try:
        d = date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    return f"{d.year}년 {d.month}월 {d.day}일"


def days_left(iso: str) -> str:
    if not iso:
        return ""
    try:
        d = date.fromisoformat(iso[:10])
    except ValueError:
        return ""
    diff = (d - date.today()).days
    if diff < 0:
        return "마감"
    if diff == 0:
        return "오늘 마감"
    return f"D-{diff}"


def slug_of(item: dict) -> str:
    """이슈 → 파일명. 2026-12-24부터 코드형 key(kalshi-…, auto-…)는 검색어형 주소를 쓴다
    (scripts/issue_slugs.py · data/issue_slugs.json). app.js 는 markets.json 의 "page" 값을 읽는다."""
    return issue_slugs.slug_for(item)


def pretty_title(t: str) -> str:
    """표시용 제목 정리 — 중복 공백·앞뒤 기호 제거."""
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    return t


# ---------------------------------------------------------------------------
# 사라진 이슈 페이지 → 404 대신 "새 주소로 이동" 안내
# ---------------------------------------------------------------------------
# 2시간마다 자동 갱신하면서 마켓이 빠지거나 slug가 바뀌면 구 주소가 사라진다.
# 그때 파일을 지우면 검색엔진·블로그·X에 남은 링크가 404가 되므로,
# 같은 이슈의 새 주소(없으면 /issues/ 목록)로 넘기는 얇은 안내 페이지를 남긴다.
STUB_TARGET_META = 'name="yp-redirect-target"'
STUB_LABEL_META = 'name="yp-redirect-label"'
MAX_REDIRECT_STUBS = 400   # 2026-12-24: 200 → 400 (코드형 주소 → 검색어형 주소 안내 페이지가 더해짐)


def stub_target_of(doc: str) -> str | None:
    """이미 안내 페이지면 넘길 대상 파일명("" = 목록)을, 아니면 None."""
    m = re.search(r'<meta name="yp-redirect-target" content="([^"]*)"', doc)
    return m.group(1) if m else None


def stub_label_of(doc: str) -> str:
    m = re.search(r'<meta name="yp-redirect-label" content="([^"]*)"', doc)
    return pretty_title(html.unescape(m.group(1))) if m else ""


def issue_title_of(doc: str) -> str:
    """이슈 상세 페이지의 <title>{제목} — {확률}% 실시간 확률 | 예측판</title>에서 제목만."""
    m = re.search(r"<title>(.*?)</title>", doc, re.S)
    if not m:
        return ""
    t = html.unescape(m.group(1)).strip()
    m2 = re.match(r"^(.*?)\s+—\s+[\d.]+%\s*실시간 확률\s*\|\s*예측판$", t, re.S)
    if m2:
        return pretty_title(m2.group(1))
    return pretty_title(t.split(" | ")[0].split(" — ")[0])


def clean_stub_label(label: str) -> str:
    """구 주소 안내 페이지 라벨에서 영문을 걷어낸다(옛 빌드가 만든 제목 대응).

    1) 고유명사 사전으로 브랜드·지명만 한국어로 바꿔 본다(Anthropic → 앤트로픽).
    2) 그래도 영문이 남으면 옛 문형을 되살려 한국어 제목을 다시 만든다.
    3) 끝까지 안 되면 ''(일반 '이슈 전체 목록' 라벨)로 둔다. 다만 페이지 자체는 지우지 않는다.
    """
    label = pretty_title(konglish(label))
    if label and has_raw_english(label):
        return repair_label(label)
    return label


def render_redirect_stub(target: str, label: str, merged: bool = False) -> str:
    """구 주소를 살리는 안내 페이지. target은 issues/ 안의 파일명(""이면 목록).
    merged=True 는 같은 질문을 대표 이슈 페이지로 합친 경우(FAM.SAME_QUESTION)."""
    href = f"/issues/{target}" if target else "/issues/"
    label = pretty_title(label)
    title = (f"{label} — 주소 안내 | 예측판" if label else "주소 안내 | 예측판")
    if target and merged:
        lead = ("같은 질문을 다른 출처 데이터와 함께 보여 주는 페이지로 합쳤습니다. "
                "잠시 후 합친 페이지로 자동 이동합니다.")
        btn = "합친 페이지로 이동"
        extra = '<a class="btn ghost" href="/issues/">이슈 전체 목록</a>'
    elif target:
        lead = "이 이슈 페이지는 주소가 바뀌었습니다. 잠시 후 새 주소로 자동 이동합니다."
        btn = "새 주소로 이동"
        extra = '<a class="btn ghost" href="/issues/">이슈 전체 목록</a>'
    else:
        lead = ("이 이슈는 예측판 목록에서 내려갔습니다. 최신 확률과 다른 이슈는 "
                "이슈 전체 목록에서 확인하시면 됩니다. 잠시 후 자동으로 이동합니다.")
        btn = "이슈 전체 보기"
        extra = ""
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)}</title>
<meta name="robots" content="noindex,follow">
<meta name="theme-color" content="#F3F5F8">
<meta name="yp-redirect-target" content="{E(target)}">
<meta name="yp-redirect-label" content="{E(label)}">
<link rel="canonical" href="{SITE}{href}">
<meta http-equiv="refresh" content="0; url={href}">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700;800&display=swap">
<link rel="stylesheet" href="/assets/style.css?v=20261219a">
<!-- Google tag (gtag.js) — GA4 -->
<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){{dataLayer.push(arguments);}}
  gtag('js', new Date());
  gtag('config', '{GA_ID}');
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
      <a class="tab" href="/articles/">확률 리포트</a>
      <a class="tab" href="/#/talk">자유 수다방</a>
      <a class="tab" href="/#/guide">이슈 해설</a>
    </nav>
  </div>
</header>
<main class="wrap">
  <article class="page">
    <div class="page-in">
    <h1>이슈 페이지가 이동했습니다</h1>
    <p class="page-meta">{E(label) if label else "이슈 전체 목록"}</p>
    <p>{lead}</p>
    <p style="margin-top:16px;display:flex;gap:8px;flex-wrap:wrap">
      <a class="btn primary" href="{href}">{btn}</a>
      <a class="btn" href="/#/live">실시간 예측판</a>
      {extra}
    </p>
    </div>
  </article>
</main>
<script>
(function () {{
  var dest = {json.dumps(href)};
  var moved = false;
  function go() {{ if (!moved) {{ moved = true; location.replace(dest); }} }}
  try {{
    gtag("event", "issue_page_redirect", {{
      from_path: location.pathname, to_path: dest,
      event_callback: go, event_timeout: 1200
    }});
  }} catch (e) {{}}
  setTimeout(go, 1200);
}})();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# 머리말 / 꼬리말 (모든 페이지가 같은 화이트·딥네이비 톤을 쓴다)
# ---------------------------------------------------------------------------
def head(title: str, desc: str, canonical: str, og_type: str = "article",
         extra_ld: str = "", published: str = "", og_image: str = "",
         og_alt: str = "", robots: str = "index,follow,max-image-preview:large") -> str:
    # 이슈 페이지는 이슈 전용 OG 이미지(1200×630)를 미리보기 카드로 쓴다.
    if og_image:
        og_img = (
            f'<meta property="og:image" content="{E(og_image)}">\n'
            f'<meta property="og:image:width" content="1200">\n'
            f'<meta property="og:image:height" content="630">\n'
            f'<meta property="og:image:type" content="image/png">\n'
            f'<meta property="og:image:alt" content="{E(og_alt or title)}">\n'
            '<meta name="twitter:card" content="summary_large_image">\n'
            f'<meta name="twitter:image" content="{E(og_image)}">\n'
            f'<meta name="twitter:image:alt" content="{E(og_alt or title)}">'
        )
    else:
        og_img = ('<meta name="twitter:card" content="summary">')
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{E(title)}</title>
<meta name="description" content="{E(desc)}">
<link rel="canonical" href="{E(canonical)}">
<meta name="robots" content="{E(robots)}">
<meta name="author" content="예측판 운영자">
<meta name="theme-color" content="#F3F5F8">
<meta name="google-site-verification" content="ThA5brScxksH1QMuJqSvX_Ec9ifUwkPqka6uS9mI-PQ" />
<meta name="naver-site-verification" content="cc59fdda09927e7f07209eee2b067ef3844a3022" />
<meta property="og:type" content="{E(og_type)}">
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:locale" content="ko_KR">
<meta property="og:title" content="{E(title)}">
<meta property="og:description" content="{E(desc)}">
<meta property="og:url" content="{E(canonical)}">
{og_img}
<meta name="twitter:title" content="{E(title)}">
<meta name="twitter:description" content="{E(desc)}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700;800&display=swap">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/assets/style.css?v=20261219a">
<link rel="stylesheet" href="/assets/share.css?v={SHARE_VER}">
<script src="/assets/share.js?v={SHARE_VER}" defer></script>
<script src="/assets/embed.js?v=20261128emb" defer></script>
<script src="/assets/issue-live.js?v=20261203live2" defer></script>
<script src="/assets/config.js?v=20261128emb" defer></script>
<script src="/assets/issue-vote.js?v={VOTE_VER}" defer></script>
<script type="application/ld+json">
{extra_ld}
</script>
<!-- Google AdSense -->
<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={ADSENSE}" crossorigin="anonymous"></script>
<!-- Google tag (gtag.js) — GA4 -->
<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){{dataLayer.push(arguments);}}
  gtag('js', new Date());
  gtag('config', '{GA_ID}');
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
      <a class="tab" href="/articles/">확률 리포트</a>
      <a class="tab" href="/#/talk">자유 수다방</a>
      <a class="tab" href="/#/guide">이슈 해설</a>
    </nav>
    <div class="hd-right">
      <a class="btn sm" href="/issues/">이슈 전체</a>
    </div>
  </div>
</header>
"""


import subscribe_box  # noqa: E402  (주간 리포트 구독 칸 — 홈·아티클과 같은 문구, 2026-12-27)

FOOT = subscribe_box.bar("issue") + """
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
        <a href="/articles/">확률 리포트</a>
        <a href="/weekly/">주간 리포트</a>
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
      <p>© 2026 YECHEUKPAN. All rights reserved.</p>
    </div>
  </div>
</footer>

""" + subscribe_box.SCRIPTS + """</body>
</html>
"""


# ---------------------------------------------------------------------------
# 본문 조각
# ---------------------------------------------------------------------------
def short_date(day: str) -> str:
    """2026-12-09 → 12월 9일"""
    try:
        d = date.fromisoformat(day[:10])
    except ValueError:
        return day
    return f"{d.month}월 {d.day}일"


def prob_before(it: dict, key: str):
    """지금 확률에서 변동폭을 빼 그 시점 확률을 되짚는다(데이터 없으면 None)."""
    try:
        v = float(it.get("yes")) - float(it.get(key))
    except (TypeError, ValueError):
        return None
    return max(0.0, min(100.0, v))


def history_sentence(pts: list) -> str:
    """기록된 날들의 최고·최저·처음 값을 이 이슈 숫자로 한 문장에 담는다."""
    if len(pts) < 2:
        return ""
    hi = max(pts, key=lambda p: p[1])
    lo = min(pts, key=lambda p: p[1])
    first, last = pts[0], pts[-1]
    move = last[1] - first[1]
    if abs(move) < 0.05:
        way = "처음 기록과 같은 수준입니다"
    else:
        way = f"처음 기록보다 {num1(abs(move))}%p {'높습니다' if move > 0 else '낮습니다'}"
    if abs(hi[1] - lo[1]) < 0.05:
        return (f"{short_date(first[0])}부터 {len(pts)}일 동안 기록한 값이 모두 {num1(hi[1])}%로, "
                "기록 기간 내내 움직이지 않았습니다.")
    return (f"{short_date(first[0])}부터 {len(pts)}일 동안 가장 높았던 날은 {short_date(hi[0])} {num1(hi[1])}%, "
            f"가장 낮았던 날은 {short_date(lo[0])} {num1(lo[1])}%였고, 마지막 기록은 {way}.")


def history_rows(pts: list, limit: int = 10) -> str:
    """최근 기록을 최신순 표 행으로. 전날 대비 변화도 글자로 붙인다."""
    rows = []
    recent = pts[-(limit + 1):]
    for i in range(len(recent) - 1, -1, -1):
        day, v = recent[i]
        if i == 0 and len(recent) > limit:
            break
        diff = "" if i == 0 else delta_txt(v - recent[i - 1][1])
        rows.append(f"<tr><th>{E(short_date(day))}</th><td>{num1(v)}%</td><td>{E(diff) or '—'}</td></tr>")
    return "".join(rows)


def flow_section(it: dict, pts: list, asof: str = "") -> str:
    """'확률 흐름' — 지금·24시간 전·1주 전·1달 전 + 예측판이 남긴 하루 기록."""
    yes = float(it.get("yes") or 0)
    cells = [("지금", yes)]
    for lab, k in (("24시간 전", "change_24h"), ("1주 전", "change_1w"), ("1달 전", "change_1m")):
        cells.append((lab, prob_before(it, k)))
    head_row = "".join(f"<th>{E(lab)}</th>" for lab, _ in cells)
    val_row = "".join(f"<td>{num1(v) + '%' if v is not None else '—'}</td>" for _, v in cells)
    dl = days_left(it.get("end_date", ""))
    deadline = f"마감은 {E(end_kr(it.get('end_date', '')))}" + (f"({E(dl)})" if dl else "") + "입니다."
    sent = history_sentence(pts)
    rec = ""
    if len(pts) >= 2:
        rec = f"""
        <table class="ip-hist">
          <caption>예측판 하루 기록 (그날 마지막 값, 최근 {min(len(pts), 10)}일)</caption>
          <thead><tr><th>날짜</th><th>시장이 본 확률</th><th>전날 대비</th></tr></thead>
          <tbody>{history_rows(pts)}</tbody>
        </table>"""
    return f"""
      <section class="ip-sec" id="flow">
        <h2>확률 흐름</h2>
        <table class="ip-flow">
          <caption>시장이 본 확률 — 지금과 이전 시점</caption>
          <thead><tr>{head_row}</tr></thead>
          <tbody><tr>{val_row}</tr></tbody>
        </table>
        <p>{E(sent) + ' ' if sent else ''}{deadline}</p>{rec}
        <p class="ip-small ip-src">출처 · {E(SL.label(source_of(it)))} · 지금 값은 {E(asof or '최근 수집')} 기준이고,
          하루 기록은 예측판이 날마다 남긴 그날 마지막 저장값입니다. <a href="/about.html">숫자 읽는 법</a></p>
      </section>
"""



# ---------------------------------------------------------------------------
# 유저 투표 — 정적 HTML 초기 문구(2026-12-21)
#   예전에는 '불러오는 중…'만 들어 있어 크롤러에게는 빈 칸으로 보였다.
#   마지막으로 받아 둔 집계(data/vote_tally.json)로 문장을 미리 채우고,
#   브라우저에서는 assets/issue-vote.js 가 실시간 값으로 덮어쓴다.
# ---------------------------------------------------------------------------
VOTE_TALLY_PATH = ROOT / "data" / "vote_tally.json"
VOTE_JUDGE_MIN = 30          # scripts/build_weekly.py 의 판정 기준과 같다
_VOTE_TALLY: dict | None = None


def _vote_tally() -> dict:
    global _VOTE_TALLY
    if _VOTE_TALLY is None:
        try:
            _VOTE_TALLY = json.loads(VOTE_TALLY_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 — 파일이 없거나 깨져도 페이지는 만든다
            _VOTE_TALLY = {}
    return _VOTE_TALLY


def vote_static(key: str) -> tuple[str, str]:
    """(상태 배지 HTML, 안내 문장) — 정적 HTML 에 들어가는 투표 초기 문구."""
    t = _vote_tally().get(str(key)) or {}
    try:
        y, n = int(t.get("yes") or 0), int(t.get("no") or 0)
    except (TypeError, ValueError):
        y, n = 0, 0
    tot = y + n
    if not tot:
        st = '<span class="emp">아직 0명 · 첫 투표를 남겨 보세요</span>'
        msg = (f"아직 이 질문에 투표한 방문자가 없습니다. 가입 없이 한 번 누르면 끝이며, {VOTE_JUDGE_MIN}표가 모이면 "
               "주간 리포트에서 위 시장 확률과 나란히 비교합니다.")
        return st, msg
    yp = round(y / tot * 100)
    st = (f'<span class="y">YES {yp}%</span> · <span class="n">NO {100 - yp}%</span> '
          f'<span class="c">({tot}명)</span>')
    if tot < VOTE_JUDGE_MIN:
        msg = (f"지금까지 {tot}명이 투표했습니다(YES {y} · NO {n}). {VOTE_JUDGE_MIN}표가 모이기 전까지는 "
               "표본이 작아 시장 확률과의 차이를 판정하지 않습니다. 가입 없이 한 번 누르면 끝입니다.")
    else:
        msg = (f"지금까지 {tot}명이 투표했습니다(YES {y} · NO {n}). 위 시장 확률과의 차이는 "
               "주간 리포트에서 표본오차와 함께 비교합니다.")
    return st, msg


def summary_line(it: dict) -> str:
    """페이지 첫머리에 놓는 한 줄 요약(검색 결과 스니펫·본문 도입부 공용)."""
    yes = float(it.get("yes") or 0)
    title = pretty_title(it.get("title", "")).rstrip("?")
    if yes >= 85:
        tone = "시장 참가자 대다수가 사실상 기정사실로 보고 있는 구간입니다"
    elif yes >= 65:
        tone = "가능성 쪽으로 기울었지만 반대 여지도 남아 있는 구간입니다"
    elif yes >= 35:
        tone = "찬반이 팽팽해 방향을 단정하기 어려운 구간입니다"
    elif yes >= 15:
        tone = "가능성은 낮게 보지만 변수는 남아 있는 구간입니다"
    else:
        tone = "시장은 사실상 어렵다고 보고 있는 구간입니다"
    return (f"<strong>{E(title)}</strong> — 시장이 본 확률은 "
            f"<strong data-live-pct>{num1(yes)}%</strong>로, {tone}. "
            f"24시간 <span data-live-d24t>{delta_txt(it.get('change_24h'))}</span>, "
            f"마감 {E(end_kr(it.get('end_date', '')))}.")


def issue_card_row(it: dict, slug: str) -> str:
    cls = delta_cls(it.get("change_24h"))
    return (
        f'<li><a href="/issues/{slug}.html">'
        f'<span class="ip-r-t">{E(pretty_title(it.get("title", "")))}</span>'
        f'<span class="ip-r-v">{src_tag(it)} {num1(it.get("yes"))}%'
        f'<i class="{cls}">{delta_txt(it.get("change_24h"))}</i></span>'
        f'</a></li>'
    )


# ---------------------------------------------------------------------------
# 퍼가는 확률 카드(임베드) — /embed.html?id={slug}
# ---------------------------------------------------------------------------
def share_bar(title: str, text: str, url: str, kind: str = "issue",
              ident: str = "", label: str = "이 확률 페이지 퍼가기") -> str:
    """[data-share-bar] 한 벌 — 실제 복사·공유는 assets/share.js 가 처리한다."""
    return f"""      <div class="sh-bar" data-share-bar data-share-kind="{E(kind)}" data-share-id="{E(ident)}"
           data-share-title="{E(title)}" data-share-text="{E(text)}" data-share-url="{E(url)}"
           role="group" aria-label="{E(label)}">
        <span class="sh-lb">{E(label)}</span>
        <button class="btn primary sm" type="button" data-share="summary">톡방에 요약+링크 복사</button>
        <button class="btn sm" type="button" data-share="link">링크 복사</button>
        <button class="btn sm" type="button" data-share="native">공유하기</button>
        <button class="btn sm" type="button" data-share="x">X에 공유</button>
      </div>"""


def embed_snippet(slug: str, title: str) -> str:
    """블로그에 붙일 <iframe> 한 줄. 높이는 180px 고정, 너비는 넣는 곳에 맞춘다."""
    alt = f"{pretty_title(title)} — 예측판 확률 카드"
    return (
        f'<iframe src="{SITE}/embed.html?id={slug}" width="100%" height="180" '
        'style="max-width:520px;border:0;overflow:hidden" '
        f'title="{E(alt)}" loading="lazy" scrolling="no"></iframe>'
    )


def embed_section(it: dict, slug: str) -> str:
    """이슈 상세 페이지의 '퍼가기' 박스 — 미리보기 + 복사할 코드 + 복사 버튼."""
    title = pretty_title(it.get("title", ""))
    code = embed_snippet(slug, title)
    cid = f"emb-code-{slug}"
    return f"""
      <section class="ip-sec" id="share">
        <h2>이 확률 카드 퍼가기 <span class="ip-cnt">임베드</span></h2>
        <div class="emb-box">
          <div class="emb-prev">
            <iframe src="/embed.html?id={E(slug)}" width="100%" height="180"
                    title="퍼가기 카드 미리보기" loading="lazy" scrolling="no"></iframe>
          </div>
          <p class="emb-desc">아래 코드를 블로그에 붙이면 이 확률 카드가 보입니다.</p>
          <pre class="emb-code" id="{E(cid)}">{html.escape(code)}</pre>
          <p class="emb-actions">
            <button class="btn primary sm" type="button" data-copy-embed="{E(cid)}">임베드 코드 복사</button>
            <a class="btn sm" href="/embed.html?id={E(slug)}" target="_blank" rel="noopener">카드만 열어 보기 ↗</a>
          </p>
        </div>
      </section>
"""


def _rotate(lst: list, key: str, pool: int = 8) -> list:
    """거래량 상위 pool개 안에서 이슈 key 로 시작점을 돌린다(형제 페이지끼리 목록이 똑같지 않게)."""
    top, rest = lst[:pool], lst[pool:]
    if not top:
        return lst
    off = sum(ord(c) for c in str(key)) % len(top)
    return top[off:] + top[:off] + rest


def related_pick(items: list, cur: dict, same_cat: int = 3, other_cat: int = 3,
                 exclude: set | None = None):
    """같은 카테고리 우선 + 다른 카테고리에서 거래량 순으로 내부 링크 후보를 고른다.
    exclude(같은 묶음 이슈)는 묶음 문단·묶음 페이지에서 이미 이어지므로 뺀다."""
    exclude = exclude or set()
    rest = [x for x in items if x.get("key") != cur.get("key") and x.get("key") not in exclude]
    same = [x for x in rest if x.get("category") == cur.get("category")]
    same.sort(key=lambda x: -(float(x.get("volume_24h") or 0)))
    others = [x for x in rest if x.get("category") != cur.get("category")]
    others.sort(key=lambda x: -(float(x.get("volume_24h") or 0)))
    same, others = _rotate(same, cur.get("key")), _rotate(others, cur.get("key"))
    picked, seen = [], set()
    for group, limit in ((same, same_cat), (others, other_cat)):
        n = 0
        for x in group:
            if n >= limit:
                break
            k = x.get("key")
            if k in seen:
                continue
            seen.add(k)
            picked.append(x)
            n += 1
    return same[:same_cat], [x for x in picked if x.get("category") != cur.get("category")]


# ---------------------------------------------------------------------------
# 이슈 상세 페이지
# ---------------------------------------------------------------------------
def twin_section(it: dict, twins: list, data: dict) -> str:
    """같은 질문, 다른 출처 — 대표 이슈 페이지에 합친 질문을 출처별로 나란히 보여 준다."""
    if not twins:
        return ""
    asof = data.get("updated_label") or ""
    rows = []
    for x in [it] + twins:
        rows.append(
            f'<tr><th>{E(pretty_title(x.get("title", "")))}'
            f'<br><small lang="en">{E(x.get("question") or "")}</small></th>'
            f'<td>{num1(x.get("yes"))}%</td><td>{E(delta_txt(x.get("change_24h")))}</td>'
            f'<td>{src_tag(x)} {E(SL.label(source_of(x)))} · {E(SL.fresh(source_of(x)))} · {E(asof)} 기준</td></tr>')
    try:
        gap = abs(float(it.get("yes") or 0) - float(twins[0].get("yes") or 0))
        gap_txt = (f"두 출처에서 시장이 본 확률 차이는 {num1(gap)}%p입니다. 같은 질문이라도 참가자와 갱신 주기가 달라 "
                   "값이 조금씩 다를 수 있으므로, 차이가 크게 벌어질 때는 기준 시각을 먼저 확인해 주세요.")
    except (TypeError, ValueError):
        gap_txt = ""
    return f"""
      <section class="ip-sec" id="same-question">
        <h2>같은 질문, 다른 출처</h2>
        <p>같은 질문을 다른 공개 예측 데이터도 따로 집계하고 있어, 페이지를 둘로 나누지 않고 이 페이지에서 함께 보여 줍니다.</p>
        <div class="ref-wrap">
        <table class="ip-hist ip-group">
          <caption>같은 질문, 출처별로 시장이 본 확률</caption>
          <thead><tr><th>질문</th><th>시장이 본 확률</th><th>24시간</th><th>출처 · 기준 시각</th></tr></thead>
          <tbody>{"".join(rows)}</tbody>
        </table>
        </div>
        {f'<p>{E(gap_txt)}</p>' if gap_txt else ''}
        <p class="ip-small">합친 질문의 예전 주소는 이 페이지로 자동 이동합니다. 투표는 이 페이지의 질문 하나로 모읍니다.</p>
      </section>"""


def render_issue(it: dict, items: list, data: dict, slug_map: dict, hist: dict | None = None,
                 fam_groups: dict | None = None, rep: bool = False,
                 noindex: bool = False, twins: list | None = None) -> str:
    slug = slug_map[it["key"]]
    cat = it.get("category", "")
    cat_label = CAT_LABEL.get(cat, "기타")
    cat_icon = CAT_ICON.get(cat, "")
    title = pretty_title(it.get("title", ""))
    yes, no = float(it.get("yes") or 0), float(it.get("no") or 0)
    canonical = f"{SITE}/issues/{slug}.html"
    # OG 이미지는 확률·기준 시각이 바뀌면 내용도 바뀐다. URL 끝에 버전을 붙여 두면
    # SNS가 같은 URL의 옛 이미지를 캐시해 본문과 다른 숫자를 보여 주는 일이 없다.
    og_stamp = re.sub(r"[^0-9]", "", data.get("updated_at") or "")[:12]
    og_url = f"{SITE}/og/{slug}.png?v={og_stamp or num1(yes)}"
    updated_day = (data.get("updated_at") or "")[:10]

    # 검색형 제목(2026-12-24) — '2027년 1월 FOMC 금리 인상 확률 87.5% | 예측판'
    page_title = f"{issue_slugs.search_title(it) or title} {num1(yes)}% | 예측판"
    d24, d1w, d1m = it.get("change_24h"), it.get("change_1w"), it.get("change_1m")
    desc = (
        f"{title.rstrip('?').strip()}에 대해 시장 참여자들이 매긴 확률은 현재 {num1(yes)}%입니다. "
        "최근 변화와 배경을 한국어로 해설합니다."
    )

    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebPage",
                "@id": canonical,
                "url": canonical,
                "name": page_title,
                "headline": title,
                "description": desc,
                "inLanguage": "ko-KR",
                "dateModified": data.get("updated_at") or "",
                "author": {"@type": "Organization", "name": "예측판 운영자", "url": SITE + "/about.html"},
                "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": SITE + "/"},
                "publisher": {"@type": "Organization", "name": "YECHEUKPAN", "url": SITE + "/"},
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "예측판", "item": SITE + "/"},
                    {"@type": "ListItem", "position": 2, "name": "이슈 전체", "item": SITE + "/issues/"},
                    {"@type": "ListItem", "position": 3, "name": title, "item": canonical},
                ],
            },
        ],
    }

    fam = FAM.family_of(it)
    members = (fam_groups or {}).get(fam) or []
    fam_keys = {m["key"] for m in members}
    # 이 페이지로 합친 질문(같은 질문, 다른 출처)은 관련 목록에 다시 걸지 않는다.
    merged_here = {x["key"] for x in items if x.get("key") != it.get("key") and slug_map.get(x.get("key")) == slug}
    same, others = related_pick(items, it, exclude=fam_keys | merged_here)
    same_html = "\n        ".join(
        issue_card_row(x, slug_map[x["key"]]) for x in same if x["key"] in slug_map
    ) or "<li>해당 카테고리에 다른 이슈가 없습니다.</li>"
    other_html = "\n        ".join(
        issue_card_row(x, slug_map[x["key"]]) for x in others if x["key"] in slug_map
    ) or "<li>다른 카테고리 이슈를 준비 중입니다.</li>"

    dl = days_left(it.get("end_date", ""))

    # 머리 확률은 퍼가기 카드(/embed.html)·홈과 같은 방식(Polymarket 1분 라이브)으로
    # 브라우저에서 갱신한다. Kalshi 는 교차 출처 요청이 막혀 저장값을 그대로 쓴다.
    live_attr = ""
    if source_of(it) == "Polymarket":
        for attr, value in (("mid", it.get("mid")), ("cond", it.get("condition_id")), ("slug", it.get("slug"))):
            if value:
                live_attr = (f' data-live-src="live" data-live-{attr}="{E(str(value))}"')
                break

    pts = issue_history.points(hist or {}, it["key"])
    src = source_of(it)

    # 이슈 배경 · 관전 포인트 — 큐레이션 문장이 없으면 이 이슈 숫자로 쓴다
    #   (자동 선정 이슈마다 같은 안내문이 붙어 페이지끼리 거의 같아지는 것을 막는다)
    explain = it.get("explain") or ""
    if FAM.is_generic(explain, FAM.GENERIC_EXPLAIN):
        explain = FAM.data_background(it, SL.label(src))
    watch = it.get("watch") or ""
    if FAM.is_generic(watch, FAM.GENERIC_WATCH):
        watch = FAM.data_watch(it, pts)
    watch_sec = (f"""
      <section class="ip-sec">
        <h2>관전 포인트</h2>
        <p>{E(watch)}</p>
      </section>""" if watch else "")
    kind_label, kind_text = FAM.question_kind(it)
    auto_tag = '<span>자동 선정 이슈</span>' if it.get("auto") else ""

    # ------------------------------------------------------------------
    # 대표 이슈 심층 보강 (2026-12-19)
    #   질문 배경 확장 · 판정 기준 해설 · 최근 확률 변화 코멘트 · 자주 묻는 질문 · 아티클 역링크
    # ------------------------------------------------------------------
    depth_background = ""
    depth_verdict = ""
    depth_recent = ""
    depth_faq = ""
    if rep:
        fb = DEPTH.family_background(fam)
        if fb:
            depth_background = f"\n        <p>{E(fb)}</p>"
        kg = DEPTH.kind_guide(kind_label, kind_text)
        depth_verdict = f"""
      <section class="ip-sec" id="settlement">
        <h2>판정 기준 해설 — {E(kind_label or '원문 질문 기준')}</h2>
        <p>{E(kg)}</p>
        <p class="ip-small">판정은 원문 질문에 적힌 기관·시점·기준을 따릅니다. 예측판은 확률을 정리할 뿐 결과를 판정하지 않습니다.</p>
      </section>"""
        latest_art = (articles_by_issue().get(str(it.get("key"))) or [None])[0]
        rc = DEPTH.recent_comment_with_article(it, pts, latest_art)
        depth_recent = f"""
      <section class="ip-sec" id="recent">
        <h2>최근 확률 변화 — 숫자가 움직인 이유 읽기</h2>
        <p>{E(rc)}</p>
        <p class="ip-small">이 문단은 예측판의 하루 기록과 현재 변동값만으로 만든 요약입니다. 특정 뉴스를 확률 변동의 유일한 원인으로 단정하지 않습니다.</p>
      </section>"""
        qa = DEPTH.faq(it, kind_label, kind_text, end_kr(it.get("end_date", "")))
        qa_html = "\n          ".join(
            f'<p class="faq-q">{E(q)}</p>\n          <p class="faq-a">{E(a)}</p>' for q, a in qa)
        depth_faq = f"""
      <section class="ip-sec" id="faq">
        <h2>자주 묻는 질문</h2>
        <div class="ip-faq">
          {qa_html}
        </div>
      </section>"""

    robots_doc = "noindex,follow" if noindex else "index,follow,max-image-preview:large"

    # 같은 묶음(가족) 문단 — 이 질문이 묶음 안에서 어디쯤인지 이 이슈 숫자로
    fam_sec = ""
    if members:
        fid = fam
        fam_sec = f"""
      <section class="ip-sec" id="family">
        <h2>같은 주제의 다른 질문과 비교</h2>
        <p>{E(FAM.compare_sentence(it, members))}</p>
        <p><a href="/issues/{FAM.group_slug(fid)}.html">{E(FAM.FAMILY_BY_ID[fid][2])} — 질문 {len(members)}개를 한 표로 보기 →</a></p>
      </section>"""

    # 주제와 같이 움직이는 참고 자산(코인·국내주·미국주) — 투자 권유 아님 표
    #   같은 묶음 이슈는 묶음 페이지에 표를 한 번만 싣고, 여기서는 한 줄로 잇는다.
    ref_section = ""
    if members:
        ref_section = f"""
      <section class="ip-sec" id="ref-assets">
        <h2>참고 자산 <span class="ref-badge">투자 권유 아님</span></h2>
        <p>같은 뉴스에 함께 반응하는 코인·국내주·미국주 표는
          <a href="/issues/{FAM.group_slug(fam)}.html#ref-assets">{E(FAM.FAMILY_BY_ID[fam][2])}</a>에 모아 두었습니다.</p>
      </section>"""
    elif asset_refs is not None:
        ref_text = " ".join(str(it.get(k) or "") for k in
                            ("title", "question", "event_title", "explain", "watch"))
        ref_section = asset_refs.render(ref_text, cat, title=title)

    fresh = FRESH_TXT.get(src, SL.fresh(src))
    fresh_cls = SL.cls(src)
    reports_sec = reports_section(it)

    # 아티클 역링크 — 대표 이슈는 직접 연결된 아티클이 없어도 같은 분야 최신 리포트를 잇는다
    if not reports_sec and rep:
        same_cat = [a for a in (articles_lib.articles() if articles_lib is not None else [])
                    if a.get("category") == cat][:3]
        if same_cat:
            rows = "\n".join(
                f'        <li><a href="/articles/{E(a["slug"])}.html">'
                f'<span class="ip-r-t">{E(a.get("title") or "")}</span>'
                f'<span class="ip-r-v"><span class="art-tag">{E(CAT_LABEL.get(a.get("category"), "리포트"))}</span> '
                f'{E(str(a.get("published") or ""))}</span></a></li>'
                for a in same_cat)
            reports_sec = f"""      <section class="ip-sec" id="reports">
        <h2>같은 분야 최신 확률 리포트</h2>
        <ul class="ip-related">
{rows}
        </ul>
        <p class="ip-small">이 이슈가 속한 분야의 최신 해설입니다. <a href="/articles/">확률 리포트 전체 보기 →</a></p>
      </section>"""

    # 퍼가기 바 — 확률 숫자와 24시간 변동을 그대로 요약해 복사한다.
    share_txt = f"시장이 본 확률 {num1(yes)}%"
    if d24 is not None:
        share_txt += f" · 24시간 {delta_txt(d24)}"
    sh_bar = share_bar(title, share_txt, canonical, ident=slug)

    vote_st, vote_msg = vote_static(it["key"])
    body = f"""
<main class="wrap">
  <nav class="ip-crumb" aria-label="페이지 위치">
    <a href="/">예측판 홈</a><span aria-hidden="true">›</span><a href="/issues/">이슈 전체</a>
    <span aria-hidden="true">›</span><em>{E(cat_label)}</em>
  </nav>

  <article class="page ip-page">
    <div class="page-in">

      <header class="ip-head">
        <span class="ctag {E(cat)}">{cat_icon} {E(cat_label)}</span>
        {src_tag(it)}
        <h1>{E(title)}</h1>
        <p class="ip-meta-line">
          <span>마감 <b>{E(end_kr(it.get("end_date", "")))}</b>{f' · {E(dl)}' if dl else ''}</span>
          <span>데이터 기준 <b data-live-basis>{E(data.get("updated_label") or "")}</b></span>
          <span>출처 <b>{E(SL.label(src))}</b> · {E(fresh)}</span>
          {auto_tag}
        </p>
      </header>

      <div class="ip-prob"{live_attr}>
        <div class="ip-prob-main">
          <span class="ip-lb">🌐 시장이 본 확률</span>
          <span class="fresh-tag {fresh_cls}" data-live-fresh>{E(fresh)}</span>
          <div class="ip-num"><span data-live-yes>{num1(yes)}</span><small>%</small></div>
          <span class="ip-no">NO <b data-live-no>{num1(no)}%</b></span>
        </div>
        <div class="ip-prob-side">
          <span class="gauge ip-gauge" data-live-gauge><i style="width:{max(2, min(100, yes)):.1f}%"></i></span>
          <ul class="ip-deltas">
            <li><span>24시간</span><b class="{delta_cls(d24)}" data-live-d24>{delta_txt(d24)}</b></li>
            <li><span>1주</span><b class="{delta_cls(d1w)}">{delta_txt(d1w)}</b></li>
            <li><span>1개월</span><b class="{delta_cls(d1m)}">{delta_txt(d1m)}</b></li>
          </ul>
        </div>
      </div>

      <p class="ip-summary">{summary_line(it)}</p>

      <section class="ip-vote" data-yp-vote="{E(str(it["key"]))}" aria-labelledby="ip-vote-t">
        <div class="vote-hd">
          <h2 id="ip-vote-t" class="src-lb user">🇰🇷 예측판 유저 투표 — 당신의 판단은?</h2>
          <span class="st" data-yp-vote-st>{vote_st}</span>
        </div>
        <div class="vote-row" role="group" aria-label="예측판 유저 투표">
          <button type="button" class="vbtn yes" data-choice="yes" aria-pressed="false">👍 YES 간다</button>
          <button type="button" class="vbtn no" data-choice="no" aria-pressed="false">👎 NO 꺾인다</button>
        </div>
        <p class="ip-small" data-yp-vote-msg>{E(vote_msg)}</p>
      </section>

{sh_bar}

{flow_section(it, pts, data.get("updated_label") or "")}
{twin_section(it, twins or [], data)}

      <section class="ip-sec">
        <h2>이슈 배경</h2>
        <p>{E(explain or "공개 마켓 데이터를 바탕으로 정리한 이슈입니다.")}</p>{depth_background}
      </section>
{watch_sec}
{fam_sec}

      <section class="ip-sec">
        <h2>원문 질문 · 판정 기준</h2>
        <blockquote class="ip-quote">
          <p lang="en">{E(it.get("question") or "")}</p>
          {f'<p class="ip-opt">선택지 · {E(it.get("option"))}</p>' if it.get("option") else ''}
        </blockquote>
        {f'<p><b>판정 방식 · {E(kind_label)}</b> — {E(kind_text)}</p>' if kind_label else ''}
      </section>
{depth_verdict}
{depth_recent}

{ref_section}

{reports_sec}

{depth_faq}

{embed_section(it, slug)}

      <section class="ip-sec">
        <h2>{E(cat_label)} 다른 이슈</h2>
        <ul class="ip-related">
        {same_html}
        </ul>
      </section>

      <section class="ip-sec">
        <h2>함께 보면 좋은 이슈</h2>
        <ul class="ip-related">
        {other_html}
        </ul>
        <p class="ip-small ip-src">목록의 확률 출처 · {E(SL.label())} · {E(data.get("updated_label") or "")} 기준 저장값
          (해외 1분 표시는 1분마다, 해외 2시간 표시는 2시간마다 갱신되는 항목입니다).</p>
      </section>

      <div class="ip-note">
        <p>정보 제공용 페이지이며 베팅·거래 기능이나 외부 시장 링크는 없습니다. 본문 수치는
          {E(data.get("updated_label") or "")} 기준입니다. <a href="/disclaimer.html">면책 고지</a></p>
        <p>운영 예측판 편집부(운영자) · 최종 수정 {E(updated_day or "—")} · 편집 원칙과 정정 이력은
          <a href="/about.html">서비스 소개</a>에 있습니다.</p>
      </div>

      <p class="ip-actions">
        <a class="btn primary" href="/#/live">홈에서 다른 이슈 보기</a>
        <a class="btn" href="/articles/">확률 리포트 전체</a>
        <a class="btn ghost" href="/issues/">이슈 전체 목록</a>
      </p>

    </div>
  </article>
</main>
"""
    return head(page_title, desc, canonical, "article",
                json.dumps(ld, ensure_ascii=False, indent=2),
                og_image=og_url, og_alt=f"{title} — 시장이 본 확률 {num1(yes)}%",
                robots=robots_doc) + body + FOOT


# ---------------------------------------------------------------------------
# 마감된 이슈 — 목록에서 빠진 뒤에도 기록이 남은 이슈는 '마감 기록' 페이지로 남긴다
# ---------------------------------------------------------------------------
ENDED_MIN_POINTS = 5      # 하루 기록이 이만큼 쌓인 이슈만 페이지로 만든다(얇은 페이지 방지)


def ended_issues(hist: dict, live_keys: set, taken: set) -> list:
    """(key, slug, entry) 목록 — 목록에 없고, 마감일이 지났고, 자동 선정이 아니며, 기록이 충분한 이슈."""
    today = date.today().isoformat()
    out = []
    for key, ent in (hist.get("items") or {}).items():
        meta = ent.get("meta") or {}
        if key in live_keys or meta.get("auto"):
            continue
        end = (meta.get("end_date") or "")[:10]
        if not end or end >= today:
            continue
        if len(ent.get("points") or []) < ENDED_MIN_POINTS:
            continue
        if blocked_reason(meta.get("title", ""), meta.get("question", ""), ""):
            continue
        slug = ent.get("slug") or slug_of({"key": key})
        if slug in taken:
            continue
        taken.add(slug)
        out.append((key, slug, ent))
    out.sort(key=lambda r: ((r[2].get("meta") or {}).get("end_date") or ""), reverse=True)
    return out


def last_price_note(v: float) -> str:
    """마지막 기록 값을 글로 — 판정이 아니라 마감 직전 시장 가격이라는 점을 분명히 한다."""
    if v >= 95:
        return "마지막 기록에서 시장은 YES 쪽을 거의 확실하게 보고 있었습니다"
    if v <= 5:
        return "마지막 기록에서 시장은 NO 쪽을 거의 확실하게 보고 있었습니다"
    return "마지막 기록 시점까지도 시장의 판단이 한쪽으로 정해지지 않았습니다"


def render_ended(key: str, slug: str, ent: dict, items: list, slug_map: dict, data: dict,
                 noindex: bool = False) -> str:
    meta = ent.get("meta") or {}
    it = dict(meta, key=key)
    pts = ent.get("points") or []
    title = pretty_title(meta.get("title", "")) or "마감된 이슈"
    cat = meta.get("category", "")
    cat_label = CAT_LABEL.get(cat, "기타")
    canonical = f"{SITE}/issues/{slug}.html"
    first, last = pts[0], pts[-1]
    page_title = f"{title} — 마감 기록 | 예측판"
    desc = (f"{title.rstrip('?').strip()} 이슈는 {end_kr(meta.get('end_date', ''))}에 마감됐습니다. "
            f"예측판이 {short_date(first[0])}부터 {len(pts)}일 동안 기록한 시장 확률 흐름을 정리했습니다.")
    ld = {
        "@context": "https://schema.org",
        "@type": "WebPage", "@id": canonical, "url": canonical, "name": page_title,
        "headline": title, "description": desc, "inLanguage": "ko-KR",
        "dateModified": data.get("updated_at") or "",
        "author": {"@type": "Organization", "name": "예측판 운영자", "url": SITE + "/about.html"},
        "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": SITE + "/"},
    }
    same = [x for x in items if x.get("category") == cat and x["key"] in slug_map][:6]
    same_html = "\n        ".join(issue_card_row(x, slug_map[x["key"]]) for x in same) \
        or "<li>같은 분야의 진행 중인 이슈가 없습니다.</li>"
    body = f"""
<main class="wrap">
  <nav class="ip-crumb" aria-label="페이지 위치">
    <a href="/">예측판 홈</a><span aria-hidden="true">›</span><a href="/issues/">이슈 전체</a>
    <span aria-hidden="true">›</span><em>마감 기록</em>
  </nav>

  <article class="page ip-page">
    <div class="page-in">
      <header class="ip-head">
        <span class="ctag {E(cat)}">{CAT_ICON.get(cat, "")} {E(cat_label)}</span>
        <span class="src-tag">마감</span>
        <h1>{E(title)}</h1>
        <p class="ip-meta-line">
          <span>마감 <b>{E(end_kr(meta.get("end_date", "")))}</b></span>
          <span>기록 <b>{E(short_date(first[0]))} ~ {E(short_date(last[0]))} · {len(pts)}일</b></span>
        </p>
      </header>

      <p class="ip-summary">마지막 기록({E(short_date(last[0]))})에 시장이 본 확률은 <strong>{num1(last[1])}%</strong>였습니다.
        {E(last_price_note(float(last[1])))}. 실제 결과는 원문 시장의 판정을 따르며, 예측판은 결과를 판정하지 않습니다.</p>

      <section class="ip-sec">
        <h2>확률 기록</h2>
        <p>{E(history_sentence(pts))}</p>
        <table class="ip-hist">
          <caption>예측판 하루 기록 (그날 마지막 값, 최근 {min(len(pts), 10)}일)</caption>
          <thead><tr><th>날짜</th><th>시장이 본 확률</th><th>전날 대비</th></tr></thead>
          <tbody>{history_rows(pts)}</tbody>
        </table>
      </section>

      <section class="ip-sec">
        <h2>이슈 배경</h2>
        <p>{E(meta.get("explain") or "공개 마켓 데이터를 바탕으로 정리한 이슈입니다.")}</p>
        {f'<p>{E(meta.get("watch"))}</p>' if meta.get("watch") else ''}
      </section>

      <section class="ip-sec">
        <h2>원문 질문</h2>
        <blockquote class="ip-quote">
          <p lang="en">{E(meta.get("question") or "")}</p>
          {f'<p class="ip-opt">선택지 · {E(meta.get("option"))}</p>' if meta.get("option") else ''}
        </blockquote>
      </section>

      <section class="ip-sec">
        <h2>{E(cat_label)} 진행 중인 이슈</h2>
        <ul class="ip-related">
        {same_html}
        </ul>
      </section>

      <div class="ip-note">
        <p>정보 제공용 기록이며 베팅·거래 기능이나 외부 시장 링크는 없습니다. <a href="/disclaimer.html">면책 고지</a></p>
      </div>

      <p class="ip-actions">
        <a class="btn primary" href="/issues/">이슈 전체 목록</a>
        <a class="btn" href="/#/live">홈에서 진행 중인 확률 보기</a>
      </p>
    </div>
  </article>
</main>
"""
    return head(page_title, desc, canonical, "article", json.dumps(ld, ensure_ascii=False, indent=2),
                robots=("noindex,follow" if noindex else "index,follow,max-image-preview:large")) + body + FOOT


# ---------------------------------------------------------------------------
# 같은 주제 묶음 페이지(/issues/group-*.html) — 비슷한 질문을 한 표로
# ---------------------------------------------------------------------------
def group_observations(members: list, today: str = "") -> list:
    """묶음 전체를 보고 이 묶음 숫자로만 쓴 관찰 문장 몇 개."""
    out = []
    ranked = sorted(members, key=lambda m: -(float(m.get("yes") or 0)))
    hi, lo = ranked[0], ranked[-1]
    out.append(f"시장이 본 확률이 가장 높은 질문은 '{pretty_title(hi.get('title', '')).rstrip('?')}' {num1(hi.get('yes'))}%, "
               f"가장 낮은 질문은 '{pretty_title(lo.get('title', '')).rstrip('?')}' {num1(lo.get('yes'))}%입니다.")
    movers = [m for m in members if m.get("change_24h") is not None]
    if movers:
        mv = max(movers, key=lambda m: abs(float(m.get("change_24h") or 0)))
        if abs(float(mv.get("change_24h") or 0)) >= 1:
            t = pretty_title(mv.get('title', '')).rstrip('?')
            out.append(f"최근 24시간 동안 가장 크게 움직인 질문은 '{t}'{FAM.josa(t, '으로', '로')} "
                       f"{delta_txt(mv.get('change_24h'))}입니다.")
    # 같은 기준선을 두 출처가 함께 다루는 경우 — 출처 간 차이
    seen = set()
    for a in members:
        for b in members:
            if a["key"] >= b["key"] or (a["key"], b["key"]) in seen:
                continue
            ta, tb = FAM.threshold(a), FAM.threshold(b)
            if ta is None or tb is None or abs(ta - tb) > 1e-6 or FAM.asset_of(a) != FAM.asset_of(b):
                continue
            if source_of(a) == source_of(b) or str(a.get("end_date"))[:7] != str(b.get("end_date"))[:7]:
                continue
            seen.add((a["key"], b["key"]))
            gap = abs(float(a.get("yes") or 0) - float(b.get("yes") or 0))
            ta_, tb_ = pretty_title(a.get('title', '')).rstrip('?'), pretty_title(b.get('title', '')).rstrip('?')
            out.append(f"'{ta_}'{FAM.josa(ta_, '과', '와')} '{tb_}'{FAM.josa(tb_, '은', '는')} "
                       f"거의 같은 질문인데 출처에 따라 {num1(gap)}%p 차이가 납니다.")
    # 같은 자산·같은 방향(도달형)의 기준선 사다리
    touch = [m for m in members if FAM.question_kind(m)[0] == "도달형" and FAM.threshold(m) is not None]
    by_asset: dict = {}
    for m in touch:
        by_asset.setdefault(FAM.asset_of(m) or "기타", []).append(m)
    for asset, ms in by_asset.items():
        if len(ms) < 2:
            continue
        ms.sort(key=lambda m: -float(FAM.threshold(m) or 0))
        steps = " → ".join(f"${FAM.threshold(m):,.0f} {num1(m.get('yes'))}%" for m in ms)
        out.append(f"{'비트코인' if asset == 'BTC' else '이더리움' if asset == 'ETH' else asset} 도달형 질문을 기준선 순으로 놓으면 "
                   f"{steps}입니다. 기간이 서로 달라 기준선이 낮다고 확률이 꼭 낮지는 않습니다.")
    day = lambda m: str(m.get("end_date") or "9999")[:10]
    past = [m for m in members if today and day(m) < today]
    for m in past:
        t = pretty_title(m.get('title', '')).rstrip('?')
        out.append(f"'{t}'{FAM.josa(t, '은', '는')} 마감일({end_kr(m.get('end_date', ''))})이 지나 결과 판정을 기다리고 있습니다.")
    future = sorted((m for m in members if m not in past), key=day)
    if len(future) >= 2 and day(future[0]) != day(future[1]):
        t = pretty_title(future[0].get('title', '')).rstrip('?')
        out.append(f"{'남은 질문 가운데 ' if past else ''}가장 먼저 마감하는 질문은 '{t}'"
                   f"({end_kr(future[0].get('end_date', ''))})입니다.")
    elif len(future) >= 2 and all(day(m) == day(future[0]) for m in future):
        out.append(f"{'남은 질문은' if past else '이 묶음 질문은'} 모두 {end_kr(future[0].get('end_date', ''))}에 함께 마감합니다.")
    return out


def group_end(day: str, today: str) -> str:
    """묶음 표의 마감 칸: 올해가 아니면 연도까지, 마감일이 지났으면 판정 대기 표시."""
    try:
        d = date.fromisoformat(day[:10])
    except ValueError:
        return day or "—"
    txt = f"{d.month}월 {d.day}일" if today[:4] == str(d.year) else f"{d.year}년 {d.month}월 {d.day}일"
    if today and day[:10] < today:
        txt += " (판정 대기)"
    return txt


def group_change_summary(members: list) -> str:
    """주제 묶음 전체의 최근 변동 요약 — 묶음 숫자만 사용한다."""
    def f(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    ch = [(m, f(m.get("change_24h"))) for m in members]
    ch = [(m, c) for m, c in ch if c is not None]
    ups = [m for m, c in ch if c > 0.05]
    downs = [m for m, c in ch if c < -0.05]
    flat = [m for m, c in ch if abs(c) <= 0.05]
    parts = []
    if ch:
        parts.append(f"질문 {len(members)}개 가운데 24시간 동안 오른 질문은 {len(ups)}개, 내린 질문은 "
                     f"{len(downs)}개, 변동이 거의 없는 질문은 {len(flat)}개입니다.")
        mv = max(ch, key=lambda x: abs(x[1]))
        if abs(mv[1]) >= 0.5:
            tt = pretty_title(mv[0].get("title", "")).rstrip("?")
            parts.append(f"24시간 동안 가장 크게 움직인 질문은 '{tt}'{FAM.josa(tt, '으로', '로')} "
                         f"{delta_txt(mv[1])}입니다.")
    w1 = [(m, f(m.get("change_1w"))) for m in members]
    w1 = [(m, c) for m, c in w1 if c is not None]
    if w1:
        mw = max(w1, key=lambda x: abs(x[1]))
        if abs(mw[1]) >= 0.5:
            tt = pretty_title(mw[0].get("title", "")).rstrip("?")
            parts.append(f"1주 변동이 가장 큰 질문은 '{tt}'{FAM.josa(tt, '으로', '로')} {delta_txt(mw[1])}입니다.")
    ys = [f(m.get("yes")) for m in members if f(m.get("yes")) is not None]
    if ys:
        parts.append(f"이 묶음에서 시장이 본 확률 평균은 {sum(ys) / len(ys):.1f}%입니다.")
    return " ".join(parts)


# 주제 허브(group-*)에 거는 상시 해설(가이드) — 묶음에 맞는 글을 먼저, 나머지 가이드를 뒤에.
FAMILY_GUIDES = {
    "fed-rates": ("fomc-rate-hike-odds-guide",),
    "us-macro": ("fomc-rate-hike-odds-guide", "prediction-question-wording-touch-close-range-guide"),
    "coin-price": ("prediction-question-wording-touch-close-range-guide",),
    "gpu-rental": ("prediction-question-wording-touch-close-range-guide",),
}
GUIDES_MAX = 4


def group_guides(fid: str) -> str:
    """묶음 허브의 '먼저 읽어 볼 해설' — 상시 색인 가이드(articles_lib.is_evergreen)만 건다."""
    if articles_lib is None:
        return ""
    try:
        guides = [a for a in articles_lib.articles() if articles_lib.is_evergreen(a)]
    except Exception as e:  # noqa: BLE001
        print(f"  ! 가이드 목록 실패: {e}", file=sys.stderr)
        return ""
    if not guides:
        return ""
    first = FAMILY_GUIDES.get(fid, ())
    guides.sort(key=lambda a: (first.index(a["slug"]) if a["slug"] in first else len(first),
                               str(a.get("published") or "")))
    rows = "\n".join(
        f'        <li><a href="/articles/{E(a["slug"])}.html">'
        f'<span class="ip-r-t">{E(a.get("title") or "")}</span>'
        f'<span class="ip-r-v"><span class="art-tag">해설</span></span></a></li>'
        for a in guides[:GUIDES_MAX])
    return f"""      <section class="ip-sec" id="guides">
        <h2>먼저 읽어 볼 해설</h2>
        <ul class="ip-related">
{rows}
        </ul>
        <p class="ip-small">확률을 읽는 기본 방법을 정리한 글입니다. 날짜가 지나도 그대로 쓸 수 있는 내용만 모았습니다.</p>
      </section>"""


def group_reports(members: list) -> str:
    """주제 묶음에 걸린 확률 리포트(아티클) 역링크 — 지금 색인 중인 글만(지난 시황은 빼고).
    없으면 같은 분야 최신 글로 대신하고, 그것도 없으면 칸을 만들지 않는다."""
    keys = {str(m.get("key")) for m in members}
    live = (articles_lib.is_indexable if articles_lib is not None else (lambda a: True))
    per: dict[str, dict] = {}
    for k in keys:
        for a in articles_by_issue().get(k) or []:
            if live(a) and not articles_lib.is_evergreen(a):
                per[a["slug"]] = a
    cat0 = members[0].get("category") if members else ""
    arts = sorted(per.values(), key=lambda a: (a.get("category") == cat0, str(a.get("published") or "")),
                  reverse=True)[:4]
    label = "이 묶음을 다룬 최근 확률 리포트"
    if not arts and articles_lib is not None:
        cat = members[0].get("category") if members else ""
        arts = [a for a in articles_lib.articles()
                if a.get("category") == cat and live(a) and not articles_lib.is_evergreen(a)][:3]
        label = "같은 분야 최근 확률 리포트"
    if not arts:
        return ""
    rows = "\n".join(
        f'        <li><a href="/articles/{E(a["slug"])}.html">'
        f'<span class="ip-r-t">{E(a.get("title") or "")}</span>'
        f'<span class="ip-r-v"><span class="art-tag">{E(CAT_LABEL.get(a.get("category"), "리포트"))}</span> '
        f'{E(str(a.get("published") or ""))}</span></a></li>'
        for a in arts)
    return f"""      <section class="ip-sec" id="reports">
        <h2>{label} <span class="ip-cnt">{len(arts)}편</span></h2>
        <ul class="ip-related">
{rows}
        </ul>
        <p class="ip-small">질문의 배경이 된 뉴스와 확률 변화는 아티클에서 더 자세히 다룹니다.
          <a href="/articles/">확률 리포트 전체 보기 →</a></p>
      </section>"""


def render_group(fid: str, members: list, data: dict, slug_map: dict, noindex: bool = False) -> str:
    _, name, page_h1, intro = FAM.FAMILY_BY_ID[fid]
    slug = FAM.group_slug(fid)
    canonical = f"{SITE}/issues/{slug}.html"
    page_title = f"{name} 확률 — 지금 열린 질문 {len(members)}개 모아보기 | 예측판"
    desc = (f"{name} 관련 시장 확률 질문 {len(members)}개를 한 곳에 모은 주제 허브입니다. "
            "질문별로 시장이 본 확률·마감·판정 방식과 확률을 읽는 해설을 함께 정리했습니다.")
    today = str(data.get("updated_at") or "")[:10]
    updated_day = today or "—"
    ms = sorted(members, key=lambda m: -(float(m.get("yes") or 0)))
    rows = []
    for m in ms:
        kl, _ = FAM.question_kind(m)
        rows.append(
            f'<tr><th><a href="/issues/{slug_map[m["key"]]}.html">{E(pretty_title(m.get("title", "")))}</a></th>'
            f'<td>{num1(m.get("yes"))}%</td><td>{E(delta_txt(m.get("change_24h")))}</td>'
            f'<td>{E(group_end(m.get("end_date", ""), today))}</td><td>{E(kl or "—")}</td>'
            f'<td>{E(SL.tag(source_of(m)))}</td></tr>')
    kinds = []
    for kl in dict.fromkeys(FAM.question_kind(m)[0] for m in members):
        if kl:
            kinds.append(f"<li><b>{E(kl)}</b> — {E(FAM.KIND_TEXT[kl])}</li>")
    if len(kinds) >= 2:
        kinds_intro = "비슷해 보여도 질문마다 YES를 판정하는 방식이 다릅니다. 숫자를 비교하기 전에 아래 차이를 먼저 보세요."
        kinds_h2 = "판정 방식 차이"
    else:
        kinds_intro = "이 묶음 질문은 같은 방식으로 판정합니다. 기준선과 마감일만 다르게 놓고 비교하면 됩니다."
        kinds_h2 = "판정 방식"
    ref_section = ""
    if asset_refs is not None:
        txt = " ".join(" ".join(str(m.get(k) or "") for k in ("title", "question", "event_title")) for m in members)
        ref_section = asset_refs.render(txt, members[0].get("category", ""), title=page_h1)
    ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage", "@id": canonical, "url": canonical, "name": page_title,
        "headline": page_h1, "description": desc, "inLanguage": "ko-KR",
        "dateModified": data.get("updated_at") or "",
        "author": {"@type": "Organization", "name": "예측판 운영자", "url": SITE + "/about.html"},
        "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": SITE + "/"},
        "mainEntity": {"@type": "ItemList", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "url": f"{SITE}/issues/{slug_map[m['key']]}.html",
             "name": pretty_title(m.get("title", ""))} for i, m in enumerate(ms)]},
    }
    guide_txt = DEPTH.family_guide(fid)
    # 2026-12-24 허브 개편: 숫자를 다시 문장으로 늘어놓던 '읽히는 것'·'최근 확률 변화' 칸은 빼고
    # (표와 같은 내용), 소개 한 문단 → 질문 목록 → 해설 링크 → 판정 방식 → 읽는 법 순서로 둔다.
    guides_sec = group_guides(fid)
    reports_sec = group_reports(members)
    body = f"""
<main class="wrap">
  <nav class="ip-crumb" aria-label="페이지 위치">
    <a href="/">예측판 홈</a><span aria-hidden="true">›</span><a href="/issues/">이슈 전체</a>
    <span aria-hidden="true">›</span><em>주제 모아보기</em>
  </nav>

  <article class="page ip-page">
    <div class="page-in">
      <header class="ip-head">
        <h1>{E(page_h1)}</h1>
        <p class="ip-meta-line">
          <span>질문 <b>{len(members)}개</b></span>
          <span>데이터 기준 <b>{E(data.get("updated_label") or "")}</b></span>
        </p>
      </header>

      <p>{E(intro)}</p>

      <section class="ip-sec" id="questions">
        <h2>지금 열려 있는 질문 {len(members)}개</h2>
        <div class="ref-wrap">
        <table class="ip-hist ip-group">
          <caption>{E(name)} 질문 — 시장이 본 확률 높은 순</caption>
          <thead><tr><th>질문</th><th>시장이 본 확률</th><th>24시간</th><th>마감</th><th>판정 방식</th><th>출처</th></tr></thead>
          <tbody>{"".join(rows)}</tbody>
        </table>
        </div>
        <p class="ip-small ip-src">표의 확률 출처 · {E(SL.label())} · {E(data.get("updated_label") or "")} 기준 저장값.
          같은 질문을 두 출처가 따로 집계하면 두 줄 모두 같은 이슈 페이지로 연결됩니다.</p>
      </section>

{guides_sec}

      <section class="ip-sec">
        <h2>{kinds_h2}</h2>
        <p>{kinds_intro}</p>
        <ul class="ip-list">{"".join(kinds)}</ul>
      </section>

      <section class="ip-sec" id="guide">
        <h2>이 묶음을 읽는 법</h2>
        <p>{E(guide_txt)}</p>
        <p>{E(DEPTH.family_background(fid))}</p>
      </section>

{reports_sec}

{ref_section}

      <div class="ip-note">
        <p>정보 제공용 페이지이며 베팅·거래 기능이나 외부 시장 링크는 없습니다. 본문 수치는
          {E(data.get("updated_label") or "")} 기준입니다. <a href="/disclaimer.html">면책 고지</a></p>
        <p>운영 예측판 편집부(운영자) · 최종 수정 {E(updated_day)} · 편집 원칙과 정정 이력은
          <a href="/about.html">서비스 소개</a>에 있습니다.</p>
      </div>

      <p class="ip-actions">
        <a class="btn primary" href="/issues/">이슈 전체 목록</a>
        <a class="btn" href="/#/live">홈에서 실시간 확률 보기</a>
      </p>
    </div>
  </article>
</main>
"""
    return head(page_title, desc, canonical, "website", json.dumps(ld, ensure_ascii=False, indent=2),
                robots=("noindex,follow" if noindex else "index,follow,max-image-preview:large")) + body + FOOT


def groups_hub_block(fam_groups: dict) -> str:
    if not fam_groups:
        return ""
    rows = "\n        ".join(
        f'<li><a href="/issues/{FAM.group_slug(fid)}.html"><span class="ip-r-t">{E(FAM.FAMILY_BY_ID[fid][2])}</span>'
        f'<span class="ip-r-v">질문 {len(ms)}개</span></a></li>'
        for fid, ms in fam_groups.items())
    return f"""
      <section class="ip-sec">
        <h2>주제별 모아보기 <span class="ip-cnt">{len(fam_groups)}개</span></h2>
        <ul class="ip-related">
        {rows}
        </ul>
      </section>"""


# ---------------------------------------------------------------------------
# 이슈 허브(/issues/)
# ---------------------------------------------------------------------------
def ended_hub_block(ended: list) -> str:
    if not ended:
        return ""
    rows = "\n        ".join(
        f'<li><a href="/issues/{E(slug)}.html"><span class="ip-r-t">{E(pretty_title((ent.get("meta") or {}).get("title", "")))}</span>'
        f'<span class="ip-r-v">마감 {E(short_date((ent.get("meta") or {}).get("end_date", "")))} · 마지막 {num1(ent["points"][-1][1])}%</span></a></li>'
        for _, slug, ent in ended)
    return f"""
      <section class="ip-sec">
        <h2>마감된 이슈 <span class="ip-cnt">{len(ended)}개</span></h2>
        <ul class="ip-related">
        {rows}
        </ul>
      </section>"""


def render_hub(items: list, data: dict, slug_map: dict, ended: list | None = None,
               fam_groups: dict | None = None, reps: set[str] | None = None) -> str:
    canonical = f"{SITE}/issues/"
    title = "이슈 전체 — 금리·코인·AI, 시장이 본 확률 목록 | 예측판"
    desc = (
        f"예측판이 정리한 시장 확률 이슈 {len(items)}개의 목록입니다. "
        "미국 금리·물가, 비트코인·이더리움, AI·GPU 시세, 스페이스X 이슈를 주제별 허브로 묶어 "
        "공개 확률과 24시간 변동을 한눈에 보고 상세 해설로 이동하세요."
    )
    ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": title,
        "url": canonical,
        "description": desc,
        "inLanguage": "ko-KR",
        "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": SITE + "/"},
        "author": {"@type": "Organization", "name": "예측판 운영자", "url": SITE + "/about.html"},
        "dateModified": data.get("updated_at") or "",
    }

    rep_items = [x for x in items if reps is None or DEPTH.is_representative(x, reps)]
    other_items = [x for x in items if reps is not None and not DEPTH.is_representative(x, reps)]

    blocks = []
    for cat in CAT_ORDER:
        group = [x for x in rep_items if x.get("category") == cat]
        if not group:
            continue
        rows = "\n        ".join(issue_card_row(x, slug_map[x["key"]]) for x in group)
        # 이 분야에서 대표로 고르지 않은(허브로 묶은) 질문이 있으면 안내를 붙인다.
        more = []
        for x in other_items:
            if x.get("category") != cat:
                continue
            fid = FAM.family_of(x)
            if fid and fam_groups and fid in fam_groups and FAM.group_slug(fid) not in more:
                more.append(FAM.group_slug(fid))
        more_html = ""
        if more:
            links = " · ".join(
                f'<a href="/issues/{FAM.group_slug(fid)}.html">'
                f'{E(FAM.FAMILY_BY_ID[fid][1])}</a>'
                for fid in (fam_groups or {}) if FAM.group_slug(fid) in more)
            more_html = f'\n        <p class="ip-small">이 분야의 다른 질문은 주제별 모아보기에서 볼 수 있습니다 — {links}</p>'
        blocks.append(f"""
      <section class="ip-sec">
        <h2>{CAT_ICON.get(cat, "")} {E(CAT_LABEL[cat])} <span class="ip-cnt">{len(group)}개</span></h2>
        <ul class="ip-related">
        {rows}
        </ul>{more_html}
      </section>""")

    fam_note = ""
    if fam_groups:
        fam_note = ("<p>같은 주제의 질문은 하나의 허브 페이지에 모아 두었습니다. 허브에서 기준선·마감·판정 방식을 "
                    "나란히 비교하고, 질문마다 상세 페이지로 이동할 수 있습니다.</p>")

    body = f"""
<main class="wrap">
  <nav class="ip-crumb" aria-label="페이지 위치">
    <a href="/">예측판 홈</a><span aria-hidden="true">›</span><em>이슈 전체</em>
  </nav>

  <article class="page ip-page">
    <div class="page-in">
      <header class="ip-head">
        <h1>이슈 전체</h1>
        <p class="ip-meta-line">
          <span>총 <b>{len(items)}개</b> 이슈</span>
          <span>대표 이슈 <b>{len(rep_items)}개</b></span>
          <span>데이터 기준 <b>{E(data.get("updated_label") or "")}</b></span>
          <span>출처 <b>해외 공개 예측 데이터</b></span>
        </p>
      </header>

      <p>금리·코인·AI·글로벌 이슈마다 해외 공개 예측 데이터(글로벌 예측시장 참가자들이 매긴 값)에서 시장이 본 확률과 24시간 변동을 정리했습니다.
        이슈를 누르면 배경 해설, 1주·1개월 변화, 마감일, 원문 질문까지 담은 상세 페이지로 이동합니다.
        홈(<a href="/">yecheukpan.kr</a>)에서는 같은 이슈를 1분 단위 실시간 확률과 한줄 투표로 볼 수 있습니다.</p>
      {fam_note}
      {groups_hub_block(fam_groups or {})}
      {"".join(blocks)}
      {ended_hub_block(ended or [])}

      <div class="ip-note">
        <p><strong>안내</strong> · 예측판은 글로벌 공개 시장의 확률을 한국어로 정리하는 정보 사이트입니다.
          베팅·거래·입금 기능이 없고, 예측시장이나 관련 사이트로 연결되는 링크도 제공하지 않습니다.
          확률은 결과를 보장하지 않습니다. <a href="/disclaimer.html">면책 고지</a></p>
      </div>

      <p class="ip-actions">
        <a class="btn primary" href="/#/live">홈에서 실시간 확률 보기</a>
        <a class="btn ghost" href="/about.html">서비스 소개</a>
      </p>
    </div>
  </article>
</main>
"""
    return head(title, desc, canonical, "website", json.dumps(ld, ensure_ascii=False, indent=2)) + body + FOOT


# ---------------------------------------------------------------------------
# 이슈별 OG 이미지(og/{slug}.png, 1200×630)
# ---------------------------------------------------------------------------
def build_og_images(items: list, slug_map: dict, data: dict) -> int:
    """이슈마다 SNS·검색 미리보기용 OG 이미지를 만든다. 쓸 수 없는 환경이면 0."""
    if og_image is None or not og_image.fonts_available():
        print("  · OG 이미지 생성기를 쓰지 못합니다(Pillow 또는 Pretendard 폰트 없음) — 기존 이미지를 유지합니다.")
        return 0
    OG_DIR.mkdir(parents=True, exist_ok=True)
    votes = og_image.fetch_vote_tally()
    keep, made = set(), 0
    for it in items:
        name = f"{slug_map[it['key']]}.png"
        keep.add(name)
        try:
            png = og_image.render(it, votes, data.get("updated_label") or "")
        except Exception as e:  # noqa: BLE001 — 한 장이 실패해도 나머지는 만든다
            print(f"  ! OG 이미지 생성 실패({it.get('key')}): {e}")
            continue
        p = OG_DIR / name
        if p.exists() and p.read_bytes() == png:
            continue
        p.write_bytes(png)
        made += 1
    # 지금 목록에 없는 이슈의 이미지는 정리 (남겨 두면 og/ 가 계속 쌓인다)
    # 단, 아티클 OG(art-*.png)는 build_articles.py 가 관리하므로 건드리지 않는다.
    for old in OG_DIR.glob("*.png"):
        if old.name.startswith("art-"):
            continue
        if old.name not in keep:
            old.unlink()
    print(f"  · OG 이미지 {len(keep)}장 (이번에 새로 쓴 것 {made}장)")
    return len(keep)


# ---------------------------------------------------------------------------
# 이슈 ↔ 확률 리포트(/articles/) 역링크
#   아티클은 이미 "이 글에 나온 확률·이슈 페이지"로 이슈를 가리킨다. 반대 방향이
#   비어 있어서 이슈 페이지(28개)로 들어온 독자가 해설 아티클로 이어지지 못했다.
#   articles.json 의 related_keys 를 뒤집어 이슈별 아티클 목록을 만든다.
# ---------------------------------------------------------------------------
_ART_BY_KEY: dict | None = None


def articles_by_issue() -> dict:
    """이슈 key → [아티클 dict] (최신 우선). 없으면 빈 dict."""
    global _ART_BY_KEY
    if _ART_BY_KEY is not None:
        return _ART_BY_KEY
    out: dict = {}
    if articles_lib is not None:
        try:
            # 2026-12-28: 색인하는 심층 가이드만 잇는다(날짜형 시황 글은 noindex 라 목록·역링크에서 뺀다)
            for a in articles_lib.guides():
                for k in a.get("related_keys") or []:
                    out.setdefault(str(k), []).append(a)
        except Exception as e:  # noqa: BLE001
            print(f"  ! 아티클 역인덱스 실패: {e}", file=sys.stderr)
    _ART_BY_KEY = out
    return out


def report_rows(key: str, limit: int = 4) -> str:
    """이슈 페이지·홈 모달에 넣을 '이 이슈를 다룬 확률 리포트' 목록 HTML."""
    arts = articles_by_issue().get(str(key)) or []
    rows = []
    for a in arts[:limit]:
        cat = CAT_LABEL.get(a.get("category"), "리포트")
        rows.append(
            f'        <li><a href="/articles/{E(a["slug"])}.html">'
            f'<span class="ip-r-t">{E(a.get("title") or "")}</span>'
            f'<span class="ip-r-v"><span class="art-tag">{E(cat)}</span> '
            f'{E(str(a.get("published") or ""))}</span></a></li>'
        )
    return "\n".join(rows)


def reports_section(it: dict) -> str:
    """이 이슈를 다룬 아티클이 있으면 섹션 HTML, 없으면 빈 문자열."""
    arts = articles_by_issue().get(str(it.get("key"))) or []
    if not arts:
        return ""
    rows = report_rows(it.get("key"), limit=4)
    more = (f'<p class="ip-small">해설 아티클 {len(arts)}편 중 {min(4, len(arts))}편입니다. '
            '<a href="/articles/">확률 리포트 전체 보기 →</a></p>')
    return f"""      <section class="ip-sec" id="reports">
        <h2>이 이슈와 관련된 심층 가이드 <span class="ip-cnt">{len(arts)}편</span></h2>
        <ul class="ip-related">
{rows}
        </ul>
        {more}
      </section>"""


def _replace_block(doc: str, start: str, end: str, new: str) -> tuple[str, bool]:
    """<!-- START --> ... <!-- END --> 사이를 new 로 바꿔 두 마커를 함께 유지한다."""
    pat = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
    if not pat.search(doc):
        return doc, False
    return pat.sub(lambda _m: new, doc, count=1), True


def _read_minutes(a: dict) -> int:
    """본문 글자수로 어림한 읽기 시간(한국어 500자/분)."""
    raw = " ".join([str(a.get("lead") or "")] +
                  [str(s.get("html") or "") for s in (a.get("sections") or [])])
    text = re.sub(r"<[^>]+>", " ", raw)
    text = re.sub(r"\s+", "", text)
    return max(2, round(len(text) / 500))


def home_reports_strip(items: list) -> str:
    """홈 첫 화면(주간 배너 아래) 한 줄 짜리 '심층 가이드' 띠 — 2026-12-28부터 가이드만."""
    arts = articles_lib.guides() if articles_lib is not None else []
    if not arts:
        return "<!-- HOME_REPORTS_START --><!-- HOME_REPORTS_END -->"
    links = []
    for a in arts[:3]:
        cat = CAT_LABEL.get(a.get("category"), "리포트")
        links.append(
            f'\n            <a class="hrep-it" href="/articles/{E(a["slug"])}.html" data-yp-link="home_top">'
            f'<b>{E(a.get("title") or "")}</b><i>{E(cat)}</i></a>'
        )
    return (
        '<!-- HOME_REPORTS_START -->\n'
        '        <div class="hrep" aria-label="심층 가이드">\n'
        '          <span class="hrep-lb">심층 가이드</span>\n'
        '          <div class="hrep-list">' + "".join(links) +
        f'\n            <a class="hrep-all" href="/articles/" data-yp-link="home_top_all">전체 {len(arts)}편 →</a>\n'
        '          </div>\n'
        '        </div>\n'
        '        <!-- HOME_REPORTS_END -->'
    )


def home_reads_block(items: list, count: int) -> str:
    """홈 목록 아래 — 주제가 다른 심층 가이드 3편 + 주간 리포트·수다방·이슈 전체."""
    arts = articles_lib.guides() if articles_lib is not None else []
    if not arts:
        return "<!-- HOME_READS_START --><!-- HOME_READS_END -->"
    picked, seen = [], set()
    for a in arts:  # 카테고리마다 가장 최근 한 편씩 → 주제가 겹치지 않는다
        c = a.get("category")
        if c in seen:
            continue
        seen.add(c)
        picked.append(a)
        if len(picked) == 3:
            break
    cards = []
    for a in picked:
        cat = a.get("category") or "economy"
        dek = re.sub(r"\s+", " ", str(a.get("dek") or a.get("description") or "")).strip()
        if len(dek) > 78:
            dek = dek[:76].rstrip() + "…"
        cards.append(
            f'\n            <li><a href="/articles/{E(a["slug"])}.html" data-yp-link="home_reads">'
            f'<span class="hreads-cat">{CAT_ICON.get(cat, "")} {E(CAT_LABEL.get(cat, "리포트"))}</span>'
            f'<b>{E(a.get("title") or "")}</b>'
            f'<span class="hreads-dek">{E(dek)}</span>'
            f'<span class="hreads-meta">{E(str(a.get("published") or ""))} · 읽기 약 {_read_minutes(a)}분</span>'
            '</a></li>'
        )
    return (
        '<!-- HOME_READS_START -->\n'
        '        <section class="hreads" aria-labelledby="hreads-t">\n'
        '          <div class="hreads-head">\n'
        '            <h2 id="hreads-t">심층 가이드 — 숫자를 읽는 법</h2>\n'
        '            <a href="/articles/" data-yp-link="home_reads_all">리포트 전체 →</a>\n'
        '          </div>\n'
        '          <ul class="hreads-list">' + "".join(cards) + '\n          </ul>\n'
        '          <div class="hreads-more">\n'
        '            <a href="/weekly/" data-yp-link="home_weekly">📊 이번 주 주간 리포트 — 시장 확률 변동</a>\n'
        '            <a href="#/talk" data-yp-link="home_talk">💬 자유 수다방에서 의견 남기기</a>\n'
        f'            <a href="/issues/" data-yp-link="home_issues">🗂 이슈 {count}개 전체</a>\n'
        '          </div>\n'
        '        </section>\n'
        '        <!-- HOME_READS_END -->'
    )


def issue_report_map(items: list) -> str:
    """홈 이슈 상세 모달에서 쓸 '이슈 key → 리포트' JSON (인라인, 추가 요청 없음)."""
    data = {}
    for it in items:
        arts = (articles_by_issue().get(str(it.get("key"))) or [])[:3]
        if not arts:
            continue
        data[str(it["key"])] = [
            {"s": a["slug"], "t": a.get("title") or "", "d": str(a.get("published") or "")}
            for a in arts
        ]
    js = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return ('<!-- ISSUE_REPORTS_JSON_START -->\n'
            f'<script type="application/json" id="yp-issue-reports">{js}</script>\n'
            '<!-- ISSUE_REPORTS_JSON_END -->')


def home_grid_static(items: list, slug_map: dict, data: dict) -> str:
    """홈 이슈 목록의 초기 HTML — JS 가 그리기 전, 그리고 JS 를 돌리지 않는 검색·AI 크롤러용.

    assets/app.js 가 데이터를 받으면 #grid 안을 통째로 카드로 바꾸므로 화면에는 잠깐만 보인다.
    이 블록이 없으면 크롤러가 읽는 홈에는 확률이 하나도 없고 '불러오는 중…'만 남는다.
    """
    rows = []
    for it in items:
        slug = slug_map.get(it["key"])
        if not slug:
            continue
        rows.append(
            f'<li><a href="issues/{E(slug)}.html"><span>{E(pretty_title(it.get("title", "")))}</span>'
            f'<b>{num1(float(it.get("yes") or 0))}%</b></a></li>'
        )
    label = data.get("updated_label") or ""
    return (
        '<!-- HOME_GRID_START -->'
        f'<p class="ip-small">시장이 본 확률 · {E(label)} 기준 · 이슈 {len(rows)}개</p>'
        '<ul class="pgrid-static">' + "".join(rows) + '</ul>'
        '<!-- HOME_GRID_END -->'
    )


def home_featured_static(items: list, slug_map: dict) -> str:
    """TOP 3 초기 HTML — app.js 가 데이터를 받으면 같은 자리를 버튼으로 바꾼다."""
    feat = sorted((x for x in items if x.get("featured") and x["key"] in slug_map),
                  key=lambda x: x.get("featured_rank") or 9)[:3]
    if not feat:
        feat = [x for x in items if x["key"] in slug_map][:3]
    return "<!-- HOME_FEATURED_START -->" + "".join(
        f'<a class="topline-it" href="issues/{E(slug_map[x["key"]])}.html">'
        f'<span class="rk">{i}</span><span class="t">{E(pretty_title(x.get("title", "")))}</span>'
        f'<span class="p">{num1(x.get("yes"))}%</span></a>'
        for i, x in enumerate(feat, 1)) + "<!-- HOME_FEATURED_END -->"


def home_hot_static(items: list, slug_map: dict) -> str:
    """인기 이슈 TOP 5 초기 HTML — 주요 이슈 먼저, 그다음 24시간 거래량 순."""
    pool = [x for x in items if x["key"] in slug_map]
    pool.sort(key=lambda x: (0 if x.get("featured") else 1, -(float(x.get("volume_24h") or 0))))
    return "<!-- HOME_HOT_START -->" + "".join(
        f'<li><span class="rk">{i}</span><span class="hot-t">'
        f'<a class="ti" href="issues/{E(slug_map[x["key"]])}.html">{E(pretty_title(x.get("title", "")))}</a>'
        f'<span class="mt">{E(CAT_LABEL.get(x.get("category"), "기타"))} · 시장이 본 확률 <b>{num1(x.get("yes"))}%</b></span>'
        f'</span></li>'
        for i, x in enumerate(pool[:5], 1)) + "<!-- HOME_HOT_END -->"


def compact_label(label: str) -> str:
    """2026년 12월 16일 10:35 (KST) → 12.16 10:35 (app.js setStamp 와 같은 모양)"""
    m = re.search(r"(\d+)월 (\d+)일 (\d+:\d+)", label or "")
    return f"{m.group(1)}.{m.group(2)} {m.group(3)}" if m else re.sub(r"\s*\(KST\)", "", label or "")


def sync_index_home(items: list, slug_map: dict | None = None, data: dict | None = None) -> None:
    """index.html 의 홈 안쪽 블록(리포트 띠·목록·모달 JSON)을 지금 데이터로 다시 쓴다.

    홈은 손으로 관리하는 파일이지만, 2시간마다 도는 이 스크립트가 마커 사이만
    갈아 끼우므로 다른 부분은 건드리지 않는다.
    """
    try:
        doc = INDEX_PATH.read_text(encoding="utf-8")
    except OSError:
        return
    changed = []
    for start, end, new, name in (
        ("<!-- HOME_REPORTS_START -->", "<!-- HOME_REPORTS_END -->", home_reports_strip(items), "리포트 띠"),
        ("<!-- HOME_READS_START -->", "<!-- HOME_READS_END -->", home_reads_block(items, len(items)), "리포트 블록"),
        ("<!-- ISSUE_REPORTS_JSON_START -->", "<!-- ISSUE_REPORTS_JSON_END -->", issue_report_map(items), "모달 JSON"),
    ) + ((("<!-- HOME_GRID_START -->", "<!-- HOME_GRID_END -->",
           home_grid_static(items, slug_map, data), "이슈 목록 초기 HTML"),
          ("<!-- HOME_FEATURED_START -->", "<!-- HOME_FEATURED_END -->",
           home_featured_static(items, slug_map), "TOP 3 초기 HTML"),
          ("<!-- HOME_HOT_START -->", "<!-- HOME_HOT_END -->",
           home_hot_static(items, slug_map), "인기 TOP 5 초기 HTML"),)
         if slug_map is not None and data is not None else ()):
        new_doc, ok = _replace_block(doc, start, end, new)
        if not ok:
            print(f"  ! index.html 마커를 찾지 못했습니다 — {name}", file=sys.stderr)
            continue
        if new_doc != doc:
            changed.append(name)
        doc = new_doc
    # 첫 화면 '갱신' 시각 — JS 가 바로 덮어쓰지만, 크롤러가 읽는 초기 HTML 에도 기준 시각을 남긴다.
    if data is not None and data.get("updated_label"):
        new_doc, n = re.subn(r'(<b id="updated-at">)[^<]*(</b>)',
                             lambda m: m.group(1) + E(data["updated_label"]) + m.group(2), doc, count=1)
        if n and new_doc != doc:
            changed.append("갱신 시각")
            doc = new_doc
        new_doc, n = re.subn(r'(<b id="updated-at-short">)[^<]*(</b>)',
                             lambda m: m.group(1) + E(compact_label(data["updated_label"])) + m.group(2),
                             doc, count=1)
        if n and new_doc != doc:
            changed.append("짧은 갱신 시각")
            doc = new_doc
        new_doc, n = re.subn(r'(<span class="result-count" id="count">)[^<]*(</span>)',
                             lambda m: f"{m.group(1)}이슈 {len(items)}개{m.group(2)}", doc, count=1)
        if n and new_doc != doc:
            changed.append("이슈 수")
            doc = new_doc
    if changed:
        INDEX_PATH.write_text(doc, encoding="utf-8")
        print(f"  · index.html 갱신 — {', '.join(changed)}")


def sync_index_count(count: int) -> None:
    """index.html 첫 화면의 '오늘의 이슈 N개'를 실제 이슈 수와 맞춘다.

    JS 가 데이터를 불러오면 바로 고쳐지지만, 그 전 몇 초·크롤러가 읽는 초기 HTML 에
    옛 숫자가 남지 않도록 빌드할 때 같이 바꿔 둔다.
    """
    try:
        doc = INDEX_PATH.read_text(encoding="utf-8")
    except OSError:
        return
    new, n = re.subn(
        r'(<span class="cnt" id="pill-count">)오늘의 이슈 [\d,]+개(</span>)',
        lambda m: f"{m.group(1)}오늘의 이슈 {count}개{m.group(2)}",
        doc, count=1,
    )
    if n and new != doc:
        INDEX_PATH.write_text(new, encoding="utf-8")
        print(f"  · index.html 초기 문구 → 오늘의 이슈 {count}개")


# ---------------------------------------------------------------------------
# sitemap.xml
# ---------------------------------------------------------------------------
def main_text_len(doc: str) -> int:
    """<main> 본문의 공백 정리 텍스트 길이(자). 얇은 이슈 페이지 판정에 쓴다."""
    m = re.search(r"<main.*?</main>", doc, re.S)
    if not m:
        return 0
    t = re.sub(r"<(script|style)\b[^>]*>.*?</\1\s*>", " ", m.group(0), flags=re.S | re.I)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return len(re.sub(r"\s+", " ", t).strip())


def page_is_indexable(slug: str) -> bool:
    """이미 쓰여진 이슈 페이지 파일의 robots 메타를 읽어 색인 대상인지 판단한다."""
    p = ISSUES_DIR / f"{slug}.html"
    if not p.exists():
        return False
    try:
        head_doc = p.read_text(encoding="utf-8", errors="replace")[:6000]
    except OSError:
        return False
    m = re.search(r'<meta name="robots" content="([^"]+)"', head_doc)
    return bool(m) and m.group(1).strip().startswith("index")


def render_sitemap(items: list, data: dict, slug_map: dict, ended: list | None = None,
                   fam_groups: dict | None = None,
                   indexed_live: set[str] | None = None,
                   indexed_ended: set[str] | None = None) -> str:
    last = (data.get("updated_at") or "")[:10] or date.today().isoformat()
    urls = [
        (SITE + "/", "hourly", "1.0", last),
        (SITE + "/issues/", "hourly", "0.9", last),
        (SITE + "/about.html", "monthly", "0.6", ""),
        (SITE + "/contact.html", "yearly", "0.4", ""),
        (SITE + "/terms.html", "yearly", "0.4", ""),
        (SITE + "/privacy.html", "yearly", "0.3", ""),
        (SITE + "/disclaimer.html", "yearly", "0.3", ""),
    ]
    for x in items:
        slug = slug_map[x["key"]]
        if indexed_live is not None and slug not in indexed_live:
            continue  # 대표 이슈가 아니거나 얇은 페이지(noindex,follow)는 sitemap 에서 뺀다
        urls.append((f"{SITE}/issues/{slug}.html", "hourly", "0.8", last))
    for fid in fam_groups or {}:
        urls.append((f"{SITE}/issues/{FAM.group_slug(fid)}.html", "hourly", "0.7", last))
    for _, slug, ent in ended or []:
        if indexed_ended is not None and slug not in indexed_ended:
            continue
        urls.append((f"{SITE}/issues/{slug}.html", "monthly", "0.5", (ent["points"][-1][0] or "")[:10]))

    # 주간 리포트(/weekly/) — data/weekly_history.json 에 기록된 주차 전부
    try:
        hp = ROOT / "data" / "weekly_history.json"
        if hp.exists():
            hist = json.loads(hp.read_text(encoding="utf-8"))
            wks = sorted(hist.get("weeks", []), key=lambda w: w.get("week", ""), reverse=True)
            # 2026-12-21: 판정(30표 이상 질문)이 있는 호만 색인·sitemap 에 넣는다
            # (판정 0개인 호는 noindex — scripts/build_weekly.py 의 색인 정책과 같은 기준).
            wks = [w for w in wks if (w.get("summary") or {}).get("judged")]
            if wks:
                urls.append((SITE + "/weekly/", "weekly", "0.7", (wks[0].get("generated_at") or "")[:10]))
            for w in wks:
                urls.append((f"{SITE}/weekly/{w['week']}.html", "weekly", "0.6",
                             (w.get("generated_at") or "")[:10]))
    except Exception as e:  # noqa: BLE001
        print(f"  ! 주간 리포트 sitemap 병합 실패: {e}", file=sys.stderr)

    # 검색 아티클(/articles/) — 이 스크립트가 sitemap.xml 을 통째로 다시 쓰기 때문에
    # 아티클 URL 을 여기서 합치지 않으면 2시간마다 사라진다.
    if articles_lib is not None:
        try:
            urls.extend(articles_lib.sitemap_entries())
        except Exception as e:  # noqa: BLE001
            print(f"  ! 아티클 sitemap 병합 실패: {e}", file=sys.stderr)

    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, freq, prio, mod in urls:
        out.append("  <url>"
                   f"<loc>{E(loc)}</loc>"
                   + (f"<lastmod>{mod}</lastmod>" if mod else "")
                   + f"<changefreq>{freq}</changefreq><priority>{prio}</priority></url>")
    out.append("</urlset>")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 결과만 확인")
    ap.add_argument("--sitemap-only", action="store_true",
                    help="sitemap.xml 만 다시 쓴다(아티클 빌드에서 호출할 때)")
    args = ap.parse_args()

    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    items = [x for x in (data.get("items") or []) if x.get("key")]
    if not items:
        print("! markets.json 에 이슈가 없습니다. 아무것도 만들지 않습니다.", flush=True)
        return 1

    # 데이터가 오래됐을 때를 대비한 안전망 — 사생활·가십 항목은 페이지·사이트맵에서 뺀다.
    # 목록에서 빠지면 아래 '사라진 이슈 페이지 정리'가 해당 HTML도 지운다.
    clean = []
    for it in items:
        reason = blocked_reason(it.get("title", ""), it.get("question", ""),
                                it.get("event_title", ""))
        if reason:
            print(f"  · 가쉽·스캔들 제외('{reason}'): {it.get('key')} — {it.get('title')}")
            continue
        clean.append(it)
    items = clean
    if not items:
        print("! 필터를 지나 남은 이슈가 없습니다. 아무것도 만들지 않습니다.", flush=True)
        return 1

    order = {c: i for i, c in enumerate(CAT_ORDER)}
    items.sort(key=lambda x: (order.get(x.get("category"), 9), x.get("rank", 90),
                              -(float(x.get("volume_24h") or 0))))

    # 이슈 주소 — 코드형 key 는 검색어형 주소(한 번 정하면 data/issue_slugs.json 에 고정), 충돌 시 -2 …
    slug_map, slug_rec = issue_slugs.assign(items)
    # 옛 주소(코드형) 파일 → 새 주소. 아래 '사라진 이슈 페이지 정리'가 안내 페이지로 바꿀 때 쓴다.
    legacy_to_new = {f"{issue_slugs.legacy_slug(k)}.html": f"{s}.html"
                     for k, s in slug_map.items() if issue_slugs.legacy_slug(k) != s}

    # 같은 질문, 다른 출처 — 따라가는 쪽 이슈는 대표 이슈 페이지로 합친다(FAM.SAME_QUESTION).
    #   link_map : 링크용 주소표(따라가는 쪽 key → 대표 이슈 주소). 페이지 파일 이름은 slug_map 을 쓴다.
    dup_of = FAM.same_question_map(items)
    link_map = dict(slug_map)
    for dup, primary in dup_of.items():
        link_map[dup] = slug_map[primary]
        # 합친 이슈의 옛 주소는 대표 이슈로 바로 넘긴다(안내 페이지를 두 번 거치지 않게)
        old = f"{issue_slugs.legacy_slug(dup)}.html"
        if old in legacy_to_new:
            legacy_to_new[old] = f"{slug_map[primary]}.html"
    twins_of: dict[str, list] = {}
    for dup, primary in dup_of.items():
        twins_of.setdefault(primary, []).append(next(x for x in items if x["key"] == dup))

    # 이슈별 하루 기록 — 지금 값을 더하고(드라이런이 아니면 저장), 마감된 이슈를 고른다.
    hist = issue_history.record(issue_history.load(), data, slug_map)
    ended = ended_issues(hist, {it["key"] for it in items}, set(slug_map.values()))
    fam_groups = {f: [m for m in ms if m["key"] in slug_map] for f, ms in FAM.groups(items).items()}
    # 대표 이슈(15~20개) — 색인 유지 + 심층 보강. 나머지 이슈는 noindex,follow(허브로 연결)
    reps = DEPTH.representative_keys([it for it in items if it["key"] not in dup_of])
    # 정치 결과·분쟁 질문(FAM.is_sensitive) — noindex, 홈·허브 목록·sitemap 제외(2026-12-28)
    hidden = {it["key"] for it in items if FAM.is_sensitive(it)}
    items_pub = [it for it in items if it["key"] not in hidden]
    fam_pub = {f: ms for f, ms in fam_groups.items() if f not in FAM.SENSITIVE_FAMILIES}
    ended_pub = [r for r in ended if not FAM.is_sensitive(dict(r[2].get("meta") or {}, key=r[0]))]
    indexed_live = {slug_map[it["key"]] for it in items
                    if it["key"] not in dup_of and it["key"] not in hidden
                    and DEPTH.is_representative(it, reps)}

    if args.sitemap_only:
        indexed_ended = {slug for _, slug, _ in ended_pub if page_is_indexable(slug)}
        sitemap = render_sitemap(items, data, slug_map, ended, fam_pub, indexed_live, indexed_ended)
        if args.dry_run:
            print("(dry-run: sitemap.xml 을 쓰지 않았습니다)")
            return 0
        SITEMAP_PATH.write_text(sitemap, encoding="utf-8")
        n_art = len(articles_lib.sitemap_entries()) if articles_lib is not None else 0
        print(f"  → sitemap.xml ({sitemap.count('<loc>')}개 URL, "
              f"아티클 {n_art}개 · 색인 이슈 {len(indexed_live)}·허브 {len(fam_groups)}·마감 {len(indexed_ended)} 포함)")
        return 0

    pages: dict[str, str] = {}
    for it in items:
        if it["key"] in dup_of:
            # 따라가는 쪽 옛 주소 → 대표 이슈 페이지로 자동 이동하는 안내 페이지
            pages[f"{slug_map[it['key']]}.html"] = render_redirect_stub(
                f"{slug_map[dup_of[it['key']]]}.html", it.get("title", ""), merged=True)
            continue
        rep = DEPTH.is_representative(it, reps)
        tw = twins_of.get(it["key"])
        sens = it["key"] in hidden
        # 민감 주제가 아닌 페이지의 '관련 이슈'에는 민감 주제 질문을 걸지 않는다.
        pool = items if sens else items_pub
        doc = render_issue(it, pool, data, link_map, hist, fam_groups, rep=rep,
                           noindex=(not rep) or sens, twins=tw)
        # 대표여도 본문이 1,500자 미만이면 색인하지 않는다(P0 색인 정리 규칙).
        if rep and not sens and main_text_len(doc) < DEPTH.THIN_CHARS:
            doc = render_issue(it, pool, data, link_map, hist, fam_groups, rep=rep, noindex=True, twins=tw)
            indexed_live.discard(slug_map[it["key"]])
        pages[f"{slug_map[it['key']]}.html"] = doc
    indexed_ended: set[str] = set()
    for key, slug, ent in ended:
        sens = FAM.is_sensitive(dict(ent.get("meta") or {}, key=key))
        doc = render_ended(key, slug, ent, items_pub, link_map, data, noindex=sens)
        if sens:
            pass  # 민감 주제 마감 기록은 색인하지 않는다
        elif main_text_len(doc) < DEPTH.THIN_CHARS:
            doc = render_ended(key, slug, ent, items_pub, link_map, data, noindex=True)
        else:
            indexed_ended.add(slug)
        pages[f"{slug}.html"] = doc
    for fid, ms in fam_groups.items():
        pages[f"{FAM.group_slug(fid)}.html"] = render_group(fid, ms, data, link_map,
                                                           noindex=fid in FAM.SENSITIVE_FAMILIES)
    pages["index.html"] = render_hub(items_pub, data, link_map, ended_pub, fam_pub, reps)
    sitemap = render_sitemap(items, data, slug_map, ended, fam_pub, indexed_live, indexed_ended)

    if dup_of:
        print("  · 같은 질문 합침: " + ", ".join(f"{d} → {p}" for d, p in dup_of.items()))
    print(f"이슈 {len(items)}개(대표 {len(indexed_live)}개 색인 · 나머지 noindex,follow) + 마감 기록 "
          f"{len(ended)}개(색인 {len(indexed_ended)}개) + 주제 허브 {len(fam_groups)}개 → 페이지 {len(pages)}개 (+ sitemap.xml)")
    for it in items:
        s = slug_map[it["key"]]
        print(f"  - issues/{s}.html  ← {it.get('title')}" + ("  [대표]" if s in indexed_live else "  [noindex]"))

    if args.dry_run:
        print("(dry-run: 파일을 쓰지 않았습니다)")
        return 0

    issue_history.save(hist)
    issue_slugs.save_map(slug_rec)
    ISSUES_DIR.mkdir(parents=True, exist_ok=True)
    for name, html_doc in pages.items():
        (ISSUES_DIR / name).write_text(html_doc, encoding="utf-8")

    # 이슈별 OG 이미지 + index.html 초기 문구의 이슈 수 동기화
    build_og_images(items, slug_map, data)
    sync_index_count(len(items_pub))
    sync_index_home(items_pub, link_map, data)

    # 사라진 이슈 페이지 정리 — 지우지 않고 "새 주소로 이동" 안내 페이지로 바꾼다.
    # (검색엔진·블로그·X에 남은 구 주소가 404가 되지 않도록)
    by_title = {pretty_title(it.get("title", "")): slug_map[it["key"]] for it in items}
    stubs: list[pathlib.Path] = []
    removed = 0

    def stub_target(label: str, prev: str | None, name: str = "") -> str:
        # 코드형 옛 주소 → 검색어형 새 주소(제목이 바뀌어도 정확히 넘긴다)
        if name in legacy_to_new and legacy_to_new[name] in pages:
            return legacy_to_new[name]
        if prev and prev in legacy_to_new and legacy_to_new[prev] in pages:
            return legacy_to_new[prev]      # 예전 안내 페이지가 가리키던 코드형 주소도 새 주소로
        t = by_title.get(pretty_title(label))
        if t and f"{t}.html" in pages:
            return f"{t}.html"
        if prev and prev in pages:
            return prev
        return ""

    for p in sorted(ISSUES_DIR.glob("*.html")):
        if p.name in pages or p.name == "index.html":
            continue
        try:
            doc = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        prev = stub_target_of(doc)
        raw_label = stub_label_of(doc) if prev is not None else issue_title_of(doc)
        label = clean_stub_label(raw_label)
        target = stub_target(label, prev, p.name)
        # 제목을 아예 못 읽은 빈 페이지만 지운다. 제목이 있던 페이지는 라벨을 다듬지
        # 못했더라도(영문 → '') 구 주소가 404 되지 않도록 안내 페이지로 남긴다.
        if not label and not raw_label and prev is None:
            p.unlink()
            removed += 1
            continue
        p.write_text(render_redirect_stub(target, label), encoding="utf-8")
        stubs.append(p)

    # 쌓인 안내 페이지는 최대 개수까지만 남긴다(오래된 것부터 정리).
    if len(stubs) > MAX_REDIRECT_STUBS:
        # 매 실행마다 모든 안내 페이지를 다시 쓰므로 수정 시각은 사실상 이름순이다.
        # 주소를 옮긴 이슈(코드형 → 검색어형)의 옛 주소 안내 페이지는 맨 나중에 지운다.
        stubs.sort(key=lambda x: (x.name in legacy_to_new, x.stat().st_mtime))
        cut = len(stubs) - MAX_REDIRECT_STUBS
        for p in stubs[:cut]:
            p.unlink()
            removed += 1
        stubs = stubs[cut:]

    # 안내 페이지가 최대 개수를 넘어 정리되면, 주간 리포트(/weekly/)에 남은 옛 이슈 링크가 404가 된다.
    # 매 갱신마다 기존 호의 이슈 링크를 지금 있는 주소로 고친다(없는 이슈는 링크 대신 글자로).
    try:
        import build_weekly  # 같은 scripts/ 폴더
        build_weekly.repair_archive()
    except Exception as e:  # noqa: BLE001 — 주간 리포트 정리 실패가 이슈 갱신을 막지는 않는다
        print(f"  ! 주간 리포트 링크 정리 실패: {e}", file=sys.stderr)

    if stubs:
        print(f"  · 구 주소 안내 페이지 {len(stubs)}개 유지(0건이면 404 안 됨)")
    if removed:
        print(f"  · 정리한 페이지 {removed}개")

    SITEMAP_PATH.write_text(sitemap, encoding="utf-8")
    n_art = len(articles_lib.sitemap_entries()) if articles_lib is not None else 0
    print(f"  → sitemap.xml ({sitemap.count('<loc>')}개 URL, "
          f"아티클 {n_art}개 · 색인 이슈 {len(indexed_live)}·허브 {len(fam_groups)}·마감 {len(indexed_ended)} 포함)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
