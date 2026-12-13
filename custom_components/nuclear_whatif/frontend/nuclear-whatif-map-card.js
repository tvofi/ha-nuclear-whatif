/**
 * Nuclear What-If map card.
 *
 * Shows the price of every bidding zone and the flow on every border, for the actual
 * market or one of the integration's hypothetical scenarios, on a map of the Nord Pool
 * area. Data comes from the integration's `nuclear_whatif/map_data` websocket command.
 * No build step and no dependencies: a plain custom element with an inline SVG map.
 */
import { GEOMETRY } from "./map-geometry.js";

const CARD_VERSION = "0.3.0";
const TAG = "nuclear-whatif-map-card";
const REFRESH_MS = 5 * 60 * 1000;
const NOW_TICK_MS = 30 * 1000;
const PLAY_STEP_MS = 280;
const SVG_NS = "http://www.w3.org/2000/svg";

const OUTER_LABEL = { CEPS: "CZ" };
const ZONE_LABEL = { GER: "DE-LU" };
const SCENARIO_KEYS = ["actual", "s1", "s2", "s3", "s2_full", "s3_full", "s4"];
const SCENARIO_LABEL = {
  actual: "Actual",
  s1: "S1",
  s2: "S2",
  s3: "S3",
  s2_full: "S2-full",
  s3_full: "S3-full",
  s4: "S4",
};

// Price scale: cool (cheap) to hot (expensive). Delta scale: cheaper (teal) to dearer (red).
const PRICE_STOPS = ["#2b6cb0", "#1fa2c9", "#2bc3a4", "#9fd356", "#f6d33c", "#f59e2a", "#e4572e", "#b5179e"];
const DELTA_NEG = ["#0f766e", "#14b8a6", "#99e4d9"];
const DELTA_POS = ["#fbc4a5", "#f97350", "#c2261b"];
const DELTA_ZERO_LIGHT = "#c9ced6";
const DELTA_ZERO_DARK = "#4b5361";

const UNITS = {
  eur_mwh: { label: "€/MWh", factor: 1, digits: 1 },
  cent_kwh: { label: "c/kWh", factor: 0.1, digits: 2 },
};

