const $ = (id) => document.getElementById(id);

const state = {
  view: "overview",
  project: null,
  files: [],
  graph: null,
  insights: null,
  report: "",
  reportRaw: false,
  roleByPath: {},
  currentFile: null,
  fileInsights: null,
  graphQuery: "",
  graphLanguage: "all",
  fileQuery: "",
  fileFilter: "all",
  fileSort: "path",
  symbols: [],
  symbolFiles: [],
  activeDetail: null,
  detailQuery: "",
  focusNodeId: null,
};

const LANG_COLORS = ["#a78bfa", "#67e8f9", "#f0abfc", "#6ee7b7", "#fbbf24", "#fb7185", "#94a3b8"];
const VIEW_LABELS = {
  overview: "Overview",
  architecture: "Architecture map",
  files: "File explorer",
  intelligence: "Intelligence",
  report: "Technical brief",
};

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function num(value) {
  return Number(value || 0).toLocaleString();
}

function pct(value, digits = 1) {
  return `${(Number(value || 0) * 100).toFixed(digits)}%`;
}

function toast(message) {
  const el = $("toast");
  el.textContent = message;
  el.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.classList.remove("show"), 3000);
}

async function api(url, options) {
  const response = await fetch(url, options);
  const text = await response.text();
  let data;
  try { data = JSON.parse(text); } catch { data = text; }
  if (!response.ok) throw new Error(data?.detail || data || "Request failed");
  return data;
}

function setView(view) {
  if (!state.project && view !== "overview") {
    toast("Analyze a project first.");
    return;
  }
  state.view = view;
  document.querySelectorAll(".view").forEach((el) => el.classList.add("hidden"));
  const target = $("view-" + view);
  if (target) target.classList.remove("hidden");
  $("crumb-current").textContent = VIEW_LABELS[view] || "Overview";
  document.querySelectorAll(".nav-item").forEach((el) => {
    el.classList.toggle("active", el.dataset.view === view);
  });

  if (view === "overview") renderGraph("mini-graph", true, false);
  if (view === "architecture") renderArchitecture();
  if (view === "files") renderFileList();
  if (view === "intelligence") renderIntelligence();
  if (view === "report") renderReport();
}

async function loadRecent(activeId) {
  try {
    const items = await api("/api/projects");
    $("recent-projects").innerHTML = items.length
      ? items.map((p) => `<div class="recent-project ${p.id === activeId ? "active" : ""}" data-id="${esc(p.id)}" title="${esc(p.name)}"><i>◈</i>${esc(p.name)}</div>`).join("")
      : '<div class="muted small">No analyses yet.</div>';
    document.querySelectorAll(".recent-project").forEach((el) => {
      el.onclick = () => loadProject(el.dataset.id);
    });
  } catch { /* non-critical */ }
}

async function upload(file) {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".zip")) return toast("Please choose a ZIP archive.");
  const progress = $("upload-progress");
  const bar = progress.querySelector(".progress-bar");
  progress.style.display = "block";
  bar.style.width = "35%";
  const form = new FormData();
  form.append("file", file);
  try {
    const result = await api("/api/projects/upload", { method: "POST", body: form });
    bar.style.width = "100%";
    toast("Project analyzed successfully ✨");
    await loadProject(result.id);
  } catch (error) {
    toast(error.message);
  } finally {
    setTimeout(() => {
      progress.style.display = "none";
      bar.style.width = "0";
      $("zip-input").value = "";
    }, 650);
  }
}

async function loadProject(id) {
  try {
    const [project, graph, files, insights, symbols] = await Promise.all([
      api(`/api/projects/${id}`),
      api(`/api/projects/${id}/graph`),
      api(`/api/projects/${id}/files`),
      api(`/api/projects/${id}/insights`),
      api(`/api/projects/${id}/symbols`).catch(() => ({ symbols: [], files: [] })),
    ]);

    state.project = project;
    state.graph = graph;
    state.files = files;
    state.insights = insights;
    state.symbols = symbols.symbols || [];
    state.symbolFiles = symbols.files || files;
    state.roleByPath = {};
    (insights.classifications || []).forEach((c) => { state.roleByPath[c.path] = c.label; });
    state.currentFile = null;
    state.fileInsights = null;
    state.report = "";
    state.reportRaw = false;
    state.graphQuery = "";
    state.graphLanguage = "all";
    state.focusNodeId = null;
    state.activeDetail = null;
    state.detailQuery = "";

    $("empty-state").classList.add("hidden");
    $("workspace").classList.remove("hidden");
    $("project-label").textContent = project.name.toUpperCase();
    const summary = insights.summary || {};
    $("project-meta").textContent = `${num(project.file_count)} files · ${num(project.function_count)} functions · ${insights.health_score ?? "—"}/100 health`;

    renderOverview();
    buildGraphLanguageOptions();
    renderFileList();
    await loadRecent(id);
    setView(state.view === "overview" ? "overview" : state.view);
  } catch (error) {
    toast(error.message);
  }
}

/* ---------------- OVERVIEW ---------------- */

