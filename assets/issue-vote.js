/* ==========================================================================
   예측판 — 이슈 상세 페이지 1클릭 투표
   검색·SNS로 들어온 방문자가 홈으로 옮겨 가지 않고 이 페이지에서 바로
   👍 YES / 👎 NO 를 누를 수 있게 합니다.

   · 홈(assets/app.js)과 같은 Supabase RPC(yp_vote · yp_vote_tally · yp_my_votes)와
     같은 브라우저 ID(localStorage "yp_cid")를 씁니다. 홈에서 한 투표와 겹치지 않습니다.
   · 1인 1표는 서버(yp_vote, on conflict do nothing)가 지킵니다.
   · 투표가 저장되면 GA4 이벤트 vote_cast 를 보냅니다(page_type=issue).
   · 페이지에 [data-yp-vote] 블록이 없으면 아무것도 하지 않습니다.
   ========================================================================== */
(function () {
  "use strict";

  var box = document.querySelector("[data-yp-vote]");
  var CFG = window.YP && window.YP.supabase;
  if (!box || !CFG || !CFG.url || !CFG.key) return;

  var KEY = box.getAttribute("data-yp-vote") || "";
  if (KEY.length < 2) return;

  function uid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return "id-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
  }
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* ignore */ } }

  var CLIENT_ID = lsGet("yp_cid");
  if (!CLIENT_ID) { CLIENT_ID = uid(); lsSet("yp_cid", CLIENT_ID); }

  var state = { yes: 0, no: 0, mine: "" };

  function rpc(name, args) {
    var ctrl = (typeof AbortController !== "undefined") ? new AbortController() : null;
    var timer = ctrl ? setTimeout(function () { try { ctrl.abort(); } catch (e) { /* ignore */ } }, 12000) : null;
    return fetch(CFG.url + "/rest/v1/rpc/" + name, {
      method: "POST",
      headers: {
        "apikey": CFG.key,
        "Authorization": "Bearer " + CFG.key,
        "Content-Type": "application/json"
      },
      body: JSON.stringify(args || {}),
      signal: ctrl ? ctrl.signal : undefined
    }).then(function (r) {
      if (timer) clearTimeout(timer);
      return r.json().catch(function () { return null; }).then(function (data) {
        if (!r.ok) throw new Error((data && (data.message || data.hint)) || ("HTTP " + r.status));
        return data;
      });
    }, function (e) {
      if (timer) clearTimeout(timer);
      throw e;
    });
  }

  var stEl = box.querySelector("[data-yp-vote-st]");
  var msgEl = box.querySelector("[data-yp-vote-msg]");
  var btns = box.querySelectorAll(".vbtn");

  function paint(pulse) {
    var tot = state.yes + state.no;
    if (stEl) {
      if (!tot) {
        stEl.innerHTML = '<span class="emp">아직 0명 · 첫 투표를 남겨 보세요</span>';
      } else {
        var yp = Math.round((state.yes / tot) * 100);
        stEl.innerHTML = '<span class="y">YES ' + yp + '%</span> · <span class="n">NO ' + (100 - yp) +
          '%</span> <span class="c">(' + tot + '명)</span>';
      }
      if (pulse) {
        stEl.classList.remove("bump");
        void stEl.offsetWidth;
        stEl.classList.add("bump");
      }
    }
    Array.prototype.forEach.call(btns, function (b) {
      var c = b.getAttribute("data-choice");
      var on = state.mine === c;
      b.classList.toggle("mine", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
      b.disabled = !!state.mine;
    });
    if (msgEl && state.mine) {
      msgEl.textContent = "내 선택: " + (state.mine === "yes" ? "YES" : "NO") +
        " · 시장 확률과 비교한 결과는 매주 주간 리포트에 실립니다.";
    }
  }

  function load() {
    Promise.all([
      rpc("yp_vote_tally", { p_keys: [KEY] }).catch(function () { return []; }),
      rpc("yp_my_votes", { p_voter: CLIENT_ID }).catch(function () { return []; })
    ]).then(function (res) {
      (res[0] || []).forEach(function (r) {
        if (r.issue_key === KEY) { state.yes = Number(r.yes || 0); state.no = Number(r.no || 0); }
      });
      (res[1] || []).forEach(function (r) {
        if (r.issue_key === KEY) state.mine = r.choice || "";
      });
      paint(false);
    });
  }

  function cast(choice) {
    if (state.mine) return;
    Array.prototype.forEach.call(btns, function (b) { b.disabled = true; });
    rpc("yp_vote", { p_issue_key: KEY, p_choice: choice, p_voter: CLIENT_ID })
      .then(function (r) {
        r = r || {};
        state.yes = Number(r.yes || 0);
        state.no = Number(r.no || 0);
        state.mine = r.my || choice;
        paint(true);
        if (typeof window.gtag === "function") {
          window.gtag("event", "vote_cast", { issue_key: KEY, choice: choice, page_type: "issue" });
        }
      })
      .catch(function () {
        Array.prototype.forEach.call(btns, function (b) { b.disabled = false; });
        if (msgEl) msgEl.textContent = "투표를 저장하지 못했습니다. 잠시 뒤 다시 눌러 주세요.";
      });
  }

  box.addEventListener("click", function (e) {
    var b = e.target && e.target.closest ? e.target.closest(".vbtn") : null;
    if (b && box.contains(b)) cast(b.getAttribute("data-choice"));
  });

  load();
})();
