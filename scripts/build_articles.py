#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
예측판(YECHEUKPAN) — 검색 아티클(/articles/) 생성 스크립트
=====================================================================

`data/articles.json` 을 읽어 다음을 만든다.

  articles/index.html        전체 아티클 목록(검색·카테고리 필터, 크롤러 진입 경로)
  articles/{slug}.html       개별 아티클 — 배경·비교표·상반된 시각·FAQ·내부 링크
  og/art-{slug}.png          SNS 공유용 OG 이미지(1200×630, Pillow 있을 때만)
  sitemap.xml                /articles/ 와 각 아티클 URL 이 빠지지 않게 갱신
                             (build_issue_pages.py 를 불러 한 곳에서 다시 쓴다)
  rss.xml                    RSS 2.0 피드 (build_rss.py)

- 표준 라이브러리만 사용한다. Pillow 가 없으면 OG 이미지만 건너뛴다.
- 베팅·투자 권유 표현은 쓰지 않는다. 공개 확률·해설·내부 링크만 담는다.
- 이슈 페이지(issues/)는 건드리지 않는다. 내부 링크는 markets.json 에 키가
  실제로 있을 때만 걸어, 마켓이 사라져도 깨진 링크가 남지 않게 한다.

사용법:  python3 scripts/build_articles.py [--dry-run] [--no-sitemap]
"""

from __future__ import annotations

import argparse
import html
import json
import pathlib
import re
import subprocess
import sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import articles_lib  # noqa: E402
import asset_refs  # noqa: E402
import issue_families as FAM  # noqa: E402
import source_label as SL  # noqa: E402

MARKETS_PATH = ROOT / "data" / "markets.json"
OG_DIR = ROOT / "og"

SITE = "https://yecheukpan.kr"
SITE_NAME = "예측판 YECHEUKPAN"
GA_ID = "G-D0QGKN71ZE"
ADSENSE = "ca-pub-3318185141094112"
CSS_VER = "20261219b"
SHARE_VER = "20261207sh1"          # assets/share.css · assets/share.js 캐시 무효화
AUTHOR_NAME = "예측판 운영자"
AUTHOR_URL = SITE + "/about.html"

# 아티클 포맷 3종(2026-12-19) — docs/article-formats.md 참고.
#   flash    속보형   : 그날의 숫자·뉴스만 짧게. 헤드라인 수치 중심, 배경 해설은 최소화
#   analysis 해설형   : 기존 78편의 기본 골격(배경·상반된 시각·관전 포인트)
#   guide    심층 가이드: 검색 수요가 있 evergreen 방법·기준 설명
FORMAT_LABELS = {
    "flash": ("속보형", "속보"),
    "analysis": ("해설형", "확률 리포트"),
    "guide": ("심층 가이드", "심층 가이드"),
}

E = html.escape


# ---------------------------------------------------------------------------
# 공통 머리말·꼬리말
# ---------------------------------------------------------------------------
def head(title: str, description: str, canonical: str, keywords: str = "",
         og_type: str = "article", og_image: str = "", published: str = "",
         jsonld: list | None = None, robots: str = "index,follow,max-image-preview:large") -> str:
    blocks = []
    for doc in jsonld or []:
        blocks.append('<script type="application/ld+json">\n'
                      + json.dumps(doc, ensure_ascii=False, indent=2)
                      + "\n</script>")
    ld = "\n".join(blocks)
    img = ""
    if og_image:
        img = f"""
<meta property="og:image" content="{E(og_image)}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:type" content="image/png">
<meta property="og:image:alt" content="{E(title)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{E(og_image)}">"""
    else:
        img = '\n<meta name="twitter:card" content="summary">'
    pub = (f'\n<meta property="article:published_time" content="{E(published)}T09:00:00+09:00">'
           if published else "")
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{E(title)}</title>
<meta name="description" content="{E(description)}">
{f'<meta name="keywords" content="{E(keywords)}">' if keywords else ''}
<meta name="robots" content="{E(robots)}">
<meta name="author" content="예측판 운영자">
<meta name="theme-color" content="#F3F5F8">
<meta name="google-site-verification" content="ThA5brScxksH1QMuJqSvX_Ec9ifUwkPqka6uS9mI-PQ" />
<meta name="naver-site-verification" content="cc59fdda09927e7f07209eee2b067ef3844a3022" />
<link rel="canonical" href="{E(canonical)}">
<link rel="alternate" type="application/rss+xml" title="예측판 확률 리포트" href="https://yecheukpan.kr/rss.xml">
<meta property="og:type" content="{E(og_type)}">
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:locale" content="ko_KR">
<meta property="og:title" content="{E(title)}">
<meta property="og:description" content="{E(description)}">
<meta property="og:url" content="{E(canonical)}">{img}{pub}
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700;800&display=swap">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/assets/style.css?v=20261207w2">
<link rel="stylesheet" href="/assets/articles.css?v={CSS_VER}">
<link rel="stylesheet" href="/assets/share.css?v={SHARE_VER}">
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
{ld}
</head>
"""


def header(active: str = "articles") -> str:
    art = ' aria-current="page"' if active == "articles" else ""
    iss = ' aria-current="page"' if active == "issues" else ""
    return f"""<body>

<header class="site-header">
  <div class="wrap hd-top">
    <a class="logo" href="/" aria-label="예측판 홈">
      <span class="logo-mark" aria-hidden="true">예</span>
      <span class="logo-txt"><b>예측판</b><i>YECHEUKPAN</i></span>
    </a>
    <nav class="hd-tabs" aria-label="예측판 메뉴">
      <a class="tab" href="/#/live">오늘의 확률</a>
      <a class="tab" href="/articles/"{art}>확률 리포트</a>
      <a class="tab" href="/#/talk">자유 수다방</a>
      <a class="tab" href="/#/guide">이슈 해설</a>
    </nav>
    <div class="hd-right">
      <a class="btn sm" href="/issues/"{iss}>이슈 전체</a>
    </div>
  </div>
</header>
"""


def subscribe_bar(source: str = "article") -> str:
    """주간 확률 리포트 구독 바 — footer() 앞에 붙는다. (무엇을·언제 받는지 먼저 쓴다)"""
    return f"""
<div class="wrap">
<section class="subbar" id="subscribe" data-yp-subscribe data-source="{source}" aria-labelledby="subbar-t">
  <div class="subbar-in">
    <div class="subbar-lead">
      <span class="subbar-lb">주간 확률 리포트</span>
      <b id="subbar-t">매주 월요일, 주간 확률 리포트 받기 (무료)</b>
      <span class="subbar-sub">지난주 방문자 투표와 시장 확률이 어디서 어긋났는지, 표본오차와 함께 월요일 아침에 정리합니다.</span>
    </div>
    <form class="subbar-form" novalidate>
      <label class="sr-only" for="subbar-email">이메일 주소</label>
      <input class="subbar-input" id="subbar-email" type="email" name="email" inputmode="email"
             autocomplete="email" placeholder="이메일 주소" required>
      <input class="subbar-hp" type="text" name="website" tabindex="-1" autocomplete="off" aria-hidden="true">
      <button class="subbar-btn" type="submit">주간 리포트 받기</button>
    </form>
  </div>
  <p class="subbar-msg" role="status" aria-live="polite" hidden></p>
  <p class="subbar-fine">광고·홍보 메일은 보내지 않습니다. 이메일 주소는 리포트 발송 목적으로만 저장하며, 요청하면 바로 삭제합니다.
    신청 주소에는 발송이 시작되는 대로 먼저 안내드립니다.
    <a href="/privacy.html">개인정보처리방침</a></p>
</section>
</div>
"""


