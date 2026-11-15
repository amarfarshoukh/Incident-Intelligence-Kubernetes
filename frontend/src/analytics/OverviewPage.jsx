import apiFetch from "../services/apiFetch";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  LayoutDashboard,
  Layers3,
  MapPin,
  Activity,
  Calendar,
  ChevronDown,
} from "lucide-react";

import {
  MapContainer,
  TileLayer,
  CircleMarker,
  Tooltip,
  useMap,
} from "react-leaflet";

import "leaflet/dist/leaflet.css";

const API_BASE = "/api/analytics";

const MONTHS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

const LEBANON_BOUNDS = [
  [33.05, 35.05],
  [34.75, 36.65],
];

function formatNumber(value) {
  return Number(value || 0).toLocaleString();
}

function LebanonMapFit() {
  const map = useMap();

  useEffect(() => {
    map.fitBounds(LEBANON_BOUNDS, {
      padding: [18, 18],
      animate: false,
    });
  }, [map]);

  return null;
}

function densityColor(value) {
  if (value >= 0.8) return "#ef4444";
  if (value >= 0.6) return "#f97316";
  if (value >= 0.4) return "#eab308";
  if (value >= 0.2) return "#3b82f6";
  return "#60a5fa";
}

function toSmoothPath(values, width, height, maxValue) {
  if (!values || values.length === 0) return "";

  const step = width / Math.max(values.length - 1, 1);

  const points = values.map((v, i) => ({
    x: i * step,
    y: height - (Number(v || 0) / maxValue) * height,
  }));

  if (points.length === 1) {
    return `M ${points[0].x} ${points[0].y}`;
  }

  let d = `M ${points[0].x.toFixed(1)} ${points[0].y.toFixed(1)}`;

  for (let i = 1; i < points.length; i++) {
    const prev = points[i - 1];
    const curr = points[i];
    const cx = (prev.x + curr.x) / 2;

    d += ` C ${cx.toFixed(1)} ${prev.y.toFixed(1)}, ${cx.toFixed(1)} ${curr.y.toFixed(1)}, ${curr.x.toFixed(1)} ${curr.y.toFixed(1)}`;
  }

  return d;
}

function toAreaPath(linePath, width, height) {
  if (!linePath) return "";
  return `${linePath} L ${width} ${height} L 0 ${height} Z`;
}