function renderOverview() {
  const p = state.project;
  const insights = state.insights || {};
  const s = insights.summary || {};

  const kpis = [
    { key: "files", label: "FILES INDEXED", value: p.file_count, foot: "supported source files", icon: "▤", accent: "#a78bfa" },
    { key: "functions", label: "FUNCTIONS", value: p.function_count, foot: "detected code blocks", icon: "ƒ", accent: "#67e8f9" },
    { key: "classes", label: "CLASSES", value: p.class_count, foot: "type definitions", icon: "◇", accent: "#f0abfc" },
    { key: "imports", label: "IMPORT LINKS", value: p.edge_count, foot: "static relationships", icon: "⌘", accent: "#6ee7b7" },
    { key: "lines", label: "LINES OF CODE", value: num(s.total_lines), foot: `avg ${s.avg_lines_per_file ?? 0} per file`, icon: "≡", accent: "#fbbf24" },
    { key: "health", label: "HEALTH INDEX", value: insights.health_score ?? "—", foot: "heuristic composite", icon: "◎", accent: "#a78bfa" },
  ];
  $("kpi-grid").innerHTML = kpis.map((k) => `
    <button type="button" class="kpi-card ${state.activeDetail === k.key ? "active" : ""}" data-detail="${k.key}" style="--accent:${k.accent}" aria-label="Show details for ${esc(k.label.toLowerCase())}">
      <div class="kpi-top">${esc(k.label)}<span>${esc(k.icon)}</span></div>
      <div class="kpi-value">${esc(k.value)}</div>
      <div class="kpi-foot">${esc(k.foot)}<em>details →</em></div>
    </button>`).join("");
  document.querySelectorAll(".kpi-card").forEach((el) => {
    el.onclick = () => toggleKpiDetail(el.dataset.detail);
  });

  const score = Number(insights.health_score || 0);
  $("health-ring").style.setProperty("--score", score);
  $("health-score").textContent = score;
  $("health-details").innerHTML = (insights.quality_checks || []).slice(0, 4).map((c) => `
    <div class="health-row">
      <span>${esc(c.name)}</span>
      <div class="health-track"><div class="health-fill" style="width:${Math.max(2, Math.min(100, Number(c.score || 0)))}%"></div></div>
      <b>${esc(Math.round(c.score))}</b>
    </div>`).join("");

  renderDonut(p.languages || {});
  $("architecture-list").innerHTML = (p.architecture || []).length
    ? p.architecture.map((a, i) => `<div class="arch-chip"><i style="background:${LANG_COLORS[i % LANG_COLORS.length]}"></i>${esc(a.name)} <b>${esc(a.files)}</b></div>`).join("")
    : '<span class="empty-mini">No strong folder-pattern hints detected.</span>';

  const signals = [
    { label: "ANOMALIES", value: s.flagged_files ?? 0, warn: (s.flagged_files || 0) > 0 },
    { label: "DUPLICATES", value: s.duplicate_groups ?? 0, warn: (s.duplicate_groups || 0) > 0 },
    { label: "ORPHAN FILES", value: s.orphan_files ?? 0, warn: (s.orphan_files || 0) > 0 },
    { label: "AVG COMPLEXITY", value: s.avg_complexity ?? 0, warn: (s.avg_complexity || 0) >= 45 },
    { label: "COMMENT SIGNAL", value: pct(s.comment_ratio, 1), warn: (s.comment_ratio || 0) < 0.08 },
    { label: "AVG LINE LENGTH", value: s.avg_line_length ?? 0, warn: (s.avg_line_length || 0) > 100 },
  ];
  $("signal-grid").innerHTML = signals.map((x) => `
    <div class="signal"><span>${esc(x.label)}</span><b class="${x.warn ? "warn" : "good"}">${esc(x.value)}</b></div>`).join("");

  renderGraph("mini-graph", true, false);
  if (state.activeDetail) renderKpiDetail();
  else $("kpi-detail").classList.add("hidden");
}

const DETAIL_META = {
  files: { eyebrow: "SOURCE INDEX", title: "Files indexed", unit: "file(s)", searchable: true },
  functions: { eyebrow: "SYMBOL INDEX", title: "Detected functions", unit: "function(s)", searchable: true },
  classes: { eyebrow: "SYMBOL INDEX", title: "Detected classes", unit: "class(es)", searchable: true },
  imports: { eyebrow: "RELATIONSHIP LEDGER", title: "Import links", unit: "link(s)", searchable: true },
  lines: { eyebrow: "SIZE DISTRIBUTION", title: "Lines by file", unit: "file(s)", searchable: true },
  health: { eyebrow: "EXPLAINABLE CHECKS", title: "Health signals", unit: "check(s)", searchable: false },
};

function toggleKpiDetail(key) {
  state.activeDetail = state.activeDetail === key ? null : key;
  state.detailQuery = "";
  document.querySelectorAll(".kpi-card").forEach((el) => el.classList.toggle("active", el.dataset.detail === state.activeDetail));
  if (!state.activeDetail) {
    $("kpi-detail").classList.add("hidden");
    return;
  }
  renderKpiDetail();
}

function buildDetailRows(kind) {
  const q = state.detailQuery.trim().toLowerCase();
  const matches = (...values) => !q || values.some((v) => String(v ?? "").toLowerCase().includes(q));
  const roleFor = (path) => state.roleByPath[path] || "unknown";

  if (kind === "files") {
    return state.symbolFiles.map((f, i) => ({
      index: i + 1, title: f.path,
      meta: `${f.language} · ${f.lines ?? 0} lines · ${f.functions}ƒ · ${f.classes}◇`,
      badge: roleFor(f.path), fileId: f.id,
    })).filter((r) => matches(r.title, r.meta, r.badge));
  }
  if (kind === "functions" || kind === "classes") {
    return state.symbols.filter((s) => s.kind === (kind === "functions" ? "function" : "class"))
      .map((s, i) => ({
        index: i + 1, title: s.name,
        meta: `${s.path}${s.line ? ` · line ${s.line}` : " · line unknown"}`,
        badge: s.language, fileId: s.file_id, name: s.name, line: s.line,
      })).filter((r) => matches(r.title, r.meta, r.badge));
  }
  if (kind === "imports") {
    const byId = {};
    (state.graph?.nodes || []).forEach((n) => { byId[String(n.id)] = n.path; });
    return (state.graph?.edges || []).map((e, i) => ({
      index: i + 1, title: `${byId[String(e.source)] || e.source} → ${byId[String(e.target)] || e.target}`,
      meta: "resolvable local import hint", badge: "imports", fileId: e.source,
    })).filter((r) => matches(r.title, r.meta));
  }
  if (kind === "lines") {
    const hotByPath = {};
    (state.insights?.hotspots || []).forEach((h) => { hotByPath[h.path] = h; });
    return [...state.symbolFiles].sort((a, b) => (b.lines || 0) - (a.lines || 0)).map((f, i) => ({
      index: i + 1, title: f.path,
      meta: `${f.lines ?? 0} lines · avg line length ${state.insights?.summary?.avg_line_length ?? "—"} · complexity ${hotByPath[f.path]?.score ?? "—"}`,
      badge: `${f.lines ?? 0}L`, fileId: f.id,
    })).filter((r) => matches(r.title, r.meta, r.badge));
  }
  return (state.insights?.quality_checks || []).map((c, i) => ({
    index: i + 1, title: c.name, meta: c.detail, badge: c.status, status: c.status,
  })).filter((r) => matches(r.title, r.meta, r.badge));
}

