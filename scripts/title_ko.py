#!/usr/bin/env python3
"""영문 예측시장 질문 → 한국어 카드 제목 (예측판).

fetch_markets.py 의 자동 선별 항목(큐레이션 규칙이 없는 마켓)과
Kalshi 자동 항목은 질문 원문이 영어다. 이 모듈은 그 원문을 카드에 바로
쓸 수 있는 한국어 제목으로 바꾼다.

규칙
- 자주 나오는 문형은 문장 템플릿으로 통째로 옮긴다(가격·금리·선거·휴전 등).
- 고유명사·국가·직함은 GLOSSARY 사전으로 옮긴다.
- 그래도 영문 단어가 남으면 제목을 만들지 않고 None 을 돌려준다.
  (호출부는 그 마켓을 카드에서 빼고 다음 후보를 고른다 — 사이트 원칙:
   '해설 없는 숫자는 싣지 않습니다'.)
- 약어(AI·FOMC·IPO·RSA-2048·H100 등)는 한국어 문장 안에서 관용적으로
  쓰이므로 그대로 둔다.
"""

import re

MONTH_KO = {
    "january": "1", "february": "2", "march": "3", "april": "4", "may": "5", "june": "6",
    "july": "7", "august": "8", "september": "9", "october": "10", "november": "11", "december": "12",
}
MONTH_NAMES = "|".join(m.capitalize() for m in MONTH_KO)

# 한국어 문장에 그대로 두어도 되는 영문 토큰(약어·모델명·지수).
ALLOWED_LATIN = {
    "AI", "AGI", "API", "BTC", "CEO", "CFO", "CPI", "CPU", "CTO", "DeFi", "ETF",
    "EU", "FAA", "FDA", "FDV", "FOMC", "G7", "G20", "GDP", "GPU", "HBM", "IPO",
    "KOSPI", "LLM", "M&A", "NASA", "NASDAQ", "NATO", "NFT", "OPEC", "PCE", "PMI",
    "PPI", "RSA", "SEC", "SNB", "SOL", "TPU", "UK", "US", "USA",
    "bp", "bps",  # 기준금리 단위(25bp) — 한국어 기사에서도 그대로 쓴다.
}
# 문장부호·따옴표는 단어 경계 판정에서 뺀다.
_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9&.\-]*")

