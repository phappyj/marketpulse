#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
예측판(YECHEUKPAN) — 이슈·리포트 주제별 '참고 자산' 매핑 (코인 · 국내주 · 미국주)
================================================================================

이슈 상세 페이지(/issues/…)와 확률 리포트(/articles/…) 하단에
"이 이슈와 같이 움직이는 참고 자산 (투자 권유 아님)" 표를 붙이기 위한 데이터·렌더러.

원칙
- 투자 권유가 아니다. 매수·매도·추천·수혜주·상승 예상 같은 표현을 쓰지 않는다.
- 같은 뉴스에 반응하는 '섹터와 대표 티커'만 객관적으로 나열한다.
  (방향은 밝히지 않는다 — 같은 재료에 반대로 움직이는 자산도 있다.)
- markets.json 은 2시간마다 통째로 새로 만들어지므로, 개별 HTML 을 고치지 않고
  이 파일의 규칙으로 다시 계산한다. 새 이슈·새 아티클도 자동으로 같은 표를 얻는다.

매칭 방식
1) 제목·질문·키워드·요약에서 주제 키워드 점수를 매겨 가장 잘 맞는 주제 하나를 고른다.
2) 아무 주제도 걸리지 않으면 카테고리 기본값(economy→rates, crypto→crypto, ai→ai-chip,
   global→geopolitics)을 쓴다.
3) 아티클은 data/articles.json 의 `ref_topic` 으로 주제를 직접 지정할 수 있고,
   `ref_assets` 로 항목을 직접 넣을 수도 있다(둘 다 선택).

