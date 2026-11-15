import apiFetch from "../services/apiFetch";
import { useState, useEffect, useRef } from "react";
import { Calendar, Filter } from "lucide-react";

const TYPE_PALETTE = [
  { color: "bg-red-500", hex: "#ef4444" },
  { color: "bg-orange-500", hex: "#f97316" },
  { color: "bg-yellow-500", hex: "#eab308" },
  { color: "bg-purple-500", hex: "#a855f7" },
  { color: "bg-pink-500", hex: "#ec4899" },
  { color: "bg-blue-500", hex: "#3b82f6" },
  { color: "bg-teal-500", hex: "#14b8a6" },
  { color: "bg-slate-400", hex: "#94a3b8" },
  { color: "bg-lime-500", hex: "#84cc16" },
  { color: "bg-cyan-500", hex: "#06b6d4" },
];

const MATRIX_COLORS = {
  military_airstrike: "#ec4899",
  military_threat_warning: "#f97316",
  urban_fire: "#6366f1",
  flood: "#1d4ed8",
  industrial_explosion: "#ef4444",
  epidemic: "#06b6d4",
  civil_unrest_protest: "#eab308",
  armed_clash: "#a16207",
  road_transport_accident: "#22c55e",
  storm: "#94a3b8",
  firearm_incident: "#a855f7",
  explosive_attack: "#64748b",
};

function paletteFor(index) {
  return TYPE_PALETTE[index % TYPE_PALETTE.length];
}

const toPathLinear = (arr, w, h, max) => {
  if (!arr || arr.length < 2) return "";

  const step = w / (arr.length - 1);

  return arr
    .map(
      (v, i) =>
        `${(i * step).toFixed(1)},${(h - (v / max) * h).toFixed(1)}`
    )
    .join(" ");
};

function Sparkline({ points, color }) {
  const values = points || Array(12).fill(0);
  const max = Math.max(...values, 1);
  const pts = toPathLinear(values, 72, 24, max);

  return (
    <svg viewBox="0 0 72 24" className="w-16 h-6">
      {pts && (
        <polyline
          points={pts}
          fill="none"
          stroke={color}
          strokeWidth="1.7"
        />
      )}
    </svg>
  );
}

