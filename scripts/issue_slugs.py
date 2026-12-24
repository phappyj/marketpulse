#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
예측판(YECHEUKPAN) — 이슈 페이지 주소(slug)와 검색형 제목 규칙
=====================================================================

2026-12-24: 거래소 코드가 그대로 드러난 이슈 주소
  /issues/kalshi-kxgdp-27jan28-t1-5.html, /issues/auto-7277948.html …
를 사람이 검색할 말에 가까운 영문 주소로 바꾼다.
  /issues/us-gdp-q4-2026-above-1-5-percent-odds.html
  /issues/b200-gpu-rental-price-2027-mar-above-10-odds.html

- key 가 'kalshi-' 또는 'auto-' 로 시작하는 이슈만 바꾼다. 나머지(fed-jan-hike 등)는 그대로.
- 한 번 정한 주소는 data/issue_slugs.json 에 적어 두고 계속 쓴다(규칙을 고쳐도 주소가 안 흔들린다).
- 옛 주소(코드형) 파일은 build_issue_pages.py 가 새 주소로 넘기는 안내 페이지
  (noindex + canonical 새 주소 + meta refresh 0초)로 바꾼다. GitHub Pages 는 서버 301 이 없어서
  이 사이트가 원래 쓰던 방식을 그대로 쓴다.
- 2시간 갱신(fetch_markets.py)은 markets.json 각 이슈에 "page"(이 주소)를 적어, 홈 화면(app.js)과
  임베드(embed.html)도 같은 주소로 링크한다.

