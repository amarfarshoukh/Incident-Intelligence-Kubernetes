import apiFetch from "../services/apiFetch";
import { useEffect, useMemo, useState } from "react";
import {
  LayoutDashboard,
  Map as MapIcon,
  Bot,
  Cpu,
  ChevronDown,
  Layers,
  Crosshair,
  Plane,
  Swords,
  Car,
  Flame,
  Megaphone,
  Send,
  RefreshCw,
  AlertTriangle,
  ShieldAlert,
  Activity,
  Database,
  Search,
  X,
  Eye,
  ExternalLink,
  Filter,
  Plus,
  Minus,
  LocateFixed,
  List,
} from "lucide-react";

import {
  MapContainer,
  TileLayer,
  CircleMarker,
  Popup,
  useMap,
} from "react-leaflet";

import "leaflet/dist/leaflet.css";

const API_BASE = "/api";

const LEBANON_CENTER = [33.8547, 35.8623];

const PERIOD_OPTIONS = [
  { key: "hour", label: "Hour" },
  { key: "day", label: "Day" },
  { key: "week", label: "Week" },
];

const BASE_MAPS = {
  dark: {
    label: "Dark",
    url: "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
    attribution: "&copy; OpenStreetMap contributors",
  },
  voyager: {
    label: "Clean",
    url: "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
    attribution: "&copy; OpenStreetMap contributors",
  },
  satellite: {
    label: "Satellite",
    url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    attribution: "Tiles &copy; Esri",
  },
};

const TONE_CLASSES = {
  blue: {
    iconBg: "bg-blue-500/15",
    iconColor: "text-blue-400",
    delta: "text-emerald-400",
  },
  red: {
    iconBg: "bg-red-500/15",
    iconColor: "text-red-400",
    delta: "text-red-400",
  },
  purple: {
    iconBg: "bg-purple-500/15",
    iconColor: "text-purple-400",
    delta: "text-emerald-400",
  },
  orange: {
    iconBg: "bg-orange-500/15",
    iconColor: "text-orange-400",
    delta: "text-slate-500",
  },
  emerald: {
    iconBg: "bg-emerald-500/15",
    iconColor: "text-emerald-400",
    delta: "text-slate-500",
  },
};

const THREAT_UI = {
  critical: {
    border: "border-red-500",
    badge: "bg-red-500/20 text-red-400",
    text: "text-red-400",
    marker: "#ef4444",
  },
  high: {
    border: "border-orange-500",
    badge: "bg-orange-500/20 text-orange-400",
    text: "text-orange-400",
    marker: "#f97316",
  },
  medium: {
    border: "border-yellow-500",
    badge: "bg-yellow-500/20 text-yellow-400",
    text: "text-yellow-400",
    marker: "#eab308",
  },
  low: {
    border: "border-blue-500",
    badge: "bg-blue-500/20 text-blue-400",
    text: "text-blue-400",
    marker: "#3b82f6",
  },
  very_low: {
    border: "border-green-500",
    badge: "bg-green-500/20 text-green-400",
    text: "text-green-400",
    marker: "#22c55e",
  },
  slate: {
    border: "border-slate-500",
    badge: "bg-slate-500/20 text-slate-400",
    text: "text-slate-400",
    marker: "#64748b",
  },
};

function isArabicText(value = "") {
  return /[\u0600-\u06FF]/.test(String(value || ""));
}

function fmt(n) {
  const v = Number(n || 0);
  return Number.isFinite(v) ? v.toLocaleString() : "0";
}

function normalizeLocationName(value = "") {
  return String(value || "")
    .trim()
    .toLowerCase()
    .replaceAll("أ", "ا")
    .replaceAll("إ", "ا")
    .replaceAll("آ", "ا")
    .replaceAll("ة", "ه")
    .replaceAll("ى", "ي")
    .replace(/\s+/g, " ");
}

function isLebanonLocation(value = "") {
  const v = normalizeLocationName(value);

  return [
    "لبنان",
    "lebanon",
    "liban",
    "الجمهوريه اللبنانيه",
    "الجمهورية اللبنانية",
  ].includes(v);
}

function validCoord(lat, lon) {
  const la = Number(lat);
  const lo = Number(lon);

  return (
    Number.isFinite(la) &&
    Number.isFinite(lo) &&
    la >= 33 &&
    la <= 35.4 &&
    lo >= 35 &&
    lo <= 37.2
  );
}

function googleMapsUrl(lat, lon) {
  if (!validCoord(lat, lon)) return "";
  return `https://www.google.com/maps?q=${Number(lat)},${Number(lon)}`;
}

function IncidentIcon({ subcategory, size = 14, className = "" }) {
  const s = String(subcategory || "").toLowerCase();

  if (s.includes("airstrike") || s.includes("military")) {
    return <Plane size={size} className={className} />;
  }

  if (s.includes("clash") || s.includes("firearm")) {
    return <Swords size={size} className={className} />;
  }

  if (s.includes("accident") || s.includes("road") || s.includes("vehicle")) {
    return <Car size={size} className={className} />;
  }

  if (s.includes("fire") || s.includes("explosion")) {
    return <Flame size={size} className={className} />;
  }

  if (s.includes("protest") || s.includes("unrest")) {
    return <Megaphone size={size} className={className} />;
  }

  return <AlertTriangle size={size} className={className} />;
}