def footer(source: str = "article") -> str:
    return subscribe_bar(source) + """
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
      <p><strong>문의</strong> · 데이터 오류 제보와 해설 보완 요청은
        <a href="/contact.html">문의하기</a> 폼으로 보내 주세요.</p>
      <p>© 2026 YECHEUKPAN. All rights reserved.</p>
    </div>
  </div>
</footer>

<script src="/assets/share.js?v=20261207sh1" defer></script>
<script src="/assets/config.js?v=20261128emb"></script>
<script src="/assets/subscribe.js?v=20261211wk" defer></script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# 이슈 내부 링크 — markets.json 에 실제로 있는 마켓만
# ---------------------------------------------------------------------------
MARKET_ASOF = ""   # markets.json updated_at — 관련 확률 목록의 '기준 시각' 라벨에 쓴다


def market_index() -> dict:
    global MARKET_ASOF
    try:
        data = json.loads(MARKETS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    MARKET_ASOF = str(data.get("updated_at") or "")
    items = [it for it in (data.get("items") or []) if it.get("key")]
    idx = {it["key"]: it for it in items}
    # 같은 질문을 대표 이슈 페이지로 합친 경우, 따라가는 쪽 key 는 대표 이슈로 연결한다.
    for dup, primary in FAM.same_question_map(items).items():
        idx[dup] = idx[primary]
    return idx


def kst_short(iso: str) -> str:
    """'2026-12-19T18:35:35+09:00' → '2026-12-19 18:35 (KST)'."""
    m = re.match(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})", str(iso or ""))
    return f"{m.group(1)} {m.group(2)} (KST)" if m else str(iso or "")


def source_names(a: dict) -> str:
    """아티클 숫자의 출처 이름 — 헤드라인 수치 출처(시세·지표) + 확률 출처."""
    hn = a.get("headline_number") or {}
    name = str(hn.get("source") or "").split(" · ")[0].strip()
    prob = SL.label()
    if not name:
        return prob
    if prob in name:
        return name
    return f"{name}(시세·지표), {prob}(확률)"


def src_line(a: dict, what: str = "") -> str:
    """표·요약 아래에 붙이는 '출처 · 기준 시각' 한 줄."""
    head = f"{what} " if what else ""
    return (f'<p class="art-src">{E(head)}출처 · {E(source_names(a))} · '
            f'데이터 기준 {E(str(a.get("data_as_of") or ""))}</p>')


def delta_html(v) -> str:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return '<i class="flat">—</i>'
    if abs(v) < 0.05:
        return '<i class="flat">변동 없음</i>'
    cls = "up" if v > 0 else "down"
    return f'<i class="{cls}">{"+" if v > 0 else "−"}{abs(v):.1f}%p</i>'


def related_links(keys: list, idx: dict) -> list:
    out = []
    seen = set()
    for key in keys or []:
        it = idx.get(key)
        if not it:
            continue
        slug = articles_lib.slug_of(it.get("key") or key)
        if slug in seen or not (ROOT / "issues" / f"{slug}.html").exists():
            continue
        seen.add(slug)
        src = it.get("source") or ""
        badge = SL.cls(src)
        try:
            yes = float(it.get("yes"))
        except (TypeError, ValueError):
            yes = None
        out.append({
            "href": f"/issues/{slug}.html",
            "title": it.get("title") or key,
            "source": src,
            "badge": badge,
            "yes": f"{yes:.1f}%" if yes is not None else "—",
            "delta": delta_html(it.get("change_24h")),
        })
    return out


def related_block(article: dict, idx: dict, others: dict) -> str:
    rows = related_links(article.get("related_keys"), idx)
    parts = []
    if rows:
        lis = "\n".join(
            f'        <li><a href="{r["href"]}"><span class="ip-r-t">{E(r["title"])}</span>'
            f'<span class="ip-r-v"><span class="src-tag {r["badge"]}" title="{E(SL.tip(r["source"]))}">{E(SL.tag(r["source"]))}</span> '
            f'{r["yes"]} {r["delta"]}</span></a></li>'
            for r in rows
        )
        parts.append(f"""      <section class="ip-sec" id="related-issues">
        <h2>이 글에 나온 확률·이슈 페이지</h2>
        <ul class="ip-related">
{lis}
        </ul>
        <p class="art-src">확률 출처 · {E(SL.label())} · 기준 {E(kst_short(MARKET_ASOF))} (이 페이지를 만든 시점의 저장값)</p>
        <p class="ip-small">숫자를 누르면 실시간 확률 페이지로 이동합니다. 글에 적힌 값은 작성 시점의 저장값이고,
          이슈 페이지에서는 1분 실시간 갱신 항목과 2시간 저장값 항목을 구분해 표시합니다.</p>
      </section>""")

    arts = [others[s] for s in (article.get("related_articles") or []) if s in others]
    if not arts:
        # related_articles 를 지정하지 않은 글도 막다른 길이 되지 않게,
        # 같은 카테고리의 최신 글 3편을 대신 건다.
        arts = [a for a in sorted(others.values(),
                                  key=lambda x: str(x.get("published") or ""), reverse=True)
                if a.get("slug") != article.get("slug")
                and a.get("category") == article.get("category")][:3]
    if arts:
        lis = "\n".join(
            f'        <li><a href="/articles/{a["slug"]}.html"><span class="ip-r-t">{E(a["title"])}</span>'
            f'<span class="ip-r-v"><span class="art-tag">{E(articles_lib.CAT_LABEL.get(a.get("category"), "리포트"))}</span> '
            f'{E(str(a.get("published") or ""))}</span></a></li>'
            for a in arts
        )
        parts.append(f"""      <section class="ip-sec">
        <h2>다른 확률 리포트</h2>
        <ul class="ip-related">
{lis}
        </ul>
      </section>""")
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# 공유(퍼가기) 바 — 아티클·이슈·수다방이 같은 마크업/스크립트를 쓴다
# ---------------------------------------------------------------------------
def share_summary(a: dict) -> str:
    """톡방에 붙일 한 줄 요약 — dek(부제)를 쓰고, 없으면 lead 첫 문장."""
    text = re.sub(r"\s+", " ", str(a.get("dek") or "")).strip()
    if not text:
        lead = re.sub(r"\s+", " ", str(a.get("lead") or "")).strip()
        text = re.split(r"(?<=[.!?])\s", lead)[0] if lead else ""
    if len(text) > 160:
        text = text[:158].rstrip() + "…"
    return text


def share_bar(title: str, text: str, url: str, kind: str = "article",
              ident: str = "", label: str = "이 리포트 퍼가기",
              primary: str = "톡방에 요약+링크 복사", extra_class: str = "") -> str:
    """[data-share-bar] 한 벌 — 제목·요약·주소를 data 속성으로 넘기고,
    실제 복사·공유는 assets/share.js 가 처리한다."""
    cls = ("sh-bar " + extra_class).strip()
    return f"""      <div class="{cls}" data-share-bar data-share-kind="{E(kind)}" data-share-id="{E(ident)}"
           data-share-title="{E(title)}" data-share-text="{E(text)}" data-share-url="{E(url)}"
           role="group" aria-label="{E(label)}">
        <span class="sh-lb">{E(label)}</span>
        <button class="btn primary sm" type="button" data-share="summary">{E(primary)}</button>
        <button class="btn sm" type="button" data-share="link">링크 복사</button>
        <button class="btn sm" type="button" data-share="native">공유하기</button>
        <button class="btn sm" type="button" data-share="x">X에 공유</button>
      </div>"""


# ---------------------------------------------------------------------------
# 개별 아티클
# ---------------------------------------------------------------------------
def render_table(tbl: dict, a: dict | None = None) -> str:
    if not tbl:
        return ""
    head_cells = "".join(f"<th>{E(h)}</th>" for h in tbl.get("head") or [])
    rows = []
    for row in tbl.get("rows") or []:
        cells = "".join(f"<td>{c}</td>" for c in row)
        rows.append(f"          <tr>{cells}</tr>")
    return f"""      <div class="art-table">
        <table>
          <caption>{E(tbl.get("caption") or "")}</caption>
          <thead><tr>{head_cells}</tr></thead>
          <tbody>
{chr(10).join(rows)}
          </tbody>
        </table>
        <p class="art-note">{E(tbl.get("note") or "")}</p>
        {src_line_tbl(tbl, a)}
      </div>"""


def src_line_tbl(tbl: dict, a: dict | None) -> str:
    """표 아래 출처·기준 시각. 표에 source 가 따로 있으면 그것을 쓴다."""
    if not a:
        return ""
    if tbl.get("source"):
        return (f'<p class="art-src">표 출처 · {E(str(tbl["source"]))} · '
                f'데이터 기준 {E(str(a.get("data_as_of") or ""))}</p>')
    return src_line(a, "표")


def _read_minutes(a: dict) -> int:
    """본문 글자수로 어림한 읽기 시간(한국어 500자/분)."""
    raw = " ".join([str(a.get("lead") or "")] +
                  [str(s.get("html") or "") for s in (a.get("sections") or [])])
    text = re.sub(r"<[^>]+>", " ", raw)
    text = re.sub(r"\s+", "", text)
    return max(2, round(len(text) / 500))


def daily_notice(a: dict, weeks_by_slug: dict) -> str:
    """하루 시황 기록 글 맨 위 안내 — 주간 묶음 페이지로 이어 준다."""
    w = weeks_by_slug.get(articles_lib.digest_of(a) or "")
    if not w:
        return ""
    return f"""      <div class="art-daily-note">
        <p><strong>하루 시황 기록</strong> · 이 글은 {E(kday(str(a.get("published") or "")))} 하루의 숫자를 정리한 기록입니다.
          같은 주의 흐름은 <a href="/articles/{articles_lib.digest_slug(w["id"])}.html">{E(week_title(w))}</a>에서
          날짜별 핵심 숫자와 함께 이어 읽을 수 있습니다.</p>
      </div>"""


def render_article(a: dict, doc: dict, others: dict, idx: dict, og_url: str,
                   weeks_by_slug: dict | None = None) -> str:
    url = f"{SITE}/articles/{a['slug']}.html"
    daily = articles_lib.is_daily(a)
    cats = articles_lib.CAT_LABEL.get(a.get("category"), "리포트")
    icon = articles_lib.CAT_ICON.get(a.get("category"), "📄")
    hn = a.get("headline_number") or {}
    fmt = a.get("format") if a.get("format") in FORMAT_LABELS else "analysis"
    fmt_label, fmt_tag = FORMAT_LABELS[fmt]
    pub_day = str(a.get("published") or "")
    upd_day = str(a.get("updated") or a.get("published") or "")
    read_min = _read_minutes(a)

    ld_article = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Article",
                "@id": url + "#article",
                "headline": a["title"],
                "description": a.get("description", ""),
                "datePublished": str(a.get("published")) + "T09:00:00+09:00",
                "dateModified": str(a.get("updated") or a.get("published")) + "T09:00:00+09:00",
                "inLanguage": "ko-KR",
                "mainEntityOfPage": {"@type": "WebPage", "@id": url},
                "isAccessibleForFree": True,
                "articleSection": cats,
                "keywords": ", ".join(a.get("keywords") or []),
                **({"image": og_url} if og_url else {}),
                "author": {"@type": "Person", "name": AUTHOR_NAME, "url": AUTHOR_URL},
                "editor": {"@type": "Person", "name": AUTHOR_NAME, "url": AUTHOR_URL},
                "publisher": {
                    "@type": "Organization",
                    "name": "YECHEUKPAN",
                    "url": SITE + "/",
                },
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "예측판", "item": SITE + "/"},
                    {"@type": "ListItem", "position": 2, "name": "확률 리포트", "item": SITE + "/articles/"},
                    {"@type": "ListItem", "position": 3, "name": a["title"], "item": url},
                ],
            },
        ],
    }
    faq = a.get("faq") or []
    if faq:
        ld_article["@graph"].append({
            "@type": "FAQPage",
            "@id": url + "#faq",
            "mainEntity": [
                {"@type": "Question", "name": f["q"],
                 "acceptedAnswer": {"@type": "Answer", "text": f["a"]}}
                for f in faq
            ],
        })

    points = "".join(f"<li>{E(p)}</li>" for p in a.get("points") or [])
    toc = "".join(
        f'<li><a href="#{s["id"]}">{E(s["h2"])}</a></li>' for s in a.get("sections") or []
    )
    secs = "\n".join(
        f'      <section class="ip-sec art-sec" id="{s["id"]}">\n'
        f'        <h2>{E(s["h2"])}</h2>\n'
        f'        {s.get("html", "")}\n'
        f"      </section>"
        for s in a.get("sections") or []
    )
    faq_html = ""
    if faq:
        qa = "\n".join(
            f'          <p class="faq-q">{E(f["q"])}</p>\n'
            f'          <p class="faq-a">{E(f["a"])}</p>'
            for f in faq
        )
        faq_html = f"""      <section class="ip-sec" id="faq">
        <h2>자주 묻는 질문</h2>
        <div class="art-faq">
{qa}
        </div>
      </section>"""

    table_html = render_table(a.get("table") or {}, a)
    # 주제와 같이 움직이는 참고 자산(코인·국내주·미국주) — 투자 권유 아님 표.
    #   articles.json 에 ref_topic / ref_assets 를 넣으면 그 주제·항목을 우선 쓴다.
    ref_text = " ".join([
        a.get("title", ""), a.get("dek", ""), a.get("lead", ""),
        " ".join(a.get("keywords") or []),
    ])
    ref_section = asset_refs.render(
        ref_text, a.get("category", ""), a.get("ref_topic") or "",
        a.get("ref_assets") or None, a.get("title") or "",
    )
    first_link = related_links((a.get("related_keys") or [])[:1], idx)
    live_btn = (f'<a class="btn primary sm" href="{first_link[0]["href"]}">실시간 확률 보기 →</a>'
                if first_link else "")
    # 퍼가기 바 — 본문 상단(제목 아래)와 하단 CTA 앞. 제목+한 줄 요약+링크를 복사한다.
    sh_top = share_bar(a["title"], share_summary(a), url, kind="article", ident=a["slug"])
    sh_foot = share_bar(a["title"], share_summary(a), url, kind="article", ident=a["slug"],
                        label="이 리포트가 도움이 됐다면", extra_class="sh-bar-foot")
    tags = "".join(f'<a class="art-chip" href="/articles/?cat={E(a.get("category", ""))}">#{E(k)}</a>'
                   for k in (a.get("keywords") or [])[:6])

    flash = ""
    if hn:
        flash = f"""      <div class="art-flash">
        <div>
          <span class="art-flash-lb">{E(hn.get("label", "시장이 보는 확률"))}</span>
          <div class="art-flash-num">{E(hn.get("value", ""))}</div>
          <p class="art-flash-src">출처 {E(hn.get("source", ""))} · 데이터 기준 {E(a.get("data_as_of", ""))}</p>
        </div>
        <div class="art-flash-side">
          <p>숫자는 시장 참가자들이 매긴 기대값이며 결과를 보장하지 않습니다.</p>
          {live_btn}
        </div>
      </div>"""

    # 포맷별 마무리 문단 — 같은 상용구를 모든 글에 반복하지 않는다.
    if fmt == "guide":
        closing_note = (
            "이 글은 예측판이 매일 수집하는 해외 공개 예측 데이터(비베팅 정보 지표)를 어떻게 읽는지 설명하는 "
            "심층 가이드입니다. 본문에 든 확률 수치는 작성 시점의 예시이며 이후 달라질 수 있습니다. "
            "특정 자산의 매수·매도나 베팅을 권유하지 않고, 예측시장으로 연결되는 링크도 제공하지 않습니다. "
            "데이터 산출 방식과 한계는 <a href=\"/about.html\">서비스 소개</a>, 책임 범위는 "
            "<a href=\"/disclaimer.html\">면책 고지</a>에 밝혀 두었습니다.")
    elif fmt == "flash":
        closing_note = (
            "이 글은 작성 시점의 확률과 지표를 빠르게 정리한 속보형 리포트입니다. 수치는 이후 달라질 수 있으며, "
            "배경과 판정 기준은 이슈 페이지와 <a href=\"/about.html\">서비스 소개</a>에서 함께 확인하세요. "
            "책임 범위는 <a href=\"/disclaimer.html\">면책 고지</a>에 있습니다.")
    else:
        closing_note = (
            "확률 리포트는 예측판이 매일 수집하는 해외 공개 예측 데이터(비베팅 정보 지표)를 바탕으로, "
            "배경과 상반된 시각을 함께 정리하는 해설입니다. 수치는 작성 시점의 저장값이며 이후 달라질 수 있습니다. "
            "특정 자산의 매수·매도나 베팅을 권유하지 않고, 예측시장으로 연결되는 링크도 제공하지 않습니다. "
            "데이터 산출 방식과 한계는 <a href=\"/about.html\">서비스 소개</a>, "
            "책임 범위는 <a href=\"/disclaimer.html\">면책 고지</a>에 밝혀 두었습니다.")

    return (head(
        title=a.get("seo_title") or a["title"],
        description=a.get("description", ""),
        canonical=url,
        keywords=", ".join(a.get("keywords") or []),
        og_type="article",
        og_image=og_url,
        published=str(a.get("published") or ""),
        jsonld=[ld_article],
        # 하루 시황 기록은 개별 페이지를 색인하지 않고 주간 묶음 페이지를 색인한다(articles_lib.is_daily).
        # 지난 날짜형 시황 글도 noindex,follow(articles_lib.is_indexable — 2026-12-24).
        robots=robots_of(a),
    ) + header("articles") + f"""
