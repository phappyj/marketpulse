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
    """이슈 key → 파일명. app.js의 issueSlug()와 같은 규칙."""
    raw = str(item.get("key") or "").strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", raw).strip("-")
    if not s:
        s = "issue-" + str(item.get("mid") or "0")
    return s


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
MAX_REDIRECT_STUBS = 200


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


def render_redirect_stub(target: str, label: str) -> str:
    """구 주소를 살리는 안내 페이지. target은 issues/ 안의 파일명(""이면 목록)."""
    href = f"/issues/{target}" if target else "/issues/"
    label = pretty_title(label)
    title = (f"{label} — 주소 안내 | 예측판" if label else "주소 안내 | 예측판")
    if target:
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
<link rel="stylesheet" href="/assets/style.css?v=20261216v1">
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
         og_alt: str = "") -> str:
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
<meta name="robots" content="index,follow,max-image-preview:large">
<meta name="author" content="예측판">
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
<link rel="stylesheet" href="/assets/style.css?v=20261216v1">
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


FOOT = """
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

</body>
</html>
"""


# ---------------------------------------------------------------------------
# 본문 조각
# ---------------------------------------------------------------------------
def reading_blocks(it: dict) -> str:
    """숫자를 문장으로 푸는 해설 문단(템플릿 + 실제 수치)."""
    yes = float(it.get("yes") or 0)
    d24, d1w, d1m = it.get("change_24h"), it.get("change_1w"), it.get("change_1m")
    v24 = float(it.get("volume_24h") or 0)
    vtot = float(it.get("volume_total") or 0)
    liq = float(it.get("liquidity") or 0)
    claim = pretty_title(it.get("title", "")).rstrip("?")

    out = []
    out.append(
        f'<p>YES <span data-live-pct>{num1(yes)}%</span>는 시장 참가자들이 <strong>“{E(claim)}”</strong> 쪽에 지금 매기고 있는 '
        f'기대값입니다. 100명 중 {int(round(yes))}명이 그렇게 생각한다는 뜻이 아니라, 이 확률에 값을 매긴 '
        '사람들의 평균적인 기대가 그 정도라는 의미에 가깝습니다. 그래서 이 숫자는 여론조사보다 '
        '<strong>가격</strong>처럼 움직입니다.</p>'
    )

    # 변동 해석
    if d1m is not None and abs(float(d1m)) >= 3:
        one_month = (f'한 달 전과 비교하면 {delta_txt(d1m)} 움직였습니다. '
                     '한 달 단위 변화는 이 이슈를 둘러싼 전제 자체가 바뀌었는지 보여 주는 지표로 읽으면 좋습니다.')
    elif d1m is not None:
        one_month = f'한 달 전과 비교한 변화는 {delta_txt(d1m)}로, 큰 흐름의 전환 없이 비슷한 수준을 유지하고 있습니다.'
    else:
        one_month = '한 달 단위 변화는 제공되는 데이터가 없어 24시간·1주 흐름으로 판단해야 합니다.'

    if abs(float(d24 or 0)) >= 5:
        short = (f'최근 24시간 변동이 {delta_txt(d24)}로 짧은 기간에 크게 움직였습니다. '
                 '이런 경우에는 뉴스나 발표 하나에 반응한 것일 수 있으므로, 하루치 숫자만으로 추세를 단정하기는 이릅니다.')
    elif abs(float(d24 or 0)) >= 1:
        short = (f'최근 24시간 변동은 {delta_txt(d24)}, 1주 변동은 {delta_txt(d1w)}입니다. '
                 '완만한 방향성이라면 기존 기대가 조금씩 조정되는 구간으로 볼 수 있습니다.')
    else:
        short = (f'최근 24시간 변동은 {delta_txt(d24)}, 1주 변동은 {delta_txt(d1w)}로 거의 제자리입니다. '
                 '확률이 굳어져 있다는 뜻이며, 이 상태에서는 새로운 재료가 나올 때 방향이 한 번에 틀어질 수 있습니다.')
    out.append(f'<p>{short} {one_month}</p>')

    # 거래량 해석
    if v24 >= 1_000_000:
        vol = (f'24시간 거래량 {vol_txt(v24, it)}·누적 {vol_txt(vtot, it)}은 이 이슈에 시장의 관심과 자금이 '
               '상당히 실려 있다는 뜻입니다. 참여자가 많을수록 확률이 한두 사람의 움직임에 흔들릴 여지는 줄어듭니다.')
    elif v24 >= 100_000:
        vol = (f'24시간 거래량은 {vol_txt(v24, it)}, 누적 거래량은 {vol_txt(vtot, it)}입니다. '
               '활발한 편이지만 큰 이슈에 비하면 얇은 시장이므로, 확률 1~2%p 차이를 과도하게 해석할 필요는 없습니다.')
    else:
        vol = (f'24시간 거래량은 {vol_txt(v24, it)} 수준으로 적은 편입니다. 거래량이 얇은 마켓은 소수 참가자의 주문만으로도 '
               '확률이 크게 출렁이므로, 숫자의 절대값보다 방향과 흐름 위주로 보시길 권합니다.')
    if liq:
        vol += f' 현재 호가 유동성은 {money(liq)} 수준입니다.'
    out.append(f'<p>{vol}</p>')

    # 마감 해석
    dl = days_left(it.get("end_date", ""))
    if dl.startswith("D-") and dl[2:].isdigit() and int(dl[2:]) <= 14:
        out.append(
            f'<p>마감은 <strong>{E(end_kr(it.get("end_date", "")))}</strong>({E(dl)})로 임박했습니다. '
            '마감이 가까워질수록 확률은 실제 결과에 가까운 값으로 수렴하는 경향이 있지만, '
            '판정 기준(종가인지 장중 터치인지, 어떤 발표를 근거로 하는지)에 따라 같은 사건도 확률이 달라질 수 있습니다. '
            '아래 <strong>원문 질문</strong>을 함께 확인하세요.</p>'
        )
    else:
        out.append(
            f'<p>마감은 <strong>{E(end_kr(it.get("end_date", "")))}</strong>'
            + (f'({E(dl)})' if dl else "") +
            '입니다. 남은 기간이 길수록 새 정보에 따라 확률이 크게 바뀔 수 있으므로, '
            '하루치 변동보다 1주·1개월 흐름을 함께 보는 편이 안정적입니다.</p>'
        )

    return "\n      ".join(out)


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
    return (f"<strong>{E(title)}</strong> — 시장이 매긴 YES 확률은 "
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
          <p class="emb-desc">블로그·카페·노션처럼 HTML을 붙일 수 있는 곳에 아래 코드를 넣으면
            이 이슈의 YES 확률과 24시간 변동이 담긴 카드가 표시됩니다. 카드를 누르면 예측판의 이 이슈 페이지로 이동합니다.</p>
          <pre class="emb-code" id="{E(cid)}">{html.escape(code)}</pre>
          <p class="emb-actions">
            <button class="btn primary sm" type="button" data-copy-embed="{E(cid)}">임베드 코드 복사</button>
            <a class="btn sm" href="/embed.html?id={E(slug)}" target="_blank" rel="noopener">카드만 열어 보기 ↗</a>
          </p>
          <p class="emb-small">가로는 넣는 곳 너비에 맞춰 늘어나고 세로는 180px 고정입니다.
            카드 숫자는 예측판 홈처럼 실시간 항목은 1분마다 갱신되고,
            저장값 항목은 예측판이 2시간마다 모아 둔 값을 씁니다.
            카드에는 광고·추적 스크립트를 넣지 않습니다.</p>
        </div>
      </section>
"""


def related_pick(items: list, cur: dict, same_cat: int = 4, other_cat: int = 4):
    """같은 카테고리 우선 + 다른 카테고리에서 거래량 순으로 내부 링크 후보를 고른다."""
    rest = [x for x in items if x.get("key") != cur.get("key")]
    same = [x for x in rest if x.get("category") == cur.get("category")]
    same.sort(key=lambda x: -(float(x.get("volume_24h") or 0)))
    others = [x for x in rest if x.get("category") != cur.get("category")]
    others.sort(key=lambda x: -(float(x.get("volume_24h") or 0)))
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
def render_issue(it: dict, items: list, data: dict, slug_map: dict) -> str:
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

    page_title = f"{title} — 시장 확률 {num1(yes)}% | 예측판"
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

    same, others = related_pick(items, it)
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

    auto_note = (
        '<p class="ip-small">이 항목은 공개 마켓 중 거래량이 큰 이슈를 자동으로 골라 실은 것입니다. '
        '해설은 자동으로 생성되며, 원문 질문을 함께 확인하시길 권합니다.</p>'
        if it.get("auto") else ""
    )

    # 주제와 같이 움직이는 참고 자산(코인·국내주·미국주) — 투자 권유 아님 표
    ref_section = ""
    if asset_refs is not None:
        ref_text = " ".join(str(it.get(k) or "") for k in
                            ("title", "question", "event_title", "explain", "watch"))
        ref_section = asset_refs.render(ref_text, cat, title=title)

    src = source_of(it)
    fresh = FRESH_TXT.get(src, SL.fresh(src))
    fresh_cls = SL.cls(src)
    reports_sec = reports_section(it)

    # 퍼가기 바 — 확률 숫자와 24시간 변동을 그대로 요약해 복사한다.
    share_txt = f"시장이 매긴 YES 확률 {num1(yes)}%"
    if d24 is not None:
        share_txt += f" · 24시간 {delta_txt(d24)}"
    sh_bar = share_bar(title, share_txt, canonical, ident=slug)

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
        </p>
      </header>

      <div class="ip-prob"{live_attr}>
        <div class="ip-prob-main">
          <span class="ip-lb">🌐 글로벌 시장 확률 · YES</span>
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
          <span class="st" data-yp-vote-st><span class="emp">불러오는 중…</span></span>
        </div>
        <div class="vote-row" role="group" aria-label="예측판 유저 투표">
          <button type="button" class="vbtn yes" data-choice="yes" aria-pressed="false">👍 YES 간다</button>
          <button type="button" class="vbtn no" data-choice="no" aria-pressed="false">👎 NO 꺾인다</button>
        </div>
        <p class="ip-small" data-yp-vote-msg>가입 없이 한 번 누르면 끝입니다. 위 시장 확률과 별개로 한국 방문자 의견만 따로 모읍니다.</p>
      </section>

{sh_bar}

      <table class="ip-facts">
        <caption>거래·마감 정보</caption>
        <tbody>
          <tr><th>24시간 거래량</th><td>{vol_txt(it.get("volume_24h"), it)}</td>
              <th>누적 거래량</th><td>{vol_txt(it.get("volume_total"), it)}</td></tr>
          <tr><th>{'미결제 약정' if SL.feed_key(source_of(it)) == 'kalshi' else '호가 유동성'}</th>
              <td>{f"{int(it.get('open_interest') or 0):,}계약" if source_of(it) == 'Kalshi' else money(it.get("liquidity"))}</td>
              <th>마감일</th><td>{E(end_kr(it.get("end_date", "")))} <span class="ip-mut">(미국 동부시간 기준)</span></td></tr>
        </tbody>
      </table>

      <section class="ip-sec">
        <h2>이슈 배경</h2>
        <p>{E(it.get("explain") or "공개 마켓 데이터를 바탕으로 정리한 이슈입니다.")}</p>
      </section>

      <section class="ip-sec">
        <h2>관전 포인트</h2>
        <p>{E(it.get("watch") or "확률 변화 폭과 거래량을 함께 보면 시장 참가자들의 기대가 얼마나 빠르게 바뀌는지 가늠할 수 있습니다.")}</p>
        {auto_note}
      </section>

      <section class="ip-sec">
        <h2>이 확률을 읽는 법</h2>
        {reading_blocks(it)}
      </section>

{ref_section}

      <section class="ip-sec">
        <h2>원문 질문 · 판정 기준</h2>
        <blockquote class="ip-quote">
          <p lang="en">{E(it.get("question") or "")}</p>
          {f'<p class="ip-opt">선택지 · {E(it.get("option"))}</p>' if it.get("option") else ''}
        </blockquote>
        <p class="ip-small">마켓의 판정 기준(종가 기준인지 장중 터치 기준인지, 어떤 기관 발표를 근거로 하는지)에 따라
          같은 사건도 확률이 달라질 수 있습니다. 숫자를 비교할 때는 원문 질문과 마감일을 함께 확인하세요.</p>
      </section>

{reports_sec}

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
      </section>

      <div class="ip-note">
        <p><strong>안내</strong> · 예측판은 글로벌 공개 시장의 확률을 한국어로 정리하는 정보 사이트입니다.
          회원가입·입금·베팅·거래 기능이 없고, 예측시장이나 관련 사이트로 연결되는 링크도 제공하지 않습니다.
          확률은 결과를 보장하지 않으며 투자 판단의 근거가 될 수 없습니다. 자세한 내용은
          <a href="/disclaimer.html">면책 고지</a>를 참고하세요.</p>
        <p class="ip-small">위 YES 확률과 24시간 변동은 이 페이지를 열어 둔 동안 실시간 항목(1분 갱신)은
          브라우저에서 새로 받아 갱신되고, 아래 해설 문단의 수치는 {E(data.get("updated_label") or "")} 기준 저장 데이터입니다.
          페이지는 2시간마다 자동으로 새로 만들어집니다.
          {'이 항목은 저장값(2시간 갱신)을 그대로 표시하므로, 1분마다 갱신되는 실시간 항목과 숫자가 다를 수 있습니다.' if SL.feed_key(it.get('source')) == 'kalshi' else ''}</p>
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
                og_image=og_url, og_alt=f"{title} — 글로벌 시장 확률 {num1(yes)}%") + body + FOOT


# ---------------------------------------------------------------------------
# 이슈 허브(/issues/)
# ---------------------------------------------------------------------------
def render_hub(items: list, data: dict, slug_map: dict) -> str:
    canonical = f"{SITE}/issues/"
    title = "이슈 전체 — 금리·코인·AI·글로벌 시장 확률 목록 | 예측판"
    desc = (
        f"예측판이 정리한 시장 확률 이슈 {len(items)}개의 목록입니다. "
        "미국 금리, 비트코인·이더리움, AI 기업가치, 중동·유럽 이슈의 공개 확률과 24시간 변동을 한눈에 보고 상세 해설로 이동하세요."
    )
    ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": title,
        "url": canonical,
        "description": desc,
        "inLanguage": "ko-KR",
        "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": SITE + "/"},
        "dateModified": data.get("updated_at") or "",
    }

    blocks = []
    for cat in CAT_ORDER:
        group = [x for x in items if x.get("category") == cat]
        if not group:
            continue
        rows = "\n        ".join(issue_card_row(x, slug_map[x["key"]]) for x in group)
        blocks.append(f"""
      <section class="ip-sec">
        <h2>{CAT_ICON.get(cat, "")} {E(CAT_LABEL[cat])} <span class="ip-cnt">{len(group)}개</span></h2>
        <ul class="ip-related">
        {rows}
        </ul>
      </section>""")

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
          <span>데이터 기준 <b>{E(data.get("updated_label") or "")}</b></span>
          <span>출처 <b>해외 공개 예측 데이터</b></span>
        </p>
      </header>

      <p>금리·코인·AI·글로벌 이슈마다 해외 공개 예측 데이터(글로벌 예측시장 참가자들이 매긴 값)의 YES 확률과 24시간 변동을 정리했습니다.
        이슈를 누르면 배경 해설, 1주·1개월 변화, 거래량·마감일, 원문 질문까지 담은 상세 페이지로 이동합니다.
        홈(<a href="/">yecheukpan.kr</a>)에서는 같은 이슈를 1분 단위 실시간 확률과 한줄 투표로 볼 수 있습니다.</p>
      {"".join(blocks)}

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
            for a in articles_lib.articles():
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
        <h2>이 이슈를 다룬 확률 리포트 <span class="ip-cnt">{len(arts)}편</span></h2>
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
    """홈 첫 화면(주간 배너 아래) 한 줄 짜리 '오늘의 리포트' 띠."""
    arts = articles_lib.articles() if articles_lib is not None else []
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
        '        <div class="hrep" aria-label="최신 확률 리포트">\n'
        '          <span class="hrep-lb">오늘의 리포트</span>\n'
        '          <div class="hrep-list">' + "".join(links) +
        f'\n            <a class="hrep-all" href="/articles/" data-yp-link="home_top_all">전체 {len(arts)}편 →</a>\n'
        '          </div>\n'
        '        </div>\n'
        '        <!-- HOME_REPORTS_END -->'
    )


def home_reads_block(items: list, count: int) -> str:
    """홈 목록 아래 — 주제가 다른 리포트 3편 + 주간 리포트·수다방·이슈 전체."""
    arts = articles_lib.articles() if articles_lib is not None else []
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
        '            <h2 id="hreads-t">확률 리포트 — 숫자의 배경까지</h2>\n'
        '            <a href="/articles/" data-yp-link="home_reads_all">리포트 전체 →</a>\n'
        '          </div>\n'
        '          <ul class="hreads-list">' + "".join(cards) + '\n          </ul>\n'
        '          <div class="hreads-more">\n'
        '            <a href="/weekly/" data-yp-link="home_weekly">📊 이번 주 주간 리포트 — 한국 투표 vs 시장</a>\n'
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
            f'<b>YES {num1(float(it.get("yes") or 0))}%</b></a></li>'
        )
    label = data.get("updated_label") or ""
    return (
        '<!-- HOME_GRID_START -->'
        f'<p class="ip-small">시장 확률 기준 {E(label)} · 이슈 {len(rows)}개</p>'
        '<ul class="pgrid-static">' + "".join(rows) + '</ul>'
        '<!-- HOME_GRID_END -->'
    )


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
           home_grid_static(items, slug_map, data), "이슈 목록 초기 HTML"),)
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
def render_sitemap(items: list, data: dict, slug_map: dict) -> str:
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
        urls.append((f"{SITE}/issues/{slug_map[x['key']]}.html", "hourly", "0.8", last))

    # 주간 리포트(/weekly/) — data/weekly_history.json 에 기록된 주차 전부
    try:
        hp = ROOT / "data" / "weekly_history.json"
        if hp.exists():
            hist = json.loads(hp.read_text(encoding="utf-8"))
            wks = sorted(hist.get("weeks", []), key=lambda w: w.get("week", ""), reverse=True)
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

    # slug 충돌 방지
    slug_map, used = {}, set()
    for it in items:
        s = slug_of(it)
        base, n = s, 2
        while s in used:
            s = f"{base}-{n}"
            n += 1
        used.add(s)
        slug_map[it["key"]] = s

    if args.sitemap_only:
        sitemap = render_sitemap(items, data, slug_map)
        if args.dry_run:
            print("(dry-run: sitemap.xml 을 쓰지 않았습니다)")
            return 0
        SITEMAP_PATH.write_text(sitemap, encoding="utf-8")
        n_art = len(articles_lib.sitemap_entries()) if articles_lib is not None else 0
        print(f"  → sitemap.xml ({len(items) + 6 + n_art}개 URL, 아티클 {n_art}개 포함)")
        return 0

    pages = {f"{slug_map[it['key']]}.html": render_issue(it, items, data, slug_map) for it in items}
    pages["index.html"] = render_hub(items, data, slug_map)
    sitemap = render_sitemap(items, data, slug_map)

    print(f"이슈 {len(items)}개 → 페이지 {len(pages)}개 (+ sitemap.xml)")
    for it in items:
        print(f"  - issues/{slug_map[it['key']]}.html  ← {it.get('title')}")

    if args.dry_run:
        print("(dry-run: 파일을 쓰지 않았습니다)")
        return 0

    ISSUES_DIR.mkdir(parents=True, exist_ok=True)
    for name, html_doc in pages.items():
        (ISSUES_DIR / name).write_text(html_doc, encoding="utf-8")

    # 이슈별 OG 이미지 + index.html 초기 문구의 이슈 수 동기화
    build_og_images(items, slug_map, data)
    sync_index_count(len(items))
    sync_index_home(items, slug_map, data)

    # 사라진 이슈 페이지 정리 — 지우지 않고 "새 주소로 이동" 안내 페이지로 바꾼다.
    # (검색엔진·블로그·X에 남은 구 주소가 404가 되지 않도록)
    by_title = {pretty_title(it.get("title", "")): slug_map[it["key"]] for it in items}
    stubs: list[pathlib.Path] = []
    removed = 0

    def stub_target(label: str, prev: str | None) -> str:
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
        target = stub_target(label, prev)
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
        stubs.sort(key=lambda x: x.stat().st_mtime)
        cut = len(stubs) - MAX_REDIRECT_STUBS
        for p in stubs[:cut]:
            p.unlink()
            removed += 1
        stubs = stubs[cut:]

    if stubs:
        print(f"  · 구 주소 안내 페이지 {len(stubs)}개 유지(0건이면 404 안 됨)")
    if removed:
        print(f"  · 정리한 페이지 {removed}개")

    SITEMAP_PATH.write_text(sitemap, encoding="utf-8")
    n_art = len(articles_lib.sitemap_entries()) if articles_lib is not None else 0
    print(f"  → sitemap.xml ({len(items) + 6 + n_art}개 URL, 아티클 {n_art}개 포함)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