// ---------------------------------------------------------------- helpers
const hexToRgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const rgbToHex = (c) => "#" + c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
function ramp(stops, t) {
  t = Math.min(1, Math.max(0, Number.isFinite(t) ? t : 0));
  const x = t * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(x));
  const a = hexToRgb(stops[i]);
  const b = hexToRgb(stops[i + 1]);
  const f = x - i;
  return rgbToHex(a.map((v, k) => v + (b[k] - v) * f));
}
function quantile(sorted, q) {
  if (!sorted.length) return 0;
  const p = (sorted.length - 1) * q;
  const lo = Math.floor(p);
  const hi = Math.ceil(p);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (p - lo);
}
function niceStep(range) {
  const raw = range / 4;
  const mag = 10 ** Math.floor(Math.log10(Math.max(raw, 1e-9)));
  return [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || mag * 10;
}
const el = (tag, attrs = {}, parent) => {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (parent) parent.appendChild(node);
  return node;
};
const esc = (s) =>
  String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const zoneName = (z) => ZONE_LABEL[z] || OUTER_LABEL[z] || z;

// ---------------------------------------------------------------- card
class NuclearWhatIfMapCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._data = null;
    this._error = null;
    this._series = null;
    this._mode = "price";
    this._idx = 0;
    this._follow = true; // the time cursor follows "now" until the user scrubs
    this._day = null; // null = today
    this._zone = null;
    this._playing = null;
    this._built = false;
    this._loading = false;
  }

  // ------------------------------------------------------------ HA card API
  static getStubConfig() {
    return {};
  }

  static getConfigForm() {
    const select = (options) => ({ select: { mode: "dropdown", options } });
    return {
      schema: [
        { name: "title", selector: { text: {} } },
        {
          type: "grid",
          name: "",
          schema: [
            {
              name: "scenario",
              selector: select(SCENARIO_KEYS.map((k) => ({ value: k, label: SCENARIO_LABEL[k] }))),
            },
            {
              name: "mode",
              selector: select([
                { value: "price", label: "Price" },
                { value: "delta", label: "Change vs. actual" },
              ]),
            },
            { name: "zone", selector: { text: {} } },
            {
              name: "unit",
              selector: select([
                { value: "eur_mwh", label: "€/MWh" },
                { value: "cent_kwh", label: "c/kWh (euro cent)" },
              ]),
            },
          ],
        },
        {
          type: "grid",
          name: "",
          schema: [
            { name: "hide_flows", selector: { boolean: {} } },
            { name: "no_animation", selector: { boolean: {} } },
            { name: "hide_neighbours", selector: { boolean: {} } },
          ],
        },
      ],
      computeLabel: (s) =>
        ({
          title: "Title",
          scenario: "Initial scenario",
          mode: "Initial view",
          zone: "Highlighted zone (e.g. SE3)",
          unit: "Unit",
          hide_flows: "Hide power flows",
          no_animation: "Don't animate flows",
          hide_neighbours: "Hide coupled neighbours",
        })[s.name],
    };
  }

  setConfig(config) {
    if (config.unit && !UNITS[config.unit]) throw new Error(`Unknown unit: ${config.unit}`);
    if (config.mode && !["price", "delta"].includes(config.mode)) {
      throw new Error(`Unknown mode: ${config.mode}`);
    }
    const prev = this._config;
    this._config = {
      title: "Nordic prices · what if?",
      unit: "eur_mwh",
      ...config,
    };
    if (!prev || prev.scenario !== config.scenario) this._series = config.scenario || null;
    if (!prev || prev.mode !== config.mode) this._mode = config.mode || "price";
    if (!prev || prev.zone !== config.zone) this._zone = (config.zone || "").toUpperCase() || null;
    if (this._built) {
      this._build();
      this._render();
    }
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._fetch();
  }

  get hass() {
    return this._hass;
  }

  getCardSize() {
    return 10;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  connectedCallback() {
    if (!this._built) this._build();
    this._refreshTimer = setInterval(() => this._fetch(), REFRESH_MS);
    this._nowTimer = setInterval(() => this._tickNow(), NOW_TICK_MS);
    if (this._hass && !this._data) this._fetch();
    this._render();
  }

  disconnectedCallback() {
    clearInterval(this._refreshTimer);
    clearInterval(this._nowTimer);
    this._stop();
  }

  // ------------------------------------------------------------ data
  async _fetch() {
    if (!this._hass || this._loading) return;
    this._loading = true;
    try {
      const msg = { type: "nuclear_whatif/map_data" };
      if (this._day) msg.day = this._day;
      const data = await this._hass.callWS(msg);
      this._error = null;
      this._setData(data);
    } catch (err) {
      this._error = err && err.message ? err.message : String(err);
      this._render();
    } finally {
      this._loading = false;
    }
  }

  _setData(data) {
    const prevDay = this._data && this._data.available ? this._data.day : null;
    this._data = data;
    const keys = (data.series || []).map((s) => s.key);
    if (!this._series || !keys.includes(this._series)) {
      this._series = keys.includes(this._config.scenario) ? this._config.scenario : keys[1] || "actual";
    }
    if (data.available) {
      const zones = data.zones;
      if (!this._zone || !zones.includes(this._zone)) {
        this._zone = (data.configured_zones || []).find((z) => zones.includes(z)) || "SE3";
      }
      this._computeScales();
      // follow "now" on today; on other days keep the time of day the user was looking at
      if (this._follow || (!prevDay && prevDay !== data.day)) this._idx = this._nowIndex();
      this._idx = Math.min(this._idx, data.ts.length - 1);
    }
    this._render();
  }

  _computeScales() {
    const d = this._data;
    const all = [];
    let maxFlow = 1;
    let maxDFlow = 1;
    for (const rows of Object.values(d.prices)) rows.forEach((row) => all.push(...row));
    for (const [key, rows] of Object.entries(d.flows || {})) {
      rows.forEach((row, t) =>
        row.forEach((v, b) => {
          maxFlow = Math.max(maxFlow, Math.abs(v));
          if (key !== "actual") maxDFlow = Math.max(maxDFlow, Math.abs(v - d.flows.actual[t][b]));
        })
      );
    }
    all.sort((a, b) => a - b);
    // One scale for every series of the day, so switching scenarios compares like for like
    let lo = Math.min(0, quantile(all, 0.02));
    let hi = Math.max(lo + 10, quantile(all, 0.98));
    if (this._config.price_min !== undefined) lo = Number(this._config.price_min);
    if (this._config.price_max !== undefined) hi = Number(this._config.price_max);
    this._scale = { lo, hi, maxDelta: Math.max(5, quantile(this._deltaList(), 0.98)), maxFlow, maxDFlow };
  }

  _deltaList() {
    const d = this._data;
    const act = d.prices.actual;
    const out = [];
    for (const [key, rows] of Object.entries(d.prices)) {
      if (key === "actual") continue;
      rows.forEach((row, t) => row.forEach((v, z) => out.push(Math.abs(v - act[t][z]))));
    }
    return out.sort((a, b) => a - b);
  }

  _nowIndex() {
    const d = this._data;
    if (!d || !d.available) return 0;
    const now = Date.now() / 1000;
    const i = d.ts.findIndex((t) => now >= t && now < t + d.resolution);
    if (i >= 0) return i;
    return now < d.ts[0] ? 0 : d.ts.length - 1;
  }

  _tickNow() {
    if (!this._data) return;
    // Day rolled over while showing "today": fetch the new day
    if (!this._day && this._data.today && this._localToday() !== this._data.today) {
      this._fetch();
      return;
    }
    if (this._follow && !this._playing) {
      const i = this._nowIndex();
      if (i !== this._idx) {
        this._idx = i;
        this._update();
      }
    }
  }

  _localToday() {
    const fmt = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Stockholm" });
    return fmt.format(new Date());
  }

  // ------------------------------------------------------------ formatting
  get _unit() {
    return UNITS[this._config.unit] || UNITS.eur_mwh;
  }

  _fmtPrice(v, signed = false) {
    if (v === undefined || v === null || !Number.isFinite(v)) return "–";
    const u = this._unit;
    const x = v * u.factor;
    const s = x.toLocaleString(this._locale, {
      minimumFractionDigits: u.digits,
      maximumFractionDigits: u.digits,
    });
    return signed && x > 0 ? `+${s}` : s.replace("-", "−");
  }

  _fmtMw(v) {
    return `${Math.round(Math.abs(v)).toLocaleString(this._locale)} MW`;
  }

  get _locale() {
    return (this._hass && this._hass.locale && this._hass.locale.language) || navigator.language;
  }

  get _timeZone() {
    const h = this._hass;
    if (h && h.locale && h.locale.time_zone === "local") return undefined;
    return (h && h.config && h.config.time_zone) || undefined;
  }

  _fmtTime(ts) {
    return new Date(ts * 1000).toLocaleTimeString(this._locale, {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: this._timeZone,
    });
  }

  _fmtDay(day) {
    const d = this._data;
    if (day === d.today) return "Today";
    const t = new Date(`${d.today}T12:00:00Z`);
    const x = new Date(`${day}T12:00:00Z`);
    const diff = Math.round((x - t) / 86400000);
    if (diff === 1) return "Tomorrow";
    if (diff === -1) return "Yesterday";
    return x.toLocaleDateString(this._locale, { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
  }

  // ------------------------------------------------------------ build (once)
  _build() {
    const root = this.shadowRoot;
    root.innerHTML = `<style>${STYLE}</style>
      <ha-card>
        <div class="wrap">
          <header>
            <div class="titles">
              <div class="title"></div>
              <div class="subtitle"><span class="badge">Hypothetical</span><span class="desc"></span></div>
            </div>
            <div class="daynav">
              <button class="icon prev" aria-label="Previous day">‹</button>
              <span class="dayname"></span>
              <button class="icon next" aria-label="Next day">›</button>
            </div>
          </header>
          <div class="controls">
            <div class="seg scen" role="tablist" aria-label="Scenario"></div>
            <div class="seg mode" role="tablist" aria-label="View">
              <button data-mode="price" role="tab">Price</button>
              <button data-mode="delta" role="tab">Δ vs actual</button>
            </div>
          </div>
          <div class="body">
            <div class="mapbox">
              <svg class="map" role="img" aria-label="Map of bidding zones with prices and flows"></svg>
              <div class="legend"><div class="bar"></div><div class="ticks"></div></div>
              <div class="tip" hidden></div>
              <div class="overlay" hidden></div>
            </div>
            <aside class="panel">
              <div class="zonehead">
                <div>
                  <div class="zname"></div>
                  <div class="ztime"></div>
                </div>
                <div class="bigprice"><span class="pv"></span><span class="pu"></span></div>
              </div>
              <div class="chips"></div>
              <div class="stats"></div>
              <div class="spark">
                <svg class="chart" preserveAspectRatio="none"></svg>
                <div class="axis"></div>
              </div>
              <div class="timeline">
                <button class="icon play" aria-label="Play through the day">▶</button>
                <input class="slider" type="range" min="0" max="95" step="1" aria-label="Time of day">
                <button class="now">Now</button>
              </div>
              <div class="rank" role="list" aria-label="All zones"></div>
            </aside>
          </div>
          <footer>
            <span class="foot">Model estimate, not real prices. Zone outlines are approximate.</span>
            <span class="computed"></span>
          </footer>
        </div>
      </ha-card>`;
    this._els = {
      title: root.querySelector(".title"),
      desc: root.querySelector(".desc"),
      badge: root.querySelector(".badge"),
      scen: root.querySelector(".scen"),
      mode: root.querySelector(".mode"),
      map: root.querySelector(".map"),
      legend: root.querySelector(".legend"),
      tip: root.querySelector(".tip"),
      overlay: root.querySelector(".overlay"),
      zname: root.querySelector(".zname"),
      ztime: root.querySelector(".ztime"),
      pv: root.querySelector(".pv"),
      pu: root.querySelector(".pu"),
      chips: root.querySelector(".chips"),
      stats: root.querySelector(".stats"),
      chart: root.querySelector(".chart"),
      axis: root.querySelector(".axis"),
      slider: root.querySelector(".slider"),
      play: root.querySelector(".play"),
      now: root.querySelector(".now"),
      prev: root.querySelector(".prev"),
      next: root.querySelector(".next"),
      dayname: root.querySelector(".dayname"),
      computed: root.querySelector(".computed"),
      body: root.querySelector(".body"),
      rank: root.querySelector(".rank"),
    };
    this._buildMap();
    this._bindEvents();
    this._built = true;
  }

  _buildMap() {
    const g = GEOMETRY;
    const svg = this._els.map;
    svg.innerHTML = "";
    svg.setAttribute("viewBox", `0 0 ${g.width} ${g.height}`);
    const defs = el("defs", {}, svg);
    const hatch = el("pattern", { id: "hatch", width: 7, height: 7, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, defs);
    el("line", { x1: 0, y1: 0, x2: 0, y2: 7, class: "hatchline" }, hatch);
    const glow = el("filter", { id: "glow", x: "-50%", y: "-50%", width: "200%", height: "200%" }, defs);
    el("feGaussianBlur", { stdDeviation: 3, result: "b" }, glow);
    const merge = el("feMerge", {}, glow);
    el("feMergeNode", { in: "b" }, merge);
    el("feMergeNode", { in: "SourceGraphic" }, merge);

    el("path", { d: g.land, class: "land" }, svg);
    this._outerG = el("g", { class: "outer" }, svg);
    this._outer = {};
    for (const [code, z] of Object.entries(g.outer)) {
      const p = el("path", { d: z.d, class: "outerzone", "data-zone": code }, this._outerG);
      this._outer[code] = p;
    }
    const zonesG = el("g", { class: "zones" }, svg);
    this._zonePaths = {};
    for (const [code, z] of Object.entries(g.zones)) {
      const p = el("path", { d: z.d, class: "zone", "data-zone": code, tabindex: 0 }, zonesG);
      this._zonePaths[code] = p;
    }
    this._flowsG = el("g", { class: "flows" }, svg);
    this._labelsG = el("g", { class: "labels" }, svg);
    this._labels = {};
    for (const [code, z] of Object.entries(g.zones)) {
      const [x, y] = z.label;
      const outer = el("g", { transform: `translate(${x} ${y})` }, this._labelsG);
      const lg = el("g", { class: "label", "data-zone": code }, outer);
      const bg = el("rect", { class: "pill", x: -30, y: -19, width: 60, height: 38, rx: 12 }, lg);
      const code_ = el("text", { class: "lcode", y: -4, "text-anchor": "middle" }, lg);
      code_.textContent = zoneName(code);
      const val = el("text", { class: "lval", y: 13, "text-anchor": "middle" }, lg);
      this._labels[code] = { g: lg, bg, val };
    }
    this._outerLabels = {};
    for (const [code, z] of Object.entries(g.outer)) {
      const [x, y] = z.label;
      const t = el("text", { class: "olabel", x, y, "text-anchor": "middle" }, this._labelsG);
      t.textContent = zoneName(code);
      this._outerLabels[code] = t;
    }
    this._flowEls = null; // created when the border list is known
  }

  _anchor(code) {
    const g = GEOMETRY;
    return (g.zones[code] || g.outer[code] || {}).label;
  }

  _buildFlows(borders) {
    this._flowsG.innerHTML = "";
    this._flowEls = borders.map((key) => {
      const [a, b] = key.split("|");
      const pa = this._anchor(a);
      const pb = this._anchor(b);
      if (!pa || !pb) return null;
      const [x1, y1] = pa;
      const [x2, y2] = pb;
      const dx = x2 - x1;
      const dy = y2 - y1;
      const len = Math.hypot(dx, dy);
      const bend = Math.min(0.16 * len, 34);
      const cx = (x1 + x2) / 2 - (dy / len) * bend;
      const cy = (y1 + y2) / 2 + (dx / len) * bend;
      // trim the ends so the line starts and stops at the label pills
      const trim = (px, py, qx, qy, r) => {
        const l = Math.hypot(qx - px, qy - py) || 1;
        return [px + ((qx - px) / l) * r, py + ((qy - py) / l) * r];
      };
      const [sx, sy] = trim(x1, y1, cx, cy, 24);
      const [ex, ey] = trim(x2, y2, cx, cy, 24);
      const d = `M${sx.toFixed(1)},${sy.toFixed(1)} Q${cx.toFixed(1)},${cy.toFixed(1)} ${ex.toFixed(1)},${ey.toFixed(1)}`;
      const g = el("g", { class: "flow", "data-border": key }, this._flowsG);
      const track = el("path", { d, class: "track" }, g);
      const casing = el("path", { d, class: "casing" }, g);
      const line = el("path", { d, class: "stream" }, g);
      const hit = el("path", { d, class: "hit" }, g);
      // chevron at the midpoint of the curve, pointing a -> b
      const mx = 0.25 * sx + 0.5 * cx + 0.25 * ex;
      const my = 0.25 * sy + 0.5 * cy + 0.25 * ey;
      const ang = (Math.atan2(ey - sy, ex - sx) * 180) / Math.PI;
      const chev = el("path", { d: "M-5,-6 L3,0 L-5,6", class: "chev" }, g);
      const tag = el("g", { class: "mwtag" }, g);
      el("rect", { x: -26, y: -10, width: 52, height: 20, rx: 10 }, tag);
      const tagText = el("text", { y: 4, "text-anchor": "middle" }, tag);
      tag.setAttribute("transform", `translate(${mx.toFixed(1)} ${my.toFixed(1)})`);
      return { key, a, b, g, track, casing, line, hit, chev, tag, tagText, mx, my, ang };
    });
  }

  _bindEvents() {
    const e = this._els;
    e.mode.addEventListener("click", (ev) => {
      const btn = ev.target.closest("button[data-mode]");
      if (!btn || btn.disabled) return;
      this._mode = btn.dataset.mode;
      this._render();
    });
    e.scen.addEventListener("click", (ev) => {
      const btn = ev.target.closest("button[data-key]");
      if (!btn) return;
      this._series = btn.dataset.key;
      this._render();
    });
    e.slider.addEventListener("input", () => {
      this._idx = Number(e.slider.value);
      this._follow = false;
      this._update();
    });
    e.play.addEventListener("click", () => (this._playing ? this._stop() : this._play()));
    e.now.addEventListener("click", () => {
      this._stop();
      this._follow = true;
      if (this._day) {
        this._day = null;
        this._fetch();
      } else {
        this._idx = this._nowIndex();
        this._update();
      }
    });
    e.rank.addEventListener("click", (ev) => {
      const row = ev.target.closest("[data-zone]");
      if (!row) return;
      this._zone = row.dataset.zone;
      this._update();
    });
    e.prev.addEventListener("click", () => this._shiftDay(-1));
    e.next.addEventListener("click", () => this._shiftDay(1));
    const svg = e.map;
    const pick = (ev) => {
      const t = ev.target.closest("[data-zone],[data-border]");
      return t ? { zone: t.dataset.zone, border: t.dataset.border } : null;
    };
    svg.addEventListener("pointermove", (ev) => this._hover(pick(ev), ev));
    svg.addEventListener("pointerleave", () => this._hover(null));
    svg.addEventListener("click", (ev) => {
      const p = pick(ev);
      if (p && p.zone && this._data && this._data.zones && this._data.zones.includes(p.zone)) {
        this._zone = p.zone;
        this._update();
      }
    });
    svg.addEventListener("keydown", (ev) => {
      if (ev.key !== "Enter" && ev.key !== " ") return;
      const p = pick(ev);
      if (p && p.zone) {
        ev.preventDefault();
        this._zone = p.zone;
        this._update();
      }
    });
    const chart = e.chart;
    const scrub = (ev) => {
      if (!this._data || !this._data.available) return;
      const r = chart.getBoundingClientRect();
      const f = Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width));
      this._idx = Math.round(f * (this._data.ts.length - 1));
      this._follow = false;
      this._update();
    };
    chart.addEventListener("pointerdown", (ev) => {
      chart.setPointerCapture(ev.pointerId);
      scrub(ev);
    });
    chart.addEventListener("pointermove", (ev) => {
      if (chart.hasPointerCapture(ev.pointerId)) scrub(ev);
    });
  }

  _shiftDay(step) {
    const d = this._data;
    if (!d) return;
    const days = d.days || [];
    const cur = d.day;
    const i = days.indexOf(cur);
    let target;
    if (i === -1) target = step < 0 ? days.filter((x) => x < cur).pop() : days.find((x) => x > cur);
    else target = days[i + step];
    if (!target) return;
    this._stop();
    this._day = target === d.today ? null : target;
    this._follow = target === d.today;
    this._fetch();
  }

  _play() {
    if (!this._data || !this._data.available) return;
    this._follow = false;
    if (this._idx >= this._data.ts.length - 1) this._idx = 0;
    this._els.play.textContent = "❚❚";
    this._els.play.setAttribute("aria-label", "Pause");
    this._playing = setInterval(() => {
      if (this._idx >= this._data.ts.length - 1) {
        this._stop();
        return;
      }
      this._idx += 1;
      this._update();
    }, PLAY_STEP_MS);
  }

  _stop() {
    if (this._playing) clearInterval(this._playing);
    this._playing = null;
    if (this._els) {
      this._els.play.textContent = "▶";
      this._els.play.setAttribute("aria-label", "Play through the day");
    }
  }

  // ------------------------------------------------------------ render
  _render() {
    if (!this._built) return;
    const e = this._els;
    const d = this._data;
    e.title.textContent = this._config.title || "";
    e.title.hidden = !this._config.title;
    const neighbours = this._config.hide_neighbours ? "none" : "";
    this._outerG.style.display = neighbours;
    for (const t of Object.values(this._outerLabels)) t.style.display = neighbours;

    if (!d) {
      this._showOverlay(this._error ? `Could not load data: ${esc(this._error)}` : "Loading…");
      return;
    }
    // scenario buttons
    e.scen.innerHTML = d.series
      .map(
        (s) =>
          `<button role="tab" data-key="${esc(s.key)}" aria-selected="${s.key === this._series}" title="${esc(s.description)}">${esc(s.label)}</button>`
      )
      .join("");
    const sObj = d.series.find((s) => s.key === this._series) || d.series[0];
    e.desc.textContent = sObj ? sObj.description : "";
    e.badge.hidden = !sObj || !sObj.hypothetical;
    if (this._series === "actual" && this._mode === "delta") this._mode = "price";
    for (const b of e.mode.querySelectorAll("button")) {
      b.setAttribute("aria-selected", String(b.dataset.mode === this._mode));
      b.disabled = b.dataset.mode === "delta" && this._series === "actual";
    }
    // day navigation
    const days = d.days || [];
    e.dayname.textContent = this._fmtDay(d.day);
    e.prev.disabled = !days.some((x) => x < d.day);
    e.next.disabled = !days.some((x) => x > d.day);

    if (!d.available) {
      const detail = d.status_detail ? ` (${esc(d.status_detail)})` : "";
      this._showOverlay(
        d.status === "error"
          ? `The model reported an error. See the Model status sensor.`
          : `No results for ${esc(this._fmtDay(d.day))} yet. Status: ${esc(d.status)}${detail}`
      );
      this._clearValues();
      return;
    }
    this._hideOverlay();
    if (!this._flowEls || this._flowKeys !== d.borders.join()) {
      this._buildFlows(d.borders);
      this._flowKeys = d.borders.join();
    }
    e.slider.max = String(d.ts.length - 1);
    this._renderLegend();
    this._chartKey = null;
    this._renderChart();
    e.computed.textContent = d.computed_at
      ? `Calculated ${new Date(d.computed_at).toLocaleString(this._locale, {
          hour: "2-digit",
          minute: "2-digit",
          day: "numeric",
          month: "short",
          timeZone: this._timeZone,
        })}`
      : "";
    this._update();
  }

  _showOverlay(html) {
    this._els.overlay.innerHTML = `<div>${html}</div>`;
    this._els.overlay.hidden = false;
  }

  _hideOverlay() {
    this._els.overlay.hidden = true;
  }

  _clearValues() {
    for (const [code, p] of Object.entries(this._zonePaths)) {
      p.style.fill = "";
      this._labels[code].val.textContent = "";
    }
    if (this._flowEls) for (const f of this._flowEls) if (f) f.g.style.display = "none";
    const e = this._els;
    e.pv.textContent = "–";
    e.chips.innerHTML = "";
    e.stats.innerHTML = "";
    e.chart.innerHTML = "";
    e.axis.innerHTML = "";
  }

  _value(series, t, zone) {
    const d = this._data;
    const zi = d.zones.indexOf(zone);
    const rows = d.prices[series];
    return zi >= 0 && rows ? rows[t][zi] : undefined;
  }

  get _zero() {
    const dark = this._hass && this._hass.themes && this._hass.themes.darkMode;
    return dark ? DELTA_ZERO_DARK : DELTA_ZERO_LIGHT;
  }

  _color(v, act) {
    const s = this._scale;
    const DELTA_ZERO = this._zero;
    if (this._mode === "delta") {
      const dv = v - act;
      const t = Math.min(1, Math.abs(dv) / s.maxDelta);
      if (Math.abs(dv) < 0.05) return DELTA_ZERO;
      return dv < 0
        ? ramp([DELTA_ZERO, DELTA_NEG[2], DELTA_NEG[1], DELTA_NEG[0]], t)
        : ramp([DELTA_ZERO, ...DELTA_POS], t);
    }
    return ramp(PRICE_STOPS, (v - s.lo) / (s.hi - s.lo));
  }

  /** Update everything that depends on the time index, series, mode or zone. */
  _update() {
    const d = this._data;
    if (!d || !d.available || !this._built) return;
    const e = this._els;
    const t = Math.min(this._idx, d.ts.length - 1);
    const series = d.prices[this._series] ? this._series : "actual";
    const delta = this._mode === "delta";

    for (const [code, p] of Object.entries(this._zonePaths)) {
      const v = this._value(series, t, code);
      const a = this._value("actual", t, code);
      const lab = this._labels[code];
      if (v === undefined) {
        p.style.fill = "";
        lab.val.textContent = "";
        continue;
      }
      p.style.fill = this._color(v, a);
      p.classList.toggle("selected", code === this._zone);
      lab.g.classList.toggle("selected", code === this._zone);
      lab.val.textContent = delta ? this._fmtPrice(v - a, true) : this._fmtPrice(v);
      const w = Math.max(60, lab.val.getComputedTextLength ? lab.val.getComputedTextLength() + 20 : 60);
      lab.bg.setAttribute("x", (-w / 2).toFixed(1));
      lab.bg.setAttribute("width", w.toFixed(1));
    }
    this._updateFlows(series, t, delta);
    e.slider.value = String(t);
    e.now.classList.toggle("active", this._follow && !this._day);
    this._updatePanel(series, t, delta);
    this._updateRank(series, t, delta);
    this._updateCursor(t);
  }

  _updateFlows(series, t, delta) {
    const d = this._data;
    const show = !this._config.hide_flows && d.flows && d.flows[series];
    const animate = !this._config.no_animation && !matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!this._flowEls) return;
    const rows = show ? d.flows[series][t] : null;
    const act = show && d.flows.actual ? d.flows.actual[t] : null;
    const maxW = delta ? this._scale.maxDFlow : this._scale.maxFlow;
    this._flowEls.forEach((f, j) => {
      if (!f) return;
      if (!show || (this._config.hide_neighbours && (!d.zones.includes(f.a) || !d.zones.includes(f.b)))) {
        f.g.style.display = "none";
        return;
      }
      const v = delta ? rows[j] - act[j] : rows[j];
      const mag = Math.abs(v);
      const visible = mag >= (delta ? 25 : 10);
      f.g.style.display = "";
      f.g.classList.toggle("idle", !visible);
      f.g.classList.toggle("delta", delta);
      f.g.classList.toggle("more", delta && v > 0);
      const w = visible ? 1.6 + 7.5 * Math.sqrt(mag / maxW) : 0;
      f.line.style.strokeWidth = w.toFixed(2);
      f.line.style.opacity = visible ? "" : "0";
      f.casing.style.strokeWidth = (w + 3).toFixed(2);
      f.casing.style.opacity = visible ? "" : "0";
      // dash animation runs towards b when v > 0, towards a when v < 0
      const speed = 2.6 - 1.8 * Math.sqrt(Math.min(1, mag / maxW));
      f.line.style.animationDuration = `${speed.toFixed(2)}s`;
      f.line.style.animationDirection = v >= 0 ? "normal" : "reverse";
      f.line.style.animationPlayState = animate ? "running" : "paused";
      const ang = f.ang + (v >= 0 ? 0 : 180);
      f.chev.setAttribute("transform", `translate(${f.mx.toFixed(1)} ${f.my.toFixed(1)}) rotate(${ang.toFixed(1)}) scale(${(0.8 + w / 7).toFixed(2)})`);
      f.chev.style.opacity = visible ? "" : "0";
      const sel = f.a === this._zone || f.b === this._zone;
      f.g.classList.toggle("focus", sel && visible);
      f.tagText.textContent = `${delta && v > 0 ? "+" : delta && v < 0 ? "−" : ""}${Math.round(mag).toLocaleString(this._locale)}`;
      f.v = v;
      f.raw = rows[j];
      f.act = act ? act[j] : undefined;
    });
  }

  _netPosition(series, t, zone) {
    const d = this._data;
    if (!d.flows || !d.flows[series]) return undefined;
    let n = 0;
    d.borders.forEach((k, j) => {
      const [a, b] = k.split("|");
      const f = d.flows[series][t][j];
      if (a === zone) n += f;
      if (b === zone) n -= f;
    });
    return n;
  }

  _updatePanel(series, t, delta) {
    const d = this._data;
    const e = this._els;
    const z = this._zone;
    const v = this._value(series, t, z);
    const a = this._value("actual", t, z);
    e.zname.textContent = zoneName(z);
    e.ztime.textContent = `${this._fmtTime(d.ts[t])}–${this._fmtTime(d.ts[t] + d.resolution)} · ${this._fmtDay(d.day)}`;
    e.pv.textContent = this._fmtPrice(v);
    e.pu.textContent = ` ${this._unit.label}`;
    const chips = [];
    if (series !== "actual") {
      const dv = v - a;
      const pct = Math.abs(a) > 1 ? (dv / Math.abs(a)) * 100 : null;
      const cls = dv < -0.05 ? "down" : dv > 0.05 ? "up" : "flat";
      chips.push(
        `<span class="chip ${cls}">${this._fmtPrice(dv, true)} ${this._unit.label}${pct === null ? "" : ` · ${pct > 0 ? "+" : ""}${pct.toFixed(0).replace("-", "−")} %`}</span>`
      );
      chips.push(`<span class="chip ghost">Actual ${this._fmtPrice(a)}</span>`);
    } else {
      chips.push(`<span class="chip ghost">Actual day-ahead price</span>`);
    }
    e.chips.innerHTML = chips.join("");
    const col = d.zones.indexOf(z);
    const avg = (key) => {
      const rows = d.prices[key];
      return rows.reduce((s, r) => s + r[col], 0) / rows.length;
    };
    const sAvg = avg(series);
    const aAvg = avg("actual");
    const np = this._netPosition(series, t, z);
    const npA = this._netPosition("actual", t, z);
    const rows = [
      ["Day average", `${this._fmtPrice(sAvg)}`, series !== "actual" ? `${this._fmtPrice(sAvg - aAvg, true)} vs actual` : ""],
    ];
    if (np !== undefined) {
      const dir = np > 0.5 ? "Exporting" : np < -0.5 ? "Importing" : "Balanced";
      rows.push([dir, this._fmtMw(np), series !== "actual" && npA !== undefined ? `actual ${npA >= 0 ? "export" : "import"} ${this._fmtMw(npA)}` : ""]);
    }
    const calib = d.calibration_error && d.calibration_error[z];
    if (calib !== undefined) rows.push(["Model fit", `±${this._fmtPrice(calib)}`, "base case vs actual"]);
    e.stats.innerHTML = rows
      .map(([k, val, sub]) => `<div class="stat"><span class="k">${esc(k)}</span><span class="v">${esc(val)}</span><span class="s">${esc(sub)}</span></div>`)
      .join("");
    this._renderChart(true);
  }

  /** All zones for the current slot, cheapest (or most reduced) first. */
  _updateRank(series, t, delta) {
    const d = this._data;
    const s = this._scale;
    const rows = d.zones
      .map((z) => {
        const v = this._value(series, t, z);
        const a = this._value("actual", t, z);
        return { z, v, a, key: delta ? v - a : v };
      })
      .sort((x, y) => x.key - y.key);
    const span = delta ? s.maxDelta : Math.max(1, s.hi - Math.min(0, s.lo));
    const head = delta ? "Change vs actual" : "All zones";
    this._els.rank.innerHTML =
      `<div class="rhead"><span>${head}</span><span>${esc(this._unit.label)}</span></div>` +
      rows
        .map(({ z, v, a, key }) => {
          const frac = Math.min(1, Math.abs(delta ? key : v - Math.min(0, s.lo)) / span);
          const val = delta ? this._fmtPrice(key, true) : this._fmtPrice(v);
          return `<button class="rrow${z === this._zone ? " sel" : ""}" role="listitem" data-zone="${esc(z)}">
            <span class="rz">${esc(zoneName(z))}</span>
            <span class="rbar"><i style="width:${(frac * 100).toFixed(1)}%;background:${this._color(v, a)}"></i></span>
            <span class="rv">${val}</span></button>`;
        })
        .join("");
  }

  _renderLegend() {
    const s = this._scale;
    const lg = this._els.legend;
    const bar = lg.querySelector(".bar");
    const ticks = lg.querySelector(".ticks");
    const u = this._unit;
    if (this._mode === "delta") {
      const neg = [DELTA_NEG[0], DELTA_NEG[1], DELTA_NEG[2], this._zero, ...DELTA_POS];
      bar.style.background = `linear-gradient(90deg, ${neg.join(",")})`;
      const m = s.maxDelta;
      ticks.innerHTML = `<span>${this._fmtPrice(-m)}</span><span>0</span><span>${this._fmtPrice(m, true)}</span>`;
      lg.title = `Change vs actual, ${u.label}`;
    } else {
      bar.style.background = `linear-gradient(90deg, ${PRICE_STOPS.join(",")})`;
      ticks.innerHTML = `<span>${this._fmtPrice(s.lo)}</span><span>${this._fmtPrice((s.lo + s.hi) / 2)}</span><span>${this._fmtPrice(s.hi)}</span>`;
      lg.title = `Price, ${u.label}`;
    }
    lg.dataset.unit = this._mode === "delta" ? `Δ ${u.label}` : u.label;
  }

  _renderChart(keepAxis) {
    const d = this._data;
    const e = this._els;
    if (!d || !d.available) return;
    const z = this._zone;
    const col = d.zones.indexOf(z);
    if (col < 0) return;
    const W = 300;
    const H = 90;
    const n = d.ts.length;
    const sKey = d.prices[this._series] ? this._series : "actual";
    const key = `${d.day}|${d.computed_at}|${z}|${sKey}|${this._config.unit}`;
    if (keepAxis && key === this._chartKey) {
      this._updateCursor(Math.min(this._idx, n - 1));
      return;
    }
    this._chartKey = key;
    const sv = d.prices[sKey].map((r) => r[col]);
    const av = d.prices.actual.map((r) => r[col]);
    let lo = Math.min(...sv, ...av);
    let hi = Math.max(...sv, ...av);
    if (hi - lo < 1) {
      hi += 1;
      lo -= 1;
    }
    const pad = (hi - lo) * 0.12;
    lo -= pad;
    hi += pad;
    const x = (i) => (i / Math.max(1, n - 1)) * W;
    const y = (v) => H - ((v - lo) / (hi - lo)) * H;
    const line = (vals) => vals.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
    const area = `${line(sv)}L${W},${H}L0,${H}Z`;
    const svg = e.chart;
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    const grad = `g${col}`;
    const zeroY = lo < 0 && hi > 0 ? y(0) : null;
    svg.innerHTML = `
      <defs><linearGradient id="${grad}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="var(--nw-accent)" stop-opacity=".35"/>
        <stop offset="1" stop-color="var(--nw-accent)" stop-opacity="0"/>
      </linearGradient></defs>
      ${zeroY !== null ? `<line class="zero" x1="0" x2="${W}" y1="${zeroY}" y2="${zeroY}"/>` : ""}
      <path class="area" d="${area}" fill="url(#${grad})"/>
      ${sKey !== "actual" ? `<path class="act" d="${line(av)}"/>` : ""}
      <path class="ser" d="${line(sv)}"/>
      <line class="cursor" x1="0" x2="0" y1="0" y2="${H}"/>
      <circle class="dot" r="3.5" cx="0" cy="0"/>`;
    this._chartGeom = { x, y, sv };
    if (!keepAxis || !e.axis.innerHTML) {
      const marks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(f * (n - 1)));
      e.axis.innerHTML = marks
        .map((i) => `<span style="left:${(i / Math.max(1, n - 1)) * 100}%">${this._fmtTime(i === n - 1 ? d.ts[i] + d.resolution : d.ts[i])}</span>`)
        .join("");
    }
    this._updateCursor(Math.min(this._idx, n - 1));
  }

  _updateCursor(t) {
    const g = this._chartGeom;
    if (!g) return;
    const svg = this._els.chart;
    const c = svg.querySelector(".cursor");
    const dot = svg.querySelector(".dot");
    if (!c || !dot) return;
    const cx = g.x(t).toFixed(1);
    c.setAttribute("x1", cx);
    c.setAttribute("x2", cx);
    dot.setAttribute("cx", cx);
    dot.setAttribute("cy", g.y(g.sv[t]).toFixed(1));
  }

  _hover(p, ev) {
    const tip = this._els.tip;
    const d = this._data;
    if (!p || !d || !d.available) {
      tip.hidden = true;
      return;
    }
    const t = Math.min(this._idx, d.ts.length - 1);
    const series = d.prices[this._series] ? this._series : "actual";
    let html = "";
    if (p.zone && d.zones.includes(p.zone)) {
      const v = this._value(series, t, p.zone);
      const a = this._value("actual", t, p.zone);
      html = `<b>${esc(zoneName(p.zone))}</b><div>${this._fmtPrice(v)} ${this._unit.label}</div>`;
      if (series !== "actual") html += `<div class="muted">actual ${this._fmtPrice(a)} · Δ ${this._fmtPrice(v - a, true)}</div>`;
    } else if (p.zone) {
      html = `<b>${esc(zoneName(p.zone))}</b><div class="muted">Coupled neighbour (modelled, not shown)</div>`;
    } else if (p.border && this._flowEls) {
      const f = this._flowEls.find((x) => x && x.key === p.border);
      if (!f || f.raw === undefined) {
        tip.hidden = true;
        return;
      }
      const [from, to] = f.raw >= 0 ? [f.a, f.b] : [f.b, f.a];
      html = `<b>${esc(zoneName(from))} → ${esc(zoneName(to))}</b><div>${this._fmtMw(f.raw)}</div>`;
      if (series !== "actual" && f.act !== undefined) {
        const [af, at] = f.act >= 0 ? [f.a, f.b] : [f.b, f.a];
        html += `<div class="muted">actual ${esc(zoneName(af))} → ${esc(zoneName(at))} ${this._fmtMw(f.act)}</div>`;
      }
    }
    if (!html) {
      tip.hidden = true;
      return;
    }
    tip.innerHTML = html;
    tip.hidden = false;
    const box = this._els.map.parentElement.getBoundingClientRect();
    const x = ev.clientX - box.left;
    const y = ev.clientY - box.top;
    const left = Math.min(box.width - tip.offsetWidth - 6, Math.max(6, x + 14));
    const top = y + 14 + tip.offsetHeight > box.height ? y - tip.offsetHeight - 10 : y + 14;
    tip.style.transform = `translate(${left}px, ${top}px)`;
  }
}