# 고유명사·국가·기관 — 긴 표기를 먼저 둔다(짧은 표기가 먼저 먹으면 'Le Pen' 이 깨진다).
GLOSSARY = [
    ("Swiss National Bank", "스위스 중앙은행"),
    ("Bank of Brazil", "브라질 중앙은행"),
    ("Bank of England", "영국 중앙은행"),
    ("Bank of Japan", "일본 중앙은행"),
    ("European Central Bank", "유럽중앙은행"),
    ("Federal Reserve", "연준"),
    ("Strait of Hormuz", "호르무즈 해협"),
    ("all-time high", "사상 최고치"),
    ("all time high", "사상 최고치"),
    ("Crude Oil", "국제유가"),
    ("Gold", "금"),
    ("Nasdaq", "나스닥"),
    ("S&P 500", "S&P500"),
    ("S&P500", "S&P500"),
    ("WTI", "WTI"),
    ("Bitcoin", "비트코인"),
    ("Ethereum", "이더리움"),
    ("Solana", "솔라나"),
    ("XRP", "리플"),
    ("Dogecoin", "도지코인"),
    ("Satoshi", "사토시"),
    ("Ornn", "오른"),
    ("Putin", "푸틴"),
    ("Jensen Huang", "젠슨 황"),
    ("Jerome Powell", "제롬 파월"),
    ("Kimberly Powell", "킴벌리 파월"),
    ("Colette Kress", "콜레트 크레스"),
    ("Christine Lagarde", "라가르드"),
    ("Marine Le Pen", "르펜"),
    ("Emmanuel Macron", "마크롱"),
    ("Jean-Luc Mélenchon", "멜랑숑"),
    ("Édouard Philippe", "에두아르 필리프"),
    ("François Ruffin", "프랑수아 뤼팽"),
    ("Gabriel Attal", "가브리엘 아탈"),
    ("David Lisnard", "다비드 리스나르"),
    ("Benjamin Netanyahu", "네타냐후"),
    ("Gadi Eizenkot", "가디 아이젠코트"),
    ("Naftali Bennett", "나프탈리 베넷"),
    ("Avigdor Lieberman", "아비그도르 리베르만"),
    ("Amir Ohana", "아미르 오하나"),
    ("Pete Hegseth", "피트 헤그세스"),
    ("Vladimir Putin", "푸틴"),
    ("Volodymyr Zelenskyy", "젤렌스키"),
    ("Volodymyr Zelensky", "젤렌스키"),
    ("Elon Musk", "일론 머스크"),
    ("Sam Altman", "샘 올트먼"),
    ("Donald Trump", "트럼프"),
    ("Javier Milei", "밀레이"),
    ("Steve Ballmer", "스티브 발머"),
    ("Xi Jinping", "시진핑"),
    ("Jensen Huang", "젠슨 황"),
    ("NVIDIA", "엔비디아"),
    ("Nvidia", "엔비디아"),
    ("Microsoft", "마이크로소프트"),
    ("Alphabet", "알파벳"),
    ("Google", "구글"),
    ("Gemini", "제미나이"),
    ("Apple", "애플"),
    ("Amazon", "아마존"),
    ("Meta", "메타"),
    ("Tesla", "테슬라"),
    ("OpenAI", "오픈AI"),
    ("Anthropic", "앤트로픽"),
    ("SpaceX", "스페이스X"),
    ("Mistral AI", "미스트랄 AI"),
    ("ByteDance", "바이트댄스"),
    ("Databricks", "데이터브릭스"),
    ("Polymarket", "폴리마켓"),
    ("Kalshi", "칼시"),
    ("United States", "미국"),
    ("U.S.", "미국"),
    ("US", "미국"),
    ("USA", "미국"),
    ("Iran", "이란"),
    ("Israel", "이스라엘"),
    ("Ukraine", "우크라이나"),
    ("Russia", "러시아"),
    ("China", "중국"),
    ("Taiwan", "대만"),
    ("Japan", "일본"),
    ("France", "프랑스"),
    ("French", "프랑스"),
    ("Germany", "독일"),
    ("German", "독일"),
    ("Serbian", "세르비아"),
    ("Israeli", "이스라엘"),
    ("Iranian", "이란"),
    ("Russian", "러시아"),
    ("Ukrainian", "우크라이나"),
    ("Chinese", "중국"),
    ("Taiwanese", "대만"),
    ("Japanese", "일본"),
    ("American", "미국"),
    ("Brazilian", "브라질"),
    ("Swiss", "스위스"),
    ("Venezuelan", "베네수엘라"),
    ("Argentine", "아르헨티나"),
    ("Serbia", "세르비아"),
    ("Brazil", "브라질"),
    ("Venezuela", "베네수엘라"),
    ("Argentina", "아르헨티나"),
    ("India", "인도"),
    ("Korea", "한국"),
    ("Turkey", "튀르키예"),
    ("Canada", "캐나다"),
    ("Mexico", "멕시코"),
    ("Netherlands", "네덜란드"),
    ("Switzerland", "스위스"),
    ("Fed", "연준"),
    ("FOMC", "FOMC"),
    ("Secretary of Defense", "국방장관"),
    ("Secretary of State", "국무장관"),
    ("Treasury Secretary", "재무장관"),
    ("Prime Minister", "총리"),
    ("President", "대통령"),
    ("parliament", "의회"),
]