사용법(확인용):  python3 scripts/asset_refs.py
"""

from __future__ import annotations

import html
import re

LABEL = "이 이슈와 같이 움직이는 참고 자산 (투자 권유 아님)"

E = html.escape

# ---------------------------------------------------------------------------
# 주제 사전 — 앞쪽 주제가 동점일 때 우선한다.
#   coins / kr / us : (티커, 이름, 한 줄 설명)
# ---------------------------------------------------------------------------
TOPICS: dict[str, dict] = {
    # 미국·한국 금리, 물가, 고용, 환율 --------------------------------------
    "rates": {
        "primary": ["fomc", "기준금리", "금리", "cpi", "물가", "고용", "일본은행", "엔캐리"],
        "kw": ["fomc", "fed", "연준", "기준금리", "금리", "cpi", "물가", "소비자물가", "근원",
               "실업률", "고용", "비농업", "payroll", "인상", "동결", "국채", "한국은행",
               "금통위", "환율", "달러", "엔캐리", "일본은행", "boj"],
        "why": ("금리·물가·고용 지표는 달러 유동성과 할인율을 통해 코인과 주식에 같은 재료로 "
                "번지기 쉽습니다. 지표 하나로 은행주와 성장주가 서로 반대로 움직이기도 합니다."),
        "coins": [("BTC", "비트코인", "위험자산 대표"),
                  ("ETH", "이더리움", "위험자산·유동성 민감")],
        "kr": [("105560", "KB금융", "은행·금리 민감"),
               ("055550", "신한지주", "은행·금리 민감"),
               ("069500", "KODEX 200", "코스피 대표 ETF")],
        "us": [("TLT", "미국 20년 국채 ETF", "장기금리 방향"),
               ("SPY", "S&P500 ETF", "미국 대표지수"),
               ("JPM", "JP모건", "은행·금리 민감")],
    },
    # 국제유가·호르무즈·중동 공급 ------------------------------------------
    "oil": {
        "primary": ["유가", "호르무즈"],
        "kw": ["유가", "국제유가", "브렌트", "wti", "원유", "호르무즈", "정유", "감산",
               "opec", "유조선", "에너지"],
        "why": ("유가는 물가와 운송·항공 비용, 정유 마진을 동시에 건드립니다. "
                "공급 차질 뉴스는 원유·정유주와 비용이 늘어나는 소비 업종을 반대로 움직입니다."),
        "coins": [("BTC", "비트코인", "위험자산 대표"),
                  ("ETH", "이더리움", "위험자산 대표")],
        "kr": [("010950", "S-Oil", "정유·정제마진"),
               ("096770", "SK이노베이션", "정유·에너지"),
               ("003490", "대한항공", "항공유 비용")],
        "us": [("XOM", "엑슨모빌", "원유 메이저"),
               ("XLE", "에너지 섹터 ETF", "에너지 업종"),
               ("DAL", "델타항공", "항공유 비용")],
    },
    # 비트코인·이더리움·알트코인 -------------------------------------------
    "crypto": {
        "primary": ["비트코인", "이더리움", "사토시"],
        "kw": ["비트코인", "bitcoin", "이더리움", "ethereum", "eth", "btc", "사토시",
               "알트코인", "가상자산", "코인", "솔라나", "리플", "etf 순유출", "반감기"],
        "why": ("가상자산은 24시간 거래되는 위험자산으로, 미국 유동성·규제 뉴스에 가장 먼저 "
                "반응합니다. 국내외 거래소·수탁 인프라 기업도 같은 재료에 함께 흔들립니다."),
        "coins": [("BTC", "비트코인", "시장 대표"),
                  ("ETH", "이더리움", "2대 자산·디파이"),
                  ("SOL", "솔라나", "고변동 알트코인")],
        "kr": [("041190", "우리기술투자", "가상자산 관련주"),
               ("094480", "갤럭시아머니트리", "가상자산 관련주")],
        "us": [("COIN", "코인베이스", "가상자산 거래소"),
               ("MSTR", "스트래티지", "비트코인 보유 기업"),
               ("IBIT", "비트코인 현물 ETF", "기관 수급")],
    },
    # AI 반도체·HBM·데이터센터 ---------------------------------------------
    "ai-chip": {
        "primary": ["엔비디아", "반도체", "hbm", "d램"],
        "kw": ["엔비디아", "nvidia", "반도체", "hbm", "d램", "dram", "파운드리", "데이터센터",
               "gpu", "ai 칩", "ai 반도체", "sk하이닉스", "삼성전자", "마이크론", "tsmc"],
        "why": ("AI 투자 사이클은 칩 수요·메모리 가격·전력 인프라로 이어집니다. "
                "같은 발표가 칩 설계사와 메모리 공급사에 다르게 작용하기도 합니다."),
        "coins": [("TAO", "비트텐서", "탈중앙 AI 네트워크"),
                  ("RENDER", "렌더", "GPU·AI 인프라"),
                  ("FET", "페치AI", "AI 에이전트 토큰")],
        "kr": [("005930", "삼성전자", "메모리·파운드리"),
               ("000660", "SK하이닉스", "HBM·D램"),
               ("018260", "삼성에스디에스", "AI·클라우드")],
        "us": [("NVDA", "엔비디아", "AI 가속기"),
               ("AMD", "AMD", "AI 가속기·CPU"),
               ("MU", "마이크론", "HBM·메모리")],
    },
    # AI 모델·빅테크 기업가치 ----------------------------------------------
    "ai-lab": {
        "primary": ["앤트로픽", "오픈ai", "ai 모델", "코딩 모델"],
        "kw": ["앤트로픽", "anthropic", "오픈ai", "openai", "제미니", "gemini", "llm",
               "ai 모델", "코딩 모델", "기업가치", "파산", "클로드", "챗gpt"],
        "why": ("모델 경쟁 뉴스는 학습·추론 비용과 클라우드 수요로 이어져, "
                "모델을 만드는 회사와 그 인프라를 대는 빅테크의 주가에 함께 반영됩니다."),
        "coins": [("TAO", "비트텐서", "탈중앙 AI 네트워크"),
                  ("FET", "페치AI", "AI 에이전트 토큰")],
        "kr": [("035420", "NAVER", "자체 LLM·클라우드"),
               ("018260", "삼성에스디에스", "AI·클라우드")],
        "us": [("GOOGL", "알파벳", "제미니·클라우드"),
               ("MSFT", "마이크로소프트", "애저·모델 투자"),
               ("META", "메타", "오픈 모델·AI 인프라")],
    },
    # 세계 시총·빅테크 ------------------------------------------------------
    "bigtech": {
        "primary": ["시총", "애플"],
        "kw": ["시총", "시가총액", "애플", "apple", "마이크로소프트", "빅테크", "아마존",
               "메타", "알파벳", "테슬라"],
        "why": ("세계 시총 1위 경쟁은 지수 비중과 외국인 수급으로 이어집니다. "
                "국내 부품·메모리 공급망도 같은 공급망 뉴스에 함께 반응합니다."),
        "coins": [("BTC", "비트코인", "대형 기술주와 동행"),
                  ("ETH", "이더리움", "위험자산 대표")],
        "kr": [("005930", "삼성전자", "부품·메모리 공급망"),
               ("011070", "LG이노텍", "부품 공급망"),
               ("000660", "SK하이닉스", "메모리 공급망")],
        "us": [("AAPL", "애플", "시총 상위"),
               ("MSFT", "마이크로소프트", "시총 상위"),
               ("NVDA", "엔비디아", "시총 상위")],
    },
    # 코스피·국내 증시 ------------------------------------------------------
    "korea-market": {
        "primary": ["코스피", "코스닥", "증시", "외국인"],
        "kw": ["코스피", "kospi", "코스닥", "국내 증시", "한국 증시", "외국인", "순매수",
               "수출", "삼성전자", "주주환원", "밸류업"],
        "why": ("코스피는 원/달러 환율과 외국인 수급에 민감합니다. "
                "지수·대형주·수출주가 같은 재료에 폭을 달리해 반응합니다."),
        "coins": [("BTC", "비트코인", "위험자산 선호"),
                  ("ETH", "이더리움", "위험자산 선호")],
        "kr": [("069500", "KODEX 200", "코스피 대표 ETF"),
               ("005930", "삼성전자", "시총 1위·수출"),
               ("000660", "SK하이닉스", "수출·반도체")],
        "us": [("EWY", "한국 ETF", "외국인 한국 비중"),
               ("SPY", "S&P500 ETF", "글로벌 위험선호"),
               ("QQQ", "나스닥100 ETF", "기술주 위험선호")],
    },
    # 관세·무역·미중 --------------------------------------------------------
    "trade": {
        "primary": ["관세", "무역", "미중"],
        "kw": ["관세", "무역", "미중", "수출통제", "통상", "tariff", "환율전쟁", "공급망"],
        "why": ("관세는 수출 물량과 원가에 직접 붙습니다. "
                "완성품 수출 기업과 부품·소재 기업, 미국 소매·산업재가 서로 다른 방향으로 갈립니다."),
        "coins": [("BTC", "비트코인", "위험자산 대표"),
                  ("ETH", "이더리움", "위험자산 대표")],
        "kr": [("005380", "현대차", "완성차 수출"),
               ("000270", "기아", "완성차 수출"),
               ("066570", "LG전자", "가전·부품 수출")],
        "us": [("SPY", "S&P500 ETF", "미국 대표지수"),
               ("CAT", "캐터필러", "산업재·원가"),
               ("AAPL", "애플", "공급망·소매")],
    },
    # 지정학 — 중동·우크라이나·핵 합의 -------------------------------------
    "geopolitics": {
        "primary": ["이스라엘", "이란", "우크라이나", "휴전", "침공"],
        "kw": ["이스라엘", "이란", "호르무즈", "휴전", "러시아", "우크라이나", "침공",
               "핵 합의", "중동", "전쟁", "분쟁", "나토"],
        "why": ("지정학 뉴스는 유가·방산·안전자산을 한꺼번에 흔듭니다. "
                "같은 뉴스에 방산주와 정유주가 오르고 위험자산이 밀리는 식으로 방향이 갈립니다."),
        "coins": [("BTC", "비트코인", "위험자산·회피 심리"),
                  ("ETH", "이더리움", "위험자산 대표")],
        "kr": [("012450", "한화에어로스페이스", "방산"),
               ("079550", "LIG넥스원", "방산·유도무기"),
               ("010950", "S-Oil", "정유·유가")],
        "us": [("LMT", "록히드마틴", "방산"),
               ("RTX", "RTX", "방산·미사일"),
               ("XLE", "에너지 섹터 ETF", "유가·에너지")],
    },
    # 미국 정치·셧다운·재정 ------------------------------------------------
    "us-politics": {
        "primary": ["셧다운"],
        "kw": ["셧다운", "shutdown", "의회", "정부 예산", "부채한도", "연방정부", "재정"],
        "why": ("미국 정부 기능 정지·예산 협상은 지표 발표 일정과 국채 금리에 영향을 줍니다. "
                "달러·국채·지수·코인이 같은 뉴스에 함께 반응합니다."),
        "coins": [("BTC", "비트코인", "위험자산 대표"),
                  ("ETH", "이더리움", "위험자산 대표")],
        "kr": [("069500", "KODEX 200", "코스피 대표 ETF"),
               ("005930", "삼성전자", "시총 1위"),
               ("105560", "KB금융", "금리·환율 민감")],
        "us": [("SPY", "S&P500 ETF", "미국 대표지수"),
               ("TLT", "미국 20년 국채 ETF", "장기금리"),
               ("UUP", "달러 인덱스 ETF", "달러 방향")],
    },
    # 유럽 정치 ------------------------------------------------------------
    "europe": {
        "primary": ["프랑스", "르펜", "대선"],
        "kw": ["프랑스", "르펜", "대선", "유럽", "독일", "유로", "eu ", "브렉시트"],
        "why": ("유럽 정치 이벤트는 유로·유럽 지수와 우리 수출주의 유럽 판매 전망으로 이어집니다."),
        "coins": [("BTC", "비트코인", "위험자산 대표"),
                  ("ETH", "이더리움", "위험자산 대표")],
        "kr": [("005380", "현대차", "유럽 판매 비중"),
               ("000270", "기아", "유럽 판매 비중"),
               ("069500", "KODEX 200", "코스피 대표 ETF")],
        "us": [("EWQ", "프랑스 ETF", "프랑스 지수"),
               ("EZU", "유로존 ETF", "유로존 지수"),
               ("SPY", "S&P500 ETF", "미국 대표지수")],
    },
    # 우주·발사체 ----------------------------------------------------------
    "space": {
        "primary": ["스페이스x", "우주", "발사"],
        "kw": ["스페이스x", "spacex", "발사", "우주", "위성", "로켓", "누리호"],
        "why": ("발사·위성 뉴스는 발사체·위성체 부품 기업과 통신 인프라에 함께 반영됩니다."),
        "coins": [],
        "kr": [("012450", "한화에어로스페이스", "발사체·위성"),
               ("099320", "쎄트렉아이", "위성체·지상국"),
               ("047810", "한국항공우주", "항공우주")],
        "us": [("RKLB", "로켓랩", "발사체"),
               ("ARKX", "우주테마 ETF", "우주 산업"),
               ("BA", "보잉", "항공우주")],
    },
}

# 카테고리 기본값 — 위 주제가 하나도 걸리지 않을 때
CATEGORY_DEFAULT = {"economy": "rates", "crypto": "crypto", "ai": "ai-chip", "global": "geopolitics"}

# 주제 판단 순서 — 구체적인 주제를 앞에 둔다. 점수가 같으면 앞쪽이 이긴다.
ORDER = ["crypto", "ai-chip", "ai-lab", "bigtech", "space", "us-politics",
         "korea-market", "trade", "oil", "geopolitics", "europe", "rates"]

CAT_HEAD = [("coins", "코인"), ("kr", "국내주"), ("us", "미국주")]

# 표 아래 공통 문구 — 애드센스·유사투자자문 정책 준수
NOTE = ("티커는 같은 뉴스에 반응하는 대표 자산을 참고용으로만 나열한 것입니다. "
        "매수·매도·보유를 권유하는 내용이 아니며, 방향(오를지 내릴지)도 뜻하지 않습니다. "
        "같은 재료에 서로 반대로 움직이는 자산도 있어 종목 선택과 판단은 투자자 본인의 몫입니다.")


def _hit(kw: str, t: str) -> bool:
    """짧은 영문 약어(btc·eth·cpi)는 단어 경계로만 센다 — 'whether' 안의 eth 같은 오탐 방지."""
    if kw.isascii() and len(kw) <= 4:
        return re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", t) is not None
    return kw in t


def pick_topic(text: str, category: str = "", explicit: str = "", title: str = "") -> str:
    """글의 텍스트·카테고리로 주제 하나를 고른다.

    1) 제목의 핵심어(primary)가 걸리면 그 주제 — 제목이 그 글의 주제다.
    2) 없으면 제목·본문 키워드 점수 — 제목에 있으면 두 배.
    3) 둘 다 없으면 카테고리 기본값.
    """
    if explicit and explicit in TOPICS:
        return explicit
    t = (text or "").lower()
    tt = (title or "").lower().strip()

    # 1) 제목 핵심어 — 가장 많이 걸린 주제(동점이면 ORDER 앞쪽)
    best, best_n = "", 0
    for tid in ORDER:
        n = sum(1 for kw in TOPICS[tid].get("primary") or [] if _hit(kw, tt))
        if n > best_n:
            best, best_n = tid, n
    if best:
        return best

    # 2) 키워드 점수
    best, best_score = "", 0
    for tid in ORDER:
        spec = TOPICS[tid]
        score = 0
        for kw in spec["kw"]:
            w = 1 if len(kw) < 3 else 2
            if _hit(kw, t):
                score += w
            if tt and _hit(kw, tt):       # 제목에 있으면 두 배
                score += 2 * w
        for kw in spec.get("primary") or []:
            if _hit(kw, t):
                score += 3
        if score > best_score:
            best, best_score = tid, score
    if best:
        return best
    return CATEGORY_DEFAULT.get(category or "", "rates")


def assets_for(topic: str) -> dict:
    spec = TOPICS.get(topic) or TOPICS[CATEGORY_DEFAULT.get("economy")]
    return {"topic": topic, "why": spec["why"],
            "coins": spec["coins"], "kr": spec["kr"], "us": spec["us"]}


def _cell(items: list) -> str:
    """한 칸 — 이름을 앞세우고 티커는 뒤에 작게. (한국어 화면에서 읽기 쉬운 순서)"""
    if not items:
        return '<p class="ref-none">직접 연관된 코인 없음</p>'
    rows = "".join(
        f'<li><b>{E(name)}</b><span class="ref-tk">{E(ticker)}</span>'
        + (f'<small>{E(desc)}</small>' if desc else "")
        + "</li>"
        for ticker, name, desc in items
    )
    return f'<ul class="ref-list">{rows}</ul>'


def render(text: str, category: str = "", explicit: str = "",
           override: dict | None = None, title: str = "") -> str:
    """참고 자산 표 HTML. override 가 있으면 그 항목을 그대로 쓴다.

    override = {"topic": "...", "why": "...", "coins": [...], "kr": [...], "us": [...]}
    """
    topic = pick_topic(text, category, (override or {}).get("topic") or explicit, title)
    spec = assets_for(topic)
    if override:
        spec = {**spec, **{k: v for k, v in override.items() if v}}
    heads = "".join(f"<th>{E(label)}</th>" for _, label in CAT_HEAD)
    cells = "".join(f'<td data-l="{E(label)}">{_cell(spec.get(k) or [])}</td>'
                    for k, label in CAT_HEAD)
    return f"""
      <section class="ip-sec" id="ref-assets">
        <h2>이 이슈와 같이 움직이는 참고 자산 <span class="ref-badge">투자 권유 아님</span></h2>
        <p class="ref-why">{E(spec.get("why") or "")}</p>
        <div class="ref-wrap">
          <table class="ref-assets">
            <caption>{E(LABEL)}</caption>
            <thead><tr>{heads}</tr></thead>
            <tbody><tr>{cells}</tr></tbody>
          </table>
        </div>
        <p class="ref-note">{E(NOTE)}</p>
      </section>