표준 라이브러리만 사용한다.
"""
from __future__ import annotations

import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
MAP_PATH = ROOT / "data" / "issue_slugs.json"
DATA_PATH = ROOT / "data" / "markets.json"

MON3 = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MONTHS_FULL = ["january", "february", "march", "april", "may", "june", "july", "august",
               "september", "october", "november", "december"]
MON_IDX = {m: i for i, m in enumerate(MON3)}
MON_IDX.update({m: i for i, m in enumerate(MONTHS_FULL)})

# 검색형 제목(<title>) — 지금 색인 중인 대표 이슈와 코드형 주소 이슈는 손으로 다듬은 문구를 쓴다.
# 여기 없는 이슈는 search_title() 의 일반 규칙(물음표·쉼표를 떼고 '확률'을 붙임)을 쓴다.
SEARCH_TITLES = {
    "fed-jan-hike": "2027년 1월 FOMC 금리 인상 확률",
    "fed-hike-hike-hike": "연준 12월·1월·3월 연속 금리 인상 확률",
    "fed-cuts-2026-zero": "2026년 연준 금리 인하 0회 확률",
    "kalshi-kxfeddecision-27jan-h25": "2027년 1월 FOMC 0.25%p 금리 인상 확률",
    "kalshi-kxgdp-27jan28-t1.5": "2026년 4분기 미국 GDP 성장률 1.5% 초과 확률",
    "kalshi-kxcpiyoy-26dec-t3.3": "2026년 12월 미국 CPI 상승률 3.3% 초과 확률",
    "satoshi-move": "사토시 비트코인 지갑 2026년 이동 확률",
    "kalshi-kxbtcy-27jan0100-b47500": "2026년 말 비트코인 가격 4만5천~5만 달러 확률",
    "kalshi-kxethminy-27jan01-1250": "2026년 이더리움 1,250달러 아래로 떨어질 확률",
    "kalshi-kxbtcminy-27jan01-40000.00": "2026년 비트코인 4만 달러 아래로 떨어질 확률",
    "best-model-google-dec": "2026년 말 최고 AI 모델 구글 확률",
    "kalshi-kxspacexcount-26b-141": "2026년 스페이스X 발사 141회 초과 확률",
    "israel-iran-ceasefire": "이스라엘-이란 휴전 연말까지 유지될 확률",
    "lepen-france": "2027 프랑스 대선 르펜 당선 확률",
    "spacex-ipo": "2026년 IPO 시가총액 1위 스페이스X 확률",
    "kalshi-kxtrumpout27-27-28": "트럼프 2028년 전 대통령직 이탈 확률",
    "kalshi-kxopenshare-26dec28-16.6": "오픈AI 시장점유율 16.6% 이상 확률",
    "kalshi-kxhormuznorm-26mar17-b270601": "호르무즈 해협 통항 2027년 6월 1일까지 정상화 확률",
    "kalshi-kxusairanagreement-27-27oct": "미국-이란 핵 합의 2027년 10월까지 타결 확률",
}


# ---------------------------------------------------------------------------
# 공용
# ---------------------------------------------------------------------------
def legacy_slug(key: str) -> str:
    """옛 규칙(key 를 소문자·하이픈으로) — 2026-12-24 이전 주소. app.js 의 옛 issueSlug() 와 같다."""
    s = re.sub(r"[^a-z0-9]+", "-", str(key or "").strip().lower()).strip("-")
    return s


def _clean(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return re.sub(r"-{2,}", "-", s)


def _num(tok: str) -> str:
    """'1.5' → '1-5', '40000.00' → '40000', '10pt00' → '10', '9pt50' → '9-50'."""
    t = str(tok).replace("pt", ".").replace(",", "")
    if "." in t:
        a, b = t.split(".", 1)
        b = b.rstrip("0")
        return f"{a}-{b}" if b else a
    return t


def _ym(tok: str):
    """'27jan' → (2027, 1), '26dec28' → (2026, 12, 28), '27jan0100' → (2027, 1, 1)."""
    m = re.match(r"^(\d{2})([a-z]{3})(\d{2})?(\d{2})?$", tok)
    if not m or m.group(2) not in MON_IDX:
        return None
    y, mi = 2000 + int(m.group(1)), MON_IDX[m.group(2)] + 1
    if m.group(3):
        return (y, mi, int(m.group(3)))
    return (y, mi)


def _mon(mi: int) -> str:
    return MON3[mi - 1]


def _opt_numbers(it: dict) -> list:
    return [n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", str(it.get("option") or ""))]


# ---------------------------------------------------------------------------
# Kalshi — 시리즈별 규칙(티커에서 날짜·기준선을 읽는다)
# ---------------------------------------------------------------------------
def _kalshi(it: dict) -> str | None:
    key = str(it.get("key") or "").lower()
    parts = key[len("kalshi-"):].split("-")
    series, rest = parts[0], parts[1:]
    try:
        if series == "kxfeddecision" and len(rest) >= 2:
            ym, act = _ym(rest[0]), rest[1]
            m = re.match(r"^([hc])(\d+)$", act)
            if ym and m:
                kind = "hike" if m.group(1) == "h" else "cut"
                return f"fed-{ym[0]}-{_mon(ym[1])}-{kind}-{m.group(2)}bp-odds"
        if series == "kxgdp" and len(rest) >= 2:
            ym = _ym(rest[0])
            m = re.match(r"^t(.+)$", rest[1])
            if ym and m:
                # 발표 달 기준 직전 분기(1월 발표 → 전년 4분기)
                q = (ym[1] - 1) // 3
                y = ym[0]
                if q == 0:
                    q, y = 4, y - 1
                return f"us-gdp-q{q}-{y}-above-{_num(m.group(1))}-percent-odds"
        if series in ("kxcpiyoy", "kxcpi", "kxcpicoreyoy") and len(rest) >= 2:
            ym = _ym(rest[0])
            m = re.match(r"^t(.+)$", rest[1])
            if ym and m:
                name = "us-core-cpi" if "core" in series else "us-cpi"
                return f"{name}-{ym[0]}-{_mon(ym[1])}-above-{_num(m.group(1))}-percent-odds"
        if series in ("kxbtcy", "kxethy") and len(rest) >= 2:
            ym = _ym(rest[0])
            coin = "bitcoin" if series == "kxbtcy" else "ethereum"
            nums = _opt_numbers(it)
            if ym and len(ym) == 3 and len(nums) >= 2:
                lo = _num(nums[0])
                hi = str(int(round(float(nums[1]))))
                if ym[1] == 1 and ym[2] == 1:          # 1월 1일 0시 가격 = 전년 연말 가격
                    return f"{coin}-price-end-{ym[0] - 1}-{lo}-{hi}-odds"
                return f"{coin}-price-{ym[0]}-{_mon(ym[1])}-{ym[2]}-{lo}-{hi}-odds"
        if series in ("kxbtcminy", "kxethminy", "kxbtcmaxy", "kxethmaxy") and len(rest) >= 2:
            ym = _ym(rest[0])
            coin = "bitcoin" if "btc" in series else "ethereum"
            way = "below" if "min" in series else "above"
            if ym:
                # '27jan01' = 2027년 1월 1일 마감 → 2026년 한 해 질문
                y = ym[0] - 1 if (ym[1] == 1 and (len(ym) < 3 or ym[2] <= 1)) else ym[0]
                return f"{coin}-{way}-{_num(rest[1])}-{y}-odds"
        if series == "kxspacexcount" and len(rest) >= 2:
            m = re.match(r"^(\d{2})", rest[0])
            if m:
                return f"spacex-launches-{2000 + int(m.group(1))}-above-{_num(rest[1])}-odds"
        if series == "kxopenshare" and len(rest) >= 2:
            ym = _ym(rest[0])
            if ym and len(ym) == 3:
                return f"openai-market-share-{ym[0]}-{_mon(ym[1])}-{ym[2]}-above-{_num(rest[1])}-percent-odds"
        if series == "kxhormuznorm" and rest:
            m = re.match(r"^b(\d{2})(\d{2})(\d{2})$", rest[-1])
            if m:
                return (f"hormuz-strait-reopen-by-{2000 + int(m.group(1))}-"
                        f"{_mon(int(m.group(2)))}-{int(m.group(3))}-odds")
        if series == "kxusairanagreement" and rest:
            ym = _ym(rest[-1])
            if ym:
                return f"us-iran-nuclear-deal-by-{ym[0]}-{_mon(ym[1])}-odds"
        if series.startswith("kxtrumpout") and rest:
            m = re.match(r"^(\d{2})$", rest[-1])
            if m:
                return f"trump-leave-office-before-{2000 + int(m.group(1))}-odds"
    except (ValueError, IndexError):
        return None
    return None


STOP = {"will", "the", "a", "an", "of", "this", "that", "be", "is", "are", "have", "has",
        "how", "many", "what", "which", "when", "get", "x", "excluding", "death", "at"}


def _generic(text: str, max_words: int = 9) -> str | None:
    """영문 질문 문장 → 주소. 거래소 내부 번호(3자리 묶음 반복, 긴 숫자)는 버린다."""
    s = _clean(text)
    s = re.sub(r"(?:-\d{3}){2,}$", "", s)          # …-593-522-842 같은 꼬리 번호
    s = re.sub(r"-\d{7,}$", "", s)                  # 긴 숫자 꼬리
    words = [w for w in s.split("-") if w and w not in STOP]
    if len(words) < 2:
        return None
    return "-".join(words[:max_words]) + "-odds"


# ---------------------------------------------------------------------------
# Polymarket 자동 선정 이슈(auto-…) — 시장 영문 slug 를 다듬는다
# ---------------------------------------------------------------------------
def _poly(it: dict) -> str | None:
    s = _clean(str(it.get("slug") or ""))
    if not s:
        return None
    s = re.sub(r"^will-", "", s)
    mons = "|".join(MONTHS_FULL)
    m = re.match(rf"^([abh]\d{{3}})-average-rental-price-in-({mons})-(20\d\d)-(above|below)-(\d+)pt(\d+)", s)
    if m:
        return (f"{m.group(1)}-gpu-rental-price-{m.group(3)}-{_mon(MON_IDX[m.group(2)] + 1)}-"
                f"{m.group(4)}-{_num(m.group(5) + 'pt' + m.group(6))}-odds")
    m = re.match(rf"^(bitcoin|ethereum)-dip-to-(\d+)k?-by-({mons})-(\d{{1,2}})-(20\d\d)", s)
    if m:
        return f"{m.group(1)}-below-{m.group(2)}-by-{m.group(5)}-{_mon(MON_IDX[m.group(3)] + 1)}-{m.group(4)}-odds"
    m = re.match(rf"^(bitcoin|ethereum)-reach-(\d+)(k?)-({mons})-(\d{{1,2}})-(\d{{1,2}})-(20\d\d)", s)
    if m:
        n = int(m.group(2)) * (1000 if m.group(3) else 1)
        return (f"{m.group(1)}-reach-{n}-{m.group(7)}-{_mon(MON_IDX[m.group(4)] + 1)}-"
                f"{m.group(5)}-{m.group(6)}-odds")
    m = re.match(rf"^(bitcoin|ethereum)-reach-(\d+)(k?)-in-({mons})-(20\d\d)", s)
    if m:
        n = int(m.group(2)) * (1000 if m.group(3) else 1)
        return f"{m.group(1)}-reach-{n}-{m.group(5)}-{_mon(MON_IDX[m.group(4)] + 1)}-odds"
    m = re.match(rf"^(.+?)-ceasefire-by-({mons})-(\d{{1,2}})-(20\d\d)", s)
    if m:
        who = "-".join(w for w in m.group(1).split("-") if w != "x")
        return f"{who}-ceasefire-by-{m.group(4)}-{_mon(MON_IDX[m.group(2)] + 1)}-{m.group(3)}-odds"
    return _generic(s)


def rule_slug(it: dict) -> str:
    """규칙으로 만든 주소. 코드형 key 가 아니면 옛 주소를 그대로 돌려준다."""
    key = str(it.get("key") or "")
    legacy = legacy_slug(key) or ("issue-" + str(it.get("mid") or "0"))
    low = key.lower()
    new = None
    if low.startswith("kalshi-"):
        new = _kalshi(it) or _generic(f"{it.get('event_title') or ''} {it.get('option') or ''}")
    elif low.startswith("auto-"):
        new = _poly(it) or _generic(f"{it.get('event_title') or ''} {it.get('option') or ''}")
    if not new:
        return legacy
    new = _clean(new)[:90].strip("-")
    return new or legacy


# ---------------------------------------------------------------------------
# 정한 주소 기록(data/issue_slugs.json)
# ---------------------------------------------------------------------------
def load_map() -> dict:
    try:
        doc = json.loads(MAP_PATH.read_text(encoding="utf-8"))
        m = doc.get("map") if isinstance(doc, dict) else None
        return dict(m) if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def save_map(m: dict) -> None:
    doc = {"version": 1,
           "note": "이슈 key → /issues/{slug}.html. 한 번 정한 주소는 바꾸지 않는다(scripts/issue_slugs.py).",
           "map": dict(sorted(m.items()))}
    MAP_PATH.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def slug_for(it: dict, m: dict | None = None) -> str:
    """이슈 → 주소(기록에 있으면 그 값, 없으면 규칙)."""
    m = load_map() if m is None else m
    key = str(it.get("key") or "")
    return m.get(key) or rule_slug(it)


def assign(items: list) -> tuple[dict, dict]:
    """[이슈…] → ({key: slug}, 갱신된 기록). 겹치는 주소는 뒤에 -2, -3 을 붙인다.

    기록에 이미 있는 이슈는 그 주소를 먼저 차지하게 해서, 새 이슈가 끼어도 주소가 바뀌지 않는다.
    """
    rec = load_map()
    out: dict[str, str] = {}
    used: set[str] = set()
    for it in items:
        k = it["key"]
        if k in rec:
            out[k] = rec[k]
            used.add(rec[k])
    for it in items:
        k = it["key"]
        if k in out:
            continue
        s = rule_slug(it)
        base, n = s, 2
        while s in used:
            s = f"{base}-{n}"
            n += 1
        used.add(s)
        out[k] = s
        if s != legacy_slug(k):
            rec[k] = s
    # 기록에는 코드형 key 만 남긴다(나머지는 옛 규칙과 같아 적을 필요가 없다).
    return out, rec


def _items() -> list:
    try:
        return json.loads(DATA_PATH.read_text(encoding="utf-8")).get("items") or []
    except (OSError, ValueError):
        return []


_CACHE: dict | None = None


def slug_for_key(key: str) -> str:
    """key 만 알 때(아티클·주간 리포트·피드) — 기록 → 지금 목록의 규칙 → 옛 주소 순."""
    global _CACHE
    if _CACHE is None:
        rec = load_map()
        c = dict(rec)
        for it in _items():
            k = str(it.get("key") or "")
            if k and k not in c:
                c[k] = it.get("page") or rule_slug(it)
        _CACHE = c
    k = str(key or "")
    if k in _CACHE:
        return _CACHE[k]
    # key 표기가 '.'/'-' 만 다른 경우
    nk = legacy_slug(k)
    for kk, v in _CACHE.items():
        if legacy_slug(kk) == nk:
            return v
    return nk


def search_title(it: dict) -> str:
    """검색어에 가까운 한국어 제목(<title> 용). 예: '2027년 1월 FOMC 금리 인상 확률'."""
    key = str(it.get("key") or "")
    if key in SEARCH_TITLES:
        return SEARCH_TITLES[key]
    t = re.sub(r"\s+", " ", str(it.get("title") or "")).strip()
    if not t:
        return ""
    if t.endswith("?"):
        t = t.rstrip("?").strip()
        t = re.sub(r",\s+", " ", t)   # '비트코인, 연내' → '비트코인 연내' ($40,000 의 쉼표는 그대로)
        return f"{t} 확률"
    return t


if __name__ == "__main__":
    for it in _items():
        print(f"{it.get('key'):45s} → {rule_slug(it):60s} | {search_title(it)}")