function renderKpiDetail() {
  const kind = state.activeDetail;
  if (!kind) return;
  const meta = DETAIL_META[kind];
  const rows = buildDetailRows(kind);
  const panel = $("kpi-detail");

  $("detail-eyebrow").textContent = meta.eyebrow;
  $("detail-title").textContent = meta.title;
  $("detail-subtitle").textContent = `${rows.length} ${meta.unit}${state.detailQuery ? ` matching “${state.detailQuery}”` : " in this analysis"} · click a row to open it`;
  const search = $("detail-search");
  search.classList.toggle("hidden", !meta.searchable);
  search.value = state.detailQuery;
  search.placeholder = `Filter ${meta.title.toLowerCase()}...`;

  $("detail-body").innerHTML = rows.length
    ? rows.map((r, i) => `
        <button type="button" class="detail-row ${(kind === "health" || r.fileId) ? "" : "static"}" data-index="${i}" ${r.fileId ? `data-file-id="${esc(r.fileId)}"` : ""} ${r.name ? `data-symbol="${esc(r.name)}"` : ""} ${r.line ? `data-line="${esc(r.line)}"` : ""}>
          <span class="detail-index">${String(r.index).padStart(2, "0")}</span>
          <span class="detail-title">${esc(r.title)}</span>
          <span class="detail-meta">${esc(r.meta)}</span>
          <span class="detail-badge ${esc(r.status || "")}">${esc(r.badge)}</span>
        </button>`).join("")
    : '<div class="detail-empty">Nothing matches this filter.</div>';

  $("detail-body").querySelectorAll(".detail-row:not(.static)").forEach((el) => {
    el.onclick = () => {
      if (kind === "health") return setView("intelligence");
      openFileInExplorer(el.dataset.fileId, el.dataset.symbol, el.dataset.line);
    };
  });
  panel.classList.remove("hidden");
}

async function openFileInExplorer(fileId, symbol, line) {
  if (!fileId) return;
  setView("files");
  await openFile(fileId);
  if (symbol) {
    const focus = $("symbol-focus");
    focus.textContent = `⌖ ${symbol}${line ? ` · line ${line}` : ""} · highlighted from overview`;
    focus.classList.remove("hidden");
  }
}

function renderDonut(languages) {
  const entries = Object.entries(languages).sort((a, b) => b[1] - a[1]);
  $("donut-total").textContent = num(entries.reduce((sum, [, count]) => sum + count, 0));
  if (!entries.length) {
    $("language-donut").style.background = "#27243a";
    $("language-legend").innerHTML = '<span class="empty-mini">No language data.</span>';
    return;
  }
  const total = entries.reduce((sum, [, count]) => sum + count, 0) || 1;
  let cursor = 0;
  const stops = [];
  const legend = [];
  entries.forEach(([name, count], i) => {
    const color = LANG_COLORS[i % LANG_COLORS.length];
    const start = cursor / total * 100;
    cursor += count;
    const end = cursor / total * 100;
    stops.push(`${color} ${start}% ${end}%`);
    legend.push(`<div class="legend-row"><i style="background:${color}"></i><span>${esc(name)}</span><b>${esc(count)}</b></div>`);
  });
  $("language-donut").style.background = `conic-gradient(${stops.join(", ")})`;
  $("language-legend").innerHTML = legend.join("");
}

/* ---------------- GRAPH ---------------- */

function buildGraphLanguageOptions() {
  const languages = [...new Set((state.graph?.nodes || []).map((n) => n.language))].sort();
  $("graph-language").innerHTML = '<option value="all">All languages</option>' +
    languages.map((l) => `<option value="${esc(l)}">${esc(l)}</option>`).join("");
}

function langColor(language) {
  const key = String(language || "").toLowerCase();
  if (key.includes("python")) return "#a78bfa";
  if (key.includes("javascript") || key.includes("typescript")) return "#67e8f9";
  if (key.includes("html") || key.includes("css")) return "#f0abfc";
  if (key.includes("sql")) return "#6ee7b7";
  if (key.includes("json") || key.includes("yaml")) return "#fbbf24";
  return "#fb7185";
}

function shortLang(language) {
  const key = String(language || "").toLowerCase();
  if (key.includes("python")) return "PY";
  if (key.includes("javascript")) return "JS";
  if (key.includes("typescript")) return "TS";
  if (key.includes("html")) return "HTML";
  if (key.includes("css")) return "CSS";
  if (key.includes("sql")) return "SQL";
  return String(language || "?").slice(0, 3).toUpperCase();
}

function ellipseCircumference(rx, ry) {
  const a = Math.max(1, rx), b = Math.max(1, ry);
  return Math.PI * (3 * (a + b) - Math.sqrt((3 * a + b) * (a + 3 * b)));
}

function graphNodeMetrics(compact, maxLabelLength) {
  const perChar = compact ? 5.7 : 6.3;
  const extra = compact ? 28 : 48;
  const width = Math.round(Math.min(compact ? 118 : 156, Math.max(compact ? 78 : 96, maxLabelLength * perChar + extra)));
  return { width, height: compact ? 25 : 33 };
}

function ringCounts(total, rings, rxMax, ryMax, nodeWidth) {
  const weights = Array.from({ length: rings }, (_, r) => {
    const factor = Math.max(0.3, 1 - r * 0.17);
    return ellipseCircumference(rxMax * factor, ryMax * factor) / (nodeWidth + 12);
  });
  const counts = weights.map((w) => Math.max(1, Math.floor(w)));
  let diff = total - counts.reduce((sum, n) => sum + n, 0);
  while (diff > 0) {
    let best = -1, bestRoom = -Infinity;
    counts.forEach((count, i) => {
      const room = weights[i] - count;
      if (room > bestRoom) { best = i; bestRoom = room; }
    });
    if (best < 0) break;
    counts[best] += 1;
    diff -= 1;
  }
  while (diff < 0) {
    let best = -1, smallest = Infinity;
    counts.forEach((count, i) => {
      if (count > 1 && count < smallest) { best = i; smallest = count; }
    });
    if (best < 0) break;
    counts[best] -= 1;
    diff += 1;
  }
  return counts;
}