function Modal({ title, subtitle, children, onClose, wide = false }) {
  return (
    <div
      className="fixed inset-0 z-[9999] bg-black/70 backdrop-blur-sm flex items-center justify-center p-5"
      onClick={onClose}
    >
      <div
        className={`bg-[#0b0e14] border border-[#2b3444] rounded-2xl shadow-2xl ${
          wide ? "w-[86vw]" : "w-[620px]"
        } max-h-[86vh] overflow-hidden flex flex-col`}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4 px-4 py-3 border-b border-[#2b3444] shrink-0">
          <div>
            <h2 className="text-white text-sm font-bold tracking-wide">
              {title}
            </h2>

            {subtitle && (
              <p className="text-[11px] text-slate-500 mt-0.5">
                {subtitle}
              </p>
            )}
          </div>

          <button
            onClick={onClose}
            className="w-8 h-8 rounded-lg border border-[#2b3444] bg-[#111827] text-slate-400 hover:text-white flex items-center justify-center"
          >
            <X size={15} />
          </button>
        </div>

        <div className="p-4 overflow-y-auto">{children}</div>
      </div>
    </div>
  );
}

function MiniActionButton({ icon: Icon, title, onClick, active = false }) {
  return (
    <button
      title={title}
      onClick={onClick}
      className={`w-7 h-7 border rounded-lg flex items-center justify-center transition ${
        active
          ? "bg-blue-600 border-blue-500 text-white"
          : "bg-[#11151f]/95 border-[#2b3444] text-slate-300 hover:bg-[#222836] hover:text-white"
      }`}
    >
      <Icon size={13} />
    </button>
  );
}

function FitMap({ markers }) {
  const map = useMap();

  useEffect(() => {
    const valid = markers.filter((m) =>
      validCoord(m.latitude, m.longitude)
    );

    const timer = setTimeout(() => {
      map.invalidateSize();

      if (valid.length === 0) {
        map.setView(LEBANON_CENTER, 8, { animate: false });
        return;
      }

      if (valid.length === 1) {
        map.setView([valid[0].latitude, valid[0].longitude], 11, { animate: false });
        return;
      }

      map.fitBounds(
        valid.map((m) => [m.latitude, m.longitude]),
        {
          padding: [35, 35],
          maxZoom: 12,
          animate: false,
        }
      );
    }, 150);
    return () => clearTimeout(timer);
  }, [map, markers]);

  return null;
}

function MapControls({
  markers,
  baseMap,
  setBaseMap,
  onlyHighCritical,
  setOnlyHighCritical,
}) {
  const map = useMap();
  const [showLayers, setShowLayers] = useState(false);

  const fitMarkers = () => {
    const valid = markers.filter((m) =>
      validCoord(m.latitude, m.longitude)
    );

    if (valid.length === 0) {
      map.setView(LEBANON_CENTER, 8, { animate: false });
      return;
    }

    if (valid.length === 1) {
      map.setView([valid[0].latitude, valid[0].longitude], 11, { animate: false });
      return;
    }

    map.fitBounds(
      valid.map((m) => [m.latitude, m.longitude]),
      {
        padding: [35, 35],
        maxZoom: 12,
        animate: false,
      }
    );
  };

  return (
    <>
      <div className="absolute top-3 left-3 z-[700] flex flex-col gap-1.5">
        <MiniActionButton
          icon={Plus}
          title="Zoom in"
          onClick={() => map.zoomIn()}
        />

        <MiniActionButton
          icon={Minus}
          title="Zoom out"
          onClick={() => map.zoomOut()}
        />

        <MiniActionButton
          icon={Layers}
          title="Change map layer"
          onClick={() => setShowLayers((p) => !p)}
          active={showLayers}
        />

        <MiniActionButton
          icon={LocateFixed}
          title="Fit incidents on map"
          onClick={fitMarkers}
        />

        <MiniActionButton
          icon={Filter}
          title="Show only high and critical threats"
          onClick={() => setOnlyHighCritical((p) => !p)}
          active={onlyHighCritical}
        />
      </div>

      {showLayers && (
        <div className="absolute top-3 left-12 z-[710] bg-[#11151f]/95 border border-[#2b3444] rounded-xl p-2 w-36 shadow-xl">
          <div className="text-[9px] text-slate-500 uppercase tracking-wider mb-1">
            Map Style
          </div>

          {Object.entries(BASE_MAPS).map(([key, cfg]) => (
            <button
              key={key}
              onClick={() => setBaseMap(key)}
              className={`w-full text-left px-2 py-1.5 rounded-lg text-[11px] ${
                baseMap === key
                  ? "bg-blue-600 text-white"
                  : "text-slate-300 hover:bg-[#1a1f29]"
              }`}
            >
              {cfg.label}
            </button>
          ))}
        </div>
      )}
    </>
  );
}

function LiveMap({
  markers,
  baseMap,
  setBaseMap,
  onlyHighCritical,
  setOnlyHighCritical,
}) {
  const selectedMap = BASE_MAPS[baseMap] || BASE_MAPS.dark;

  const validMarkers = markers
    .filter((m) => validCoord(m.latitude, m.longitude))
    .filter((m) => !isLebanonLocation(m.location))
    .filter((m) => {
      if (!onlyHighCritical) return true;
      return ["critical", "high"].includes(m.threat);
    });

  return (
    <div className="rounded-l bg-[#0a0f1a] relative overflow-hidden flex-1 min-h-0">
      <MapContainer
        center={LEBANON_CENTER}
        zoom={8}
        zoomAnimation={false}
        scrollWheelZoom
        zoomControl={false}
        className={`w-full h-full z-0 ${baseMap === "dark" ? "dashboard-dark-map" : ""}`}
      >
        <TileLayer
          attribution={selectedMap.attribution}
          url={selectedMap.url}
        />

        <FitMap markers={validMarkers} />

        <MapControls
          markers={validMarkers}
          baseMap={baseMap}
          setBaseMap={setBaseMap}
          onlyHighCritical={onlyHighCritical}
          setOnlyHighCritical={setOnlyHighCritical}
        />

        {validMarkers.map((m) => {
          const ui = THREAT_UI[m.threat] || THREAT_UI.slate;

          const radius =
            m.threat === "critical"
              ? 9
              : m.threat === "high"
              ? 8
              : m.threat === "medium"
              ? 7
              : 6;

          return (
            <CircleMarker
              key={`${m.id}-${m.latitude}-${m.longitude}`}
              center={[m.latitude, m.longitude]}
              radius={radius}
              pathOptions={{
                color: ui.marker,
                fillColor: ui.marker,
                fillOpacity: 0.85,
                opacity: 0.98,
                weight: 2,
              }}
            >
              <Popup>
                <div className="text-xs">
                  <div className="font-bold mb-1">{m.type}</div>
                  <div>{m.location}</div>
                  <div>Threat: {m.threat_label}</div>
                  <div>{m.date}</div>

                  {m.source && <div>Source: {m.source}</div>}

                  {validCoord(m.latitude, m.longitude) && (
                    <a
                      href={googleMapsUrl(m.latitude, m.longitude)}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-block mt-2 text-blue-600 underline"
                    >
                      Open in Google Maps
                    </a>
                  )}
                </div>
              </Popup>
            </CircleMarker>
          );
        })}
      </MapContainer>

      <div className="absolute top-3 right-3 z-[700] bg-[#11151f]/95 border border-[#2b3444] rounded-lg px-2.5 py-2 text-[10px] min-w-[150px]">
        <div className="text-slate-300 font-semibold mb-1">
          Map Mode: {selectedMap.label}
        </div>

        {onlyHighCritical && (
          <div className="text-orange-300 text-[9px]">
            Filter: High / Critical only
          </div>
        )}

        <div className="text-slate-500 text-[9px]">
          Visible markers: {validMarkers.length}
        </div>
      </div>

      <div className="absolute bottom-3 right-3 z-[700] bg-[#11151f]/95 border border-[#2b3444] rounded-lg px-2.5 py-2 text-[10px] w-[130px]">
        <div className="text-slate-300 font-semibold mb-1.5">
          Threat Level
        </div>

        <div className="space-y-1 text-slate-300">
          <div className="flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-red-500" /> Critical
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-orange-500" /> High
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-yellow-500" /> Medium
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-blue-500" /> Low
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-green-500" /> Very Low
          </div>
        </div>
      </div>

      {validMarkers.length === 0 && (
        <div className="absolute inset-0 z-[600] flex items-center justify-center pointer-events-none">
          <div className="bg-[#11151f]/95 border border-[#2b3444] rounded-xl px-4 py-3 text-xs text-slate-400">
            No valid coordinates for this map filter.
          </div>
        </div>
      )}
    </div>
  );
}

function Donut({ data, totalLabel = "Total" }) {
  const gradient = useMemo(() => {
    let acc = 0;

    if (!data.length) {
      return "#334155";
    }

    const total = data.reduce((s, x) => s + Number(x.pct || 0), 0) || 100;

    const stops = data.map((item) => {
      const pct = Number(item.pct || 0);
      const start = acc;
      acc += (pct / total) * 100;
      return `${item.color || "#64748b"} ${start}% ${acc}%`;
    });

    return `conic-gradient(${stops.join(",")})`;
  }, [data]);

  const total = data.reduce((s, x) => s + Number(x.count || 0), 0);

  return (
    <div
      className="w-16 h-16 rounded-full flex items-center justify-center shrink-0"
      style={{ background: gradient }}
    >
      <div className="w-9 h-9 rounded-full bg-[#1a1f29] flex flex-col items-center justify-center">
        <span className="text-white font-bold text-[10px]">
          {fmt(total)}
        </span>
        <span className="text-[7px] text-slate-500">
          {totalLabel}
        </span>
      </div>
    </div>
  );
}

function ThreatDonut({ data }) {
  const colorMap = {
    critical: "#ef4444",
    high: "#f97316",
    medium: "#eab308",
    low: "#3b82f6",
    very_low: "#22c55e",
  };

  const converted = data.map((x) => ({
    ...x,
    color: colorMap[x.threat_level] || "#64748b",
  }));

  return <Donut data={converted} totalLabel="Period" />;
}

function ThreatDistributionBox({ threatDistribution }) {
  return (
    <div className="bg-[#1a1f29] border border-[#2b3444] rounded-l p-3 h-full">
      <h3 className="text-white font-bold text-xs tracking-wide mb-2">
        THREAT LEVEL DISTRIBUTION
      </h3>

      <div className="flex flex-row items-center gap-3">
        <ThreatDonut data={threatDistribution} />

        <div className="space-y-0.5 text-[9px] flex-1 min-w-0">
          {threatDistribution.map((t) => {
            const ui = THREAT_UI[t.threat_level] || THREAT_UI.slate;

            return (
              <div
                key={t.threat_level}
                className="w-full flex items-center justify-between gap-1 rounded px-1 py-0.5"
              >
                <span className={`flex items-center gap-1.5 truncate ${ui.text}`}>
                  <span
                    className="w-1.5 h-1.5 rounded-full shrink-0"
                    style={{ backgroundColor: ui.marker }}
                  />
                  {t.label}
                </span>

                <span className="text-slate-500 whitespace-nowrap">
                  {fmt(t.count)} ({t.pct}%)
                </span>
              </div>
            );
          })}

          {threatDistribution.length === 0 && (
            <div className="text-slate-500">No threat data.</div>
          )}
        </div>
      </div>
    </div>
  );
}

function AssistantMessage({ role, text, time }) {
  const isUser = role === "user";

  if (isUser) {
    return (
      <div className="flex justify-end">
        <div className="bg-blue-600 text-white rounded-l rounded-tr-sm px-3 py-2 text-[11px] max-w-[90%] whitespace-pre-line">
          {text}
          <div className="text-blue-200 text-[9px] mt-1">
            {time}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex gap-1">
      <div className="w-7 h-7 rounded-full border border-blue-400 flex items-center justify-center text-blue-400 shrink-0">
        <Bot size={13} />
      </div>

      <div className="bg-[#111827] border border-[#2b3444] rounded-l rounded-tl-sm p-2.5 text-[11px] text-slate-300 flex-1 whitespace-pre-line leading-5">
        {text}
        <div className="text-slate-500 text-[9px] mt-1.5">
          {time}
        </div>
      </div>
    </div>
  );
}

function IncidentTable({ incidents }) {
  return (
    <div className="space-y-2">
      {incidents.map((item) => {
        const ui = THREAT_UI[item.threat_key] || THREAT_UI.slate;

        return (
          <div
            key={`${item.id}-${item.date}`}
            className="bg-[#111827] border border-[#2b3444] rounded-xl p-3"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <IncidentIcon
                    subcategory={item.subcategory}
                    size={15}
                    className="text-slate-400 shrink-0"
                  />

                  <div className="text-white text-sm font-semibold truncate">
                    {item.type}
                  </div>
                </div>

                <div className="text-[11px] text-slate-500 mt-1">
                  📍 {item.location} • {item.date}
                </div>

                {item.source && (
                  <div className="text-[11px] text-slate-500 mt-0.5">
                    Source: {item.source}
                  </div>
                )}
              </div>

              <span
                className={`px-2 py-1 rounded text-[10px] font-bold shrink-0 ${ui.badge}`}
              >
                {item.threat}
              </span>
            </div>

            {item.text_preview && (
              <p className="text-xs text-slate-400 leading-5 mt-2">
                {item.text_preview}
              </p>
            )}

            {validCoord(item.latitude, item.longitude) && (
              <a
                href={googleMapsUrl(item.latitude, item.longitude)}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-blue-400 text-[11px] mt-2 hover:text-blue-300"
              >
                Open in Google Maps <ExternalLink size={11} />
              </a>
            )}
          </div>
        );
      })}
    </div>
  );
}

export default function Dashboard() {
  const [timeRange, setTimeRange] = useState("day");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");

  const [baseMap, setBaseMap] = useState("dark");
  const [onlyHighCritical, setOnlyHighCritical] = useState(false);

  const [showAllIncidents, setShowAllIncidents] = useState(false);
  const [showAllLocations, setShowAllLocations] = useState(false);
  const [showLayerInfo, setShowLayerInfo] = useState(false);

  const [assistantInput, setAssistantInput] = useState("");
  const [assistantLoading, setAssistantLoading] = useState(false);
  const [assistantMessages, setAssistantMessages] = useState([
    {
      role: "assistant",
      text:
        "This database summary uses SQL counts of synthetic incidents. Ask for a daily, weekly, or hourly summary.",
      time: "Ready",
    },
  ]);

  const periodLabel =
    PERIOD_OPTIONS.find((p) => p.key === timeRange)?.label || "Day";

  const fetchDashboard = async (period = timeRange) => {
    setLoading(true);
    setLoadError("");

    try {
      const res = await apiFetch(`${API_BASE}/dashboard?period=${period}`);
      const json = await res.json();

      if (!res.ok || !json.success) {
        throw new Error(json.error || "Dashboard load failed.");
      }

      setData(json);
    } catch (err) {
      setLoadError(err.message || "Could not load dashboard data.");
    }

    setLoading(false);
  };

  useEffect(() => {
    fetchDashboard(timeRange);
  }, [timeRange]);

  const kpis = data?.kpis || [];

  const incidents = (data?.live_feed || []).filter(
    (item) => !isLebanonLocation(item.location)
  );

  const incidentCategories = data?.incident_categories || [];
  const threatDistribution = data?.threat_distribution || [];

  const topLocations = (data?.top_locations || []).filter(
    (loc) => !isLebanonLocation(loc.name)
  );

  const visibleTopLocations = topLocations.slice(0, 4);

  const incidentsOverTime = data?.incidents_over_time || [];

  const mapMarkers = (data?.map_markers || []).filter(
    (m) => !isLebanonLocation(m.location)
  );

  const status = data?.status || {};

  const maxBarTotal = Math.max(
    1,
    ...incidentsOverTime.map((d) => Number(d.total || 0))
  );

  const sendAssistant = async () => {
    const q = assistantInput.trim();

    if (!q || assistantLoading) return;

    const now = new Date().toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });

    setAssistantMessages((prev) => [
      ...prev,
      {
        role: "user",
        text: q,
        time: now,
      },
    ]);

    setAssistantInput("");
    setAssistantLoading(true);

    try {
      const res = await apiFetch(`${API_BASE}/dashboard/assistant`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          question: q,
          period: timeRange,
        }),
      });

      const json = await res.json();

      if (!res.ok || !json.success) {
        throw new Error(json.error || "Assistant failed.");
      }

      setAssistantMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: json.answer || "No answer generated.",
          time: "Now",
        },
      ]);
    } catch (err) {
      setAssistantMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text:
            err.message ||
            "The dashboard mini-assistant could not answer right now.",
          time: "Now",
        },
      ]);
    }

    setAssistantLoading(false);
  };

  return (
    <div className="min-h-screen lg:h-screen bg-[#0b0e14] text-white font-sans flex flex-col overflow-visible lg:overflow-hidden">
      {loadError && (
        <div className="bg-red-500/10 border-b border-red-500/30 text-red-300 px-4 py-2 text-xs shrink-0">
          {loadError}
        </div>
      )}

      <div className="flex-1 p-0 flex flex-col lg:grid lg:grid-cols-12 gap-px overflow-visible lg:overflow-hidden">
{/* LEFT COLUMN */}
<div className="lg:col-span-3 flex flex-col gap-1 min-h-0">
  {/* LIVE FEED */}
  <div className="bg-[#1a1f29] border border-[#2b3444] rounded-l overflow-hidden flex flex-col flex-1 min-h-0 max-h-[350px] lg:max-h-none">
    <div className="flex items-center justify-between px-3 py-2 border-b border-[#2b3444] shrink-0">
      <h3 className="text-white font-bold text-xs tracking-wide">
        DEMO INCIDENT FEED
      </h3>

      <span className="text-red-400 text-[11px] flex items-center gap-1">
        <span className="w-1.5 h-1.5 rounded-full bg-red-400 inline-block animate-pulse" />
        Synthetic
      </span>
    </div>

    <div className="divide-y divide-[#2b3444] overflow-y-auto flex-1">
      {loading && (
        <div className="p-4 text-xs text-slate-500">
          Loading demo incidents...
        </div>
      )}

      {!loading && incidents.length === 0 && (
        <div className="p-4 text-xs text-slate-500">
          No incidents found for this period.
        </div>
      )}

      {incidents.map((item) => {
        const ui = THREAT_UI[item.threat_key] || THREAT_UI.slate;

        return (
          <div
            key={`${item.id}-${item.date}`}
            className={`px-3 py-2 border-l-4 ${ui.border}`}
            title={item.text_preview}
          >
            <div className="text-slate-500 text-[10px]">
              {item.time || item.date}
            </div>

            <div className="flex items-start gap-1 mt-1">
              <IncidentIcon
                subcategory={item.subcategory}
                size={14}
                className="text-slate-400 mt-0.5 shrink-0"
              />

              <div className="flex-1 min-w-0">
                <div className="flex items-center justify-between gap-1">
                  <div className="text-white font-semibold text-xs truncate">
                    {item.type}
                  </div>

                  <span
                    className={`px-1.5 py-0.5 rounded text-[8px] font-bold whitespace-nowrap shrink-0 ${ui.badge}`}
                  >
                    {item.threat}
                  </span>
                </div>

                <div className="text-slate-500 text-[10px] mt-1 truncate">
                  <span dir={isArabicText(item.location) ? "rtl" : "ltr"}>
                    📍 {item.location}
                  </span>
                </div>

                {item.source && (
                  <div className="text-slate-600 text-[9px] mt-0.5 truncate">
                    {item.source}
                  </div>
                )}
              </div>
            </div>
          </div>
        );
      })}
    </div>

    <div className="px-3 py-2 border-t border-[#2b3444] text-center shrink-0">
      <button
        onClick={() => setShowAllIncidents(true)}
        className="inline-flex items-center justify-center gap-1 text-blue-400 text-[11px] font-medium hover:text-blue-300"
      >
        <List size={12} />
        View all incidents →
      </button>
    </div>
  </div>

  {/* INCIDENT CATEGORIES */}
  <div className="bg-[#1a1f29] border border-[#2b3444] rounded-l p-3 h-[207px] shrink-0">
    <h3 className="text-white font-bold text-xs tracking-wide mb-2">
      INCIDENT CATEGORIES
    </h3>

    <div className="flex flex-row items-center gap-3 h-[157px]">
      <Donut data={incidentCategories} totalLabel={periodLabel} />

      <div className="space-y-0.5 text-[9px] flex-1 min-w-0">
        {incidentCategories.map((cat) => (
          <div
            key={cat.label}
            className="w-full flex items-center justify-between gap-1 rounded px-1 py-0.5"
          >
            <span className="flex items-center gap-1.5 text-slate-300 truncate">
              <span
                className="w-1.5 h-1.5 rounded-full shrink-0"
                style={{ backgroundColor: cat.color }}
              />
              {cat.label}
            </span>

            <span className="text-slate-500 whitespace-nowrap">
              {fmt(cat.count)} ({cat.pct}%)
            </span>
          </div>
        ))}

        {incidentCategories.length === 0 && (
          <div className="text-slate-500">No category data.</div>
        )}
      </div>
    </div>
  </div>
</div>

        {/* CENTER COLUMN */}
        <div className="lg:col-span-6 flex flex-col gap-1 min-h-0">
          {/* KPI CARDS */}
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-1 shrink-0">
            {kpis.map((kpi) => {
              const tone = TONE_CLASSES[kpi.tone] || TONE_CLASSES.blue;

              const Icon =
                kpi.id === "total_incidents"
                  ? LayoutDashboard
                  : kpi.id === "critical_threats"
                  ? Crosshair
                  : kpi.id === "active_locations"
                  ? MapIcon
                  : kpi.id === "categories"
                  ? Layers
                  : Cpu;

              return (
                <div
                  key={kpi.id}
                  className="bg-[#1a1f29] border border-[#2b3444] rounded-l px-2 py-2 flex items-center gap-1 text-left"
                >
                  <div
                    className={`w-9 h-9 rounded-lg ${tone.iconBg} flex items-center justify-center ${tone.iconColor} shrink-0`}
                  >
                    <Icon size={16} />
                  </div>

                  <div className="min-w-0">
                    <div className="text-[7px] text-slate-400 font-semibold leading-tight truncate">
                      {kpi.label}
                    </div>

                    <div className="text-base font-bold leading-tight">
                      {fmt(kpi.value)}
                    </div>

                    <div
                      className={`text-[7px] ${tone.delta} leading-tight truncate`}
                    >
                      {kpi.delta}
                    </div>
                  </div>
                </div>
              );
            })}

            {kpis.length === 0 &&
              Array.from({ length: 5 }).map((_, i) => (
                <div
                  key={i}
                  className="bg-[#1a1f29] border border-[#2b3444] rounded-l px-2 py-3 text-[10px] text-slate-500"
                >
                  Loading KPI...
                </div>
              ))}
          </div>

          {/* MAP */}
          <div className="bg-[#1a1f29] border border-[#2b3444] rounded-l p-2 flex-[1.35] min-h-[320px] lg:min-h-0 flex flex-col">
            <div className="flex items-center justify-between mb-2 shrink-0">
              <div>
                <h3 className="text-white font-bold text-sm">
                  DEMO INCIDENT MAP
                </h3>

                {data?.period && (
                  <div className="text-[10px] text-slate-500">
                    {data.period.start} → {data.period.end}
                  </div>
                )}
              </div>

              <div className="flex items-center gap-1">
                <button
                  onClick={() => fetchDashboard(timeRange)}
                  className="text-xs text-slate-400 border border-[#2b3444] px-3 py-1 rounded-lg flex items-center gap-1.5 hover:bg-[#111827]"
                >
                  <RefreshCw size={12} />
                  Refresh
                </button>

                <button
                  onClick={() => setShowLayerInfo(true)}
                  className="text-xs text-slate-400 border border-[#2b3444] px-3 py-1 rounded-lg flex items-center gap-1.5 hover:bg-[#111827]"
                >
                  <Layers size={12} />
                  Layers
                  <ChevronDown size={12} />
                </button>
              </div>
            </div>

            <LiveMap
              markers={mapMarkers}
              baseMap={baseMap}
              setBaseMap={setBaseMap}
              onlyHighCritical={onlyHighCritical}
              setOnlyHighCritical={setOnlyHighCritical}
            />
          </div>

          {/* BOTTOM ROW */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-px shrink-0">
            {/* INCIDENTS OVER TIME */}
            <div className="bg-[#1a1f29] border border-[#2b3444] rounded-l p-2">
              <div className="flex items-center justify-between mb-2">
                <h3 className="text-white font-bold text-xs tracking-wide">
                  INCIDENTS OVER TIME
                </h3>

                <div className="flex items-center gap-1 bg-[#111827] rounded-lg p-0.5">
                  {PERIOD_OPTIONS.map((r) => (
                    <button
                      key={r.key}
                      onClick={() => setTimeRange(r.key)}
                      className={`text-[9px] px-2 py-0.5 rounded-md font-medium transition ${
                        timeRange === r.key
                          ? "bg-blue-600 text-white"
                          : "text-slate-400 hover:text-white"
                      }`}
                    >
                      {r.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="h-[76px] flex items-end justify-between gap-1">
                {incidentsOverTime.map((d, i) => (
                  <div
                    key={`${d.label}-${i}`}
                    className="flex-1 flex flex-col items-center justify-end h-full gap-[1px]"
                    title={`${d.label}: ${d.total} incidents`}
                  >
                    <div
                      className="w-full bg-red-500 rounded-t-[2px]"
                      style={{
                        height: `${(d.critical / maxBarTotal) * 64}px`,
                      }}
                    />

                    <div
                      className="w-full bg-orange-500"
                      style={{
                        height: `${(d.high / maxBarTotal) * 64}px`,
                      }}
                    />

                    <div
                      className="w-full bg-yellow-500"
                      style={{
                        height: `${(d.medium / maxBarTotal) * 64}px`,
                      }}
                    />

                    <div
                      className="w-full bg-blue-500"
                      style={{
                        height: `${(d.low / maxBarTotal) * 64}px`,
                      }}
                    />

                    <div
                      className="w-full bg-green-500 rounded-b-[1px]"
                      style={{
                        height: `${(d.very_low / maxBarTotal) * 64}px`,
                      }}
                    />
                  </div>
                ))}

                {incidentsOverTime.length === 0 && (
                  <div className="w-full h-full flex items-center justify-center text-[10px] text-slate-500">
                    No time-series data.
                  </div>
                )}
              </div>

              <div className="flex justify-between mt-1 text-[8px] text-slate-500">
                {incidentsOverTime.map((d, i) => (
                  <span
                    key={`${d.label}-${i}`}
                    className="flex-1 text-center truncate"
                  >
                    {d.label}
                  </span>
                ))}
              </div>
            </div>

            {/* TOP LOCATIONS */}
            <div className="bg-[#1a1f29] border border-[#2b3444] rounded-l p-3">
              <h3 className="text-white font-bold text-xs tracking-wide mb-2">
                TOP LOCATIONS BY INCIDENTS
              </h3>

              <div className="space-y-1.5">
                {visibleTopLocations.map((loc, i) => {
                  const max = visibleTopLocations[0]?.count || 1;
                  const width = Math.max(4, (loc.count / max) * 100);

                  const colors = [
                    "bg-red-500",
                    "bg-orange-500",
                    "bg-yellow-500",
                    "bg-blue-500",
                  ];

                  return (
                    <div
                      key={`${loc.name}-${i}`}
                      className="w-full text-left rounded px-1 py-0.5"
                    >
                      <div className="flex items-center justify-between text-[10px] mb-0.5">
                        <span
                          dir={isArabicText(loc.name) ? "rtl" : "ltr"}
                          className={`text-slate-300 truncate ${
                            isArabicText(loc.name)
                              ? "text-right"
                              : "text-left"
                          }`}
                        >
                          {loc.name}
                        </span>

                        <span className="text-white font-semibold">
                          {fmt(loc.count)}
                        </span>
                      </div>

                      <div className="h-1.5 bg-[#111827] rounded-full overflow-hidden">
                        <div
                          className={`h-full ${colors[i % colors.length]} rounded-full`}
                          style={{
                            width: `${width}%`,
                          }}
                        />
                      </div>
                    </div>
                  );
                })}

                {visibleTopLocations.length === 0 && (
                  <div className="text-[10px] text-slate-500">
                    No location data for this period.
                  </div>
                )}
              </div>

              <div className="text-center mt-2">
                <button
                  onClick={() => setShowAllLocations(true)}
                  className="inline-flex items-center gap-1 text-blue-400 text-[10px] font-medium hover:text-blue-300"
                >
                  <Eye size={11} />
                  View full list →
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* RIGHT COLUMN */}
        <div className="lg:col-span-3 flex flex-col gap-1 min-h-0">
          {/* SQL-generated summary */}
          <div className="bg-[#1a1f29] border border-[#2b3444] rounded-l p-3 flex flex-col flex-1 min-h-[260px] lg:min-h-0">
            <div className="flex items-center justify-between mb-2 shrink-0">
              <h3 className="text-white font-bold text-xs tracking-wide">
                DATABASE SUMMARY
              </h3>

              <span className="text-blue-400 text-[9px] border border-blue-500/40 rounded px-1.5 py-0.5">
                MINI
              </span>
            </div>

            <div className="text-[10px] text-slate-500 mb-2 leading-relaxed">
              Fast dashboard access only: hourly, daily, and weekly operational questions.
            </div>

            <div className="space-y-2 flex-1 overflow-y-auto min-h-0 pr-1">
              {assistantMessages.map((m, index) => (
                <AssistantMessage
                  key={`${m.role}-${index}`}
                  role={m.role}
                  text={m.text}
                  time={m.time}
                />
              ))}

              {assistantLoading && (
                <div className="flex gap-1">
                  <div className="w-7 h-7 rounded-full border border-blue-400 flex items-center justify-center text-blue-400 shrink-0">
                    <Bot size={13} />
                  </div>

                  <div className="bg-[#111827] border border-[#2b3444] rounded-l rounded-tl-sm p-2.5 text-[11px] text-slate-400 flex-1">
                    Reading database summary...
                  </div>
                </div>
              )}
            </div>

            <div className="mt-2 flex items-center gap-1 shrink-0">
              <input
                value={assistantInput}
                onChange={(e) => setAssistantInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    sendAssistant();
                  }
                }}
                placeholder="Ask daily / weekly / hourly..."
                className="flex-1 bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-[11px] text-white outline-none placeholder:text-slate-500"
              />

              <button
                onClick={sendAssistant}
                disabled={assistantLoading}
                className="w-8 h-8 rounded-lg bg-blue-600 flex items-center justify-center text-white hover:bg-blue-500 disabled:opacity-50 shrink-0"
                title="Send dashboard question"
              >
                <Send size={13} />
              </button>
            </div>
          </div>

          {/* THREAT LEVEL DISTRIBUTION */}
          <div className="h-[207px] shrink-0">
          <ThreatDistributionBox threatDistribution={threatDistribution} />
          </div>
        </div>
      </div>

      {/* BOTTOM STATUS BAR */}
      <div className="border-t border-[#222836] bg-[#11151f] px-3 py-0.5 flex items-center justify-between text-[11px] text-slate-500 shrink-0">
        <div className="flex items-center gap-5">
          <span className="flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 inline-block" />
            System Status: {status.system_status || "Operational"}
          </span>

          <span>Last Data Update: {status.last_data_update || "—"}</span>

          <span>
            High/Critical Incidents:{" "}
            <span className="text-red-400 font-semibold">
              {fmt(status.active_alerts)}
            </span>
          </span>

          <span>
            Demo Sources: {fmt(status.sources_online)} /{" "}
            {fmt(status.sources_total)}
          </span>
        </div>

        <div>© 2026 National Center for Remote Sensing, CNRS-L</div>
      </div>

      {/* MODALS */}
      {showAllIncidents && (
        <Modal
          title="All Dashboard Incidents"
          subtitle={`All incidents returned for the selected ${periodLabel.toLowerCase()} period. Lebanon-level records are hidden.`}
          onClose={() => setShowAllIncidents(false)}
          wide
        >
          <IncidentTable incidents={incidents} />
        </Modal>
      )}

      {showAllLocations && (
        <Modal
          title="Top Locations"
          subtitle={`Most affected locations during the selected ${periodLabel.toLowerCase()} period. Lebanon-level records are hidden.`}
          onClose={() => setShowAllLocations(false)}
        >
          <div className="space-y-2">
            {topLocations.map((loc, index) => (
              <div
                key={`${loc.name}-${index}`}
                className="bg-[#111827] border border-[#2b3444] rounded-xl p-3"
              >
                <div className="flex items-center justify-between">
                  <div>
                    <div className="text-white text-sm font-semibold">
                      <span dir={isArabicText(loc.name) ? "rtl" : "ltr"}>
                        {index + 1}. {loc.name}
                      </span>
                    </div>

                    <div className="text-[11px] text-slate-500 mt-1">
                      High/Critical: {fmt(loc.high_critical)}
                    </div>
                  </div>

                  <div className="text-blue-400 font-bold">
                    {fmt(loc.count)}
                  </div>
                </div>

                {validCoord(loc.latitude, loc.longitude) && (
                  <a
                    href={googleMapsUrl(loc.latitude, loc.longitude)}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-blue-400 text-[11px] mt-2 hover:text-blue-300"
                  >
                    Open in Google Maps <ExternalLink size={11} />
                  </a>
                )}
              </div>
            ))}
          </div>
        </Modal>
      )}

      {showLayerInfo && (
        <Modal
          title="Dashboard Map Layers"
          subtitle="Choose the map style and operational filter."
          onClose={() => setShowLayerInfo(false)}
        >
          <div className="grid grid-cols-3 gap-2 mb-4">
            {Object.entries(BASE_MAPS).map(([key, cfg]) => (
              <button
                key={key}
                onClick={() => setBaseMap(key)}
                className={`rounded-xl border p-3 text-left ${
                  baseMap === key
                    ? "border-blue-500 bg-blue-500/15 text-white"
                    : "border-[#2b3444] bg-[#111827] text-slate-300 hover:border-slate-500"
                }`}
              >
                <div className="font-bold text-sm">
                  {cfg.label}
                </div>

                <div className="text-[10px] text-slate-500 mt-1">
                  Base map style
                </div>
              </button>
            ))}
          </div>

          <button
            onClick={() => setOnlyHighCritical((p) => !p)}
            className={`w-full rounded-xl border p-3 text-left ${
              onlyHighCritical
                ? "border-orange-500 bg-orange-500/15 text-orange-300"
                : "border-[#2b3444] bg-[#111827] text-slate-300"
            }`}
          >
            <div className="font-bold text-sm">
              High / Critical Filter: {onlyHighCritical ? "ON" : "OFF"}
            </div>

            <div className="text-[10px] text-slate-500 mt-1">
              When enabled, the map hides medium, low, and very low threats.
            </div>
          </button>
        </Modal>
      )}
    </div>
  );
}
