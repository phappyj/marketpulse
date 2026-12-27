/* ==========================================================================
   예측판 — 주간 확률 리포트 구독 (이메일 수집)
   · Supabase RPC yp_add_subscriber 로만 저장합니다. (읽기 불가 · 서버 검증)
   · 같은 브라우저 1분 1건 / 하루 8건 제한은 서버(RPC)에서 처리합니다.
   ========================================================================== */
(function () {
  "use strict";

  var CFG = (window.YP && window.YP.supabase) || {};
  // 연결 설정(config.js)이 없어도 폼은 붙여 둔다. 그래야 브라우저 기본 전송으로
  // 이메일이 주소창(URL)에 실리는 일이 없다. 저장 시도 없이 안내만 보여 준다.
  var READY = !!(CFG.url && CFG.key);

  function lsGet(k) {
    try { return localStorage.getItem(k); } catch (e) { return null; }
  }
  function lsSet(k, v) {
    try { localStorage.setItem(k, v); } catch (e) { /* ignore */ }
  }
  function uid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return "id-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
  }

  var CID = lsGet("yp_cid");
  if (!CID) { CID = uid(); lsSet("yp_cid", CID); }

  var MSG = {
    ok: "신청이 접수됐습니다. 주간 확률 리포트 발송이 시작되면 가장 먼저 받아 보실 수 있습니다.",
    dup: "이미 구독 신청된 주소입니다. 고맙습니다.",
    bad_email: "이메일 주소를 다시 확인해 주세요.",
    too_fast: "방금 신청이 접수됐습니다. 잠시 뒤 다시 시도해 주세요.",
    daily_limit: "오늘 신청 한도를 넘었습니다. 내일 다시 시도해 주세요.",
    timeout: "연결이 지연되고 있습니다. 잠시 뒤 다시 시도해 주세요.",
    etc: "지금은 신청을 받을 수 없습니다. 잠시 뒤 다시 시도해 주세요."
  };

  function track(source, result) {
    try {
      if (typeof window.gtag === "function") {
        window.gtag("event", "newsletter_subscribe", {
          method: "email",
          placement: source,
          result: result
        });
      }
    } catch (e) { /* ignore */ }
  }

  function send(email, source, honeypot) {
    if (!READY) {
      var e0 = new Error("etc");
      e0.code = "etc";
      return Promise.reject(e0);
    }
    var url = CFG.url + "/rest/v1/rpc/yp_add_subscriber";
    var ctrl = (typeof AbortController !== "undefined") ? new AbortController() : null;
    var timer = ctrl ? setTimeout(function () { try { ctrl.abort(); } catch (e) {} }, 15000) : null;
    return fetch(url, {
      method: "POST",
      headers: {
        "apikey": CFG.key,
        "Authorization": "Bearer " + CFG.key,
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        p_email: email,
        p_source: source,
        p_client: CID,
        p_page: location.pathname + location.hash,
        p_website: honeypot || ""
      }),
      signal: ctrl ? ctrl.signal : undefined
    }).then(function (r) {
      if (timer) clearTimeout(timer);
      return r.text().then(function (txt) {
        var data = null;
        try { data = txt ? JSON.parse(txt) : null; } catch (e) { data = null; }
        if (!r.ok) {
          var code = (data && (data.message || data.hint)) || ("HTTP " + r.status);
          var err = new Error(code);
          err.code = String(code).split("\n")[0];
          throw err;
        }
        return data || {};
      });
    }, function (e) {
      if (timer) clearTimeout(timer);
      var err = new Error(e && e.name === "AbortError" ? "timeout" : "network");
      err.code = err.message;
      throw err;
    });
  }

  function wire(box) {
    var form = box.querySelector("form");
    var input = box.querySelector('input[type="email"]');
    var hp = box.querySelector('input[name="website"]');
    var btn = box.querySelector("button[type=submit]");
    var msg = box.querySelector(".subbar-msg");
    if (!form || !input || !btn || !msg) return;

    var source = box.getAttribute("data-source") || "site";

    function show(text, kind) {
      msg.textContent = text;
      msg.hidden = false;
      msg.className = "subbar-msg " + (kind || "ok");
    }

    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      if (btn.disabled) return;

      var email = String(input.value || "").trim();
      if (!email || email.indexOf("@") < 1 || email.indexOf(".") < 0) {
        show(MSG.bad_email, "err");
        input.focus();
        return;
      }

      btn.disabled = true;
      var label = btn.textContent;
      btn.textContent = "신청 중…";
      show("", "ok");
      msg.hidden = true;

      send(email, source, hp ? hp.value : "").then(function (res) {
        if (res && res.duplicate) {
          show(MSG.dup, "ok");
          track(source, "duplicate");
        } else {
          show(MSG.ok, "ok");
          track(source, "success");
        }
        form.reset();
      }).catch(function (e) {
        var code = (e && e.code) || "etc";
        show(MSG[code] || MSG.etc, "err");
        track(source, code);
      }).then(function () {
        btn.disabled = false;
        btn.textContent = label;
      });
    });
  }

  function boot() {
    var boxes = document.querySelectorAll("[data-yp-subscribe]");
    Array.prototype.forEach.call(boxes, wire);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