function computeGraphLayout(nodes, width, height, compact) {
  const maxLabel = Math.max(10, ...nodes.map((n) => String(n.label || "").length));
  const metrics = graphNodeMetrics(compact, maxLabel);
  const padX = compact ? 12 : 20;
  const padY = compact ? 12 : 20;
  const cx = width / 2, cy = height / 2;
  const rxMax = Math.max(8, width / 2 - metrics.width / 2 - padX);
  const ryMax = Math.max(8, height / 2 - metrics.height / 2 - padY);
  const minSpacing = metrics.width + (compact ? 2 : 8);

  let rings = 1;
  for (; rings < 7; rings++) {
    const counts = ringCounts(nodes.length, rings, rxMax, ryMax, metrics.width);
    const fits = counts.every((count, r) => {
      const factor = Math.max(0.3, 1 - r * 0.17);
      return ellipseCircumference(rxMax * factor, ryMax * factor) / count >= minSpacing;
    });
    if (fits) break;
  }
  rings = Math.min(rings, 7);

  const counts = ringCounts(nodes.length, rings, rxMax, ryMax, metrics.width);
  const positions = {};
  let index = 0;
  counts.forEach((count, ring) => {
    const factor = Math.max(0.3, 1 - ring * 0.17);
    const rx = rxMax * factor, ry = ryMax * factor;
    const offset = -Math.PI / 2 + (ring % 2 ? Math.PI / Math.max(1, count) : 0);
    for (let i = 0; i < count && index < nodes.length; i += 1, index += 1) {
      const angle = offset + (i / Math.max(1, count)) * Math.PI * 2;
      positions[String(nodes[index].id)] = {
        x: cx + rx * Math.cos(angle),
        y: cy + ry * Math.sin(angle),
      };
    }
  });
  nodes.forEach((n) => {
    if (!positions[String(n.id)]) positions[String(n.id)] = { x: cx, y: cy };
  });
  return { positions, metrics };
}

function renderGraph(containerId, compact = false, filtered = true) {
  const container = $(containerId);
  if (!container || !state.graph) return;
  let nodes = [...(state.graph.nodes || [])];
  if (filtered) {
    if (state.graphLanguage !== "all") nodes = nodes.filter((n) => n.language === state.graphLanguage);
    if (state.graphQuery) nodes = nodes.filter((n) => (n.path || "").toLowerCase().includes(state.graphQuery.toLowerCase()));
  }
  if (!nodes.length) {
    container.innerHTML = '<div class="empty-mini" style="margin:auto">No matching nodes.</div>';
    return;
  }

  const width = Math.max(320, container.clientWidth || (compact ? 700 : 1000));
  const height = Math.max(200, container.clientHeight || (compact ? 290 : 540));
  const { positions, metrics } = computeGraphLayout(nodes, width, height, compact);
  const totalNodes = state.graph.nodes.length;
  const ids = new Set(nodes.map((n) => String(n.id)));
  const edges = (state.graph.edges || []).filter((e) => ids.has(String(e.source)) && ids.has(String(e.target)));
  const suffix = containerId === "full-graph" ? "full" : "mini";

  const paths = edges.slice(0, compact ? 180 : 1200).map((e, i) => {
    const a = positions[String(e.source)], b = positions[String(e.target)];
    if (!a || !b) return "";
    const dx = b.x - a.x, dy = b.y - a.y;
    const length = Math.hypot(dx, dy) || 1;
    const bend = (((i + Number(e.source || 0) + Number(e.target || 0)) % 5) - 2) * 11;
    const qx = (a.x + b.x) / 2 + (-dy / length) * bend;
    const qy = (a.y + b.y) / 2 + (dx / length) * bend;
    const hot = state.focusNodeId != null &&
      (String(e.source) === String(state.focusNodeId) || String(e.target) === String(state.focusNodeId));
    return `<path class="graph-path ${hot ? "hot" : ""}" data-source="${esc(e.source)}" data-target="${esc(e.target)}" d="M ${a.x.toFixed(1)} ${a.y.toFixed(1)} Q ${qx.toFixed(1)} ${qy.toFixed(1)} ${b.x.toFixed(1)} ${b.y.toFixed(1)}" stroke="url(#edge-grad-${suffix})" />`;
  }).join("");

  const nodeHtml = nodes.map((n) => {
    const pos = positions[String(n.id)];
    const role = state.roleByPath[n.path] || "unknown";
    const selected = state.focusNodeId != null && String(n.id) === String(state.focusNodeId);
    return `<div class="graph-node ${selected ? "selected" : ""}" data-id="${esc(n.id)}" title="${esc(n.path)} · ${esc(role)}" style="left:${pos.x.toFixed(1)}px;top:${pos.y.toFixed(1)}px;--node-w:${metrics.width}px;--node-color:${langColor(n.language)}">
      <span class="node-pulse"></span><span class="node-label">${esc(n.label)}</span><span class="node-lang">${esc(shortLang(n.language))}</span>
    </div>`;
  }).join("");

  container.innerHTML = `
    <svg class="graph-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none">
      <defs>
        <linearGradient id="edge-grad-${suffix}" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#7c5cff" stop-opacity=".18" />
          <stop offset="55%" stop-color="#a78bfa" stop-opacity=".8" />
          <stop offset="100%" stop-color="#f0abfc" stop-opacity=".28" />
        </linearGradient>
      </defs>
      ${paths}
    </svg>
    ${nodeHtml}
    <div class="graph-count"><b>${nodes.length}/${totalNodes}</b> NODES VISIBLE</div>`;

  container.querySelectorAll(".graph-node").forEach((el) => {
    el.onclick = () => {
      state.focusNodeId = el.dataset.id;
      if (compact) {
        setView("architecture");
        renderNodeDetail(state.focusNodeId);
        return;
      }
      renderGraph("full-graph", false, true);
      renderNodeDetail(state.focusNodeId);
    };
  });

  if (!compact) {
    const possible = nodes.length * (nodes.length - 1) / 2;
    $("graph-stats").innerHTML = [
      `<div class="graph-stat">VISIBLE <b>${nodes.length}/${totalNodes}</b></div>`,
      `<div class="graph-stat">EDGES <b>${edges.length}/${state.graph.edges.length}</b></div>`,
      `<div class="graph-stat">DENSITY <b>${possible ? (edges.length / possible).toFixed(3) : "0.000"}</b></div>`,
      `<div class="graph-stat">LAYOUT <b>ADAPTIVE ORBIT</b></div>`,
    ].join("");
  }
}

