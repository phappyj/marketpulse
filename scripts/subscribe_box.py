#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
예측판(YECHEUKPAN) — 주간 확률 리포트 구독 칸(공용)
====================================================

홈(index.html, 손으로 관리하는 블록)·아티클·이슈 페이지·주간 리포트가
같은 구독 칸을 쓰도록 한곳에 모았다.

- 저장은 assets/subscribe.js → Supabase RPC yp_add_subscriber 하나로만 한다.
  (db/migrations/2026-12-09-subscribers.sql · 공개 키로는 읽기 불가)
- 안내 문구는 수집 항목·목적·보관 기간·거부할 권리를 한 줄로 밝힌다.
- 구독 칸이 있는 페이지는 반드시 config.js 와 subscribe.js 를 함께 싣는다(SCRIPTS).

사용 예:
    from subscribe_box import bar, SCRIPTS, inject
"""

from __future__ import annotations

SUBSCRIBE_VER = "20261227nl"
CONFIG_VER = "20261128emb"

# 구독 칸이 있는 페이지 맨 끝(</body> 앞)에 붙는다. config.js 를 먼저 실행해야 subscribe.js 가 주소를 안다.
SCRIPTS = (
    f'<script src="/assets/config.js?v={CONFIG_VER}"></script>\n'
    f'<script src="/assets/subscribe.js?v={SUBSCRIBE_VER}" defer></script>\n'
)

FINE = (
    "수집 항목: 이메일 주소 · 이용 목적: 주간 확률 리포트 발송 · "
    "보관: 구독 해지나 삭제 요청 때까지(요청하면 바로 삭제). "
    "동의하지 않아도 사이트는 그대로 이용할 수 있고, 광고·홍보 메일은 보내지 않습니다. "
    "신청 주소에는 발송이 시작되는 대로 먼저 안내드립니다."
)

MARK = "data-yp-subscribe"


def bar(source: str = "article", wrap: bool = True) -> str:
    """구독 칸 HTML. source 는 GA4 placement · DB source 값(영문 소문자, 32자 이내)."""
    inner = f"""<section class="subbar" id="subscribe" {MARK} data-source="{source}" aria-labelledby="subbar-t">
  <div class="subbar-in">
    <div class="subbar-lead">
      <span class="subbar-lb">주간 확률 리포트</span>
      <b id="subbar-t">매주 월요일, 주간 확률 리포트 받기 (무료)</b>
      <span class="subbar-sub">지난주 방문자 투표와 시장 확률이 어디서 어긋났는지, 표본오차와 함께 월요일 아침에 정리합니다.</span>
    </div>
    <form class="subbar-form" action="#subscribe" method="post" novalidate>
      <label class="sr-only" for="subbar-email">이메일 주소</label>
      <input class="subbar-input" id="subbar-email" type="email" name="email" inputmode="email"
             autocomplete="email" placeholder="이메일 주소" required>
      <input class="subbar-hp" type="text" name="website" tabindex="-1" autocomplete="off" aria-hidden="true">
      <button class="subbar-btn" type="submit">주간 리포트 받기</button>
    </form>
  </div>
  <p class="subbar-msg" role="status" aria-live="polite" hidden></p>
  <p class="subbar-fine">{FINE}
    <a href="/privacy.html#subscribe-info">개인정보처리방침</a></p>
</section>"""
    if not wrap:
        return inner
    return f'\n<div class="wrap">\n{inner}\n</div>\n'


def inject(doc: str, source: str) -> tuple[str, bool]:
    """이미 만들어진 페이지에 구독 칸을 한 번만 넣는다(footer 앞 · 스크립트는 </body> 앞).

    반환: (문서, 바뀌었는지). 구독 칸이 이미 있거나 footer 가 없으면 그대로 둔다.
    """
    if MARK in doc:
        return doc, False
    anchor = '<footer class="site-footer">'
    i = doc.find(anchor)
    j = doc.rfind("</body>")
    if i < 0 or j < 0 or j < i:
        return doc, False
    doc = doc[:i] + bar(source).lstrip("\n") + "\n" + doc[i:]
    j = doc.rfind("</body>")
    doc = doc[:j] + SCRIPTS + doc[j:]
    return doc, True


if __name__ == "__main__":
    html = "<html><body><main>x</main>\n<footer class=\"site-footer\">f</footer>\n</body></html>"
    out, changed = inject(html, "weekly")
    assert changed and out.count(MARK) == 1 and "subscribe.js" in out
    out2, changed2 = inject(out, "weekly")
    assert not changed2 and out2 == out
    print("subscribe_box OK")
