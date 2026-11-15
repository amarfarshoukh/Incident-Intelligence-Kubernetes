import apiFetch from "../services/apiFetch";
import { useState, useEffect, useRef } from "react";
import { Calendar, ChevronDown, AlertTriangle } from "lucide-react";

// ─── Constants ────────────────────────────────────────────────────────────────
const MONTHS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

const DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

const HEATMAP_COLS = [
  "00:00", "04:00", "08:00", "12:00", "16:00", "20:00",
];

const TYPE_COLORS = [
  "bg-red-500",
  "bg-orange-500",
  "bg-yellow-500",
  "bg-pink-500",
  "bg-orange-400",
  "bg-blue-500",
  "bg-teal-500",
  "bg-slate-400",
];

const THREAT_META = {
  critical: {
    label: "CRITICAL",
    cls: "bg-red-500/20 text-red-400 border-red-500/30",
  },
  high: {
    label: "HIGH",
    cls: "bg-orange-500/20 text-orange-400 border-orange-500/30",
  },
  medium: {
    label: "MEDIUM",
    cls: "bg-yellow-500/20 text-yellow-400 border-yellow-500/30",
  },
  low: {
    label: "LOW",
    cls: "bg-blue-500/20 text-blue-400 border-blue-500/30",
  },
  very_low: {
    label: "VERY LOW",
    cls: "bg-green-500/20 text-green-400 border-green-500/30",
  },
};

const SEASON_ORDER = ["Winter", "Spring", "Summer", "Fall"];

const SEASON_RANGES = {
  Winter: "Dec – Feb",
  Spring: "Mar – May",
  Summer: "Jun – Aug",
  Fall: "Sep – Nov",
};

// ─── Helpers ──────────────────────────────────────────────────────────────────
const toPath = (arr, w, h, max) => {
  if (!arr || arr.length < 2) return "";

  const step = w / (arr.length - 1);

  return arr
    .map(
      (v, i) =>
        `${i === 0 ? "M" : "L"} ${(i * step).toFixed(1)} ${(h - (v / max) * h).toFixed(1)}`
    )
    .join(" ");
};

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

const heatColor = (v) => {
  if (v > 0.75) return "#facc15";
  if (v > 0.55) return "#fb923c";
  if (v > 0.40) return "#22c55e";
  if (v > 0.25) return "#14b8a6";

  return "#1e3a5f";
};

const threatKey = (str) =>
  (str || "").toLowerCase().replace(/\s+/g, "_");