export default function IncidentTypesPage() {
  const [startDate, setStartDate] = useState(null);
  const [endDate, setEndDate] = useState(null);

  const [tempStartDate, setTempStartDate] = useState(null);
  const [tempEndDate, setTempEndDate] = useState(null);

  const [compareYear, setCompareYear] = useState(null);
  const [tempCompareYear, setTempCompareYear] = useState(null);

  const [showDatePicker, setShowDatePicker] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  const [filterType, setFilterType] = useState(null);

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const datePickerRef = useRef(null);
  const filterRef = useRef(null);

  useEffect(() => {
    apiFetch("/api/analytics/incident-types")
      .then((r) => { if (!r.ok) throw new Error("Could not load type dates."); return r.json(); })
      .then((d) => {
        const latest = new Date(d.meta.latest_incident_date);

        const monthAgo = new Date(latest);
        monthAgo.setDate(latest.getDate() - 30);

        const start = monthAgo.toISOString().split("T")[0];
        const end = latest.toISOString().split("T")[0];

        setStartDate(start);
        setEndDate(end);

        setTempStartDate(start);
        setTempEndDate(end);
      })
      .catch((err) => { setError(err.message); setLoading(false); });
  }, []);

  useEffect(() => {
    const handler = (e) => {
      if (
        datePickerRef.current &&
        !datePickerRef.current.contains(e.target)
      ) {
        setShowDatePicker(false);
      }

      if (
        filterRef.current &&
        !filterRef.current.contains(e.target)
      ) {
        setShowFilters(false);
      }
    };

    document.addEventListener("mousedown", handler);

    return () => {
      document.removeEventListener("mousedown", handler);
    };
  }, []);

  useEffect(() => {
    if (!startDate || !endDate) return;

    setLoading(true);
    setError("");

    const params = new URLSearchParams({
      start_date: startDate,
      end_date: endDate,
      ...(compareYear ? { compare_year: compareYear } : {}),
    });

    apiFetch(`/api/analytics/incident-types?${params}`)
      .then((r) => { if (!r.ok) throw new Error("Type request failed."); return r.json(); })
      .then((d) => {
        setData(d);
        setLoading(false);
      })
      .catch((err) => {
        console.error(err);
        setError(err.message);
        setLoading(false);
      });
  }, [startDate, endDate, compareYear]);

  if (error && !data) {
    return <div className="min-h-screen bg-[#0b0e14] text-red-300 p-4">{error}</div>;
  }

  if (loading || !data) {
    return (
      <div className="h-screen flex items-center justify-center bg-[#0b0e14] text-white text-sm tracking-widest">
        LOADING TYPES…
      </div>
    );
  }

  const { meta } = data;

  const currentYear = meta.current_year;
  const cmpYear = meta.compare_year;
  const availYears = meta.available_years || [];

  const rawTypes = data.incidents_by_type || [];
  const typesDisplay = filterType
    ? rawTypes.filter((t) => t.label === filterType)
    : rawTypes;
  const visibleTotal = typesDisplay.reduce((sum, type) => sum + Number(type.count), 0);

  const colorMap = {};
  rawTypes.forEach((t, i) => {
    colorMap[t.label] = paletteFor(i);
  });

  const conicStops = (() => {
    let acc = 0;

    return typesDisplay.map((t) => {
      const pct = visibleTotal ? Number(t.count) * 100 / visibleTotal : 0;
      const start = acc;

      acc += pct;

      return `${colorMap[t.label].hex} ${start.toFixed(1)}% ${acc.toFixed(
        1
      )}%`;
    });
  })();

  const conicGradient =
    conicStops.length > 0
      ? `conic-gradient(${conicStops.join(",")})`
      : "conic-gradient(#334155 0% 100%)";

  const totalLabel =
    visibleTotal >= 1_000_000
      ? `${(visibleTotal / 1_000_000).toFixed(1)}M`
      : visibleTotal >= 1_000
      ? `${(visibleTotal / 1_000).toFixed(1)}K`
      : visibleTotal.toLocaleString();

  const severityMatrix = (data.severity_matrix || []).filter((item) => !filterType || item.label === filterType);

  const growthByType = (data.growth_by_type || []).filter((item) => !filterType || item.label === filterType);
  const growthDisplay = growthByType.slice(0, 15);
  const maxGrowthAbs = Math.max(
    1,
    ...growthDisplay.map((g) => Math.abs(g.growth || 0))
  );

  const emerging = (data.emerging || []).filter((item) => !filterType || item.type === filterType);
  const declining = (data.declining || []).filter((item) => !filterType || item.type === filterType);

  const yearOptions = availYears
    .filter((y) => y !== currentYear)
    .map((y) => ({
      value: String(y),
      label: String(y),
    }));

  const allTypeNames = rawTypes.map((t) => t.label);

  return (
    <div className="min-h-screen lg:h-screen bg-[#0b0e14] text-white font-sans flex flex-col overflow-visible lg:overflow-hidden">
      {error && <div className="bg-red-950/50 text-red-200 px-3 py-2 text-xs">{error}</div>}
      <div className="flex-1 p-3 flex flex-col gap-2 overflow-visible lg:overflow-hidden min-h-0">
        {/* HEADER */}
        <div className="flex flex-wrap items-center justify-between gap-2 shrink-0 lg:h-[48px]">
          <div>
            <h1 className="text-xl font-bold tracking-wide">
              INCIDENT TYPES ANALYSIS
            </h1>

            <p className="text-slate-500 text-xs mt-0.5">
              Detailed breakdown and analysis of all incident categories and their characteristics.
            </p>
          </div>

          <div className="flex items-center gap-2">
            {/* DATE RANGE */}
            <div ref={datePickerRef} className="relative">
              <button
                onClick={() => setShowDatePicker((prev) => !prev)}
                className="flex items-center gap-2 whitespace-nowrap text-xs text-slate-300 border border-[#2b3444] bg-[#1a1f29] px-3 py-2 rounded-lg hover:bg-[#222836]"
              >
                <Calendar size={14} />
                {startDate} – {endDate}
              </button>

              {showDatePicker && (
                <div className="absolute right-0 top-full mt-1 bg-[#1a1f29] border border-[#2b3444] rounded-lg shadow-xl z-50 p-3 flex flex-col gap-2 min-w-[300px]">
                  <label className="text-[10px] text-slate-400">
                    Start date
                    <input
                      type="date"
                      value={tempStartDate || ""}
                      onChange={(e) => setTempStartDate(e.target.value)}
                      className="mt-0.5 w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[11px] text-slate-300 outline-none [&::-webkit-calendar-picker-indicator]:invert [&::-webkit-calendar-picker-indicator]:opacity-70"
                    />
                  </label>

                  <label className="text-[10px] text-slate-400">
                    End date
                    <input
                      type="date"
                      value={tempEndDate || ""}
                      onChange={(e) => setTempEndDate(e.target.value)}
                      className="mt-0.5 w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[11px] text-slate-300 outline-none [&::-webkit-calendar-picker-indicator]:invert [&::-webkit-calendar-picker-indicator]:opacity-70"
                    />
                  </label>

                  <div className="flex items-center justify-between mt-1">
                    {yearOptions.length > 0 && (
                      <span className="text-sm text-slate-300 font-medium">
                        Compare to:&nbsp;
                        <select
                          value={tempCompareYear || compareYear || cmpYear}
                          onChange={(e) => setTempCompareYear(e.target.value)}
                          className="bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-sm text-slate-200 outline-none min-w-[90px]"
                        >
                          {yearOptions.map((y) => (
                            <option key={y.value} value={y.value}>
                              {y.label}
                            </option>
                          ))}
                        </select>
                      </span>
                    )}

                    <button
                      onClick={() => {
                        setStartDate(tempStartDate);
                        setEndDate(tempEndDate);

                        if (tempCompareYear !== null) {
                          setCompareYear(tempCompareYear);
                        }

                        setShowDatePicker(false);
                      }}
                      className="ml-auto px-4 py-2 text-sm font-semibold rounded-lg bg-blue-500/15 border border-blue-500/30 text-blue-400 hover:bg-blue-500/25"
                    >
                      Apply →
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* FILTERS */}
            <div ref={filterRef} className="relative">
              <button
                onClick={() => setShowFilters((prev) => !prev)}
                className={`flex items-center gap-2 text-xs border px-3 py-2 rounded-lg hover:bg-[#222836] ${
                  filterType
                    ? "text-blue-400 border-blue-500/40 bg-blue-500/10"
                    : "text-slate-300 border-[#2b3444] bg-[#1a1f29]"
                }`}
              >
                <Filter size={14} />
                {filterType ? `Type: ${filterType}` : "Filters"}
              </button>

              {showFilters && (
                <div className="absolute right-0 top-full mt-1 bg-[#1a1f29] border border-[#2b3444] rounded-lg shadow-xl z-50 min-w-[220px] max-h-60 overflow-y-auto">
                  <button
                    onClick={() => {
                      setFilterType(null);
                      setShowFilters(false);
                    }}
                    className={`block w-full text-left px-3 py-1.5 text-[10px] hover:bg-[#222836] ${
                      !filterType ? "text-blue-400" : "text-slate-300"
                    }`}
                  >
                    All types
                  </button>

                  {allTypeNames.map((name) => (
                    <button
                      key={name}
                      onClick={() => {
                        setFilterType(name);
                        setShowFilters(false);
                      }}
                      className={`block w-full text-left px-3 py-1.5 text-[10px] hover:bg-[#222836] ${
                        filterType === name
                          ? "text-blue-400"
                          : "text-slate-300"
                      }`}
                    >
                      {name}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* FINAL LAYOUT */}
        <div className="grid grid-cols-1 lg:grid-cols-12 lg:grid-rows-2 gap-2 flex-1 min-h-0">
          {/* LEFT TOP: INCIDENTS BY TYPE */}
          <div className="lg:col-span-4 lg:row-span-1 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-[220px] lg:min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-2 shrink-0">
              INCIDENTS BY TYPE{" "}
              <span className="text-slate-500 font-normal">(TOP 10)</span>
            </h3>

            <div className="flex-1 flex items-center gap-3 min-h-0">
              <div
                className="w-24 h-24 rounded-full flex items-center justify-center shrink-0"
                style={{
                  background: conicGradient,
                }}
              >
                <div className="w-14 h-14 rounded-full bg-[#1a1f29] flex flex-col items-center justify-center">
                  <span className="text-white font-bold text-[13px]">
                    {totalLabel}
                  </span>
                  <span className="text-[7px] text-slate-500">
                    Total
                  </span>
                </div>
              </div>

              <div className="space-y-1 text-[9px] flex-1 min-w-0">
                {typesDisplay.map((t) => (
                  <div
                    key={t.label}
                    className="flex items-center justify-between gap-1"
                  >
                    <span className="flex items-center gap-1.5 text-slate-300 truncate">
                      <span
                        className={`w-1.5 h-1.5 rounded-full ${
                          colorMap[t.label]?.color || "bg-slate-400"
                        } shrink-0`}
                      />
                      <span className="truncate">
                        {t.label}
                      </span>
                    </span>

                    <span className="text-slate-500 whitespace-nowrap">
                      {t.count >= 1000
                        ? `${(t.count / 1000).toFixed(1)}K`
                        : t.count}{" "}
                      ({filterType ? "100" : t.pct}%)
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div className="text-[9px] text-slate-400 flex justify-between border-t border-[#2b3444] pt-1.5 mt-1 shrink-0">
              <span>Total</span>
              <span className="text-white font-semibold">
                {visibleTotal.toLocaleString()} (100%)
              </span>
            </div>
          </div>

          {/* LEFT BOTTOM: TYPE SEVERITY MATRIX */}
          <div className="lg:col-span-4 lg:row-span-1 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-[220px] lg:min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide shrink-0">
              TYPE SEVERITY MATRIX
            </h3>

            <p className="text-slate-500 text-[9px] shrink-0 mb-1">
              Average Impact vs Frequency
            </p>

            <div className="flex-1 relative min-h-0 pl-28">
              <svg viewBox="0 0 100 100" className="w-full h-full">
                <line
                  x1="50"
                  y1="0"
                  x2="50"
                  y2="100"
                  stroke="#2b3444"
                  strokeWidth="0.5"
                  strokeDasharray="2 2"
                />

                <line
                  x1="0"
                  y1="50"
                  x2="100"
                  y2="50"
                  stroke="#2b3444"
                  strokeWidth="0.5"
                  strokeDasharray="2 2"
                />

                {severityMatrix.map((b) => {
                  const color = MATRIX_COLORS[b.label] || "#f43f5e";
                  const radius = Math.max(2, b.size / 9);

                  return (
                    <circle
                      key={b.label}
                      cx={Math.max(radius, Math.min(b.x, 100 - radius))}
                      cy={Math.max(radius, Math.min(100 - b.y, 100 - radius))}
                      r={radius}
                      fill={color}
                      opacity="0.9"
                    />
                  );
                })}
              </svg>

              <div className="absolute left-1 top-8 flex flex-col gap-[1px] max-w-[120px]">
                {severityMatrix.map((b) => {
                  const color = MATRIX_COLORS[b.label] || "#f43f5e";

                  return (
                    <div
                      key={b.label}
                      className="flex items-center gap-1 text-[8px] font-semibold truncate"
                      style={{
                        color,
                      }}
                    >
                      <span
                        className="w-2 h-2 rounded-full shrink-0"
                        style={{
                          backgroundColor: color,
                        }}
                      />

                      <span className="truncate">
                        {b.label.replaceAll("_", " ")}
                      </span>
                    </div>
                  );
                })}
              </div>

              <div className="absolute top-0 left-1 text-[7px] text-slate-500 leading-tight">
                High Impact
                <br />
                Low Frequency
              </div>

              <div className="absolute top-0 right-1 text-[7px] text-slate-500 text-right leading-tight">
                High Impact
                <br />
                High Frequency
              </div>

              <div className="absolute bottom-0 left-1 text-[7px] text-slate-500 leading-tight">
                Low Impact
                <br />
                Low Frequency
              </div>

              <div className="absolute bottom-0 right-1 text-[7px] text-slate-500 text-right leading-tight">
                Low Impact
                <br />
                High Frequency
              </div>
            </div>
          </div>

          {/* MIDDLE BIG: GROWTH RATE BY TYPE */}
          <div className="lg:col-span-4 lg:row-span-2 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-[220px] lg:min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide shrink-0">
              GROWTH RATE BY TYPE{" "}
              <span className="text-slate-500 font-normal">
                (VS {cmpYear})
              </span>
            </h3>

            <p className="text-slate-500 text-[9px] shrink-0 mb-2">
              Current year growth compared with the selected comparison year.
            </p>

            <div className="flex-1 flex flex-col justify-between min-h-0 gap-1">
              {growthDisplay.length === 0 ? (
                <div className="flex-1 flex items-center justify-center text-slate-500 text-[10px]">
                  No data
                </div>
              ) : (
                growthDisplay.map((g) => (
                  <div
                    key={g.label}
                    className="flex items-center gap-2 text-[9px]"
                  >
                    <span className="text-slate-300 w-32 shrink-0 truncate">
                      {g.label}
                    </span>

                    <div className="flex-1 h-2.5 bg-[#111827] rounded-full overflow-hidden relative">
                      <div
                        className={`h-full ${
                          g.growth >= 0 ? "bg-emerald-500" : "bg-red-500"
                        } rounded-full absolute`}
                        style={{
                          width: `${(Math.abs(g.growth) / maxGrowthAbs) * 50}%`,
                          left:
                            g.growth >= 0
                              ? "50%"
                              : `${
                                  50 -
                                  (Math.abs(g.growth) / maxGrowthAbs) * 50
                                }%`,
                        }}
                      />

                      <div className="absolute left-1/2 top-0 bottom-0 w-px bg-slate-600" />
                    </div>

                    <span
                      className={`w-14 text-right shrink-0 font-semibold ${
                        g.growth >= 0 ? "text-emerald-400" : "text-red-400"
                      }`}
                    >
                      {g.growth >= 0 ? "+" : ""}
                      {g.growth}%
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* RIGHT TOP: EMERGING */}
          <div className="lg:col-span-4 lg:row-span-1 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-[220px] lg:min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-2 shrink-0">
              EMERGING INCIDENT TYPES
            </h3>

            <div className="grid grid-cols-[1fr_auto_auto_auto] gap-x-3 text-[8px] text-slate-500 mb-2 shrink-0">
              <span>Type</span>
              <span>{currentYear} Count</span>
              <span>Growth</span>
              <span>Trend</span>
            </div>

            <div className="flex-1 flex flex-col justify-around min-h-0">
              {emerging.length === 0 ? (
                <div className="flex-1 flex items-center justify-center text-slate-500 text-[10px]">
                  No emerging types
                </div>
              ) : (
                emerging.map((e) => (
                  <div
                    key={e.type}
                    className="grid grid-cols-[1fr_auto_auto_auto] gap-x-3 items-center text-[10px]"
                  >
                    <span className="text-white truncate">
                      {e.type}
                    </span>

                    <span className="text-slate-300">
                      {e.count >= 1000
                        ? `${(e.count / 1000).toFixed(1)}K`
                        : e.count.toLocaleString()}
                    </span>

                    <span className="text-emerald-400 font-semibold">
                      +{e.growth}%
                    </span>

                    <Sparkline
                      points={e.sparkline || Array(12).fill(0)}
                      color="#22c55e"
                    />
                  </div>
                ))
              )}
            </div>
          </div>

          {/* RIGHT BOTTOM: DECLINING */}
          <div className="lg:col-span-4 lg:row-span-1 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-[220px] lg:min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-2 shrink-0">
              DECLINING INCIDENT TYPES
            </h3>

            <div className="grid grid-cols-[1fr_auto_auto_auto] gap-x-3 text-[8px] text-slate-500 mb-2 shrink-0">
              <span>Type</span>
              <span>{currentYear} Count</span>
              <span>Change</span>
              <span>Trend</span>
            </div>

            <div className="flex-1 flex flex-col justify-around min-h-0">
              {declining.length === 0 ? (
                <div className="flex-1 flex items-center justify-center text-slate-500 text-[10px]">
                  No declining types
                </div>
              ) : (
                declining.map((d) => (
                  <div
                    key={d.type}
                    className="grid grid-cols-[1fr_auto_auto_auto] gap-x-3 items-center text-[10px]"
                  >
                    <span className="text-white truncate">
                      {d.type}
                    </span>

                    <span className="text-slate-300">
                      {d.count >= 1000
                        ? `${(d.count / 1000).toFixed(1)}K`
                        : d.count.toLocaleString()}
                    </span>

                    <span className="text-red-400 font-semibold">
                      {d.change}%
                    </span>

                    <Sparkline
                      points={d.sparkline || Array(12).fill(0)}
                      color="#ef4444"
                    />
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