# 남은 문장에서 자주 쓰이는 동사·명사구 — 문형 템플릿이 놓친 자투리를 정리한다.
PHRASES = [
    (r"\bannounced resignation or removal(?: again)?\b", "퇴진·해임"),
    (r"\bannounce(?:s|d)? resignation or removal(?: again)?\b", "퇴진·해임"),
    (r"\bresignation or removal\b", "퇴진·해임"),
    (r"\bannounce(?:s|d)? bankruptcy\b", "파산 신청"),
    (r"\bdeclare bankruptcy\b", "파산 신청"),
    (r"\bbe acquired\b", "인수"),
    (r"\bgo public\b", "기업공개(IPO)"),
    (r"\bInterest rates?\b", "금리"),
    (r"\bpolicy rate\b", "정책금리"),
    (r"\bcore CPI\b", "근원 CPI"),
    (r"\brate cuts?\b", "금리 인하"),
    (r"\brate hikes?\b", "금리 인상"),
    (r"\bdip below\b", "아래로"),
    (r"\bdip to\b", "아래로"),
    (r"\bceasefire\b", "휴전"),
    (r"\bEffective Ceasefire\b", "실효 휴전"),
    (r"\binvade\b", "침공"),
    (r"\bhead of state\b", "국가원수"),
    (r"\brichest person\b", "세계 부호"),
    (r"\bmarket cap\b", "시가총액"),
    (r"\bmarket close\b", "종가"),
    (r"\brental price\b", "임대 시세"),
    (r"\bchallenge number\b", "챌린지 수"),
    (r"\bfactored\b", "소인수분해"),
    (r"\bmove any Bitcoin\b", "비트코인 지갑 이동"),
]


