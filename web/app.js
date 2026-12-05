/* Support Memory v4 — frontend. No build step, no CDN. All data comes
   from the FastAPI backend in src/app.py. Mode (live Meko vs local
   fallback) is always taken from the API response, never assumed. */
(function () {
  "use strict";

  var liveMode = false; // requested mode; the badge shows the ACTUAL mode from the API
  var queueSeq = 0;
  var graphNodes = {}; // id -> {x, y, node}

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function api(path, opts) {
    var url = path;
    if (liveMode) url += (path.indexOf("?") === -1 ? "?live=1" : "&live=1");
    return fetch(url, opts).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status + " on " + url);
      return r.json();
    });
  }

  function setModeBadge(mode, liveError) {
    var badge = document.getElementById("mode-badge");
    var note = document.getElementById("mode-note");
    if (mode === "live") {
      badge.className = "badge badge-live";
      badge.innerHTML = '<span class="dot"></span>Live Meko';
    } else {
      badge.className = "badge badge-offline";
      badge.innerHTML = '<span class="dot"></span>Offline · local fallback';
    }
    if (liveError) {
      note.hidden = false;
      note.textContent = "⚠ " + liveError;
    } else {
      note.hidden = true;
      note.textContent = "";
    }
  }

  /* ---------------- count-up + hero stats ---------------- */

  function countUp(el, target, suffix, duration) {
    if (!el) return;
    var start = null;
    var dur = duration || 1100;
    function frame(ts) {
      if (!start) start = ts;
      var p = Math.min(1, (ts - start) / dur);
      var eased = 1 - Math.pow(1 - p, 3);
      el.textContent = Math.round(target * eased) + suffix;
      if (p < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  function animateHeroStats(m) {
    countUp(document.getElementById("hs-reuse"), m ? m.reuse_percent : 67, "%", 1200);
    countUp(document.getElementById("hs-tokens"), m ? m.tokens_saved_percent : 92, "%", 1200);
    countUp(document.getElementById("hs-time"), m ? m.time_saved_minutes : 26, " min", 1200);
    document.querySelectorAll(".vs-animate").forEach(function (bar) {
      setTimeout(function () { bar.style.width = bar.getAttribute("data-w") + "%"; }, 350);
    });
  }

  /* ---------------- data loading ---------------- */

  function loadStatus() {
    return api("/api/status").then(function (s) {
      setModeBadge(s.mode, s.live_error);
      countUp(document.getElementById("hs-fixes"), s.validated_fix_count, "", 1200);
      return s;
    }).catch(function (e) { console.error(e); });
  }

  function loadTickets() {
    return api("/api/tickets").then(function (d) {
      setModeBadge(d.mode, d.live_error);
      var list = document.getElementById("ticket-list");
      list.innerHTML = "";
      d.tickets.forEach(function (t) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "ticket " + (t.validated_fix ? "validated" : "unvalidated");
        b.innerHTML =
          '<span class="t-meta"><span class="t-id">' + esc(t.ticket_id) + '</span>' +
          '<span>' + esc(t.category) + '</span><span>· ' + esc(t.channel) + '</span>' +
          '<span>· ' + esc(t.created) + '</span>' +
          (t.validated_fix ? '<span>✓ validated fix</span>' : '<span>draft only</span>') +
          '</span>' + esc(t.customer_issue);
        b.addEventListener("click", function () { resolveIssue(t.customer_issue, t.channel); });
        list.appendChild(b);
      });
    }).catch(function (e) { console.error(e); });
  }

  function loadMemory() {
    return api("/api/memory").then(function (d) {
      setModeBadge(d.mode, d.live_error);
      document.getElementById("memory-count").textContent = d.count + " validated fixes";
      var list = document.getElementById("memory-list");
      list.innerHTML = "";
      // Gentle stale-memory notes: a fix citing an old policy version
      // gets a soft "a little old — shall we double-check?" note, never an error banner.
      return api("/api/stale").then(function (st) {
        var staleById = {};
        (st.stale || []).forEach(function (s) { staleById[s.ticket_id] = s; });
        d.fixes.forEach(function (f) {
          var div = document.createElement("div");
          div.className = "mem";
          div.id = "mem-" + f.ticket_id;
          var stale = staleById[f.ticket_id];
          var note = stale
            ? '<div class="stale-note">这个有点旧啦 — ' + esc(stale.policy) + ' 从 v' + esc(stale.old_version) +
              ' 变成 v' + esc(stale.current_version) + ' 了，要不要确认一下再用？</div>'
            : "";
          div.innerHTML =
            '<div class="mem-head"><span class="mem-id">' + esc(f.ticket_id) + '</span>' +
            '<span class="mem-cat">' + esc(f.category) + '</span></div>' +
            '<p class="mem-issue">' + esc(f.issue) + '</p>' +
            '<p class="mem-fix">' + esc(f.fix) + '</p>' +
            '<div class="mem-src">Source: ' + esc(f.source) + ' · Validated by: ' + esc(f.validated_by || "—") + '</div>' + note;
          list.appendChild(div);
        });
      }).catch(function () {
        d.fixes.forEach(function (f) {
          var div = document.createElement("div");
          div.className = "mem";
          div.id = "mem-" + f.ticket_id;
          div.innerHTML =
            '<div class="mem-head"><span class="mem-id">' + esc(f.ticket_id) + '</span>' +
            '<span class="mem-cat">' + esc(f.category) + '</span></div>' +
            '<p class="mem-issue">' + esc(f.issue) + '</p>' +
            '<p class="mem-fix">' + esc(f.fix) + '</p>' +
            '<div class="mem-src">Source: ' + esc(f.source) + ' · Validated by: ' + esc(f.validated_by || "—") + '</div>';
          list.appendChild(div);
        });
      });
    }).catch(function (e) { console.error(e); });
  }

  function renderChart(m) {
    var max = Math.max(m.tokens_if_stuffed, 1);
    var w = 330, sentW = Math.max(4, Math.round(m.tokens_sent / max * w));
    var stuffedW = Math.max(4, Math.round(m.tokens_if_stuffed / max * w));
    document.getElementById("token-chart").innerHTML =
      '<h3>Tokens per 3-issue demo loop — with Meko vs stuffing full history (estimated)</h3>' +
      '<svg viewBox="0 0 560 86" role="img" aria-label="Token comparison chart">' +
      '<text class="bar-label" x="0" y="18">With Meko</text>' +
      '<rect class="bar" x="110" y="6" width="4" height="18" rx="9" fill="#8fce9e" data-w="' + sentW + '"/>' +
      '<text class="bar-value" x="' + (118 + sentW) + '" y="20">' + m.tokens_sent + '</text>' +
      '<text class="bar-label" x="0" y="52">Stuffing all</text>' +
      '<rect class="bar" x="110" y="40" width="4" height="18" rx="9" fill="#ffb59e" data-w="' + stuffedW + '"/>' +
      '<text class="bar-value" x="' + (118 + stuffedW) + '" y="54">' + m.tokens_if_stuffed + '</text>' +
      '<text class="bar-label" x="0" y="80">Saved: ' + m.tokens_saved + ' tokens (' + m.tokens_saved_percent + '% fewer)</text>' +
      '</svg>';
    setTimeout(function () {
      document.querySelectorAll("#token-chart .bar").forEach(function (r) {
        r.setAttribute("width", r.getAttribute("data-w"));
      });
    }, 80);
  }

  function loadMetrics() {
    return api("/api/metrics").then(function (m) {
      setModeBadge(m.mode, m.live_error);
      var cards = document.getElementById("metric-cards");
      cards.innerHTML =
        metricCard(m.reuse_rate + " <span style='font-size:15px'>(" + m.reuse_percent + "%)</span>", "reuse rate — issues solved from memory", true) +
        metricCard(m.tokens_saved.toLocaleString("en-US"), "tokens saved vs stuffing history (" + m.tokens_saved_percent + "% fewer)", true) +
        metricCard("~" + m.time_saved_minutes + " min", "saved per demo loop (seed baselines)", false) +
        metricCard(m.validated_fix_count + " / " + m.total_records, "validated fixes / total records", false);
      renderChart(m);
      animateHeroStats(m);
      document.getElementById("metrics-note").textContent =
        "Computed from a built-in 3-issue demo run. Token counts are estimated (1 token ≈ 4 chars).";
    }).catch(function (e) { console.error(e); });
  }

  function metricCard(value, label, green) {
    return '<div class="metric"><div class="m-value' + (green ? " green" : "") + '">' + value + '</div>' +
      '<div class="m-label">' + esc(label) + '</div></div>';
  }

  /* ---------------- interactive memory graph (SVG) ---------------- */

  var NODE_COLORS = { memory: "#8fce9e", fix: "#8fce9e", agent: "#b7a6ff", ticket: "#ffcf5c", validator: "#d8c9bd", person: "#d8c9bd" };
  var NODE_R = { memory: 15, fix: 15, agent: 13, ticket: 11, validator: 10, person: 10 };

  function graphNodeColor(n) { return NODE_COLORS[n.type] || "#94a3b8"; }
  function graphNodeLabel(n) {
    if (n.type === "agent") return (n.label || n.id).replace(/^./, function (c) { return c.toUpperCase(); });
    if (n.type === "memory" || n.type === "fix") return (n.id || "").split(":").pop();
    if (n.type === "person" || n.type === "validator") return (n.label || n.id).split(":").pop();
    return n.label || n.id;
  }

  function renderGraphSvg(nodes, edges) {
    var svg = document.getElementById("graph-svg");
    var W = 640, H = 460, cx = W / 2, cy = H / 2;
    graphNodes = {};
    // Column layout (v5): tickets on the left, validated fixes in the
    // middle, agents on the right, validators along the bottom. Columns
    // keep every label on its own row — no more radial pile-ups where
    // Ticket T-003 sat on top of validator Y. Chen.
    var COL_X = { ticket: 92, memory: 320, fix: 320, agent: 548, validator: 320, person: 320 };
    var sorted = nodes.slice().sort(function (a, b) {
      return String(a.id).localeCompare(String(b.id));
    });
    var counts = {};
    var byType = {};
    nodes.forEach(function (n) { (byType[n.type] = byType[n.type] || []).push(n); });
    Object.keys(byType).forEach(function (type) {
      var group = byType[type].slice().sort(function (a, b) { return String(a.id).localeCompare(String(b.id)); });
      var isBottom = type === "validator" || type === "person";
      group.forEach(function (n, idx) {
        var x, y;
        if (isBottom) {
          x = 200 + idx * 240;
          y = H - 26;
        } else {
          x = COL_X[type] || 320;
          var span = 300, top = 66;
          y = group.length === 1 ? cy : top + idx * (span / Math.max(1, group.length - 1));
        }
        graphNodes[n.id] = { x: x, y: y, node: n, labelDy: isBottom ? -54 : 0 };
        counts[n.type] = (counts[n.type] || 0) + 1;
      });
    });

    var html = "";
    edges.forEach(function (e, i) {
      var a = graphNodes[e.from], b = graphNodes[e.to];
      if (!a || !b) return;
      // Gentle curve: control point pushed sideways from the midpoint.
      var mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
      var dx = b.x - a.x, dy = b.y - a.y, len = Math.max(1, Math.sqrt(dx * dx + dy * dy));
      var cxp = mx - dy / len * 16, cyp = my + dx / len * 16;
      html += '<path class="g-edge" data-i="' + i + '" data-from="' + esc(e.from) + '" data-to="' + esc(e.to) +
        '" d="M ' + a.x + ' ' + a.y + ' Q ' + cxp + ' ' + cyp + ' ' + b.x + ' ' + b.y + '">' +
        '<title>' + esc(e.relation) + (e.evidence ? ' — evidence: ' + e.evidence : '') + '</title></path>';
    });
    nodes.forEach(function (n) {
      var p = graphNodes[n.id];
      if (!p) return;
      var r = NODE_R[n.type] || 11;
      var dy = p.labelDy || 0;
      html += '<g class="g-node" data-id="' + esc(n.id) + '" transform="translate(' + p.x + ',' + p.y + ')">' +
        '<circle r="24" fill="transparent" stroke="none"/>' +
        '<circle r="' + r + '" fill="' + graphNodeColor(n) + '" fill-opacity=".45" stroke="' + graphNodeColor(n) + '" stroke-width="2"/>' +
        '<circle r="4.5" fill="#4a3b32" opacity=".55"/>' +
        '<text class="g-label" y="' + (r + 15 + dy) + '" text-anchor="middle">' + esc(graphNodeLabel(n)) + '</text>' +
        '<text class="g-sub" y="' + (r + 28 + dy) + '" text-anchor="middle">' + esc(n.type) + '</text>' +
        '</g>';
    });
    svg.innerHTML = html;

    function setDetail(n) {
      var detail = document.getElementById("graph-detail");
      var links = edges.filter(function (e) { return e.from === n.id || e.to === n.id; });
      var desc = links.map(function (e) {
        var other = e.from === n.id ? e.to : e.from;
        var label = graphNodes[other] ? graphNodeLabel(graphNodes[other].node) : other;
        return esc(e.relation) + " <b>" + esc(label) + "</b>" + (e.evidence ? " (" + esc(e.evidence) + ")" : "");
      }).join(" · ");
      detail.innerHTML = "<b>" + esc(graphNodeLabel(n)) + "</b> · " + esc(n.type) +
        (n.description ? " — " + esc(n.description) : "") +
        (desc ? "<br>" + desc : "");
    }
    function light(id) {
      svg.querySelectorAll(".g-edge").forEach(function (line) {
        var on = !id || line.getAttribute("data-from") === id || line.getAttribute("data-to") === id;
        line.classList.toggle("lit", !!id && on);
        line.classList.toggle("dim", !!id && !on);
      });
      svg.querySelectorAll(".g-node").forEach(function (g) {
        var on = !id || g.getAttribute("data-id") === id ||
          edges.some(function (e) {
            return (e.from === id && e.to === g.getAttribute("data-id")) ||
              (e.to === id && e.from === g.getAttribute("data-id"));
          });
        g.classList.toggle("dim", !!id && !on);
        g.classList.toggle("active", !!id && g.getAttribute("data-id") === id);
      });
    }
    svg.querySelectorAll(".g-node").forEach(function (g) {
      var id = g.getAttribute("data-id");
      g.addEventListener("mouseenter", function () { light(id); setDetail(graphNodes[id].node); });
      g.addEventListener("mouseleave", function () { light(null); });
      g.addEventListener("click", function () { light(id); setDetail(graphNodes[id].node); });
    });
    svg._light = light;
  }

  function highlightFix(ticketId) {
    var svg = document.getElementById("graph-svg");
    if (svg && svg._light) svg._light("fix:" + ticketId);
    var mem = document.getElementById("mem-" + ticketId);
    if (mem) {
      mem.classList.remove("pulse");
      void mem.offsetWidth; // restart the animation
      mem.classList.add("pulse");
      mem.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
    setTimeout(function () { if (svg && svg._light) svg._light(null); }, 2600);
  }

  function loadGraph() {
    return api("/api/graph").then(function (g) {
      setModeBadge(g.mode, g.live_error);
      if (g.nodes && g.edges) renderGraphSvg(g.nodes, g.edges);
      var tl = document.getElementById("timeline");
      tl.innerHTML = "";
      (g.timeline || []).forEach(function (ev) {
        var div = document.createElement("div");
        div.className = "tl-item" + (ev.kind === "learned" ? " learned" : "");
        div.innerHTML = '<span class="tl-date">' + esc(ev.date) + '</span><span class="tl-event">' + esc(ev.event) + '</span>';
        tl.appendChild(div);
      });
    }).catch(function (e) { console.error(e); });
  }

  function nodeLabel(id) {
    if (id.indexOf("agent:") === 0) return id.slice(6).replace(/^./, function (c) { return c.toUpperCase(); });
    if (id.indexOf("validator:") === 0) return "validator";
    return id.split(":")[1] || id;
  }

  function refreshAll() {
    return Promise.all([loadStatus(), loadTickets(), loadMemory(), loadMetrics(), loadGraph()]);
  }

  /* ---------------- agent activity ---------------- */

  function sleep(ms) { return new Promise(function (res) { setTimeout(res, ms); }); }

  function stepEl(agent, title, bodyHtml, extraClass) {
    var div = document.createElement("div");
    div.className = "step" + (extraClass ? " " + extraClass : "");
    div.innerHTML = '<div class="step-head"><span class="step-agent agent-' + agent + '">' + agent + '</span>' +
      '<span class="step-title">' + esc(title) + '</span></div>' + bodyHtml;
    return div;
  }

  function renderResolution(activity, res, stepLabel) {
    var label = stepLabel ? '<div class="demo-step-label">' + esc(stepLabel) + '</div>' : "";
    var triageBody = "<p class='step-issue'>“" + esc(res.issue) + "”</p>" +
      (res.hit
        ? "<p class='step-answer'>Momo 记得！Found validated fix <b>" + esc(res.hit.ticket_id) + "</b> (score " + res.hit.score + ").</p>"
        : "<p class='step-answer'>No validated fix found — this is a new issue, let's learn it together.</p>");
    activity.appendChild(stepEl("triage", "Triage — searched Meko first", label + triageBody));

    var verdict = res.reused
      ? '<span class="verdict-reuse">✓ 我记得这个！Reused a validated fix — no re-diagnosis</span>'
      : '<span class="verdict-draft">✎ 新问题 — draft only, needs a human to check it first</span>';
    var prov = res.hit
      ? '<div class="provenance"><span class="prov-chip remember">我记得这个！</span><span class="prov-chip score">score <b>' + esc(res.hit.score) + '</b></span>' +
        '<span class="prov-chip">source ticket <b>' + esc(res.hit.ticket_id) + '</b></span>' +
        '<span class="prov-chip">validated by <b>' + esc(res.hit.validated_by || "—") + '</b></span>' +
        '<span class="prov-chip">source <b>' + esc(res.hit.source) + '</b></span></div>'
      : "";
    var trace = res.trace_steps
      ? "<ol>" + res.trace_steps.map(function (s) { return "<li>" + esc(s) + "</li>"; }).join("") + "</ol>" : "";
    var tokens = "<div class='token-line'>Tokens sent: <b>" + res.tokens_sent + "</b> (vs " + res.tokens_if_stuffed +
      " if full history stuffed) · saved <b>" + res.tokens_saved + "</b> · " + res.elapsed_seconds + "s</div>";
    activity.appendChild(stepEl("resolver", "Resolver", verdict + "<p class='step-answer'>" + esc(res.answer) + "</p>" + prov + trace + tokens, res.reused ? "hit" : ""));
    if (res.reused && res.hit) setTimeout(function () { highlightFix(res.hit.ticket_id); }, 350);
  }

  function clearActivity() {
    document.getElementById("activity").innerHTML = "";
  }

  function resolveIssue(issue, channel) {
    clearActivity();
    var activity = document.getElementById("activity");
    var waiting = stepEl("triage", "Triage — searching Meko…", "<p class='step-issue'>“" + esc(issue) + "”</p>");
    activity.appendChild(waiting);
    return api("/api/resolve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ issue: issue, channel: channel || "chat" })
    }).then(function (res) {
      setModeBadge(res.mode, res.live_error);
      waiting.remove();
      renderResolution(activity, res, null);
      if (!res.reused) addToQueue(res);
      return res;
    }).catch(function (e) {
      waiting.remove();
      activity.appendChild(stepEl("triage", "Error", "<p class='step-answer'>" + esc(e.message) + "</p>"));
    });
  }

  /* ---------------- review queue ---------------- */

  var CATEGORIES = ["promo_code_not_applying", "refund_damaged_item", "delivery_delayed",
    "payment_failed", "wrong_size_exchange", "order_tracking", "return_label",
    "address_change", "duplicate_charge", "missing_item", "warranty", "account_login", "general"];

  function guessCategory(issue) {
    var low = issue.toLowerCase();
    if (/promo|code|discount|welcome/.test(low)) return "promo_code_not_applying";
    if (/refund|damaged|crack/.test(low)) return "refund_damaged_item";
    if (/deliver|delay|stuck|sorting/.test(low)) return "delivery_delayed";
    if (/payment|card|charged|charge/.test(low)) return "payment_failed";
    if (/size|exchange|small|large/.test(low)) return "wrong_size_exchange";
    return "general";
  }

  function addToQueue(res) {
    var queue = document.getElementById("review-queue");
    var empty = queue.querySelector(".queue-empty");
    if (empty) empty.remove();
    queueSeq += 1;
    var id = "q" + queueSeq;
    var item = document.createElement("div");
    item.className = "review-item";
    item.id = id;
    var cat = guessCategory(res.issue);
    var options = CATEGORIES.map(function (c) {
      return '<option value="' + c + '"' + (c === cat ? " selected" : "") + ">" + c + "</option>";
    }).join("");
    item.innerHTML =
      '<p class="r-issue"><b>New issue:</b> ' + esc(res.issue) + '</p>' +
      '<p class="r-note">Resolver draft (unvalidated — not in Meko yet):</p>' +
      '<textarea aria-label="Corrected fix">' + esc(res.answer.replace(/^Draft: /, "")) + '</textarea>' +
      '<div class="r-row">' +
      '<select aria-label="Category">' + options + '</select>' +
      '<button type="button" class="btn-save">Approve &amp; save to Meko</button>' +
      '<span class="r-note">Saving writes a validated fix to the shared datapack.</span>' +
      '</div>';
    queue.prepend(item);
    updateQueueCount();

    item.querySelector(".btn-save").addEventListener("click", function () {
      var btn = this;
      btn.disabled = true;
      btn.textContent = "Saving…";
      var corrected = item.querySelector("textarea").value.trim();
      var category = item.querySelector("select").value;
      api("/api/review", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          issue: res.issue, draft: res.answer,
          corrected_fix: corrected, category: category
        })
      }).then(function (saved) {
        setModeBadge(saved.mode, saved.live_error);
        item.classList.add("saved");
        item.querySelector(".r-row").innerHTML =
          '<span class="r-note">✓ Saved as <b>' + esc(saved.saved.ticket_id) + '</b> — validated fix, now in shared memory.</span>';
        loadMemory(); loadMetrics(); loadGraph();
      }).catch(function (e) {
        btn.disabled = false;
        btn.textContent = "Approve & save to Meko";
        item.querySelector(".r-note").textContent = "Save failed: " + e.message;
      });
    });
  }

  function updateQueueCount() {
    var n = document.querySelectorAll("#review-queue .review-item:not(.saved)").length;
    document.getElementById("queue-count").textContent = n ? n + " awaiting review" : "";
  }

  /* ---------------- demo ---------------- */

  function runDemo() {
    var btn = document.getElementById("run-demo");
    btn.disabled = true;
    btn.textContent = "Running demo…";
    clearActivity();
    var activity = document.getElementById("activity");
    api("/api/run-demo", { method: "POST" }).then(function (d) {
      setModeBadge(d.mode, d.live_error);
      var chain = Promise.resolve();
      d.steps.forEach(function (step) {
        chain = chain.then(function () {
          var label = "Demo step " + step.step + " of 4 — " + step.title;
          if (step.kind === "reuse") {
            activity.appendChild(stepEl("resolver", "Resolver — reused from memory",
              '<div class="demo-step-label">' + esc(label) + '</div>' +
              "<p class='step-answer'>Same validated fix <b>" + esc(step.hit.ticket_id) + "</b> — cited, not re-diagnosed.</p>" +
              "<div class='token-line'>Tokens sent: <b>" + step.tokens_sent + "</b> (vs " + step.tokens_if_stuffed + " stuffed)</div>", "hit"));
            if (step.hit) setTimeout(function () { highlightFix(step.hit.ticket_id); }, 350);
          } else if (step.kind === "learn") {
            renderResolution(activity, step, label);
            activity.appendChild(stepEl("reviewer", "Reviewer — human correction saved",
              "<p class='step-answer'>" + esc(step.corrected_fix) + "</p>" +
              "<div class='provenance'><span class='prov-chip'>saved as <b>" + esc(step.saved_record.ticket_id) + "</b></span>" +
              "<span class='prov-chip'>validated by <b>" + esc(step.saved_record.validated_by) + "</b></span></div>"));
          } else {
            renderResolution(activity, step, label);
          }
          return sleep(650);
        });
      });
      return chain.then(function () {
        loadMemory(); loadMetrics(); loadGraph();
      });
    }).catch(function (e) {
      activity.appendChild(stepEl("triage", "Demo failed", "<p class='step-answer'>" + esc(e.message) + "</p>"));
    }).finally(function () {
      btn.disabled = false;
      btn.textContent = "▶ Run the 4-step demo";
    });
  }

  /* ---------------- wiring ---------------- */

  document.getElementById("run-demo").addEventListener("click", runDemo);

  document.getElementById("compose").addEventListener("submit", function (e) {
    e.preventDefault();
    var issue = document.getElementById("issue-input").value.trim();
    if (!issue) return;
    resolveIssue(issue, document.getElementById("channel-input").value);
  });

  document.querySelectorAll(".chip").forEach(function (chip) {
    chip.addEventListener("click", function () {
      resolveIssue(chip.getAttribute("data-issue"), "chat");
    });
  });

  function setMode(wantLive) {
    liveMode = wantLive;
    document.getElementById("mode-live").classList.toggle("active", wantLive);
    document.getElementById("mode-offline").classList.toggle("active", !wantLive);
    refreshAll();
  }
  document.getElementById("mode-live").addEventListener("click", function () { setMode(true); });
  document.getElementById("mode-offline").addEventListener("click", function () { setMode(false); });

  refreshAll();
})();
