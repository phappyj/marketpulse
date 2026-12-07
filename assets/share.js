/* ==========================================================================
   예측판 YECHEUKPAN — 글 공유(퍼가기)
   · 확률 리포트(/articles/)·이슈 상세·자유 수다방 글 상세의 [data-share] 버튼이 쓴다.
   · 공유할 제목·요약·주소는 버튼을 감싼 [data-share-bar] 의 data-share-* 에서 읽는다.
       data-share="summary"  톡방에 요약+링크 복사(제목 + 한 줄 요약 + URL)
       data-share="link"     링크 복사
       data-share="native"   navigator.share 공유 시트(미지원이면 링크 복사로 폴백)
       data-share="x"        X(트위터) 인텐트 새 창
   · 클립보드 API 가 막힌 브라우저에서는 textarea + execCommand 로 한 번 더 시도한다.
   ========================================================================== */
(function () {
  "use strict";

  var TOAST_ID = "sh-toast";
  var toastTimer = null;

  function trim(s) { return String(s == null ? "" : s).replace(/^\s+|\s+$/g, ""); }

  function attr(bar, name) {
    return bar ? trim(bar.getAttribute("data-share-" + name)) : "";
  }

  function pageUrl() {
    return location.origin + location.pathname + location.search + location.hash;
  }

  /* 토스트 — 홈(자유 수다방)은 YP.util.toast, 정적 페이지는 이 스크립트가 만든다. */
  function toast(msg, isErr) {
    if (window.YP && window.YP.util && typeof window.YP.util.toast === "function") {
      window.YP.util.toast(msg, !!isErr);
      return;
    }
    var el = document.getElementById(TOAST_ID);
    if (!el) {
      el = document.createElement("div");
      el.id = TOAST_ID;
      el.className = "sh-toast";
      el.setAttribute("role", "status");
      el.setAttribute("aria-live", "polite");
      document.body.appendChild(el);
    }
    el.textContent = msg;
    el.className = "sh-toast show" + (isErr ? " err" : "");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.className = "sh-toast"; }, 2400);
  }

  function legacyCopy(txt, done, fail) {
    var ta = null;
    try {
      ta = document.createElement("textarea");
      ta.value = txt;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.top = "-1000px";
      ta.style.left = "0";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      ta.setSelectionRange(0, txt.length);
      var ok = document.execCommand && document.execCommand("copy");
      document.body.removeChild(ta);
      if (ok) { done(); return; }
    } catch (e) {
      if (ta && ta.parentNode) ta.parentNode.removeChild(ta);
    }
    fail();
  }

  function copy(txt, done, fail) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(txt).then(done, function () {
        legacyCopy(txt, done, fail);
      });
    } else {
      legacyCopy(txt, done, fail);
    }
  }

  function track(method, bar) {
    try {
      if (typeof window.gtag === "function") {
        window.gtag("event", "share", {
          method: method,
          content_type: attr(bar, "kind") || "article",
          item_id: attr(bar, "id") || ""
        });
      }
    } catch (e) { /* 계측 실패가 공유를 막지 않게 */ }
  }

  function flash(btn, label) {
    if (!btn || btn.getAttribute("data-busy") === "1") return;
    var orig = btn.getAttribute("data-label");
    if (!orig) { orig = btn.textContent; btn.setAttribute("data-label", orig); }
    btn.setAttribute("data-busy", "1");
    btn.textContent = label;
    setTimeout(function () {
      btn.textContent = orig;
      btn.removeAttribute("data-busy");
    }, 1800);
  }

  document.addEventListener("click", function (ev) {
    var t = ev.target;
    var btn = t && t.closest ? t.closest("[data-share]") : null;
    if (!btn) return;
    var bar = btn.closest("[data-share-bar]");
    var kind = btn.getAttribute("data-share");
    var url = attr(bar, "url") || pageUrl();
    var title = attr(bar, "title") || document.title;
    var text = attr(bar, "text");
    ev.preventDefault();

    function okCopy(btnLabel, msg, method) {
      return function () {
        flash(btn, btnLabel);
        toast(msg);
        track(method, bar);
      };
    }
    function noCopy() {
      toast("복사가 막혀 있어요 · 주소창의 링크를 길게 눌러 복사해 주세요", true);
    }

    if (kind === "summary") {
      var body = title + (text ? "\n" + text : "") + "\n\n" + url;
      copy(body, okCopy("복사됐어요!", "톡방에 붙여넣을 수 있게 복사했어요", "copy_summary"), noCopy);
      return;
    }

    if (kind === "link") {
      copy(url, okCopy("복사됐어요!", "링크를 복사했어요", "copy_link"), noCopy);
      return;
    }

    if (kind === "native") {
      if (navigator.share) {
        navigator.share({ title: title, text: text || title, url: url })
          .then(function () { track("native", bar); })
          .catch(function (err) {
            if (err && err.name === "AbortError") return;   // 사용자가 공유 시트를 닫음
            copy(url, okCopy("복사됐어요!", "공유 시트를 못 열어 링크를 복사했어요", "copy_link"), noCopy);
          });
      } else {
        copy(url, okCopy("복사됐어요!", "이 브라우저는 공유 시트가 없어 링크를 복사했어요", "copy_link"), noCopy);
      }
      return;
    }

    if (kind === "x") {
      var intent = "https://twitter.com/intent/tweet?text=" + encodeURIComponent(title)
                 + "&url=" + encodeURIComponent(url);
      track("x", bar);
      window.open(intent, "_blank", "noopener,noreferrer");
    }
  });
})();
