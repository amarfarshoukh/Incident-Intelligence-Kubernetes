import {
  useState,
  useEffect,
  useRef,
} from "react";

import {
  Calendar,
  Filter,
  Info,
} from "lucide-react";

import {
  MapContainer,
  TileLayer,
  CircleMarker,
  Tooltip,
  useMap,
} from "react-leaflet";

import "leaflet/dist/leaflet.css";

const MAP_W = 260;
const MAP_H = 280;

const LEBANON_BOUNDS = [
  [33.08, 35.10],
  [34.70, 36.45],
];

const fmt = (n) =>
  n >= 1_000_000
    ? `${(n / 1_000_000).toFixed(2)}M`
    : n >= 1_000
    ? `${(n / 1_000).toFixed(1)}K`
    : String(n);

function buildConic(items) {
  let acc = 0;

  const stops = items.map((d) => {
    const pct = parseFloat(d.pct);
    const start = acc;

    acc += pct;

    return `${d.color} ${start.toFixed(2)}% ${acc.toFixed(2)}%`;
  });

  return `conic-gradient(${stops.join(",")})`;
}

function Popover({ open, children, className = "" }) {
  if (!open) return null;

  return (
    <div
      className={`absolute right-0 top-full mt-1 bg-[#1a1f29] border border-[#2b3444]
      rounded-lg shadow-xl z-50 ${className}`}
    >
      {children}
    </div>
  );
}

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
        <div
          className="absolute left-4 top-0 bg-[#1a1f29] border border-[#2b3444] rounded-lg
          px-2 py-1.5 text-[9px] text-slate-300 whitespace-nowrap z-50 shadow-xl w-56"
        >
          {text}
        </div>
      )}
    </span>
  );
}

function LebanonMapFit() {
  const map = useMap();

  useEffect(() => {
    map.fitBounds(LEBANON_BOUNDS, {
      padding: [8, 8],
      animate: false,
    });
  }, [map]);

  return null;
}

function projectedPointToLatLon(point) {
  const lat =
    34.75 -
    (Number(point.y || 0) / MAP_H) *
      (34.75 - 33.05);

  const lon =
    35.05 +
    (Number(point.x || 0) / MAP_W) *
      (36.65 - 35.05);

  return {
    lat,
    lon,
  };
}

function normalizePoint(point, index) {
  const directLat =
    point.lat ??
    point.latitude ??
    point.Latitude;

  const directLon =
    point.lon ??
    point.lng ??
    point.longitude ??
    point.Longitude;

  if (
    directLat !== undefined &&
    directLon !== undefined &&
    Number.isFinite(Number(directLat)) &&
    Number.isFinite(Number(directLon))
  ) {
    return {
      id: index,
      lat: Number(directLat),
      lon: Number(directLon),
      color: point.color || "#60a5fa",
      label:
        point.label ||
        point.type ||
        point.name ||
        "Incident",
    };
  }

  const converted = projectedPointToLatLon(point);

  return {
    id: index,
    lat: converted.lat,
    lon: converted.lon,
    color: point.color || "#60a5fa",
    label:
      point.label ||
      point.type ||
      point.name ||
      "Incident",
  };
}

