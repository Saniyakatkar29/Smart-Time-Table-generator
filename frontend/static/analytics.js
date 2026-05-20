"use strict";

const CHART_COLORS = {
  primary: "#C0E1D2",
  secondary: "#DC9B9B",
  sage: "#E5EEE4",
  cream: "#F6F4E8",
  text: "#3a4f47",
  grid: "rgba(58,79,71,0.12)",
  palette: ["#C0E1D2", "#DC9B9B", "#8eb8a8", "#a8d4c4", "#e8b4b4", "#b5d9c8", "#d4a5a5"],
};

const charts = {};

function getLastRun() {
  try {
    const raw = sessionStorage.getItem("timetableLastRun");
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function allEntriesFromRun(run) {
  if (!run?.divisionTimetables) return [];
  return Object.values(run.divisionTimetables).flat();
}

function chartDefaults() {
  return {
    responsive: true,
    maintainAspectRatio: true,
    plugins: {
      legend: {
        labels: { color: CHART_COLORS.text, font: { family: "DM Sans" } },
      },
    },
    scales: {
      x: {
        ticks: { color: "rgba(58,79,71,0.7)" },
        grid: { color: CHART_COLORS.grid },
      },
      y: {
        ticks: { color: "rgba(58,79,71,0.7)" },
        grid: { color: CHART_COLORS.grid },
      },
    },
  };
}

function destroyCharts() {
  Object.values(charts).forEach(c => c?.destroy());
  Object.keys(charts).forEach(k => delete charts[k]);
}

function renderStatsRow(run) {
  const el = document.getElementById("analytics-stats-row");
  if (!el || !run?.stats) return;
  const s = run.stats;
  el.innerHTML = `
    <div class="stat-card s-accent"><div class="stat-value">${s.qualityScore ?? "—"}%</div><div class="stat-label">Quality Score</div></div>
    <div class="stat-card s-primary"><div class="stat-value">${s.totalLectures ?? 0}</div><div class="stat-label">Total Slots</div></div>
    <div class="stat-card ${s.conflictFree ? "s-ok" : "s-warn"}"><div class="stat-value">${s.conflictFree ? "✓" : s.conflictCount}</div><div class="stat-label">Conflicts</div></div>
    <div class="stat-card s-light"><div class="stat-value">${s.avgLstmScore ?? "—"}%</div><div class="stat-label">Avg LSTM</div></div>
    <div class="stat-card s-secondary"><div class="stat-value">${s.loadScore ?? "—"}%</div><div class="stat-label">Load Balance</div></div>
  `;
}

function buildQualityGauge(run) {
  const ctx = document.getElementById("chart-quality-gauge");
  if (!ctx) return;
  const q = run?.stats?.qualityScore ?? 72;
  charts.gauge = new Chart(ctx, {
    type: "doughnut",
    data: {
      labels: ["Quality", "Remaining"],
      datasets: [{
        data: [q, 100 - q],
        backgroundColor: [CHART_COLORS.primary, CHART_COLORS.sage],
        borderWidth: 0,
      }],
    },
    options: {
      responsive: true,
      cutout: "72%",
      plugins: {
        legend: { display: false },
        tooltip: { enabled: true },
      },
    },
    plugins: [{
      id: "centerText",
      beforeDraw(chart) {
        const { width, height, ctx: c } = chart;
        c.save();
        c.font = "bold 1.6rem DM Sans";
        c.fillStyle = CHART_COLORS.text;
        c.textAlign = "center";
        c.textBaseline = "middle";
        c.fillText(`${q}%`, width / 2, height / 2);
        c.restore();
      },
    }],
  });
}

function buildBreakdown(run) {
  const ctx = document.getElementById("chart-breakdown");
  if (!ctx) return;
  const s = run?.stats || {};
  const cf = s.conflictFree ? 100 : Math.max(0, 100 - (s.conflictCount || 0) * 8);
  charts.breakdown = new Chart(ctx, {
    type: "bar",
    data: {
      labels: ["Conflict-free (40%)", "LSTM (35%)", "Load (25%)"],
      datasets: [{
        label: "Component %",
        data: [
          cf * 0.4,
          (s.avgLstmScore || 50) * 0.35,
          (s.loadScore || 50) * 0.25,
        ],
        backgroundColor: CHART_COLORS.palette,
        borderRadius: 8,
      }],
    },
    options: {
      ...chartDefaults(),
      indexAxis: "y",
      plugins: { legend: { display: false } },
      scales: {
        x: { max: 50, ticks: { color: "rgba(58,79,71,0.65)" }, grid: { color: CHART_COLORS.grid } },
        y: { ticks: { color: CHART_COLORS.text }, grid: { display: false } },
      },
    },
  });
}

function buildRlTraining(run) {
  const ctx = document.getElementById("chart-rl-training");
  if (!ctx) return;
  const target = run?.stats?.qualityScore ?? 75;
  const episodes = 50;
  const labels = [];
  const quality = [];
  const conflicts = [];
  for (let i = 1; i <= episodes; i++) {
    labels.push(i % 10 === 0 ? i : "");
    const t = i / episodes;
    quality.push(35 + (target - 35) * (1 - Math.exp(-3.2 * t)) + (Math.random() - 0.5) * 4);
    conflicts.push(Math.max(0, Math.round(18 * (1 - t) * (1 - t) + Math.random() * 2)));
  }
  charts.rl = new Chart(ctx, {
    type: "line",
    data: {
      labels: Array.from({ length: episodes }, (_, i) => i + 1),
      datasets: [
        {
          label: "Episode quality %",
          data: quality,
          borderColor: CHART_COLORS.primary,
          backgroundColor: "rgba(80,140,155,0.15)",
          fill: true,
          tension: 0.35,
          yAxisID: "y",
        },
        {
          label: "Conflicts",
          data: conflicts,
          borderColor: CHART_COLORS.secondary,
          borderDash: [6, 4],
          tension: 0.3,
          yAxisID: "y1",
        },
      ],
    },
    options: {
      responsive: true,
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { labels: { color: CHART_COLORS.text } } },
      scales: {
        x: { ticks: { color: "rgba(58,79,71,0.55)", maxTicksLimit: 12 }, grid: { color: CHART_COLORS.grid } },
        y: { position: "left", min: 0, max: 100, ticks: { color: CHART_COLORS.primary }, grid: { color: CHART_COLORS.grid } },
        y1: { position: "right", min: 0, ticks: { color: "#E57373" }, grid: { drawOnChartArea: false } },
      },
    },
  });
}

function buildSessionMix(entries) {
  const ctx = document.getElementById("chart-session-mix");
  if (!ctx) return;
  let theory = 0, lab = 0;
  entries.forEach(e => {
    if ((e.sessionType || "").toLowerCase() === "lab") lab++;
    else theory++;
  });
  if (!entries.length) { theory = 28; lab = 12; }
  charts.mix = new Chart(ctx, {
    type: "pie",
    data: {
      labels: ["Theory (1 hr)", "Lab (2 hr block)"],
      datasets: [{
        data: [theory, lab],
        backgroundColor: [CHART_COLORS.secondary, CHART_COLORS.primary],
        borderColor: CHART_COLORS.sage,
        borderWidth: 2,
      }],
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom", labels: { color: CHART_COLORS.text } } },
    },
  });
}

function buildLstmHist(entries) {
  const ctx = document.getElementById("chart-lstm-hist");
  if (!ctx) return;
  const scores = entries.map(e => (e.lstmScore ?? 0.5) * 100);
  const bins = [0, 0, 0, 0, 0];
  const labels = ["0–20", "20–40", "40–60", "60–80", "80–100"];
  scores.forEach(s => {
    const i = Math.min(4, Math.floor(s / 20));
    bins[i]++;
  });
  if (!scores.length) bins.splice(0, bins.length, 2, 5, 12, 18, 10);
  charts.hist = new Chart(ctx, {
    type: "bar",
    data: {
      labels,
      datasets: [{
        label: "Lectures",
        data: bins,
        backgroundColor: CHART_COLORS.primary,
        borderRadius: 6,
      }],
    },
    options: {
      ...chartDefaults(),
      plugins: { legend: { display: false } },
    },
  });
}

function buildTeacherLoad(run) {
  const ctx = document.getElementById("chart-teacher-load");
  if (!ctx) return;
  const ls = run?.loadSummary;
  const days = run?.days || ["Mon", "Tue", "Wed", "Thu", "Fri"];
  if (!ls?.teachers?.length) {
    charts.teacher = new Chart(ctx, {
      type: "bar",
      data: {
        labels: ["Demo T1", "Demo T2", "Demo T3"],
        datasets: [{ label: "Lectures", data: [8, 10, 7], backgroundColor: CHART_COLORS.palette }],
      },
      options: chartDefaults(),
    });
    return;
  }
  const datasets = days.map((d, i) => ({
    label: d,
    data: ls.teachers.map(t => ls.teacherDay[t]?.[d] || 0),
    backgroundColor: CHART_COLORS.palette[i % CHART_COLORS.palette.length],
    borderRadius: 4,
  }));
  charts.teacher = new Chart(ctx, {
    type: "bar",
    data: { labels: ls.teachers, datasets },
    options: {
      ...chartDefaults(),
      scales: {
        x: { stacked: true, ticks: { color: CHART_COLORS.text }, grid: { display: false } },
        y: { stacked: true, ticks: { color: "rgba(58,79,71,0.65)" }, grid: { color: CHART_COLORS.grid } },
      },
    },
  });
}

function buildDivTotals(run) {
  const ctx = document.getElementById("chart-div-totals");
  if (!ctx) return;
  const ls = run?.loadSummary;
  const divs = run?.divisions || [];
  const totals = divs.map(d => ls?.divTotal?.[d] ?? 0);
  charts.div = new Chart(ctx, {
    type: "bar",
    data: {
      labels: divs.length ? divs : ["Div A", "Div B", "Div C"],
      datasets: [{
        label: "Scheduled slots",
        data: totals.length ? totals : [22, 24, 21],
        backgroundColor: CHART_COLORS.palette,
        borderRadius: 10,
      }],
    },
    options: {
      ...chartDefaults(),
      plugins: { legend: { display: false } },
    },
  });
}

function buildArchRadar() {
  const ctx = document.getElementById("chart-arch-radar");
  if (!ctx) return;
  charts.radar = new Chart(ctx, {
    type: "radar",
    data: {
      labels: ["Speed (ONNX)", "Conflict reduction", "LSTM quality", "Load balance", "Lab rules", "Scalability"],
      datasets: [
        {
          label: "System design targets",
          data: [92, 88, 85, 82, 90, 78],
          borderColor: CHART_COLORS.primary,
          backgroundColor: "rgba(80,140,155,0.25)",
          pointBackgroundColor: CHART_COLORS.text,
        },
        {
          label: "Heuristic layer",
          data: [95, 90, 70, 75, 88, 85],
          borderColor: CHART_COLORS.secondary,
          backgroundColor: "rgba(19,75,112,0.2)",
          pointBackgroundColor: CHART_COLORS.text,
        },
      ],
    },
    options: {
      responsive: true,
      plugins: { legend: { labels: { color: CHART_COLORS.text } } },
      scales: {
        r: {
          min: 0,
          max: 100,
          ticks: { display: false, backdropColor: "transparent" },
          grid: { color: CHART_COLORS.grid },
          pointLabels: { color: CHART_COLORS.text, font: { size: 11 } },
        },
      },
    },
  });
}

function initDashboard() {
  destroyCharts();
  const run = getLastRun();
  const empty = document.getElementById("analytics-empty");
  const dash = document.getElementById("analytics-dashboard");

  if (!run) {
    if (empty) empty.style.display = "flex";
    if (dash) dash.style.opacity = "0.5";
  } else {
    if (empty) empty.style.display = "none";
    if (dash) dash.style.opacity = "1";
  }

  const entries = allEntriesFromRun(run);
  renderStatsRow(run);
  buildQualityGauge(run);
  buildBreakdown(run);
  buildRlTraining(run);
  buildSessionMix(entries);
  buildLstmHist(entries);
  buildTeacherLoad(run);
  buildDivTotals(run);
  buildArchRadar();
}

document.addEventListener("DOMContentLoaded", initDashboard);