function renderNodeDetail(id) {
  const empty = $("node-detail-empty");
  const body = $("node-detail-body");
  if (!id || !state.graph) {
    empty.classList.remove("hidden");
    body.classList.add("hidden");
    return;
  }
  const node = (state.graph.nodes || []).find((n) => String(n.id) === String(id));
  if (!node) return renderNodeDetail(null);

  const file = (state.files || []).find((f) => String(f.id) === String(id));
  const role = state.roleByPath[node.path] || "unknown";
  const anomaly = (state.insights?.anomalies?.files || []).find((x) => x.path === node.path && x.is_anomaly);
  const hot = (state.insights?.hotspots || []).find((x) => x.path === node.path);
  const edges = state.graph.edges || [];
  const nameById = {};
  (state.graph.nodes || []).forEach((n) => { nameById[String(n.id)] = n.label; });
  const incoming = edges.filter((e) => String(e.target) === String(id))
    .map((e) => ({ id: e.source, label: nameById[String(e.source)] || e.source }));
  const outgoing = edges.filter((e) => String(e.source) === String(id))
    .map((e) => ({ id: e.target, label: nameById[String(e.target)] || e.target }));
  const connectionHtml = (items, arrow) => items.length
    ? items.slice(0, 12).map((x) => `<div class="node-connection"><em>${arrow}</em>${esc(x.label)}</div>`).join("")
    : '<div class="empty-mini">None detected.</div>';

  body.innerHTML = `
    <div class="node-detail-head">
      <div class="eyebrow">NODE INSPECTOR</div>
      <h3 title="${esc(node.path)}">${esc(node.path)}</h3>
      <div class="detail-badge ${anomaly ? "attention" : "good"}">${anomaly ? "OUTLIER FLAGGED" : esc(role.toUpperCase())}</div>
    </div>
    <div class="node-detail-metrics">
      <div><span>LANGUAGE</span><b>${esc(shortLang(node.language))}</b></div>
      <div><span>FUNCTIONS</span><b>${esc(file?.functions ?? 0)}</b></div>
      <div><span>CLASSES</span><b>${esc(file?.classes ?? 0)}</b></div>
      <div><span>COMPLEXITY</span><b>${esc(hot?.score ?? "—")}</b></div>
      <div><span>INCOMING</span><b>${incoming.length}</b></div>
      <div><span>OUTGOING</span><b>${outgoing.length}</b></div>
    </div>
    <div class="node-detail-section">
      <h4>Incoming imports · ${incoming.length}</h4>
      ${connectionHtml(incoming, "←")}
    </div>
    <div class="node-detail-section">
      <h4>Outgoing imports · ${outgoing.length}</h4>
      ${connectionHtml(outgoing, "→")}
    </div>
    <div class="node-detail-actions">
      <button class="primary-btn compact" id="node-inspect">Open in file explorer ↗</button>
    </div>`;
  empty.classList.add("hidden");
  body.classList.remove("hidden");
  $("node-inspect").onclick = () => openFileInExplorer(id);
}

function renderEdgeTable() {
  const byId = {};
  (state.graph?.nodes || []).forEach((n) => { byId[String(n.id)] = n.label; });
  const edges = state.graph?.edges || [];
  $("edge-table").innerHTML = edges.length
    ? edges.slice(0, 200).map((e) => `
        <div class="edge-row" data-id="${esc(e.source)}" title="Focus ${esc(byId[String(e.source)] || e.source)}">
          <span>${esc(byId[String(e.source)] || e.source)}</span><b>→</b>
          <span>${esc(byId[String(e.target)] || e.target)}</span><em>imports</em>
        </div>`).join("")
    : '<span class="empty-mini">No local import links could be resolved.</span>';
  $("edge-table").querySelectorAll(".edge-row").forEach((el) => {
    el.onclick = () => {
      state.focusNodeId = el.dataset.id;
      renderGraph("full-graph", false, true);
      renderNodeDetail(state.focusNodeId);
    };
  });
}

function renderArchitecture() {
  renderGraph("full-graph", false, true);
  renderEdgeTable();
  if (state.focusNodeId) renderNodeDetail(state.focusNodeId);
}

/* ---------------- FILES ---------------- */

function renderFileList() {
  let list = [...state.files];
  const query = state.fileQuery.trim().toLowerCase();
  if (query) list = list.filter((f) => (f.path || "").toLowerCase().includes(query));
  if (state.fileFilter !== "all") list = list.filter((f) => state.roleByPath[f.path] === state.fileFilter);
  if (state.fileSort === "size") list.sort((a, b) => (b.size || 0) - (a.size || 0));
  else if (state.fileSort === "functions") list.sort((a, b) => (Number(b.functions) || 0) - (Number(a.functions) || 0));
  else if (state.fileSort === "classes") list.sort((a, b) => (Number(b.classes) || 0) - (Number(a.classes) || 0));
  else list.sort((a, b) => (a.path || "").localeCompare(b.path || ""));

  $("file-list").innerHTML = list.length
    ? list.map((f) => `
        <div class="file-row ${state.currentFile?.id === f.id ? "active" : ""}" data-id="${esc(f.id)}" title="${esc(f.path)}">
          <div class="file-ext">${esc((f.language || "?").slice(0, 3).toUpperCase())}</div>
          <div class="file-path"><i class="file-role-dot"></i>${esc(f.path)}</div>
          <div class="file-stats">${Number(f.functions) || 0}ƒ · ${Number(f.classes) || 0}◇</div>
        </div>`).join("")
    : '<span class="empty-mini">No files match these filters.</span>';

  document.querySelectorAll(".file-row").forEach((el) => {
    el.onclick = () => openFile(el.dataset.id);
  });
}

