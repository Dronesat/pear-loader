import csv
import json
import os
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from pear_loader.dataset import Dataset

MEASURES = {"job_count": "Jobs", "raw_cpu_time": "CPU hours",
            "raw_wc_time": "Wall-clock hours", "vm_count": "VMs"}
TOP_SITES = 30  # sites offered in the page's filter


def last_time(csv_file):
    """Return the time in the last row, reading only the end of the file"""
    with open(csv_file, "rb") as f:
        f.seek(-min(os.path.getsize(csv_file), 65536), os.SEEK_END)
        return int(f.read().splitlines()[-1].split(b",")[1])


def add_up(csv_file, last_real):
    """Read the file once, adding up each measure per month and site"""
    months = defaultdict(lambda: defaultdict(lambda: [0.0] * len(MEASURES)))
    closeup = defaultdict(lambda: defaultdict(lambda: [0.0] * len(MEASURES)))
    month_of = {}  # time -> month number; converting every row's date would be slow
    rows = synthetic = 0
    first_synthetic = None
    with open(csv_file, newline="") as f:
        reader = csv.reader(f)
        col = {name: i for i, name in enumerate(next(reader))}
        measure_cols = [(i, col[name]) for i, name in enumerate(MEASURES)]
        for row in reader:
            rows += 1
            time, site = int(row[col["time"]]), row[col["site"]]
            if time not in month_of:
                date = datetime.fromtimestamp(time // 10**9, timezone.utc)
                month_of[time] = date.year * 12 + date.month - 1
            month = month_of[time]
            groups = [months[month]]
            if time > last_real:
                synthetic += 1
                first_synthetic = first_synthetic or month
                if month == first_synthetic:
                    groups.append(closeup[time])
            for i, c in measure_cols:
                if row[c]:
                    value = float(row[c])
                    for group in groups:
                        group[site][i] += value
                        group["All sites"][i] += value
            if rows % 500_000 == 0:
                print(f"\r{rows:,} rows read", end="", flush=True)
    print(f"\r{rows:,} rows read")
    return rows, synthetic, months, closeup


def build_page(csv_file, last_real):
    """Return the HTML page for one generated file"""
    rows, synthetic, months, closeup = add_up(csv_file, last_real)
    if not synthetic:
        raise SystemExit(f"{csv_file} has no synthetic rows")
    last = datetime.fromtimestamp(last_real // 10**9, timezone.utc)
    last_month = last.year * 12 + last.month - 1

    # Offer the sites with the most CPU time in the last real year
    cpu = list(MEASURES).index("raw_cpu_time")
    busiest = defaultdict(float)
    for month in range(last_month - 11, last_month + 1):
        for site, values in months[month].items():
            busiest[site] += values[cpu]
    sites = sorted(busiest, key=busiest.get, reverse=True)[:TOP_SITES + 1]

    def series(groups, keys):
        """{site: [one list of values per measure]}, with 0 where a site has no rows"""
        zero = [0] * len(MEASURES)
        return {site: [[round(groups[k].get(site, zero)[i], 2) for k in keys]
                       for i in range(len(MEASURES))] for site in sites}

    month_keys, times = range(min(months), max(months) + 1), sorted(closeup)
    data = {
        "file": Path(csv_file).name, "rows": rows, "synthetic": synthetic,
        "measures": list(MEASURES.values()), "sites": sites,
        "firstMonth": min(months), "lastReal": last_month,
        "months": series(months, month_keys),
        "times": [t // 10**6 for t in times], "closeup": series(closeup, times),
    }
    # "<" is escaped so that no site name can close the <script> tag
    return PAGE.replace("__DATA__", json.dumps(data).replace("<", "\\u003c"))


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Synthetic data preview</title>
<style>
:root { color-scheme: light dark; --bg: #f6f6f4; --card: #fff; --ink: #191919; --soft: #666;
  --grid: #e4e4e1; --allowed: #dcdcd8; --real: #257de0; --synth: #f47230; }
@media (prefers-color-scheme: dark) { :root { --bg: #111; --card: #191919; --ink: #efefef;
  --soft: #9c9c9c; --grid: #2e2e2e; --allowed: #3a3a3a; --real: #338ced; --synth: #e76624; } }
body { font: 15px/1.5 system-ui, sans-serif; background: var(--bg); color: var(--ink);
  max-width: 1000px; margin: 0 auto; padding: 24px 16px; }
h1 { font-size: 22px; margin: 0; } h2 { font-size: 16px; margin: 0; }
p { color: var(--soft); margin: 2px 0 10px; }
section { background: var(--card); border-radius: 8px; padding: 16px; margin-top: 16px; }
label { margin-right: 16px; } select { font: inherit; padding: 4px; }
svg { width: 100%; display: block; } svg text { fill: var(--soft); font-size: 12px; }
.key { display: inline-block; width: 14px; height: 10px; border-radius: 2px; margin: 0 6px 0 14px; }
.key:first-child { margin-left: 0; }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th, td { text-align: right; padding: 4px 8px; border-bottom: 1px solid var(--grid); }
th:first-child, td:first-child { text-align: left; }
#tip { position: fixed; display: none; pointer-events: none; white-space: pre; background: var(--ink);
  color: var(--card); padding: 6px 10px; border-radius: 6px; font-size: 13px; }
</style></head><body>
<h1>Synthetic data preview</h1><p id="about"></p>
<label>Site <select id="site"></select></label><label>Measure <select id="measure"></select></label>
<section><h2>Every month, real then synthetic</h2>
  <p><span class="key" style="background:var(--real)"></span>Real
     <span class="key" style="background:var(--synth)"></span>Synthetic.
     The synthetic part should repeat the last real year.</p>
  <svg id="history"></svg></section>
<section><h2>Each calendar month against the real month it copies</h2>
  <p><span class="key" style="background:var(--real);height:3px;vertical-align:middle"></span>Last real year
     <span class="key" style="background:var(--synth)"></span>Synthetic, lowest to highest
     <span class="key" style="background:var(--allowed)"></span>Allowed range, &plusmn;20%</p>
  <svg id="season"></svg></section>
<section><h2 id="closeTitle"></h2><p id="closeNote"></p><svg id="close"></svg></section>
<section><h2>The same numbers as a table</h2><table id="table"></table></section>
<div id="tip"></div>
<script>
const D = __DATA__;
const $ = id => document.getElementById(id);
const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
const W = 960, H = 280, L = 56, R = 8, T = 10, B = 26;
const short = v => Intl.NumberFormat("en", {notation: "compact", maximumSignificantDigits: 3}).format(v);
const full = v => Math.round(v).toLocaleString("en");
const monthName = m => MONTHS[m % 12] + " " + Math.floor(m / 12);
const percent = (v, base) => base ? (v >= base ? "+" : "") + ((v / base - 1) * 100).toFixed(1) + "%" : "-";

function add(parent, tag, attrs, text) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const k in attrs) el.setAttribute(k, attrs[k]);
  if (text !== undefined) el.textContent = text;
  return parent.appendChild(el);
}

// Draw the axes and the hover layer; returns the y scale. x(i) is the centre of item i
function frame(svg, n, lo, hi, x, labels, tip) {
  svg.replaceChildren();
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  if (hi <= lo) hi = lo + 1;
  const y = v => H - B - (v - lo) / (hi - lo) * (H - B - T);
  const raw = (hi - lo) / 4, power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].find(s => s * power >= raw) * power;
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
    add(svg, "line", {x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: "var(--grid)"});
    add(svg, "text", {x: L - 8, y: y(v) + 4, "text-anchor": "end"}, short(v));
  }
  for (const [i, text] of labels) add(svg, "text", {x: x(i), y: H - 6, "text-anchor": "middle"}, text);
  const cursor = add(svg, "line", {y1: T, y2: H - B, stroke: "var(--soft)", visibility: "hidden"});
  svg.onpointermove = e => {
    const box = svg.getBoundingClientRect();
    const at = (e.clientX - box.left) / box.width * W;
    const i = Math.max(0, Math.min(n - 1, Math.floor((at - L) / (W - L - R) * n)));
    cursor.setAttribute("x1", x(i)); cursor.setAttribute("x2", x(i));
    cursor.setAttribute("visibility", "visible");
    $("tip").textContent = tip(i);
    $("tip").style.display = "block";
    $("tip").style.left = Math.min(e.clientX + 14, innerWidth - $("tip").offsetWidth - 8) + "px";
    $("tip").style.top = e.clientY + 14 + "px";
  };
  svg.onpointerleave = () => {
    $("tip").style.display = "none"; cursor.setAttribute("visibility", "hidden");
  };
  return y;
}
const centres = n => i => L + (i + 0.5) * (W - L - R) / n;
const path = (values, from, x, y) =>
  values.map((v, i) => (i ? "L" : "M") + x(from + i).toFixed(1) + " " + y(v).toFixed(1)).join("");
const line = (svg, d, color) =>
  add(svg, "path", {d, fill: "none", stroke: color, "stroke-width": 2, "stroke-linejoin": "round"});

function draw() {
  const site = $("site").value, m = +$("measure").value;
  const values = D.months[site][m], n = values.length, split = D.lastReal - D.firstMonth + 1;

  // 1. Every month
  let x = centres(n), years = n / 12, every = [1, 2, 5, 10, 20, 50].find(s => years / s <= 14) || 100;
  let labels = values.map((_, i) => [i, D.firstMonth + i])
    .filter(([, k]) => k % 12 === 0 && k / 12 % every === 0).map(([i, k]) => [i, k / 12]);
  let y = frame($("history"), n, Math.min(0, ...values), Math.max(...values), x, labels,
    i => `${monthName(D.firstMonth + i)} (${i < split ? "real" : "synthetic"})\n${full(values[i])}`);
  line($("history"), path(values.slice(0, split), 0, x, y), "var(--real)");
  line($("history"), path(values.slice(split), split, x, y), "var(--synth)");

  // 2. Calendar months, in the order they were generated
  const season = [...Array(12).keys()].map(i => {
    const real = values[split - 12 + i], made = [];
    for (let k = split + i; k < n; k += 12) made.push(values[k]);
    return {name: MONTHS[(D.lastReal + 1 + i) % 12], real, made,
            lo: Math.min(...made), hi: Math.max(...made)};
  });
  const all = season.flatMap(s => [s.real * 0.8, s.real * 1.2, ...s.made]);
  const lo = Math.min(...all), hi = Math.max(...all);
  x = centres(12);
  const svg = $("season");
  const range = s => s.made.length ? `${full(s.lo)} to ${full(s.hi)}` : "none";
  y = frame(svg, 12, Math.max(0, lo - (hi - lo) * 0.1), hi, x, season.map((s, i) => [i, s.name]),
    i => `${season[i].name}\nReal: ${full(season[i].real)}\nSynthetic: ${range(season[i])}`);
  season.forEach((s, i) => {
    const bar = (a, b, w, fill, min) => {
      const h = Math.max(min, y(a) - y(b)), mid = (y(a) + y(b)) / 2;
      add(svg, "rect", {x: x(i) - w / 2, y: mid - h / 2, width: w, height: h, rx: 3, fill});
    };
    bar(s.real * 0.8, s.real * 1.2, 44, "var(--allowed)", 1);
    if (s.made.length) bar(s.lo, s.hi, 18, "var(--synth)", 8);
    add(svg, "line", {x1: x(i) - 22, x2: x(i) + 22, y1: y(s.real), y2: y(s.real),
                      stroke: "var(--real)", "stroke-width": 2.5});
  });

  // 3. Inside the first synthetic month
  const parts = D.closeup[site][m], count = parts.length, hourly = count > 31;
  const total = parts.reduce((a, b) => a + b, 0), real = season[0].real;
  $("closeTitle").textContent = `Inside ${monthName(D.lastReal + 1)}, ${hourly ? "hour by hour" : "day by day"}`;
  $("closeNote").textContent = `These ${count} parts add up to ${full(total)}. ` +
    `The real ${monthName(D.lastReal - 11)} was ${full(real)} (${percent(total, real)}).`;
  const when = i => new Date(D.times[i]).toISOString().slice(0, hourly ? 16 : 10).replace("T", " ");
  const perDay = hourly ? 24 : 1;
  labels = parts.map((_, i) => [i, i / perDay + 1]).filter(([i]) => i % (2 * perDay) === 0);
  x = centres(count);
  y = frame($("close"), count, Math.min(0, ...parts), Math.max(...parts), x, labels,
    i => `${when(i)}\n${full(parts[i])}`);
  if (hourly) line($("close"), path(parts, 0, x, y), "var(--synth)");
  else parts.forEach((v, i) => add($("close"), "rect", {x: x(i) - 11, width: 22, rx: 3,
    y: Math.min(y(v), y(0)), height: Math.abs(y(0) - y(v)), fill: "var(--synth)"}));

  // 4. Table
  const table = $("table");
  table.replaceChildren();
  const addRow = (cells, tag) => {
    const tr = table.insertRow();
    for (const c of cells) tr.appendChild(document.createElement(tag)).textContent = c;
  };
  addRow(["Month", "Last real year", "Synthetic average", "Difference", "Synthetic range", "Months made"], "th");
  for (const s of season) {
    const mean = s.made.reduce((a, b) => a + b, 0) / s.made.length;
    addRow([s.name, full(s.real), s.made.length ? full(mean) : "-",
            s.made.length ? percent(mean, s.real) : "-", range(s), s.made.length], "td");
  }
}

D.sites.forEach(s => $("site").add(new Option(s || "(no site name)", s)));
D.measures.forEach((name, i) => $("measure").add(new Option(name, i)));
$("about").textContent = `${D.file}: ${full(D.rows - D.synthetic)} real rows + ${full(D.synthetic)} ` +
  `synthetic rows = ${(D.rows / (D.rows - D.synthetic)).toFixed(2)}x`;
$("site").onchange = $("measure").onchange = draw;
draw();
</script></body></html>
"""

def main():
    """Ask which generated CSV to view, then writes its chart page"""
    real = Path(Dataset().csv_file)
    files = sorted(f for f in real.parent.glob(f"{real.stem}-x*.csv") if ".partial" not in f.name)
    if not files:
        raise SystemExit("No generated files found. Choose 'Generate synthetic data' in the menu first")
    for i, file in enumerate(files, start=1):
        print(f"{i}. {file.name}")
    options = {str(i): file for i, file in enumerate(files, start=1)}
    choice = input("Choose a file: ").strip()
    while choice not in options:
        choice = input(f"Please enter one of {', '.join(options)}: ").strip()
    csv_file = options[choice]
    page = csv_file.with_suffix(".html")
    page.write_text(build_page(csv_file, last_time(real)), encoding="utf-8")
    print(f"Created {page}. Open it in a browser")

if __name__ == "__main__":
    main()