<main class="wrap">
  <nav class="ip-crumb" aria-label="페이지 위치">
    <a href="/">예측판 홈</a><span aria-hidden="true">›</span><a href="/articles/">확률 리포트</a>
    <span aria-hidden="true">›</span><em>{E(cats)}</em>
  </nav>

  <article class="page ip-page art-page">
    <div class="page-in">

      <header class="ip-head">
        <span class="ctag {E(a.get("category", "economy"))}">{icon} {E(cats)}</span>
        <span class="art-tag">{E(fmt_tag)}</span>
        <h1>{E(a["title"])}</h1>
        <p class="art-dek">{E(a.get("dek", ""))}</p>
        <p class="ip-meta-line">
          <span>작성 <b>{E(AUTHOR_NAME)}</b></span>
          <span>발행 <b>{E(pub_day)}</b></span>
          <span>최종 수정 <b>{E(upd_day)}</b></span>
          <span>데이터 기준 <b>{E(a.get("data_as_of", ""))}</b></span>
          <span>읽기 약 <b>{read_min}분</b></span>
          <span>출처 <b>{E(source_names(a))}</b></span>
        </p>
      </header>

{daily_notice(a, weeks_by_slug or {}) if daily else ""}

{sh_top}

{flash}

      <p class="art-lead">{E(a.get("lead", ""))}</p>

      <div class="art-points">
        <span class="art-points-h">{'핵심 요약' if fmt in ('guide', 'flash') else '3줄 요약'}</span>
        <ul>{points}</ul>
        {src_line(a)}
      </div>

      <nav class="art-toc" aria-label="목차">
        <span class="art-toc-h">목차</span>
        <ol>{toc}</ol>
      </nav>