async function openFile(id) {
  try {
    const [file, insights] = await Promise.all([
      api(`/api/projects/${state.project.id}/files/${id}`),
      api(`/api/projects/${state.project.id}/files/${id}/insights`),
    ]);
    state.currentFile = file;
    state.fileInsights = insights;

    $("file-placeholder").classList.add("hidden");
    $("file-inspector").classList.remove("hidden");
    $("file-title").textContent = file.path;
    const cls = insights.classification || {};
    $("file-role").textContent = cls.label || "unknown";
    $("file-meta").textContent = `${file.language} · ${file.functions.length} functions · ${file.classes.length} classes · ${file.imports.length} imports · ${cls.confidence != null ? pct(cls.confidence, 0) + " confidence" : ""}`;
    $("file-content").textContent = file.content || "";
    $("symbol-focus").classList.add("hidden");
    $("file-answer").classList.add("hidden");

    const f = insights.features || {};
    const metrics = [
      ["LINES", f.line_count], ["TOKENS", f.token_count], ["FUNCTIONS", f.function_count],
      ["CLASSES", f.class_count], ["IMPORTS", f.import_count], ["COMPLEXITY", insights.complexity_score],
    ];
    $("file-metrics").innerHTML = metrics.map(([label, value]) => `<div class="metric"><span>${label}</span><b>${esc(num(value))}</b></div>`).join("");

    renderFileStructure(insights.structure || {});
    renderFileML(insights);
    renderFileRelations(insights);
    selectTab("code");
    renderFileList();
  } catch (error) {
    toast(error.message);
  }
}

function selectTab(tab) {
  document.querySelectorAll(".tab-btn").forEach((btn) => btn.classList.toggle("active", btn.dataset.tab === tab));
  ["code", "structure", "ml", "relations"].forEach((name) => {
    const el = $("tab-" + name);
    if (el) el.classList.toggle("hidden", name !== tab);
  });
}

function renderFileStructure(structure) {
  const block = (title, items, key = "name") => `
    <div class="struct-box">
      <h4>${title} · ${items.length}</h4>
      ${items.length ? items.slice(0, 60).map((item) => `
        <div class="struct-item"><span>${esc(item[key])}</span><span>${item.line != null ? "L" + esc(item.line) : "—"}</span></div>`).join("")
        : '<div class="empty-mini">None detected.</div>'}
    </div>`;
  $("tab-structure").innerHTML = `
    <div class="struct-grid">
      ${block("Functions", structure.functions || [])}
      ${block("Classes", structure.classes || [])}
      ${block("Imports / References", (structure.imports || []).map((x) => ({ name: x })))}
      <div class="struct-box">
        <h4>Parser status</h4>
        <div class="struct-item"><span>${structure.parse_error ? "Partial parse" : "Clean structural parse"}</span><span>${structure.parse_error ? "!" : "✓"}</span></div>
        <div class="empty-mini" style="margin-top:10px">Python files use full AST parsing; other languages use import/reference heuristics.</div>
      </div>
    </div>`;
}

function renderFileML(insights) {
  const cls = insights.classification || {};
  const features = insights.features || {};
  const anomaly = insights.anomaly || {};
  const bars = [
    ["Lines", features.line_count, 1200],
    ["Functions", features.function_count, 60],
    ["Classes", features.class_count, 30],
    ["Imports", features.import_count, 80],
    ["Comment ratio", features.comment_ratio, 1],
    ["Complexity", insights.complexity_score, 100],
  ];
  $("tab-ml").innerHTML = `
    <div class="ml-grid">
      <div class="ml-card">
        <h4>Detected role · ${esc(cls.label || "unknown")}</h4>
        <div class="ml-row"><span>Confidence</span><div class="ml-bar"><i style="width:${Math.max(2, pct(cls.confidence, 0).replace("%", ""))}%"></i></div><b>${esc(pct(cls.confidence, 0))}</b></div>
        <div class="ml-row"><span>Reasoning</span><span style="grid-column:span 2;color:#a9a4bd">${esc(cls.reason || "heuristic")}</span></div>
      </div>
      <div class="ml-card">
        <h4>Structural feature vector</h4>
        ${bars.map(([label, value, max]) => `
          <div class="ml-row"><span>${label}</span><div class="ml-bar"><i style="width:${Math.max(1, Math.min(100, (Number(value || 0) / max) * 100))}%"></i></div><b>${esc(typeof value === "number" && value < 1 ? pct(value, 0) : num(value))}</b></div>`).join("")}
      </div>
      <div class="ml-card">
        <h4>Anomaly signal · ${anomaly.is_anomaly ? "FLAGGED" : "NORMAL"}</h4>
        <div class="ml-row"><span>Outlier score</span><div class="ml-bar"><i style="width:${Math.max(1, Math.min(100, (Number(anomaly.anomaly_score || 0) / 5) * 100))}%"></i></div><b>${esc(anomaly.anomaly_score ?? 0)}</b></div>
        ${(anomaly.reasons || []).length
          ? `<div class="reason-list">${anomaly.reasons.map((r) => `<div class="reason">${esc(r)}</div>`).join("")}</div>`
          : '<div class="empty-mini">No structural outlier reasons detected for this file.</div>'}
      </div>
    </div>`;
}

