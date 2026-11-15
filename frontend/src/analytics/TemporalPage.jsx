import { useState, useEffect, useRef, useCallback } from "react";
import { Calendar, ChevronDown, Filter, MoreHorizontal, Info, Download, X } from "lucide-react";

// ─── Constants ────────────────────────────────────────────────────────────────
const HEATMAP_ROWS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const HEATMAP_COLS = ["00:00", "04:00", "08:00", "12:00", "16:00", "20:00", "24:00"];
const MONTHS       = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
function heatColor(v) {
  if (v > 0.80) return "#fde047";
  if (v > 0.65) return "#f97316";
  if (v > 0.50) return "#ec4899";
  if (v > 0.35) return "#a855f7";
  if (v > 0.20) return "#6d28d9";
  return "#1e1b4b";
}

// ─── SVG helpers ──────────────────────────────────────────────────────────────
function toPath(arr, w, h, max) {
  if (!arr || arr.length < 2) return "";
  const step = w / (arr.length - 1);
  return arr
    .map((v, i) => `${i === 0 ? "M" : "L"} ${(i * step).toFixed(1)} ${(h - (v / max) * h).toFixed(1)}`)
    .join(" ");
}

function toPolyline(arr, w, h, max) {
  if (!arr || arr.length < 2) return "";
  const step = w / (arr.length - 1);
  return arr
    .map((v, i) => `${(i * step).toFixed(1)},${(h - (v / max) * h).toFixed(1)}`)
    .join(" ");
}

function radarPoints(data, valueKey, scale, cx, cy, r) {
  const n = data.length;
  return data.map((d, i) => {
    const angle = (Math.PI * 2 * i) / n - Math.PI / 2;
    const dist  = (d[valueKey] / scale) * r;
    return `${(cx + dist * Math.cos(angle)).toFixed(1)},${(cy + dist * Math.sin(angle)).toFixed(1)}`;
  }).join(" ");
}

function TinyChart({ data, color, max, min, w = 90, h = 50 }) {
  const range  = (max - min) || 1;
  const step   = w / Math.max(data.length - 1, 1);
  const points = data
    .map((v, i) => `${(i * step).toFixed(1)},${(h - ((v - min) / range) * h).toFixed(1)}`)
    .join(" ");
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-full flex-1 min-h-0">
      {points && <polyline points={points} fill="none" stroke={color} strokeWidth="1.3" />}
    </svg>
  );
}