{table_html}

{secs}

{ref_section}

{faq_html}

{related_block(a, idx, others)}

      <section class="ip-sec">
        <h2>{'이 가이드를 읽는 기준' if fmt == 'guide' else '이 리포트를 읽는 기준'}</h2>
        <p class="ip-small">{closing_note}</p>
        <div class="art-tags">{tags}</div>
      </section>

      <div class="ip-note">
        <p><strong>안내</strong> · 예측판은 글로벌 공개 시장의 확률을 한국어로 정리하는 정보 사이트입니다.
          회원가입·입금·베팅·거래 기능이 없습니다. 확률은 결과를 보장하지 않으며 투자 판단의 근거가 될 수 없습니다.</p>
        <p class="ip-small">작성 {E(AUTHOR_NAME)} · 발행 {E(pub_day)} · 최종 수정 {E(upd_day)} ·
          데이터 기준 {E(a.get("data_as_of", ""))} · 오류 제보는 <a href="/contact.html">문의하기</a> 폼으로 보내 주세요.
          편집 원칙과 정정 이력은 <a href="/about.html">서비스 소개</a>에 있습니다.</p>
      </div>

{sh_foot}

      <p class="ip-actions">
        <a class="btn primary" href="/#/live">홈에서 오늘의 확률 보기</a>
        <a class="btn" href="/weekly/">이번 주 주간 리포트 — 투표 vs 시장</a>
        <a class="btn" href="/articles/">확률 리포트 전체</a>
        <a class="btn ghost" href="/issues/">이슈 전체 목록</a>
        <a class="btn ghost" href="/#/talk">자유 수다방에서 의견 남기기</a>
      </p>

    </div>
  </article>
