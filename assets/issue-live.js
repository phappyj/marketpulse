/* ==========================================================================
   예측판 YECHEUKPAN — 이슈 상세 페이지 제목 옆 '실시간 확률' 동기화
   · 정적 HTML 은 빌드 시점(2시간 갱신)의 확률을 담고, 퍼가기 카드(/embed.html)와
     홈은 브라우저가 Polymarket 공개 API 를 직접 조회해 1분마다 값을 바꾼다.
     그래서 같은 페이지에서 제목 숫자(95.2%)와 카드 숫자(93.5%)가 어긋나 보였다.
   · 이 스크립트는 카드와 같은 출처·같은 방식으로 Polymarket 값을 받아
     제목 숫자·NO·게이지·24시간 변동·요약 문장을 함께 갱신한다.
   · Kalshi 항목은 공개 API 가 교차 출처 요청을 허용하지 않아 저장값을 그대로 둔다.
   ========================================================================== */
(function () {
  "use strict";

  var API = "https://gamma-api.polymarket.com";
  var INTERVAL = 60000;
  var TIMEOUT = 5000;

  var root = document.querySelector('[data-live-src="polymarket"]');
  if (!root) return;

  var ref = null;
  if (root.getAttribute("data-live-mid")) ref = { key: "id", val: root.getAttribute("data-live-mid") };
  else if (root.getAttribute("data-live-cond")) ref = { key: "condition_ids", val: root.getAttribute("data-live-cond") };
  else if (root.getAttribute("data-live-slug")) ref = { key: "slug", val: root.getAttribute("data-live-slug") };
  if (!ref) return;

  var timer = null;

  function numOrNull(v) {
    if (v === null || v === undefined || v === "") return null;
    var n = Number(v);
    return isFinite(n) ? n : null;
  }
  function r1(n) { return Math.round(Number(n) * 10) / 10; }
  function jarr(v) {
    if (Array.isArray(v)) return v;
    if (!v) return [];
    try { var a = JSON.parse(v); return Array.isArray(a) ? a : []; } catch (e) { return []; }
  }
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function nowKst() {
    var d = new Date(Date.now() + 9 * 3600 * 1000);
    return (d.getUTCMonth() + 1) + "/" + d.getUTCDate() + " " + pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes());
  }
  function delta(v) {
    if (v === null || v === undefined || v === "" || !isFinite(Number(v))) {
      return { txt: "변동 없음", cls: "na" };
    }
    var n = Number(v);
    if (Math.abs(n) < 0.05) return { txt: "변동 없음", cls: "flat" };
    return { txt: (n > 0 ? "+" : "−") + Math.abs(n).toFixed(1) + "%p", cls: n > 0 ? "up" : "down" };
  }

  function setText(sel, txt) {
    var el = root.querySelector(sel);
    if (el) el.textContent = txt;
    return el;
  }

  function apply(yes, d24) {
    var no = r1(100 - yes);
    setText("[data-live-yes]", yes.toFixed(1));
    setText("[data-live-no]", no.toFixed(1) + "%");
    var bar = root.querySelector("[data-live-gauge] i");
    if (bar) bar.style.width = Math.max(2, Math.min(100, yes)).toFixed(1) + "%";
    var fresh = setText("[data-live-fresh]", "1분마다 실시간 갱신");
    if (fresh) fresh.className = "fresh-tag pm";
    if (d24 !== null && d24 !== undefined) {
      var d = delta(d24);
      var box = root.querySelector("[data-live-d24]");
      if (box) { box.textContent = d.txt; box.className = d.cls; }
      var inline = document.querySelectorAll("[data-live-d24t]");
      for (var j = 0; j < inline.length; j++) inline[j].textContent = d.txt;
    }
    var basis = document.querySelector("[data-live-basis]");
    if (basis) basis.textContent = nowKst() + " (실시간)";
    // 본문 요약·해설 문단의 같은 확률 표기
    var pcts = document.querySelectorAll("[data-live-pct]");
    for (var i = 0; i < pcts.length; i++) pcts[i].textContent = yes.toFixed(1) + "%";
    // 탭 제목: "… — 시장 확률 95.2% | 예측판"
    document.title = document.title.replace(/시장 확률 [\d.]+%/, "시장 확률 " + yes.toFixed(1) + "%");
  }

  function tick() {
    var ctrl = (typeof AbortController !== "undefined") ? new AbortController() : null;
    var guard = ctrl ? setTimeout(function () { try { ctrl.abort(); } catch (e) { /* ignore */ } }, TIMEOUT) : null;
    var url = API + "/markets?" + ref.key + "=" + encodeURIComponent(ref.val) +
              "&_=" + Math.floor(Date.now() / INTERVAL);
    fetch(url, { cache: "no-store", signal: ctrl ? ctrl.signal : undefined })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (data) {
        var rows = Array.isArray(data) ? data : ((data && data.markets) || []);
        var row = rows[0];
        if (!row) throw new Error("empty");
        var prices = jarr(row.outcomePrices);
        var yes = numOrNull(prices[0]);
        if (yes === null || yes < 0 || yes > 1) throw new Error("price");
        apply(r1(yes * 100), numOrNull(row.oneDayPriceChange) === null ? null : r1(row.oneDayPriceChange * 100));
        schedule();
      })
      .catch(function () {
        // 실패하면 저장값을 그대로 두고 1분 뒤 다시 시도한다(페이지를 깨지 않는다).
        schedule();
      })
      .then(function () { if (guard) clearTimeout(guard); });
  }

  function schedule() {
    if (timer) clearTimeout(timer);
    timer = setTimeout(function () {
      if (document.hidden) { schedule(); return; }
      tick();
    }, INTERVAL);
  }

  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) tick();
  });

  tick();
})();
