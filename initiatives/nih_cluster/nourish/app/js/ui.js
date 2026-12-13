// Rendering helpers: escaping, icons, a small SVG line chart, and file downloads.

export function esc(v) {
  return String(v ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

const PATHS = {
  today: 'M4 11.5 12 5l8 6.5V20a1 1 0 0 1-1 1h-5v-6h-4v6H5a1 1 0 0 1-1-1z',
  insights: 'M4 20V10m6 10V4m6 16v-7m4 7H3',
  experiments: 'M9 3h6M10 3v6L4.5 18.5A1.7 1.7 0 0 0 6 21h12a1.7 1.7 0 0 0 1.5-2.5L14 9V3M7 15h10',
  report: 'M7 3h7l5 5v12a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zm7 0v5h5M9 13h6M9 17h6',
  settings: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm7.4-3a7.4 7.4 0 0 0-.1-1.2l2-1.6-2-3.4-2.4 1a7.6 7.6 0 0 0-2-1.2L14.5 3h-5l-.4 2.6a7.6 7.6 0 0 0-2 1.2l-2.4-1-2 3.4 2 1.6a7.4 7.4 0 0 0 0 2.4l-2 1.6 2 3.4 2.4-1a7.6 7.6 0 0 0 2 1.2l.4 2.6h5l.4-2.6a7.6 7.6 0 0 0 2-1.2l2.4 1 2-3.4-2-1.6c.1-.4.1-.8.1-1.2z',
  plus: 'M12 5v14M5 12h14',
  check: 'M5 12.5 10 17 19 7',
  close: 'M6 6l12 12M18 6 6 18',
  back: 'M15 5l-7 7 7 7',
  lock: 'M7 11V8a5 5 0 0 1 10 0v3M5 11h14v10H5z',
};

export function icon(name, label = '') {
  const aria = label ? `role="img" aria-label="${esc(label)}"` : 'aria-hidden="true"';
  return `<svg class="icon" viewBox="0 0 24 24" ${aria}><path d="${PATHS[name]}"/></svg>`;
}

/**
 * Line chart of daily 0-10 values. series: [{label, values: [number|null], cls}], days: labels for the x axis.
 * shade: [{from, to, cls}] index ranges drawn as background bands (experiment periods).
 * marks: indices drawn as dots on the axis (flare days).
 */
export function lineChart({ days, series, shade = [], marks = [], title, height = 160 }) {
  const w = 340;
  const h = height;
  const pad = { l: 26, r: 8, t: 10, b: 22 };
  const n = Math.max(days.length, 2);
  const x = (i) => pad.l + (i * (w - pad.l - pad.r)) / (n - 1);
  const y = (v) => pad.t + ((10 - v) * (h - pad.t - pad.b)) / 10;
  const bands = shade
    .map((s) => `<rect class="band ${esc(s.cls)}" x="${x(s.from) - 2}" y="${pad.t}" width="${Math.max(x(s.to) - x(s.from) + 4, 2)}" height="${h - pad.t - pad.b}"/>`)
    .join('');
  const grid = [0, 5, 10]
    .map((v) => `<line class="grid" x1="${pad.l}" x2="${w - pad.r}" y1="${y(v)}" y2="${y(v)}"/><text class="axis" x="${pad.l - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`)
    .join('');
  const lines = series
    .map((s) => {
      let d = '';
      let pen = false;
      s.values.forEach((v, i) => {
        if (!Number.isFinite(v)) {
          pen = false;
          return;
        }
        d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
        pen = true;
      });
      return `<path class="line ${esc(s.cls ?? '')}" d="${d}"/>`;
    })
    .join('');
  const dots = marks.map((i) => `<circle class="mark" cx="${x(i)}" cy="${h - pad.b + 8}" r="3"/>`).join('');
  const first = days[0] ?? '';
  const last = days[days.length - 1] ?? '';
  const xlab = `<text class="axis" x="${pad.l}" y="${h - 2}">${esc(first)}</text><text class="axis" x="${w - pad.r}" y="${h - 2}" text-anchor="end">${esc(last)}</text>`;
  return `<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(title)}"><title>${esc(title)}</title>${bands}${grid}${lines}${dots}${xlab}</svg>`;
}

export function download(filename, content, type = 'application/octet-stream') {
  const blob = content instanceof Blob ? content : new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export function scoreWord(v) {
  if (!Number.isFinite(v)) return '';
  if (v === 0) return 'none';
  if (v <= 3) return 'mild';
  if (v <= 6) return 'moderate';
  return 'severe';
}