</main>
""" + footer("article"))


# ---------------------------------------------------------------------------
# 아티클 목록
# ---------------------------------------------------------------------------
def render_card(a: dict, idx: dict) -> str:
    cats = articles_lib.CAT_LABEL.get(a.get("category"), "리포트")
    icon = articles_lib.CAT_ICON.get(a.get("category"), "📄")
    hn = a.get("headline_number") or {}
    fmt = a.get("format") if a.get("format") in FORMAT_LABELS else "analysis"
    fmt_badge = (f'<span class="art-fmt">{E(FORMAT_LABELS[fmt][0])}</span>'
                 if fmt != "analysis" else "")
    flash = ""
    if hn:
        flash = (f'<span class="art-card-num">{E(hn.get("value", ""))}</span>'
                 f'<span class="art-card-numlb">{E(hn.get("label", ""))}</span>')
    return f"""        <a class="art-card" href="/articles/{a['slug']}.html"
           data-cat="{E(a.get("category", ""))}" data-q="{E((a['title'] + ' ' + ' '.join(a.get('keywords') or [])).lower())}">
          <div class="art-card-top">
            <span class="ctag {E(a.get("category", "economy"))}">{icon} {E(cats)}</span>
            {fmt_badge}
            <span class="art-card-date">{E(str(a.get("published") or ""))}</span>
          </div>
          <h2 class="art-card-t">{E(a["title"])}</h2>
          <p class="art-card-d">{E(a.get("dek", ""))}</p>
          <div class="art-card-foot">{flash}</div>
        </a>"""


def render_index(items: list, doc: dict, idx: dict, weeks: list | None = None) -> str:
    # 하루 시황 기록은 카드로 늘어놓지 않고 아래 '주간 묶음' 목록으로 보여 준다.
    items = [a for a in items if not articles_lib.is_daily(a)]
    url = f"{SITE}/articles/"
    title = "확률 리포트 — 시장 확률로 읽는 금리·코인 해설 | 예측판"
    desc = ("금리·코인·AI 이슈를 글로벌 예측시장의 확률 데이터로 풀어 쓰는 예측판의 검색형 해설 아카이브입니다. "
            "핵심 확률 비교표, 상반된 시각, 자주 묻는 질문을 함께 담았습니다.")
    cards = "\n".join(render_card(a, idx) for a in items)
    cats = []
    for a in items:
        c = a.get("category")
        if c and c not in cats:
            cats.append(c)
    chips = ['<button class="art-chip on" type="button" data-cat="all" aria-pressed="true">전체</button>']
    for c in cats:
        chips.append(f'<button class="art-chip" type="button" data-cat="{E(c)}" aria-pressed="false">'
                     f'{articles_lib.CAT_ICON.get(c, "")} {E(articles_lib.CAT_LABEL.get(c, c))}</button>')

    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "CollectionPage",
                "@id": url,
                "url": url,
                "name": "확률 리포트",
                "description": desc,
                "inLanguage": "ko-KR",
                "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": SITE + "/"},
            },
            {
                "@type": "ItemList",
                "itemListElement": [
                    {"@type": "ListItem", "position": i + 1,
                     "url": f"{SITE}/articles/{a['slug']}.html", "name": a["title"]}
                    for i, a in enumerate(items)
                ] + [
                    {"@type": "ListItem", "position": len(items) + j + 1,
                     "url": f"{SITE}/articles/{articles_lib.digest_slug(w['id'])}.html", "name": week_title(w)}
                    for j, w in enumerate(weeks or []) if w.get("indexable")
                ],
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "예측판", "item": SITE + "/"},
                    {"@type": "ListItem", "position": 2, "name": "확률 리포트", "item": url},
                ],
            },
        ],
    }

    return (head(title=title, description=desc, canonical=url,
                 keywords="확률 리포트, 금리 전망, 비트코인 전망, 시장 확률 해설, 예측시장, 경제 해설, 예측판",
                 og_type="website", jsonld=[ld])
            + header("articles") + f"""
<main class="wrap">
  <nav class="ip-crumb" aria-label="페이지 위치">
    <a href="/">예측판 홈</a><span aria-hidden="true">›</span><em>확률 리포트</em>
  </nav>

  <article class="page ip-page art-page">
    <div class="page-in">

      <header class="ip-head">
        <span class="art-tag">검색형 해설 아카이브</span>
        <h1>확률 리포트</h1>
        <p class="art-dek">금리·코인·AI 이슈를 글로벌 예측시장의 확률 데이터로 풀어 씁니다.
          숫자만 나열하지 않고, 배경과 상반된 시각, 그리고 무엇을 지켜봐야 하는지를 함께 담았습니다.</p>
      </header>

      <div class="art-intro">
        <p><strong>무엇을 담나요</strong> — 한 이슈를 ① 지금 시장이 매긴 확률 ② 핵심 확률 비교표
          ③ 배경과 상반된 시각 ④ 리스크·관전 포인트 ⑤ 자주 묻는 질문 순서로 정리합니다.
          수치는 해외 공개 예측 데이터가 공개한 값을 그대로 옮긴 것이며, 글마다 데이터 기준 시각을 밝힙니다.
          글은 <strong>속보형(짧은 수치 정리) · 해설형(배경·상반된 시각) · 심층 가이드(방법·기준 설명)</strong> 세 가지
          포맷으로 나뉩니다. 비트코인·코스피 같은 하루짜리 시황 기록은 주 단위 묶음 페이지로 모아 보여 줍니다.</p>
        <p><strong>누가 쓰나요</strong> — 예측판 운영자가 직접 작성하고 검토합니다. 자동 번역문을 그대로 싣지 않으며,
          모든 글에 작성자·발행일·최종 수정일과 출처, 문의 창구를 표시합니다. 편집 원칙과 AI 보조 사용 안내는 <a href="/about.html">서비스 소개</a>에 있습니다.</p>
        <p><strong>무엇을 하지 않나요</strong> — 베팅·거래·투자 권유는 하지 않습니다. 예측판은 매매 기능이 없는 정보 사이트이고,
          예측시장으로 연결되는 링크나 제휴 코드도 제공하지 않습니다.</p>
      </div>

      <div class="art-filter">
        <div class="art-chips" id="art-chips">{''.join(chips)}</div>
        <label class="art-search">
          <span class="sr-only">리포트 검색</span>
          <input type="search" id="art-q" placeholder="금리, 비트코인, FOMC…" autocomplete="off">
        </label>
      </div>

      <p class="art-count" id="art-count">리포트 {len(items)}편</p>

      <div class="art-grid" id="art-grid">
{cards}
      </div>
      <p class="art-empty" id="art-empty" hidden>조건에 맞는 리포트가 없습니다. 다른 키워드로 찾아보세요.</p>

{digest_list_block(weeks or [])}

      <section class="ip-sec">
        <h2>함께 보면 좋은 페이지</h2>
        <ul class="ip-related">
          <li><a href="/issues/"><span class="ip-r-t">이슈 전체 — 오늘의 확률 한눈에 보기</span><span class="ip-r-v">이슈 허브</span></a></li>
          <li><a href="/weekly/"><span class="ip-r-t">주간 리포트 — 예측판 투표 vs 시장 확률</span><span class="ip-r-v">매주 비교</span></a></li>
          <li><a href="/#/talk"><span class="ip-r-t">자유 수다방 — 오늘 시장 이야기</span><span class="ip-r-v">커뮤니티</span></a></li>
          <li><a href="/#/guide"><span class="ip-r-t">숫자를 읽는 네 가지 규칙</span><span class="ip-r-v">이슈 해설</span></a></li>
          <li><a href="/about.html"><span class="ip-r-t">데이터 출처와 산출 방식</span><span class="ip-r-v">서비스 소개</span></a></li>
          <li><a href="/disclaimer.html"><span class="ip-r-t">확률의 한계와 책임 범위</span><span class="ip-r-v">면책 고지</span></a></li>
        </ul>
      </section>

      <div class="ip-note">
        <p><strong>안내</strong> · 예측판은 글로벌 공개 시장의 확률을 한국어로 정리하는 정보 사이트입니다.
          회원가입·입금·베팅·거래 기능이 없습니다. 확률은 결과를 보장하지 않으며 투자 판단의 근거가 될 수 없습니다.</p>
      </div>

      <p class="ip-actions">
        <a class="btn primary" href="/#/live">홈에서 오늘의 확률 보기</a>
        <a class="btn" href="/issues/">이슈 전체 목록</a>
      </p>

    </div>
  </article>
</main>

