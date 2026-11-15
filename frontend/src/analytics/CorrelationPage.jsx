import { useEffect, useState, useRef, useCallback } from "react";
import { Calendar, Filter, Info, X, ChevronDown } from "lucide-react";

const API_BASE = "http://localhost:5000/api/analytics"; 

// ── helpers ──────────────────────────────────────────────────────────────────
const fmt = (d) =>
  d
    ? new Date(d).toLocaleDateString("en-GB", {
        day: "2-digit",
        month: "short",
        year: "numeric",
      })
    : "";

const isoDate = (d) => (d ? d.toISOString().slice(0, 10) : "");
const SOURCE_COLORS = [
  "#22d3ee", // cyan
  "#ffffff", // white
  "#92400e", // brown
  "#1e3a8a", // dark blue
  "#ef4444", // red
  "#22c55e", // green
  "#a855f7", // purple
  "#f59e0b", // amber
  "#e11d48", // pink
  "#9ca3af", // gray
];
// ── small sub-components ─────────────────────────────────────────────────────

function Spinner() {
  return (
    <div className="flex items-center justify-center w-full h-full">
      <div className="w-6 h-6 border-2 border-slate-600 border-t-indigo-400 rounded-full animate-spin" />
    </div>
  );
}

function EmptyState({ label }) {
  return (
    <div className="flex items-center justify-center w-full h-full text-slate-600 text-xs">
      {label}
    </div>
  );
}

// Date-range picker dropdown
function DateRangePicker({ startDate, endDate, onApply, onClose }) {
  const [s, setS] = useState(startDate);
  const [e, setE] = useState(endDate);

  return (
    <div className="absolute right-0 top-10 z-50 bg-[#1a1f29] border border-[#2b3444] rounded-xl shadow-2xl p-4 w-72">
      <div className="flex items-center justify-between mb-3">
        <span className="text-xs font-semibold text-white">Date Range</span>
        <button onClick={onClose} className="text-slate-500 hover:text-white">
          <X size={13} />
        </button>
      </div>
      <div className="flex flex-col gap-2 mb-4">
        <label className="text-[10px] text-slate-400">From</label>
        <input
          type="date"
          value={s}
          onChange={(ev) => setS(ev.target.value)}
          className="bg-[#111827] border border-[#2b3444] text-white text-xs rounded-lg px-3 py-1.5 outline-none focus:border-indigo-500"
        />
        <label className="text-[10px] text-slate-400">To</label>
        <input
          type="date"
          value={e}
          onChange={(ev) => setE(ev.target.value)}
          className="bg-[#111827] border border-[#2b3444] text-white text-xs rounded-lg px-3 py-1.5 outline-none focus:border-indigo-500"
        />
      </div>
      <div className="flex gap-2 justify-end">
        <button
          onClick={onClose}
          className="text-xs text-slate-400 hover:text-white px-3 py-1"
        >
          Cancel
        </button>
        <button
          onClick={() => { onApply(s, e); onClose(); }}
          className="text-xs bg-indigo-600 hover:bg-indigo-500 text-white px-3 py-1 rounded-lg"
        >
          Apply
        </button>
      </div>
    </div>
  );
}

// Filters dropdown
const THREAT_OPTIONS = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "VERY_LOW"];

