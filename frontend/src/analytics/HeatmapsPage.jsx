import {
  useState,
  useEffect,
  useCallback,
  useRef,
} from "react";

import {
  Calendar,
  Filter,
  Layers,
  Info,
  Play,
  ChevronRight,
  ArrowUp,
  ArrowDown,
  ArrowRight,
  Loader2,
} from "lucide-react";

import {
  MapContainer,
  TileLayer,
  CircleMarker,
  Tooltip,
  useMap,
} from "react-leaflet";

import "leaflet/dist/leaflet.css";

const API_BASE = "http://localhost:5000/api/analytics";

const MAP_W = 300;
const MAP_H = 280;

const MINI_MAP_W = 180;
const MINI_MAP_H = 280;

const LEBANON_BOUNDS = [
  [33.08, 35.10],
  [34.70, 36.45],
];

const months = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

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

function projectedPointToLatLon(point, isMini = false) {
  const width = isMini ? MINI_MAP_W : MAP_W;
  const height = isMini ? MINI_MAP_H : MAP_H;

  const lat =
    34.75 -
    (Number(point.y || 0) / height) *
      (34.75 - 33.05);

  const lon =
    35.05 +
    (Number(point.x || 0) / width) *
      (36.65 - 35.05);

  return {
    lat,
    lon,
  };
}

function normalizeBlobPoint(point, index, isMini = false) {
  const directLat =
    point.lat ??
    point.latitude ??
    point.Latitude;

  const directLon =
    point.lon ??
    point.lng ??
    point.longitude ??
    point.Longitude;

  let lat;
  let lon;

  if (
    directLat !== undefined &&
    directLon !== undefined &&
    Number.isFinite(Number(directLat)) &&
    Number.isFinite(Number(directLon))
  ) {
    lat = Number(directLat);
    lon = Number(directLon);
  } else {
    const converted = projectedPointToLatLon(point, isMini);

    lat = converted.lat;
    lon = converted.lon;
  }

  return {
    id: `${point.name || point.label || point.type || "point"}-${index}`,
    lat,
    lon,
    radius: Math.max(2.5, Number(point.r || 6) / (isMini ? 3.2 : 2.8)),
    heatRadius: Math.max(5, Number(point.r || 8) / (isMini ? 1.7 : 1.5)),
    color: point.color || "#60a5fa",
    name:
      point.name ||
      point.label ||
      point.type ||
      "Incident location",
    count:
      point.count ??
      point.incidents ??
      point.value ??
      null,
  };
}

function FixedLeafletHeatMap({
  blobs,
  id,
  isMini = false,
  showBlur = true,
}) {
  const points = (blobs || [])
    .map((blob, index) => normalizeBlobPoint(blob, index, isMini))
    .filter(
      (point) =>
        Number.isFinite(point.lat) &&
        Number.isFinite(point.lon) &&
        point.lat >= 33.05 &&
        point.lat <= 34.75 &&
        point.lon >= 35.05 &&
        point.lon <= 36.65
    );

  return (
    <div className="heatmap-leaflet fixed-lebanon-map w-full h-full rounded-lg overflow-hidden relative bg-[#05070c]">
      <MapContainer
        key={id}
        center={[33.9, 35.75]}
        zoom={7}
        minZoom={7}
        maxZoom={7}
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

        {points.map((point) => (
          <CircleMarker
            key={`${id}-blur-${point.id}`}
            center={[point.lat, point.lon]}
            radius={point.heatRadius}
            pathOptions={{
              color: point.color,
              fillColor: point.color,
              fillOpacity: showBlur ? 0.22 : 0.1,
              opacity: showBlur ? 0.28 : 0.12,
              weight: 0,
            }}
            className={showBlur ? "heat-blur-circle" : ""}
          />
        ))}

        {points.map((point) => (
          <CircleMarker
            key={`${id}-point-${point.id}`}
            center={[point.lat, point.lon]}
            radius={point.radius}
            pathOptions={{
              color: point.color,
              fillColor: point.color,
              fillOpacity: 0.78,
              opacity: 0.95,
              weight: 0.8,
            }}
          >
            <Tooltip direction="top" offset={[0, -4]} opacity={1}>
              <div>
                <div className="font-semibold">
                  {point.name}
                </div>

                {point.count !== null && (
                  <div className="text-slate-400">
                    Incidents: {Number(point.count || 0).toLocaleString()}
                  </div>
                )}

                <div className="text-slate-400">
                  {point.lat.toFixed(3)}, {point.lon.toFixed(3)}
                </div>
              </div>
            </Tooltip>
          </CircleMarker>
        ))}
      </MapContainer>

      {points.length === 0 && (
        <div className="absolute inset-0 flex items-center justify-center text-slate-500 text-[10px] bg-[#05070c]/70">
          No geo-tagged incidents.
        </div>
      )}
    </div>
  );
}

