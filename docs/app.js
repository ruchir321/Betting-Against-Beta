(() => {
  "use strict";

  const COLORS = {
    accent: "#4c8dff",
    emerald: "#34d399",
    rose: "#f87171",
    amber: "#fbbf24",
    violet: "#a78bfa",
    cyan: "#38bdf8",
    slate: "#94a3b8",
  };

  const state = {
    data: null,
    cumView: "oos",
    cumScale: "linear",
    rollingMetric: "sharpeAnnual",
    regionWindow: "fullSample",
    kfWeight: "valueWeighted",
    kfWindow: "fullSample",
  };

  const $ = (sel) => document.querySelector(sel);
  const fmtPct = (v, digits = 2, signed = true) => {
    const num = v * 100;
    const sign = signed && num > 0 ? "+" : "";
    return `${sign}${num.toFixed(digits)}%`;
  };
  const fmtNum = (v, digits = 2, signed = false) => {
    const sign = signed && v > 0 ? "+" : "";
    return `${sign}${Number(v).toFixed(digits)}`;
  };
  const fmtDollar = (v) => {
    if (v >= 1000) return `$${v.toFixed(0)}`;
    if (v >= 100) return `$${v.toFixed(1)}`;
    return `$${v.toFixed(2)}`;
  };
  const valClass = (v) => (v > 0 ? "pos" : v < 0 ? "neg" : "neutral");

  function setSegmentedActive(containerSel, attr, value) {
    const box = $(containerSel);
    if (!box) return;
    box.querySelectorAll(".seg-btn").forEach((btn) => {
      const match = btn.dataset[attr] === value;
      btn.classList.toggle("active", match);
      btn.setAttribute("aria-selected", String(match));
    });
  }

  function renderHeaderAndKpis(data) {
    const aqrMeta = data.meta.sources.aqr_bab;
    const usa = data.aqrRegions.USA;
    const full = usa.fullSample;
    const oos = usa.post2023;
    const rec = usa.recent;

    $("#meta-latest-badge").textContent = `Data through ${aqrMeta.latestMonth}`;
    $("#meta-refreshed").textContent = data.meta.refreshedAt.replace("T", " ").replace("Z", " UTC");
    $("#meta-oos-window").textContent = `${oos.startMonth} to ${oos.endMonth} (${oos.nMonths}m)`;

    const kpiAlpha = $("#kpi-usa-full-alpha");
    kpiAlpha.textContent = fmtPct(full.capm.alphaAnnual, 2);
    kpiAlpha.className = `kpi-value mono ${valClass(full.capm.alphaAnnual)}`;
    $("#kpi-usa-full-sub").textContent =
      `CAPM Alpha (t=${fmtNum(full.capm.alphaTStat, 2)}) · Sharpe ${fmtNum(full.moments.sharpeAnnual, 2)} · N=${full.nMonths}`;

    const kpiOos = $("#kpi-usa-oos-ret");
    kpiOos.textContent = fmtPct(oos.moments.annReturn, 2);
    kpiOos.className = `kpi-value mono ${valClass(oos.moments.annReturn)}`;
    $("#kpi-usa-oos-sub").textContent =
      `CAPM Alpha ${fmtPct(oos.capm.alphaAnnual, 2)} (t=${fmtNum(oos.capm.alphaTStat, 2)}) · Sharpe ${fmtNum(oos.moments.sharpeAnnual, 2)}`;

    const kpiLatest = $("#kpi-usa-latest");
    kpiLatest.textContent = fmtPct(rec.latestMonthReturn, 2);
    kpiLatest.className = `kpi-value mono ${valClass(rec.latestMonthReturn)}`;
    $("#kpi-usa-ytd").textContent =
      `${rec.latestMonth} · ${rec.ytdYear} YTD ${fmtPct(rec.ytdReturn, 2)} · T12M ${fmtPct(rec.trailing12mReturn, 2)}`;

    const kpiMdd = $("#kpi-usa-mdd");
    kpiMdd.textContent = fmtPct(full.moments.maxDrawdown, 2, false);
    kpiMdd.className = "kpi-value mono neg";
    $("#kpi-usa-mdd-sub").textContent =
      `${full.moments.maxDrawdownPeak} to ${full.moments.maxDrawdownTrough} · Full history`;
  }

  function buildLineSeriesConfig(data) {
    if (state.cumView === "oos") {
      const o = data.series.oosCum;
      $("#cum-chart-desc").textContent =
        `Out-of-sample growth of $1 invested at ${data.meta.oosCutoff} through ${o.dates[o.dates.length - 1]} (post-BAFI-508 classroom cutoff).`;
      return {
        dates: o.dates,
        series: [
          { name: "AQR USA BAB", values: o.aqrUsa, color: COLORS.accent, width: 2.4 },
          { name: "AQR Global BAB", values: o.aqrGlobal, color: COLORS.emerald, width: 2.0 },
          { name: "AQR Canada BAB", values: o.aqrCan, color: COLORS.amber, width: 1.8 },
          { name: "AQR Europe BAB", values: o.aqrEurope, color: COLORS.violet, width: 1.8 },
          { name: "US Mkt-RF", values: o.mktRf, color: COLORS.slate, width: 1.6, dash: "4 3" },
        ],
        oosCutoff: null,
        formatY: fmtDollar,
      };
    }

    if (state.cumView === "usa") {
      const u = data.series.aqrUsa;
      $("#cum-chart-desc").textContent =
        `Full-sample growth of $1 invested in AQR USA BAB vs. US Market Excess Return (${u.dates[0]} to ${u.dates[u.dates.length - 1]}).`;
      return {
        dates: u.dates,
        series: [
          { name: "AQR USA BAB", values: u.babCum, color: COLORS.accent, width: 2.2 },
          { name: "US Mkt-RF", values: u.mktCum, color: COLORS.slate, width: 1.7, dash: "4 3" },
        ],
        oosCutoff: data.meta.oosCutoff,
        formatY: fmtDollar,
      };
    }

    if (state.cumView === "regions") {
      const r = data.series.aqrRegionsCum;
      $("#cum-chart-desc").textContent =
        `Common-overlap growth of $1 across major AQR BAB regions (${r.dates[0]} to ${r.dates[r.dates.length - 1]}).`;
      return {
        dates: r.dates,
        series: [
          { name: "USA", values: r.USA, color: COLORS.accent, width: 2.2 },
          { name: "Global", values: r.Global, color: COLORS.emerald, width: 2.0 },
          { name: "Canada", values: r.CAN, color: COLORS.amber, width: 1.9 },
          { name: "Europe", values: r.Europe, color: COLORS.violet, width: 1.9 },
          { name: "Pacific", values: r.Pacific, color: COLORS.cyan, width: 1.8 },
        ],
        oosCutoff: data.meta.oosCutoff,
        formatY: fmtDollar,
      };
    }

    // Ken French Beta Quintiles
    const kf = data.series.kfQuintilesCum;
    const bucket = state.kfWeight === "valueWeighted" ? kf.vw : kf.ew;
    const wLabel = state.kfWeight === "valueWeighted" ? "Value-Weighted" : "Equal-Weighted";
    $("#cum-chart-desc").textContent =
      `Kenneth French ${wLabel} beta quintiles total-return growth of $1 (${kf.dates[0]} to ${kf.dates[kf.dates.length - 1]}).`;
    return {
      dates: kf.dates,
      series: [
        { name: "Lo 20 (Low Beta)", values: bucket["Lo 20"], color: COLORS.emerald, width: 2.2 },
        { name: "Qnt 2", values: bucket["Qnt 2"], color: COLORS.cyan, width: 1.6 },
        { name: "Qnt 3", values: bucket["Qnt 3"], color: COLORS.accent, width: 1.6 },
        { name: "Qnt 4", values: bucket["Qnt 4"], color: COLORS.amber, width: 1.6 },
        { name: "Hi 20 (High Beta)", values: bucket["Hi 20"], color: COLORS.rose, width: 2.0 },
      ],
      oosCutoff: data.meta.oosCutoff,
      formatY: fmtDollar,
    };
  }

  function renderMultiLineChart(svgEl, tooltipEl, wrapEl, cfg, useLog) {
    const W = 960;
    const H = Number(svgEl.getAttribute("viewBox").split(" ")[3]);
    const pad = { top: 18, right: 20, bottom: 32, left: 66 };
    const plotW = W - pad.left - pad.right;
    const plotH = H - pad.top - pad.bottom;

    const dates = cfg.dates;
    const n = dates.length;
    const allVals = cfg.series.flatMap((s) => s.values);
    let minY = Math.min(...allVals);
    let maxY = Math.max(...allVals);

    const effectiveLog = useLog && minY > 0;
    const mapVal = (v) => (effectiveLog ? Math.log10(Math.max(v, 1e-6)) : v);

    let yMin = mapVal(minY);
    let yMax = mapVal(maxY);
    if (Math.abs(yMax - yMin) < 1e-9) {
      yMin -= 0.1;
      yMax += 0.1;
    } else {
      const span = yMax - yMin;
      yMin -= span * 0.06;
      yMax += span * 0.06;
    }

    const xOf = (i) => pad.left + (i / Math.max(n - 1, 1)) * plotW;
    const yOf = (v) => pad.top + ((yMax - mapVal(v)) / (yMax - yMin)) * plotH;

    const parts = [];

    // Gridlines + Y ticks
    const tickCount = 5;
    for (let t = 0; t <= tickCount; t++) {
      const frac = t / tickCount;
      const yPos = pad.top + frac * plotH;
      const rawVal = effectiveLog ? Math.pow(10, yMax - frac * (yMax - yMin)) : yMax - frac * (yMax - yMin);
      parts.push(`<line class="grid-line" x1="${pad.left}" y1="${yPos.toFixed(1)}" x2="${W - pad.right}" y2="${yPos.toFixed(1)}" />`);
      parts.push(`<text class="axis-label" x="${pad.left - 8}" y="${(yPos + 4).toFixed(1)}" text-anchor="end">${cfg.formatY(rawVal)}</text>`);
    }

    // Zero line if applicable
    if (!effectiveLog && minY < 0 && maxY > 0) {
      const zy = yOf(0);
      parts.push(`<line class="zero-line" x1="${pad.left}" y1="${zy.toFixed(1)}" x2="${W - pad.right}" y2="${zy.toFixed(1)}" />`);
    }

    // Post-2023 OOS shaded band
    if (cfg.oosCutoff) {
      const idx = dates.findIndex((d) => d >= cfg.oosCutoff);
      if (idx >= 0 && idx < n - 1) {
        const xStart = xOf(idx);
        parts.push(`<rect class="oos-shade" x="${xStart.toFixed(1)}" y="${pad.top}" width="${(W - pad.right - xStart).toFixed(1)}" height="${plotH}" />`);
        parts.push(`<line class="oos-divider" x1="${xStart.toFixed(1)}" y1="${pad.top}" x2="${xStart.toFixed(1)}" y2="${H - pad.bottom}" />`);
      }
    }

    // X ticks
    const xTicks = 6;
    for (let t = 0; t <= xTicks; t++) {
      const idx = Math.round((t / xTicks) * (n - 1));
      const xPos = xOf(idx);
      parts.push(`<text class="axis-label" x="${xPos.toFixed(1)}" y="${H - 10}" text-anchor="middle">${dates[idx]}</text>`);
    }

    // Series paths (and optional area fill for single-series charts)
    cfg.series.forEach((s) => {
      const dStr = s.values
        .map((v, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(1)},${yOf(v).toFixed(1)}`)
        .join(" ");
      if (s.fill) {
        const baseY = !effectiveLog && minY < 0 && maxY > 0 ? yOf(0) : H - pad.bottom;
        const areaD = `${dStr} L${xOf(n - 1).toFixed(1)},${baseY.toFixed(1)} L${xOf(0).toFixed(1)},${baseY.toFixed(1)} Z`;
        parts.push(`<path d="${areaD}" fill="${s.fill}" />`);
      }
      const dashAttr = s.dash ? ` stroke-dasharray="${s.dash}"` : "";
      parts.push(`<path d="${dStr}" fill="none" stroke="${s.color}" stroke-width="${s.width || 2}"${dashAttr} stroke-linejoin="round" />`);
    });

    // Crosshair & hover overlay
    parts.push(`<line class="crosshair" id="${svgEl.id}-cross" x1="0" y1="${pad.top}" x2="0" y2="${H - pad.bottom}" style="display:none" />`);
    parts.push(`<rect x="${pad.left}" y="${pad.top}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor:crosshair" />`);

    svgEl.innerHTML = parts.join("");

    const cross = svgEl.querySelector(`#${svgEl.id}-cross`);
    const overlay = svgEl.lastElementChild;

    overlay.onmousemove = (ev) => {
      const rect = svgEl.getBoundingClientRect();
      const relX = ((ev.clientX - rect.left) / rect.width) * W;
      const clamped = Math.max(pad.left, Math.min(W - pad.right, relX));
      const idx = Math.round(((clamped - pad.left) / plotW) * (n - 1));
      const cx = xOf(idx);

      cross.setAttribute("x1", cx.toFixed(1));
      cross.setAttribute("x2", cx.toFixed(1));
      cross.style.display = "block";

      const rows = cfg.series
        .map(
          (s) => `
          <div class="tooltip-row">
            <span class="tooltip-key"><span class="tooltip-dot" style="background:${s.color}"></span>${s.name}</span>
            <span class="mono">${cfg.formatY(s.values[idx])}</span>
          </div>`
        )
        .join("");

      tooltipEl.innerHTML = `<div class="tooltip-title">${dates[idx]}</div>${rows}`;
      tooltipEl.hidden = false;

      const wrapRect = wrapEl.getBoundingClientRect();
      const tipX = ev.clientX - wrapRect.left + 14;
      const tipY = Math.max(8, ev.clientY - wrapRect.top - 24);
      const maxLeft = wrapRect.width - tooltipEl.offsetWidth - 12;
      tooltipEl.style.left = `${Math.min(tipX, Math.max(8, maxLeft))}px`;
      tooltipEl.style.top = `${tipY}px`;
    };

    overlay.onmouseleave = () => {
      cross.style.display = "none";
      tooltipEl.hidden = true;
    };
  }

  function renderCumChart() {
    const cfg = buildLineSeriesConfig(state.data);
    $("#cum-legend").innerHTML = cfg.series
      .map(
        (s) =>
          `<span class="legend-item"><span class="legend-swatch" style="background:${s.color}"></span>${s.name}</span>`
      )
      .join("");
    renderMultiLineChart(
      $("#cum-chart"),
      $("#cum-tooltip"),
      $("#cum-chart-wrap"),
      cfg,
      state.cumScale === "log"
    );
  }

  function renderRollingChart() {
    const r = state.data.series.rolling60m;
    const u = state.data.series.aqrUsa;
    let cfg;

    if (state.rollingMetric === "sharpeAnnual") {
      cfg = {
        dates: r.dates,
        series: [
          {
            name: "Rolling 60M Sharpe",
            values: r.sharpeAnnual,
            color: COLORS.accent,
            width: 2.0,
            fill: "rgba(76, 141, 255, 0.10)",
          },
        ],
        oosCutoff: state.data.meta.oosCutoff,
        formatY: (v) => fmtNum(v, 2),
      };
    } else if (state.rollingMetric === "capmAlphaAnnual") {
      cfg = {
        dates: r.dates,
        series: [
          {
            name: "Rolling 60M CAPM Alpha",
            values: r.capmAlphaAnnual,
            color: COLORS.emerald,
            width: 2.0,
            fill: "rgba(52, 211, 153, 0.10)",
          },
        ],
        oosCutoff: state.data.meta.oosCutoff,
        formatY: (v) => fmtPct(v, 1),
      };
    } else {
      cfg = {
        dates: u.dates,
        series: [
          {
            name: "Drawdown",
            values: u.drawdown,
            color: COLORS.rose,
            width: 1.8,
            fill: "rgba(248, 113, 113, 0.14)",
          },
        ],
        oosCutoff: state.data.meta.oosCutoff,
        formatY: (v) => fmtPct(v, 1, false),
      };
    }

    renderMultiLineChart(
      $("#rolling-chart"),
      $("#rolling-tooltip"),
      $("#rolling-chart-wrap"),
      cfg,
      false
    );
  }

  function renderRegionsTable() {
    const tbody = $("#regions-table tbody");
    const winKey = state.regionWindow;
    const rows = Object.entries(state.data.aqrRegions).map(([key, reg]) => {
      const w = reg[winKey];
      const m = w.moments;
      const c = w.capm;
      const f = w.ff3;
      const capmSig = Math.abs(c.alphaTStat) >= 1.96 ? "t-sig" : "";
      const ff3Sig = Math.abs(f.alphaTStat) >= 1.96 ? "t-sig" : "";
      return `
        <tr class="${key === "USA" ? "row-highlight" : ""}">
          <td>${reg.label}</td>
          <td class="mono">${w.startMonth}–${w.endMonth}</td>
          <td class="num">${w.nMonths}</td>
          <td class="num ${valClass(m.annReturn)}">${fmtPct(m.annReturn, 2)}</td>
          <td class="num">${fmtPct(m.annVol, 2, false)}</td>
          <td class="num ${valClass(m.sharpeAnnual)}">${fmtNum(m.sharpeAnnual, 2)}</td>
          <td class="num ${valClass(c.alphaAnnual)}">${fmtPct(c.alphaAnnual, 2)}<span class="t-badge ${capmSig}">(${fmtNum(c.alphaTStat, 2)})</span></td>
          <td class="num ${valClass(f.alphaAnnual)}">${fmtPct(f.alphaAnnual, 2)}<span class="t-badge ${ff3Sig}">(${fmtNum(f.alphaTStat, 2)})</span></td>
          <td class="num">${fmtNum(c.betaMkt, 2)}</td>
          <td class="num neg">${fmtPct(m.maxDrawdown, 1, false)}</td>
        </tr>`;
    });
    tbody.innerHTML = rows.join("");
  }

  function renderKenFrenchSection() {
    const bucket = state.data.kenFrenchBeta[state.kfWeight].quintiles;
    const winKey = state.kfWindow;
    const tbody = $("#kf-table tbody");

    tbody.innerHTML = bucket
      .map((q) => {
        const w = q[winKey];
        const m = w.moments;
        const c = w.capm;
        const f = w.ff3;
        const capmSig = Math.abs(c.alphaTStat) >= 1.96 ? "t-sig" : "";
        const ff3Sig = Math.abs(f.alphaTStat) >= 1.96 ? "t-sig" : "";
        return `
          <tr class="${q.isSpread ? "row-highlight" : ""}">
            <td>${q.name}</td>
            <td class="num ${valClass(m.annReturn)}">${fmtPct(m.annReturn, 2)}</td>
            <td class="num ${valClass(m.sharpeAnnual)}">${fmtNum(m.sharpeAnnual, 2)}</td>
            <td class="num">${fmtNum(c.betaMkt, 2)}</td>
            <td class="num ${valClass(c.alphaAnnual)}">${fmtPct(c.alphaAnnual, 2)}<span class="t-badge ${capmSig}">(${fmtNum(c.alphaTStat, 2)})</span></td>
            <td class="num ${valClass(f.alphaAnnual)}">${fmtPct(f.alphaAnnual, 2)}<span class="t-badge ${ff3Sig}">(${fmtNum(f.alphaTStat, 2)})</span></td>
            <td class="num">${fmtNum(c.r2Pct, 1)}</td>
          </tr>`;
      })
      .join("");

    renderSmlChart(bucket.filter((q) => !q.isSpread), winKey);
  }

  function renderSmlChart(quintiles, winKey) {
    const svg = $("#sml-chart");
    const tooltip = $("#sml-tooltip");
    const wrap = $("#sml-chart-wrap");
    const W = 440;
    const H = 290;
    const pad = { top: 22, right: 24, bottom: 38, left: 54 };
    const plotW = W - pad.left - pad.right;
    const plotH = H - pad.top - pad.bottom;

    const pts = quintiles.map((q) => ({
      name: q.name,
      beta: q[winKey].capm.betaMkt,
      ret: q[winKey].moments.annReturn,
      alpha: q[winKey].capm.alphaAnnual,
      tStat: q[winKey].capm.alphaTStat,
    }));

    // Implied market excess return from Qnt 3 (beta ~ 1) or CAPM equation: E[r] - alpha = beta * E[mkt]
    const impliedMkt =
      pts.reduce((acc, p) => acc + (p.ret - p.alpha) / p.beta, 0) / pts.length;

    const betas = pts.map((p) => p.beta);
    const rets = pts.map((p) => p.ret);
    const minX = Math.max(0, Math.min(...betas) - 0.15);
    const maxX = Math.max(...betas) + 0.15;
    const theoAtMax = impliedMkt * maxX;
    const theoAtMin = impliedMkt * minX;
    const minY = Math.min(0, ...rets, theoAtMin) - 0.02;
    const maxY = Math.max(...rets, theoAtMax) + 0.02;

    const xOf = (b) => pad.left + ((b - minX) / (maxX - minX)) * plotW;
    const yOf = (r) => pad.top + ((maxY - r) / (maxY - minY)) * plotH;

    const parts = [];
    for (let i = 0; i <= 4; i++) {
      const frac = i / 4;
      const yPos = pad.top + frac * plotH;
      const val = maxY - frac * (maxY - minY);
      parts.push(`<line class="grid-line" x1="${pad.left}" y1="${yPos.toFixed(1)}" x2="${W - pad.right}" y2="${yPos.toFixed(1)}" />`);
      parts.push(`<text class="axis-label" x="${pad.left - 8}" y="${(yPos + 4).toFixed(1)}" text-anchor="end">${fmtPct(val, 0, false)}</text>`);
    }

    for (let i = 0; i <= 4; i++) {
      const frac = i / 4;
      const xPos = pad.left + frac * plotW;
      const bVal = minX + frac * (maxX - minX);
      parts.push(`<text class="axis-label" x="${xPos.toFixed(1)}" y="${H - 18}" text-anchor="middle">${bVal.toFixed(2)}</text>`);
    }
    parts.push(`<text class="axis-label" x="${pad.left + plotW / 2}" y="${H - 3}" text-anchor="middle">CAPM Market Beta</text>`);

    // Theoretical CAPM SML line
    parts.push(
      `<line x1="${xOf(minX).toFixed(1)}" y1="${yOf(theoAtMin).toFixed(1)}" x2="${xOf(maxX).toFixed(1)}" y2="${yOf(theoAtMax).toFixed(1)}" stroke="${COLORS.slate}" stroke-width="1.5" stroke-dasharray="5 4" />`
    );

    // Empirical line connecting quintiles
    const empPath = pts
      .map((p, i) => `${i === 0 ? "M" : "L"}${xOf(p.beta).toFixed(1)},${yOf(p.ret).toFixed(1)}`)
      .join(" ");
    parts.push(`<path d="${empPath}" fill="none" stroke="${COLORS.accent}" stroke-width="2" />`);

    // Points
    const dotColors = [COLORS.emerald, COLORS.cyan, COLORS.accent, COLORS.amber, COLORS.rose];
    pts.forEach((p, i) => {
      const cx = xOf(p.beta).toFixed(1);
      const cy = yOf(p.ret).toFixed(1);
      parts.push(
        `<circle class="sml-pt" data-idx="${i}" cx="${cx}" cy="${cy}" r="6" fill="${dotColors[i]}" stroke="#0d1017" stroke-width="2" style="cursor:pointer" />`
      );
      parts.push(
        `<text class="axis-label" x="${cx}" y="${(Number(cy) - 10).toFixed(1)}" text-anchor="middle">${p.name}</text>`
      );
    });

    svg.innerHTML = parts.join("");

    svg.querySelectorAll(".sml-pt").forEach((el) => {
      el.addEventListener("mouseenter", (ev) => {
        const p = pts[Number(el.dataset.idx)];
        tooltip.innerHTML = `
          <div class="tooltip-title">${p.name}</div>
          <div class="tooltip-row"><span class="tooltip-key">CAPM Beta</span><span class="mono">${fmtNum(p.beta, 2)}</span></div>
          <div class="tooltip-row"><span class="tooltip-key">Ann. Excess</span><span class="mono">${fmtPct(p.ret, 2)}</span></div>
          <div class="tooltip-row"><span class="tooltip-key">CAPM Alpha</span><span class="mono ${valClass(p.alpha)}">${fmtPct(p.alpha, 2)} (t=${fmtNum(p.tStat, 2)})</span></div>`;
        tooltip.hidden = false;
        const wrapRect = wrap.getBoundingClientRect();
        tooltip.style.left = `${Math.min(ev.clientX - wrapRect.left + 12, wrapRect.width - 180)}px`;
        tooltip.style.top = `${Math.max(8, ev.clientY - wrapRect.top - 24)}px`;
      });
      el.addEventListener("mouseleave", () => {
        tooltip.hidden = true;
      });
    });
  }

  function renderRegimes() {
    $("#regime-list").innerHTML = state.data.regimes
      .map(
        (r) => `
        <div class="regime-card">
          <div>
            <div class="regime-name">${r.label}</div>
            <div class="regime-dates mono">${r.startMonth} to ${r.endMonth} (${r.nMonths}m)</div>
          </div>
          <div>
            <div class="regime-metric-label">BAB Ann. Ret</div>
            <div class="regime-metric-val mono ${valClass(r.babAnnReturn)}">${fmtPct(r.babAnnReturn, 2)}</div>
          </div>
          <div>
            <div class="regime-metric-label">BAB Sharpe</div>
            <div class="regime-metric-val mono ${valClass(r.babSharpe)}">${fmtNum(r.babSharpe, 2)}</div>
          </div>
          <div>
            <div class="regime-metric-label">Mkt-RF Ann.</div>
            <div class="regime-metric-val mono ${valClass(r.mktAnnReturn)}">${fmtPct(r.mktAnnReturn, 2)}</div>
          </div>
        </div>`
      )
      .join("");
  }

  function renderBaseline() {
    const b = state.data.classroomBaseline;
    const usa = state.data.aqrRegions.USA.fullSample;
    $("#baseline-card").innerHTML = `
      <div class="baseline-grid">
        <div class="baseline-stat">
          <div class="baseline-stat-label">BAFI-508 CRSP Sample</div>
          <div class="baseline-stat-val mono">${b.startMonth}–${b.endMonth} (${b.nMonths}m)</div>
        </div>
        <div class="baseline-stat">
          <div class="baseline-stat-label">BAFI-508 CAPM Alpha</div>
          <div class="baseline-stat-val mono pos">${fmtPct(b.babCapm.alphaAnnual, 2)} (t=${fmtNum(b.babCapm.alphaTStat, 2)})</div>
        </div>
        <div class="baseline-stat">
          <div class="baseline-stat-label">BAFI-508 FF3 Alpha</div>
          <div class="baseline-stat-val mono pos">${fmtPct(b.babFf3.alphaAnnual, 2)} (t=${fmtNum(b.babFf3.alphaTStat, 2)})</div>
        </div>
        <div class="baseline-stat">
          <div class="baseline-stat-label">BAFI-508 Residual Mkt Beta</div>
          <div class="baseline-stat-val mono">${fmtNum(b.babCapm.betaMkt, 3)} (vs AQR ${fmtNum(usa.capm.betaMkt, 3)})</div>
        </div>
      </div>
      <div class="baseline-note">
        <strong>Methodology delta:</strong> The frozen UBC Sauder BAFI-508 notebook uses equal-weighted CRSP half-sample portfolios with fixed 2:1 leverage (<code>${b.formula}</code>), leaving a residual market beta of <code>${fmtNum(b.babCapm.betaMkt, 3)}</code>. Live AQR BAB dynamically rescales each leg by <code>1 / beta</code> with rank weights to target ex-ante beta neutrality, while Kenneth French beta quintiles isolate unlevered Security Market Line flattening.
      </div>`;
  }

  function bindControls() {
    $("#cum-tabs").addEventListener("click", (e) => {
      const btn = e.target.closest(".seg-btn");
      if (!btn) return;
      state.cumView = btn.dataset.view;
      setSegmentedActive("#cum-tabs", "view", state.cumView);
      if (state.cumView === "usa" || state.cumView === "kf" || state.cumView === "regions") {
        state.cumScale = "log";
      } else {
        state.cumScale = "linear";
      }
      setSegmentedActive("#scale-toggle", "scale", state.cumScale);
      renderCumChart();
    });

    $("#scale-toggle").addEventListener("click", (e) => {
      const btn = e.target.closest(".seg-btn");
      if (!btn) return;
      state.cumScale = btn.dataset.scale;
      setSegmentedActive("#scale-toggle", "scale", state.cumScale);
      renderCumChart();
    });

    $("#rolling-tabs").addEventListener("click", (e) => {
      const btn = e.target.closest(".seg-btn");
      if (!btn) return;
      state.rollingMetric = btn.dataset.metric;
      setSegmentedActive("#rolling-tabs", "metric", state.rollingMetric);
      renderRollingChart();
    });

    $("#region-window-toggle").addEventListener("click", (e) => {
      const btn = e.target.closest(".seg-btn");
      if (!btn) return;
      state.regionWindow = btn.dataset.window;
      setSegmentedActive("#region-window-toggle", "window", state.regionWindow);
      renderRegionsTable();
    });

    $("#kf-weight-toggle").addEventListener("click", (e) => {
      const btn = e.target.closest(".seg-btn");
      if (!btn) return;
      state.kfWeight = btn.dataset.weight;
      setSegmentedActive("#kf-weight-toggle", "weight", state.kfWeight);
      renderKenFrenchSection();
      if (state.cumView === "kf") renderCumChart();
    });

    $("#kf-window-toggle").addEventListener("click", (e) => {
      const btn = e.target.closest(".seg-btn");
      if (!btn) return;
      state.kfWindow = btn.dataset.window;
      setSegmentedActive("#kf-window-toggle", "window", state.kfWindow);
      renderKenFrenchSection();
    });
  }

  async function init() {
    try {
      const resp = await fetch("data/bab-live.json", { cache: "no-cache" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status} loading data/bab-live.json`);
      state.data = await resp.json();
      renderHeaderAndKpis(state.data);
      renderCumChart();
      renderRollingChart();
      renderRegionsTable();
      renderKenFrenchSection();
      renderRegimes();
      renderBaseline();
      bindControls();
    } catch (err) {
      const banner = $("#error-banner");
      banner.textContent = `Failed to load live BAB dataset: ${err.message}`;
      banner.hidden = false;
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
