/* =========================================================================
   app.js — the page's behaviour.

   Talks to the EXISTING backend only:
     POST /ask        {question}  ->  {answer, refused, refusal_reason, sources[], latency_ms, mode, model, disclaimer}
     GET  /documents              ->  the 11 documents in data/sources.csv (for Explore topics)

   Everything shown comes from those responses: no invented citations or metadata.
   Each question is answered on its own (the backend has no conversation memory),
   so the thread is simply a list of question/answer pairs on this page.
   ========================================================================= */
(function () {
  "use strict";

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var body = document.body;
  var hero = $("#hero"), thread = $("#thread"), stage = $("#stage");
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
    pill.addEventListener("click", function () { submit(pill.dataset.q || pill.textContent); });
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
        input.placeholder = "Ask another question";
        if (!reduceMotion) {
          var last = form.getBoundingClientRect();
          var dy = first.top - last.top;
          form.style.transition = "none";
          form.style.transform = "translateY(" + dy + "px)";
          form.getBoundingClientRect();                // apply before animating
          form.style.transition = "transform 480ms cubic-bezier(0.22, 0.61, 0.36, 1)";
          form.style.transform = "";
          setTimeout(function () { form.style.transition = ""; }, 520);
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
    body.classList.remove("is-chat"); body.classList.add("is-home");
    newBtn.hidden = true;
    input.placeholder = HOME_PLACEHOLDER;
    input.value = ""; refreshComposer();
    stage.scrollTop = 0;
    if (!coarse) input.focus();
  }
  newBtn.addEventListener("click", goHome);
  $("#brand").addEventListener("click", function () { if (body.classList.contains("is-chat")) goHome(); });
  $("#nav-home").addEventListener("click", function () { hidePanel(); if (body.classList.contains("is-chat")) goHome(); });

  // ----- asking ------------------------------------------------------------
  function setBusy(value) {
    busy = value;
    send.classList.toggle("is-busy", value);
    send.setAttribute("aria-label", value ? "Answering…" : "Ask");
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
        '<article class="turn is-new" id="turn-' + id + '">' +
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
    return '<div class="thinking" role="status"><span class="dots" aria-hidden="true"><i></i><i></i><i></i></span>' +
      'Reading the documents and writing an answer with sources</div>';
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
        '<p>Klaro covers 13th month pay, maternity and paternity leave, SSS, PhilHealth, Pag-IBIG and income tax. Try rephrasing, or check the agency’s official website.</p></div>'
      ));
      if (sources.length) frag.appendChild(sourcesBlock([], sources, id, "Passages that were checked"));
      frag.appendChild(metaLine(data));
      return frag;
    }

    // Number cited sources in the order the answer first mentions them.
    var order = citedOrder(data.answer, sources);
    var numbered = order.map(function (s, i) { return { src: s, n: i + 1 }; });
    var others = sources.filter(function (s) { return order.indexOf(s) === -1; });

    var answer = el('<div class="answer-body">' + renderMarkdown(data.answer, numbered, id) + '</div>');
    frag.appendChild(answer);
    frag.appendChild(metaLine(data));
    if (sources.length) frag.appendChild(sourcesBlock(numbered, others, id, "Other passages found"));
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
    var text = typeof ms === "number" ? "Answered in " + (ms / 1000).toFixed(1) + " seconds" : "";
    return el('<p class="meta">' + esc(text) + '</p>');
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
    // The row shows the document title, then the citation the backend returned,
    // e.g. "RA 11210, SEC. 5, pp. 11-12". Nothing here is invented.
    var loc = inner(s.cite) || ("Page " + s.page);
    var pid = "p-" + id + "-" + (n || ("m" + Math.random().toString(36).slice(2, 7)));
    var card = el(
      '<article class="src"' + (n ? ' id="src-' + id + '-' + n + '"' : '') + '>' +
        '<button type="button" class="src-head" aria-expanded="false" aria-controls="' + pid + '">' +
          '<span class="src-num"' + (n ? ' aria-label="Source ' + n + '">' + n : '>' + ICON_DOC) + '</span>' +
          '<span class="src-main"><span class="src-title">' + esc(s.title) + '</span>' +
            '<span class="src-loc">' + esc(loc) + '</span></span>' +
          '<span class="src-btn" aria-hidden="true">' + ICON_PLUS + '</span>' +
        '</button>' +
        '<div class="passage" id="' + pid + '" role="region"><div><div class="src-body">' +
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
      block.appendChild(el('<h3>Sources</h3>'));
      var list = el('<div class="src-list"></div>');
      numbered.forEach(function (o) { list.appendChild(sourceCard(o.src, id, o.n)); });
      block.appendChild(list);
    }
    if (others.length) {
      var more = el('<details class="more"><summary>' + ICON_RIGHT + esc(othersLabel) + ' (' + others.length + ')</summary><div class="src-list"></div></details>');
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

  // ----- side panels (Explore topics, About) -------------------------------
  var scrim = $("#scrim"), openPanel = null, lastFocus = null;
  function showPanel(panel) {
    if (openPanel) hidePanel();
    lastFocus = document.activeElement;
    openPanel = panel;
    panel.hidden = false; scrim.hidden = false;
    requestAnimationFrame(function () { panel.classList.add("is-open"); scrim.classList.add("is-open"); });
    var close = $("[data-close]", panel); if (close) close.focus();
    if (panel.id === "topics-panel") loadDocuments();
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

  // ----- Explore topics: what Klaro can answer, and the documents behind it ----
  // Example questions come from the verified test set (eval/testset.jsonl).
  var TOPICS = [
    { name: "13th month pay", docs: ["dole_labor_advisory_21_2026", "guidelines_13th_month_pay_1987"],
      qs: ["How is the minimum 13th month pay computed?", "May 13th month pay ba ang empleyadong nag-resign?"] },
    { name: "Maternity and paternity leave", docs: ["ra11210_maternity_leave_with_irr", "ra8187_paternity_leave"],
      qs: ["How many additional days of maternity leave does a solo parent get?", "Ilang araw ang paternity leave at para kanino ito?"] },
    { name: "SSS", docs: ["ra11199_irr", "sss_contribution_schedule_2025"],
      qs: ["What is the SSS contribution rate in 2025 and how is it split?", "What are the eligibility requirements for the SSS sickness benefit?"] },
    { name: "PhilHealth", docs: ["ra11223_universal_health_care", "ra11223_irr", "philhealth_premium_advisory_2025"],
      qs: ["What is the PhilHealth premium rate for 2025, and what are the income floor and ceiling?", "Who is covered by the National Health Insurance Program under the Universal Health Care Act?"] },
    { name: "Pag-IBIG", docs: ["pagibig_circular_460"],
      qs: ["What is the maximum fund salary for Pag-IBIG contributions starting February 2024?", "What is the Pag-IBIG contribution rate for an employee earning over P1,500 a month?"] },
    { name: "Income tax", docs: ["ra10963_train_law"],
      qs: ["Under the TRAIN Law, how much of the 13th month pay and other benefits is exempt from income tax?"] }
  ];

  function renderTopics(docs) {
    var byId = {};
    (docs || []).forEach(function (d) { byId[d.doc_id] = d; });
    var list = $("#topic-list");
    list.innerHTML = TOPICS.map(function (t) {
      return '<section class="topic"><h3>' + esc(t.name) + '</h3>' +
        '<div class="topic-qs">' + t.qs.map(function (q) { return '<button type="button" data-q="' + esc(q) + '">' + esc(q) + '</button>'; }).join("") + '</div>' +
        '<ul class="topic-docs">' + t.docs.map(function (id) {
          var d = byId[id]; if (!d) return "";
          var url = safeUrl(d.url);
          return '<li>' + (url ? '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + esc(d.title) + '</a>' : esc(d.title)) + '</li>';
        }).join("") + '</ul></section>';
    }).join("");
    list.querySelectorAll("[data-q]").forEach(function (b) {
      b.addEventListener("click", function () { hidePanel(); submit(b.dataset.q); });
    });
  }

  var docsPromise = null;
  function loadDocuments() {
    if (!docsPromise) {
      docsPromise = fetch("/documents").then(function (r) { if (!r.ok) throw r; return r.json(); });
      docsPromise.then(renderTopics, function () { renderTopics([]); docsPromise = null; });
    }
    return docsPromise;
  }
  renderTopics([]);                      // questions show at once; document titles fill in when loaded
  loadDocuments().catch(function () {});

  refreshComposer();
  if (!coarse) input.focus();
})();