function Popover({ open, children }) {
  if (!open) return null;

  return (
    <div className="absolute right-0 top-full mt-1 bg-[#1a1f29] border border-[#2b3444] rounded-lg shadow-xl z-[1000] p-3">
      {children}
    </div>
  );
}

export default function HeatmapsPage() {
  const [densityRange, setDensityRange] = useState("Last 30 Days");
  const [threatFilter, setThreatFilter] = useState("Critical");

  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  const [tempStartDate, setTempStartDate] = useState("");
  const [tempEndDate, setTempEndDate] = useState("");

  const [showDatePicker, setShowDatePicker] = useState(false);

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [playingTimeline, setPlayingTimeline] = useState(false);
  const [timelineIdx, setTimelineIdx] = useState(0);
  const [activeTimelineMonth, setActiveTimelineMonth] = useState(null);

  const [showBlur, setShowBlur] = useState(true);
  const [showHotspotModal, setShowHotspotModal] = useState(false);
  const [displayLanguage, setDisplayLanguage] = useState("en");

  const dateRef = useRef(null);

  useEffect(() => {
    const handleClickOutside = (event) => {
      if (
        dateRef.current &&
        !dateRef.current.contains(event.target)
      ) {
        setShowDatePicker(false);
      }
    };

    document.addEventListener("mousedown", handleClickOutside);

    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, []);

  const fetchData = useCallback(
    async (range, threat, lang, start, end) => {
      setLoading(true);
      setError(null);

      try {
        const params = new URLSearchParams({
          range,
          threat,
          lang,
        });

        if (start && end) {
          params.set("start_date", start);
          params.set("end_date", end);
        }

        const res = await fetch(`${API_BASE}/heatmap?${params}`);

        if (!res.ok) {
          throw new Error(`Server error: ${res.status}`);
        }

        const json = await res.json();

        setData(json);

        if (!startDate && json.meta?.start_date) {
          setStartDate(json.meta.start_date);
          setTempStartDate(json.meta.start_date);
        }

        if (!endDate && json.meta?.end_date) {
          setEndDate(json.meta.end_date);
          setTempEndDate(json.meta.end_date);
        }

        const lastActive =
          json.timeline?.findLastIndex?.((t) => t.count > 0) ?? 0;

        setTimelineIdx(Math.max(0, lastActive));
        setActiveTimelineMonth(null);
      } catch (e) {
        setError(e.message);
      } finally {
        setLoading(false);
      }
    },
    [startDate, endDate]
  );

  useEffect(() => {
    fetchData(
      densityRange,
      threatFilter,
      displayLanguage,
      startDate,
      endDate
    );
  }, [
    densityRange,
    threatFilter,
    displayLanguage,
    startDate,
    endDate,
    fetchData,
  ]);

  useEffect(() => {
    if (!playingTimeline) return;

    const interval = setInterval(() => {
      setTimelineIdx((prev) => {
        const next = (prev + 1) % months.length;

        if (next === 0) {
          setPlayingTimeline(false);
        }

        return next;
      });
    }, 800);

    return () => clearInterval(interval);
  }, [playingTimeline]);

  const applyDateRange = () => {
    if (!tempStartDate || !tempEndDate) return;

    setStartDate(tempStartDate);
    setEndDate(tempEndDate);
    setShowDatePicker(false);
  };

  const densityBlobs = data?.density_blobs ?? [];
  const threatBlobs = data?.threat_blobs ?? [];
  const categoryMaps = data?.category_maps ?? [];
  const timeline = data?.timeline ?? [];
  const topHotspots = data?.top_hotspots ?? [];
  const allHotspots = data?.all_hotspots ?? topHotspots;
  const meta = data?.meta;

  const activeMonth = activeTimelineMonth ?? months[timelineIdx];
  const activeBlobs =
    timeline.find((t) => t.month === activeMonth)?.blobs ?? [];

  const legend = () => (
    <div className="absolute top-2 left-2 text-[8px] text-slate-400 flex flex-col items-center gap-0.5 z-[20] pointer-events-none">
      <span>High</span>

      <div
        className="w-1.5 h-24 rounded-full my-1"
        style={{
          background:
            "linear-gradient(to bottom, #ef4444, #facc15, #22c55e, #2563eb)",
        }}
      />

      <span>Low</span>
    </div>
  );

  const mapControls = (
    <div className="absolute top-1 right-1 z-[20]">
      <button
        onClick={() => setShowBlur((v) => !v)}
        className="w-6 h-6 bg-[#111827] border border-[#2b3444]
        rounded flex items-center justify-center
        text-slate-400 hover:bg-[#1f2937]"
        title={
          showBlur
            ? "Disable Heat Blur"
            : "Enable Heat Blur"
        }
      >
        <Layers size={11} />
      </button>
    </div>
  );

  const trendIcon = (t) => {
    if (t === "up") {
      return <ArrowUp size={12} className="text-red-400" />;
    }

    if (t === "down") {
      return <ArrowDown size={12} className="text-emerald-400" />;
    }

    return <ArrowRight size={12} className="text-yellow-400" />;
  };

  const LoadingOverlay = () => (
    <div className="absolute inset-0 bg-[#0a0f1a]/70 flex items-center justify-center z-20 rounded-xl">
      <Loader2 size={20} className="text-emerald-400 animate-spin" />
    </div>
  );

  const dateLabel =
    startDate && endDate
      ? `${startDate} — ${endDate}`
      : meta
      ? `${meta.start_date} — ${meta.end_date}`
      : "Loading…";

  const scrollbarStyle = `
    .custom-scroll::-webkit-scrollbar {
      width: 3px;
    }

    .custom-scroll::-webkit-scrollbar-track {
      background: #111827;
    }

    .custom-scroll::-webkit-scrollbar-thumb {
      background: #2b3444;
      border-radius: 999px;
    }

    .custom-scroll::-webkit-scrollbar-thumb:hover {
      background: #3b4a62;
    }

    .timeline-scroll::-webkit-scrollbar {
      height: 3px;
    }

    .timeline-scroll::-webkit-scrollbar-track {
      background: #111827;
    }

    .timeline-scroll::-webkit-scrollbar-thumb {
      background: #2b3444;
      border-radius: 999px;
    }

    .timeline-scroll::-webkit-scrollbar-thumb:hover {
      background: #3b4a62;
    }

    .heatmap-leaflet .leaflet-container {
      background: #05070c !important;
    }

    .heatmap-leaflet .leaflet-control-attribution {
      display: none !important;
    }

    .heatmap-leaflet .leaflet-control-zoom {
      display: none !important;
    }

    .heatmap-leaflet .leaflet-tile {
      filter: brightness(0.42) contrast(1.45) saturate(0.2) hue-rotate(180deg);
      border: none !important;
      outline: none !important;
      box-shadow: none !important;
    }

    .heatmap-leaflet .leaflet-tile-container {
      border: none !important;
      outline: none !important;
    }

    .heatmap-leaflet .leaflet-tooltip {
      background: #0b0e14;
      color: white;
      border: 1px solid #2b3444;
      border-radius: 10px;
      font-size: 11px;
      box-shadow: none;
    }

    .heat-blur-circle {
      filter: blur(5px);
    }

    .fixed-lebanon-map {
      isolation: isolate;
    }
  `;

  return (
    <div className="h-screen bg-[#0b0e14] text-white font-sans flex flex-col overflow-hidden">
      <style>{scrollbarStyle}</style>

      <div className="flex-1 p-3 flex flex-col gap-2 overflow-hidden min-h-0">
        {/* HEADER */}
        <div className="flex items-center justify-between shrink-0">
          <div>
            <h1 className="text-xl font-bold tracking-wide">
              HEATMAPS
            </h1>

            <p className="text-slate-500 text-xs mt-0.5">
              Visualize incident density and concentration patterns.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <select
              value={displayLanguage}
              onChange={(e) =>
                setDisplayLanguage(e.target.value)
              }
              className="
                bg-[#1a1f29]
                border border-[#2b3444]
                rounded-lg
                px-3 py-2
                text-xs
                text-white
              "
            >
              <option value="en">English</option>
              <option value="ar">العربية</option>
              <option value="fr">Français</option>
            </select>

            <div ref={dateRef} className="relative">
              <button
                onClick={() => {
                  setTempStartDate(startDate || meta?.start_date || "");
                  setTempEndDate(endDate || meta?.end_date || "");
                  setShowDatePicker((prev) => !prev);
                }}
                className="flex items-center gap-2 text-xs text-slate-300 border border-[#2b3444] bg-[#1a1f29] px-3 py-2 rounded-lg hover:bg-[#222836]"
              >
                <Calendar size={14} />
                <span>{dateLabel}</span>
              </button>

              <Popover open={showDatePicker}>
                <div className="flex flex-col gap-2 min-w-[230px]">
                  <label className="text-[10px] text-slate-400">
                    Start date
                    <input
                      type="date"
                      value={tempStartDate}
                      onChange={(e) => setTempStartDate(e.target.value)}
                      className="mt-1 w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[11px] text-slate-300 outline-none
                      [&::-webkit-calendar-picker-indicator]:invert [&::-webkit-calendar-picker-indicator]:opacity-70"
                    />
                  </label>

                  <label className="text-[10px] text-slate-400">
                    End date
                    <input
                      type="date"
                      value={tempEndDate}
                      onChange={(e) => setTempEndDate(e.target.value)}
                      className="mt-1 w-full bg-[#111827] border border-[#2b3444] rounded px-2 py-1 text-[11px] text-slate-300 outline-none
                      [&::-webkit-calendar-picker-indicator]:invert [&::-webkit-calendar-picker-indicator]:opacity-70"
                    />
                  </label>

                  <button
                    onClick={applyDateRange}
                    className="mt-1 text-[10px] text-blue-400 hover:text-blue-300 text-right"
                  >
                    Apply →
                  </button>
                </div>
              </Popover>
            </div>

            <div className="flex items-center gap-2 text-xs text-slate-300 border border-[#2b3444] bg-[#1a1f29] px-3 py-2 rounded-lg">
              <Filter size={14} />
              <span>
                {meta?.total_rows?.toLocaleString() ?? "—"} incidents
              </span>
            </div>
          </div>
        </div>

        {/* ROW 1: Incident density | Threat density */}
        <div className="grid grid-cols-2 gap-2 flex-[2] min-h-0">
          {/* Incident Density */}
          <div className="bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <div className="flex items-center justify-between mb-2 shrink-0">
              <h3 className="text-white font-bold text-xs tracking-wide flex items-center gap-1">
                INCIDENT DENSITY HEATMAP
                <Info size={10} className="text-slate-500" />
              </h3>

              <div className="flex items-center gap-1">
                {[
                  "Last 24h",
                  "Last 7 Days",
                  "Last 30 Days",
                  "All Time",
                ].map((r) => (
                  <button
                    key={r}
                    onClick={() => setDensityRange(r)}
                    className={`text-[9px] px-2 py-1 rounded-md font-medium transition ${
                      densityRange === r
                        ? "bg-emerald-600 text-white"
                        : "text-slate-400 border border-[#2b3444] hover:bg-[#222836]"
                    }`}
                  >
                    {r}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex-1 relative min-h-0">
              {loading && <LoadingOverlay />}
              {legend()}
              {mapControls}

              <FixedLeafletHeatMap
                blobs={densityBlobs}
                id={`density-${densityRange}-${displayLanguage}-${startDate}-${endDate}`}
                showBlur={showBlur}
              />
            </div>
          </div>

          {/* Threat Density */}
          <div className="bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <div className="flex items-center justify-between mb-2 shrink-0">
              <h3 className="text-white font-bold text-xs tracking-wide flex items-center gap-1">
                THREAT DENSITY HEATMAP
                <Info size={10} className="text-slate-500" />
              </h3>

              <div className="flex items-center gap-1">
                {[
                  "Critical",
                  "High",
                  "Medium",
                  "Low",
                  "All",
                ].map((r) => (
                  <button
                    key={r}
                    onClick={() => setThreatFilter(r)}
                    className={`text-[9px] px-2 py-1 rounded-md font-medium transition ${
                      threatFilter === r
                        ? "bg-red-600 text-white"
                        : "text-slate-400 border border-[#2b3444] hover:bg-[#222836]"
                    }`}
                  >
                    {r}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex-1 relative min-h-0">
              {loading && <LoadingOverlay />}
              {legend()}
              {mapControls}

              <FixedLeafletHeatMap
                blobs={threatBlobs}
                id={`threat-${threatFilter}-${displayLanguage}-${startDate}-${endDate}`}
                showBlur={showBlur}
              />
            </div>
          </div>
        </div>

        {/* ROW 2 */}
        <div className="grid grid-cols-12 gap-2 flex-[1.4] min-h-0">
          {/* Category comparison */}
          <div className="col-span-5 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0 relative">
            {loading && <LoadingOverlay />}

            <div className="flex items-center justify-between mb-1.5 shrink-0">
              <h3 className="text-white font-bold text-xs tracking-wide flex items-center gap-1">
                INCIDENT CATEGORY HEATMAP COMPARISON
                <Info size={10} className="text-slate-500" />
              </h3>

              <ChevronRight size={14} className="text-slate-500" />
            </div>

            <div className="flex-1 grid grid-cols-4 gap-1.5 min-h-0">
              {(categoryMaps.length > 0
                ? categoryMaps
                : Array(4).fill(null)
              ).map((c, idx) => (
                <div
                  key={c?.name ?? idx}
                  className="flex flex-col min-h-0"
                >
                  <span className="text-[9px] text-slate-300 text-center mb-1 truncate">
                    {c?.name ?? "—"}
                  </span>

                  <div className="flex-1 rounded-lg overflow-hidden min-h-0">
                    <FixedLeafletHeatMap
                      blobs={c?.blobs ?? []}
                      id={`cat-${c?.name ?? idx}-${displayLanguage}-${startDate}-${endDate}`}
                      isMini={true}
                      showBlur={showBlur}
                    />
                  </div>
                </div>
              ))}
            </div>

            <div className="flex items-center justify-between text-[8px] text-slate-400 mt-1.5 shrink-0">
              <span>Low Density</span>

              <div
                className="flex-1 h-1.5 mx-2 rounded-full"
                style={{
                  background:
                    "linear-gradient(to right,#2563eb,#22c55e,#facc15,#ef4444)",
                }}
              />

              <span>High Density</span>
            </div>
          </div>

          {/* Hotspot Evolution Timeline */}
          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0 relative">
            {loading && <LoadingOverlay />}

            <h3 className="text-white font-bold text-xs tracking-wide mb-1.5 flex items-center gap-1 shrink-0">
              HOTSPOT EVOLUTION TIMELINE
              <Info size={10} className="text-slate-500" />
            </h3>

            <div className="flex items-center gap-1 mb-1.5 shrink-0 overflow-x-auto timeline-scroll">
              {months.map((m) => {
                const monthData = timeline.find((t) => t.month === m);
                const hasData = monthData?.count > 0;
                const isActive = m === activeMonth;

                return (
                  <button
                    key={m}
                    onClick={() => {
                      setActiveTimelineMonth(m);
                      setTimelineIdx(months.indexOf(m));
                      setPlayingTimeline(false);
                    }}
                    className={`text-[8px] px-1.5 py-0.5 rounded whitespace-nowrap transition ${
                      isActive
                        ? "bg-emerald-600 text-white"
                        : hasData
                        ? "bg-[#111827] text-slate-300 hover:bg-[#1e2535]"
                        : "bg-[#111827] text-slate-600 cursor-default"
                    }`}
                  >
                    {m}
                  </button>
                );
              })}
            </div>

            <div className="flex-1 rounded-md overflow-hidden min-h-0">
              <FixedLeafletHeatMap
                blobs={activeBlobs}
                id={`timeline-${activeMonth}-${displayLanguage}-${startDate}-${endDate}`}
                isMini={true}
                showBlur={showBlur}
              />
            </div>

            <div className="flex items-center gap-2 mt-1.5 shrink-0">
              <button
                onClick={() => {
                  setActiveTimelineMonth(null);
                  setPlayingTimeline((p) => !p);
                }}
                className={`w-6 h-6 rounded-full flex items-center justify-center text-white shrink-0 transition ${
                  playingTimeline ? "bg-red-600" : "bg-emerald-600"
                }`}
              >
                <Play size={10} />
              </button>

              <div
                className="flex-1 h-1 bg-[#111827] rounded-full relative cursor-pointer"
                onClick={(e) => {
                  const rect =
                    e.currentTarget.getBoundingClientRect();

                  const pct =
                    (e.clientX - rect.left) / rect.width;

                  const idx = Math.round(pct * 11);
                  const safeIdx = Math.max(0, Math.min(11, idx));

                  setTimelineIdx(safeIdx);
                  setActiveTimelineMonth(months[safeIdx]);
                  setPlayingTimeline(false);
                }}
              >
                <div
                  className="absolute top-1/2 -translate-y-1/2 h-1 bg-emerald-600 rounded-full"
                  style={{
                    width: `${(timelineIdx / 11) * 100}%`,
                  }}
                />

                <div
                  className="absolute top-1/2 -translate-y-1/2 w-2.5 h-2.5 rounded-full bg-emerald-500 -ml-1"
                  style={{
                    left: `${(timelineIdx / 11) * 100}%`,
                  }}
                />
              </div>
            </div>

            <div className="flex items-center justify-between text-[8px] text-slate-500 mt-1 shrink-0">
              <span>Jan</span>

              <span className="flex items-center gap-1">
                Low
                <span
                  className="w-12 h-1.5 rounded-full inline-block"
                  style={{
                    background:
                      "linear-gradient(to right,#2563eb,#facc15,#ef4444)",
                  }}
                />
                High
              </span>

              <span>Dec</span>
            </div>
          </div>

          {/* Top Hotspots */}
          <div className="col-span-3 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0 relative">
            {loading && <LoadingOverlay />}

            <h3 className="text-white font-bold text-xs tracking-wide mb-1.5 flex items-center gap-1 shrink-0">
              TOP HOTSPOTS
              <Info size={10} className="text-slate-500" />
            </h3>

            <div className="grid grid-cols-[auto_1fr_auto_auto] gap-x-2 text-[8px] text-slate-500 mb-1 shrink-0">
              <span>Rank</span>
              <span>Location</span>
              <span>Incidents</span>
              <span>Trend</span>
            </div>

            <div className="flex-1 overflow-y-auto custom-scroll min-h-0 flex flex-col gap-1.5 pr-1">
              {topHotspots.length > 0 ? (
                topHotspots.map((h) => (
                  <div
                    key={h.rank}
                    className="
                      grid grid-cols-[auto_1fr_auto_auto]
                      gap-x-2
                      items-center
                      text-[11px]
                      hover:bg-[#222836]
                      rounded
                      px-1
                      transition
                    "
                  >
                    <span className="text-slate-500">
                      {h.rank}
                    </span>

                    <span className="text-white truncate">
                      {h.name}
                    </span>

                    <span className="text-slate-300">
                      {h.incidents.toLocaleString()}
                    </span>

                    {trendIcon(h.trend)}
                  </div>
                ))
              ) : (
                Array(8)
                  .fill(null)
                  .map((_, i) => (
                    <div
                      key={i}
                      className="grid grid-cols-[auto_1fr_auto_auto] gap-x-2 items-center text-[9px]"
                    >
                      <span className="text-slate-600">
                        {i + 1}
                      </span>

                      <span className="text-slate-600 truncate">
                        —
                      </span>

                      <span className="text-slate-600">
                        —
                      </span>

                      <ArrowRight
                        size={12}
                        className="text-slate-600"
                      />
                    </div>
                  ))
              )}
            </div>

            <div className="text-center mt-1.5 shrink-0">
              <button
                onClick={() => setShowHotspotModal(true)}
                className="text-blue-400 text-[10px] font-medium hover:text-blue-300 transition"
              >
                View All Hotspots →
              </button>
            </div>
          </div>
        </div>
      </div>

      {showHotspotModal && (
        <div className="fixed inset-0 bg-black/70 z-[9999] flex items-center justify-center">
          <div
            className="
              w-[650px]
              max-h-[75vh]
              bg-[#1a1f29]
              border border-[#2b3444]
              rounded-xl
              p-4
              flex flex-col
              shadow-[0_0_40px_rgba(0,0,0,0.6)]
            "
          >
            <div className="flex justify-between items-center mb-3 shrink-0">
              <h2 className="text-sm font-bold">
                All Hotspots
              </h2>

              <button
                onClick={() => setShowHotspotModal(false)}
                className="text-slate-400 hover:text-white"
              >
                ✕
              </button>
            </div>

            <div className="overflow-y-auto custom-scroll flex-1 pr-1">
              <table className="w-full text-xs">
                <thead className="sticky top-0 bg-[#1a1f29] z-10">
                  <tr className="text-slate-500 border-b border-[#2b3444]">
                    <th className="text-left py-2 font-semibold">
                      Rank
                    </th>

                    <th className="text-left py-2 font-semibold">
                      Location
                    </th>

                    <th className="text-left py-2 font-semibold">
                      Incidents
                    </th>

                    <th className="text-left py-2 font-semibold">
                      Trend
                    </th>
                  </tr>
                </thead>

                <tbody>
                  {allHotspots.map((h, index) => (
                    <tr
                      key={index}
                      className="
                        border-b border-[#222836]
                        hover:bg-[#222836]
                        transition
                      "
                    >
                      <td className="py-2 text-slate-300">
                        {index + 1}
                      </td>

                      <td className="py-2 text-white font-semibold">
                        {h.name}
                      </td>

                      <td className="py-2 text-slate-300">
                        {Number(h.incidents || 0).toLocaleString()}
                      </td>

                      <td className="py-2">
                        <span
                          className={
                            h.trend === "up"
                              ? "text-red-400"
                              : h.trend === "down"
                              ? "text-emerald-400"
                              : "text-yellow-400"
                          }
                        >
                          {h.trend}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {error && (
        <div className="fixed bottom-4 right-4 bg-red-900/90 border border-red-700 text-red-200 text-xs px-3 py-2 rounded-lg z-50">
          Failed to load data: {error}
        </div>
      )}
    </div>
  );
}