export default function GeospatialPage() {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  const [tempStartDate, setTempStartDate] = useState("");
  const [tempEndDate, setTempEndDate] = useState("");

  const [filterType, setFilterType] = useState("");
  const [filterThreat, setFilterThreat] = useState("");

  const [tempFilterType, setTempFilterType] = useState("");
  const [tempFilterThreat, setTempFilterThreat] = useState("");

  const [borderMode, setBorderMode] = useState("palestine");

  const [initialized, setInitialized] = useState(false);
  const [showDatePicker, setShowDatePicker] = useState(false);
  const [showFilters, setShowFilters] = useState(false);

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  const dateRef = useRef(null);
  const filterRef = useRef(null);

  useEffect(() => {
    const handleClickOutside = (e) => {
      if (
        dateRef.current &&
        !dateRef.current.contains(e.target)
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

    document.addEventListener("mousedown", handleClickOutside);

    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, []);

  useEffect(() => {
    if (initialized) return;

    fetch("http://localhost:5000/api/analytics/geospatial")
      .then((r) => r.json())
      .then((d) => {
        if (d.meta?.latest_incident_date) {
          const latest = new Date(d.meta.latest_incident_date);
          const monthAgo = new Date(latest);

          monthAgo.setDate(latest.getDate() - 30);

          const defaultStart = monthAgo.toISOString().split("T")[0];
          const defaultEnd = latest.toISOString().split("T")[0];

          setStartDate(defaultStart);
          setEndDate(defaultEnd);

          setTempStartDate(defaultStart);
          setTempEndDate(defaultEnd);
        }

        setInitialized(true);
      })
      .catch((err) => {
        console.error(err);
        setLoading(false);
      });
  }, [initialized]);

  useEffect(() => {
    if (!startDate || !endDate) return;

    setLoading(true);

    const p = new URLSearchParams({
      start_date: startDate,
      end_date: endDate,
      border: borderMode,
      ...(filterType ? { type: filterType } : {}),
      ...(filterThreat ? { threat: filterThreat } : {}),
    });

    fetch(`http://localhost:5000/api/analytics/geospatial?${p}`)
      .then((r) => r.json())
      .then((d) => {
        setData(d);
        setLoading(false);
      })
      .catch((err) => {
        console.error(err);
        setLoading(false);
      });
  }, [startDate, endDate, borderMode, filterType, filterThreat]);

  const applyDateRange = () => {
    if (!tempStartDate || !tempEndDate) return;

    setStartDate(tempStartDate);
    setEndDate(tempEndDate);
    setShowDatePicker(false);
  };

  const applyFilters = () => {
    setFilterType(tempFilterType);
    setFilterThreat(tempFilterThreat);
    setShowFilters(false);
  };

  const clearTempFilters = () => {
    setTempFilterType("");
    setTempFilterThreat("");
  };

  if (loading || !data) {
    return (
      <div className="h-screen flex items-center justify-center bg-[#0b0e14] text-white text-sm tracking-widest">
        LOADING GEOSPATIAL…
      </div>
    );
  }

  const {
    meta,
    lebanon_region_paths: regionPaths = [],
    point_map_types: pointMapTypes = [],
    point_dots: pointDots = [],
    clusters = [],
    distance_from_border: distanceBins = [],
  } = data;

  const totalInc = meta?.total_incidents || 0;

  const typeOptions = [
    ...new Set(pointMapTypes.map((t) => t.value)),
  ];

  const threatOptions = [
    "CRITICAL",
    "HIGH",
    "MEDIUM",
    "LOW",
    "VERY_LOW",
  ];

  const mapPoints = pointDots
    .slice(0, 1000)
    .map((point, index) => normalizePoint(point, index))
    .filter(
      (p) =>
        Number.isFinite(p.lat) &&
        Number.isFinite(p.lon) &&
        p.lat >= 33.05 &&
        p.lat <= 34.75 &&
        p.lon >= 35.05 &&
        p.lon <= 36.65
    );

  const conicGrad =
    distanceBins.length
      ? buildConic(distanceBins)
      : "conic-gradient(#1a1f29 0% 100%)";

  return (
    <div className="h-screen bg-[#0b0e14] text-white font-sans flex flex-col overflow-hidden select-none">
      <style>
        {`
          .geo-dark-map .leaflet-container {
            background: #05070c !important;
          }

          .geo-dark-map .leaflet-control-attribution {
            display: none !important;
          }

          .geo-dark-map .leaflet-control-zoom {
            display: none !important;
          }

          .geo-dark-map .leaflet-tile {
            filter: brightness(0.42) contrast(1.45) saturate(0.2) hue-rotate(180deg);
            border: none !important;
            outline: none !important;
            box-shadow: none !important;
          }

          .geo-dark-map .leaflet-tile-container {
            border: none !important;
            outline: none !important;
          }

          .geo-dark-map .leaflet-tooltip {
            background: #0b0e14;
            color: white;
            border: 1px solid #2b3444;
            border-radius: 10px;
            font-size: 11px;
            box-shadow: none;
          }

          .geo-hidden-scroll {
            scrollbar-width: none;
            -ms-overflow-style: none;
          }

          .geo-hidden-scroll::-webkit-scrollbar {
            width: 0px;
            height: 0px;
            display: none;
          }
        `}
      </style>

      <div className="flex-1 p-3 flex flex-col gap-2 overflow-hidden min-h-0">
        {/* HEADER */}
        <div className="flex items-center justify-between shrink-0 h-[44px]">
          <div>
            <h1 className="text-xl font-bold tracking-wide">
              GEOSPATIAL ANALYSIS
            </h1>

            <p className="text-slate-500 text-xs mt-0.5">
              Analyze incident locations, spatial clustering, and distance from border.
            </p>
          </div>

          <div className="flex items-center gap-2">
            {/* DATE */}
            <div ref={dateRef} className="relative">
              <button
                onClick={() => {
                  setTempStartDate(startDate);
                  setTempEndDate(endDate);
                  setShowDatePicker((o) => !o);
                }}
                className="flex items-center gap-2 text-xs text-slate-300 border border-[#2b3444] bg-[#1a1f29] px-3 py-2 rounded-lg hover:bg-[#222836]"
              >
                <Calendar size={14} />
                {startDate} – {endDate}
              </button>

              <Popover
                open={showDatePicker}
                className="p-3 flex flex-col gap-2 min-w-[230px]"
              >
                <label className="text-[10px] text-slate-400">
                  Start date
                  <input
                    type="date"
                    value={tempStartDate}
                    onChange={(e) => setTempStartDate(e.target.value)}
                    className="mt-0.5 w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[11px] text-slate-300 outline-none
                    [&::-webkit-calendar-picker-indicator]:invert [&::-webkit-calendar-picker-indicator]:opacity-70"
                  />
                </label>

                <label className="text-[10px] text-slate-400">
                  End date
                  <input
                    type="date"
                    value={tempEndDate}
                    onChange={(e) => setTempEndDate(e.target.value)}
                    className="mt-0.5 w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[11px] text-slate-300 outline-none
                    [&::-webkit-calendar-picker-indicator]:invert [&::-webkit-calendar-picker-indicator]:opacity-70"
                  />
                </label>

                <button
                  onClick={applyDateRange}
                  className="mt-1 text-[10px] text-blue-400 hover:text-blue-300 text-right"
                >
                  Apply →
                </button>
              </Popover>
            </div>

            {/* FILTERS */}
            <div ref={filterRef} className="relative">
              <button
                onClick={() => {
                  setTempFilterType(filterType);
                  setTempFilterThreat(filterThreat);
                  setShowFilters((o) => !o);
                }}
                className={`flex items-center gap-2 text-xs border px-3 py-2 rounded-lg hover:bg-[#222836]
                ${
                  filterType || filterThreat
                    ? "text-blue-400 border-blue-500/40 bg-blue-500/10"
                    : "text-slate-300 border-[#2b3444] bg-[#1a1f29]"
                }`}
              >
                <Filter size={14} />
                {filterType || filterThreat ? "Filtered" : "Filters"}
              </button>

              <Popover
                open={showFilters}
                className="p-3 min-w-[210px] flex flex-col gap-3"
              >
                <div>
                  <div className="text-[9px] text-slate-500 mb-1">
                    Incident type
                  </div>

                  <select
                    value={tempFilterType}
                    onChange={(e) => setTempFilterType(e.target.value)}
                    className="w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[10px] text-slate-300 outline-none"
                  >
                    <option value="">
                      All types
                    </option>

                    {typeOptions.map((t) => (
                      <option key={t} value={t}>
                        {t
                          .replace(/_/g, " ")
                          .replace(/\b\w/g, (c) => c.toUpperCase())}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <div className="text-[9px] text-slate-500 mb-1">
                    Threat level
                  </div>

                  <select
                    value={tempFilterThreat}
                    onChange={(e) => setTempFilterThreat(e.target.value)}
                    className="w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[10px] text-slate-300 outline-none"
                  >
                    <option value="">
                      All levels
                    </option>

                    {threatOptions.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex gap-2">
                  <button
                    onClick={clearTempFilters}
                    className="flex-1 text-[10px] text-slate-400 border border-[#2b3444] rounded px-2 py-1 hover:bg-[#222836]"
                  >
                    Clear
                  </button>

                  <button
                    onClick={applyFilters}
                    className="flex-1 text-[10px] text-blue-400 border border-blue-500/40 rounded px-2 py-1 hover:bg-blue-500/10"
                  >
                    Apply →
                  </button>
                </div>
              </Popover>
            </div>
          </div>
        </div>

        {/* TOP ROW */}
        <div className="grid grid-cols-12 gap-2 flex-[2.4] min-h-0">
          {/* INCIDENTS BY LOCATION */}
          <div className="col-span-6 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <div className="flex items-center justify-between mb-2 shrink-0">
              <h3 className="text-white font-bold text-xs tracking-wide flex items-center gap-1">
                INCIDENTS BY LOCATION
                <InfoTip text="Each point represents an incident location. Map is fixed to Lebanon to avoid unnecessary zooming." />
              </h3>

              <div className="flex items-center gap-2 text-[8px] text-slate-500">
                {pointMapTypes.slice(0, 4).map((t) => (
                  <span
                    key={t.label}
                    className="flex items-center gap-1"
                  >
                    <span
                      className="w-1.5 h-1.5 rounded-full"
                      style={{
                        background: t.color,
                      }}
                    />
                    {t.label}
                  </span>
                ))}
              </div>
            </div>

            <div className="geo-dark-map flex-1 min-h-0 rounded-lg overflow-hidden border border-[#1e2633] bg-[#05070c] relative">
              <MapContainer
                center={[33.9, 35.75]}
                zoom={8}
                minZoom={8}
                maxZoom={8}
                zoomSnap={1}
                zoomDelta={1}
                maxBounds={LEBANON_BOUNDS}
                maxBoundsViscosity={1}
                scrollWheelZoom={false}
                doubleClickZoom={false}
                dragging={false}
                touchZoom={false}
                boxZoom={false}
                keyboard={false}
                zoomControl={false}
                attributionControl={false}
                className="w-full h-full"
              >
                <TileLayer url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />

                <LebanonMapFit />

                {mapPoints.map((point) => (
                  <CircleMarker
                    key={point.id}
                    center={[point.lat, point.lon]}
                    radius={2.5}
                    pathOptions={{
                      color: point.color,
                      fillColor: point.color,
                      fillOpacity: 0.75,
                      opacity: 0.9,
                      weight: 0.8,
                    }}
                  >
                    <Tooltip direction="top" offset={[0, -4]} opacity={1}>
                      <div>
                        <div className="font-semibold">
                          {point.label}
                        </div>

                        <div className="text-slate-400">
                          {point.lat.toFixed(3)}, {point.lon.toFixed(3)}
                        </div>
                      </div>
                    </Tooltip>
                  </CircleMarker>
                ))}
              </MapContainer>

              {mapPoints.length === 0 && (
                <div className="absolute inset-0 flex items-center justify-center text-slate-500 text-xs bg-[#05070c]/70">
                  No geo-tagged incidents for this period.
                </div>
              )}
            </div>
          </div>

          {/* SPATIAL CLUSTERING */}
          <div className="col-span-6 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0 overflow-hidden">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 flex items-center gap-1 shrink-0">
              SPATIAL CLUSTERING{" "}
              <span className="text-slate-500 font-normal">
                (DBSCAN)
              </span>
              <InfoTip text="Clusters summarize spatially close incidents and help detect operational concentration zones." />
            </h3>

            <div className="flex-1 flex gap-3 min-h-0">
              <div className="flex-1 min-h-0 relative rounded-lg overflow-hidden">
                <svg viewBox={`0 0 ${MAP_W} ${MAP_H}`} className="w-full h-full">
                  <rect width={MAP_W} height={MAP_H} fill="#0d1320" />

                  {regionPaths.map((r) => (
                    <path
                      key={r.name}
                      d={r.path}
                      fill="#1e293b"
                      stroke="#334155"
                      strokeWidth="1"
                    />
                  ))}

                  {clusters.map((c) => (
                    <circle
                      key={c.id}
                      cx={c.x}
                      cy={c.y}
                      r={c.r}
                      fill={c.color}
                      fillOpacity="0.45"
                      stroke={c.color}
                      strokeWidth="1.5"
                    />
                  ))}

                  {clusters.map((c) => (
                    <text
                      key={c.id + "-n"}
                      x={c.x}
                      y={c.y + 3}
                      fontSize="9"
                      fill="#fff"
                      fontWeight="bold"
                      textAnchor="middle"
                    >
                      {c.id}
                    </text>
                  ))}
                </svg>
              </div>

              <div className="w-[220px] shrink-0 flex flex-col overflow-hidden">
                <div className="text-[8px] text-slate-500 grid grid-cols-[1fr_auto] mb-1 shrink-0">
                  <span>Cluster</span>
                  <span>Incidents</span>
                </div>

                <div className="flex-1 overflow-y-auto min-h-0 pr-1 geo-hidden-scroll">
                  {clusters.map((c) => (
                    <div
                      key={c.id}
                      className="text-[9px] border-b border-[#2b3444] pb-1 mb-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex items-center gap-1 min-w-0">
                          <span
                            className="w-3.5 h-3.5 rounded-full flex items-center justify-center text-[7px] text-white font-bold shrink-0"
                            style={{
                              background: c.color,
                            }}
                          >
                            {c.id}
                          </span>

                          <span className="text-white truncate">
                            {c.name}
                          </span>
                        </span>

                        <span className="text-slate-300 shrink-0">
                          {c.count}
                        </span>
                      </div>

                      <div className="text-slate-500 pl-5">
                        {c.density}
                      </div>
                    </div>
                  ))}
                </div>

                <div className="text-[8px] text-slate-500 mt-1 shrink-0">
                  Total incidents:{" "}
                  <span className="text-white font-semibold">
                    {totalInc.toLocaleString()}
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* BOTTOM ROW */}
        <div className="grid grid-cols-12 gap-2 flex-1 min-h-0">
          <div className="col-span-12 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex min-h-0">
            <div className="flex-1 flex flex-col min-h-0">
              <div className="flex items-center justify-between mb-1 shrink-0">
                <h3 className="text-white font-bold text-xs tracking-wide flex items-center gap-1">
                  INCIDENTS BY DISTANCE FROM BORDER
                  <InfoTip text="Distance is calculated between each incident and the selected border." />
                </h3>

                <div className="flex items-center gap-1 text-[9px]">
                  <span className="text-slate-500">
                    Border:
                  </span>

                  {["palestine", "syria"].map((b) => (
                    <button
                      key={b}
                      onClick={() => setBorderMode(b)}
                      className={`px-2 py-0.5 rounded text-[9px] border transition-colors ${
                        borderMode === b
                          ? "bg-blue-500/20 text-blue-400 border-blue-500/40"
                          : "text-slate-400 border-[#2b3444] hover:bg-[#222836]"
                      }`}
                    >
                      {b.charAt(0).toUpperCase() + b.slice(1)}
                    </button>
                  ))}
                </div>
              </div>

              <div className="flex-1 flex items-center gap-4 min-h-0 overflow-hidden">
                <div
                  className="w-20 h-20 rounded-full flex items-center justify-center shrink-0"
                  style={{
                    background: conicGrad,
                  }}
                >
                  <div className="w-11 h-11 rounded-full bg-[#1a1f29] flex flex-col items-center justify-center">
                    <span className="text-white font-bold text-base">
                      {fmt(totalInc)}
                    </span>

                    <span className="text-[8px] text-slate-500">
                      Total
                    </span>
                  </div>
                </div>

                <div className="flex-1 grid grid-cols-[auto_1fr_auto] gap-x-3 gap-y-1.5 text-[10px] items-center">
                  <span className="text-slate-500 text-[8px] col-span-3 mb-1">
                    Distance from{" "}
                    {borderMode === "syria"
                      ? "Lebanon–Syria"
                      : "Lebanon–Palestine"}{" "}
                    Border · Incidents · %
                  </span>

                  {distanceBins.map((d) => (
                    <>
                      <span
                        key={d.label + "-l"}
                        className="flex items-center gap-1.5 text-slate-300 whitespace-nowrap"
                      >
                        <span
                          className="w-2 h-2 rounded-full shrink-0"
                          style={{
                            background: d.color,
                          }}
                        />
                        {d.label}
                      </span>

                      <span
                        key={d.label + "-v"}
                        className="text-white font-semibold"
                      >
                        {d.value}
                      </span>

                      <span
                        key={d.label + "-p"}
                        className="text-slate-400"
                      >
                        {d.pct}
                      </span>
                    </>
                  ))}
                </div>

                <div className="text-[9px] text-slate-400 shrink-0 border-l border-[#2b3444] pl-6 h-full flex flex-col justify-center gap-1">
                  <div>
                    Total{" "}
                    <span className="text-white font-semibold">
                      {totalInc.toLocaleString()}
                    </span>
                  </div>

                  <div>
                    Coverage{" "}
                    <span className="text-white font-semibold">
                      100%
                    </span>
                  </div>

                  <div className="text-slate-500 mt-2">
                    Border:{" "}
                    {borderMode === "syria"
                      ? "Lebanon–Syria"
                      : "Lebanon–Palestine"}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

      </div>
    </div>
  );
}