// Ekonomi- och besparingsgrafer (utbrutna ur webdashboard/static/app.js).
// Kostnad per dag (Ekonomi): uppåt = kostnad, nedåt (grönt) = dagar då solen gav mer än elen kostade.
function chartEmpty(el, text) {
  el.innerHTML = `<div class="note" style="display:flex;align-items:center;justify-content:center;height:100%;text-align:center;padding:0 16px">${text}</div>`;
}

function costBars(elId, days, sym, onPick) {
  const el = document.getElementById(elId);
  if (!el) return;
  if (!days || !days.length || days.every((r) => r.net == null)) { chartEmpty(el, "Samlar data — ingen mätdata än. Staplarna visas när första dagen är uppmätt."); return; }
  const chart = echarts.init(el, null, { renderer: "svg" });
  const css = getComputedStyle(document.documentElement);
  const blue = css.getPropertyValue("--acc2").trim() || "#38bdf8", good = css.getPropertyValue("--acc").trim() || "#22d3a0";
  const axis = (r) => r.label || r.day.slice(5);
  chart.setOption({
    grid: { left: 44, right: 4, top: 6, bottom: 30 },
    tooltip: { trigger: "axis", formatter: (ps) => { const r = days[ps[0].dataIndex];
      if (!r || r.net == null) return `${r ? axis(r) : ""}<br>Ingen mätdata`;
      return `${axis(r)}<br>Köpt ${r.cost.toFixed(2)} ${sym} (${r.bought_kwh.toFixed(1)} kWh)<br>Sålt ${r.income.toFixed(2)} ${sym}<br><b>Netto ${r.net.toFixed(2)} ${sym}</b>`; } },
    xAxis: { type: "category", data: days.map(axis), axisLabel: { color: "#93a0b8" } },
    yAxis: { type: "value", splitLine: { lineStyle: { color: "rgba(255,255,255,.08)" } }, axisLabel: { color: "#93a0b8" } },
    series: [{ type: "bar", data: days.map((r) => ({ value: r.net == null ? null : r.net, itemStyle: { color: r.net == null ? "transparent" : r.net >= 0 ? blue : good, borderRadius: r.net != null && r.net < 0 ? [0, 0, 3, 3] : [3, 3, 0, 0] } })), barMaxWidth: 14 }],
  });
  if (onPick) chart.on("click", (p) => { const r = days[p.dataIndex]; if (r) onPick(r); });
  window.addEventListener("resize", () => chart.resize());
}

function savingsBars(elId, days, height, onPick) {
  const el = document.getElementById(elId);
  if (!el) return;
  if (!days || !days.length || days.every((r) => r.saved_kr == null)) {
    const n = days ? days.length : 0;
    chartEmpty(el, n ? `Samlar data — ${n} ${n === 1 ? "dag" : "dagar"} hittills, ingen besparing uppmätt än. Staplarna visas när första dagen är klar.` : "Samlar data — ingen besparing uppmätt än. Staplarna visas när första dagen är klar.");
    return;
  }
  const chart = echarts.init(el, null, { renderer: "svg" });
  const css = getComputedStyle(document.documentElement);
  const good = css.getPropertyValue("--acc").trim() || "#22d3a0", bad = css.getPropertyValue("--bad").trim() || "#f87171";
  chart.setOption({
    grid: { left: height ? 40 : 4, right: 4, top: 6, bottom: height ? 30 : 4 },
    tooltip: { trigger: "axis", formatter: (ps) => {
      const r = days[ps[0].dataIndex];
      const name = r ? (r.label || r.day.slice(5)) : ps[0].name;
      if (!r || r.saved_kr == null) return `${name}: Ingen mätdata`;
      return `${name}: ${r.saved_kr >= 0 ? "+" : ""}${r.saved_kr.toFixed(2)} ${moneyUnit()}`;
    } },
    xAxis: { type: "category", data: days.map((r) => r.label || r.day.slice(5)), show: !!height, axisLabel: { color: "#93a0b8" } },
    yAxis: { type: "value", show: !!height, splitLine: { lineStyle: { color: "rgba(255,255,255,.08)" } }, axisLabel: { color: "#93a0b8" } },
    series: [{ type: "bar", data: days.map((r) => ({ value: r.saved_kr == null ? null : r.saved_kr, itemStyle: { color: r.saved_kr == null ? "transparent" : r.saved_kr >= 0 ? good : bad, borderRadius: r.saved_kr != null && r.saved_kr < 0 ? [0, 0, 3, 3] : [3, 3, 0, 0] } })), barMaxWidth: 14 }],
  });
  if (onPick) chart.on("click", (p) => { const r = days[p.dataIndex]; if (r) onPick(r); });
  new ResizeObserver(() => chart.resize()).observe(el);
}