<script>
(function () {{
  var chips = document.querySelectorAll("#art-chips .art-chip");
  var cards = Array.prototype.slice.call(document.querySelectorAll("#art-grid .art-card"));
  var q = document.getElementById("art-q");
  var cnt = document.getElementById("art-count");
  var empty = document.getElementById("art-empty");
  var cat = "all";

  function apply() {{
    var kw = (q && q.value || "").trim().toLowerCase();
    var shown = 0;
    cards.forEach(function (c) {{
      var okCat = cat === "all" || c.getAttribute("data-cat") === cat;
      var okKw = !kw || (c.getAttribute("data-q") || "").indexOf(kw) > -1;
      var show = okCat && okKw;
      c.hidden = !show;
      if (show) shown++;
    }});
    if (cnt) cnt.textContent = "리포트 " + shown + "편";
    if (empty) empty.hidden = shown > 0;
  }}

  Array.prototype.forEach.call(chips, function (b) {{
    b.addEventListener("click", function () {{
      cat = b.getAttribute("data-cat");
      Array.prototype.forEach.call(chips, function (o) {{
        var on = o === b;
        o.classList.toggle("on", on);
        o.setAttribute("aria-pressed", on ? "true" : "false");
      }});
      apply();
    }});
  }});
  if (q) q.addEventListener("input", apply);

  var m = /[?&]cat=([a-z]+)/.exec(location.search);
  if (m) {{
    Array.prototype.forEach.call(chips, function (o) {{
      if (o.getAttribute("data-cat") === m[1]) o.click();
    }});
  }}
}})();
</script>
""" + footer("article-index"))


# ---------------------------------------------------------------------------
# 주간 시황 기록 묶음 — 하루 시황 기록(articles_lib.is_daily)을 주 단위로 모은 색인 페이지
# ---------------------------------------------------------------------------
def kday(iso_day: str) -> str:
    """'2026-12-18' → '12월 18일'."""
    try:
        d = date.fromisoformat(iso_day[:10])
    except ValueError:
        return iso_day
    return f"{d.month}월 {d.day}일"


def week_range(w: dict) -> str:
    s, e = w["start"], w["end"]
    if s.month == e.month:
        return f"{s.month}월 {s.day}일~{e.day}일"
    return f"{s.month}월 {s.day}일~{e.month}월 {e.day}일"


def week_title(w: dict) -> str:
    return f"{week_range(w)} 시황 기록 묶음"


def digest_src(a: dict) -> str:
    """묶음 표의 '출처 · 기준 시각' 칸. 헤드라인 출처에 시각이 이미 있으면 그대로 쓴다."""
    hn = a.get("headline_number") or {}
    src = str(hn.get("source") or SL.label()).strip()
    if re.search(r"\d{1,2}:\d{2}", src):
        return src
    return f"{src} · 데이터 기준 {a.get('data_as_of') or ''}"


def series_counts(w: dict) -> list:
    counts: dict[str, list] = {}
    for a in w["items"]:
        sid, name = articles_lib.series_of(a)
        counts.setdefault(sid, [name, 0])[1] += 1
    order = [sid for sid, _, _ in articles_lib.SERIES] + ["etc"]
    return [(sid, counts[sid][0], counts[sid][1]) for sid in order if sid in counts]


def render_digest(w: dict, prev_w: dict | None, next_w: dict | None) -> str:
    slug = articles_lib.digest_slug(w["id"])
    url = f"{SITE}/articles/{slug}.html"
    n = len(w["items"])
    sc = series_counts(w)
    sc_txt = ", ".join(f"{name} {cnt}편" for _, name, cnt in sc)
    upd = max(str(a.get("updated") or a.get("published") or "") for a in w["items"])[:10]
    title = f"{w['start'].year}년 {week_title(w)} — 하루 시황 리포트 {n}편 | 예측판"
    desc = (f"{w['start'].year}년 {week_range(w)} 예측판이 날마다 쓴 시황 리포트 {n}편({sc_txt})의 "
            "핵심 숫자와 요약을 출처·기준 시각과 함께 한 페이지에 모았습니다.")

    # 시리즈별 핵심 숫자 표
    tables = []
    for sid, name, cnt in sc:
        rows = []
        for a in w["items"]:
            if articles_lib.series_of(a)[0] != sid:
                continue
            hn = a.get("headline_number") or {}
            rows.append(
                f'          <tr><td>{E(kday(str(a.get("published") or "")))}</td>'
                f'<td><a href="/articles/{a["slug"]}.html"><b>{E(str(hn.get("value") or "—"))}</b></a></td>'
                f'<td>{E(str(hn.get("label") or a.get("title") or ""))}</td>'
                f'<td>{E(digest_src(a))}</td></tr>')
        tables.append(f"""      <section class="ip-sec" id="sum-{sid}">
        <h2>{E(name)} — 날짜별 핵심 숫자 ({cnt}편)</h2>
        <div class="art-table">
          <table>
            <caption>{E(week_range(w))} {E(name)} 하루 기록의 대표 수치</caption>
            <thead><tr><th>날짜</th><th>핵심 숫자</th><th>무엇을 쟀나</th><th>출처 · 기준 시각</th></tr></thead>
            <tbody>
{chr(10).join(rows)}
            </tbody>
          </table>
          <p class="art-note">숫자를 누르면 그날의 전체 리포트가 열립니다. 확률은 시장 참가자들이 매긴 값이며 결과를 보장하지 않습니다.</p>
        </div>
      </section>""")

    # 날짜별 요약
    entries = []
    for a in w["items"]:
        _, name = articles_lib.series_of(a)
        pts = "".join(f"<li>{E(p)}</li>" for p in (a.get("points") or [])[:4])
        entries.append(f"""        <article class="art-day" id="{E(a['slug'])}">
          <h3><span class="art-day-d">{E(kday(str(a.get("published") or "")))} · {E(name)}</span>
            <a href="/articles/{a['slug']}.html">{E(a["title"])}</a></h3>
          <p class="art-dek">{E(a.get("dek", ""))}</p>
          <ul>{pts}</ul>
          {src_line(a)}
        </article>""")

    nav = []
    if prev_w:
        nav.append(f'<a class="btn" href="/articles/{articles_lib.digest_slug(prev_w["id"])}.html">← {E(week_title(prev_w))}</a>')
    if next_w:
        nav.append(f'<a class="btn" href="/articles/{articles_lib.digest_slug(next_w["id"])}.html">{E(week_title(next_w))} →</a>')
    nav.append('<a class="btn ghost" href="/articles/">확률 리포트 전체</a>')

    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "CollectionPage", "@id": url, "url": url, "name": week_title(w),
             "description": desc, "inLanguage": "ko-KR", "dateModified": upd + "T09:00:00+09:00",
             "author": {"@type": "Person", "name": AUTHOR_NAME, "url": AUTHOR_URL},
             "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": SITE + "/"}},
            {"@type": "ItemList", "itemListElement": [
                {"@type": "ListItem", "position": i + 1,
                 "url": f"{SITE}/articles/{a['slug']}.html", "name": a["title"]}
                for i, a in enumerate(w["items"])]},
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "예측판", "item": SITE + "/"},
                {"@type": "ListItem", "position": 2, "name": "확률 리포트", "item": SITE + "/articles/"},
                {"@type": "ListItem", "position": 3, "name": week_title(w), "item": url}]},
        ],
    }
    robots = "index,follow,max-image-preview:large" if w["indexable"] else "noindex,follow"

    return (head(title=title, description=desc, canonical=url,
                 keywords=f"주간 시황, 비트코인 시황, 코스피 시황, {week_range(w)} 시황, 예측판",
                 og_type="website", jsonld=[ld], robots=robots)
            + header("articles") + f"""