function FiltersDropdown({ filters, onApply, onClose }) {
  const [local, setLocal] = useState(filters);

  const toggle = (key, val) =>
    setLocal((prev) => ({
      ...prev,
      [key]: prev[key].includes(val)
        ? prev[key].filter((x) => x !== val)
        : [...prev[key], val],
    }));

  return (
    <div className="absolute right-0 top-10 z-50 bg-[#1a1f29] border border-[#2b3444] rounded-xl shadow-2xl p-4 w-64">
      <div className="flex items-center justify-between mb-3">
        <span className="text-xs font-semibold text-white">Filters</span>
        <button onClick={onClose} className="text-slate-500 hover:text-white">
          <X size={13} />
        </button>
      </div>
      <div className="mb-3">
        <div className="text-[10px] text-slate-400 mb-1.5">Threat Levels</div>
        <div className="flex flex-col gap-1">
          {THREAT_OPTIONS.map((t) => (
            <label key={t} className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={local.threatLevels.includes(t)}
                onChange={() => toggle("threatLevels", t)}
                className="accent-indigo-500"
              />
              <span className="text-[10px] text-slate-300">
                {t.replace("_", " ")}
              </span>
            </label>
          ))}
        </div>
      </div>
      <div className="flex gap-2 justify-end">
        <button
          onClick={onClose}
          className="text-xs text-slate-400 hover:text-white px-3 py-1"
        >
          Cancel
        </button>
        <button
          onClick={() => { onApply(local); onClose(); }}
          className="text-xs bg-indigo-600 hover:bg-indigo-500 text-white px-3 py-1 rounded-lg"
        >
          Apply
        </button>
      </div>
    </div>
  );
}

// ── main page ─────────────────────────────────────────────────────────────────
export default function CorrelationPage() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [showDatePicker, setShowDatePicker] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  const [filters, setFilters] = useState({ threatLevels: [...THREAT_OPTIONS] });
  const [activeFiltersCount, setActiveFiltersCount] = useState(0);

  // load meta (latest date) once on mount
  useEffect(() => {
    fetch(`${API_BASE}/correlation/meta`)
      .then((r) => r.json())
      .then((meta) => {
        setStartDate(meta.default_start);
        setEndDate(meta.default_end);
      })
      .catch(() => {
        const today = new Date();
        setEndDate(isoDate(today));
        const monthAgo = new Date(today);
        monthAgo.setDate(today.getDate() - 30);
        setStartDate(isoDate(monthAgo));
      });
  }, []);

  const fetchData = useCallback(() => {
    if (!startDate || !endDate) return;
    setLoading(true);
    const params = new URLSearchParams({ start_date: startDate, end_date: endDate });
    fetch(`${API_BASE}/correlation?${params}`)
      .then((r) => r.json())
      .then((d) => { setData(d); setLoading(false); })
      .catch(() => setLoading(false));
  }, [startDate, endDate]);

  useEffect(() => { fetchData(); }, [fetchData]);

  const applyDate = (s, e) => { setStartDate(s); setEndDate(e); };
  const applyFilters = (f) => {
    setFilters(f);
    const diff = THREAT_OPTIONS.length - f.threatLevels.length;
    setActiveFiltersCount(diff);
  };

  // derive filtered matrix rows
  const matrixData = data?.correlation_matrix;
  const filteredRows = matrixData
    ? THREAT_OPTIONS.map((t, i) => ({ label: matrixData.rows[i], cells: matrixData.cells[i], key: t }))
        .filter((r) => filters.threatLevels.includes(r.key))
    : [];

  const networkNodes = data?.network?.nodes ?? [];
  const networkEdges = data?.network?.edges ?? [];
  const sources = data?.source_reliability ?? [];

  const findNode = (id) => networkNodes.find((n) => n.id === id);

  const strengthColor = {
    "very-strong": "#ef4444",
    strong: "#f97316",
    moderate: "#eab308",
    weak: "#3b82f6",
    "very-weak": "#14b8a6",
  };
  const strengthWidth = {
    "very-strong": 3,
    strong: 2.2,
    moderate: 1.6,
    weak: 1.1,
    "very-weak": 0.8,
  };
const minConf = Math.min(...sources.map(s => s.confirmation));
const maxConf = Math.max(...sources.map(s => s.confirmation));

