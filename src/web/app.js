/* =========================================================================
   app.js — the page's behaviour.

   Talks to the EXISTING backend only:
     POST /ask        {question}  ->  {answer, refused, refusal_reason, sources[], latency_ms, mode, model, disclaimer}
     GET  /documents              ->  the 11 documents in data/sources.csv (for the Sources panel)

   Everything shown comes from those responses: no invented citations or metadata.
   Each question is answered on its own (the backend has no conversation memory),
   so the thread is simply a list of question/answer pairs on this page.
   ========================================================================= */
(function () {
  "use strict";

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var body = document.body;
  var hero = $("#hero"), thread = $("#thread"), wrap = $("#composer-wrap");
  var form = $("#composer"), input = $("#question"), send = $("#send"), counter = $("#counter");
  var newBtn = $("#new-question");
  var MAX = 500;
  var HOME_PLACEHOLDER = input.placeholder;
  var busy = false, turnCount = 0;
  var coarse = window.matchMedia("(pointer: coarse)").matches;
  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ----- small helpers -----------------------------------------------------
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function safeUrl(u) { return /^https?:\/\//i.test(u || "") ? u : null; }
  function el(html) { var t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstChild; }
  var ICON_DOC = '<svg class="src-icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M4 1.75h5.5L12.5 4.8v9.45H4z"/><path d="M9.5 1.75V4.8h3"/></svg>';
  var ICON_EXT = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M4.5 2.5h5v5M9.5 2.5 3 9"/></svg>';
  var ICON_RIGHT = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M4.5 3 7.5 6l-3 3"/></svg>';

  // ----- composer ----------------------------------------------------------
  function autosize() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 200) + "px";
  }
  function refreshComposer() {
    var len = input.value.length;
    send.disabled = busy || !input.value.trim();
    counter.textContent = len > MAX - 100 ? len + "/" + MAX : "";
    autosize();
  }
  input.addEventListener("input", refreshComposer);
  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      if (!send.disabled) submit(input.value);
    } else if (e.key === "Escape") {
      input.value = ""; refreshComposer();
    }
  });
  form.addEventListener("submit", function (e) { e.preventDefault(); if (!send.disabled) submit(input.value); });

  document.querySelectorAll(".pill").forEach(function (pill) {
    pill.addEventListener("click", function () { submit(pill.textContent); });
  });

  // ----- landing -> conversation transition (FLIP: First, Last, Invert, Play)
  function enterChat() {
    return new Promise(function (resolve) {
      if (body.classList.contains("is-chat")) return resolve();
      var first = form.getBoundingClientRect();
      var swap = function () {
        body.classList.remove("is-home"); body.classList.add("is-chat");
        hero.classList.remove("is-leaving");
        newBtn.hidden = false;
        input.placeholder = "Ask another question…";
        if (!reduceMotion) {
          var last = form.getBoundingClientRect();
          var dy = first.top - last.top;
          wrap.style.transition = "none";
          wrap.style.transform = "translate(-50%, " + dy + "px)";
          wrap.getBoundingClientRect();                // apply before animating
          wrap.style.transition = "transform 560ms cubic-bezier(0.22, 0.61, 0.36, 1)";
          wrap.style.transform = "";
          setTimeout(function () { wrap.style.transition = ""; }, 600);
        }
        resolve();
      };
      if (reduceMotion) return swap();
      hero.classList.add("is-leaving");
      setTimeout(swap, 260);
    });
  }

  function goHome() {
    thread.innerHTML = "";
    body.classList.remove("is-chat", "is-scrolled"); body.classList.add("is-home");
    newBtn.hidden = true;
    input.placeholder = HOME_PLACEHOLDER;
    input.value = ""; refreshComposer();
    window.scrollTo(0, 0);
    if (!coarse) input.focus();
  }
  newBtn.addEventListener("click", goHome);
  $("#brand").addEventListener("click", function () { if (body.classList.contains("is-chat")) goHome(); });

  window.addEventListener("scroll", function () {
    body.classList.toggle("is-scrolled", window.scrollY > 8);
  }, { passive: true });

  // ----- asking ------------------------------------------------------------
  function setBusy(value) {
    busy = value;
    send.classList.toggle("is-busy", value);
    send.setAttribute("aria-label", value ? "Answering…" : "Ask");
    if (window.Archive) window.Archive.setBusy(value);
    refreshComposer();
  }

  function submit(text) {
    var question = String(text || "").replace(/\s+/g, " ").trim();
    if (!question || busy) return;
    if (question.length > MAX) question = question.slice(0, MAX);
    input.value = ""; refreshComposer();
    if (coarse) input.blur();                          // hide the phone keyboard

    enterChat().then(function () {
      var id = ++turnCount;
      var turn = el(
        '<article class="turn" id="turn-' + id + '">' +
          '<p class="label">Question</p>' +
          '<h2 class="question">' + esc(question) + '</h2>' +
          '<div class="response">' + thinkingHTML() + '</div>' +
        '</article>'
      );
      thread.appendChild(turn);
      turn.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
      ask(question, turn, id);
    });
  }

  function thinkingHTML() {
    return '<div class="thinking" role="status">' +
      '<p class="label"><span class="bars" aria-hidden="true"><i></i><i></i><i></i></span>Searching the documents and drafting a cited answer</p>' +
      '<div class="shimmer"></div><div class="shimmer"></div><div class="shimmer"></div></div>';
  }

  function ask(question, turn, id) {
    setBusy(true);
    var slot = $(".response", turn);
    fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: question })
    })
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) {
          if (!res.ok) {
            var detail = data && data.detail;
            if (Array.isArray(detail)) detail = "Please check your question and try again.";
            throw { message: detail || "The server had a problem (" + res.status + "). Please try again.", retry: res.status >= 500 };
          }
          return data;
        });
      })
      .then(function (data) { slot.innerHTML = ""; slot.appendChild(renderResult(data, id, question, turn)); })
      .catch(function (err) {
        var msg = err && err.message ? err.message : "Couldn't reach the server. Check that it's running, then try again.";
        if (err instanceof TypeError) msg = "Couldn't reach the server. Check that it's running, then try again.";
        slot.innerHTML = "";
        slot.appendChild(errorBlock(msg, question, turn, id, err && err.retry !== false));
      })
      .then(function () { setBusy(false); if (!coarse) input.focus(); });
  }

  function errorBlock(message, question, turn, id, canRetry) {
    var node = el('<div class="notice is-error" role="alert"><p>' + esc(message) + '</p></div>');
    if (canRetry) {
      var btn = el('<button type="button" class="retry">Try again</button>');
      btn.addEventListener("click", function () {
        if (busy) return;
        $(".response", turn).innerHTML = thinkingHTML();
        ask(question, turn, id);
      });
      node.appendChild(btn);
    }
    return node;
  }

  // ----- rendering an answer -----------------------------------------------
  function renderResult(data, id, question, turn) {
    var frag = document.createDocumentFragment();
    var sources = Array.isArray(data.sources) ? data.sources : [];

    if (data.refusal_reason === "error") {                 // Gemini unavailable: backend's own message
      frag.appendChild(errorBlock(data.answer, question, turn, id, true));
      return frag;
    }

    if (data.refused) {
      frag.appendChild(el(
        '<div class="notice"><p>' + esc(data.answer) + '</p>' +
        '<p>The collection covers 13th month pay, maternity and paternity leave, SSS, PhilHealth, Pag-IBIG and income tax. Try rephrasing, or check the agency’s official website.</p></div>'
      ));
      if (sources.length) frag.appendChild(sourcesBlock([], sources, id, "Passages checked"));
      frag.appendChild(metaLine(data));
      return frag;
    }

    // Number cited sources in the order the answer first mentions them.
    var order = citedOrder(data.answer, sources);
    var numbered = order.map(function (s, i) { return { src: s, n: i + 1 }; });
    var others = sources.filter(function (s) { return order.indexOf(s) === -1; });

    var answer = el('<div><p class="label"><img src="/static/logo.svg" alt="">Answer' +
      (numbered.length ? ' · ' + numbered.length + ' source' + (numbered.length > 1 ? 's' : '') + ' cited' : '') +
      '</p><div class="answer-body">' + renderMarkdown(data.answer, numbered, id) + '</div></div>');
    frag.appendChild(answer);
    frag.appendChild(metaLine(data));
    if (sources.length) frag.appendChild(sourcesBlock(numbered, others, id, "Also retrieved"));
    wireCitations(answer, turn);
    return frag;
  }

  function inner(cite) { return String(cite || "").replace(/^\[|\]$/g, ""); }

  function citedOrder(answer, sources) {
    var text = String(answer || ""), positions = [];
    sources.forEach(function (s) {
      var tag = inner(s.cite);
      var at = tag ? text.indexOf(tag) : -1;
      if (at !== -1) positions.push({ s: s, at: at });
    });
    positions.sort(function (a, b) { return a.at - b.at; });
    return positions.map(function (p) { return p.s; });
  }

  function metaLine(data) {
    var ms = data.latency_ms && data.latency_ms.total;
    var parts = [];
    if (typeof ms === "number") parts.push("Answered in " + (ms / 1000).toFixed(1) + " s");
    if (data.mode) parts.push(data.mode);
    if (data.model) parts.push(data.model);
    return el('<p class="meta">' + esc(parts.join(" · ")) + '</p>');
  }

  // Minimal, safe Markdown: paragraphs, bullet/numbered lists, **bold**, *italic*, `code`.
  // Citation tags like [RA 11210, SEC. 5, pp. 11-12] become numbered chips — but only
  // when they match a source the backend actually returned.
  function renderMarkdown(text, numbered, id) {
    function inline(raw) {
      var chips = [];
      var withTokens = raw.replace(/\[([^\[\]]{2,240})\]/g, function (whole, content) {
        var hits = numbered.filter(function (o) { var t = inner(o.src.cite); return t && content.indexOf(t) !== -1; });
        if (!hits.length) return whole;
        chips.push(hits.map(function (o) {
          return '<a class="cite" href="#src-' + id + '-' + o.n + '" data-n="' + o.n + '" aria-label="Source ' + o.n + ': ' + esc(inner(o.src.cite)) + '">' + o.n + '</a>';
        }).join(""));
        return "\u0000" + (chips.length - 1) + "\u0000";
      });
      var html = esc(withTokens)
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/(^|[^*])\*(?!\s)([^*]+?)\*(?!\*)/g, "$1<em>$2</em>")
        .replace(/`([^`]+)`/g, "<code>$1</code>");
      // Keep "word [1][2]." together on one line: no break before the chips or before the punctuation.
      html = html.replace(/(\S+)\s*((?:\u0000\d+\u0000\s*)+)([.,;:!?)]*)/g, function (_, word, group, punct) {
        return '<span class="cite-group">' + word + "\u00a0" + group.replace(/\s+/g, "") + punct + "</span>";
      });
      return html.replace(/\u0000(\d+)\u0000/g, function (_, i) { return chips[+i]; });
    }

    var out = [], para = [], list = null;
    function flushPara() { if (para.length) { out.push("<p>" + inline(para.join(" ")) + "</p>"); para = []; } }
    function flushList() { if (list) { out.push("<" + list.tag + ">" + list.items.map(function (i) { return "<li>" + inline(i) + "</li>"; }).join("") + "</" + list.tag + ">"); list = null; } }

    String(text || "").split(/\r?\n/).forEach(function (line) {
      var bullet = line.match(/^\s*[*\-•]\s+(.*)$/), numberedItem = line.match(/^\s*\d+[.)]\s+(.*)$/), heading = line.match(/^\s*#{1,4}\s+(.*)$/);
      if (!line.trim()) { flushPara(); flushList(); return; }
      if (bullet || numberedItem) {
        flushPara();
        var tag = bullet ? "ul" : "ol";
        if (!list || list.tag !== tag) { flushList(); list = { tag: tag, items: [] }; }
        list.items.push((bullet || numberedItem)[1]);
        return;
      }
      if (heading) { flushPara(); flushList(); out.push("<p><strong>" + inline(heading[1]) + "</strong></p>"); return; }
      if (list) { list.items[list.items.length - 1] += " " + line.trim(); return; }   // wrapped list line
      para.push(line.trim());
    });
    flushPara(); flushList();
    return out.join("");
  }

  // One source = one accordion row: number, law + location, and a "+" that
  // opens the document title, the retrieved passage and the PDF link.
  var ICON_PLUS = '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M7 2.5v9M2.5 7h9"/></svg>';

  function sourceCard(s, id, n) {
    var url = safeUrl(s.url);
    var cite = inner(s.cite), law = s.law_number || "";
    // "RA 11210, SEC. 5, pp. 11-12" -> law "RA 11210" + location "SEC. 5, pp. 11-12"
    var loc = law && cite.indexOf(law) === 0 ? cite.slice(law.length).replace(/^,\s*/, "") : cite;
    var pid = "p-" + id + "-" + (n || ("m" + Math.random().toString(36).slice(2, 7)));
    var card = el(
      '<article class="src"' + (n ? ' id="src-' + id + '-' + n + '"' : '') + '>' +
        '<button type="button" class="src-head" aria-expanded="false" aria-controls="' + pid + '">' +
          '<span class="src-num"' + (n ? ' aria-label="Source ' + n + '">' + n : '>' + ICON_DOC) + '</span>' +
          '<span class="src-main"><span class="src-law">' + esc(law || s.title) + '</span>' +
            '<span class="src-loc">' + esc(loc) + '</span></span>' +
          '<span class="src-btn" aria-hidden="true">' + ICON_PLUS + '</span>' +
        '</button>' +
        '<div class="passage" id="' + pid + '" role="region"><div><div class="src-body">' +
          '<p class="src-title">' + esc(s.title) + '</p>' +
          (s.preview ? '<blockquote>' + esc(s.preview) + '…</blockquote>' : '') +
          '<p class="src-foot">' +
            (url ? '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">Open PDF at page ' + esc(s.page) + ICON_EXT + '</a>' : '') +
            (s.preview ? '<cite class="excerpt-note">Excerpt of the retrieved passage</cite>' : '') +
          '</p>' +
        '</div></div></div>' +
      '</article>'
    );
    var head = $(".src-head", card), panel = $(".passage", card);
    card.setOpen = function (open) {
      head.setAttribute("aria-expanded", String(open));
      card.classList.toggle("is-open", open);
      panel.classList.toggle("is-open", open);
    };
    head.addEventListener("click", function () { card.setOpen(head.getAttribute("aria-expanded") !== "true"); });
    return card;
  }

  function sourcesBlock(numbered, others, id, othersLabel) {
    var block = el('<section class="sources" aria-label="Sources"></section>');
    if (numbered.length) {
      block.appendChild(el('<p class="label">Sources</p>'));
      var list = el('<div class="src-list"></div>');
      numbered.forEach(function (o) { list.appendChild(sourceCard(o.src, id, o.n)); });
      block.appendChild(list);
    }
    if (others.length) {
      var more = el('<details class="more"><summary>' + ICON_RIGHT + esc(othersLabel) + ' · ' + others.length +
        ' passage' + (others.length > 1 ? 's' : '') + '</summary><div class="src-list"></div></details>');
      var l2 = $(".src-list", more);
      others.forEach(function (s) { l2.appendChild(sourceCard(s, id, 0)); });
      block.appendChild(more);
    }
    return block;
  }

  // Hovering a citation chip highlights its source card, and vice versa.
  function wireCitations(answerNode, turn) {
    answerNode.querySelectorAll(".cite").forEach(function (chip) {
      var target = function () { return document.getElementById(chip.getAttribute("href").slice(1)); };
      var hot = function (on) {
        var card = target(); if (card) card.classList.toggle("is-hot", on);
        turn.querySelectorAll('.cite[data-n="' + chip.dataset.n + '"]').forEach(function (c) { c.classList.toggle("is-hot", on); });
      };
      chip.addEventListener("mouseenter", function () { hot(true); });
      chip.addEventListener("mouseleave", function () { hot(false); });
      chip.addEventListener("focus", function () { hot(true); });
      chip.addEventListener("blur", function () { hot(false); });
      chip.addEventListener("click", function (e) {
        e.preventDefault();
        var card = target(); if (!card) return;
        if (card.setOpen) card.setOpen(true);          // clicking [1] opens source 1
        card.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "center" });
      });
    });
    setTimeout(function () {
      turn.querySelectorAll(".src[id]").forEach(function (card) {
        var n = card.id.split("-").pop();
        var chips = turn.querySelectorAll('.cite[data-n="' + n + '"]');
        card.addEventListener("mouseenter", function () { chips.forEach(function (c) { c.classList.add("is-hot"); }); });
        card.addEventListener("mouseleave", function () { chips.forEach(function (c) { c.classList.remove("is-hot"); }); });
      });
    }, 0);
  }

  // ----- side panels (Sources, About) --------------------------------------
  var scrim = $("#scrim"), openPanel = null, lastFocus = null;
  function showPanel(panel) {
    if (openPanel) hidePanel();
    lastFocus = document.activeElement;
    openPanel = panel;
    panel.hidden = false; scrim.hidden = false;
    requestAnimationFrame(function () { panel.classList.add("is-open"); scrim.classList.add("is-open"); });
    var close = $("[data-close]", panel); if (close) close.focus();
    if (panel.id === "sources-panel") loadDocuments();
  }
  function hidePanel() {
    if (!openPanel) return;
    var panel = openPanel; openPanel = null;
    panel.classList.remove("is-open"); scrim.classList.remove("is-open");
    setTimeout(function () { panel.hidden = true; scrim.hidden = true; }, 280);
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  document.querySelectorAll("[data-open]").forEach(function (btn) {
    btn.addEventListener("click", function () { showPanel(document.getElementById(btn.dataset.open)); });
  });
  document.querySelectorAll("[data-close]").forEach(function (btn) { btn.addEventListener("click", hidePanel); });
  scrim.addEventListener("click", hidePanel);
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && openPanel) hidePanel(); });

  var docsPromise = null;
  function loadDocuments() {
    if (!docsPromise) {
      docsPromise = fetch("/documents").then(function (r) { if (!r.ok) throw r; return r.json(); });
      docsPromise.then(renderDocuments, function () {
        $("#doc-list").innerHTML = '<li class="doc-loading">Couldn’t load the document list.</li>';
        docsPromise = null;
      });
    }
    return docsPromise;
  }
  function renderDocuments(docs) {
    $("#doc-count").textContent = docs.length;
    $("#doc-list").innerHTML = docs.map(function (d, i) {
      var url = safeUrl(d.url);
      return '<li><span class="doc-idx">' + String(i + 1).padStart(2, "0") + '</span>' +
        '<span class="doc-title">' + esc(d.title) + '</span>' +
        '<span class="doc-meta"><span>' + esc(d.law_number) + '</span>' + (d.date ? '<span>' + esc(d.date) + '</span>' : '') +
        (url ? '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">Official source ↗</a>' : '') + '</span></li>';
    }).join("");
  }
  loadDocuments().catch(function () {});          // also fills the "11 official documents" count

  refreshComposer();
  if (!coarse) input.focus();
})();