<main class="wrap">
  <nav class="ip-crumb" aria-label="페이지 위치">
    <a href="/">예측판 홈</a><span aria-hidden="true">›</span><a href="/articles/">확률 리포트</a>
    <span aria-hidden="true">›</span><em>시황 기록 묶음</em>
  </nav>

  <article class="page ip-page art-page">
    <div class="page-in">

      <header class="ip-head">
        <span class="art-tag">주간 시황 기록</span>
        <h1>{E(week_title(w))}</h1>
        <p class="art-dek">{E(week_range(w))} 하루 시황 리포트 {n}편({E(sc_txt)})의 핵심 숫자와 요약을 모았습니다.</p>
        <p class="ip-meta-line">
          <span>작성 <b>{E(AUTHOR_NAME)}</b></span>
          <span>기간 <b>{E(w["start"].isoformat())} ~ {E(w["end"].isoformat())}</b></span>
          <span>최종 수정 <b>{E(upd)}</b></span>
          <span>하루 기록 <b>{n}편</b></span>
        </p>
      </header>

      <div class="art-intro">
        <p>예측판은 비트코인·코스피처럼 날마다 움직이는 시장을 짧은 시황 리포트로 기록합니다. 하루짜리 글은 같은 형식이
          반복되기 때문에, 한 주의 기록을 이 페이지에 모아 날짜별 숫자를 이어서 볼 수 있게 했습니다.
          표의 숫자마다 출처와 데이터 기준 시각을 적었고, 제목을 누르면 그날의 전체 글이 열립니다.</p>
      </div>

{chr(10).join(tables)}

      <section class="ip-sec" id="days">
        <h2>날짜별 요약</h2>
{chr(10).join(entries)}
      </section>

      <div class="ip-note">
        <p><strong>안내</strong> · 예측판은 글로벌 공개 시장의 확률을 한국어로 정리하는 정보 사이트입니다.
          회원가입·입금·베팅·거래 기능이 없습니다. 확률은 결과를 보장하지 않으며 투자 판단의 근거가 될 수 없습니다.</p>
        <p class="ip-small">작성 {E(AUTHOR_NAME)} · 최종 수정 {E(upd)} · 오류 제보는 <a href="/contact.html">문의하기</a> 폼으로 보내 주세요.
          편집 원칙과 정정 이력은 <a href="/about.html">서비스 소개</a>에 있습니다.</p>
      </div>

      <p class="ip-actions">
        {" ".join(nav)}
      </p>

    </div>
  </article>