// ─── Reusable Dropdown ────────────────────────────────────────────────────────
function Dropdown({ label, options, value, onChange, className = "" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    const h = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  const selected = options.find(o => o.value === value);
  return (
    <div ref={ref} className={`relative ${className}`}>
      <button
        onClick={() => setOpen(o => !o)}
        className="flex items-center gap-2 text-xs text-slate-300 border border-[#2b3444] bg-[#1a1f29] px-3 py-2 rounded-lg hover:bg-[#222836]"
      >
        {selected ? selected.label : label}
        <ChevronDown size={12} className={open ? "rotate-180 transition-transform" : "transition-transform"} />
      </button>
      {open && (
        <div className="absolute right-0 top-full mt-1 bg-[#1a1f29] border border-[#2b3444] rounded-lg shadow-xl z-50 min-w-[140px]">
          {options.map(o => (
            <button key={o.value} onClick={() => { onChange(o.value); setOpen(false); }}
              className={`block w-full text-left px-3 py-1.5 text-[10px] hover:bg-[#222836]
                ${value === o.value ? "text-blue-400" : "text-slate-300"}`}>
              {o.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

// ─── Info Tooltip ─────────────────────────────────────────────────────────────
function InfoTip({ text }) {
  const [show, setShow] = useState(false);
  return (
    <span className="relative inline-flex">
      <button
        onMouseEnter={() => setShow(true)}
        onMouseLeave={() => setShow(false)}
        className="text-slate-500 hover:text-slate-300"
      >
        <Info size={10} />
      </button>
      {show && (
        <div className="absolute left-4 top-0 bg-[#1a1f29] border border-[#2b3444] rounded-lg
          px-2 py-1.5 text-[9px] text-slate-300 whitespace-nowrap z-50 shadow-xl w-52">
          {text}
        </div>
      )}
    </span>
  );
}

// ─── Main Component ───────────────────────────────────────────────────────────
export default function TemporalPage() {
  // ── State ─────────────────────────────────────────────────────────────────
  const [startDate,   setStartDate]   = useState("");
  const [endDate,     setEndDate]     = useState("");
  const [groupBy,     setGroupBy]     = useState("day");
  const [data,        setData]        = useState(null);
  const [filterOpts,  setFilterOpts]  = useState(null);   // from /temporal/filters
  const [loading,     setLoading]     = useState(true);
  const [initialized, setInitialized] = useState(false);
  const [densityMode, setDensityMode] = useState("all");

  // active filters
  const [fThreat,   setFThreat]   = useState("");
  const [fCat,      setFCat]      = useState("");
  const [fSubcat,   setFSubcat]   = useState("");
  const [fLang,     setFLang]     = useState("");
  const [fSource,   setFSource]   = useState("");
  const [fLocation, setFLocation] = useState("");

  // UI toggles
  const [showDate,    setShowDate]    = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  const [showMore,    setShowMore]    = useState(false);

  const dateRef    = useRef(null);
  const filtersRef = useRef(null);
  const moreRef    = useRef(null);

  // Close popovers on outside click
  useEffect(() => {
    const h = (e) => {
      if (dateRef.current    && !dateRef.current.contains(e.target))    setShowDate(false);
      if (filtersRef.current && !filtersRef.current.contains(e.target)) setShowFilters(false);
      if (moreRef.current    && !moreRef.current.contains(e.target))    setShowMore(false);
    };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);

  // ── Bootstrap: get latest incident date, then fetch filter options ─────────
  useEffect(() => {
    if (initialized) return;
    // Fetch filter options in parallel with a bare call to get latest_incident_date
    Promise.all([
      fetch("http://localhost:5000/api/analytics/temporal").then(r => r.json()),
      fetch("http://localhost:5000/api/analytics/temporal/filters").then(r => r.json()),
    ]).then(([d, opts]) => {
      if (d.meta?.latest_incident_date) {
        const latest   = new Date(d.meta.latest_incident_date);
        const monthAgo = new Date(latest);
        monthAgo.setDate(latest.getDate() - 30);
        setStartDate(monthAgo.toISOString().split("T")[0]);
        setEndDate(latest.toISOString().split("T")[0]);
      }
      setFilterOpts(opts);
      setInitialized(true);
    }).catch(console.error);
  }, [initialized]);

  // ── Main fetch (re-runs whenever dates/filters/groupBy change) ────────────
  useEffect(() => {
    if (!startDate || !endDate) return;
    setLoading(true);
    const p = new URLSearchParams({
      start_date: startDate,
      end_date:   endDate,
      group_by:   groupBy,
      ...(fThreat   ? { threat_level:          fThreat }   : {}),
      ...(fCat      ? { incident_category:      fCat }      : {}),
      ...(fSubcat   ? { incident_subcategory:   fSubcat }   : {}),
      ...(fLang     ? { language:               fLang }     : {}),
      ...(fSource   ? { source_type:            fSource }   : {}),
      ...(fLocation ? { location_name:          fLocation } : {}),
    });
    fetch(`http://localhost:5000/api/analytics/temporal?${p}`)
      .then(r => r.json())
      .then(d => { setData(d); setLoading(false); })
      .catch(err => { console.error(err); setLoading(false); });
  }, [startDate, endDate, groupBy, fThreat, fCat, fSubcat, fLang, fSource, fLocation]);

  // ── Export CSV ─────────────────────────────────────────────────────────────
  const exportCSV = () => {
    if (!data) return;
    const rows = (data.over_time?.labels || []).map((lbl, i) => {
      const s = data.over_time.series;
      return `${lbl},${s.critical[i]},${s.high[i]},${s.medium[i]},${s.low[i]},${s.very_low[i]}`;
    });
    const csv = ["period,critical,high,medium,low,very_low", ...rows].join("\n");
    const a   = document.createElement("a");
    a.href    = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    a.download = `temporal_${startDate}_${endDate}.csv`;
    a.click();
  };

  // ── Loading ────────────────────────────────────────────────────────────────
  if (loading || !data) {
    return (
      <div className="h-screen flex items-center justify-center bg-[#0b0e14] text-white text-sm tracking-widest">
        LOADING TEMPORAL…
      </div>
    );
  }

  // ── Derive display data from API ──────────────────────────────────────────

  // Over time
  const otLabels  = data.over_time?.labels    || [];
  const otSeries  = data.over_time?.series    || {};
  const maxOT     = Math.max(
    1,
    ...Object.values(otSeries).flat()
  ) * 1.1;

  // Sampled x-axis labels (max 12)
  const otAxisLabels = (() => {
    if (!otLabels.length) return MONTHS;
    if (otLabels.length <= 12) return otLabels.map(l => l.slice(5, 7));
    const step = Math.floor(otLabels.length / 11);
    return otLabels.filter((_, i) => i % step === 0).map(l => l.slice(5, 7));
  })();

  // Heatmap
  const heatGrid = (() => {
    const grid = {};
    (data.time_of_day_heatmap || []).forEach(row => {
      grid[row.day] = row.values.map(v => v.intensity);
    });
    return grid;
  })();

  // Day of week radar
  const dowData = data.day_of_week || HEATMAP_ROWS.map(d => ({ day: d, value: 0 }));

  // Hour of day
  const hourCounts = (data.hour_of_day || []).map(h => h.count);
  const maxHour    = Math.max(1, ...hourCounts);

  // Rolling average
  const raBase   = data.rolling_average?.incidents      || [];
  const raAvg    = data.rolling_average?.moving_average || [];
  const maxRA    = Math.max(1, ...raBase, ...raAvg) * 1.1;
  const raLabels = data.rolling_average?.labels || [];
  // Sampled 6 labels
  const raAxisLabels = (() => {
    if (!raLabels.length) return ["Jan","Mar","May","Jul","Sep","Nov"];
    const step = Math.max(1, Math.floor(raLabels.length / 5));
    return raLabels.filter((_, i) => i % step === 0).map(l => l.slice(0, 7));
  })();

  // Anomalies
  const anomBase = data.anomalies?.values          || [];
  const anomIdx  = data.anomalies?.anomaly_indexes || [];
  const topAnom  = data.anomalies?.top_anomalies   || [];
  const maxAnom  = Math.max(1, ...anomBase) * 1.1;
  const anomLabels = data.anomalies?.labels || [];
  const anomAxisLabels = (() => {
    if (!anomLabels.length) return MONTHS;
    if (anomLabels.length <= 12) return anomLabels.map(l => l.slice(5, 7));
    const step = Math.floor(anomLabels.length / 11);
    return anomLabels.filter((_, i) => i % step === 0).map(l => l.slice(5, 7));
  })();

  // Seasonal decomposition
  const seasonal   = data.seasonal || [];
  const seasObs    = seasonal.map(s => s.count);
  const seasTrend  = seasonal.map(s => s.trend);
  const seasSeas   = seasonal.map(s => s.seasonal);
  const seasResid  = seasonal.map(s => s.residual);
  const maxObs     = Math.max(1, ...seasObs);
  const minObs     = Math.min(0, ...seasObs);
  const maxTrend   = Math.max(1, ...seasTrend);
  const minTrend   = Math.min(0, ...seasTrend);
  const maxSeas    = Math.max(1, ...seasSeas.map(Math.abs));
  const maxResid   = Math.max(1, ...seasResid.map(Math.abs));

  // Time intervals
  const intervals    = data.time_intervals || [];
  const maxIntervalV = Math.max(1, ...intervals.map(t => t.value));

  // Filter active indicator
  const filtersActive = !!(fThreat || fCat || fSubcat || fLang || fSource || fLocation);

  // Group-by options
  const groupByOptions = [
    { value: "day",   label: "Group by: Day" },
    { value: "week",  label: "Group by: Week" },
    { value: "month", label: "Group by: Month" },
  ];

  // ──────────────────────────────────────────────────────────────────────────
  return (
    <div className="h-screen bg-[#0b0e14] text-white font-sans flex flex-col overflow-hidden">
      <div className="flex-1 p-3 flex flex-col gap-2 overflow-hidden min-h-0">

        {/* ── HEADER ── */}
        <div className="flex items-center justify-between shrink-0">
          <div>
            <h1 className="text-xl font-bold tracking-wide">TEMPORAL ANALYSIS</h1>
            <p className="text-slate-500 text-xs mt-0.5">
              Explore how incidents evolve over time, identify seasonal patterns, cyclic behaviors, and time-based anomalies.
            </p>
          </div>
          <div className="flex items-center gap-2">

            {/* Calendar */}
            <div ref={dateRef} className="relative">
              <button
                onClick={() => setShowDate(o => !o)}
                className="flex items-center gap-2 text-xs text-slate-300 border border-[#2b3444] bg-[#1a1f29] px-3 py-2 rounded-lg hover:bg-[#222836]"
              >
                <Calendar size={14} />
                {startDate} – {endDate}
              </button>
              {showDate && (
                <div className="absolute right-0 top-full mt-1 bg-[#1a1f29] border border-[#2b3444] rounded-lg shadow-xl z-50 p-3 flex flex-col gap-2 min-w-[230px]">
                  <label className="text-[10px] text-slate-400">
                    Start date
                    <input type="date" value={startDate} onChange={e => setStartDate(e.target.value)}
                      className="mt-0.5 w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[11px] text-slate-300 outline-none
                        [&::-webkit-calendar-picker-indicator]:invert [&::-webkit-calendar-picker-indicator]:opacity-70" />
                  </label>
                  <label className="text-[10px] text-slate-400">
                    End date
                    <input type="date" value={endDate} onChange={e => setEndDate(e.target.value)}
                      className="mt-0.5 w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[11px] text-slate-300 outline-none
                        [&::-webkit-calendar-picker-indicator]:invert [&::-webkit-calendar-picker-indicator]:opacity-70" />
                  </label>
                  <button onClick={() => setShowDate(false)}
                    className="mt-1 text-[10px] text-blue-400 hover:text-blue-300 text-right">
                    Apply →
                  </button>
                </div>
              )}
            </div>

            {/* Group by */}
            <Dropdown
              label="Group by: Day"
              options={groupByOptions}
              value={groupBy}
              onChange={setGroupBy}
            />

            {/* Filters */}
            <div ref={filtersRef} className="relative">
              <button
                onClick={() => setShowFilters(o => !o)}
                className={`flex items-center gap-2 text-xs border px-3 py-2 rounded-lg hover:bg-[#222836]
                  ${filtersActive
                    ? "text-blue-400 border-blue-500/40 bg-blue-500/10"
                    : "text-slate-300 border-[#2b3444] bg-[#1a1f29]"}`}
              >
                <Filter size={14} />
                {filtersActive ? "Filtered" : "Filters"}
              </button>
              {showFilters && (
                <div className="absolute right-0 top-full mt-1 bg-[#1a1f29] border border-[#2b3444] rounded-lg shadow-xl z-50 p-3 flex flex-col gap-2 min-w-[220px] max-h-[400px] overflow-y-auto">
                  {[
                    { label: "Threat level",    val: fThreat,   set: setFThreat,   opts: (filterOpts?.threat_levels || []) },
                    { label: "Category",        val: fCat,      set: setFCat,      opts: (filterOpts?.incident_categories || []) },
                    { label: "Subcategory",     val: fSubcat,   set: setFSubcat,   opts: (filterOpts?.incident_subcategories || []) },
                    { label: "Language",        val: fLang,     set: setFLang,     opts: (filterOpts?.languages || []) },
                    { label: "Source type",     val: fSource,   set: setFSource,   opts: (filterOpts?.source_types || []) },
                  ].map(({ label, val, set, opts }) => (
                    <div key={label}>
                      <div className="text-[9px] text-slate-500 mb-0.5">{label}</div>
                      <select value={val} onChange={e => set(e.target.value)}
                        className="w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[10px] text-slate-300 outline-none">
                        <option value="">All</option>
                        {opts.map(o => <option key={o} value={o}>{o}</option>)}
                      </select>
                    </div>
                  ))}
                  <div>
                    <div className="text-[9px] text-slate-500 mb-0.5">Location</div>
                    <input
                      type="text" value={fLocation} onChange={e => setFLocation(e.target.value)}
                      placeholder="Search location…"
                      className="w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[10px] text-slate-300 outline-none placeholder-slate-600"
                    />
                  </div>
                  <div className="flex gap-2 mt-1">
                    <button
                      onClick={() => { setFThreat(""); setFCat(""); setFSubcat(""); setFLang(""); setFSource(""); setFLocation(""); }}
                      className="flex-1 text-[10px] text-slate-400 border border-[#2b3444] rounded px-2 py-1 hover:bg-[#222836]">
                      Clear
                    </button>
                    <button onClick={() => setShowFilters(false)}
                      className="flex-1 text-[10px] text-blue-400 border border-blue-500/40 rounded px-2 py-1 hover:bg-blue-500/10">
                      Apply →
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* More */}
            <div ref={moreRef} className="relative">
              <button
                onClick={() => setShowMore(o => !o)}
                className="w-8 h-8 flex items-center justify-center text-slate-400 border border-[#2b3444] bg-[#1a1f29] rounded-lg hover:bg-[#222836]"
              >
                <MoreHorizontal size={14} />
              </button>
              {showMore && (
                <div className="absolute right-0 top-full mt-1 bg-[#1a1f29] border border-[#2b3444] rounded-lg shadow-xl z-50 min-w-[160px]">
                  <button onClick={() => { exportCSV(); setShowMore(false); }}
                    className="flex items-center gap-2 w-full text-left px-3 py-2 text-[10px] text-slate-300 hover:bg-[#222836]">
                    <Download size={11} /> Export CSV
                  </button>
                  <button onClick={() => { navigator.clipboard?.writeText(window.location.href); setShowMore(false); }}
                    className="flex items-center gap-2 w-full text-left px-3 py-2 text-[10px] text-slate-300 hover:bg-[#222836]">
                    <X size={11} /> Copy link
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* ── ROW 1: Heatmap | Radar | Over time ── */}
        <div className="grid grid-cols-12 gap-2 flex-[1.5] min-h-0">

          {/* Time of day heatmap (7 × 24) */}
          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-2 shrink-0">
              INCIDENTS BY TIME OF DAY <span className="text-slate-500 font-normal">(24H)</span>
            </h3>
            <div className="flex-1 flex gap-2 min-h-0">
              <div className="flex flex-col justify-between text-[8px] text-slate-500 shrink-0 py-0.5">
                {HEATMAP_ROWS.map(d => <span key={d}>{d}</span>)}
              </div>
              <div className="flex-1 grid grid-rows-7 gap-[2px] min-h-0">
                {HEATMAP_ROWS.map((day, r) => (
                  <div key={day} className="grid gap-[1px]" style={{ gridTemplateColumns: "repeat(24, 1fr)" }}>
                    {Array.from({ length: 24 }, (_, h) => {
                      const intensity = heatGrid[day]?.[h] ?? 0;
                      return (
                        <div key={h} className="rounded-[1px]"
                          style={{ background: heatColor(intensity) }} />
                      );
                    })}
                  </div>
                ))}
              </div>
              <div className="flex flex-col items-center justify-between text-[7px] text-slate-500 shrink-0 py-0.5">
                <span>High</span>
                <div className="w-1.5 flex-1 rounded-full bg-gradient-to-b from-yellow-300 via-pink-500 to-indigo-950 my-1" />
                <span>Low</span>
              </div>
            </div>
            <div className="flex justify-between text-[7px] text-slate-500 mt-1 pl-6 shrink-0">
              {HEATMAP_COLS.map(c => <span key={c}>{c}</span>)}
            </div>
          </div>

          {/* Day of week radar */}
          <div className="col-span-3 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 shrink-0">DAY OF WEEK PATTERN</h3>
            <div className="flex-1 min-h-0">
              <svg viewBox="0 0 200 200" className="w-full h-full">
                {/* Grid rings */}
                {[25, 50, 75, 100].map(rv => (
                  <polygon key={rv}
                    points={radarPoints(dowData.map(() => ({ v: rv })), "v", 100, 100, 100, 75)}
                    fill="none" stroke="#2b3444" strokeWidth="0.5" />
                ))}
                {/* Axis labels */}
                {dowData.map((d, i) => {
                  const angle = (Math.PI * 2 * i) / dowData.length - Math.PI / 2;
                  const x = 100 + 90 * Math.cos(angle);
                  const y = 100 + 90 * Math.sin(angle);
                  return (
                    <text key={d.day} x={x} y={y} fontSize="9" fill="#94a3b8" textAnchor="middle">{d.day}</text>
                  );
                })}
                {/* Data polygon */}
                <polygon
                  points={radarPoints(dowData, "value", 100, 100, 100, 75)}
                  fill="#3b82f6" fillOpacity="0.3" stroke="#3b82f6" strokeWidth="2"
                />
                {dowData.map((d, i) => {
                  const angle = (Math.PI * 2 * i) / dowData.length - Math.PI / 2;
                  const dist  = (d.value / 100) * 75;
                  return (
                    <circle key={d.day + "-pt"}
                      cx={100 + dist * Math.cos(angle)}
                      cy={100 + dist * Math.sin(angle)}
                      r="2.5" fill="#3b82f6" />
                  );
                })}
              </svg>
            </div>
          </div>

          {/* Incidents over time */}
          <div className="col-span-5 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 shrink-0">INCIDENTS OVER TIME</h3>
            <div className="flex items-center gap-3 text-[8px] text-slate-400 mb-1 shrink-0">
              {[["#ef4444","Critical"],["#f97316","High"],["#eab308","Medium"],["#3b82f6","Low"],["#22c55e","Very Low"]].map(([c,l]) => (
                <span key={l} className="flex items-center gap-1">
                  <span className="w-1.5 h-1.5 rounded-full" style={{ background: c }} />{l}
                </span>
              ))}
            </div>
            <div className="flex-1 min-h-0">
              {otLabels.length === 0 ? (
                <div className="h-full flex items-center justify-center text-slate-500 text-[10px]">No data</div>
              ) : (
                <svg viewBox="0 0 450 150" preserveAspectRatio="none" className="w-full h-full">
                  <path d={toPath(otSeries.critical  || [], 450, 150, maxOT)} fill="none" stroke="#ef4444" strokeWidth="1.5" />
                  <path d={toPath(otSeries.high      || [], 450, 150, maxOT)} fill="none" stroke="#f97316" strokeWidth="1.5" />
                  <path d={toPath(otSeries.medium    || [], 450, 150, maxOT)} fill="none" stroke="#eab308" strokeWidth="1.5" />
                  <path d={toPath(otSeries.low       || [], 450, 150, maxOT)} fill="none" stroke="#3b82f6" strokeWidth="1.5" />
                  <path d={toPath(otSeries.very_low  || [], 450, 150, maxOT)} fill="none" stroke="#22c55e" strokeWidth="1.5" />
                </svg>
              )}
            </div>
            <div className="flex justify-between text-[8px] text-slate-500 mt-1 shrink-0">
              {otAxisLabels.map((l, i) => <span key={i}>{l}</span>)}
            </div>
          </div>
        </div>

        {/* ── ROW 2: Seasonal decomp | Hour of day | Rolling avg ── */}
        <div className="grid grid-cols-12 gap-2 flex-[1.3] min-h-0">

          {/* Seasonal decomposition */}
          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 flex items-center gap-1 shrink-0">
              SEASONAL DECOMPOSITION <span className="text-slate-500 font-normal">(ALL INCIDENTS)</span>
              <InfoTip text="Additive decomposition: Observed = Trend + Seasonal + Residual. Trend via 3-month centred moving average." />
            </h3>
            <div className="flex-1 grid grid-cols-4 gap-1.5 min-h-0">
              <div className="flex flex-col min-h-0">
                <span className="text-[8px] text-slate-400 mb-0.5">Observed</span>
                <TinyChart data={seasObs}   color="#3b82f6" max={maxObs}        min={minObs} />
              </div>
              <div className="flex flex-col min-h-0">
                <span className="text-[8px] text-slate-400 mb-0.5">Trend</span>
                <TinyChart data={seasTrend} color="#f97316" max={maxTrend}      min={minTrend} />
              </div>
              <div className="flex flex-col min-h-0">
                <span className="text-[8px] text-slate-400 mb-0.5">Seasonal</span>
                <TinyChart data={seasSeas}  color="#22c55e" max={maxSeas}       min={-maxSeas} />
              </div>
              <div className="flex flex-col min-h-0">
                <span className="text-[8px] text-slate-400 mb-0.5">Residual</span>
                <TinyChart data={seasResid} color="#a855f7" max={maxResid || 1} min={-(maxResid || 1)} />
              </div>
            </div>
            <div className="flex justify-between text-[7px] text-slate-500 mt-1 shrink-0">
              <span>Jan</span><span>Jul</span><span>Dec</span>
            </div>
          </div>

          {/* Hour of day */}
          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 shrink-0">INCIDENTS BY HOUR OF DAY</h3>
            <div className="flex-1 min-h-0">
              {hourCounts.every(v => v === 0) ? (
                <div className="h-full flex items-center justify-center text-slate-500 text-[10px]">No data</div>
              ) : (
                <svg viewBox="0 0 240 110" preserveAspectRatio="none" className="w-full h-full">
                  <defs>
                    <linearGradient id="hourFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%"   stopColor="#a855f7" stopOpacity="0.55" />
                      <stop offset="100%" stopColor="#a855f7" stopOpacity="0" />
                    </linearGradient>
                  </defs>
                  {(() => {
                    const step       = 240 / (hourCounts.length - 1);
                    const linePoints = hourCounts
                      .map((v, i) => `${(i * step).toFixed(1)},${(110 - (v / maxHour) * 110).toFixed(1)}`)
                      .join(" ");
                    return (
                      <>
                        <polygon points={`0,110 ${linePoints} 240,110`} fill="url(#hourFill)" />
                        <polyline points={linePoints} fill="none" stroke="#a855f7" strokeWidth="2" />
                        {hourCounts.map((v, i) => (
                          <circle key={i}
                            cx={i * step}
                            cy={110 - (v / maxHour) * 110}
                            r="2" fill="#a855f7" />
                        ))}
                      </>
                    );
                  })()}
                </svg>
              )}
            </div>
            <div className="flex justify-between text-[8px] text-slate-500 mt-1 shrink-0">
              {["00","02","04","06","08","10","12","14","16","18","20","22"].map(h => <span key={h}>{h}</span>)}
            </div>
          </div>

          {/* Rolling average */}
          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 shrink-0">
              ROLLING AVERAGE <span className="text-slate-500 font-normal">(7-DAY WINDOW)</span>
            </h3>
            <div className="flex items-center gap-3 text-[8px] text-slate-400 mb-1 shrink-0">
              <span className="flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-blue-500" />Incidents</span>
              <span className="flex items-center gap-1">
                <span className="w-3 border-t border-dashed border-slate-400 inline-block" />
                7-Day Moving Avg
              </span>
            </div>
            <div className="flex-1 min-h-0">
              {raBase.length < 2 ? (
                <div className="h-full flex items-center justify-center text-slate-500 text-[10px]">No data</div>
              ) : (
                <svg viewBox="0 0 300 110" preserveAspectRatio="none" className="w-full h-full">
                  <polyline points={toPolyline(raBase, 300, 110, maxRA)} fill="none" stroke="#3b82f6" strokeWidth="1.2" />
                  <polyline points={toPolyline(raAvg,  300, 110, maxRA)} fill="none" stroke="#e2e8f0" strokeWidth="1.5" strokeDasharray="4 3" />
                </svg>
              )}
            </div>
            <div className="flex justify-between text-[8px] text-slate-500 mt-1 shrink-0">
              {raAxisLabels.map((l, i) => <span key={i}>{l}</span>)}
            </div>
          </div>
        </div>

        {/* ── ROW 3: Anomalies | Time intervals ── */}
        <div className="grid grid-cols-12 gap-2 flex-[1.3] min-h-0">

          {/* Anomalies */}
          <div className="col-span-8 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <div className="flex items-center justify-between shrink-0">
              <h3 className="text-white font-bold text-xs tracking-wide flex items-center gap-1">
                TIME-BASED ANOMALIES
                <InfoTip text={`Anomalies detected using Z-score ≥ 2.5. Method: ${data.anomalies?.method || "Z-score"}`} />
              </h3>
              <div className="flex items-center gap-3 text-[9px] text-slate-400">
                <span className="flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-slate-400" />Normal</span>
                <span className="flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-red-500" />Anomaly</span>
              </div>
            </div>
            <div className="flex flex-1 gap-3 min-h-0 mt-1">
              <div className="flex-1 min-h-0 flex flex-col">
                <div className="flex-1 min-h-0">
                  {anomBase.length < 2 ? (
                    <div className="h-full flex items-center justify-center text-slate-500 text-[10px]">No data</div>
                  ) : (
                    <svg viewBox="0 0 420 130" preserveAspectRatio="none" className="w-full h-full">
                      {(() => {
                        const step   = 420 / (anomBase.length - 1);
                        const points = anomBase
                          .map((v, i) => `${(i * step).toFixed(1)},${(130 - (v / maxAnom) * 130).toFixed(1)}`)
                          .join(" ");
                        return (
                          <>
                            <polyline points={points} fill="none" stroke="#94a3b8" strokeWidth="1" />
                            {anomIdx.map(idx => (
                              <circle key={idx}
                                cx={idx * step}
                                cy={130 - (anomBase[idx] / maxAnom) * 130}
                                r="3.5" fill="#ef4444" />
                            ))}
                          </>
                        );
                      })()}
                    </svg>
                  )}
                </div>
                <div className="flex justify-between text-[8px] text-slate-500 mt-1 shrink-0">
                  {anomAxisLabels.map((l, i) => <span key={i}>{l}</span>)}
                </div>
              </div>

              {/* Top anomaly periods */}
              <div className="w-[200px] shrink-0 flex flex-col min-h-0">
                <div className="text-[9px] text-slate-300 mb-1">Top Anomaly Periods</div>
                <div className="flex-1 flex flex-col justify-between min-h-0">
                  {topAnom.length === 0 ? (
                    <div className="text-slate-500 text-[9px]">No anomalies detected</div>
                  ) : (
                    topAnom.map((a, i) => (
                      <div key={a.period} className="flex items-start gap-2 text-[8px]">
                        <span className="text-slate-500 shrink-0">{i + 1}</span>
                        <div className="min-w-0">
                          <div className="text-white truncate">{a.period}</div>
                          <div className="text-slate-500">{a.count.toLocaleString()} incidents</div>
                        </div>
                      </div>
                    ))
                  )}
                </div>
                <div className="text-[7px] text-slate-600 mt-1 shrink-0">
                  Anomalies detected using Z-score<br />Threshold: ≥ 2.5 Std Dev
                </div>
              </div>
            </div>
          </div>

          {/* Time intervals */}
          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-2 shrink-0">
              INCIDENTS BY TIME INTERVAL <span className="text-slate-500 font-normal">(DURATION)</span>
            </h3>
            <div className="flex-1 flex flex-col justify-between min-h-0">
              {intervals.length === 0 ? (
                <div className="flex-1 flex items-center justify-center text-slate-500 text-[10px]">No data</div>
              ) : (
                intervals.map(t => (
                  <div key={t.label} className="flex items-center gap-2 text-[9px]">
                    <span className="text-slate-300 w-16 shrink-0">{t.label}</span>
                    <div className="flex-1 h-3 bg-[#111827] rounded-md overflow-hidden">
                      <div
                        className="h-full bg-purple-600 rounded-md"
                        style={{ width: `${(t.value / maxIntervalV) * 100}%` }}
                      />
                    </div>
                    <span className="text-slate-300 w-28 text-right shrink-0">
                      {t.value.toLocaleString()} ({t.pct}%)
                    </span>
                  </div>
                ))
              )}
            </div>
            <div className="flex justify-between text-[7px] text-slate-500 mt-1 shrink-0">
              <span>0</span>
              <span>{Math.round(maxIntervalV / 4).toLocaleString()}</span>
              <span>{Math.round(maxIntervalV / 2).toLocaleString()}</span>
              <span>{Math.round(maxIntervalV * 3 / 4).toLocaleString()}</span>
              <span>{maxIntervalV.toLocaleString()}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}