"""


def _demo() -> int:
    """매핑 확인용 — 지금 저장된 이슈·아티클이 어느 주제로 붙는지 출력한다."""
    import json
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[1]
    mk = json.loads((root / "data" / "markets.json").read_text(encoding="utf-8"))
    print("== 이슈 ==")
    for it in mk.get("items") or []:
        text = " ".join(str(it.get(k) or "") for k in ("title", "question", "event_title"))
        tid = pick_topic(text, it.get("category", ""), "", it.get("title") or "")
        a = assets_for(tid)
        print(f"  [{it.get('category'):7}] {tid:13} | {it.get('title')}")
        print(f"      코인 {[x[0] for x in a['coins']]} / 국내 {[x[0] for x in a['kr']]} / 미국 {[x[0] for x in a['us']]}")
    try:
        arts = json.loads((root / "data" / "articles.json").read_text(encoding="utf-8"))["articles"]
    except (OSError, ValueError):
        return 0
    print("== 아티클 ==")
    idx = {it["key"]: it for it in mk.get("items") or [] if it.get("key")}
    for a in arts:
        keys = " ".join(str(idx[k].get("title") or "") for k in a.get("related_keys") or [] if k in idx)
        text = " ".join([a.get("title", ""), " ".join(a.get("keywords") or []), a.get("dek", ""), keys])
        tid = pick_topic(text, a.get("category", ""), a.get("ref_topic") or "", a.get("title") or "")
        spec = assets_for(tid)
        print(f"  [{a.get('category'):7}] {tid:13} | {a['title'][:52]}")
        print(f"      코인 {[x[0] for x in spec['coins']]} / 국내 {[x[0] for x in spec['kr']]} / 미국 {[x[0] for x in spec['us']]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_demo())