</main>
""" + footer("article-digest"))


def digest_list_block(weeks: list) -> str:
    if not weeks:
        return ""
    lis = "\n".join(
        f'          <li><a href="/articles/{articles_lib.digest_slug(w["id"])}.html">'
        f'<span class="ip-r-t">{E(week_title(w))}</span>'
        f'<span class="ip-r-v">하루 기록 {len(w["items"])}편</span></a></li>'
        for w in weeks)
    return f"""      <section class="ip-sec" id="daily-weeks">
        <h2>하루 시황 기록 — 주간 묶음</h2>
        <p class="ip-small">비트코인·코스피 같은 하루짜리 시황 리포트는 주 단위로 묶어 보여 줍니다.
          묶음 페이지에서 날짜별 핵심 숫자와 요약을 보고, 그날의 전체 글로 들어갈 수 있습니다.</p>
        <ul class="ip-related">
{lis}
        </ul>
      </section>"""


# ---------------------------------------------------------------------------
# OG 이미지
# ---------------------------------------------------------------------------
def build_og(a: dict) -> bool:
    """아티클 OG 이미지(1200×630). Pillow·폰트가 없으면 조용히 건너뛴다."""
    try:
        from PIL import Image, ImageDraw
        import og_image
    except Exception:  # noqa: BLE001
        return False
    if not og_image.fonts_available():
        return False

    W, H, M = 1200, 630, 64
    img = Image.new("RGB", (W, H), (243, 245, 248))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([M // 2, M // 2, W - M // 2, H - M // 2], radius=18, fill=(255, 255, 255),
                        outline=(229, 232, 235), width=2)

    x = M
    # 브랜드
    d.text((x, M + 8), "예측판  YECHEUKPAN", font=og_image.font("Bold", 24), fill=(30, 58, 138))
    d.text((x, M + 42), "확률 리포트 · 검색형 해설", font=og_image.font("Medium", 20), fill=(107, 118, 132))

    cats = articles_lib.CAT_LABEL.get(a.get("category"), "리포트")
    pill = cats  # 이모지는 폰트에 색 글리프가 없어 OG 이미지에서는 빼고 글자만 쓴다.
    f_pill = og_image.font("Bold", 20)
    pw = og_image.tw(d, pill, f_pill)
    d.rounded_rectangle([x, M + 84, x + pw + 28, M + 84 + 38], radius=10, fill=(238, 242, 251))
    d.text((x + 14, M + 92), pill, font=f_pill, fill=(30, 58, 138))

    # 제목
    f_t, lines, _ = og_image.fit_title(d, a.get("title", ""), W - M * 2, 3)
    y = M + 146
    for line in lines:
        d.text((x, y), line, font=f_t, fill=(25, 31, 40))
        y += int(f_t.size * 1.3)

    # 대표 숫자
    hn = a.get("headline_number") or {}
    if hn.get("value"):
        y2 = H - M - 150
        d.text((x, y2), str(hn["value"]), font=og_image.font("ExtraBold", 76), fill=(217, 48, 37))
        vw = og_image.tw(d, str(hn["value"]), og_image.font("ExtraBold", 76))
        d.text((x + vw + 18, y2 + 26), str(hn.get("label", "")),
               font=og_image.font("Bold", 26), fill=(78, 89, 104))

    # 하단
    d.line([(x, H - M - 62), (W - M, H - M - 62)], fill=(229, 232, 235), width=1)
    d.text((x, H - M - 46), f"데이터 기준 {a.get('data_as_of', '')} · 출처 {SL.label()}",
           font=og_image.font("Medium", 20), fill=(139, 149, 161))
    site = "yecheukpan.kr"
    f_s = og_image.font("ExtraBold", 28)
    d.text((W - M - og_image.tw(d, site, f_s), H - M - 50), site, font=f_s, fill=(30, 58, 138))

    OG_DIR.mkdir(parents=True, exist_ok=True)
    out = OG_DIR / f"art-{a['slug']}.png"
    img.save(out, "PNG", optimize=True)
    print(f"  · OG 이미지 {out.relative_to(ROOT)}")
    return True


# ---------------------------------------------------------------------------
def sync_rss() -> None:
    """rss.xml 을 아티클 전체로 다시 쓴다(네이버·RSS 리더용 RSS 2.0)."""
    script = pathlib.Path(__file__).resolve().parent / "build_rss.py"
    if not script.exists():
        print("  ! build_rss.py 가 없어 rss.xml 을 그대로 둡니다.", file=sys.stderr)
        return
    r = subprocess.run([sys.executable, str(script)], cwd=str(ROOT))
    if r.returncode != 0:
        print(f"  ! rss.xml 갱신 실패(코드 {r.returncode})", file=sys.stderr)


def sync_sitemap() -> None:
    """sitemap.xml 을 이슈 URL + 아티클 URL 로 다시 쓴다(한 곳에서 관리)."""
    script = pathlib.Path(__file__).resolve().parent / "build_issue_pages.py"
    if not script.exists():
        print("  ! build_issue_pages.py 가 없어 sitemap.xml 을 그대로 둡니다.", file=sys.stderr)
        return
    r = subprocess.run([sys.executable, str(script), "--sitemap-only"], cwd=str(ROOT))
    if r.returncode != 0:
        print(f"  ! sitemap 갱신 실패(코드 {r.returncode})", file=sys.stderr)


INDEX_ROBOTS = "index,follow,max-image-preview:large"
NOINDEX_ROBOTS = "noindex,follow"
ROBOTS_META_RE = re.compile(r'<meta name="robots" content="[^"]*">')


def robots_of(a: dict) -> str:
    return INDEX_ROBOTS if articles_lib.is_indexable(a) else NOINDEX_ROBOTS


def _final_issue_slug(slug: str) -> str:
    """새 주소가 다시 안내 페이지(같은 질문을 합친 경우)면 최종 페이지 주소로."""
    p = ROOT / "issues" / f"{slug}.html"
    try:
        m = re.search(r'<meta name="yp-redirect-target" content="([^"]+)\.html"',
                      p.read_text(encoding="utf-8", errors="replace")[:4000])
    except OSError:
        return slug
    return m.group(1) if m else slug


def sync_robots(dry_run: bool = False) -> int:
    """이미 만들어진 articles/*.html 의 robots 메타와 옮긴 이슈 링크만 지금 규칙에 맞춘다.
    바꾼 파일 수를 돌려준다.

    2시간 갱신(fetch_markets.py)이 부른다. 페이지를 통째로 다시 만들지 않으므로 본문은 그대로고,
    사건 날짜가 지난 시황 글과 지난주 묶음이 자동으로 noindex,follow 로 바뀐다(sitemap 은
    build_issue_pages.py 가 같은 규칙으로 다시 쓴다).
    """
    items = articles_lib.articles()
    want = {f"{a['slug']}.html": robots_of(a) for a in items}
    for w in articles_lib.daily_weeks(items):
        want[f"{articles_lib.digest_slug(w['id'])}.html"] = INDEX_ROBOTS if w["indexable"] else NOINDEX_ROBOTS
    # 코드형 이슈 옛 주소 → 검색어형 새 주소(scripts/issue_slugs.py). 옛 주소도 안내 페이지로
    # 넘어가지만, 내부 링크는 처음부터 새 주소를 가리키게 고친다.
    moved = {}
    try:
        import issue_slugs  # 같은 scripts/ 폴더
        for k, v in issue_slugs.load_map().items():
            old = issue_slugs.legacy_slug(k)
            if old and old != v:
                moved[old] = _final_issue_slug(v)
    except Exception as exc:  # noqa: BLE001
        print(f"  ! 이슈 주소 기록을 못 읽어 링크는 그대로 둡니다: {exc}", file=sys.stderr)
    link_re = (re.compile(r"(/issues/)(" + "|".join(re.escape(o) for o in sorted(moved, key=len, reverse=True))
                          + r")(\.html)") if moved else None)
    changed = 0
    for p in sorted(articles_lib.ARTICLES_DIR.glob("*.html")):
        doc = p.read_text(encoding="utf-8")
        new = doc
        robots = want.get(p.name)
        if robots:
            new = ROBOTS_META_RE.sub(f'<meta name="robots" content="{robots}">', new, count=1)
        if link_re is not None:
            new = link_re.sub(lambda m: m.group(1) + moved[m.group(2)] + m.group(3), new)
        if new != doc:
            changed += 1
            if not dry_run:
                p.write_text(new, encoding="utf-8")
    return changed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 결과만 확인")
    ap.add_argument("--sync-robots", action="store_true",
                    help="페이지는 그대로 두고 robots 메타·옮긴 이슈 링크만 맞춘다(2시간 갱신용)")
    ap.add_argument("--no-sitemap", action="store_true", help="sitemap.xml 갱신 생략")
    args = ap.parse_args()

    if args.sync_robots:
        n = sync_robots(args.dry_run)
        print(f"  · robots 메타 {n}개 {'바꿀 예정' if args.dry_run else '바꿈'}")
        return 0

    doc = articles_lib.load()
    items = articles_lib.articles()
    if not items:
        print("! data/articles.json 에 아티클이 없습니다. 아무것도 만들지 않습니다.", file=sys.stderr)
        return 1

    idx = market_index()
    others = {a["slug"]: a for a in items}
    today = date.today().isoformat()

    # OG 이미지를 페이지보다 먼저 만든다. 나중에 만들면 첫 빌드에서 og:image 태그가
    # 빠진 HTML이 나오고(이미지 404), 두 번째 빌드에서야 채워지는 순서 문제가 생긴다.
    made = sum(1 for a in items if build_og(a))
    if made == 0:
        print("  · OG 이미지는 건너뜁니다(Pillow·폰트 없음). 기존 이미지를 그대로 씁니다.")

    weeks = articles_lib.daily_weeks(items)
    weeks_by_slug = {articles_lib.digest_slug(w["id"]): w for w in weeks}

    pages = {}
    missing_og = []
    for a in items:
        og_path = OG_DIR / f"art-{a['slug']}.png"
        og_url = f"{SITE}/og/art-{a['slug']}.png" if og_path.exists() else ""
        if not og_url:
            missing_og.append(a["slug"])
        pages[f"{a['slug']}.html"] = render_article(a, doc, others, idx, og_url, weeks_by_slug)

    # 주간 시황 기록 묶음(최신 주가 먼저) — 이전/다음 주 링크로 잇는다.
    for i, w in enumerate(weeks):
        prev_w = weeks[i + 1] if i + 1 < len(weeks) else None
        next_w = weeks[i - 1] if i > 0 else None
        pages[f"{articles_lib.digest_slug(w['id'])}.html"] = render_digest(w, prev_w, next_w)

    pages["index.html"] = render_index(items, doc, idx, weeks)

    n_daily = sum(1 for a in items if articles_lib.is_daily(a))
    n_old = sum(1 for a in items if not articles_lib.is_daily(a) and not articles_lib.is_indexable(a))
    print(f"아티클 {len(items)}편(하루 시황 기록 {n_daily}편 · 지난 시황 {n_old}편 noindex · 주간 묶음 {len(weeks)}개) "
          f"→ 페이지 {len(pages)}개 ({today})")
    for a in items:
        body = re.sub(r"<[^>]+>", "", a.get("lead", "") + "".join(s.get("html", "") for s in a.get("sections") or []))
        n_chars = len(re.sub(r"\s+", "", body))  # 3.11 호환: f-string 안에 백슬래시 금지
        print(f"  - articles/{a['slug']}.html  ← {a['title'][:40]}… ({n_chars}자)")

    if args.dry_run:
        print("(dry-run: 파일을 쓰지 않았습니다)")
        return 0

    articles_lib.ARTICLES_DIR.mkdir(parents=True, exist_ok=True)
    for name, doc_html in pages.items():
        (articles_lib.ARTICLES_DIR / name).write_text(doc_html, encoding="utf-8")

    if missing_og:
        print(f"  ! OG 이미지가 없어 og:image 없이 만든 아티클: {', '.join(missing_og)}",
              file=sys.stderr)

    if not args.no_sitemap:
        sync_sitemap()
        sync_rss()

    # AI 에이전트용 요약 피드(api/today.json)도 최신 아티클 목록을 반영해 다시 만든다.
    try:
        import build_api_feed  # 같은 scripts/ 폴더
        if build_api_feed.write() == 0:
            print("  → api/today.json 갱신")
    except Exception as exc:  # 피드 실패가 아티클 배포를 막지는 않는다
        print(f"  ! api/today.json 갱신 실패: {exc}", file=sys.stderr)

    print("  → articles/ 생성 완료")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