// ─── Dropdown helper component ────────────────────────────────────────────────
function Dropdown({ label, options, onSelect, className = "" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    const handler = (e) => {
      if (ref.current && !ref.current.contains(e.target)) {
        setOpen(false);
      }
    };

    document.addEventListener("mousedown", handler);

    return () => document.removeEventListener("mousedown", handler);
  }, []);

  return (
    <div ref={ref} className={`relative ${className}`}>
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-1 text-[10px] text-slate-400 border border-[#2b3444] px-2 py-1 rounded-md hover:bg-[#222836] bg-[#1a1f29]"
      >
        {label}

        <ChevronDown
          size={10}
          className={`transition-transform ${open ? "rotate-180" : ""}`}
        />
      </button>

      {open && (
        <div className="absolute right-0 top-full mt-1 bg-[#1a1f29] border border-[#2b3444] rounded-lg shadow-xl z-50 min-w-[120px]">
          {options.map((opt) => (
            <button
              key={opt.value}
              onClick={() => {
                onSelect(opt.value);
                setOpen(false);
              }}
              className="block w-full text-left px-3 py-1.5 text-[10px] text-slate-300 hover:bg-[#222836] hover:text-white"
            >
              {opt.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

// ─── Main Component ───────────────────────────────────────────────────────────
export default function IncidentTrendsPage() {
  // ── Applied state: only these trigger backend refresh ───────────────────────
  const [startDate, setStartDate] = useState(null);
  const [endDate, setEndDate] = useState(null);
  const [compareYear, setCompareYear] = useState(null);

  // ── Temporary date popup state: does not trigger refresh until Apply ────────
  const [tempStartDate, setTempStartDate] = useState("");
  const [tempEndDate, setTempEndDate] = useState("");
  const [tempCompareYear, setTempCompareYear] = useState("");

  const [granularity, setGranularity] = useState("daily");
  const [showDatePicker, setShowDatePicker] = useState(false);
  const [showPeakModal, setShowPeakModal] = useState(false);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const datePickerRef = useRef(null);

  // ── Close date picker on outside click ──────────────────────────────────────
  useEffect(() => {
    const handler = (e) => {
      if (
        datePickerRef.current &&
        !datePickerRef.current.contains(e.target)
      ) {
        setShowDatePicker(false);
      }
    };

    document.addEventListener("mousedown", handler);

    return () => document.removeEventListener("mousedown", handler);
  }, []);

  // ── Initial metadata fetch only ─────────────────────────────────────────────
  useEffect(() => {
    apiFetch("/api/analytics/incident-trends")
      .then((r) => { if (!r.ok) throw new Error("Could not load trend dates."); return r.json(); })
      .then((d) => {
        const latest = new Date(d.meta.latest_incident_date);

        const monthAgo = new Date(latest);
        monthAgo.setDate(latest.getDate() - 30);

        const defaultStart = monthAgo.toISOString().split("T")[0];
        const defaultEnd = latest.toISOString().split("T")[0];
        const defaultCompare = String(d.meta.compare_year);

        setStartDate(defaultStart);
        setEndDate(defaultEnd);
        setCompareYear(defaultCompare);

        setTempStartDate(defaultStart);
        setTempEndDate(defaultEnd);
        setTempCompareYear(defaultCompare);
      })
      .catch((err) => { setError(err.message); setLoading(false); });
  }, []);

  // ── Fetch: only applied state refreshes page ────────────────────────────────
  useEffect(() => {
    if (!startDate || !endDate) return;

    setLoading(true);
    setError("");

    const params = new URLSearchParams({
      start_date: startDate,
      end_date: endDate,
      granularity,
      ...(compareYear ? { compare_year: compareYear } : {}),
    });

    apiFetch(`/api/analytics/incident-trends?${params}`)
      .then((r) => { if (!r.ok) throw new Error("Trend request failed."); return r.json(); })
      .then((d) => {
        setData(d);
        setLoading(false);
      })
      .catch((err) => {
        console.error(err);
        setError(err.message);
        setLoading(false);
      });
  }, [startDate, endDate, granularity, compareYear]);

  const openDatePicker = () => {
    setTempStartDate(startDate || "");
    setTempEndDate(endDate || "");
    setTempCompareYear(compareYear || "");
    setShowDatePicker((o) => !o);
  };

  const applyDatePicker = () => {
    if (!tempStartDate || !tempEndDate) return;

    setStartDate(tempStartDate);
    setEndDate(tempEndDate);
    setCompareYear(tempCompareYear || null);
    setShowDatePicker(false);
  };

  // ── Loading ─────────────────────────────────────────────────────────────────
  if (error && !data) {
    return <div className="min-h-screen bg-[#0b0e14] text-red-300 p-4">{error}</div>;
  }

  if (loading || !data) {
    return (
      <div className="h-screen flex items-center justify-center bg-[#0b0e14] text-white text-sm tracking-widest">
        LOADING TRENDS…
      </div>
    );
  }

  // ── Derived: meta ───────────────────────────────────────────────────────────
  const { meta } = data;
  const currentYear = meta.current_year;
  const cmpYear = meta.compare_year;
  const availYears = meta.available_years || [];

  // ── Derived: Incidents over time ────────────────────────────────────────────
  const allPeriods = [
    ...new Set((data.over_time || []).map((r) => r.period)),
  ].sort();

  const overTimeSeries = {
    critical: [],
    high: [],
    medium: [],
    low: [],
    veryLow: [],
  };

  const overTimeMap = {};

  (data.over_time || []).forEach((row) => {
    if (!overTimeMap[row.period]) {
      overTimeMap[row.period] = {};
    }

    overTimeMap[row.period][threatKey(row.threat_level)] = row.count;
  });

  allPeriods.forEach((p) => {
    const m = overTimeMap[p] || {};

    overTimeSeries.critical.push(m.critical || 0);
    overTimeSeries.high.push(m.high || 0);
    overTimeSeries.medium.push(m.medium || 0);
    overTimeSeries.low.push(m.low || 0);
    overTimeSeries.veryLow.push(m.very_low || 0);
  });

  const maxOverTime =
    Math.max(
      1,
      ...overTimeSeries.critical,
      ...overTimeSeries.high,
      ...overTimeSeries.medium,
      ...overTimeSeries.low,
      ...overTimeSeries.veryLow
    ) * 1.1;

  // ── Derived: Trend comparison ─────────────────────────────────────────────
  const compCurrentYear = Array(12).fill(0);
  const compPrevYear = Array(12).fill(0);

  (data.trend_comparison || []).forEach((row) => {
    if (row.year === currentYear) {
      compCurrentYear[row.month - 1] = row.count;
    }

    if (row.year === cmpYear) {
      compPrevYear[row.month - 1] = row.count;
    }
  });

  const maxComparison = Math.max(
    1,
    ...compCurrentYear,
    ...compPrevYear
  );

  const overTimeLabels = (() => {
    if (!allPeriods.length) return [];

    if (allPeriods.length <= 12) {
      return allPeriods.map((p) =>
        p.slice(5, 7) === "01" ? p.slice(0, 7) : p.slice(5, 7)
      );
    }

    const step = Math.floor(allPeriods.length / 11);

    return allPeriods
      .filter((_, i) => i % step === 0)
      .map((p) => p.slice(5, 7));
  })();

  // ── Derived: Trend by type ────────────────────────────────────────────────
  const trendByType = data.trend_by_type || [];
  const maxTrendType = Math.max(
    1,
    ...trendByType.map((t) => t.value)
  );

  // ── Derived: Trend by day of week ─────────────────────────────────────────
  const dayMap = {};

  (data.trend_by_day || []).forEach((r) => {
    dayMap[r.day] = r.value;
  });

  const trendByDay = [1, 2, 3, 4, 5, 6, 0].map((d) => ({
    day: DAY_NAMES[d],
    value: dayMap[d] || 0,
  }));

  const maxDayVal = Math.max(
    1,
    ...trendByDay.map((d) => d.value)
  );

  // ── Derived: Heatmap ──────────────────────────────────────────────────────
  const dayHourGrid = Array.from(
    { length: 7 },
    () => Array(24).fill(0)
  );

  (data.trend_by_time_of_day || []).forEach((row) => {
    if (
      row.day >= 0 &&
      row.day <= 6 &&
      row.hour >= 0 &&
      row.hour <= 23
    ) {
      dayHourGrid[row.day][row.hour] = row.count;
    }
  });

  const maxDayHour = Math.max(
    1,
    ...dayHourGrid.flat()
  );

  const heatmapRows = [1, 2, 3, 4, 5, 6, 0];
  const heatmapRowLabels = heatmapRows.map((d) => DAY_NAMES[d]);

  const heatmapData = heatmapRows.map((dayIdx) =>
    Array.from({ length: 6 }, (_, b) => {
      const slice = dayHourGrid[dayIdx].slice(b * 4, b * 4 + 4);

      return slice.reduce((a, v) => a + v, 0) / maxDayHour;
    })
  );

  // ── Derived: Seasonal trend ───────────────────────────────────────────────
  const seasonalTrend = (data.seasonal_trend || []).map((r) => r.count);
  const maxSeasonal = Math.max(1, ...seasonalTrend);

  const seasonalDates = (data.seasonal_trend || []).map((r) => r.date);

  const seasonalLabels = (() => {
    if (!seasonalDates.length) return MONTHS;

    const seen = new Set();

    return seasonalDates.reduce((acc, d) => {
      const m = d.slice(5, 7);

      if (!seen.has(m)) {
        seen.add(m);
        acc.push(MONTHS[parseInt(m, 10) - 1]);
      }

      return acc;
    }, []);
  })();

  // ── Derived: Seasonal summary ─────────────────────────────────────────────
  const seasonMap = {};

  (data.seasonal_summary || []).forEach((s) => {
    seasonMap[s.season] = s;
  });

  const seasons = SEASON_ORDER.map((name) => {
    const s = seasonMap[name] || {
      count: 0,
      prev_count: 0,
      pct_change: null,
    };

    return {
      name: `${name} (${SEASON_RANGES[name]})`,
      value: (s.count || 0).toLocaleString(),
      pctChange: s.pct_change,
      up: s.pct_change != null ? s.pct_change >= 0 : null,
      change:
        s.pct_change != null
          ? `${s.pct_change >= 0 ? "+" : ""}${s.pct_change}% vs ${cmpYear}`
          : `No data for ${cmpYear}`,
    };
  });

  // ── Derived: Peak periods ─────────────────────────────────────────────────
  const allPeakPeriods = (data.peak_periods || []).map((p) => {
    const key = threatKey(p.dominant_threat);
    const meta = THREAT_META[key] || THREAT_META.medium;

    return {
      range: p.period,
      count: `${Number(p.count).toLocaleString()} incidents`,
      level: meta.label,
      color: meta.cls,
    };
  });

  const peakPeriods = allPeakPeriods.slice(0, 4);

  // ── Year options ──────────────────────────────────────────────────────────
  const yearOptions = availYears
    .filter((y) => y !== currentYear)
    .map((y) => ({
      value: String(y),
      label: String(y),
    }));

  const granularityOptions = [
    { value: "daily", label: "Daily" },
    { value: "monthly", label: "Monthly" },
    { value: "yearly", label: "Yearly" },
  ];

  const granularityLabel = {
    daily: "Daily",
    monthly: "Monthly",
    yearly: "Yearly",
  }[granularity];

  return (
    <div className="min-h-screen lg:h-screen bg-[#0b0e14] text-white font-sans flex flex-col overflow-visible lg:overflow-hidden">
      {error && <div className="bg-red-950/50 text-red-200 px-3 py-2 text-xs">{error}</div>}
      <div className="flex-1 p-3 flex flex-col gap-2 overflow-visible lg:overflow-hidden min-h-0">
        {/* HEADER */}
        <div className="flex flex-wrap items-center justify-between gap-2 shrink-0">
          <div>
            <h1 className="text-xl font-bold tracking-wide">
              INCIDENTS TRENDS
            </h1>

            <p className="text-slate-500 text-xs mt-0.5">
              Deep dive into how incidents have evolved over time and what patterns are emerging.
            </p>
          </div>

          <div className="flex items-center gap-2">
            {/* Date + Compare picker */}
            <div ref={datePickerRef} className="relative">
              <button
                onClick={openDatePicker}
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
                      value={tempStartDate}
                      onChange={(e) => setTempStartDate(e.target.value)}
                      className="mt-0.5 w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[11px] text-slate-300 outline-none [&::-webkit-calendar-picker-indicator]:invert [&::-webkit-calendar-picker-indicator]:opacity-70"
                    />
                  </label>

                  <label className="text-[10px] text-slate-400">
                    End date
                    <input
                      type="date"
                      value={tempEndDate}
                      onChange={(e) => setTempEndDate(e.target.value)}
                      className="mt-0.5 w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[11px] text-slate-300 outline-none [&::-webkit-calendar-picker-indicator]:invert [&::-webkit-calendar-picker-indicator]:opacity-70"
                    />
                  </label>

                  <div className="flex items-center justify-between gap-3 mt-2">
                    <span className="text-sm font-semibold text-slate-300">
                      Compare to:
                    </span>

                    <select
                      value={tempCompareYear}
                      onChange={(e) => setTempCompareYear(e.target.value)}
                      className="bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-sm text-slate-300 outline-none"
                    >
                      {yearOptions.map((y) => (
                        <option key={y.value} value={y.value}>
                          {y.label}
                        </option>
                      ))}
                    </select>

                    <button
                      onClick={applyDatePicker}
                      className="bg-blue-600/20 border border-blue-500/40 text-blue-400 hover:text-blue-300 hover:bg-blue-600/30 px-4 py-2 rounded-lg text-sm font-semibold"
                    >
                      Apply →
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* ROW 1 */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-2 flex-[1.3] min-h-[250px] lg:min-h-0">
          {/* Incidents over time */}
          <div className="lg:col-span-7 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-[220px] lg:min-h-0">
            <div className="flex items-center justify-between mb-1 shrink-0">
              <h3 className="text-white font-bold text-xs tracking-wide">
                INCIDENTS OVER TIME
              </h3>

              <Dropdown
                label={granularityLabel}
                options={granularityOptions}
                onSelect={(v) => setGranularity(v)}
              />
            </div>

            <div className="flex items-center gap-3 text-[9px] text-slate-400 mb-1 shrink-0">
              {[
                ["#ef4444", "Critical"],
                ["#f97316", "High"],
                ["#eab308", "Medium"],
                ["#3b82f6", "Low"],
                ["#22c55e", "Very Low"],
              ].map(([c, l]) => (
                <span key={l} className="flex items-center gap-1">
                  <span
                    className="w-1.5 h-1.5 rounded-full"
                    style={{ background: c }}
                  />
                  {l}
                </span>
              ))}
            </div>

            <div className="flex-1 min-h-0 relative">
              {allPeriods.length === 0 ? (
                <div className="h-full flex items-center justify-center text-slate-500 text-[10px]">
                  No data for this range
                </div>
              ) : (
                <svg
                  viewBox="0 0 450 150"
                  preserveAspectRatio="none"
                  className="w-full h-full"
                >
                  <path
                    d={toPath(overTimeSeries.critical, 450, 150, maxOverTime)}
                    fill="none"
                    stroke="#ef4444"
                    strokeWidth="1.5"
                  />

                  <path
                    d={toPath(overTimeSeries.high, 450, 150, maxOverTime)}
                    fill="none"
                    stroke="#f97316"
                    strokeWidth="1.5"
                  />

                  <path
                    d={toPath(overTimeSeries.medium, 450, 150, maxOverTime)}
                    fill="none"
                    stroke="#eab308"
                    strokeWidth="1.5"
                  />

                  <path
                    d={toPath(overTimeSeries.low, 450, 150, maxOverTime)}
                    fill="none"
                    stroke="#3b82f6"
                    strokeWidth="1.5"
                  />

                  <path
                    d={toPath(overTimeSeries.veryLow, 450, 150, maxOverTime)}
                    fill="none"
                    stroke="#22c55e"
                    strokeWidth="1.5"
                  />
                </svg>
              )}
            </div>

            <div className="flex justify-between text-[8px] text-slate-500 mt-1 shrink-0">
              {overTimeLabels.map((l, i) => (
                <span key={i}>{l}</span>
              ))}
            </div>
          </div>

          {/* Trend comparison */}
          <div className="lg:col-span-5 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-[220px] lg:min-h-0">
            <div className="flex items-center justify-between mb-1 shrink-0">
              <h3 className="text-white font-bold text-xs tracking-wide">
                TREND COMPARISON
              </h3>

              <Dropdown
                label="By Month"
                options={[{ value: "monthly", label: "By Month" }]}
                onSelect={() => {}}
              />
            </div>

            <div className="flex items-center gap-3 text-[9px] text-slate-400 mb-1 shrink-0">
              <span className="flex items-center gap-1">
                <span className="w-2 h-2 rounded-full bg-blue-500" />
                {currentYear}
              </span>

              <span className="flex items-center gap-1">
                <span className="w-2 h-2 rounded-full bg-slate-500" />
                {cmpYear}
              </span>
            </div>

            <div className="flex-1 min-h-0">
              <svg
                viewBox="0 0 320 150"
                preserveAspectRatio="none"
                className="w-full h-full"
              >
                <polyline
                  points={toPathLinear(compCurrentYear, 320, 150, maxComparison)}
                  fill="none"
                  stroke="#3b82f6"
                  strokeWidth="2"
                />

                {compCurrentYear.map((v, i) => {
                  const step = 320 / (compCurrentYear.length - 1);

                  return (
                    <circle
                      key={i}
                      cx={i * step}
                      cy={150 - (v / maxComparison) * 150}
                      r="3"
                      fill="#3b82f6"
                    />
                  );
                })}

                <polyline
                  points={toPathLinear(compPrevYear, 320, 150, maxComparison)}
                  fill="none"
                  stroke="#64748b"
                  strokeWidth="1.5"
                  strokeDasharray="5 4"
                />

                {compPrevYear.map((v, i) => {
                  const step = 320 / (compPrevYear.length - 1);

                  return (
                    <circle
                      key={i}
                      cx={i * step}
                      cy={150 - (v / maxComparison) * 150}
                      r="2.5"
                      fill="#64748b"
                    />
                  );
                })}
              </svg>
            </div>

            <div className="flex justify-between text-[8px] text-slate-500 mt-1 shrink-0">
              {MONTHS.map((m) => (
                <span key={m}>{m}</span>
              ))}
            </div>
          </div>
        </div>

        {/* ROW 2 */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-2 flex-[1.3] min-h-0">
          {/* Trend by incident type */}
          <div className="lg:col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-[180px] lg:min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-2 shrink-0">
              TREND BY INCIDENT TYPE{" "}
              <span className="text-slate-500 font-normal">(TOTAL)</span>
            </h3>

            <div className="flex-1 flex flex-col gap-2 overflow-hidden">
              {trendByType.length === 0 ? (
                <div className="flex-1 flex items-center justify-center text-slate-500 text-[10px]">
                  No data
                </div>
              ) : (
                trendByType.map((t, i) => (
                  <div key={t.label} className="flex items-center gap-2 text-[9px]">
                    <span className="text-slate-300 w-28 shrink-0 truncate">
                      {t.label}
                    </span>

                    <div className="flex-1 h-2.5 bg-[#111827] rounded-full overflow-hidden">
                      <div
                        className={`h-full ${TYPE_COLORS[i % TYPE_COLORS.length]} rounded-full`}
                        style={{
                          width: `${(t.value / maxTrendType) * 100}%`,
                        }}
                      />
                    </div>

                    <span className="text-white font-semibold w-12 text-right shrink-0">
                      {Number(t.value).toLocaleString()}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Trend by day of week */}
          <div className="lg:col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-[180px] lg:min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-2 shrink-0">
              TREND BY DAY OF WEEK{" "}
              <span className="text-slate-500 font-normal">(TOTAL INCIDENTS)</span>
            </h3>

            <div className="flex-1 flex items-end justify-between gap-2 min-h-0">
              {trendByDay.map((d) => (
                <div
                  key={d.day}
                  className="flex-1 flex flex-col items-center justify-end h-full gap-1"
                >
                  <span className="text-[9px] text-slate-300">
                    {d.value.toFixed(1)}
                  </span>

                  <div
                    className="w-full bg-blue-500 rounded-t-[2px]"
                    style={{
                      height: `${(d.value / maxDayVal) * 70}%`,
                    }}
                  />
                </div>
              ))}
            </div>

            <div className="flex justify-between text-[8px] text-slate-500 mt-1 shrink-0">
              {trendByDay.map((d) => (
                <span key={d.day}>{d.day}</span>
              ))}
            </div>
          </div>

          {/* Trend by time of day */}
          <div className="lg:col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-[180px] lg:min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-2 shrink-0">
              TREND BY TIME OF DAY{" "}
              <span className="text-slate-500 font-normal">(TOTAL INCIDENTS)</span>
            </h3>

            <div className="flex-1 flex gap-2 min-h-0">
              <div className="flex flex-col justify-between text-[7px] text-slate-500 shrink-0 py-0.5">
                {heatmapRowLabels.map((d) => (
                  <span key={d}>{d}</span>
                ))}
              </div>

              <div className="flex-1 grid grid-rows-7 gap-[2px] min-h-0">
                {heatmapData.map((row, r) => (
                  <div key={r} className="grid grid-cols-6 gap-[2px]">
                    {row.map((v, c) => (
                      <div
                        key={c}
                        className="rounded-[1px]"
                        style={{
                          background: heatColor(v),
                        }}
                      />
                    ))}
                  </div>
                ))}
              </div>

              <div className="flex flex-col items-center justify-between text-[7px] text-slate-500 shrink-0 py-0.5">
                <span>High</span>

                <div className="w-1.5 flex-1 rounded-full bg-gradient-to-b from-yellow-400 via-green-500 to-blue-900 my-1" />

                <span>Low</span>
              </div>
            </div>

            <div className="flex justify-between text-[7px] text-slate-500 mt-1 pl-6 shrink-0">
              {HEATMAP_COLS.map((c) => (
                <span key={c}>{c}</span>
              ))}
            </div>
          </div>
        </div>

        {/* ROW 3 */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-2 flex-1 min-h-0">
          {/* Seasonal trend */}
          <div className="lg:col-span-8 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-[220px] lg:min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 shrink-0">
              SEASONAL TREND ANALYSIS
            </h3>

            <div className="flex-1 min-h-0">
              {seasonalTrend.length < 2 ? (
                <div className="h-full flex items-center justify-center text-slate-500 text-[10px]">
                  No data
                </div>
              ) : (
                <svg
                  viewBox="0 0 500 110"
                  preserveAspectRatio="none"
                  className="w-full h-full"
                >
                  <defs>
                    <linearGradient id="seasonalFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#a855f7" stopOpacity="0.5" />
                      <stop offset="100%" stopColor="#a855f7" stopOpacity="0" />
                    </linearGradient>
                  </defs>

                  {(() => {
                    const step = 500 / (seasonalTrend.length - 1);

                    const linePoints = seasonalTrend
                      .map(
                        (v, i) =>
                          `${(i * step).toFixed(1)},${(110 - (v / maxSeasonal) * 110).toFixed(1)}`
                      )
                      .join(" ");

                    const areaPoints = `0,110 ${linePoints} 500,110`;

                    return (
                      <>
                        <polygon points={areaPoints} fill="url(#seasonalFill)" />

                        <polyline
                          points={linePoints}
                          fill="none"
                          stroke="#a855f7"
                          strokeWidth="2"
                        />
                      </>
                    );
                  })()}
                </svg>
              )}
            </div>

            <div className="flex justify-between text-[8px] text-slate-500 mt-1 shrink-0">
              {seasonalLabels.map((m, i) => (
                <span key={i}>{m}</span>
              ))}
            </div>

            <div className="grid grid-cols-4 gap-2 mt-2 shrink-0">
              {seasons.map((s) => (
                <div
                  key={s.name}
                  className="bg-[#111827] border border-[#2b3444] rounded-lg px-2 py-1.5"
                >
                  <div className="text-[8px] text-slate-400">
                    {s.name}
                  </div>

                  <div className="text-sm font-bold text-white leading-tight">
                    {s.value}
                  </div>

                  {s.up !== null ? (
                    <div
                      className={`text-[8px] ${
                        s.up ? "text-emerald-400" : "text-red-400"
                      }`}
                    >
                      {s.up ? "↑" : "↓"} {s.change}
                    </div>
                  ) : (
                    <div className="text-[8px] text-slate-500">
                      {s.change}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* Peak incident periods */}
          <div className="lg:col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-[220px] lg:min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-2 shrink-0">
              PEAK INCIDENT PERIODS
            </h3>

            <div className="flex-1 flex flex-col justify-between min-h-0">
              {peakPeriods.length === 0 ? (
                <div className="flex-1 flex items-center justify-center text-slate-500 text-[10px]">
                  No data
                </div>
              ) : (
                peakPeriods.map((p) => (
                  <div
                    key={p.range}
                    className="flex items-center justify-between gap-2"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <AlertTriangle
                        size={12}
                        className="text-slate-500 shrink-0"
                      />

                      <div className="min-w-0">
                        <div className="text-[9px] text-white truncate">
                          {p.range}
                        </div>

                        <div className="text-[8px] text-slate-500">
                          {p.count}
                        </div>
                      </div>
                    </div>

                    <span
                      className={`text-[8px] font-bold border rounded px-1.5 py-0.5 shrink-0 ${p.color}`}
                    >
                      {p.level}
                    </span>
                  </div>
                ))
              )}
            </div>

            <div className="text-center mt-2 shrink-0">
              <button
                onClick={() => setShowPeakModal(true)}
                className="text-blue-400 text-[10px] font-medium hover:text-blue-300"
              >
                View all peak periods →
              </button>
            </div>
          </div>
        </div>

        {showPeakModal && (
          <div className="fixed inset-0 bg-black/70 backdrop-blur-sm z-[999] flex items-center justify-center">
            <div className="w-[700px] max-h-[80vh] overflow-hidden bg-[#1a1f29] border border-[#2b3444] rounded-2xl shadow-2xl flex flex-col">
              <div className="flex items-center justify-between px-5 py-4 border-b border-[#2b3444]">
                <h2 className="text-lg font-bold text-white">
                  All Peak Incident Periods
                </h2>

                <button
                  onClick={() => setShowPeakModal(false)}
                  className="text-slate-400 hover:text-white"
                >
                  ✕
                </button>
              </div>

              <div className="overflow-y-auto p-4 flex flex-col gap-3">
                {allPeakPeriods.map((p, idx) => (
                  <div
                    key={idx}
                    className="flex items-center justify-between bg-[#111827] border border-[#2b3444] rounded-lg p-3"
                  >
                    <div className="flex items-center gap-3">
                      <AlertTriangle
                        size={15}
                        className="text-slate-500"
                      />

                      <div>
                        <div className="text-sm text-white">
                          {p.range}
                        </div>

                        <div className="text-xs text-slate-500">
                          {p.count}
                        </div>
                      </div>
                    </div>

                    <span
                      className={`text-[10px] font-bold border rounded px-2 py-1 ${p.color}`}
                    >
                      {p.level}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
