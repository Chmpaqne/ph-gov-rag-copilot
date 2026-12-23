/* =========================================================================
   archive.js — the "living digital archive" background.

   Small document symbols, citation fragments and index dots drift slowly
   across the page in loose clusters. Nearby items are joined by thin lines.
   Every few seconds one document is "retrieved": it gets a soft gold
   highlight and small dots travel to it along its connections.
   While a question is being answered (Archive.setBusy(true)), retrievals
   happen more often.

   Performance: one <canvas>, ~30 frames per second, no libraries.
   Pauses automatically when the tab is hidden (requestAnimationFrame does
   that). With "reduce motion" turned on, it draws one still frame.
   ========================================================================= */
(function () {
  "use strict";

  var canvas = document.getElementById("archive");
  if (!canvas || !canvas.getContext) return;
  var ctx = canvas.getContext("2d");

  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  var INK = "36,36,36", NAVY = "47,74,107", GOLD = "176,141,76";
  var FRAGMENTS = [
    "RA 11210 · SEC. 3", "RA 8187", "PD 851", "DOLE LA 21-2026", "RA 11199 · RULE 21",
    "RA 11223", "RA 10963 · SEC. 31", "IRR · RULE IV", "p. 26", "pp. 11–12", "§ 5(a)",
    "CIRC. 460", "SEC. 1", "RULE XI", "ADV. 2025-0002", "idx 0485", "p. 4", "RULE 25 · SEC 2"
  ];

  var W = 0, H = 0, dpr = 1, nodes = [], clusters = [], pulses = [], packets = [];
  var busy = false, lastFrame = 0, nextPulse = 0, running = false;

  function rand(a, b) { return a + Math.random() * (b - a); }
  function pick(list) { return list[(Math.random() * list.length) | 0]; }
  function gauss() { return (Math.random() + Math.random() + Math.random() - 1.5) / 1.5; }

  // ----- nodes -------------------------------------------------------------
  function spawnPoint() {
    // 70% inside a drifting cluster, 30% anywhere: gives "small clusters" of records
    if (Math.random() < 0.7 && clusters.length) {
      var c = pick(clusters);
      return { x: c.x + gauss() * c.r, y: c.y + gauss() * c.r };
    }
    return { x: rand(0, W), y: rand(0, H) };
  }

  function makeNode(now, startVisible) {
    var p = spawnPoint();
    var r = Math.random();
    var type = r < 0.5 ? "doc" : r < 0.75 ? "frag" : "dot";
    return {
      type: type, x: p.x, y: p.y,
      vx: rand(-4, 4), vy: rand(-3, 3),           // px per second: very slow
      wob: rand(0, Math.PI * 2),
      size: rand(0.85, 1.35),
      lines: 2 + ((Math.random() * 2) | 0),
      stacked: Math.random() < 0.3,
      text: type === "frag" ? pick(FRAGMENTS) : "",
      born: startVisible ? now - rand(2500, 20000) : now,
      life: rand(16000, 34000),                   // ms before it fades and respawns
      hot: 0                                      // 0..1 highlight from a retrieval
    };
  }

  function alphaOf(n, now) {
    var age = now - n.born, fade = 2200;
    if (age < fade) return age / fade;
    if (age > n.life - fade) return Math.max(0, (n.life - age) / fade);
    return 1;
  }

  // ----- setup / resize ----------------------------------------------------
  function setup() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    W = window.innerWidth; H = window.innerHeight;
    canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    var small = W < 640;
    var count = small ? 26 : Math.round(Math.min(90, (W * H) / 21000));
    clusters = [];
    for (var i = 0; i < (small ? 3 : 6); i++) {
      clusters.push({ x: rand(0.08, 0.92) * W, y: rand(0.1, 0.9) * H, r: rand(70, 150),
                      vx: rand(-2, 2), vy: rand(-1.5, 1.5) });
    }
    var now = performance.now();
    nodes = [];
    for (var j = 0; j < count; j++) nodes.push(makeNode(now, true));
    pulses = []; packets = [];
    nextPulse = now + 1200;
  }

  // ----- drawing -----------------------------------------------------------
  function roundRect(x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.lineTo(x + w - r, y); ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r); ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h); ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r); ctx.quadraticCurveTo(x, y, x + r, y);
  }

  function drawNode(n, a) {
    if (a <= 0) return;
    var hot = n.hot;
    if (n.type === "doc") {
      var w = 10 * n.size, h = 13 * n.size, x = n.x - w / 2, y = n.y - h / 2;
      if (n.stacked) {
        roundRect(x + 3, y - 3, w, h, 1.6);
        ctx.strokeStyle = "rgba(" + INK + "," + (0.12 * a) + ")"; ctx.lineWidth = 1; ctx.stroke();
      }
      roundRect(x, y, w, h, 1.6);
      ctx.fillStyle = hot > 0 ? "rgba(" + GOLD + "," + (0.16 * hot * a) + ")" : "rgba(250,250,248," + (0.9 * a) + ")";
      ctx.fill();
      ctx.strokeStyle = hot > 0 ? "rgba(" + GOLD + "," + ((0.3 + 0.5 * hot) * a) + ")" : "rgba(" + INK + "," + (0.3 * a) + ")";
      ctx.lineWidth = 1; ctx.stroke();
      ctx.beginPath();
      for (var i = 0; i < n.lines; i++) {
        var ly = y + 3.5 * n.size + i * 2.8 * n.size, lw = (i === n.lines - 1 ? 0.5 : 0.75) * (w - 4);
        ctx.moveTo(x + 2, ly); ctx.lineTo(x + 2 + lw, ly);
      }
      ctx.strokeStyle = "rgba(" + INK + "," + (0.22 * a) + ")"; ctx.stroke();
      if (hot > 0) {                                   // soft ring while being "retrieved"
        ctx.beginPath(); ctx.arc(n.x, n.y, 12 + 10 * (1 - hot), 0, Math.PI * 2);
        ctx.strokeStyle = "rgba(" + GOLD + "," + (0.35 * hot * a) + ")"; ctx.stroke();
      }
    } else if (n.type === "frag") {
      ctx.font = "10px 'Geist Mono', ui-monospace, monospace";
      ctx.fillStyle = hot > 0 ? "rgba(" + GOLD + "," + ((0.4 + 0.4 * hot) * a) + ")" : "rgba(" + INK + "," + (0.26 * a) + ")";
      ctx.fillText(n.text, n.x, n.y + 3);
    } else {
      ctx.beginPath(); ctx.arc(n.x, n.y, 1.4, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(" + NAVY + "," + (0.35 * a) + ")"; ctx.fill();
    }
  }

  function anchor(n) {                                 // where lines attach to a node
    return n.type === "frag" ? { x: n.x - 4, y: n.y } : { x: n.x, y: n.y };
  }

  function draw(now) {
    ctx.clearRect(0, 0, W, H);
    var D = W < 640 ? 110 : 150, D2 = D * D, alphas = new Array(nodes.length);
    for (var k = 0; k < nodes.length; k++) alphas[k] = alphaOf(nodes[k], now);

    // connections
    ctx.lineWidth = 1;
    for (var i = 0; i < nodes.length; i++) {
      var a = nodes[i];
      if (a.type === "frag" || alphas[i] <= 0) continue;
      for (var j = i + 1; j < nodes.length; j++) {
        var b = nodes[j];
        if (alphas[j] <= 0) continue;
        var dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy;
        if (d2 > D2) continue;
        var strength = (1 - Math.sqrt(d2) / D) * Math.min(alphas[i], alphas[j]);
        var glow = Math.max(a.hot, b.hot);
        ctx.strokeStyle = glow > 0
          ? "rgba(" + GOLD + "," + (strength * (0.12 + 0.3 * glow)) + ")"
          : "rgba(" + NAVY + "," + (strength * 0.13) + ")";
        var pa = anchor(a), pb = anchor(b);
        ctx.beginPath(); ctx.moveTo(pa.x, pa.y); ctx.lineTo(pb.x, pb.y); ctx.stroke();
      }
    }
    // packets travelling toward a retrieved document
    for (var p = 0; p < packets.length; p++) {
      var pk = packets[p], t = Math.min(1, (now - pk.start) / pk.dur);
      var e = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      var x = pk.from.x + (pk.to.x - pk.from.x) * e, y = pk.from.y + (pk.to.y - pk.from.y) * e;
      ctx.beginPath(); ctx.arc(x, y, 1.8, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(" + NAVY + "," + (0.6 * Math.sin(Math.PI * t)) + ")"; ctx.fill();
    }
    for (var n = 0; n < nodes.length; n++) drawNode(nodes[n], alphas[n]);
  }

  // ----- simulation --------------------------------------------------------
  function retrieve(now) {
    var docs = nodes.filter(function (n) { return n.type === "doc" && alphaOf(n, now) > 0.8; });
    if (!docs.length) return;
    var target = pick(docs);
    pulses.push({ node: target, start: now, dur: 2600 });
    var near = nodes
      .filter(function (n) { return n !== target && n.type !== "frag" && alphaOf(n, now) > 0.5; })
      .map(function (n) { return { n: n, d: Math.hypot(n.x - target.x, n.y - target.y) }; })
      .filter(function (o) { return o.d < 190; })
      .sort(function (p, q) { return p.d - q.d; })
      .slice(0, 3);
    near.forEach(function (o, i) {
      packets.push({ from: { x: o.n.x, y: o.n.y }, to: target, start: now + i * 140, dur: 1300 });
    });
  }

  function step(now, dt) {
    var s = dt / 1000;
    clusters.forEach(function (c) {
      c.x += c.vx * s; c.y += c.vy * s;
      if (c.x < 0 || c.x > W) c.vx *= -1;
      if (c.y < 0 || c.y > H) c.vy *= -1;
    });
    for (var i = 0; i < nodes.length; i++) {
      var n = nodes[i];
      n.wob += s * 0.4;
      n.x += (n.vx + Math.sin(n.wob) * 2) * s;
      n.y += (n.vy + Math.cos(n.wob * 0.8) * 1.5) * s;
      if (n.x < -40) n.x = W + 40; else if (n.x > W + 40) n.x = -40;
      if (n.y < -40) n.y = H + 40; else if (n.y > H + 40) n.y = -40;
      n.hot = 0;
      if (now - n.born > n.life) nodes[i] = makeNode(now, false);   // fade out -> respawn elsewhere
    }
    pulses = pulses.filter(function (p) {
      var t = (now - p.start) / p.dur;
      if (t >= 1) return false;
      p.node.hot = Math.max(p.node.hot, Math.sin(Math.PI * Math.min(1, t * 1.15)));
      return true;
    });
    packets = packets.filter(function (pk) { return now - pk.start < pk.dur; });
    if (now >= nextPulse) {
      retrieve(now);
      nextPulse = now + (busy ? rand(450, 800) : rand(2800, 4600));
    }
  }

  function frame(now) {
    if (!running) return;
    requestAnimationFrame(frame);
    var dt = now - lastFrame;
    if (dt < 32) return;                       // ~30 fps is plenty for slow ambient motion
    lastFrame = now;
    step(now, Math.min(dt, 100));
    draw(now);
  }

  function start() {
    setup();
    if (reduceMotion.matches) {                // still frame only
      running = false;
      var now = performance.now();
      nodes.forEach(function (n) { n.born = now - 5000; n.life = 1e9; });
      draw(now);
      return;
    }
    if (!running) { running = true; lastFrame = performance.now(); requestAnimationFrame(frame); }
  }

  var resizeTimer;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(start, 200);
  });
  if (reduceMotion.addEventListener) reduceMotion.addEventListener("change", function () { running = false; start(); });

  // Public hook: app.js calls Archive.setBusy(true) while an answer is being prepared.
  window.Archive = {
    setBusy: function (value) {
      busy = !!value;
      if (busy) nextPulse = Math.min(nextPulse, performance.now() + 150);
    }
  };

  // Wait for the mono font so fragments render in it from the first frame.
  if (document.fonts && document.fonts.load) {
    document.fonts.load("10px 'Geist Mono'").then(start, start);
  } else {
    start();
  }
})();
