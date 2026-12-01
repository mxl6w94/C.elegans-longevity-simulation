// US-3: bar chart of published mean lifespans (Chen et al. 2013), relative to
// normal worms. The selected worm's bar is drawn in its own color; the rest
// are muted. Data comes from /api/lifespan. Requires Chart.js, loaded first.
// Every value is set with textContent or drawn on the canvas; no HTML strings.

(() => {
  "use strict";

  const root = document.getElementById("lifespan");
  if (!root) return;
  const status = root.querySelector("#ls-status");
  const canvas = root.querySelector("#ls-canvas");

  const fail = (msg) => {
    status.textContent = msg;
    status.hidden = false;
  };
  if (typeof Chart === "undefined") {
    fail("The chart library didn't load, so the lifespan chart can't be drawn.");
    return;
  }

  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

  fetch(root.dataset.url)
    .then((r) => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    })
    .then((data) => {
      const rows = data.genotypes.filter((g) => g.times !== null);
      const selected = root.dataset.genotype;
      const muted = css("--border-color");
      new Chart(canvas, {
        type: "bar",
        data: {
          labels: rows.map((g) => g.name),
          datasets: [{
            label: "Mean lifespan (× normal)",
            data: rows.map((g) => g.times),
            backgroundColor: rows.map((g) => (g.genotype === selected ? css(g.color_var) : muted)),
            borderRadius: 4,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { display: false },
            tooltip: { callbacks: { label: (c) => `${c.parsed.y.toFixed(2)}× normal` } },
          },
          scales: {
            y: {
              beginAtZero: true,
              title: { display: true, text: "Mean lifespan (× normal)", color: css("--muted-color") },
              ticks: { color: css("--muted-color") },
              grid: { color: css("--border-color") },
            },
            x: { ticks: { color: css("--muted-color") }, grid: { display: false } },
          },
        },
      });
    })
    .catch(() => fail("Couldn't load the lifespan data. Try reloading the page."));
})();
