#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
예측판(YECHEUKPAN) — 영문 카드 1개: Korea Premium Tracker  (/en/korea-premium.html)
=====================================================================================

영문 방문자용 차별화 페이지 1개. 번역 페이지가 아니라, 매 갱신(2시간)마다 실제 데이터로
계산한다.

1) 김치 프리미엄 — 업비트 원화 가격 ÷ (해외 달러 가격 × 달러/원 환율) − 1  (BTC·ETH)
2) 프리미엄 추이 — 이 스크립트가 쌓는 data/korea_premium.json 의 기록(최대 약 33일)
3) 해외 예측 확률을 원화로 — data/markets.json 의 BTC·ETH 가격 질문을, 지금 환율과
   프리미엄을 적용한 '업비트 기준 원화 가격'으로 바꿔 보여 준다. (예측판에만 있는 계산)

데이터 출처(모두 공개·무키 API)
- 업비트 공개 시세:          https://api.upbit.com/v1/ticker?markets=KRW-BTC,KRW-ETH
- 해외 달러 가격(앞에서부터): Coinbase Exchange → Kraken → Bitstamp
- 달러/원 환율(앞에서부터):   Frankfurter(유럽중앙은행 기준율, 영업일 1회) → open.er-api.com

원칙
- 실패해도 사이트 갱신을 막지 않는다. 가져오지 못하면 마지막 정상값으로 페이지를 만들고
  '마지막 갱신 시각'을 크게 보여 준다(6시간 넘으면 오래된 값이라고 표시).
- 값이 상식 범위를 벗어나면(프리미엄 ±30% 밖, 해외 가격끼리 3% 넘게 차이) 버린다.
- 색인 정책: INDEXABLE = False 동안 noindex,follow · sitemap 제외 · 광고 스크립트 없음.
  (애드센스 재심사 '가치가 별로 없는 콘텐츠' 거절 대응 중 — 근거는 PR 설명)
- 예측시장 이름(플랫폼명)은 쓰지 않는다(아티클과 같은 규칙). 투자·베팅 권유 문구 없음.

사용법
    python3 scripts/korea_premium.py            # 가져오기 + 기록 + 페이지 생성
    python3 scripts/korea_premium.py --offline  # 가져오지 않고 저장된 값으로 페이지만 생성
    python3 scripts/korea_premium.py --probe    # 가져오기만 해서 결과를 출력(저장 안 함)
