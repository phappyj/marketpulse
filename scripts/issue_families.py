#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
예측판 — 같은 주제의 이슈 묶음(가족)과 이슈별 고유 문장
=====================================================

자동으로 고른 이슈는 같은 주제(비트코인 가격 기준선, GPU 임대 시세 등)가 여러 개
동시에 올라오기 쉽다. 페이지마다 같은 안내문이 붙으면 서로 거의 같은 페이지가 되므로
이 모듈은 다음을 만든다.

- family_of(it)        : 이슈가 속한 묶음 id (없으면 None)
- groups(items)        : 진행 중 이슈가 2개 이상인 묶음만 {id: [이슈…]}
- question_kind(it)    : 판정 방식(도달형·평균형·마감가형·유지형·시점형) 한 줄
- compare_sentence(..) : 같은 묶음 안에서 이 이슈의 위치를 이 이슈 숫자로 쓴 문장
- data_watch(it, pts)  : 큐레이션 해설이 없는 이슈의 '관전 포인트'를 이 이슈 데이터로
- data_background(it)  : 큐레이션 배경이 없는 이슈의 '이슈 배경'을 이 이슈 데이터로

표준 라이브러리만 쓴다. 숫자는 markets.json·issue_history.json 값만 쓴다.
"""

from __future__ import annotations

import re
from datetime import date

# id, 이름(문장 안에 들어갈 말), 묶음 페이지 제목, 소개 문단
FAMILIES = [
    ("fed-rates", "미국 기준금리",
     "미국 기준금리(FOMC) 질문 모아보기",
     "미국 연준(FOMC)의 다음 결정과 연간 금리 경로를 묻는 질문들입니다. 같은 회의를 두고도 "
     "출처와 질문 방식이 달라 확률이 조금씩 다를 수 있습니다."),
    ("us-macro", "미국 물가·성장 지표",
     "미국 CPI·GDP 등 물가·성장 지표 질문 모아보기",
     "미국 소비자물가(CPI), 국내총생산(GDP), 고용처럼 연준의 금리 결정과 주가·환율·코인에 "
     "영향을 주는 공식 통계 질문들입니다. 발표 전에는 예상치가, 발표 당일에는 실제 수치가 "
     "확률을 움직입니다."),
    ("coin-price", "코인 가격 기준선",
     "비트코인·이더리움 가격 기준선 질문 모아보기",
     "비트코인과 이더리움이 정해진 기간 안에 특정 가격에 닿는지, 또는 특정 시점에 어느 구간에 "
     "있는지를 묻는 질문들입니다. 기준선과 기간이 조금씩 달라서 확률을 나란히 놓으면 시장이 보는 "
     "가격 범위를 한눈에 읽을 수 있습니다."),
    ("gpu-rental", "GPU 임대 시세",
     "GPU 임대 시세 질문 모아보기",
     "엔비디아 GPU(B200·H100 등)를 시간당 빌리는 평균 가격이 정해진 달에 기준선을 넘는지를 묻는 "
     "질문들입니다. AI 학습·추론 수요가 GPU 임대료로 어떻게 드러나는지 보여 주는 지표입니다."),
    ("ai-companies", "AI 기업·모델 경쟁",
     "AI 기업가치·모델 순위·시장점유율 질문 모아보기",
     "AI 기업의 기업가치, 최고 모델 순위, 시장점유율, 경영진을 묻는 질문들입니다. 한 회사의 "
     "발표나 뉴스가 같은 묶음의 다른 질문에도 함께 움직입니다."),
    ("spacex", "스페이스X",
     "스페이스X 발사·IPO 질문 모아보기",
     "스페이스X의 연간 로켓 발사 횟수와 기업공개(IPO) 관련 질문입니다. 발사 일정과 상장 시점이 "
     "확률을 움직입니다."),
    ("conflict", "분쟁·휴전",
     "분쟁·휴전·중동 질문 모아보기",
     "휴전 유지, 핵 합의, 해협 통항처럼 전쟁과 외교 결과를 묻는 질문들입니다. 같은 지역의 "
     "질문끼리는 한 뉴스에 함께 움직이는 일이 많습니다."),
    ("elections", "해외 선거·정치",
     "해외 선거·정치 일정 질문 모아보기",
     "해외 대선과 주요 정치 일정을 묻는 질문들입니다. 여론조사와 후보 등록, 법적 절차가 확률을 "
     "움직입니다. 예측판은 국내 정치·선거는 다루지 않습니다."),
    ("oil-energy", "유가·에너지",
     "국제유가·에너지 질문 모아보기",
     "국제유가와 에너지 공급을 묻는 질문들입니다. 해협 통항, 감산, 제재 같은 공급 변수와 수요 "
     "전망이 함께 확률을 움직입니다."),
]
FAMILY_BY_ID = {f[0]: f for f in FAMILIES}
FAMILY_ORDER = {f[0]: i for i, f in enumerate(FAMILIES)}
GROUP_MIN = 2


# ---------------------------------------------------------------------------
# 같은 질문, 다른 출처 — 이슈 페이지 통합(2026-12-19)
# ---------------------------------------------------------------------------
# 두 출처가 사실상 같은 질문(같은 회의·같은 기준선·같은 마감)을 따로 올리면 이슈 페이지가
# 두 개로 갈라져 거의 같은 페이지가 된다. 아래 표의 왼쪽(따라가는 쪽) 이슈는 페이지를 따로
# 만들지 않고, 오른쪽(대표) 이슈 페이지에 "같은 질문, 다른 출처" 칸으로 함께 보여 준다.
# 옛 주소(따라가는 쪽 페이지)는 대표 페이지로 자동 이동하는 안내 페이지로 남긴다.
# key 는 '.' 과 '-' 를 같은 것으로 본다. 두 이슈가 모두 진행 중일 때만 합친다.
SAME_QUESTION = {
    # 2027년 1월 FOMC 0.25%p 인상 — Kalshi 회의 결정 질문 → Polymarket 대표 이슈
    "kalshi-kxfeddecision-27jan-h25": "fed-jan-hike",
    # 비트코인 연내 $40,000 아래 도달 — Polymarket 자동 선정 질문 → Kalshi 대표 이슈
    "auto-7494893": "kalshi-kxbtcminy-27jan01-40000.00",
}


def _nk(key: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(key or "").strip().lower()).strip("-")


def same_question_map(items: list) -> dict:
    """{따라가는 이슈 key: 대표 이슈 key} — 두 이슈가 지금 목록에 모두 있을 때만."""
    live = {_nk(it.get("key")): it.get("key") for it in items if it.get("key")}
    out = {}
    for dup, primary in SAME_QUESTION.items():
        d, p = live.get(_nk(dup)), live.get(_nk(primary))
        if d and p and d != p:
            out[d] = p
    return out


# 2026-12-28: 정치 결과(퇴임·선거)와 전쟁·분쟁 질문은 페이지는 남기되 색인하지 않고(noindex,follow)
# 홈 목록·이슈 허브 목록·sitemap 에서 뺀다(AdSense '가치가 별로 없는 콘텐츠'·민감 주제 대응).
SENSITIVE_FAMILIES = {"conflict", "elections"}


def is_sensitive(it: dict) -> bool:
    """정치 결과·분쟁 질문인지(SENSITIVE_FAMILIES)."""
    return family_of(it) in SENSITIVE_FAMILIES


def group_slug(fid: str) -> str:
    return f"group-{fid}"


def _text(it: dict) -> str:
    return " ".join(str(it.get(k) or "") for k in ("title", "question", "event_title", "option")).lower()


def family_of(it: dict) -> str | None:
    t = _text(it)
    if "rental price" in t or "임대 시세" in t:
        return "gpu-rental"
    if re.search(r"bitcoin|ethereum|비트코인|이더리움", t) and "satoshi" not in t and "사토시" not in t:
        if re.search(r"\$|price|가격|dip|reach|hit|how low|how high", t):
            return "coin-price"
    if re.search(r"\bcpi\b|\bgdp\b|inflation|unemployment|payroll|\bpce\b|물가|성장률|실업률|고용", t):
        return "us-macro"
    if re.search(r"jensen huang|젠슨 황|anthropic|앤트로픽|openai|오픈ai|market share|시장점유율|"
                 r"best ai model|최고 ai 모델|ai model|nvidia ceo", t):
        return "ai-companies"
    if re.search(r"spacex|스페이스\s?x", t):
        return "spacex"
    if re.search(r"\bfed\b|fomc|연준|federal reserve|fed funds|기준금리", t):
        return "fed-rates"
    if re.search(r"ceasefire|휴전|iran|이란|hormuz|호르무즈|ukraine|우크라이나|israel|이스라엘|"
                 r"nuclear deal|핵 합의", t):
        return "conflict"
    if re.search(r"election|대선|le pen|르펜|president|대통령|trump|트럼프", t):
        return "elections"
    if re.search(r"\boil\b|crude|opec|유가|브렌트|wti|원유", t):
        return "oil-energy"
    return None


def groups(items: list) -> dict:
    out: dict[str, list] = {}
    for it in items:
        f = family_of(it)
        if f:
            out.setdefault(f, []).append(it)
    kept = {f: v for f, v in out.items() if len(v) >= GROUP_MIN}
    return dict(sorted(kept.items(), key=lambda kv: FAMILY_ORDER.get(kv[0], 99)))


# ---------------------------------------------------------------------------
def _n1(v) -> str:
    try:
        return "%.1f" % float(v)
    except (TypeError, ValueError):
        return "—"


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _title(it: dict) -> str:
    return re.sub(r"\s+", " ", str(it.get("title") or "")).strip().rstrip("?").strip()


def threshold(it: dict) -> float | None:
    """선택지에서 기준선 숫자 하나(40,000 / 12.00 / 4.25 / 25bps). 구간형은 아래쪽 값.
    날짜만 있는 선택지(December 31 등)는 기준선이 없다고 본다."""
    opt = str(it.get("option") or "")
    if not re.search(r"[$%↓↑]|bps|above|below|\d,\d{3}|\d\s+to\s+\d", opt, re.I):
        return None
    m = re.search(r"([\d]{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)([kKmMtT])?(?![A-Za-z])", opt)
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    mult = {"k": 1e3, "m": 1e6, "t": 1e12}.get((m.group(2) or "").lower())
    return v * mult if mult else v


def asset_of(it: dict) -> str:
    t = _text(it)
    if re.search(r"bitcoin|btc|비트코인", t):
        return "BTC"
    if re.search(r"ethereum|\beth\b|이더리움", t):
        return "ETH"
    m = re.search(r"\b([bh]\d{3})\b", t)
    return m.group(1).upper() if m else ""


KIND_TEXT = {
    "평균형": "판정은 그달 한 달 평균값으로 합니다. 하루 시세가 잠깐 기준선을 넘는 것만으로는 YES가 되지 않습니다.",
    "회의 결정": "해당 FOMC 회의에서 발표되는 결정으로 판정합니다. 회의 전까지는 물가·고용 지표와 연준 인사 발언에 따라 확률이 움직입니다.",
    "발표치형": "정부 기관이 발표하는 공식 수치로 판정합니다. 발표일 전에는 시장 예상치가, 발표 당일에는 실제 수치가 확률을 움직입니다.",
    "마감가형": "정해진 시점의 가격이 구간 안에 있는지로 판정합니다. 중간에 구간을 벗어났다가 돌아와도 그 시점 값만 봅니다.",
    "시점 상태": "정해진 시점(마감일)의 순위나 상태로 판정합니다. 그 전에 잠깐 앞서거나 뒤처진 것은 판정에 들어가지 않습니다.",
    "도달형": "기간 안에 값이 한 번이라도 기준선에 닿으면 YES로 판정합니다. 마감 시점의 값과는 상관이 없습니다.",
    "유지형": "정해진 날짜까지 상태가 끊기지 않고 이어져야 YES입니다. 중간에 한 번이라도 깨지면 NO로 판정됩니다.",
    "연간 횟수": "그해 연준이 금리를 몇 번 바꾸는지 연말에 세어 판정합니다. 회의 하나의 결정만으로는 정해지지 않습니다.",
    "집계형": "기간 동안 쌓인 숫자가 기준을 넘는지로 판정합니다. 기간이 지날수록 남은 여유가 줄어 확률이 한쪽으로 쏠리기 쉽습니다.",
    "선거 결과": "공식 선거 결과로 판정합니다. 여론조사와 후보 등록 같은 일정이 확률을 움직입니다.",
    "시점형": "정해진 날짜 전에 일이 일어나면 YES입니다. 아무 일 없이 날짜가 다가오면 확률이 내려가는 경향이 있습니다.",
}


def josa(word: str, with_batchim: str, without: str) -> str:
    """앞말 마지막 글자 받침에 맞는 조사. 따옴표·물음표는 건너뛴다. ('으로/로'는 ㄹ받침이면 '로')"""
    w = re.sub(r"[\s'\"?!.)\]%]+$", "", word or "")
    if not w:
        return without
    ch = w[-1]
    if "가" <= ch <= "힣":
        jong = (ord(ch) - 0xAC00) % 28
        if with_batchim == "으로" and jong == 8:
            return without
        return with_batchim if jong else without
    if ch.isdigit():
        return with_batchim if ch in "013678" else without
    return without


def question_kind(it: dict) -> tuple[str, str]:
    """(짧은 이름, 쉬운 말 한 문장). 모르면 ("", "")."""
    q = str(it.get("question") or "").lower()
    opt = str(it.get("option") or "")
    ev = str(it.get("event_title") or "").lower()
    k = ""
    if re.search(r"rate (?:cuts?|hikes?) (?:happen )?in \d{4}|how many fed rate", q + " " + ev):
        k = "연간 횟수"
    elif "average" in q and "rental" in q:
        k = "평균형"
    elif re.search(r"\bfed\b|federal reserve|fomc", q) and re.search(r"meeting|decisions?\b", q):
        k = "회의 결정"
    elif re.search(r"\bcpi\b|inflation|unemployment|payroll", q):
        k = "발표치형"
    elif re.search(r"price on|price at|between \$", q) or re.search(r"\d\s+to\s+\d", opt):
        k = "마감가형"
    elif re.search(r"at the end of|end of (?:the )?year", q):
        k = "시점 상태"
    elif re.search(r"\bdip\b|how low|how high|\bhit\b|\breach\b|be below .* by|be above .* by", q) or "↓" in opt or "↑" in opt:
        k = "도달형"
    elif re.search(r"continues? through", q):
        k = "유지형"
    elif re.search(r"how many|this week|this month", q) or re.match(r"(above|below)\s+\d", opt, re.I):
        k = "집계형"
    elif "election" in q:
        k = "선거 결과"
    elif re.search(r"\bbefore\b|\bby\b", q):
        k = "시점형"
    return (k, KIND_TEXT.get(k, ""))


# ---------------------------------------------------------------------------
def compare_sentence(it: dict, members: list) -> str:
    """같은 묶음 안에서 이 질문의 위치. 같은 기준선을 다른 출처가 다루면 그 차이부터."""
    others = [m for m in members if m.get("key") != it.get("key")]
    if not others:
        return ""
    yes = _f(it.get("yes")) or 0.0
    th = threshold(it)
    parts = []
    # 1) 같은 기준선 · 비슷한 마감 · 다른 출처 = 사실상 같은 질문
    for m in others:
        mt = threshold(m)
        if th is None or mt is None or abs(mt - th) > 1e-6:
            continue
        if asset_of(m) != asset_of(it):
            continue
        if (m.get("source") or "Polymarket") == (it.get("source") or "Polymarket"):
            continue
        try:
            gap = abs((date.fromisoformat(str(m.get("end_date"))[:10]) -
                       date.fromisoformat(str(it.get("end_date"))[:10])).days)
        except ValueError:
            gap = 99
        if gap <= 7:
            d = (_f(m.get("yes")) or 0) - yes
            way = "같은 수준으로" if abs(d) < 0.5 else f"{_n1(abs(d))}%p {'높게' if d > 0 else '낮게'}"
            parts.append(f"거의 같은 질문인 '{_title(m)}'는 다른 출처에서 {_n1(m.get('yes'))}%로, "
                         f"이 페이지보다 {way} 봅니다.")
            break
    # 2) 묶음 안 순위와 바로 위·아래 질문
    ranked = sorted(members, key=lambda m: -(_f(m.get("yes")) or 0))
    r = next(i for i, m in enumerate(ranked) if m.get("key") == it.get("key"))
    name = FAMILY_BY_ID[family_of(it)][1]
    if r == 0:
        pos = "가장 높습니다"
    elif r == len(ranked) - 1:
        pos = "가장 낮습니다"
    else:
        pos = f"{r + 1}번째로 높습니다"
    s = f"같은 {name} 질문 {len(members)}개 가운데 이 질문에서 시장이 본 확률이 {pos}."
    near = []
    if r > 0:
        up = ranked[r - 1]
        near.append(f"바로 위는 '{_title(up)}' {_n1(up.get('yes'))}%")
    if r < len(ranked) - 1:
        dn = ranked[r + 1]
        near.append(f"바로 아래는 '{_title(dn)}' {_n1(dn.get('yes'))}%")
    if near:
        s += " " + ", ".join(near) + "입니다."
    parts.append(s)
    # 3) 마감이 가장 빠르거나 늦은 질문이면 한마디
    ends = sorted(members, key=lambda m: str(m.get("end_date") or "9999"))
    first_day = str(ends[0].get("end_date") or "")[:10]
    last_day = str(ends[-1].get("end_date") or "")[:10]
    mine = str(it.get("end_date") or "")[:10]
    if first_day == last_day or len(members) < 3:
        pass
    elif mine == first_day and sum(1 for m in members if str(m.get("end_date") or "")[:10] == first_day) == 1:
        parts.append("이 묶음에서 마감이 가장 빠른 질문이라 결과가 먼저 나옵니다.")
    elif mine == last_day and sum(1 for m in members if str(m.get("end_date") or "")[:10] == last_day) == 1:
        parts.append("이 묶음에서 마감이 가장 늦은 질문이라 다른 질문의 결과가 먼저 나온 뒤에도 남습니다.")
    return " ".join(parts)


# ---------------------------------------------------------------------------
GENERIC_WATCH = (
    "큐레이션 해설이 아직 붙지 않은 마켓입니다",
    "확률 변화 폭과 거래량을 함께 보면",
)
GENERIC_EXPLAIN = (
    "분야의 글로벌 예측시장 마켓으로",
    "분야의 글로벌 공개 시장 마켓입니다",
)


def is_generic(text: str, marks: tuple) -> bool:
    t = str(text or "")
    return not t.strip() or any(m in t for m in marks)


def data_watch(it: dict, pts: list) -> str:
    """이 이슈 숫자로만 쓴 관전 포인트 2~3문장."""
    out = []
    d1w, d24 = _f(it.get("change_1w")), _f(it.get("change_24h"))
    if d1w is not None and abs(d1w) >= 3:
        out.append(f"지난 1주 사이 시장이 본 확률이 {_n1(abs(d1w))}%p {'올랐습니다' if d1w > 0 else '내렸습니다'}"
                   + (f"(24시간 {('+' if d24 > 0 else '−') + _n1(abs(d24))}%p)." if d24 not in (None, 0) and abs(d24) >= 0.5 else "."))
    elif d24 is not None and abs(d24) >= 2:
        out.append(f"최근 24시간 사이 {_n1(abs(d24))}%p {'올라' if d24 > 0 else '내려'} 하루 움직임이 큰 편입니다.")
    v24, vt = _f(it.get("volume_24h")), _f(it.get("volume_total"))
    if v24 and vt and vt > 0:
        ratio = 100 * v24 / vt
        if ratio >= 10:
            out.append(f"지금까지 전체 거래의 {_n1(ratio)}%가 최근 하루에 몰렸을 만큼 관심이 쏠려 있습니다.")
        elif 0.1 <= ratio < 2:
            out.append("최근 하루에는 거래가 조용한 편이라, 확률이 크게 바뀌려면 새 소식이 필요해 보입니다.")
    if len(pts) >= 4:
        swings = [abs(pts[i][1] - pts[i - 1][1]) for i in range(1, len(pts))]
        big = max(swings)
        if big >= 10:
            i = swings.index(big) + 1
            out.append(f"기록 중 하루에 가장 크게 움직인 날은 {int(pts[i][0][5:7])}월 {int(pts[i][0][8:10])}일로 "
                       f"{_n1(big)}%p였습니다.")
    yes = _f(it.get("yes")) or 0
    if 40 <= yes <= 60:
        out.append("확률이 50% 가까이에 있어 다음 뉴스 하나에 방향이 갈릴 수 있습니다.")
    return " ".join(out[:3])


def data_background(it: dict, src_label: str) -> str:
    t = _title(it)
    fam = family_of(it)
    lead = f"'{t}'를 묻는 {src_label} 마켓입니다."
    if fam:
        lead += f" 예측판은 이 질문을 {FAMILY_BY_ID[fam][1]} 묶음으로 함께 보여 줍니다."
    return lead