export default function OverviewPage() {
  const dateRef = useRef(null);

  const [analyticsData, setAnalyticsData] = useState(null);
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [tempStartDate, setTempStartDate] = useState("");
  const [tempEndDate, setTempEndDate] = useState("");
  const [showDate, setShowDate] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const handleClickOutside = (event) => {
      if (dateRef.current && !dateRef.current.contains(event.target)) {
        setShowDate(false);
      }
    };

    document.addEventListener("mousedown", handleClickOutside);

    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, []);

  const fetchOverview = async (start, end) => {
    setLoading(true);
    setError("");

    try {
      const url =
        start && end
          ? `${API_BASE}/overview?start_date=${start}&end_date=${end}`
          : `${API_BASE}/overview`;

      const res = await apiFetch(url);
      const json = await res.json();
      if (!res.ok) throw new Error(json.error || "Overview request failed.");

      if (!start && !end && json.latest_incident_date) {
        const latest = new Date(json.latest_incident_date);
        const monthAgo = new Date(latest);

        monthAgo.setDate(latest.getDate() - 30);

        const s = monthAgo.toISOString().split("T")[0];
        const e = latest.toISOString().split("T")[0];

        setStartDate(s);
        setEndDate(e);
        setTempStartDate(s);
        setTempEndDate(e);

        setLoading(false);
        return;
      }

      setAnalyticsData(json);
    } catch (err) {
      console.error("Overview load failed:", err);
      setError(err.message || "Could not load overview.");
    }

    setLoading(false);
  };

  useEffect(() => {
    fetchOverview("", "");
  }, []);

  useEffect(() => {
    if (!startDate || !endDate) return;
    fetchOverview(startDate, endDate);
  }, [startDate, endDate]);

  const applyDateRange = () => {
    if (!tempStartDate || !tempEndDate) return;

    setStartDate(tempStartDate);
    setEndDate(tempEndDate);
    setShowDate(false);
  };

  const summaryCards = useMemo(() => {
    const s = analyticsData?.summary || {};

    return [
      {
        label: "Total Incidents",
        value: formatNumber(s.total_incidents),
        icon: LayoutDashboard,
        iconBg: "bg-blue-500/15",
        iconColor: "text-blue-400",
      },
      {
        label: "Daily Average",
        value: formatNumber(s.daily_average),
        icon: Activity,
        iconBg: "bg-emerald-500/15",
        iconColor: "text-emerald-400",
      },
      {
        label: "Incident Types",
        value: formatNumber(s.incident_types),
        icon: Layers3,
        iconBg: "bg-orange-500/15",
        iconColor: "text-orange-400",
      },
      {
        label: "Locations Affected",
        value: formatNumber(s.locations_affected),
        icon: MapPin,
        iconBg: "bg-red-500/15",
        iconColor: "text-red-400",
      },
    ];
  }, [analyticsData]);

  const hourChart = useMemo(() => {
    const rows = analyticsData?.hour_of_day || [];
    const map = new Map();

    rows.forEach((r) => {
      map.set(Number(r.hour), Number(r.count || 0));
    });

    const values = Array.from({ length: 24 }, (_, hour) => map.get(hour) || 0);
    const max = Math.max(1, ...values) * 1.1;

    const width = 480;
    const height = 72;

    const linePath = toSmoothPath(values, width, height, max);
    const areaPath = toAreaPath(linePath, width, height);

    return {
      values,
      max,
      width,
      height,
      linePath,
      areaPath,
    };
  }, [analyticsData]);

  const mapPoints = useMemo(() => {
    return analyticsData?.density_map || analyticsData?.heatmap || [];
  }, [analyticsData]);

  const maxDensity = useMemo(() => {
    return Math.max(
      1,
      ...mapPoints.map((p) => Number(p.density || p.count || 0))
    );
  }, [mapPoints]);

  const monthlyComparison = useMemo(() => {
    const rows = analyticsData?.monthly_comparison || [];
    const startYear = Number(analyticsData?.comparison_years?.start_year);
    const endYear = Number(analyticsData?.comparison_years?.end_year);

    const startValues = Array(12).fill(0);
    const endValues = Array(12).fill(0);

    rows.forEach((r) => {
      const y = Number(r.year);
      const m = Number(r.month) - 1;

      if (m < 0 || m > 11) return;

      if (y === startYear) {
        startValues[m] = Number(r.count || 0);
      }

      if (y === endYear) {
        endValues[m] = Number(r.count || 0);
      }
    });

    const max = Math.max(1, ...startValues, ...endValues);

    return {
      startYear,
      endYear,
      startValues,
      endValues,
      max,
    };
  }, [analyticsData]);

  const dataQuality = useMemo(() => {
    const dq = analyticsData?.data_quality || {};

    const total = Number(dq.total_rows || 0);
    const high = Number(dq.high_quality_rows || 0);
    const medium = Number(dq.medium_quality_rows || 0);
    const low = Number(dq.low_quality_rows || 0);

    return {
      total,
      high,
      medium,
      low,
      highPct: total ? (high / total) * 100 : 0,
      mediumPct: total ? (medium / total) * 100 : 0,
      lowPct: total ? (low / total) * 100 : 0,
    };
  }, [analyticsData]);

  if (error && !analyticsData) {
    return <div className="min-h-screen bg-[#0b0e14] text-red-300 p-4">{error}</div>;
  }

  if (loading || !analyticsData) {
    return (
      <div className="h-screen bg-[#0b0e14] text-white flex items-center justify-center text-sm tracking-widest">
        LOADING OVERVIEW…
      </div>
    );
  }

  return (
    <div className="min-h-screen lg:h-screen bg-[#0b0e14] text-white font-sans flex flex-col overflow-visible lg:overflow-hidden">
      {error && <div className="bg-red-950/50 text-red-200 px-3 py-2 text-xs">{error}</div>}
      <style>
        {`
          .overview-dark-map .leaflet-container {
            background: #05070c !important;
          }

          .overview-dark-map .leaflet-control-attribution {
            display: none !important;
          }

          .overview-dark-map .leaflet-control-zoom {
            display: none !important;
          }

          .overview-dark-map .leaflet-tile {
            filter: brightness(0.42) contrast(1.45) saturate(0.2) hue-rotate(180deg);
          }

          .overview-dark-map .leaflet-tooltip {
            background: #0b0e14;
            color: white;
            border: 1px solid #2b3444;
            border-radius: 10px;
            font-size: 11px;
            box-shadow: none;
          }
        `}
      </style>

      <div className="flex-1 p-3 flex flex-col gap-2 overflow-visible lg:overflow-hidden min-h-0">
        {/* HEADER */}
        <div className="flex flex-wrap items-center justify-between gap-2 shrink-0 lg:h-[36px]">
          <div>
            <h1 className="text-lg font-bold tracking-wide">
              ANALYTICS OVERVIEW
            </h1>

            <p className="text-slate-500 text-[10px] mt-0.5">
              Compact operational overview of incident timing, density, monthly behavior, and data quality.
            </p>
          </div>

          <div ref={dateRef} className="relative">
            <button
              onClick={() => setShowDate((prev) => !prev)}
              className="flex items-center gap-2 whitespace-nowrap text-[11px] text-slate-300 border border-[#2b3444] bg-[#1a1f29] px-3 py-1.5 rounded-lg hover:bg-[#222836]"
            >
              <Calendar size={13} />
              {startDate} – {endDate}
              <ChevronDown
                size={12}
                className={showDate ? "rotate-180 transition-transform" : "transition-transform"}
              />
            </button>

            {showDate && (
              <div className="absolute right-0 top-full mt-1 bg-[#1a1f29] border border-[#2b3444] rounded-lg shadow-xl z-[9999] p-3 flex flex-col gap-2 min-w-[230px]">
                <label className="text-[10px] text-slate-400">
                  Start date
                  <input
                    type="date"
                    value={tempStartDate}
                    onChange={(e) => setTempStartDate(e.target.value)}
                    className="mt-1 w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[11px] text-slate-300 outline-none [&::-webkit-calendar-picker-indicator]:invert [&::-webkit-calendar-picker-indicator]:opacity-70"
                  />
                </label>

                <label className="text-[10px] text-slate-400">
                  End date
                  <input
                    type="date"
                    value={tempEndDate}
                    onChange={(e) => setTempEndDate(e.target.value)}
                    className="mt-1 w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[11px] text-slate-300 outline-none [&::-webkit-calendar-picker-indicator]:invert [&::-webkit-calendar-picker-indicator]:opacity-70"
                  />
                </label>

                <button
                  onClick={applyDateRange}
                  className="mt-1 text-[10px] text-blue-400 hover:text-blue-300 text-right"
                >
                  Apply →
                </button>
              </div>
            )}
          </div>
        </div>

        {/* SMALL KPIs */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 shrink-0 lg:h-[52px]">
          {summaryCards.map((card) => {
            const Icon = card.icon;

            return (
              <div
                key={card.label}
                className="bg-[#1a1f29] border border-[#2b3444] rounded-xl px-3 py-1.5 flex items-center gap-3 min-w-0"
              >
                <div
                  className={`w-8 h-8 rounded-lg ${card.iconBg} flex items-center justify-center ${card.iconColor} shrink-0`}
                >
                  <Icon size={14} />
                </div>

                <div className="min-w-0">
                  <div className="text-base font-bold leading-tight">
                    {card.value}
                  </div>

                  <div className="text-[8px] text-slate-400 uppercase tracking-wide truncate">
                    {card.label}
                  </div>
                </div>
              </div>
            );
          })}
        </div>

        {/* THINNER PURPLE TEMPORAL CURVE */}
        <div className="bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col shrink-0 h-[104px]">
          <div className="flex items-center justify-between mb-1 shrink-0">
            <h3 className="text-white font-bold text-xs tracking-wide">
              INCIDENTS BY HOUR OF DAY
            </h3>

            <span className="text-[9px] text-slate-500">
              00:00 – 23:00
            </span>
          </div>

          <div className="flex-1 min-h-0">
            <svg
              viewBox={`0 0 ${hourChart.width} ${hourChart.height}`}
              preserveAspectRatio="none"
              className="w-full h-full"
            >
              <defs>
                <linearGradient id="overviewHourFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#a855f7" stopOpacity="0.45" />
                  <stop offset="100%" stopColor="#a855f7" stopOpacity="0" />
                </linearGradient>

                <filter id="hourGlow" x="-20%" y="-20%" width="140%" height="140%">
                  <feGaussianBlur stdDeviation="2" result="blur" />
                  <feMerge>
                    <feMergeNode in="blur" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
              </defs>

              <path
                d={hourChart.areaPath}
                fill="url(#overviewHourFill)"
              />

              <path
                d={hourChart.linePath}
                fill="none"
                stroke="#a855f7"
                strokeWidth="2"
                filter="url(#hourGlow)"
              />

              {hourChart.values.map((value, index) => {
                const x =
                  (index / Math.max(hourChart.values.length - 1, 1)) *
                  hourChart.width;

                const y =
                  hourChart.height -
                  (Number(value || 0) / hourChart.max) *
                  hourChart.height;

                return (
                  <circle
                    key={index}
                    cx={x}
                    cy={y}
                    r="1.6"
                    fill="#c084fc"
                    opacity={value === 0 ? 0.25 : 0.95}
                  />
                );
              })}
            </svg>
          </div>

          <div className="flex justify-between text-[8px] text-slate-500 mt-0.5 shrink-0">
            {["00", "02", "04", "06", "08", "10", "12", "14", "16", "18", "20", "22"].map((h) => (
              <span key={h}>{h}</span>
            ))}
          </div>
        </div>

        {/* WIDER / BIGGER MAP */}
        <div className="bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col flex-[3.4] min-h-[370px] lg:min-h-0">
          <div className="flex items-center justify-between mb-2 shrink-0">
            <div>
              <h3 className="text-white font-bold text-xs tracking-wide">
                INCIDENT DENSITY MAP
              </h3>

              <p className="text-[10px] text-slate-500 mt-0.5">
                Spatial concentration of geo-tagged incidents across Lebanon.
              </p>
            </div>

            <div className="flex items-center gap-3 text-[9px] text-slate-500">
              <span className="flex items-center gap-1">
                <span className="w-2 h-2 rounded-full bg-blue-500" />
                Low
              </span>

              <span className="flex items-center gap-1">
                <span className="w-2 h-2 rounded-full bg-yellow-500" />
                Medium
              </span>

              <span className="flex items-center gap-1">
                <span className="w-2 h-2 rounded-full bg-red-500" />
                High
              </span>
            </div>
          </div>

          <div className="overview-dark-map flex-1 min-h-[320px] lg:min-h-0 rounded-lg overflow-hidden border border-[#1e2633] bg-[#05070c] relative">
            <MapContainer
              center={[33.9, 35.85]}
              zoom={8}
              minZoom={7}
              maxZoom={13}
              maxBounds={LEBANON_BOUNDS}
              maxBoundsViscosity={0.85}
              scrollWheelZoom={true}
              zoomControl={false}
              attributionControl={false}
              className="w-full h-full"
            >
              <TileLayer
                url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              />

              <LebanonMapFit />

              {mapPoints.map((point, index) => {
                const lat = Number(point.lat);
                const lon = Number(point.lon);
                const density = Number(point.density || point.count || 0);

                if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
                  return null;
                }

                const intensity = density / maxDensity;
                const color = densityColor(intensity);

                return (
                  <CircleMarker
                    key={`${lat}-${lon}-${index}`}
                    center={[lat, lon]}
                    radius={Math.max(3, 4 + intensity * 13)}
                    pathOptions={{
                      color,
                      fillColor: color,
                      fillOpacity: Math.min(0.75, 0.25 + intensity * 0.55),
                      opacity: 0.95,
                      weight: 1,
                    }}
                  >
                    <Tooltip direction="top" offset={[0, -4]} opacity={1}>
                      <div>
                        <div className="font-semibold">
                          {formatNumber(density)} incidents
                        </div>

                        <div className="text-slate-400">
                          {lat.toFixed(3)}, {lon.toFixed(3)}
                        </div>
                      </div>
                    </Tooltip>
                  </CircleMarker>
                );
              })}
            </MapContainer>

            {mapPoints.length === 0 && (
              <div className="absolute inset-0 flex items-center justify-center text-slate-500 text-xs bg-[#05070c]/70">
                No geo-tagged incidents for this period.
              </div>
            )}
          </div>
        </div>

        {/* COMPACT BOTTOM ROW */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-2 shrink-0 lg:h-[134px]">
          {/* Monthly Comparison */}
          <div className="lg:col-span-7 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-[134px] lg:min-h-0">
            <div className="flex items-center justify-between mb-1 shrink-0">
              <div>
                <h3 className="text-white font-bold text-xs tracking-wide">
                  MONTHLY COMPARISON
                </h3>

                <p className="text-[9px] text-slate-500">
                  Month-by-month comparison between selected period years.
                </p>
              </div>

              <div className="flex items-center gap-3 text-[9px] text-slate-400">
                <span className="flex items-center gap-1">
                  <span className="w-2 h-2 rounded-sm bg-blue-500" />
                  {monthlyComparison.startYear || "Start"}
                </span>

                <span className="flex items-center gap-1">
                  <span className="w-2 h-2 rounded-sm bg-slate-500" />
                  {monthlyComparison.endYear || "End"}
                </span>
              </div>
            </div>

            <div className="flex-1 flex items-end gap-2 min-h-0">
              {MONTHS.map((month, index) => {
                const startValue = monthlyComparison.startValues[index] || 0;
                const endValue = monthlyComparison.endValues[index] || 0;

                return (
                  <div
                    key={month}
                    className="flex-1 h-full flex flex-col justify-end items-center gap-1 min-w-0"
                  >
                    <div className="w-full flex items-end justify-center gap-[3px] h-full">
                      <div
                        className="w-1/2 bg-blue-500 rounded-t-sm"
                        style={{
                          height: `${Math.max(
                            2,
                            (startValue / monthlyComparison.max) * 100
                          )}%`,
                          opacity: startValue === 0 ? 0.2 : 1,
                        }}
                      />

                      <div
                        className="w-1/2 bg-slate-600 rounded-t-sm"
                        style={{
                          height: `${Math.max(
                            2,
                            (endValue / monthlyComparison.max) * 100
                          )}%`,
                          opacity: endValue === 0 ? 0.2 : 1,
                        }}
                      />
                    </div>

                    <span className="text-[8px] text-slate-500">
                      {month}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Data Quality */}
          <div className="lg:col-span-5 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-[134px] lg:min-h-0">
            <div className="flex items-center justify-between mb-1 shrink-0">
              <div>
                <h3 className="text-white font-bold text-xs tracking-wide">
                  DATA QUALITY
                </h3>

                <p className="text-[9px] text-slate-500">
                  Location and coordinate completeness.
                </p>
              </div>

              <div className="text-[9px] text-slate-500">
                {formatNumber(dataQuality.total)} rows
              </div>
            </div>

            <div className="flex-1 flex items-center gap-4 min-h-0">
              <div
                className="w-18 h-18 rounded-full flex items-center justify-center shrink-0"
                style={{
                  width: "72px",
                  height: "72px",
                  background: `conic-gradient(
                    #22c55e 0% ${dataQuality.highPct}%,
                    #eab308 ${dataQuality.highPct}% ${dataQuality.highPct + dataQuality.mediumPct}%,
                    #ef4444 ${dataQuality.highPct + dataQuality.mediumPct}% 100%
                  )`,
                }}
              >
                <div className="w-11 h-11 rounded-full bg-[#1a1f29] flex flex-col items-center justify-center">
                  <span className="text-white font-bold text-[11px]">
                    {dataQuality.highPct.toFixed(1)}%
                  </span>

                  <span className="text-[6px] text-slate-500">
                    Complete
                  </span>
                </div>
              </div>

              <div className="flex-1 space-y-1.5 text-[9px] min-w-0">
                {[
                  {
                    label: "Complete location + coordinates",
                    count: dataQuality.high,
                    pct: dataQuality.highPct,
                    color: "bg-emerald-500",
                  },
                  {
                    label: "Location without coordinates",
                    count: dataQuality.medium,
                    pct: dataQuality.mediumPct,
                    color: "bg-yellow-500",
                  },
                  {
                    label: "Missing location",
                    count: dataQuality.low,
                    pct: dataQuality.lowPct,
                    color: "bg-red-500",
                  },
                ].map((row) => (
                  <div key={row.label}>
                    <div className="flex justify-between gap-2 text-slate-300">
                      <span className="truncate">{row.label}</span>

                      <span className="text-white font-semibold shrink-0">
                        {formatNumber(row.count)} ({row.pct.toFixed(1)}%)
                      </span>
                    </div>

                    <div className="h-1.5 bg-[#111827] rounded-full mt-0.5 overflow-hidden">
                      <div
                        className={`h-full ${row.color} rounded-full`}
                        style={{
                          width: `${row.pct}%`,
                        }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