def _clean(text: str) -> str:
    text = re.sub(r"[“”]", '"', str(text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text


def kdate(text: str) -> str:
    """영문 날짜 표기를 한국어로. 'December 31, 2026' → '2026년 12월 31일', 'November 30-December 6' → '11월 30일~12월 6일'."""
    out = text

    def rep_span(m: re.Match) -> str:
        m1, d1, m2, d2 = (m.group(x) for x in ("mon1", "day1", "mon2", "day2"))
        y = m.group("year")
        left = f"{MONTH_KO[m1.lower()]}월 {int(d1)}일"
        right = f"{MONTH_KO[m2.lower()]}월 {int(d2)}일"
        out_span = f"{left}~{right}"
        return f"{y}년 {out_span}" if y else out_span

    # 'November 30-December 6, 2026' / 'November 30 - December 6'
    out = re.sub(
        rf"\b(?P<mon1>{MONTH_NAMES})\s+(?P<day1>\d{{1,2}})\s*[-–]\s*"
        rf"(?P<mon2>{MONTH_NAMES})\s+(?P<day2>\d{{1,2}})(?:,\s*(?P<year>\d{{4}}))?",
        rep_span, out, flags=re.I)

    def rep(m: re.Match) -> str:
        mon = m.group("mon").lower()
        day = int(m.group("day"))
        year = m.group("year")
        if mon not in MONTH_KO:
            return m.group(0)
        return f"{year}년 {MONTH_KO[mon]}월 {day}일" if year else f"{MONTH_KO[mon]}월 {day}일"

    # 'December 2026' → '2026년 12월'
    out = re.sub(
        rf"\b(?P<mon>{MONTH_NAMES})\s+(?P<year>\d{{4}})\b",
        lambda m: f"{m.group('year')}년 {MONTH_KO.get(m.group('mon').lower(), '?')}월",
        out, flags=re.I)
    # 'December 31' / 'December 31, 2026'
    out = re.sub(
        rf"\b(?P<mon>{MONTH_NAMES})\s+(?P<day>\d{{1,2}})(?!\d)(?:,\s*(?P<year>\d{{4}}))?",
        rep, out, flags=re.I)
    # 한국어 날짜 앞에 남은 전치사
    out = re.sub(r"\s+(?:by|before|on|in|through|at)\s+(?=\d{4}년|\d{1,2}월)", " ", out, flags=re.I)
    # 홀로 남은 월 이름
    out = re.sub(
        rf"\b({MONTH_NAMES})\b",
        lambda m: f"{MONTH_KO[m.group(1).lower()]}월", out, flags=re.I)
    return out


def konglish(text: str) -> str:
    """고유명사·국가명 사전 적용 (긴 표기 우선, 단어 경계 기준)."""
    out = str(text or "")
    for en, ko in GLOSSARY:
        out = re.sub(rf"(?<![\w]){re.escape(en)}(?![\w])", ko, out, flags=re.I)
    for pattern, ko in PHRASES:
        out = re.sub(pattern, ko, out, flags=re.I)
    return out


def strip_will(text: str) -> str:
    """제목 앞의 'Will '을 덜어 문장을 짧게."""
    return re.sub(r"^\s*will\s+", "", text, flags=re.I)


def has_raw_english(text: str) -> bool:
    """한국어 제목에 그대로 남아 있으면 안 되는 영문 단어가 있는지."""
    # '%p'(퍼센트포인트)의 p, '0.25%p' 같은 표기는 한국어 기사 표기라 검사에서 뺀다.
    scan = str(text or "").replace("%p", "")
    for tok in _TOKEN_RE.findall(scan):
        core = tok.strip(".-")
        if not core or len(core) < 2:                   # 한 글자(X·A)는 표기 기호로 본다
            continue
        if core in ALLOWED_LATIN:
            continue
        if core.isupper():                              # FOMC·CPI·FDV
            continue
        if re.fullmatch(r"[A-Z]{1,3}\d{1,4}", core):    # H100·B200·Q4
            continue
        if re.fullmatch(r"[A-Z]+-\d+", core):           # RSA-2048
            continue
        return True
    return False


# ---------------------------------------------------------------------------
# 문형 템플릿 — 자주 나오는 질문을 통째로 한국어 문장으로 옮긴다.
# ---------------------------------------------------------------------------
_BPS = r"(?P<bps>\d+\+?) bps?"
_MON_YEAR = rf"(?P<mon>{MONTH_NAMES})\s+(?P<year>\d{{4}})"


def _bps_txt(raw: str) -> str:
    """'25' → '25bp', '50+' → '50bp 이상'."""
    return f"{raw[:-1]}bp 이상" if raw.endswith("+") else f"{raw}bp"


def _mon_year(m: re.Match) -> str:
    mon = MONTH_KO.get(m.group("mon").lower(), "")
    return f"{m.group('year')}년 {mon}월"


def _subject(text: str) -> str:
    """주어·목적어 구를 한국어로. 관사 the 는 떨어내고 '대통령 of 러시아' 같은 어순을 바로잡는다."""
    s = re.sub(r"^the\s+", "", _clean(text), flags=re.I)
    s = re.sub(r"'s\b", "", s)          # Japan's → Japan
    s = re.sub(r"’s\b", "", s)
    s = kdate(konglish(s)).strip(" ,.")
    s = re.sub(r"(대통령|총리|장관|재무장관|국무장관|국방장관|수상|의회|국가원수) of (.+)$", r"\2 \1", s)
    s = re.sub(r"\bof\b", "의", s)
    return _clean(s).strip(" ,.")


def _template_titles(base: str) -> list[str]:
    """문형에 맞는 한국어 제목 후보들(먼저 맞는 것을 쓴다)."""
    out: list[str] = []
    b = _clean(base)

    def add(s: str) -> None:
        out.append(_clean(s))

    # ---- 금리·연준 --------------------------------------------------------
    m = re.match(rf"^(?:the )?fed (increase|raise|decrease|cut|lower) interest rates by {_BPS} "
                 rf"after the {_MON_YEAR} meeting$", b, re.I)
    if m:
        verb = "인상" if m.group(1).lower() in ("increase", "raise") else "인하"
        add(f"{_mon_year(m)} FOMC, 기준금리 {_bps_txt(m.group('bps'))} {verb}?")

    m = re.match(rf"^(?:will )?there (?:be|is) no change in (?:the )?fed interest rates after the {_MON_YEAR} meeting$", b, re.I)
    if m:
        add(f"{_mon_year(m)} FOMC, 금리 동결?")

    m = re.match(r"^(?P<n>\d+) or more fed rate (cuts|hikes) happen in (?P<year>\d{4})$", b, re.I)
    if m:
        what = "인하" if m.group(2).lower() == "cuts" else "인상"
        add(f"{m.group('year')}년 연준 금리 {what} {m.group('n')}회 이상?")

    m = re.match(r"^another fed rate (cut|hike) in (?P<year>\d{4})$", b, re.I)
    if m:
        what = "인하" if m.group(1).lower() == "cut" else "인상"
        add(f"{m.group('year')}년 연준 추가 금리 {what}?")

    m = re.match(r"^(?:the )?fed'?s? upper bound reach (?P<v>[\d.]+)% or higher before (?P<year>\d{4})$", b, re.I)
    if m:
        add(f"연준 기준금리 상단, {m.group('year')}년 전 {m.group('v')}% 이상?")

    m = re.match(rf"^(?P<bank>.+?) (increase|raise|decrease|cut|lower) (?:the )?(?P<rate>.+?) by {_BPS} "
                 rf"at the (?P<mon>{MONTH_NAMES}) meeting$", b, re.I)
    if m:
        verb = "인상" if m.group(2).lower() in ("increase", "raise") else "인하"
        add(f"{_subject(m.group('bank'))} {MONTH_KO[m.group('mon').lower()]}월 회의, "
            f"{_subject(m.group('rate'))} {_bps_txt(m.group('bps'))} {verb}?")

    m = re.match(r"^(?:will )?(?P<c>.+?) gdp growth in (?P<q>Q\d \d{4}) be at least (?P<v>[\d.]+)%$", b, re.I)
    if m:
        add(f"{_subject(m.group('c'))} {m.group('q')} GDP 성장률 {m.group('v')}% 이상?")

    m = re.match(rf"^(?:will )?(?P<c>.+?) core cpi (?:increase|rise) by between (?P<a>[\d.]+) and (?P<b>[\d.]+)% "
                 rf"in (?P<year>\d{{4}})$", b, re.I)
    if m:
        add(f"{_subject(m.group('c'))} 근원 CPI 상승률, {m.group('year')}년 {m.group('a')}~{m.group('b')}%?")

    m = re.match(rf"^(?:will )?the (?P<y>\d{{1,2}})-year treasury yield dip (?:below|to) (?P<v>[\d.]+)% "
                 rf"before (?P<year>\d{{4}})$", b, re.I)
    if m:
        add(f"미 {m.group('y')}년물 금리, {m.group('year')}년 전 {m.group('v')}% 아래로?")

    # ---- 가격·수준 --------------------------------------------------------
    m = re.match(rf"^(?:will )?the price of (?P<s>.+?) be (above|at least) \$(?P<v>[\d,.]+[KMB]?) "
                 rf"on (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))} 가격, {kdate(m.group('d'))} ${m.group('v')} 이상?")

    m = re.match(rf"^(?:will )?the price of (?P<s>.+?) be below \$(?P<v>[\d,.]+[KMB]?) on (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))} 가격, {kdate(m.group('d'))} ${m.group('v')} 아래로?")

    m = re.match(rf"^(?:will )?the price of (?P<s>.+?) be between \$(?P<a>[\d,.]+[KMB]?) and \$(?P<b>[\d,.]+[KMB]?) "
                 rf"on (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))} 가격, {kdate(m.group('d'))} ${m.group('a')}~${m.group('b')} 구간?")

    m = re.match(rf"^(?:will )?the average (?P<s>.+?) rental price in (?P<mon>{MONTH_NAMES}) "
                 rf"(?P<year>\d{{4}})? ?be (above|at least) \$(?P<v>[\d,.]+[KMB]?)$", b, re.I)
    if m:
        when = _mon_year(m) if m.group("year") else f"{MONTH_KO[m.group('mon').lower()]}월"
        # 'Ornn'은 임대 시세 지수를 내는 회사 이름이다. 제목에서는 빼고 GPU 이름만 남긴다.
        gpu = re.sub(r"^ornn\s+", "", m.group("s").strip(), flags=re.I)
        add(f"{_subject(gpu)} GPU 평균 임대 시세, {when} ${m.group('v')} 이상?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) dip to \$(?P<v>[\d,.]+[KMB]?) "
                 rf"(?:(?:by|in|on) )?(?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))}, {kdate(m.group('d'))}까지 ${m.group('v')} 아래로?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) reach \$(?P<v>[\d,.]+[KMB]?) (?:(?:by|in|on) )?(?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))}, {kdate(m.group('d'))}까지 ${m.group('v')} 도달?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) (?:be )?(above|at least) \$(?P<v>[\d,.]+[KMB]?) on (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))}, {kdate(m.group('d'))} ${m.group('v')} 이상?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) (?:be )?between \$(?P<a>[\d,.]+[KMB]?) and \$(?P<b>[\d,.]+[KMB]?) "
                 rf"(?:on|at) (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))}, {kdate(m.group('d'))} ${m.group('a')}~${m.group('b')} 구간?")

    # 달러 표시가 없는 지수·금리 레벨 (예: Nasdaq 25,000)
    m = re.match(rf"^(?:will )?(?P<s>.+?) (?:be|close) (?:above|at least) (?P<v>[\d,.]+) on (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))}, {kdate(m.group('d'))} {m.group('v')} 이상?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) (?:be|close) between (?P<a>[\d,.]+) and (?P<b>[\d,.]+) on (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))}, {kdate(m.group('d'))} {m.group('a')}~{m.group('b')} 구간?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) reach a new all-time high (?:by|in|before) (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))}, {kdate(m.group('d'))}까지 사상 최고치?")

    m = re.match(rf"^(?:will )?(?P<s>.+?)(?:'s)? fdv (?:be )?(?:above|at least) \$(?P<v>[\d,.]+[KMB]?) "
                 rf"one day after launch$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))} FDV, 출시 하루 뒤 ${m.group('v')} 이상?")

    m = re.match(rf"^(?:will )?(?P<s>.+?)(?:'s)? market cap be between \$(?P<a>[\d,.]+[KMB]?) and \$(?P<b>[\d,.]+[KMB]?) "
                 rf"at market close on ipo day(?: by (?P<d>.+))?$", b, re.I)
    if m:
        extra = f", {kdate(m.group('d'))}까지" if m.group("d") else ""
        add(f"{_subject(m.group('s'))} 시가총액, 상장일 종가 ${m.group('a')}~${m.group('b')} 구간{extra}?")

    # ---- 기업 이벤트 ------------------------------------------------------
    m = re.match(r"^(?:will )?(?P<s>.+?) (?:announce|announces|announced) resignation or removal"
                 r"(?: again)? by (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))} 퇴진·해임, {kdate(m.group('d'))}까지?")

    m = re.match(r"^(?:will )?(?P<s>.+?) (?:announce|announces|announced) bankruptcy (?:by|in) (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))} 파산 신청, {kdate(m.group('d'))}까지?")

    m = re.match(r"^(?:will )?(?P<s>.+?) ipo before (?P<y>\d{4})$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))} 기업공개(IPO), {m.group('y')}년 전?")

    m = re.match(r"^(?:will )?(?P<s>.+?) be acquired before (?P<y>\d{4})$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))} 인수, {m.group('y')}년 전?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) have the best ai model on (?P<d>.+)$", b, re.I)
    if m:
        add(f"{kdate(m.group('d'))} 기준 최고 AI 모델은 {_subject(m.group('s'))}?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) be the largest company in the world by market cap on (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))}, {kdate(m.group('d'))}까지 세계 시가총액 1위?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) be (?P<n>\d+)(?:st|nd|rd|th) richest person on (?P<d>.+)$", b, re.I)
    if m:
        add(f"{kdate(m.group('d'))} 세계 {m.group('n')}위 부호는 {_subject(m.group('s'))}?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) (?:trade|be listed) on a us exchange by (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))}, {kdate(m.group('d'))}까지 미국 거래소 상장?")

    # ---- 정치·지정학 ------------------------------------------------------
    m = re.match(rf"^(?:will )?next (?P<c>.+?) government formed by (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('c'))} 차기 정부 구성, {kdate(m.group('d'))}까지?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) be the next prime minister of (?P<c>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('c'))} 차기 총리는 {_subject(m.group('s'))}?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) be head of state in (?P<c>.+?) (?:end of|in) (?P<y>\d{{4}})$", b, re.I)
    if m:
        add(f"{m.group('y')}년 말 {_subject(m.group('c'))} 국가원수는 {_subject(m.group('s'))}?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) be the next leader out before (?P<y>\d{{4}})$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))} 퇴진, {m.group('y')}년 전?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) out as (?P<role>.+?) by (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))} {_subject(m.group('role'))} 사퇴, {kdate(m.group('d'))}까지?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) (?:invade|attack) (?P<c>.+?) (?:before|by end of) (?P<y>\d{{4}})$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))}, {m.group('y')}년 전 {_subject(m.group('c'))} 침공?")

    m = re.match(rf"^(?:will )?(?P<a>.+?) x (?P<b>.+?) (?:effective )?(?:ceasefire|truce) "
                 rf"(?:continues? through|by) (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('a'))}-{_subject(m.group('b'))} 휴전, {kdate(m.group('d'))}까지 유지?")

    m = re.match(rf"^(?:will )?(?P<a>.+?) (?:effective )?ceasefire (?:continues? through|by) (?P<d>.+)$", b, re.I)
    if m:
        add(f"{_subject(m.group('a'))} 휴전, {kdate(m.group('d'))}까지 유지?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) win the (?P<rank>most|second-most|third-most) votes in the first round of the "
                 rf"(?P<y>\d{{4}}) (?P<c>.+?) (?:presidential|parliamentary) election$", b, re.I)
    if m:
        place = {"most": "1위", "second-most": "2위", "third-most": "3위"}[m.group("rank").lower()]
        add(f"{m.group('y')} {_subject(m.group('c'))} 대선 1차 투표 {place}는 {_subject(m.group('s'))}?")

    m = re.match(rf"^(?:will )?(?P<s>.+?) win the (?P<y>\d{{4}}) (?P<c>.+?) presidential election$", b, re.I)
    if m:
        add(f"{m.group('y')} {_subject(m.group('c'))} 대선, {_subject(m.group('s'))} 당선?")

    m = re.match(r"^(?:will )?(?P<s>.+?) move any bitcoin in (?P<y>\d{4})$", b, re.I)
    if m:
        add(f"{_subject(m.group('s'))}, {m.group('y')}년에 비트코인 지갑 움직일까?")

    m = re.match(rf"^(?:will )?the (?P<rsa>RSA-?\d+) challenge number be factored by (?P<d>.+)$", b, re.I)
    if m:
        add(f"{m.group('rsa').upper() if not m.group('rsa').endswith('-') else m.group('rsa')} 소인수분해, "
            f"{kdate(m.group('d'))}까지?")

    return out


def auto_title(question: str, option: str = "") -> str | None:
    """영문 질문 → 한국어 제목. 깔끔하게 옮길 수 없으면 None."""
    base = _clean(question).rstrip("?").strip()
    if not base:
        return None
    base = strip_will(base)

    for title in _template_titles(base):
        title = kdate(konglish(title))
        title = _clean(title)
        if not title.endswith("?"):
            title += "?"
        if title and not has_raw_english(title):
            return title

    return None


# ---------------------------------------------------------------------------
# 구 주소 안내 페이지 라벨 정리
# ---------------------------------------------------------------------------
# 2026-12-03 이전 빌드가 만든 카드 제목 중에는 영문이 섞인 것이 있다.
# (예: 'the price of 비트코인, 11월 29일 $58,000 이상?')
# 그런 제목이 라벨로 굳어 남은 안내 페이지를 다시 만들 때 이 함수로 다듬는다.
# 정리하지 못하면 ""를 돌려주고, 호출부는 '이슈 전체 목록'이라는 일반 라벨을 쓴다.
def _dash_span(text: str) -> str:
    """'11월 23일-29' → '11월 23일~29일'."""
    return re.sub(r"(\d{1,2}월\s*\d{1,2}일?)\s*[-–]\s*(\d{1,2})(?!\d)",
                  lambda m: f"{m.group(1)}~{m.group(2)}일", text)


_LEGACY_LABEL_RULES = [
    (r"^the price of (?P<s>.+?) be between \$(?P<a>[\d,.]+[KMB]?) and \$(?P<b>[\d,.]+[KMB]?) on (?P<d>.+)$",
     "{s} 가격, {d} ${a}~${b} 구간?"),
    (r"^the price of (?P<s>.+?)\s*,?\s*(?P<d>\d{1,2}월[^$]*?)\s*\$(?P<v>[\d,.]+[KMB]?) 이상$",
     "{s} 가격, {d} ${v} 이상?"),
    (r"^the average (?:ornn |오른 )?(?P<s>.+?) rental price in (?P<d>.+?) be above \$(?P<v>[\d,.]+[KMB]?)$",
     "{s} GPU 평균 임대 시세, {d} ${v} 이상?"),
    (r"^(?P<s>.+?) dip to \$(?P<v>[\d,.]+[KMB]?)\s+(?P<d>.+)$",
     "{s}, {d} ${v} 아래로?"),
    (r"^(?P<s>.+?) reach \$(?P<v>[\d,.]+[KMB]?)\s+(?P<d>.+)$",
     "{s}, {d} ${v} 도달?"),
    (r"^the (?P<rsa>RSA-?\d+) challenge number be factored\s+(?P<d>.+)$",
     "{rsa} 소인수분해, {d}까지?"),
    (r"^(?P<s>.+?) announced resignation or removal\s+(?P<d>.+)$",
     "{s} 퇴진·해임, {d}까지?"),
    (r"^(?P<s>.+?) announce bankruptcy\s+(?P<d>.+)$",
     "{s} 파산 신청, {d}까지?"),
    (r"^Prime Minister of (?P<c>.+?) be the first to leave office$",
     "{c} 총리, 가장 먼저 퇴임?"),
    (r"^AI lab announces Riemann Hypothesis solution in (?P<y>\d{4})$",
     "AI 연구소, {y}년 리만 가설 해결 발표?"),
]


def repair_label(text: str) -> str:
    """영문이 섞인 옛 카드 제목 → 한국어 라벨. 다듬지 못하면 ""."""
    s = _dash_span(_clean(text)).rstrip("?").strip()
    if not s:
        return ""
    if not has_raw_english(s):
        return _clean(text)
    for pattern, tpl in _LEGACY_LABEL_RULES:
        m = re.match(pattern, s, re.I)
        if not m:
            continue
        vals = {k: _subject(v) for k, v in m.groupdict().items() if v is not None}
        title = kdate(konglish(tpl.format(**vals)))
        title = _clean(title)
        if not title.endswith("?"):
            title += "?"
        if not has_raw_english(title):
            return title
    t = auto_title(s)
    return t or ""