const scaledY = (conf) => {
  if (maxConf === minConf) return 100;

  return (
    180 -
    ((conf - minConf) / (maxConf - minConf)) * 160
  );
};
  const logScaleX = (reports) => {
    const minLog = 1;
    const maxLog = 5;

    const LEFT_PADDING = 30;
    const RIGHT_PADDING = 30;

    const logVal = Math.log10(Math.max(reports, 10));

    return (
      LEFT_PADDING +
      ((logVal - minLog) / (maxLog - minLog)) *
        (600 - LEFT_PADDING - RIGHT_PADDING)
    );
  };

  return (
    <div className="h-screen bg-[#0b0e14] text-white font-sans flex flex-col overflow-hidden">
      <div className="flex-1 p-3 flex flex-col gap-2 overflow-hidden min-h-0">

        {/* HEADER */}
        <div className="flex items-center justify-between shrink-0">
          <div>
            <h1 className="text-xl font-bold tracking-wide">CORRELATION ANALYSIS</h1>
            <p className="text-slate-500 text-xs mt-0.5">
              Discover relationships and patterns between incidents, factors, and entities.
            </p>
          </div>

          <div className="flex items-center gap-2 relative">
            {/* Date picker */}
            <div className="relative">
              <button
                onClick={() => { setShowDatePicker((v) => !v); setShowFilters(false); }}
                className="flex items-center gap-2 text-xs text-slate-300 border border-[#2b3444] bg-[#1a1f29] px-3 py-2 rounded-lg hover:bg-[#222836]"
              >
                <Calendar size={14} />
                {startDate && endDate ? `${fmt(startDate)} – ${fmt(endDate)}` : "Select range"}
              </button>
              {showDatePicker && (
                <DateRangePicker
                  startDate={startDate}
                  endDate={endDate}
                  onApply={applyDate}
                  onClose={() => setShowDatePicker(false)}
                />
              )}
            </div>

            {/* Filters */}
            <div className="relative">
              <button
                onClick={() => { setShowFilters((v) => !v); setShowDatePicker(false); }}
                className="flex items-center gap-2 text-xs text-slate-300 border border-[#2b3444] bg-[#1a1f29] px-3 py-2 rounded-lg hover:bg-[#222836]"
              >
                <Filter size={14} />
                Filters
                {activeFiltersCount > 0 && (
                  <span className="bg-indigo-600 text-white text-[9px] rounded-full px-1.5 py-0.5">
                    {activeFiltersCount}
                  </span>
                )}
              </button>
              {showFilters && (
                <FiltersDropdown
                  filters={filters}
                  onApply={applyFilters}
                  onClose={() => setShowFilters(false)}
                />
              )}
            </div>
          </div>
        </div>

        {/* ROW 1 */}
        <div className="grid grid-cols-2 gap-2 flex-[1.2] min-h-0">

          {/* Correlation matrix */}
          <div className="bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-2 shrink-0">
              INCIDENT TYPE vs THREAT LEVEL CORRELATION
            </h3>
            {loading ? (
              <Spinner />
            ) : !matrixData ? (
              <EmptyState label="No data available" />
            ) : (
              <div className="flex-1 flex flex-col min-h-0">
                {/* column headers */}
                <div
                  className="grid gap-1 mb-1 shrink-0"
                  style={{ gridTemplateColumns: `70px repeat(${matrixData.columns.length}, 1fr)` }}
                >
                  <span />
                  {matrixData.columns.map((c) => (
                    <span
                      key={c}
                      className="text-[8px] text-slate-400 text-center leading-tight whitespace-pre-line"
                    >
                      {c}
                    </span>
                  ))}
                </div>

                {/* scrollable body */}
                <div
                  className="flex-1 flex flex-col gap-1 min-h-0 overflow-y-auto"
                  style={{ scrollbarWidth: "thin", scrollbarColor: "#2b3444 transparent" }}
                >
                  {filteredRows.length === 0 ? (
                    <EmptyState label="All threat levels filtered out" />
                  ) : (
                    filteredRows.map(({ label, cells, key }) => (
                      <div
                        key={key}
                        className="grid gap-1 items-stretch shrink-0"
                        style={{
                          gridTemplateColumns: `70px repeat(${matrixData.columns.length}, 1fr)`,
                          minHeight: "28px",
                        }}
                      >
                        <span className="text-[9px] text-slate-400 flex items-center">
                          {label}
                        </span>
                        {cells.map((cell, ci) => (
                          <div
                            key={ci}
                            title={`Count: ${cell.count}`}
                            className="rounded flex items-center justify-center text-[9px] font-semibold text-white cursor-default"
                            style={{ background: cell.color }}
                          >
                            {cell.value.toFixed(2)}
                          </div>
                        ))}
                      </div>
                    ))
                  )}
                </div>

                <div className="flex items-center gap-2 mt-2 text-[8px] text-slate-400 shrink-0">
                  <span>Weak</span>
                  <div
                    className="flex-1 h-2 rounded-full"
                    style={{ background: "linear-gradient(to right, #1d4ed8, #9333ea, #db2777, #ef4444)" }}
                  />
                  <span className="text-slate-300">0</span>
                  <span className="text-slate-300">0.5</span>
                  <span className="text-slate-300">1</span>
                  <span>Strong</span>
                </div>
              </div>
            )}
          </div>

          {/* Co-occurrence network */}
          <div className="bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 flex items-center gap-1 shrink-0">
              INCIDENT TYPE CO-OCCURRENCE NETWORK <Info size={10} className="text-slate-500" />
            </h3>
            {loading ? (
              <Spinner />
            ) : networkNodes.length === 0 ? (
              <EmptyState label="No co-occurrence data" />
            ) : (
              <div className="flex-1 flex gap-2 min-h-0">
                <div className="flex-[1.5] min-h-0">
                  <svg viewBox="0 0 420 260" className="w-full h-[90%] mx-auto">
                    {networkEdges.map((e, i) => {
                      const from = findNode(e.from);
                      const to = findNode(e.to);
                      if (!from || !to) return null;
                      return (
                        <line
                          key={i}
                          x1={from.x} y1={from.y}
                          x2={to.x} y2={to.y}
                          stroke={strengthColor[e.strength]}
                          strokeWidth={strengthWidth[e.strength]}
                          opacity="0.8"
                        />
                      );
                    })}
                    {networkNodes.map((n) => (
                      <g key={n.id}>
                        <circle cx={n.x} cy={n.y} r={n.r} fill={n.color} opacity="0.9" />
                        <circle cx={n.x} cy={n.y} r="2.5" fill="#fff" />
                        <text
                          x={n.x}
                          y={n.y - n.r - 5}
                          fontSize={n.r > 20 ? "11" : "8"}
                          fill="#e2e8f0"
                          textAnchor="middle"
                          fontWeight={n.r > 20 ? "bold" : "normal"}
                        >
                          {n.label}
                        </text>
                      </g>
                    ))}
                  </svg>
                </div>
                <div className="w-[95px] shrink-0 flex flex-col justify-center gap-1.5 text-[8px]">
                  <div className="text-slate-300 font-semibold mb-0.5">Co-occurrence Strength</div>
                  {[
                    ["very-strong", "Very Strong", "#ef4444"],
                    ["strong", "Strong", "#f97316"],
                    ["moderate", "Moderate", "#eab308"],
                    ["weak", "Weak", "#3b82f6"],
                    ["very-weak", "Very Weak", "#14b8a6"],
                  ].map(([k, label, color]) => (
                    <span key={k} className="flex items-center gap-1.5 text-slate-400">
                      <span className="w-3 h-0.5" style={{ background: color }} />
                      {label}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>

        {/* ROW 2: Source reliability */}
        <div className="flex-[1.3] min-h-0">
          <div className="bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 h-full flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-2 shrink-0">
              SOURCE CONFIRMATION RATE 
            </h3>
            {loading ? (
              <Spinner />
            ) : sources.length === 0 ? (
              <EmptyState label="No source data available" />
            ) : (
              <div className="flex-1 flex gap-3 min-h-0">
                <div className="flex-1 min-h-0 flex flex-col">
                  <div className="flex flex-1 min-h-0">
                    {/* Y axis labels */}
                    <div className="flex flex-col justify-between text-[8px] text-slate-500 pr-1 shrink-0">
                      <span>100%</span><span>80%</span><span>60%</span><span>40%</span><span>20%</span><span>0%</span>
                    </div>
                    <div className="flex-1 relative min-h-0">
                      <svg viewBox="0 0 600 200" preserveAspectRatio="none" className="w-full h-full">
                        {/* grid */}
                        {[0, 50, 100, 150, 200].map((y) => (
                          <line key={y} x1="0" y1={y} x2="600" y2={y}
                            stroke="#222836" strokeWidth="1"
                            strokeDasharray={y === 100 ? "4 3" : undefined}
                          />
                        ))}
                        <line x1={logScaleX(2000)} y1="0" x2={logScaleX(2000)} y2="200"
                          stroke="#475569" strokeWidth="1" strokeDasharray="4 3" />

                        {/* dots */}
{sources.map((s, idx) => {
  const bubbleColor =
    SOURCE_COLORS[idx % SOURCE_COLORS.length];

  return (
    <g key={s.name}>
      <circle
        cx={logScaleX(s.reports)}
        cy={scaledY(s.confirmation)}
        r={Math.max(
          6,
          Math.min(
            20,
            Math.log10(Math.max(s.reports, 10)) * 4
          )
        )}
        fill={bubbleColor}
        opacity="0.9"
      />
      <title>
        {`${s.name}
Reports: ${s.reports}
Confirmation: ${s.confirmation}%`}
      </title>
    </g>
  );
})}
                        
                      </svg>
                    </div>
                  </div>
                  <div className="flex justify-between text-[8px] text-slate-500 mt-1 pl-5 shrink-0">
                    <span>10¹</span><span>10²</span><span>10³</span><span>10⁴</span><span>10⁵</span>
                  </div>
                  <div className="text-center text-[9px] text-slate-400 mt-0.5 shrink-0">
                    Number of Reports (log scale)
                  </div>
                </div>

                {/* Right panel: legend + how to read */}
                <div className="w-[300px] shrink-0 flex flex-col gap-2">
                  <div className="text-[9px] text-slate-500">Confirmation Rate (%) according to Time Range</div>

                  {/* Scrollable source legend */}
                  <div
                    className="bg-[#111827] border border-[#2b3444] rounded-lg p-2 h-[350px] overflow-y-auto"
                    style={{
                      scrollbarWidth: "thin",
                      scrollbarColor: "#2b3444 transparent"
                    }}
                  >
                    <div className="text-[12px] text-white font-semibold mb-2">SOURCES</div>
                    <div className="flex flex-col gap-1.5">
                      {sources.map((s, index) => (
                        <div key={s.name} className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5 min-w-0">
                            <span
                              className="w-2 h-2 rounded-full shrink-0"
                             style={{
  background:
    SOURCE_COLORS[index % SOURCE_COLORS.length]
}}
                            />
                            <span className="text-[11px] text-slate-300 truncate">{s.name}</span>
                          </div>
                          <span className="text-[11px] text-slate-400 shrink-0">
                            {s.confirmation}%
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="bg-[#111827] border border-[#2b3444] rounded-lg p-3 shrink-0">
                    <div className="text-[10px] text-white font-semibold mb-1">HOW TO READ</div>
                    <div className="text-[9px] text-slate-400 space-y-1 leading-relaxed">
                      <p>Higher confirmation rate means incidents from this source are more frequently corroborated by other reports.</p>
                      <p>Further right means the source contributes more operational reports.</p>
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div> 
      </div>
    </div>
  );
}
