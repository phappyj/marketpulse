#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
예측판(YECHEUKPAN) — 내부 링크 404 검사기 (빌드 후 검증 스텝)
=====================================================================

저장소에서 만들어지는 모든 정적 HTML(루트 문서·issues/·articles/·weekly/·bbs/·talk/)을
훑어 href/src 가 가리키는 사이트 내부 경로가 실제 파일로 존재하는지 검사한다.

  - 외부 링크(http:, https:, //), mailto:, tel:, javascript:, data: 는 건너뛴다.
  - '/' 로 시작하는 절대 경로는 저장소 루트 기준, 상대 경로는 그 HTML 파일 위치 기준.
  - 쿼리(?...)·프래그먼트(#...)는 떼고 본다. 디렉터리를 가리키면 index.html 을 확인한다.
  - 확장자가 없는 경로는 그대로 두고 .html 도 함께 확인한다.

사용법:
  python3 scripts/check_internal_links.py            # 전체 검사, 깨진 링크 있으면 종료 코드 1
  python3 scripts/check_internal_links.py --quiet    # 깨진 링크가 있으면 결과만 짧게
  python3 scripts/check_internal_links.py --json     # JSON 요약
  python3 scripts/check_internal_links.py --scope weekly   # weekly/ 페이지만

표준 라이브러리만 사용한다.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from urllib.parse import unquote

ROOT = pathlib.Path(__file__).resolve().parents[1]

ATTR_RE = re.compile(r"""(?<![\w-])(?:href|src)\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
SCRIPT_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.I | re.S)
SKIP_SCHEMES = ("http://", "https://", "//", "mailto:", "tel:", "javascript:", "data:", "about:", "blob:")


def scan_files(scope: str) -> list[pathlib.Path]:
    files: list[pathlib.Path] = []
    if scope in ("all", "weekly"):
        files.extend(sorted((ROOT / "weekly").glob("*.html")))
    if scope == "weekly":
        return files
    files.extend(sorted(p for p in ROOT.glob("*.html") if p.is_file()))
    for sub in ("issues", "articles", "bbs", "talk"):
        d = ROOT / sub
        if d.is_dir():
            files.extend(sorted(d.glob("*.html")))
    return files


def resolve(src: pathlib.Path, url: str) -> pathlib.Path | None:
    """내부 링크면 대응하는 저장소 파일 경로(후보 중 첫 존재), 아니면 None.

    존재 여부 판정이 아니라 '이 링크가 가리키는 파일'을 돌려준다.
    """
    raw = unquote(url.strip())
    if not raw or raw.startswith("#") or raw.startswith("?"):
        return None
    if raw.lower().startswith(SKIP_SCHEMES):
        return None
    path = raw.split("#", 1)[0].split("?", 1)[0]
    if not path:
        return None
    if path.startswith("/"):
        target = (ROOT / path.lstrip("/")).resolve()
    else:
        target = (src.parent / path).resolve()
    # 저장소 밖으로 나가는 경로는 검사하지 않는다.
    try:
        target.relative_to(ROOT.resolve())
    except ValueError:
        return None
    if path.endswith("/"):
        return target / "index.html"
    return target


def exists(target: pathlib.Path) -> bool:
    if target.is_dir():
        return (target / "index.html").exists()
    if target.exists():
        return True
    if not target.suffix:
        return target.with_suffix(".html").exists()
    return False


def check(files: list[pathlib.Path]) -> tuple[int, list[dict]]:
    total = 0
    broken: list[dict] = []
    for f in files:
        try:
            doc = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        # <script>·<style> 안의 문자열(템플릿·JS 링크 조립)은 실제 링크가 아니므로 걷어낸다.
        doc = SCRIPT_RE.sub("", doc)
        for m in ATTR_RE.finditer(doc):
            url = m.group(1) if m.group(1) is not None else m.group(2)
            if url is None:
                continue
            url = url.strip()
            # 템플릿 조각(' + ...)이나 공백이 섞인 값은 링크가 아니다.
            if not url or "+" in url or "${{" in url:
                continue
            target = resolve(f, url)
            if target is None:
                continue
            total += 1
            if not exists(target):
                broken.append({
                    "file": str(f.relative_to(ROOT)),
                    "href": url.strip(),
                    "target": str(target.relative_to(ROOT.resolve())) if target.is_relative_to(ROOT.resolve()) else str(target),
                })
    return total, broken


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quiet", action="store_true", help="요약만 출력")
    ap.add_argument("--json", action="store_true", help="JSON 으로 출력")
    ap.add_argument("--scope", choices=["all", "weekly"], default="all")
    args = ap.parse_args()

    files = scan_files(args.scope)
    total, broken = check(files)

    if args.json:
        print(json.dumps({"files": len(files), "links_checked": total,
                          "broken": len(broken), "items": broken}, ensure_ascii=False, indent=1))
    elif broken:
        print(f"[내부 링크 검사] 파일 {len(files)}개 · 내부 링크 {total}개 · 깨진 링크 {len(broken)}건")
        if not args.quiet:
            for b in broken:
                print(f"  ✗ {b['file']} → {b['href']}")
    else:
        print(f"[내부 링크 검사] 파일 {len(files)}개 · 내부 링크 {total}개 · 깨진 링크 0건")
    return 1 if broken else 0


if __name__ == "__main__":
    raise SystemExit(main())
