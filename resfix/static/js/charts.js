// Admin charts. Data comes from a <script type="application/json"> block (no inline JS, so the CSP stays strict).
(function () {
  var node = document.getElementById("chart-data");
  if (!node || !window.Chart) return;
  var data = JSON.parse(node.textContent);
  var css = getComputedStyle(document.documentElement);
  var text = css.getPropertyValue("--bs-body-color").trim() || "#333";
  var grid = css.getPropertyValue("--bs-border-color-translucent").trim() || "rgba(0,0,0,.1)";
  var dark = document.documentElement.getAttribute("data-bs-theme") === "dark";
  var teal = dark ? "#3fb3bb" : "#0f7c86";
  var amber = "#f4a259";
  Chart.defaults.color = text;
  Chart.defaults.borderColor = grid;
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.maintainAspectRatio = false;

  function el(id) { return document.getElementById(id); }

  if (data.trend && el("chart-trend")) {
    new Chart(el("chart-trend"), {
      type: "bar",
      data: {
        labels: data.trend.labels,
        datasets: [
          { label: "Opened", data: data.trend.opened, backgroundColor: amber, borderRadius: 4 },
          { label: "Resolved", data: data.trend.resolved, backgroundColor: teal, borderRadius: 4 }
        ]
      },
      options: { interaction: { mode: "index", intersect: false }, scales: { y: { beginAtZero: true, ticks: { precision: 0 } }, x: { ticks: { maxTicksLimit: 10 } } } }
    });
  }
  if (data.status && el("chart-status")) {
    var statusColours = { "Submitted": "#8a94a6", "Assigned": "#3fa7d6", "In progress": "#0f7c86", "On hold": "#f4a259", "Resolved": "#59a96a", "Closed": "#3d405b", "Cancelled": "#c9cdd4" };
    var labels = Object.keys(data.status).filter(function (k) { return data.status[k] > 0; });
    new Chart(el("chart-status"), {
      type: "doughnut",
      data: { labels: labels, datasets: [{ data: labels.map(function (k) { return data.status[k]; }), backgroundColor: labels.map(function (k) { return statusColours[k]; }), borderWidth: 0 }] },
      options: { cutout: "62%", plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } } }
    });
  }
  function bars(id, obj, colour) {
    if (!obj || !el(id)) return;
    new Chart(el(id), {
      type: "bar",
      data: { labels: Object.keys(obj), datasets: [{ label: "Requests", data: Object.values(obj), backgroundColor: colour, borderRadius: 6, maxBarThickness: 28 }] },
      options: { indexAxis: "y", plugins: { legend: { display: false } }, scales: { x: { beginAtZero: true, ticks: { precision: 0 } } } }
    });
  }
  bars("chart-category", data.category, teal);
  bars("chart-residence", data.residence, amber);
})();
