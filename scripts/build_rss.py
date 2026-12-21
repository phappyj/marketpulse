#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
예측판(YECHEUKPAN) — RSS 2.0 피드(/rss.xml) 생성 스크립트
=====================================================================

`data/articles.json` 을 읽어 다음을 만든다.

  rss.xml   RSS 2.0 피드 — /articles/{slug}.html 전체(발행 최신순)

- 네이버 서치어드바이저·다음·RSS 리더가 읽을 수 있는 표준 RSS 2.0 만 쓴다.
- 표준 라이브러리만 사용한다(GitHub Actions 추가 설치 없음).
- 빌드 스크립트(build_articles.py)가 아티클을 다시 만들 때 함께 호출되어,
  아티클을 추가하면 피드도 자동으로 갱신된다.
- sitemap.xml / robots.txt 는 건드리지 않는다.

사용법:  python3 scripts/build_rss.py [--dry-run] [-o 다른경로]
"""

from __future__ import annotations

import argparse
import html
import json
import pathlib
import re
import sys
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import articles_lib  # noqa: E402
import build_weekly  # noqa: E402  (주간 리포트 제목 규칙)

SITE = "https://yecheukpan.kr"
FEED_URL = f"{SITE}/rss.xml"
ARTICLES_URL = f"{SITE}/articles/"
SITE_NAME = "예측판 YECHEUKPAN"
CHANNEL_DESC = (
    "해외 공개 예측 데이터가 매긴 확률로 읽는 경제·코인·AI 뉴스. "
    "시장이 지금 몇 %로 보고 있는지 숫자와 근거로 정리한 확률 리포트."
)
KST = timezone(timedelta(hours=9))

E = html.escape


def _pub_dt(a: dict) -> datetime:
    """아티클의 발행 시각(없으면 갱신일). 날짜만 있으면 그날 09:00 KST 로 둔다."""
    raw = str(a.get("published") or a.get("updated") or "").strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?", raw)
    if m:
        y, mo, d, hh, mm = m.groups()
        try:
            return datetime(int(y), int(mo), int(d),
                            int(hh) if hh else 9, int(mm) if mm else 0, tzinfo=KST)
        except ValueError:
            pass
    return datetime.now(KST).replace(minute=0, second=0, microsecond=0)


def _rfc822(dt: datetime) -> str:
    """RFC 822 형식(+0900) — RSS pubDate 표준 형식."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(KST).strftime("%a, %d %b %Y %H:%M:%S +0900")


def _desc(a: dict) -> str:
    text = str(a.get("description") or a.get("dek") or a.get("lead") or "").strip()
    text = " ".join(text.split())
    if len(text) > 500:
        text = text[:497].rstrip() + "…"
    return text


def build(feed_path: pathlib.Path | None = None) -> str:
    items = articles_lib.articles()
    now = datetime.now(KST)
    latest = max((_pub_dt(a) for a in items), default=now)

    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
        "  <channel>",
        f"    <title>{E(SITE_NAME)} — 확률 리포트</title>",
        f"    <link>{E(ARTICLES_URL)}</link>",
        f"    <description>{E(CHANNEL_DESC)}</description>",
        "    <language>ko-KR</language>",
        f"    <copyright>{E('© ' + str(now.year) + ' ' + SITE_NAME)}</copyright>",
        f"    <lastBuildDate>{_rfc822(now)}</lastBuildDate>",
        f"    <pubDate>{_rfc822(latest)}</pubDate>",
        "    <ttl>120</ttl>",
        "    <generator>build_rss.py</generator>",
        f'    <atom:link href="{E(FEED_URL)}" rel="self" type="application/rss+xml"/>',
    ]

    # 주간 리포트 — 최신 주차부터 RSS 상단에 넣는다.
    try:
        hp = ROOT / "data" / "weekly_history.json"
        if hp.exists():
            hist = json.loads(hp.read_text(encoding="utf-8"))
            for w in sorted(hist.get("weeks", []), key=lambda x: x.get("week", ""), reverse=True)[:8]:
                url = f"{SITE}/weekly/{w['week']}.html"
                s_ = w.get("summary", {})
                out += [
                    "    <item>",
                    f"      <title>{E(build_weekly.week_headline(w))}</title>",
                    f"      <link>{E(url)}</link>",
                    f'      <guid isPermaLink="true">{E(url)}</guid>',
                    f"      <pubDate>{_rfc822(_pub_dt({'published': (w.get('generated_at') or '')[:10]}))}</pubDate>",
                    f"      <description>{E('예측판 방문자 투표와 해외 공개 예측 데이터를 같은 질문으로 비교했습니다. 질문 ' + str(s_.get('questions', 0)) + '개 · 판정 ' + str(s_.get('judged', 0)) + '개 · 표본 부족 ' + str(s_.get('insufficient', 0)) + '개.')}</description>",
                    "      <category>주간 리포트</category>",
                    "    </item>",
                ]
    except Exception as e:  # noqa: BLE001
        print(f"  ! 주간 리포트 RSS 병합 실패: {e}", file=sys.stderr)

    for a in items:
        slug = a["slug"]
        url = f"{SITE}/articles/{slug}.html"
        title = str(a.get("title") or a.get("seo_title") or slug).strip()
        cat = articles_lib.CAT_LABEL.get(str(a.get("category") or ""), "")
        out += [
            "    <item>",
            f"      <title>{E(title)}</title>",
            f"      <link>{E(url)}</link>",
            f'      <guid isPermaLink="true">{E(url)}</guid>',
            f"      <pubDate>{_rfc822(_pub_dt(a))}</pubDate>",
            f"      <description>{E(_desc(a))}</description>",
        ]
        if cat:
            out.append(f"      <category>{E(cat)}</category>")
        for kw in (a.get("keywords") or [])[:6]:
            kw = str(kw).strip()
            if kw:
                out.append(f"      <category>{E(kw)}</category>")
        out.append("    </item>")

    out += ["  </channel>", "</rss>", ""]
    xml = "\n".join(out)

    if feed_path is not None:
        feed_path.write_text(xml, encoding="utf-8")
        print(f"  · RSS 피드 {feed_path.relative_to(ROOT)} — 아이템 {len(items)}건")
    return xml


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 결과만 확인")
    ap.add_argument("-o", "--output", default=str(ROOT / "rss.xml"), help="출력 경로")
    args = ap.parse_args()

    path = pathlib.Path(args.output)
    xml = build(None if args.dry_run else path)
    if args.dry_run:
        print(xml[:1200])
        print("(dry-run: 파일을 쓰지 않았습니다)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