function renderFileRelations(insights) {
  const rel = insights.relations || {};
  const similar = insights.similar_files || [];
  const box = (title, items, labelFn) => `
    <div class="relation-box">
      <h4>${title} · ${items.length}</h4>
      ${items.length ? items.map((x) => `<div class="relation-item">${esc(labelFn(x))}</div>`).join("") : '<div class="empty-mini">None detected.</div>'}
    </div>`;
  $("tab-relations").innerHTML = `
    <div class="relation-grid">
      ${box("Imported by (incoming)", rel.incoming || [], (x) => "← " + x.source_name)}
      ${box("Imports (outgoing)", rel.outgoing || [], (x) => "→ " + x.target_name)}
    </div>
    <div class="struct-box" style="margin-top:11px">
      <h4>Similar files · ${similar.length}</h4>
      ${similar.length ? similar.map((x) => `
        <div class="neighbor" style="grid-template-columns:1fr 100px 42px">
          <span>${esc(x.path)}</span><i><b style="width:${Math.max(1, (x.similarity || 0) * 100)}%"></b></i><span>${esc((x.similarity || 0).toFixed(2))}</span>
        </div>`).join("") : '<div class="empty-mini">No meaningful neighbors detected.</div>'}
    </div>`;
}

async function explain(fileId, question, target) {
  try {
    const result = await api(`/api/projects/${state.project.id}/explain`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ file_id: fileId, question }),
    });
    const el = $(target);
    el.textContent = result.answer;
    el.classList.remove("hidden");
  } catch (error) {
    toast(error.message);
  }
}

/* ---------------- INTELLIGENCE ---------------- */

function renderIntelligence() {
  const insights = state.insights || {};
  const s = insights.summary || {};
  const kpis = [
    { label: "FLAGGED FILES", value: s.flagged_files ?? 0, foot: "structural outliers", icon: "◉", accent: "#fb7185" },
    { label: "AVG COMPLEXITY", value: s.avg_complexity ?? 0, foot: "structural index", icon: "⌁", accent: "#fbbf24" },
    { label: "DUPLICATE GROUPS", value: s.duplicate_groups ?? 0, foot: "near-identical files", icon: "⧉", accent: "#f0abfc" },
    { label: "HEALTH INDEX", value: insights.health_score ?? "—", foot: "heuristic composite", icon: "◎", accent: "#6ee7b7" },
  ];
  $("intelligence-kpis").innerHTML = kpis.map((k) => `
    <div class="kpi-card" style="--accent:${k.accent}">
      <div class="kpi-top">${esc(k.label)}<span>${esc(k.icon)}</span></div>
      <div class="kpi-value">${esc(k.value)}</div><div class="kpi-foot">${esc(k.foot)}</div>
    </div>`).join("");

  $("quality-checks").innerHTML = (insights.quality_checks || []).map((c) => `
    <div class="check">
      <div class="check-head"><b>${esc(c.name)}</b><span class="status ${esc(c.status)}">${esc(c.status)}</span></div>
      <p>${esc(c.detail)}</p>
      <div class="check-track"><i style="width:${Math.max(2, Math.min(100, Number(c.score || 0)))}%"></i></div>
    </div>`).join("");

  const dist = Object.entries(insights.classification_distribution || {}).sort((a, b) => b[1] - a[1]);
  const maxDist = Math.max(1, ...dist.map(([, v]) => v));
  $("role-distribution").innerHTML = dist.length
    ? dist.map(([label, count], i) => `
        <div class="role-row"><span>${esc(label)}</span><div class="health-track"><div class="health-fill" style="width:${count / maxDist * 100}%;background:linear-gradient(90deg,${LANG_COLORS[i % LANG_COLORS.length]},#f0abfc)"></div></div><b>${esc(count)}</b></div>`).join("")
    : '<span class="empty-mini">No classification data.</span>';

  $("hotspot-list").innerHTML = (insights.hotspots || []).map((h) => `
    <div class="hotspot-row">
      <span title="${esc(h.path)}">${esc(h.path.split("/").pop())} · ${esc(h.role)}</span>
      <span>L${esc(h.lines)}</span><span>ƒ${esc(h.functions)}</span><b>${esc(h.score)}</b>
    </div>`).join("") || '<span class="empty-mini">No hotspots detected.</span>';

  $("anomaly-list").innerHTML = (insights.anomalies?.files || []).filter((x) => x.is_anomaly).map((x) => `
    <div class="anomaly-row">
      <div class="anomaly-head"><b>${esc(x.path)}</b><span>SCORE ${esc(x.anomaly_score)}</span></div>
      <div class="anomaly-reasons">${(x.reasons || []).map((r) => `<span>${esc(r)}</span>`).join("")}</div>
    </div>`).join("") || '<span class="empty-mini">No anomalous files flagged by the current thresholds.</span>';

  $("similarity-list").innerHTML = (insights.similarities || []).map((row) => `
    <div class="similarity-row">
      <b>${esc(row.path)}</b>
      <div class="similarity-neighbors">${(row.neighbors || []).map((n) => `
        <div class="neighbor">
          <span>${esc(n.path)}</span>
          <i><b style="width:${Math.max(1, (n.similarity || 0) * 100)}%"></b></i>
          <span>${esc((n.similarity || 0).toFixed(2))}</span>
        </div>`).join("")}</div>
    </div>`).join("") || '<span class="empty-mini">No notable similarity clusters.</span>';
}

/* ---------------- REPORT ---------------- */

