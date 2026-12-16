#!/usr/bin/env python3
"""이슈별 확률 기록(data/issue_history.json).

2시간마다 도는 빌드가 이슈마다 KST 하루 한 점(그날 마지막 값)을 남긴다.
사라진 이슈도 한동안 기록을 남겨 두어, 마감된 이슈의 '마감 기록' 페이지를 만들 수 있게 한다.

표준 라이브러리만 쓴다.

  python3 scripts/issue_history.py --backfill   # git 기록(data/markets.json)에서 지난 값을 채운다
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
HIST_PATH = ROOT / "data" / "issue_history.json"
KST = timezone(timedelta(hours=9))

MAX_POINTS = 120          # 이슈마다 남기는 날 수
KEEP_GONE_DAYS = 180      # 목록에서 빠진 이슈 기록을 남겨 두는 기간
META_KEYS = ("title", "category", "explain", "watch", "question", "option",
             "end_date", "end_iso", "auto", "source")


def kst_day(iso: str) -> str:
    """ISO 시각 → KST 날짜(YYYY-MM-DD). 못 읽으면 빈 문자열."""
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso[:10]
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(KST).date().isoformat()


def load() -> dict:
    try:
        h = json.loads(HIST_PATH.read_text(encoding="utf-8"))
        if isinstance(h, dict) and isinstance(h.get("items"), dict):
            return h
    except (OSError, ValueError):
        pass
    return {"version": 1, "note": "KST 하루 한 점(그날 마지막 값). 예측판 빌드가 자동으로 쌓는다.",
            "updated_at": "", "items": {}}


def save(h: dict) -> None:
    HIST_PATH.write_text(json.dumps(h, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n",
                         encoding="utf-8")


def _yes(it: dict):
    try:
        v = float(it.get("yes"))
    except (TypeError, ValueError):
        return None
    return round(v, 1) if 0 <= v <= 100 else None


def record(h: dict, data: dict, slug_map: dict | None = None) -> dict:
    """지금 데이터 한 벌을 기록에 더한다. 같은 날 값은 덮어쓴다(그날 마지막 값)."""
    stamp = data.get("updated_at") or ""
    day = kst_day(stamp)
    if not day:
        return h
    items = h.setdefault("items", {})
    for it in data.get("items") or []:
        key = it.get("key")
        yes = _yes(it)
        if not key or yes is None:
            continue
        ent = items.setdefault(key, {"points": [], "first_seen": stamp})
        meta = {k: it.get(k) for k in META_KEYS if it.get(k) not in (None, "")}
        ent["meta"] = meta
        if slug_map and key in slug_map:
            ent["slug"] = slug_map[key]
        ent["last_seen"] = max(ent.get("last_seen") or "", stamp)
        pts = ent.setdefault("points", [])
        pts = [p for p in pts if p[0] != day]
        pts.append([day, yes])
        pts.sort(key=lambda p: p[0])
        ent["points"] = pts[-MAX_POINTS:]
    # 오래 안 보인 이슈는 정리한다.
    cut = (datetime.now(KST).date() - timedelta(days=KEEP_GONE_DAYS)).isoformat()
    for key in [k for k, v in items.items() if kst_day(v.get("last_seen") or "") < cut]:
        del items[key]
    h["updated_at"] = max(h.get("updated_at") or "", stamp)
    return h


def points(h: dict, key: str) -> list:
    return list((h.get("items", {}).get(key) or {}).get("points") or [])


def backfill() -> int:
    """data/markets.json 의 git 기록을 오래된 것부터 읽어 기록을 채운다(한 번만 돌리면 된다)."""
    try:
        out = subprocess.run(["git", "log", "--reverse", "--format=%H", "--", "data/markets.json"],
                             cwd=str(ROOT), check=True, capture_output=True, text=True).stdout.split()
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"! git 기록을 읽지 못했습니다: {e}", file=sys.stderr)
        return 1
    h = load()
    n = 0
    for sha in out:
        try:
            raw = subprocess.run(["git", "show", f"{sha}:data/markets.json"], cwd=str(ROOT),
                                 check=True, capture_output=True, text=True).stdout
            data = json.loads(raw)
        except (OSError, subprocess.CalledProcessError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            continue
        record(h, data)
        n += 1
    save(h)
    print(f"기록 채움: 커밋 {n}개 → 이슈 {len(h['items'])}개")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", action="store_true")
    a = ap.parse_args()
    raise SystemExit(backfill() if a.backfill else 0)