"""

from __future__ import annotations

import argparse
import html
import json
import math
import pathlib
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "korea_premium.json"
MARKETS = ROOT / "data" / "markets.json"
OUT_DIR = ROOT / "en"
OUT = OUT_DIR / "korea-premium.html"
ISSUES = ROOT / "issues"

SITE = "https://yecheukpan.kr"
URL_PATH = "/en/korea-premium.html"
GA_ID = "G-D0QGKN71ZE"

# 색인 스위치 — 애드센스 승인 뒤, 기록이 2주 이상 쌓이면 True 로 바꾸고 sitemap 에 넣는다.
INDEXABLE = False

KST = timezone(timedelta(hours=9))
UA = "yecheukpan-korea-premium/1.0 (+https://yecheukpan.kr/en/korea-premium.html)"
TIMEOUT = 12
MAX_POINTS = 400            # 2시간 간격이면 약 33일
MIN_GAP_MIN = 30            # 수동 실행이 겹쳐도 30분 안의 기록은 하나로 본다
STALE_HOURS = 6
PREMIUM_LIMIT = 30.0        # % — 이 밖이면 잘못 가져온 값으로 본다
GLOBAL_SPREAD_LIMIT = 3.0   # % — 해외 가격 두 곳이 이만큼 넘게 다르면 버린다

E = html.escape
ASSETS = ("BTC", "ETH")
NAMES = {"BTC": "Bitcoin", "ETH": "Ethereum"}


# ---------------------------------------------------------------------------
# 가져오기
# ---------------------------------------------------------------------------
def get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def _pos(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v > 0 and math.isfinite(v) else None


def fetch_upbit(log: list) -> dict:
    out = {}
    try:
        rows = get_json("https://api.upbit.com/v1/ticker?markets=KRW-BTC,KRW-ETH")
        for r in rows:
            sym = str(r.get("market", "")).replace("KRW-", "")
            v = _pos(r.get("trade_price"))
            if sym in ASSETS and v:
                out[sym] = v
    except Exception as e:  # noqa: BLE001
        log.append(f"upbit: {e.__class__.__name__}: {e}")
    return out


def _coinbase(sym: str):
    return _pos(get_json(f"https://api.exchange.coinbase.com/products/{sym}-USD/ticker").get("price"))


def _kraken(sym: str):
    pair = {"BTC": "XBTUSD", "ETH": "ETHUSD"}[sym]
    res = get_json(f"https://api.kraken.com/0/public/Ticker?pair={pair}").get("result") or {}
    for v in res.values():
        return _pos((v.get("c") or [None])[0])
    return None


def _bitstamp(sym: str):
    return _pos(get_json(f"https://www.bitstamp.net/api/v2/ticker/{sym.lower()}usd/").get("last"))


GLOBAL_SOURCES = (("Coinbase Exchange", _coinbase), ("Kraken", _kraken), ("Bitstamp", _bitstamp))


def fetch_global(log: list) -> tuple[dict, dict]:
    """자산별 달러 가격. 앞의 두 곳이 되면 둘의 평균을 쓰고, 차이가 크면 버린다."""
    prices, used = {}, {}
    for sym in ASSETS:
        got = []
        for name, fn in GLOBAL_SOURCES:
            if len(got) >= 2:
                break
            try:
                v = fn(sym)
                if v:
                    got.append((name, v))
            except Exception as e:  # noqa: BLE001
                log.append(f"{name} {sym}: {e.__class__.__name__}: {e}")
        if not got:
            continue
        if len(got) == 2:
            a, b = got[0][1], got[1][1]
            if abs(a - b) / min(a, b) * 100 > GLOBAL_SPREAD_LIMIT:
                log.append(f"{sym}: global sources disagree ({a:.2f} vs {b:.2f}) — using first only")
                got = got[:1]
        prices[sym] = sum(v for _, v in got) / len(got)
        used[sym] = [n for n, _ in got]
    return prices, used


def fetch_fx(log: list) -> tuple[float | None, str, str]:
    """(USD/KRW, 기준일 또는 시각, 출처)"""
    try:
        d = get_json("https://api.frankfurter.dev/v1/latest?from=USD&to=KRW")
        v = _pos((d.get("rates") or {}).get("KRW"))
        if v:
            return v, str(d.get("date") or ""), "European Central Bank reference rate (via Frankfurter)"
    except Exception as e:  # noqa: BLE001
        log.append(f"frankfurter: {e.__class__.__name__}: {e}")
    try:
        d = get_json("https://open.er-api.com/v6/latest/USD")
        v = _pos((d.get("rates") or {}).get("KRW"))
        if v and d.get("result") == "success":
            return v, str(d.get("time_last_update_utc") or ""), "ExchangeRate-API open rates"
    except Exception as e:  # noqa: BLE001
        log.append(f"er-api: {e.__class__.__name__}: {e}")
    return None, "", ""


def premium_pct(krw: float, usd: float, fx: float) -> float:
    return (krw / (usd * fx) - 1.0) * 100.0


def fetch_snapshot(now: datetime) -> tuple[dict | None, list]:
    log: list = []
    upbit = fetch_upbit(log)
    glob, used = fetch_global(log)
    fx, fx_date, fx_src = fetch_fx(log)
    if not fx:
        log.append("no FX rate")
        return None, log
    assets = {}
    for sym in ASSETS:
        if sym in upbit and sym in glob:
            p = premium_pct(upbit[sym], glob[sym], fx)
            if abs(p) > PREMIUM_LIMIT:
                log.append(f"{sym}: premium {p:.2f}% out of range — dropped")
                continue
            assets[sym] = {"krw": round(upbit[sym], 2), "usd": round(glob[sym], 4),
                           "premium": round(p, 3), "global_sources": used.get(sym, [])}
    if "BTC" not in assets:
        log.append("BTC premium unavailable")
        return None, log
    snap = {"t": now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "fx": round(fx, 4), "fx_date": fx_date, "fx_source": fx_src, "assets": assets}
    return snap, log


# ---------------------------------------------------------------------------
# 기록
# ---------------------------------------------------------------------------
def load_store() -> dict:
    try:
        d = json.loads(DATA.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("history", [])
            return d
    except (OSError, ValueError):
        pass
    return {"schema": 1, "latest": None, "history": []}


def parse_t(s: str) -> datetime:
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def add_point(store: dict, snap: dict) -> dict:
    hist = [h for h in store.get("history", []) if isinstance(h, dict) and h.get("t")]
    point = {"t": snap["t"], **{s.lower(): snap["assets"][s]["premium"] for s in snap["assets"]}}
    if hist:
        try:
            gap = (parse_t(snap["t"]) - parse_t(hist[-1]["t"])).total_seconds() / 60
        except ValueError:
            gap = MIN_GAP_MIN
        if gap < MIN_GAP_MIN:
            hist[-1] = point
        else:
            hist.append(point)
    else:
        hist.append(point)
    store["history"] = hist[-MAX_POINTS:]
    store["latest"] = snap
    store["schema"] = 1
    return store


def window_stats(hist: list, key: str, now: datetime, days: int) -> dict | None:
    cut = now - timedelta(days=days)
    vals = []
    for h in hist:
        try:
            if parse_t(h["t"]) >= cut and isinstance(h.get(key), (int, float)):
                vals.append(float(h[key]))
        except (KeyError, ValueError):
            continue
    if not vals:
        return None
    return {"n": len(vals), "min": min(vals), "max": max(vals), "avg": sum(vals) / len(vals)}


# ---------------------------------------------------------------------------
# 예측 확률 → 원화 가격
# ---------------------------------------------------------------------------
NUM = re.compile(r"\$?\s*(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*([kK])?")


def _nums(text: str) -> list[float]:
    out = []
    for m in NUM.finditer(text or ""):
        v = float(m.group(1).replace(",", ""))
        if m.group(2):
            v *= 1000
        out.append(v)
    return out


def classify(it: dict) -> dict | None:
    """BTC·ETH 가격 질문만 골라 (자산, 종류, 기준가) 로 바꾼다. 가격 질문이 아니면 None."""
    q = str(it.get("question") or "")
    opt = str(it.get("option") or "")
    ql = q.lower()
    if re.search(r"\b(bitcoin|btc)\b", ql):
        sym = "BTC"
    elif re.search(r"\b(ethereum|eth)\b", ql):
        sym = "ETH"
    else:
        return None
    if "$" not in q + opt and "price" not in ql and not re.search(r"[↑↓]", opt):
        return None  # 가격 질문이 아니다(예: 사토시 지갑 이동)
    floor = 1000 if sym == "BTC" else 100
    if re.search(r"\bto\b", opt) and len([v for v in _nums(opt) if v >= floor]) >= 2:
        lo, hi = [v for v in _nums(opt) if v >= floor][:2]
        return {"asset": sym, "kind": "range", "lo": lo, "hi": math.ceil(hi)}
    vals = [v for v in _nums(q + " " + opt) if v >= floor]
    if not vals:
        return None
    level = vals[0]
    if re.search(r"\b(below|under|dip|drop|fall)\b", ql) or "↓" in opt:
        kind = "below"
    elif re.search(r"\b(reach|above|hit|over|exceed)\b", ql) or "↑" in opt:
        kind = "above"
    else:
        return None
    return {"asset": sym, "kind": kind, "level": level}


def market_rows(markets: dict, now: datetime) -> list[dict]:
    rows = []
    for it in markets.get("items", []):
        if it.get("category") != "crypto":
            continue
        c = classify(it)
        if not c:
            continue
        try:
            if it.get("end_iso") and parse_t(it["end_iso"]) <= now:
                continue  # 이미 마감된 질문
        except ValueError:
            pass
        if str(it.get("end_date") or "9999") < now.astimezone(KST).date().isoformat():
            continue  # 질문의 날짜가 지났다(판정만 남음)
        yes = it.get("yes")
        if not isinstance(yes, (int, float)):
            continue
        page = str(it.get("page") or "")
        href = f"/issues/{page}.html" if page and (ISSUES / f"{page}.html").exists() else ""
        rows.append({**c, "question": str(it.get("question") or ""), "yes": float(yes),
                     "change_1w": it.get("change_1w"), "end": str(it.get("end_date") or ""), "href": href})
    rows.sort(key=lambda r: (r["asset"], r["end"], r.get("level", r.get("lo", 0))))
    return rows


# ---------------------------------------------------------------------------
# 출력 도우미
# ---------------------------------------------------------------------------
def krw(v: float) -> str:
    return "₩" + f"{v:,.0f}"


def usd(v: float) -> str:
    return "$" + (f"{v:,.0f}" if v >= 1000 else f"{v:,.2f}")


def pct(v: float, signed: bool = True) -> str:
    return (f"{v:+.2f}%" if signed else f"{v:.2f}%").replace("+-", "-")


def word(v: float) -> str:
    if v > 0.05:
        return "above"
    if v < -0.05:
        return "below"
    return "level with"


def fmt_kst(iso: str) -> str:
    try:
        return parse_t(iso).astimezone(KST).strftime("%b %d, %Y %H:%M KST")
    except ValueError:
        return iso


def sparkline(hist: list, key: str, now: datetime, days: int = 7) -> str:
    cut = now - timedelta(days=days)
    pts = []
    for h in hist:
        try:
            t = parse_t(h["t"])
        except (KeyError, ValueError):
            continue
        if t >= cut and isinstance(h.get(key), (int, float)):
            pts.append((t, float(h[key])))
    if len(pts) < 3:
        return ""
    W, H, P = 640, 120, 8
    t0, t1 = cut.timestamp(), now.timestamp()
    vs = [v for _, v in pts]
    lo, hi = min(vs + [0.0]), max(vs + [0.0])
    if hi - lo < 0.5:
        hi, lo = hi + 0.25, lo - 0.25

    def xy(t, v):
        x = P + (t.timestamp() - t0) / (t1 - t0) * (W - 2 * P)
        y = P + (hi - v) / (hi - lo) * (H - 2 * P)
        return f"{x:.1f},{y:.1f}"

    line = " ".join(xy(t, v) for t, v in pts)
    zy = P + (hi - 0) / (hi - lo) * (H - 2 * P)
    return (f'<svg class="kp-spark" viewBox="0 0 {W} {H}" role="img" '
            f'aria-label="{E(key.upper())} premium over the last {days} days, from {pct(min(vs))} to {pct(max(vs))}">'
            f'<line x1="{P}" x2="{W - P}" y1="{zy:.1f}" y2="{zy:.1f}" class="kp-zero"/>'
            f'<text x="{W - P}" y="{zy - 4:.1f}" text-anchor="end" class="kp-zl">0% (no premium)</text>'
            f'<polyline points="{line}" class="kp-line"/></svg>')


# ---------------------------------------------------------------------------
# 페이지
# ---------------------------------------------------------------------------
CSS = """
:root{--ink:#191F28;--muted:#5B6573;--line:#E5E8EB;--bg:#F3F5F8;--card:#fff;--accent:#3182F6}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Noto Sans KR",sans-serif}
a{color:var(--accent)}.kp{max-width:860px;margin:0 auto;padding:18px 16px 40px}
.kp-top{display:flex;justify-content:space-between;align-items:center;gap:12px;font-size:13px}
.kp-top a.brand{font-weight:800;color:var(--ink);text-decoration:none}
h1{font-size:26px;line-height:1.3;margin:18px 0 6px;letter-spacing:-.01em}
h2{font-size:18px;margin:28px 0 8px}.lede{color:var(--muted);margin:0 0 14px}
.kp-card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin:12px 0}
.kp-big{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
.kp-big div{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px}
.kp-big b{display:block;font-size:28px;letter-spacing:-.02em}.kp-big span{font-size:13px;color:var(--muted)}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:12px;color:var(--muted);font-weight:700}td.n{text-align:right;white-space:nowrap}
.kp-wrap{overflow-x:auto}.kp-spark{width:100%;height:auto;display:block}
.kp-line{fill:none;stroke:var(--accent);stroke-width:2}.kp-zero{stroke:#B0B8C1;stroke-dasharray:4 4}
.kp-zl{font-size:11px;fill:#6B7684}.kp-note{font-size:13px;color:var(--muted)}
.kp-stale{background:#FFF7E6;border:1px solid #F5D9A8;border-radius:10px;padding:10px 12px;font-size:14px}
@media (max-width:640px){.kp-t thead{display:none}.kp-t tr{display:block;border-bottom:1px solid var(--line);padding:8px 0}
.kp-t td{display:flex;justify-content:space-between;gap:12px;border:0;padding:3px 0;text-align:right}
.kp-t td::before{content:attr(data-l);color:var(--muted);font-size:12.5px;text-align:left}
.kp-t td:first-child{display:block;text-align:left;font-weight:700}.kp-t td:first-child::before{content:none}}
footer{margin-top:30px;font-size:12.5px;color:var(--muted);border-top:1px solid var(--line);padding-top:14px}
"""


def render(store: dict, markets: dict, now: datetime) -> str:
    snap = store.get("latest") or {}
    hist = store.get("history") or []
    assets = snap.get("assets") or {}
    fx = snap.get("fx")
    when = snap.get("t") or ""
    robots = "index,follow,max-image-preview:large" if INDEXABLE else "noindex,follow"
    title = "Kimchi Premium Today: Bitcoin on Upbit vs. Global Price, and Market Odds in Won"
    desc = ("Live Korea premium for Bitcoin and Ether on Upbit versus the global dollar price, its 7- and "
            "30-day range, and public prediction-market price questions converted into Upbit won prices. "
            "Updated every 2 hours.")

    stale = ""
    if when:
        age_h = (now - parse_t(when)).total_seconds() / 3600
        if age_h > STALE_HOURS:
            stale = (f'<p class="kp-stale">The last successful price check was {E(fmt_kst(when))} '
                     f'({age_h:.0f} hours ago). Numbers below may be out of date.</p>')
    else:
        stale = '<p class="kp-stale">Price data has not been collected yet. This page fills in after the next update.</p>'

    # 1) 큰 숫자
    big = []
    for sym in ASSETS:
        a = assets.get(sym)
        if not a:
            continue
        big.append(
            f'<div><span>{NAMES[sym]} premium on Upbit</span><b>{E(pct(a["premium"]))}</b>'
            f'<span>Upbit {E(krw(a["krw"]))} vs. global {E(usd(a["usd"]))} × {E(f"{fx:,.2f}")} won per dollar '
            f'= {E(krw(a["usd"] * fx))}. Upbit is {word(a["premium"])} the global price.</span></div>')
    big_html = f'<div class="kp-big">{"".join(big)}</div>' if big else ""

    # 2) 추이
    trend = []
    try:
        span_days = (now - parse_t(hist[0]["t"])).total_seconds() / 86400 if hist else 0
    except (KeyError, ValueError):
        span_days = 0
    show30 = span_days > 8
    for sym in ASSETS:
        key = sym.lower()
        s7 = window_stats(hist, key, now, 7)
        s30 = window_stats(hist, key, now, 30)
        if not s7:
            continue
        cells = [f'<td data-l="Asset">{NAMES[sym]}</td>']
        for label, st in (("7-day", s7), ("30-day", s30))[: 2 if show30 else 1]:
            if st:
                cells.append(f'<td class="n" data-l="{label} average">{pct(st["avg"])}</td>'
                             f'<td class="n" data-l="{label} low to high">{pct(st["min"])} to {pct(st["max"])}</td>')
            else:
                cells.append(f'<td class="n" data-l="{label} average">—</td><td class="n" data-l="{label} low to high">—</td>')
        trend.append("<tr>" + "".join(cells) + "</tr>")
    n_hist = len(hist)
    first = fmt_kst(hist[0]["t"]) if hist else ""
    trend_html = ""
    if trend:
        trend_html = (
            '<div class="kp-card"><table class="kp-t"><thead><tr><th>Asset</th><th class="n">7-day average</th>'
            '<th class="n">7-day low to high</th>'
            + ('<th class="n">30-day average</th><th class="n">30-day low to high</th>' if show30 else '')
            + f'</tr></thead><tbody>{"".join(trend)}</tbody></table>'
            f'{sparkline(hist, "btc", now)}'
            f'<p class="kp-note">Based on {n_hist} readings taken every 2 hours since {E(first)}. '
            'The line shows the Bitcoin premium; the dashed line is 0% (no premium).</p></div>')

    # 3) 확률 → 원화
    rows = market_rows(markets, now) if fx else []
    mrows = []
    for r in rows:
        a = assets.get(r["asset"])
        if not a:
            continue
        factor = fx * (1 + a["premium"] / 100)
        if r["kind"] == "range":
            level_usd = f'{usd(r["lo"])} to {usd(r["hi"])}'
            level_krw = f'{krw(r["lo"] * factor)} to {krw(r["hi"] * factor)}'
            ref = (r["lo"] + r["hi"]) / 2
        else:
            level_usd = ("at or above " if r["kind"] == "above" else "at or below ") + usd(r["level"])
            level_krw = krw(r["level"] * factor)
            ref = r["level"]
        dist = (ref / a["usd"] - 1) * 100
        q = E(r["question"])
        if r["href"]:
            q = f'<a href="{E(r["href"])}" lang="en">{q}</a> <span class="kp-note">(Korean page)</span>'
        mrows.append(
            f'<tr><td data-l="Question">{q}</td><td class="n" data-l="Market-implied probability (yes)">{r["yes"]:.1f}%</td>'
            f'<td class="n" data-l="Price level (USD)">{E(level_usd)}</td>'
            f'<td class="n" data-l="Same level on Upbit">{E(level_krw)}</td>'
            f'<td class="n" data-l="Distance">{pct(dist)} from now</td></tr>')
    m_upd = fmt_kst(str(markets.get("updated_at") or "")) if markets.get("updated_at") else ""
    if mrows:
        markets_html = (
            '<div class="kp-card"><table class="kp-t"><thead><tr><th>Market question</th><th class="n">Market-implied probability (yes)</th>'
            '<th class="n">Price level (global, USD)</th><th class="n">Same level on Upbit (KRW)</th>'
            f'<th class="n">Distance</th></tr></thead><tbody>{"".join(mrows)}</tbody></table>'
            f'<p class="kp-note">Odds as of {E(m_upd)}. "Same level on Upbit" applies today\'s exchange rate and today\'s '
            'premium for that coin, so it shows roughly where an Upbit chart would sit if the global price touched that level '
            'and the premium stayed where it is. "Distance" compares the level (or the middle of a range) with the current '
            'global price.</p></div>')
    else:
        markets_html = ('<p class="kp-note">There is no open Bitcoin or Ether price question in the data right now. '
                        'This table returns when one opens.</p>')

    fx_line = ""
    if fx:
        fx_line = (f'{E(f"{fx:,.2f}")} won per US dollar, {E(snap.get("fx_source") or "")}'
                   + (f', dated {E(snap.get("fx_date"))}' if snap.get("fx_date") else ""))
    srcs = sorted({n for a in assets.values() for n in a.get("global_sources", [])})

    ld = {
        "@context": "https://schema.org", "@type": "Dataset", "name": "Korea premium (Upbit vs. global) for Bitcoin and Ether",
        "description": desc, "url": SITE + URL_PATH, "inLanguage": "en", "isAccessibleForFree": True,
        "dateModified": when or now.isoformat(timespec="seconds"),
        "creator": {"@type": "Organization", "name": "YECHEUKPAN", "url": SITE},
        "variableMeasured": ["BTC premium (%)", "ETH premium (%)"],
    }

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{E(title)}</title>
<meta name="description" content="{E(desc)}">
<link rel="canonical" href="{SITE}{URL_PATH}">
<meta name="robots" content="{robots}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="YECHEUKPAN">
<meta property="og:locale" content="en_US">
<meta property="og:title" content="{E(title)}">
<meta property="og:description" content="{E(desc)}">
<meta property="og:url" content="{SITE}{URL_PATH}">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<style>{CSS}</style>
<script type="application/ld+json">
{json.dumps(ld, ensure_ascii=False, indent=1)}
</script>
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
<main class="kp">
<div class="kp-top"><a class="brand" href="/">YECHEUKPAN</a><span>Main site is in Korean · <a href="/" lang="ko">한국어 홈</a></span></div>

<h1>Kimchi premium today: Bitcoin on Upbit vs. the global price</h1>
<p class="lede">Last checked {E(fmt_kst(when)) if when else "—"}. Updated every 2 hours from public price feeds.</p>
{stale}
{big_html}

<h2>How the premium has moved</h2>
{trend_html or '<p class="kp-note">The range table appears once a few readings have been collected.</p>'}

<h2>Market-implied probabilities, converted into Upbit won prices</h2>
<p>Public prediction markets ask questions such as "Will Bitcoin reach a given dollar price by a date?" Those levels are set in
US dollars on global exchanges. Korean traders watch Upbit in won, and the premium moves every one of those levels. The table converts each
open price question into the won price you would see on Upbit at today's exchange rate and premium.</p>
{markets_html}

<h2>What the Korea premium is</h2>
<p>The "kimchi premium" is the gap between what a coin costs on a Korean won exchange and what it costs on global dollar
exchanges, after converting dollars into won. Korean exchanges such as Upbit trade against the won, and moving money in and out of
Korea for trading is slow and restricted, so the gap is not closed instantly. A positive number means coins cost more in Korea;
a negative number means a discount.</p>

<h2>Method and sources</h2>
<div class="kp-card kp-note">
<p><b>Formula:</b> premium = Upbit KRW price ÷ (global USD price × KRW per USD) − 1.</p>
<p><b>Upbit:</b> last trade price from Upbit's public ticker (KRW-BTC, KRW-ETH).</p>
<p><b>Global price:</b> {E(", ".join(srcs) or "Coinbase Exchange or Kraken")} spot price in US dollars; when two sources respond, their average is used.</p>
<p><b>Exchange rate:</b> {fx_line or "—"}. Reference rates are published once per business day, so on weekends and holidays the
premium uses the last published rate and can drift by a few tenths of a percent.</p>
<p><b>Market-implied probability:</b> public prediction-market data collected by YECHEUKPAN every 2 hours. These are probabilities market participants
priced; YECHEUKPAN does not calculate or guarantee them.</p>
<p>Readings outside ±{PREMIUM_LIMIT:.0f}% or where global sources disagree by more than {GLOBAL_SPREAD_LIMIT:.0f}% are discarded.</p>
</div>

<footer>
<p>This page is for information only. It is not investment advice and does not invite anyone to bet, trade or use any service.
YECHEUKPAN has no betting, trading or deposit features.</p>
<p><a href="/about.html">About</a> · <a href="/privacy.html">Privacy (Korean)</a> · <a href="/disclaimer.html">Disclaimer (Korean)</a> ·
<a href="/contact.html">Contact</a></p>
<p>© 2026 YECHEUKPAN</p>
</footer>
</main>
</body>
</html>
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="가져오지 않고 저장된 값으로 페이지만 만든다")
    ap.add_argument("--probe", action="store_true", help="가져오기만 하고 결과를 출력한다(저장 안 함)")
    args = ap.parse_args()
    now = datetime.now(timezone.utc)

    store = load_store()
    if not args.offline:
        snap, log = fetch_snapshot(now)
        for line in log:
            print(f"  ! korea-premium: {line}", file=sys.stderr)
        if args.probe:
            print(json.dumps({"snapshot": snap, "log": log}, ensure_ascii=False, indent=1))
            return 0 if snap else 1
        if snap:
            store = add_point(store, snap)
            DATA.write_text(json.dumps(store, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            a = snap["assets"]
            print("  · Korea premium: " + ", ".join(f"{s} {a[s]['premium']:+.2f}%" for s in a)
                  + f" (FX {snap['fx']:.2f}, 기록 {len(store['history'])}개)")
        else:
            print("  ! Korea premium: 이번 회차 값을 가져오지 못해 마지막 값으로 페이지를 만듭니다.", file=sys.stderr)

    try:
        markets = json.loads(MARKETS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        markets = {}
    OUT_DIR.mkdir(exist_ok=True)
    OUT.write_text(render(store, markets, now), encoding="utf-8")
    print(f"  → {OUT.relative_to(ROOT)} ({'index' if INDEXABLE else 'noindex'})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
