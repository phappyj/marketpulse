#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
예측판 — 이슈 페이지 심층화(대표 이슈·허브) 정책과 해설 문장
=====================================================================

AdSense '가치가 별로 없는 콘텐츠' 대응(2026-12-19)으로 이슈 페이지를
「주제 허브(group-*.html) + 대표 이슈」 중심으로 정리한다.

- representative_keys(items) : 색인 유지 + 심층 보강할 대표 이슈(15~20개)의 key 집합
- is_representative(...)     : 대표 이슈인지
- thin             : 본문 1,500자 미만 페이지는 대표가 아니어도 색인하지 않는다
- family_background(fam)     : 주제 묶음별 '질문 배경' 보강 문단
- kind_guide(label)          : 판정 방식별 해석 기준 해설
- recent_comment(...)        : 최근 확률 변화 코멘트(수치·기록 기반)
- faq(...)                   : 대표 이슈 페이지용 자주 묻는 질문(수치 기반)

표준 라이브러리만 쓴다. 문장에 쓰는 숫자는 markets.json·issue_history.json 값만 쓴다.
"""

from __future__ import annotations

import re
from datetime import date

THIN_CHARS = 1500      # 이보다 짧은 이슈 페이지는 noindex,follow (+ sitemap 제외)
MIN_REP = 15
MAX_REP = 20

# 대표 이슈 우선 목록(운영자가 고른 큐레이션 이슈). 괄호 안은 지금 쓰는 key 표기.
# key 는 '.' 과 '-' 를 같은 것으로 보고 비교한다(norm_key).
REPRESENTATIVE_PRIORITY = [
    "fed-jan-hike",
    "fed-hike-hike-hike",
    "fed-cuts-2026-zero",
    "kalshi-kxfeddecision-27jan-h25",
    "kalshi-kxcpiyoy-26dec-t3.3",
    "kalshi-kxgdp-27jan28-t2.0",
    "kalshi-kxbtcy-27jan0100-b47500",
    "kalshi-kxbtcminy-27jan01-40000.00",
    "kalshi-kxethminy-27jan01-1250",
    "satoshi-move",
    "best-model-google-dec",
    "kalshi-kxopenshare-26dec21-17.2",
    "kalshi-kxspacexcount-26b-142",
    "israel-iran-ceasefire",
    "lepen-france",
    "spacex-ipo",
    "kalshi-kxhormuznorm-26mar17-b270501",
    "kalshi-kxtrumpout27-27-28",
    "kalshi-kxusairanagreement-27-27jul",
]


def norm_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(key or "").strip().lower()).strip("-")


def representative_keys(items: list) -> set[str]:
    """대표 이슈 key 집합(norm_key 기준).

    1) 우선 목록에 있고 지금 살아 있는 이슈를 먼저 고른다.
    2) 15개가 안 되면 자동 선정(auto)이 아닌 이슈를 거래량 순으로 보충한다.
    3) 20개를 넘으면 우선 목록 순서대로 자른다.
    """
    live = {norm_key(it.get("key")): it for it in items if it.get("key")}
    picked: list[str] = []
    for k in REPRESENTATIVE_PRIORITY:
        n = norm_key(k)
        if n in live and n not in picked:
            picked.append(n)
    if len(picked) < MIN_REP:
        extra = [it for it in items
                 if not it.get("auto") and norm_key(it.get("key")) not in picked]
        extra.sort(key=lambda x: -(float(x.get("volume_24h") or 0)))
        for it in extra:
            if len(picked) >= MIN_REP:
                break
            picked.append(norm_key(it.get("key")))
    if len(picked) > MAX_REP:
        picked = picked[:MAX_REP]
    return set(picked)


def is_representative(item: dict, reps: set[str]) -> bool:
    return norm_key(item.get("key")) in reps


# ---------------------------------------------------------------------------
# 주제 묶음별 '질문 배경' 보강 문단 (대표 이슈 페이지 · 허브 페이지 공용)
# ---------------------------------------------------------------------------
FAMILY_BACKGROUND = {
    "fed-rates": (
        "미국 연준(FOMC)의 금리 결정은 달러, 미국 주식, 신흥국 통화와 코인 시장까지 한꺼번에 "
        "움직이는 가장 큰 매크로 이벤트입니다. 예측판은 회의별 결정 질문과 연간 인상·인하 횟수 "
        "질문을 함께 보여 주어, 시장이 ‘다음 회의’와 ‘올해 전체 경로’를 각각 어떻게 보고 있는지 "
        "비교할 수 있게 합니다."
    ),
    "us-macro": (
        "미국의 물가(CPI·PCE)와 성장률(GDP), 고용 지표는 연준의 금리 결정과 주가·환율·코인에 "
        "직접 영향을 줍니다. 같은 통계라도 ‘전년 대비 상승률이 기준선을 넘는가’, ‘성장률이 "
        "기준선을 넘는가’처럼 질문 방식이 다르므로, 확률을 비교할 때는 기준선과 발표 시점을 "
        "함께 봐야 합니다."
    ),
    "coin-price": (
        "비트코인·이더리움 가격 질문은 ‘도달형(기간 안에 한 번이라도 닿는가)’과 "
        "‘마감가형(정해진 시점의 가격)’으로 나뉩니다. 기준선이 가까울수록, 마감이 멀수록 확률이 "
        "완만하게 움직이며, 미국 현물 ETF 자금 흐름과 연준 금리 기대, 달러 흐름이 함께 반영됩니다."
    ),
    "gpu-rental": (
        "GPU 임대 시세는 AI 학습·추론 수요를 시간당 임대료로 드러내는 지표입니다. 같은 GPU라도 "
        "기준 월과 기준선이 다르면 확률이 크게 달라지므로, 한 표에 나란히 놓고 수요·공급의 "
        "방향을 비교합니다."
    ),
    "ai-companies": (
        "AI 기업의 기업가치·모델 순위·시장점유율·경영진 질문입니다. 한 회사의 발표나 뉴스가 "
        "같은 묶음의 다른 질문에도 함께 반영되기 때문에, 질문별 마감일과 기준(점유율 집계 기간, "
        "모델 평가 방식)을 확인하는 것이 중요합니다."
    ),
    "spacex": (
        "스페이스X의 발사 횟수와 기업공개(IPO) 관련 질문입니다. 발사 일정은 날씨·정비·규제로 "
        "자주 밀리기 때문에, 남은 기간과 이미 마친 발사 횟수를 함께 봐야 합니다."
    ),
    "conflict": (
        "휴전 유지, 핵 합의, 해협 통항 정상화처럼 분쟁·외교의 결과를 묻는 질문입니다. 같은 "
        "지역의 질문은 하나의 뉴스에 함께 움직이고, 마감이 길수록 조건이 깨질 시간이 많아 "
        "확률이 낮게 형성되는 경향이 있습니다."
    ),
    "elections": (
        "해외 선거·정치 일정을 묻는 질문입니다. 여론조사, 후보 등록, 재판 일정이 확률을 "
        "움직입니다. 예측판은 국내 정치·선거 이슈는 다루지 않고 해외 이벤트만 정리합니다."
    ),
    "oil-energy": (
        "국제유가와 에너지 공급을 묻는 질문입니다. 공급 차질(해협 통항, 감산, 제재)과 수요 "
        "전망이 함께 확률을 움직입니다."
    ),
    "": (
        "해외 공개 예측 데이터에서 이 질문의 YES 확률이 어떻게 매겨지고 있는지, 최근 며칠 사이 "
        "어느 방향으로 움직였는지를 정리한 페이지입니다. 원문 질문의 판정 조건과 마감일을 함께 "
        "확인하면 숫자를 훨씬 정확하게 읽을 수 있습니다."
    ),
}

FAMILY_GUIDE = {
    "fed-rates": (
        "FOMC는 미국 연방준비제도가 한 해 8차례 여는 기준금리 결정 회의입니다. 질문은 보통 "
        "‘특정 회의에서 기준금리를 25bp(0.25%p) 올리는가’ 또는 ‘올해 금리를 몇 번 바꾸는가’ "
        "형태입니다. 같은 회의를 다룬 질문이 두 곳 이상에서 보이면 그 차이는 질문 문구와 출처의 "
        "차이에서 오므로, 확률을 비교할 때는 기준이 되는 회의와 인상 폭을 먼저 맞춰 보세요."
    ),
    "us-macro": (
        "물가·성장률·고용 같은 공식 통계는 발표 전에는 시장 예상치가, 발표 당일에는 실제 수치가 "
        "확률을 움직입니다. ‘기준선 초과’ 질문은 예상치와 기준선의 거리에 따라 확률이 급하게 "
        "바뀌므로, 발표 일정과 지표의 기준(전년 대비·계절 조정 여부)을 함께 확인하는 것이 좋습니다."
    ),
    "coin-price": (
        "같은 ‘비트코인 4만 달러’라도 도달형은 기간 안에 한 번 닿기만 하면 YES이고, 마감가형은 "
        "정해진 시점의 가격만 봅니다. 그래서 도달형 질문이 보통 더 높은 확률로 거래됩니다. "
        "기준선 사다리를 위에서 아래로 읽으면 시장이 보는 가격 범위를 한눈에 볼 수 있습니다."
    ),
    "gpu-rental": (
        "GPU 임대 시세 질문은 보통 그달 하루하루 임대 가격의 평균이 기준선을 넘는지로 판정합니다. "
        "월초에는 남은 날의 영향이 커 확률이 크게 흔들리고, 월말로 갈수록 이미 쌓인 평균에 "
        "가까워집니다. B200·H100 같은 모델 이름과 기준선, 기준 월을 함께 비교하세요."
    ),
    "ai-companies": (
        "기업가치·모델 순위·시장점유율은 발표 주기와 집계 방식이 제각각입니다. 예를 들어 "
        "시장점유율 질문은 ‘이번 주’처럼 짧은 기간을 기준으로 하는 경우가 많아 주마다 확률이 "
        "새로 매겨집니다. 질문 아래 원문에서 집계 기관과 기간을 확인하세요."
    ),
    "spacex": (
        "발사 횟수 질문은 ‘올해 누적 발사가 기준을 넘는가’처럼 남은 일정과 이미 마친 횟수를 "
        "함께 보는 형태가 많습니다. IPO 관련 질문은 상장 시점과 시가총액 기준을 확인해야 합니다."
    ),
    "conflict": (
        "휴전·핵 합의·해협 통항 질문은 ‘유지형’(정해진 날까지 상태가 이어지는가)과 "
        "‘시점형’(정해진 날 전에 일이 일어나는가)으로 나뉩니다. 유지형은 마감이 길수록, "
        "시점형은 마감이 가까울수록 확률이 낮아지는 경향이 있습니다."
    ),
    "elections": (
        "선거 질문은 후보 확정, 여론조사, 법적 절차에 따라 확률이 크게 움직입니다. 같은 선거를 "
        "다룬 다른 질문이나 다른 시점의 질문을 나란히 놓고 보면 판세 변화를 더 분명하게 읽을 수 "
        "있습니다."
    ),
    "oil-energy": (
        "유가 질문은 공급 차질과 수요 전망이 겹쳐 움직입니다. ‘사상 최고치 도달’ 같은 질문은 "
        "기준이 되는 유종(브렌트·WTI)과 기간을 먼저 확인하세요."
    ),
    "": (
        "이 묶음은 같은 주제의 질문을 한 표에 모아 놓은 페이지입니다. 질문마다 기준선·마감일·"
        "판정 방식이 다르므로, 표의 숫자를 비교하기 전에 판정 방식과 마감일을 먼저 확인하세요."
    ),
}


def family_background(family: str | None) -> str:
    return FAMILY_BACKGROUND.get(family or "", FAMILY_BACKGROUND[""])


def family_guide(family: str | None) -> str:
    return FAMILY_GUIDE.get(family or "", FAMILY_GUIDE[""])


# ---------------------------------------------------------------------------
# 판정 방식별 '판정 기준 해설' — question_kind() 라벨에 맞춰 더 길게 설명한다.
# ---------------------------------------------------------------------------
KIND_GUIDE = {
    "회의 결정": (
        "미국 연방준비제도(FOMC)가 정해진 회의에서 발표하는 기준금리 결정을 기준으로 판정합니다. "
        "회의 전까지는 물가(CPI·PCE)·고용(비농업 고용·실업률) 지표와 연준 인사들의 발언이 확률을 "
        "움직이고, 회의가 가까워지면 확률이 0% 또는 100% 쪽으로 쏠립니다. ‘25bp 인상’은 "
        "기준금리 목표 범위를 0.25%p 올린다는 뜻이며, ‘동결’은 그대로 두는 것입니다."
    ),
    "도달형": (
        "기간 안에 값이 기준선에 한 번이라도 닿으면 YES입니다. 마감 시점의 종가가 아니라 장중 "
        "터치(또는 원문에 적힌 특정 가격 지표)가 기준이므로, 같은 기준선이라도 ‘마감가’를 묻는 "
        "질문보다 확률이 높게 나오는 경향이 있습니다. 어느 거래소·어느 시각의 가격을 기준으로 "
        "하는지는 원문 질문을 확인해야 합니다."
    ),
    "마감가형": (
        "정해진 시점(마감일)의 가격이 특정 구간 안에 있는지로 판정합니다. 중간에 구간을 벗어나거나 "
        "닿았던 것은 결과에 반영되지 않습니다. 같은 날짜·다른 구간의 질문들을 나란히 놓으면 시장이 "
        "보는 가격 분포를 읽을 수 있습니다."
    ),
    "평균형": (
        "그 달의 하루하루 가격을 평균한 값이 기준선을 넘는지로 판정합니다. 하루만 잠깐 튀는 것으로는 "
        "YES가 되지 않고, 월말로 갈수록 남은 날의 영향이 커집니다."
    ),
    "발표치형": (
        "정부·공식 기관이 발표하는 수치(예: CPI 상승률, GDP 성장률)를 기준으로 판정합니다. 발표 "
        "전에는 시장 예상치와 최근 지표가 확률을 움직이고, 발표가 임박하면 확률이 실제 수치에 "
        "가까워집니다. 잠정치와 확정치가 다를 수 있으니 어느 발표를 기준으로 하는지 원문을 "
        "확인하세요."
    ),
    "시점 상태": (
        "정해진 시점의 순위나 상태를 기준으로 판정합니다. 그 전에 잠깐 앞서거나 뒤처진 것은 결과에 "
        "반영되지 않습니다."
    ),
    "유지형": (
        "정해진 날짜까지 상태가 끊기지 않고 이어져야 YES입니다. 중간에 한 번이라도 조건이 깨지면 "
        "NO가 되므로, 마감이 길수록 확률이 낮아지는 경향이 있습니다."
    ),
    "연간 횟수": (
        "그해 연준이 기준금리를 몇 번 바꾸는지 연말에 세어 판정합니다. 회의 하나의 결과가 아니라 "
        "1년 전체 일정이 확률에 반영되므로, 단일 회의 질문과는 다르게 움직입니다."
    ),
    "집계형": (
        "기간 동안 쌓인 숫자나 횟수가 기준을 넘는지로 판정합니다. 기간이 지날수록 남은 여유가 줄어 "
        "확률이 한쪽으로 쏠리기 쉽습니다."
    ),
    "선거 결과": (
        "공식 선거 결과로 판정합니다. 여론조사, 후보 등록, 재판·법적 절차 같은 일정이 확률을 "
        "움직입니다. 예측판은 국내 정치·선거는 다루지 않고 해외 이벤트만 정리합니다."
    ),
    "시점형": (
        "정해진 날짜 전에 해당 일이 일어나면 YES입니다. 아무 일 없이 날짜가 다가오면 확률이 "
        "내려가는 경향이 있습니다."
    ),
}


def kind_guide(label: str, fallback: str = "") -> str:
    if label and label in KIND_GUIDE:
        return KIND_GUIDE[label]
    return fallback or (
        "원문 질문의 문장과 선택지가 판정의 기준입니다. 같은 사건이라도 어느 시점의 값인지, "
        "한 번이라도 닿는지·마감 때의 값인지에 따라 결과가 달라지므로, 아래 원문 질문을 함께 "
        "확인하세요."
    )


# ---------------------------------------------------------------------------
# 숫자 도우미
# ---------------------------------------------------------------------------
def _n1(v) -> str:
    try:
        return "%.1f" % float(v)
    except (TypeError, ValueError):
        return "—"


def _short(day: str) -> str:
    try:
        d = date.fromisoformat(str(day)[:10])
    except ValueError:
        return str(day)
    return f"{d.month}월 {d.day}일"


def _signed(v) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "—"
    if abs(f) < 0.05:
        return "변동 없음"
    return ("+" if f > 0 else "−") + _n1(abs(f)) + "%p"


# ---------------------------------------------------------------------------
# 최근 확률 변화 코멘트 — issue_history 포인트와 지금 변동값만 사용
# ---------------------------------------------------------------------------
def recent_comment(it: dict, pts: list) -> str:
    """최근 확률이 어떻게 움직였는지 문단 1개(평문)."""
    out = []
    yes = _n1(it.get("yes"))
    if len(pts) >= 2:
        recent = pts[-3:]
        chain = " → ".join(f"{_short(p[0])} {_n1(p[1])}%" for p in recent)
        out.append(f"예측판이 날마다 마지막 값으로 남긴 최근 기록은 {chain}입니다.")
        hi = max(pts, key=lambda p: p[1])
        lo = min(pts, key=lambda p: p[1])
        if abs(hi[1] - lo[1]) >= 0.05:
            out.append(f"기록이 시작된 뒤 가장 높았던 날은 {_short(hi[0])} {_n1(hi[1])}%, 가장 낮았던 날은 "
                       f"{_short(lo[0])} {_n1(lo[1])}%였습니다.")
        swings = [abs(pts[i][1] - pts[i - 1][1]) for i in range(1, len(pts))]
        if swings:
            big = max(swings)
            if big >= 1:
                i = swings.index(big) + 1
                out.append(f"기록 기간 중 하루에 가장 크게 움직인 날은 {_short(pts[i][0])}로, 그날 "
                           f"{_n1(big)}%p 움직였습니다.")
    d24, d1w = it.get("change_24h"), it.get("change_1w")
    bits = []
    if d24 is not None:
        bits.append(f"24시간 {_signed(d24)}")
    if d1w is not None:
        bits.append(f"지난 1주 {_signed(d1w)}")
    if bits:
        out.append(f"현재 YES 확률은 {yes}%이고, " + " · ".join(bits) + "입니다.")
    else:
        out.append(f"현재 YES 확률은 {yes}%입니다.")
    if it.get("change_1m") is not None:
        out.append(f"1개월 전과 비교하면 {_signed(it.get('change_1m'))} 차이입니다.")
    v24 = it.get("volume_24h")
    try:
        if float(v24 or 0) > 0:
            out.append(f"24시간 거래량은 {round(float(v24)):,}이며, 거래량이 적은 날에는 같은 뉴스에도 "
                       "확률이 크게 흔들릴 수 있습니다.")
    except (TypeError, ValueError):
        pass
    out.append("확률은 공식 발표·뉴스·거래량에 따라 하루에도 여러 번 바뀌므로, 이 페이지의 숫자는 "
               "기준 시각의 저장값으로 읽어 주세요.")
    return " ".join(out)


def recent_comment_with_article(it: dict, pts: list, latest_article: dict | None) -> str:
    """recent_comment + 이 이슈를 다룬 최신 확률 리포트 제목을 한 문장으로 잇는다."""
    base = recent_comment(it, pts)
    if latest_article:
        base += (f" 이 이슈를 다룬 최신 확률 리포트로 「{latest_article.get('title', '')}」"
                 f"({latest_article.get('published', '')})가 있으니 함께 읽어 보세요.")
    return base


# ---------------------------------------------------------------------------
# 대표 이슈 페이지용 자주 묻는 질문(수치 기반)
# ---------------------------------------------------------------------------
def faq(it: dict, kind_label: str, kind_text: str, end_kr_txt: str) -> list[tuple[str, str]]:
    title = str(it.get("title") or "").strip().rstrip("?")
    yes = float(it.get("yes") or 0)
    vol = it.get("volume_24h")
    qa: list[tuple[str, str]] = []
    qa.append((
        f"‘{title}’의 YES 확률 {_n1(yes)}%는 무슨 뜻인가요?",
        f"해외 공개 예측 데이터에서 이 질문의 YES가 {_n1(yes)}%로 매겨져 있다는 뜻입니다. "
        f"참가자들이 같은 판단을 {_n1(yes)}%의 비중으로 ‘그렇다’고 본다는 의미이며, 결과를 "
        "보장하는 예측이 아닙니다.",
    ))
    qa.append((
        "언제, 어떤 기준으로 판정되나요?",
        f"마감은 {end_kr_txt}입니다. 판정 방식은 ‘{kind_label or '원문 질문 기준'}’이며, "
        + (kind_text or "원문 질문의 문장과 선택지가 기준입니다."),
    ))
    try:
        vol_txt = f"{round(float(vol)):,}" if vol is not None else ""
    except (TypeError, ValueError):
        vol_txt = ""
    qa.append((
        "이 확률은 얼마나 믿을 수 있나요?",
        "확률은 ‘정답’이 아니라 시장 참가자들이 매긴 값입니다. "
        + (f"24시간 거래량은 {vol_txt}이고, " if vol_txt else "")
        + "거래량이 적으면 소수 참가자의 의견으로 확률이 쉽게 흔들립니다. 뉴스·공식 발표에 따라 "
          "하루에도 여러 번 바뀔 수 있으니 기준 시각과 함께 읽어 주세요.",
    ))
    qa.append((
        "예측판에서 직접 베팅하거나 거래할 수 있나요?",
        "아닙니다. 예측판은 해외 공개 예측 데이터를 한국어로 정리하는 정보 사이트이며, 회원가입·"
        "입금·베팅·거래 기능과 외부 시장 링크를 제공하지 않습니다.",
    ))
    return qa
