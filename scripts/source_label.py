#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
예측판 — 데이터 출처 표기 규칙 (한 곳에서 관리)
=====================================================================

공개 화면(HTML·JS·llms.txt·주간 리포트)에는 해외 예측시장의 **서비스 이름을 직접
쓰지 않는다**. 출처는 작은 글씨로 "해외 공개 예측 데이터"라고만 적고, 갱신 주기만
구분해 보여 준다.

  · 실시간(live)   — 1분마다 갱신되는 공개 API 항목
  · 저장값(stored) — 2시간마다 수집해 저장해 둔 항목

내부 데이터(`data/markets.json` 의 `source` = "Kalshi" / "Polymarket")는 수집 로직이
쓰는 값이므로 그대로 두고, **표시만** 이 모듈을 거쳐 바꾼다.

앞으로 CME FedWatch 같은 금리 선물 기반 지표를 붙일 때는 `FEEDS` 에 kind="rates"
항목을 더하면 카드·상세·리포트가 같은 표기 구조로 함께 표시된다. (CME FedWatch는
사이트 이용약관이 스크래핑을 금지하므로, 제공처 피드/계약 데이터를 받은 뒤 붙인다.)
"""

from __future__ import annotations

# 공개 화면에 쓰는 정식 표기
LABEL = "해외 공개 예측 데이터"
SHORT = "해외 예측 데이터"

# 카드 배지(짧은 표기) — 갱신 방식만 남긴다
TAG_LIVE = "해외 1분"
TAG_STORED = "해외 2시간"
TAG_RATES = "금리 선물"

# 본문 하단/주석용 한 줄
FOOTNOTE = f"출처 · {LABEL}(비베팅 정보 지표)"
FOOTNOTE_SHORT = f"출처 · {SHORT}(비베팅 정보 지표)"

# 내부 source 값 -> 표기 규칙
FEEDS = {
    "polymarket": {
        "kind": "market",
        "fresh": "live",
        "label": LABEL,
        "tag": TAG_LIVE,
        "cls": "live",
        "fresh_txt": "1분마다 실시간 갱신",
        "tip": f"{LABEL} · 1분마다 실시간 갱신",
    },
    "kalshi": {
        "kind": "market",
        "fresh": "stored",
        "label": LABEL,
        "tag": TAG_STORED,
        "cls": "stored",
        "fresh_txt": "2시간마다 갱신",
        "tip": f"{LABEL} · 2시간마다 갱신되는 저장값",
    },
    # 향후 비베팅 지표(예: 금리 선물 기반 확률). 실제 피드를 붙일 때 사용한다.
    "fedwatch": {
        "kind": "rates",
        "fresh": "daily",
        "label": "금리 선물 기반 확률",
        "tag": TAG_RATES,
        "cls": "rates",
        "fresh_txt": "1일 1회 갱신",
        "tip": "금리 선물 가격에서 계산한 확률(비베팅 지표)",
    },
}

# kind 별 안내 문구 — 상세·리포트에서 쓴다
KIND_NOTE = {
    "market": f"{LABEL}: 해외 예측시장이 누구나 볼 수 있게 공개한 확률 값",
    "rates": "금리 선물 기반 확률: 선물 가격에서 계산한 시장 기대값(비베팅 지표)",
}


def feed_key(source: str | None) -> str:
    s = (source or "").strip().lower()
    if s.startswith("polymarket"):
        return "polymarket"
    if s.startswith("kalshi"):
        return "kalshi"
    if s.startswith("fedwatch") or s.startswith("cme"):
        return "fedwatch"
    return "polymarket"


def info(source: str | None) -> dict:
    return FEEDS[feed_key(source)]


def label(source: str | None = None) -> str:
    """본문·고지에 쓰는 출처 이름."""
    return info(source)["label"]


def tag(source: str | None = None) -> str:
    """카드 배지에 쓰는 짧은 표기."""
    return info(source)["tag"]


def cls(source: str | None = None) -> str:
    """CSS 클래스 접미사(live / stored / rates)."""
    return info(source)["cls"]


def fresh(source: str | None = None) -> str:
    return info(source)["fresh_txt"]


def tip(source: str | None = None) -> str:
    return info(source)["tip"]


def kind(source: str | None = None) -> str:
    return info(source)["kind"]


# ---------------------------------------------------------------------------
# 본문 속 제공처 이름 정리(2026-12-21)
#   글(data/articles.json)을 손으로 쓰다 보면 출처 줄이나 표에 제공처 이름이 들어가곤 한다.
#   공개 화면에는 이름을 쓰지 않는다는 규칙을 빌드 단계에서 한 번 더 지킨다.
#   · "데이터(Kalshi·Polymarket)"처럼 괄호 안이 이름뿐이면 괄호째 지운다.
#   · "칼시에서 34%" → "해외 공개 예측 데이터에서 34%"
#   · 그 밖의 이름은 카드 배지와 같은 표기("해외 2시간" / "해외 1분")로 바꾼다.
#   소문자 주소(issues/kalshi-… 같은 slug)는 건드리지 않는다.
# ---------------------------------------------------------------------------
import re as _re

_BRAND = r"(?:Kalshi|KALSHI|Polymarket|POLYMARKET|칼시|폴리마켓)"
_BRAND_RULES = [
    (_re.compile(r"\s*\(\s*" + _BRAND + r"(?:\s*[·,/]\s*" + _BRAND + r")*\s*\)"), ""),
    (_re.compile(r"(?:Kalshi|KALSHI|칼시|Polymarket|POLYMARKET|폴리마켓)(?=에서)"), LABEL),
    (_re.compile(r"(?<![\w/.-])(?:Kalshi|KALSHI)(?![\w-])|칼시"), TAG_STORED),
    (_re.compile(r"(?<![\w/.-])(?:Polymarket|POLYMARKET)(?![\w-])|폴리마켓"), TAG_LIVE),
]
# 2026-12-28: 배당·내기처럼 읽히는 표현도 공개 화면에서 걸러 '시장이 본 확률'로 맞춘다.
#   (주식 '배당'·'배당락'은 그대로 둔다 — '배당률'만 바꾼다)
_BRAND_RULES += [
    (_re.compile(r"돈을\s*걸고\s*"), ""),          # '참가자들이 돈을 걸고 매긴 확률' → '참가자들이 매긴 확률'
    (_re.compile(r"배당률"), "시장이 본 확률"),
]
_SKIP_KEYS = {"slug", "related_keys", "related_articles", "ref_topic", "category", "format", "url", "href"}


def neutralize_brands(text: str) -> str:
    """공개 화면용 문자열에서 제공처 이름을 지우거나 중립 표기로 바꾼다."""
    if not isinstance(text, str) or not text:
        return text
    for rx, rep in _BRAND_RULES:
        text = rx.sub(rep, text)
    return text


def neutralize_obj(obj, _key: str = ""):
    """dict·list 안의 문자열 값에 neutralize_brands 를 적용한다(slug·key 류는 그대로)."""
    if isinstance(obj, dict):
        return {k: (v if k in _SKIP_KEYS else neutralize_obj(v, k)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [neutralize_obj(v, _key) for v in obj]
    if isinstance(obj, str):
        return neutralize_brands(obj)
    return obj