const STYLE = `
:host { --nw-accent: var(--primary-color, #03a9f4); display: block; }
[hidden] { display: none !important; }
ha-card { overflow: hidden; }
.wrap { container-type: inline-size; padding: 16px 16px 10px; display: flex; flex-direction: column; gap: 12px; }
header { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.title { font-size: 1.15rem; font-weight: 600; letter-spacing: -.01em; color: var(--primary-text-color); }
.titles { min-width: 0; }
.subtitle { display: flex; align-items: baseline; flex-wrap: wrap; gap: 8px; margin-top: 4px; color: var(--secondary-text-color); font-size: .8rem; line-height: 1.3; }
.badge { flex: none; font-size: .64rem; font-weight: 700; text-transform: uppercase; letter-spacing: .06em; padding: 2px 7px; border-radius: 999px;
  color: color-mix(in srgb, #d97706 80%, var(--primary-text-color)); background: color-mix(in srgb, #f59e0b 18%, transparent); }
.daynav { display: flex; align-items: center; gap: 2px; flex: none; font-size: .85rem; font-weight: 600; color: var(--primary-text-color); }
.dayname { min-width: 84px; text-align: center; }
button { font: inherit; color: inherit; cursor: pointer; border: 0; background: none; }
button:disabled { opacity: .35; cursor: default; }
button:focus-visible, .zone:focus-visible { outline: 2px solid var(--nw-accent); outline-offset: 2px; }
.icon { width: 30px; height: 30px; border-radius: 50%; display: grid; place-items: center; font-size: 1.1rem; line-height: 1; }
.icon:not(:disabled):hover { background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
.controls { display: flex; flex-wrap: wrap; gap: 8px; justify-content: space-between; }
.seg { display: inline-flex; padding: 3px; gap: 2px; border-radius: 12px; background: color-mix(in srgb, var(--primary-text-color) 6%, transparent); overflow-x: auto; max-width: 100%; }
.seg button { padding: 6px 12px; border-radius: 9px; font-size: .82rem; font-weight: 600; color: var(--secondary-text-color); white-space: nowrap; transition: background .2s, color .2s, box-shadow .2s; }
.seg button[aria-selected="true"] { background: var(--card-background-color, #fff); color: var(--primary-text-color); box-shadow: 0 1px 3px rgba(0,0,0,.14), 0 0 0 1px color-mix(in srgb, var(--primary-text-color) 6%, transparent); }
.seg button:not([aria-selected="true"]):not(:disabled):hover { color: var(--primary-text-color); }
.body { display: grid; grid-template-columns: 1fr; gap: 12px; }
@container (min-width: 760px) { .body { grid-template-columns: minmax(0, 1.35fr) minmax(260px, 1fr); align-items: start; } }
.mapbox { position: relative; border-radius: 16px; overflow: hidden;
  background: radial-gradient(120% 90% at 30% 20%, color-mix(in srgb, var(--nw-accent) 10%, transparent), transparent 70%),
              color-mix(in srgb, var(--nw-accent) 5%, var(--card-background-color, #fff)); }
.map { display: block; width: 100%; height: auto; touch-action: manipulation; }
.land { fill: color-mix(in srgb, var(--primary-text-color) 7%, transparent); stroke: none; }
.outerzone { fill: url(#hatch); stroke: color-mix(in srgb, var(--primary-text-color) 18%, transparent); stroke-width: .8; }
.hatchline { stroke: color-mix(in srgb, var(--primary-text-color) 13%, transparent); stroke-width: 2.4; }
.zone { fill: color-mix(in srgb, var(--primary-text-color) 12%, transparent); stroke: var(--card-background-color, #fff); stroke-width: 1.4; stroke-linejoin: round;
  transition: fill .55s ease, filter .2s; cursor: pointer; outline: none; }
.zone:hover { filter: brightness(1.08) saturate(1.1); }
.zone.selected { stroke: var(--primary-text-color); stroke-width: 2.2; }
.labels { pointer-events: none; }
.label { transform: scale(var(--nw-label-scale, 1)); transition: transform .2s; }
@container (max-width: 560px) { .map { --nw-label-scale: 1.3; } }
@container (max-width: 420px) { .map { --nw-label-scale: 1.55; } }
.label .pill { fill: var(--card-background-color, #fff); fill-opacity: .9; stroke: color-mix(in srgb, var(--primary-text-color) 10%, transparent); stroke-width: 1; }
.label.selected .pill { stroke: var(--primary-text-color); stroke-width: 1.6; }
.lcode { font-size: 12px; font-weight: 700; letter-spacing: .04em; fill: var(--secondary-text-color); }
.lval { font-size: 16px; font-weight: 700; fill: var(--primary-text-color); font-variant-numeric: tabular-nums; }
.olabel { font-size: calc(13px * var(--nw-label-scale, 1)); font-weight: 700; letter-spacing: .08em; fill: color-mix(in srgb, var(--primary-text-color) 40%, transparent); }
.flow .track { fill: none; stroke: color-mix(in srgb, var(--primary-text-color) 14%, transparent); stroke-width: 1.2; stroke-dasharray: 1 5; stroke-linecap: round; }
.flow .casing { fill: none; stroke: rgba(15, 23, 42, .34); stroke-linecap: round; transition: stroke-width .4s ease, opacity .4s; }
.flow.delta .casing { stroke: rgba(15, 23, 42, .26); }
.flow .stream { fill: none; stroke: var(--nw-flow, #ffffff); stroke-linecap: round; stroke-dasharray: 0.1 13; filter: drop-shadow(0 0 1.5px rgba(0,0,0,.45));
  animation: dash linear infinite; transition: stroke-width .4s ease, opacity .4s; }
.flow .chev { fill: none; stroke: var(--nw-flow, #ffffff); stroke-width: 2.6; stroke-linecap: round; stroke-linejoin: round; filter: drop-shadow(0 0 1.5px rgba(0,0,0,.5)); transition: opacity .4s; }
.flow.delta .stream, .flow.delta .chev { --nw-flow: #5eead4; }
.flow.delta.more .stream, .flow.delta.more .chev { --nw-flow: #fdba74; }
.flow .hit { fill: none; stroke: transparent; stroke-width: 16; cursor: help; }
.flow .mwtag { opacity: 0; transition: opacity .25s; pointer-events: none; }
.flow.focus .mwtag { opacity: 1; }
.mwtag rect { fill: rgba(17, 24, 39, .82); }
.mwtag text { fill: #fff; font-size: 11.5px; font-weight: 700; font-variant-numeric: tabular-nums; }
.flow.idle .track { opacity: .55; }
@keyframes dash { to { stroke-dashoffset: -13.1; } }
.legend { position: absolute; left: 10px; top: 10px; width: min(36%, 170px); padding: 7px 9px 5px; border-radius: 10px;
  background: color-mix(in srgb, var(--card-background-color, #fff) 82%, transparent); backdrop-filter: blur(6px); font-size: .68rem; color: var(--secondary-text-color); }
.legend::before { content: attr(data-unit); display: block; font-weight: 700; margin-bottom: 4px; color: var(--primary-text-color); }
.legend .bar { height: 7px; border-radius: 4px; }
.legend .ticks { display: flex; justify-content: space-between; margin-top: 3px; font-variant-numeric: tabular-nums; }
.tip { position: absolute; left: 0; top: 0; pointer-events: none; padding: 7px 10px; border-radius: 10px; font-size: .8rem; line-height: 1.35; white-space: nowrap;
  background: rgba(17, 24, 39, .92); color: #fff; box-shadow: 0 6px 20px rgba(0,0,0,.25); z-index: 2; }
.tip .muted { color: rgba(255,255,255,.7); font-size: .74rem; }
.overlay { position: absolute; inset: 0; display: grid; place-items: center; padding: 24px; text-align: center; font-size: .9rem; color: var(--secondary-text-color);
  background: color-mix(in srgb, var(--card-background-color, #fff) 70%, transparent); backdrop-filter: blur(2px); }
.panel { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
.zonehead { display: flex; justify-content: space-between; align-items: flex-end; gap: 8px; }
.zname { font-size: 1.05rem; font-weight: 700; color: var(--primary-text-color); }
.ztime { font-size: .76rem; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
.bigprice { color: var(--primary-text-color); white-space: nowrap; }
.pv { font-size: 2rem; font-weight: 700; letter-spacing: -.02em; font-variant-numeric: tabular-nums; }
.pu { font-size: .8rem; color: var(--secondary-text-color); }
.chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chip { font-size: .76rem; font-weight: 600; padding: 3px 9px; border-radius: 999px; font-variant-numeric: tabular-nums; }
.chip.down { color: color-mix(in srgb, #0f766e 55%, var(--primary-text-color)); background: color-mix(in srgb, #14b8a6 18%, transparent); }
.chip.up { color: color-mix(in srgb, #b91c1c 60%, var(--primary-text-color)); background: color-mix(in srgb, #ef4444 16%, transparent); }
.chip.flat, .chip.ghost { color: var(--secondary-text-color); background: color-mix(in srgb, var(--primary-text-color) 7%, transparent); }
.stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 8px; }
.stat { display: flex; flex-direction: column; padding: 8px 10px; border-radius: 12px; background: color-mix(in srgb, var(--primary-text-color) 4.5%, transparent); min-width: 0; }
.stat .k { font-size: .68rem; text-transform: uppercase; letter-spacing: .05em; color: var(--secondary-text-color); font-weight: 600; }
.stat .v { font-size: 1rem; font-weight: 700; color: var(--primary-text-color); font-variant-numeric: tabular-nums; }
.stat .s { font-size: .7rem; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.spark { position: relative; padding-bottom: 16px; }
.chart { display: block; width: 100%; height: 92px; cursor: ew-resize; touch-action: none; overflow: visible; }
.chart .ser { fill: none; stroke: var(--nw-accent); stroke-width: 2; vector-effect: non-scaling-stroke; stroke-linejoin: round; }
.chart .act { fill: none; stroke: var(--secondary-text-color); stroke-width: 1.3; stroke-dasharray: 4 3; vector-effect: non-scaling-stroke; opacity: .8; }
.chart .zero { stroke: color-mix(in srgb, var(--primary-text-color) 20%, transparent); stroke-width: 1; vector-effect: non-scaling-stroke; }
.chart .cursor { stroke: var(--primary-text-color); stroke-width: 1; vector-effect: non-scaling-stroke; opacity: .5; }
.chart .dot { fill: var(--card-background-color, #fff); stroke: var(--nw-accent); stroke-width: 2; vector-effect: non-scaling-stroke; }
.axis { position: absolute; left: 0; right: 0; bottom: 0; height: 14px; font-size: .66rem; color: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
.axis span { position: absolute; transform: translateX(-50%); white-space: nowrap; }
.axis span:first-child { transform: none; }
.axis span:last-child { transform: translateX(-100%); }
.rank { display: none; flex-direction: column; gap: 1px; margin-top: 4px; }
@container (min-width: 760px) { .rank { display: flex; } }
.rhead { display: flex; justify-content: space-between; font-size: .68rem; text-transform: uppercase; letter-spacing: .05em; font-weight: 600;
  color: var(--secondary-text-color); padding: 0 8px 4px; }
.rrow { display: grid; grid-template-columns: 52px 1fr 64px; align-items: center; gap: 10px; padding: 4px 8px; border-radius: 8px; text-align: left; }
.rrow:hover { background: color-mix(in srgb, var(--primary-text-color) 5%, transparent); }
.rrow.sel { background: color-mix(in srgb, var(--nw-accent) 12%, transparent); }
.rz { font-size: .76rem; font-weight: 700; color: var(--primary-text-color); }
.rbar { height: 8px; border-radius: 4px; background: color-mix(in srgb, var(--primary-text-color) 6%, transparent); overflow: hidden; }
.rbar i { display: block; height: 100%; border-radius: 4px; min-width: 3px; transition: width .4s ease, background .4s ease; }
.rv { font-size: .78rem; font-weight: 600; text-align: right; color: var(--primary-text-color); font-variant-numeric: tabular-nums; }
.timeline { display: flex; align-items: center; gap: 8px; }
.timeline .play { flex: none; background: var(--nw-accent); color: var(--text-primary-color, #fff); font-size: .8rem; }
.slider { flex: 1; min-width: 0; accent-color: var(--nw-accent); }
.now { flex: none; font-size: .76rem; font-weight: 700; padding: 5px 10px; border-radius: 999px; color: var(--nw-accent);
  background: color-mix(in srgb, var(--nw-accent) 12%, transparent); }
.now.active { color: var(--text-primary-color, #fff); background: var(--nw-accent); }
footer { display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; font-size: .68rem; color: var(--secondary-text-color); padding-top: 2px; }
@media (prefers-reduced-motion: reduce) { .zone, .flow .casing { fill: none; stroke: rgba(15, 23, 42, .34); stroke-linecap: round; transition: stroke-width .4s ease, opacity .4s; }
.flow.delta .casing { stroke: rgba(15, 23, 42, .26); }
.flow .stream { transition: none; } }
`;

if (!customElements.get(TAG)) {
  customElements.define(TAG, NuclearWhatIfMapCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: TAG,
    name: "Nuclear What-If map",
    description: "Prices and power flows across the Nord Pool area, for the actual market and each what-if scenario.",
    preview: false,
    documentationURL: "https://github.com/tvofi/ha-nuclear-whatif/blob/main/docs/map-card.md",
  });
  console.info(`%c NUCLEAR-WHATIF-MAP %c ${CARD_VERSION} `, "background:#0f766e;color:#fff;font-weight:700", "");
}