function inlineMarkdown(text) {
  let out = esc(text);
  out = out.replace(/`([^`]+)`/g, "<code>$1</code>");
  out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
  out = out.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
  return out;
}

function markdownToHtml(md) {
  const lines = String(md || "").replace(/\r\n?/g, "\n").split("\n");
  const out = [];
  let list = null, quote = false, paragraph = [];

  const flushParagraph = () => {
    if (paragraph.length) {
      out.push(`<p>${inlineMarkdown(paragraph.join(" "))}</p>`);
      paragraph = [];
    }
  };
  const closeList = () => { if (list) { out.push(`</${list}>`); list = null; } };
  const closeQuote = () => { if (quote) { out.push("</blockquote>"); quote = false; } };
  const openList = (tag) => {
    if (list === tag) return;
    flushParagraph(); closeList(); closeQuote();
    list = tag;
    out.push(`<${tag}>`);
  };

  lines.forEach((raw) => {
    const line = raw.trim();
    if (!line) { flushParagraph(); closeList(); closeQuote(); return; }

    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      flushParagraph(); closeList(); closeQuote();
      const level = Math.min(6, heading[1].length + 1);
      out.push(`<h${level}>${inlineMarkdown(heading[2])}</h${level}>`);
      return;
    }
    if (/^[-*+]\s+/.test(line)) {
      openList("ul");
      out.push(`<li>${inlineMarkdown(line.replace(/^[-*+]\s+/, ""))}</li>`);
      return;
    }
    if (/^\d+\.\s+/.test(line)) {
      openList("ol");
      out.push(`<li>${inlineMarkdown(line.replace(/^\d+\.\s+/, ""))}</li>`);
      return;
    }
    const quoteLine = line.match(/^>\s?(.*)$/);
    if (quoteLine) {
      flushParagraph(); closeList();
      if (!quote) { out.push("<blockquote>"); quote = true; }
      out.push(`<p>${inlineMarkdown(quoteLine[1])}</p>`);
      return;
    }
    if (/^(-{3,}|\*{3,})$/.test(line)) {
      flushParagraph(); closeList(); closeQuote();
      out.push("<hr>");
      return;
    }
    closeList(); closeQuote();
    paragraph.push(line);
  });

  flushParagraph(); closeList(); closeQuote();
  return out.join("");
}

function renderReportContent() {
  const target = $("report-content");
  if (!state.report) {
    target.textContent = "Loading report…";
    return;
  }
  if (state.reportRaw) {
    target.className = "report-content report-raw";
    target.textContent = state.report;
  } else {
    target.className = "report-content rendered-doc";
    target.innerHTML = markdownToHtml(state.report);
  }
  $("toggle-raw").textContent = state.reportRaw ? "View formatted" : "View raw .md";
}

async function renderReport(force = false) {
  if (!state.project) return;
  if (state.report && !force) {
    renderReportContent();
    return;
  }
  try {
    state.report = await api(`/api/projects/${state.project.id}/docs`);
    renderReportContent();
  } catch (error) {
    toast(error.message);
  }
}

function downloadReport() {
  if (!state.report) return toast("Report is still loading.");
  const blob = new Blob([state.report], { type: "text/markdown" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${(state.project?.name || "gitscope").replace(/[^a-z0-9_-]+/gi, "_")}_brief.md`;
  link.click();
  URL.revokeObjectURL(url);
}

async function copyReport() {
  if (!state.report) return toast("Report is still loading.");
  try {
    await navigator.clipboard.writeText(state.report);
    toast("Technical brief copied to clipboard.");
  } catch {
    toast("Clipboard unavailable; use Download instead.");
  }
}

/* ---------------- EVENT BINDINGS ---------------- */

$("zip-input").addEventListener("change", (e) => upload(e.target.files[0]));

async function runSample() {
  try {
    const response = await fetch("/sample_project.zip");
    if (!response.ok) throw new Error();
    const blob = await response.blob();
    await upload(new File([blob], "sample_project.zip", { type: "application/zip" }));
  } catch {
    toast("Sample ZIP unavailable. Upload your own ZIP.");
  }
}
$("try-sample").onclick = runSample;
$("try-sample-empty").onclick = runSample;

document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.onclick = () => setView(btn.dataset.view);
});

const SHORTCUT_VIEWS = {
  "1": "overview",
  "2": "architecture",
  "3": "files",
  "4": "intelligence",
  "5": "report",
};
document.addEventListener("keydown", (event) => {
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  const target = event.target;
  if (target?.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target?.tagName)) return;
  const view = SHORTCUT_VIEWS[event.key];
  if (!view) return;
  event.preventDefault();
  setView(view);
});
document.querySelectorAll("[data-goto]").forEach((btn) => {
  btn.onclick = () => setView(btn.dataset.goto);
});
$("refresh-project").onclick = () => { if (state.project) loadProject(state.project.id); };

$("ask-project").onclick = () => explain(null, $("project-question").value, "project-answer");
$("explain-file").onclick = () => {
  if (state.currentFile) explain(state.currentFile.id, "Explain what this file does and how its detected structures fit together.", "file-answer");
};

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.onclick = () => selectTab(btn.dataset.tab);
});

$("detail-close").onclick = () => toggleKpiDetail(state.activeDetail);
$("detail-search").oninput = (e) => { state.detailQuery = e.target.value; renderKpiDetail(); };

$("graph-search").oninput = (e) => { state.graphQuery = e.target.value; if (state.view === "architecture") renderArchitecture(); };
$("graph-language").onchange = (e) => { state.graphLanguage = e.target.value; if (state.view === "architecture") renderArchitecture(); };
$("graph-fit").onclick = () => {
  state.graphQuery = "";
  state.graphLanguage = "all";
  state.focusNodeId = null;
  $("graph-search").value = "";
  $("graph-language").value = "all";
  renderArchitecture();
  renderNodeDetail(null);
};
$("file-search").oninput = (e) => { state.fileQuery = e.target.value; renderFileList(); };
$("file-filter").onchange = (e) => { state.fileFilter = e.target.value; renderFileList(); };
$("file-sort").onchange = (e) => { state.fileSort = e.target.value; renderFileList(); };
$("copy-report").onclick = copyReport;
$("download-report").onclick = downloadReport;
$("toggle-raw").onclick = () => {
  state.reportRaw = !state.reportRaw;
  renderReportContent();
};

if (window.ResizeObserver) {
  const graphResize = new ResizeObserver(() => {
    if (!state.project) return;
    if (state.view === "architecture") renderGraph("full-graph", false, true);
    if (state.view === "overview") renderGraph("mini-graph", true, false);
  });
  graphResize.observe($("full-graph"));
  graphResize.observe($("mini-graph"));
} else {
  window.addEventListener("resize", () => {
    if (!state.project) return;
    if (state.view === "architecture") renderGraph("full-graph", false, true);
    if (state.view === "overview") renderGraph("mini-graph", true, false);
  });
}

loadRecent();
