import { useEffect, useMemo, useRef, useState } from "react";
import {
  Search,
  Filter,
  ChevronDown,
  ChevronRight,
  Home,
  AlertTriangle,
  CheckCircle2,
  MapPin,
  Building2,
  FileText,
  Send,
  Newspaper,
  Eye,
  Map as MapIcon,
  Layers,
  Database,
  Tag,
  ArrowRight,
  Globe2,
  RefreshCw,
  Bot,
  ShieldCheck,
  Activity,
  Sparkles,
  Brain,
  Radar,
  X,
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

const LANG_LABELS = {
  ar: "AR",
  en: "EN",
  fr: "FR",
};

const LANGUAGE_OPTIONS = [
  { id: "en", short: "EN", label: "English", nativeLabel: "English" },
  { id: "ar", short: "AR", label: "Arabic", nativeLabel: "العربية" },
  { id: "fr", short: "FR", label: "French", nativeLabel: "Français" },
];

const THREAT_COLORS = {
  VERY_LOW: "text-emerald-300 bg-emerald-500/15 border-emerald-500/30",
  LOW: "text-green-300 bg-green-500/15 border-green-500/30",
  MEDIUM: "text-yellow-300 bg-yellow-500/15 border-yellow-500/30",
  HIGH: "text-red-300 bg-red-500/15 border-red-500/30",
  CRITICAL: "text-rose-300 bg-rose-500/15 border-rose-500/30",
};

const CATEGORY_OPTIONS = [
  { id: "", label: "All Categories" },
  { id: "military_airstrike", label: "Military Airstrike" },
  { id: "military_threat_warning", label: "Military Threat Warning" },
  { id: "armed_clash", label: "Armed Clash" },
  { id: "industrial_explosion", label: "Industrial Explosion" },
  { id: "explosive_attack", label: "Explosive Attack" },
  { id: "urban_fire", label: "Urban Fire" },
  { id: "road_transport_accident", label: "Road Accident" },
  { id: "civil_unrest_protest", label: "Civil Unrest / Protest" },
  { id: "flood", label: "Flood" },
  { id: "storm", label: "Storm" },
  { id: "earthquake", label: "Earthquake" },
];

function fmt(n) {
  if (n === null || n === undefined || n === "") return "—";
  const parsed = Number(n);
  if (Number.isNaN(parsed)) return String(n);
  return parsed.toLocaleString();
}
 
function isArabic(text = "") {
  return /[\u0600-\u06FF]/.test(text || "");
}

function validCoord(lat, lng) {
  const la = Number(lat);
  const lo = Number(lng);

  if (!Number.isFinite(la) || !Number.isFinite(lo)) return false;

  return la >= 33 && la <= 35.2 && lo >= 35 && lo <= 37;
}

function toMapPoints(items = [], sourceLayer = "detected") {
  return items
    .map((item, index) => {
      const lat = Number(item.latitude);
      const lng = Number(item.longitude);

      if (!validCoord(lat, lng)) return null;

      const reports = Number(
        item.reports ||
          item.reports_count ||
          item.count ||
          item.incidents ||
          1
      );

      const sources = Number(
        item.sources ||
          item.sources_count ||
          1
      );

      return {
        id: `${item.canonical_location || item.location || item.name || item.location_raw || "point"}-${index}`,
        name: item.location || item.name || item.location_raw || "Location",
        rawName:
          item.location_raw ||
          item.name_raw ||
          item.location ||
          item.name ||
          "",
        canonicalLocation:
          item.canonical_location ||
          item.location_id ||
          "",
        latitude: lat,
        longitude: lng,
        reports,
        sources,
        confidence: item.confidence || item.confidence_level || "",
        type: item.type || "Location",
        sourceLayer,
      };
    })
    .filter(Boolean);
}
function normalizeMapMergeKey(point) {
  const canonical = String(point.canonicalLocation || "")
    .trim()
    .toUpperCase();

  if (canonical) {
    return `canonical:${canonical}`;
  }

  const name = String(point.name || point.rawName || "")
    .trim()
    .toLowerCase()
    .replaceAll("أ", "ا")
    .replaceAll("إ", "ا")
    .replaceAll("آ", "ا")
    .replaceAll("ة", "ه")
    .replaceAll("ى", "ي")
    .replace(/\s+/g, " ");

  const beirutNames = [
    "beirut",
    "beyrouth",
    "بيروت",
  ];

  if (beirutNames.includes(name)) {
    return "city:beirut";
  }

  return `name:${name}`;
}

function FitMapBounds({ points }) {
  const map = useMap();

  useEffect(() => {
    if (!map) return;

    const valid = points.filter((p) => validCoord(p.latitude, p.longitude));

    setTimeout(() => {
      map.invalidateSize();

      if (valid.length === 0) {
        map.setView(LEBANON_CENTER, 8);
        return;
      }

      if (valid.length === 1) {
        map.setView([valid[0].latitude, valid[0].longitude], 12);
        return;
      }

      const bounds = valid.map((p) => [p.latitude, p.longitude]);
      map.fitBounds(bounds, {
        padding: [35, 35],
        maxZoom: 13,
      });
    }, 150);
  }, [map, points]);

  return null;
}

function RealIncidentMap({
  points = [],
  height = 220,
  compact = false,
  emptyLabel = "No valid coordinates available for this result.",
}) {
  const validPoints = toMapPoints(points);

  if (validPoints.length === 0) {
    return (
      <div
        className="rounded-2xl bg-[#0a0d14] border border-[#263044] flex items-center justify-center text-center px-4"
        style={{ height }}
      >
        <div>
          <MapPin size={24} className="text-slate-600 mx-auto mb-2" />
          <p className="text-xs text-slate-500">{emptyLabel}</p>
        </div>
      </div>
    );
  }

  return (
    <div
      className="rounded-2xl overflow-hidden border border-[#263044] bg-[#0a0d14]"
      style={{ height }}
    >
      <MapContainer
        center={LEBANON_CENTER}
        zoom={8}
        scrollWheelZoom={false}
        doubleClickZoom
        dragging
        zoomControl={!compact}
        attributionControl={!compact}
        className="w-full h-full z-0"
      >
        <TileLayer
          attribution='&copy; OpenStreetMap contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />

        <FitMapBounds points={validPoints} />

        {validPoints.map((p) => {
          const radius = compact
            ? Math.min(18, 7 + Math.sqrt(Math.max(p.reports, 1)) * 1.4)
            : Math.min(26, 8 + Math.sqrt(Math.max(p.reports, 1)) * 1.8);

          return (
            <CircleMarker
              key={p.id}
              center={[p.latitude, p.longitude]}
              radius={radius}
              pathOptions={{
                color: "#a855f7",
                fillColor: "#a855f7",
                fillOpacity: 0.55,
                opacity: 0.9,
                weight: 2,
              }}
            >
              <Popup>
                <div className="text-xs">
                  <div className="font-bold mb-1">{p.name}</div>
                  {p.rawName && p.rawName !== p.name && (
                    <div className="text-slate-600 mb-1">Raw: {p.rawName}</div>
                  )}
                  <div>Reports: {fmt(p.reports)}</div>
                  <div>Sources: {fmt(p.sources)}</div>
                  {p.confidence && <div>Confidence: {p.confidence}</div>}
                  <div className="mt-1 text-slate-500">
                    {p.latitude.toFixed(5)}, {p.longitude.toFixed(5)}
                  </div>
                </div>
              </Popup>
            </CircleMarker>
          );
        })}
      </MapContainer>
    </div>
  );
}

function Spinner({ label = "Loading..." }) {
  return (
    <div className="flex flex-col items-center justify-center py-8 gap-3">
      <div className="w-7 h-7 border-2 border-slate-700 border-t-purple-400 rounded-full animate-spin" />
      <div className="text-xs text-slate-500">{label}</div>
    </div>
  );
}

function SourceIcon({ iconType, size = 14 }) {
  if (iconType === "telegram") {
    return <Send size={size} className="text-blue-400 shrink-0" />;
  }

  if (iconType === "whatsapp") {
    return <Send size={size} className="text-emerald-400 shrink-0" />;
  }

  return <Newspaper size={size} className="text-red-400 shrink-0" />;
}

function SectionTitle({ icon: Icon, title, subtitle }) {
  return (
    <div className="mb-3">
      <h3 className="flex items-center gap-2 text-purple-300 font-bold text-xs tracking-wide uppercase">
        {Icon && <Icon size={14} />}
        {title}
      </h3>
      {subtitle && <p className="text-[11px] text-slate-500 mt-1">{subtitle}</p>}
    </div>
  );
}

function InfoCard({
  title,
  value,
  subtitle,
  icon: Icon,
  color = "text-purple-300",
  compact = false,
}) {
  return (
    <div
      className={`bg-[#0b0e14] border border-[#263044] rounded-xl ${
        compact ? "p-2.5 min-h-[78px]" : "p-3 min-h-[92px]"
      }`}
    >
      <div className="flex items-center justify-between gap-2 mb-1.5">
        <div className="text-[10px] text-slate-500 uppercase tracking-wide">
          {title}
        </div>
        {Icon && <Icon size={14} className={color} />}
      </div>

      <div
        className={`${
          compact ? "text-base" : "text-lg"
        } font-bold ${color} leading-tight break-words`}
      >
        {value}
      </div>

      {subtitle && (
        <div className="text-[10px] text-slate-500 mt-1 leading-snug">
          {subtitle}
        </div>
      )}
    </div>
  );
}

function Modal({
  title,
  subtitle,
  children,
  onClose,
  wide = false,
  bodyScrollable = true,
  bodyClassName = "",
}) {
  return (
    <div
      className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-5"
      onClick={onClose}
    >
      <div
        className={`bg-[#0b0e14] border border-[#263044] rounded-2xl shadow-2xl ${
          wide ? "w-[84vw]" : "w-[560px]"
        } max-h-[88vh] overflow-hidden flex flex-col`}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 p-4 border-b border-[#1c2230] shrink-0">
          <div>
            <h2 className="text-white text-base font-bold">{title}</h2>
            {subtitle && <p className="text-xs text-slate-500 mt-1">{subtitle}</p>}
          </div>

          <button
            onClick={onClose}
            className="w-8 h-8 rounded-lg bg-[#11151f] border border-[#263044] text-slate-400 hover:text-white flex items-center justify-center"
          >
            <X size={16} />
          </button>
        </div>

        <div
          className={`p-4 ${
            bodyScrollable ? "overflow-y-auto" : "overflow-hidden"
          } ${bodyClassName}`}
        >
          {children}
        </div>
      </div>
    </div>
  );
}

function DetailRow({ label, value }) {
  return (
    <div className="flex justify-between gap-4 border-b border-[#1c2230] pb-2 text-xs">
      <span className="text-slate-500 shrink-0">{label}</span>
      <span className="text-slate-200 text-right break-words">
        {value || "—"}
      </span>
    </div>
  );
}

function displayMethodValue(key, value) {
  if (!value) return "—";

  if (key === "Layer8_KB") {
    const fileName = String(value).split(/[\\/]/).pop();

    if (!fileName || fileName === "Not loaded") {
      return "Not loaded";
    }

    return `layer8\\${fileName}`;
  }

  return value;
}

function FilterModal({ filters, setFilters, onClose, onApply }) {
  const [local, setLocal] = useState(filters);

  return (
    <Modal
      title="Search Filters"
      subtitle="Filter the intelligence search by date and category."
      onClose={onClose}
    >
      <div className="space-y-4">
        <div>
          <label className="text-xs text-slate-400 block mb-1">Start Date</label>
          <input
            type="date"
            value={local.start_date}
            onChange={(e) =>
              setLocal((p) => ({ ...p, start_date: e.target.value }))
            }
            className="w-full bg-[#11151f] border border-[#263044] rounded-lg px-3 py-2 text-sm text-white outline-none focus:border-purple-500"
          />
        </div>

        <div>
          <label className="text-xs text-slate-400 block mb-1">End Date</label>
          <input
            type="date"
            value={local.end_date}
            onChange={(e) =>
              setLocal((p) => ({ ...p, end_date: e.target.value }))
            }
            className="w-full bg-[#11151f] border border-[#263044] rounded-lg px-3 py-2 text-sm text-white outline-none focus:border-purple-500"
          />
        </div>

        <div>
          <label className="text-xs text-slate-400 block mb-1">
            Incident Category
          </label>
          <select
            value={local.incident_subcategory}
            onChange={(e) =>
              setLocal((p) => ({
                ...p,
                incident_subcategory: e.target.value,
              }))
            }
            className="w-full bg-[#11151f] border border-[#263044] rounded-lg px-3 py-2 text-sm text-white outline-none focus:border-purple-500"
          >
            {CATEGORY_OPTIONS.map((c) => (
              <option key={c.id} value={c.id}>
                {c.label}
              </option>
            ))}
          </select>
        </div>

        <div className="flex justify-end gap-2 pt-2">
          <button
            onClick={() => {
              const cleared = {
                start_date: "",
                end_date: "",
                incident_subcategory: "",
              };
              setLocal(cleared);
              setFilters(cleared);
            }}
            className="text-xs px-3 py-2 rounded-lg border border-[#263044] text-slate-300 hover:bg-[#11151f]"
          >
            Reset
          </button>

          <button
            onClick={() => {
              setFilters(local);
              onApply(local);
              onClose();
            }}
            className="text-xs px-4 py-2 rounded-lg bg-purple-700 hover:bg-purple-600 text-white font-semibold"
          >
            Apply Filters
          </button>
        </div>
      </div>
    </Modal>
  );
}

function EmptyState({ onExample }) {
  return (
    <div className="bg-[#11151f] border border-[#1c2230] rounded-2xl flex flex-col items-center justify-center text-center p-8 min-h-[420px]">
      <div className="w-16 h-16 rounded-2xl bg-purple-500/15 text-purple-400 flex items-center justify-center mb-4">
        <Bot size={30} />
      </div>

      <h2 className="text-white text-xl font-bold mb-2">
        Operational Intelligence Explorer
      </h2>

      <p className="text-slate-400 text-sm max-w-2xl leading-relaxed mb-5">
        Search in Arabic, English, or French. The backend uses the unified
        incident database with Layer 8 location intelligence, Layer 9 event
        fusion, Layer 10 multilingual reporting, Layer 11 retrieval logic, and
        Layer 12 assistant logic.
      </p>

      <button
        onClick={() => onExample("غارة إسرائيلية استهدفت بنت جبيل")}
        className="bg-purple-700 hover:bg-purple-600 text-white text-sm font-semibold px-5 py-2.5 rounded-xl"
      >
        Try Example Query
      </button>
    </div>
  );
}

export default function IntelligenceExplorer() {
  const [meta, setMeta] = useState(null);
  const [result, setResult] = useState(null);
  const [query, setQuery] = useState("");
  const [displayLanguage, setDisplayLanguage] = useState("en");
  const [showLanguagePanel, setShowLanguagePanel] = useState(false);
  const languagePanelRef = useRef(null);
  const [loading, setLoading] = useState(false);
  const [metaLoading, setMetaLoading] = useState(true);
  const [error, setError] = useState("");
  const [activeInvestigation, setActiveInvestigation] = useState("");
  const [history, setHistory] = useState([]);

  const [filters, setFilters] = useState({
    start_date: "",
    end_date: "",
    incident_subcategory: "",
  });

  const [showFilters, setShowFilters] = useState(false);
  const [mapModal, setMapModal] = useState(false);
  const [entitiesModal, setEntitiesModal] = useState(false);
  const [sourceModal, setSourceModal] = useState(null);
  const [topMatchesModal, setTopMatchesModal] = useState(false);
  const [showExplanationInline, setShowExplanationInline] = useState(false);

const fallbackExamples = [
    "غارة إسرائيلية استهدفت بنت جبيل",
    "Major fire broke out in Tripoli and firefighting teams were dispatched",
    "Explosion au port de Beyrouth avec plusieurs blessés",
    "Armed clashes in Tyre caused injuries and the police intervened",
    "Road accident on the Jieh highway",
    "سيول جارفة قطعت الطرقات بسبب الأمطار في جونية وجبيل",
    "Earthquake felt in Beshamoun and Khalde",
    "حريق أحراج كبير في رومية",
    "Civil protest blocked a main road in Beirut",
    "Chemical gas leak reported near an industrial area",
    "Affrontement armé à Tyre et Sidon",
  ];

  const combinedQuickExamples = Array.from(
    new Set([...(meta?.quick_examples || []), ...fallbackExamples])
  );

  const quickExamples = combinedQuickExamples.filter((example) => {
    const normalized = String(example || "")
      .trim()
      .toLowerCase()
      .replace(/\s+/g, " ");

    // Keep the richer operational example and hide the shorter duplicate
    // coming from backend metadata.
    return normalized !== "major fire broke out in tripoli";
  });

  const clusterPoints = useMemo(() => {
    return toMapPoints(result?.cluster?.map_points || [], "layer9");
  }, [result]);

  const detectedMapPoints = useMemo(() => {
    return toMapPoints(result?.detected_locations || [], "detected");
  }, [result]);

const allOperationalMapPoints = useMemo(() => {
  const combined = [...clusterPoints, ...detectedMapPoints];
  const grouped = new Map();

  combined.forEach((point) => {
    const key = normalizeMapMergeKey(point);
    const existing = grouped.get(key);

    if (!existing) {
      grouped.set(key, point);
      return;
    }

    const pointReports = Number(point.reports || 0);
    const existingReports = Number(existing.reports || 0);

    const pointIsLayer9 = point.sourceLayer === "layer9";
    const existingIsLayer9 = existing.sourceLayer === "layer9";

    /*
      Keep only one point per real location.
      Priority:
      1. Higher reports/articles count.
      2. If equal, prefer Layer 9 fused event point.
    */
    if (
      pointReports > existingReports ||
      (pointReports === existingReports && pointIsLayer9 && !existingIsLayer9)
    ) {
      grouped.set(key, point);
    }
  });

  return Array.from(grouped.values());
}, [clusterPoints, detectedMapPoints]);

  const loadMeta = async () => {
    setMetaLoading(true);
    setError("");

    try {
      const res = await fetch(`${API_BASE}/intelligence/meta`);

      if (!res.ok) {
        throw new Error(`Server error ${res.status}`);
      }

      const data = await res.json();
      setMeta(data);
    } catch {
      setError("Could not load Intelligence Explorer metadata.");
    }

    setMetaLoading(false);
  };

  useEffect(() => {
    loadMeta();
  }, []);

  useEffect(() => {
    const handleClickOutside = (event) => {
      if (!languagePanelRef.current) return;

      if (!languagePanelRef.current.contains(event.target)) {
        setShowLanguagePanel(false);
      }
    };

    document.addEventListener("mousedown", handleClickOutside);

    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, []);

  const pushHistory = (oldResult, oldQuery) => {
    if (!oldResult || !oldQuery) return;

    setHistory((prev) => {
      const next = [
        ...prev,
        {
          query: oldQuery,
          result: oldResult,
          title: oldResult?.investigation?.title || oldQuery,
        },
      ];

      return next.slice(-8);
    });
  };

  const goHome = () => {
    if (result) {
      pushHistory(result, query);
    }

    setResult(null);
    setQuery("");
    setActiveInvestigation("");
  };

  const goBackOne = () => {
    setHistory((prev) => {
      if (!prev.length) return prev;

      const last = prev[prev.length - 1];
      setResult(last.result);
      setQuery(last.query);
      setActiveInvestigation(last.title);

      return prev.slice(0, -1);
    });
  };

  const runSearch = async (
    forcedQuery = null,
    forcedFilters = null,
    fastMode = false,
    extraPayload = {}
  ) => {
    const q = (forcedQuery || query).trim();

    if (!q) {
      setError("Please write a query first.");
      return;
    }

    if (result && q !== query) {
      pushHistory(result, query);
    }

    setLoading(true);
    setError("");

    if (forcedQuery) {
      setQuery(forcedQuery);
    }

    const activeFilters = forcedFilters || filters;

    try {
      const res = await fetch(`${API_BASE}/intelligence/search`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          query: q,
          display_language: displayLanguage,
          start_date: activeFilters.start_date || "",
          end_date: activeFilters.end_date || "",
          incident_subcategory: activeFilters.incident_subcategory || "",
          fast_mode: fastMode,
          ...extraPayload,
        }),
      });

      const data = await res.json();

      if (!res.ok) {
        throw new Error(data.error || "Search failed.");
      }

      setResult(data);

      if (data?.investigation?.title) {
        setActiveInvestigation(data.investigation.title);
      }
    } catch (err) {
      setError(err.message || "Search failed.");
    }

    setLoading(false);
  };


  const handleLanguageSelect = (languageId) => {
    setDisplayLanguage(languageId);
    setShowLanguagePanel(false);

    // If an investigation is already open, refresh it directly in the selected
    // display language. Otherwise, the new language is used for the next search.
    if (result && query.trim()) {
      runSearch(query, filters, false, {
        display_language: languageId,
      });
    }
  };


  const runSimilarIncident = (item) => {
    const similarQuery = item.title || "Similar Incidents";
    const currentIncidentId =
      result?.investigation?.id ||
      result?.investigation?.event_id ||
      "";

    /*
      Important UI behavior:
      Similar Incidents should explore the same incident category WITHOUT
      keeping the old location text in the search bar.

      Example:
      Current result: Affrontement armé - Tripoli
      Click Similar:  search bar becomes "Affrontement armé" only.

      The backend still receives current_id so it can avoid returning the exact
      same incident again, but the visible query stays clean and not confusing.
    */
    runSearch(
      similarQuery,
      {
        ...filters,
        incident_subcategory:
          item.incident_subcategory ||
          filters.incident_subcategory ||
          "",
      },
      true,
      {
        current_id: currentIncidentId,
        current_incident_id: currentIncidentId,
        similar_from_title: result?.investigation?.title || "",
      }
    );
  };

  const investigation = result?.investigation;

  const visibleDetectedLocations = useMemo(() => {
    const explicitLocations = (result?.detected_locations || []).filter((loc) =>
      String(loc?.name || loc?.location || "").trim()
    );

    if (explicitLocations.length > 0) {
      return explicitLocations;
    }

    /*
      Frontend safety fallback:
      Sometimes the backend correctly resolves the final Layer 9 / Layer 8
      operational point and sends it inside cluster.map_points, so the real map
      displays the point correctly, while detected_locations is empty because no
      explicit Layer 8 query alias was returned.

      In that case, show the same operational location in the Detected Locations
      card instead of saying "No explicit location detected".
    */
    const clusterFallback = (clusterPoints || [])
      .filter((point) => String(point?.name || point?.rawName || "").trim())
      .map((point) => ({
        name: point.name || point.rawName,
        name_raw: point.rawName || point.name,
        type:
          point.type && point.type !== "Location"
            ? point.type
            : "Layer 9 fused event location",
        color: "text-purple-400",
        latitude: point.latitude,
        longitude: point.longitude,
        canonical_location: point.canonicalLocation || "",
      }));

    if (clusterFallback.length > 0) {
      return clusterFallback;
    }

    if (String(investigation?.location_name || "").trim()) {
      return [
        {
          name: investigation.location_name,
          name_raw:
            investigation.location_name_raw || investigation.location_name,
          type: "Layer 8 operational location",
          color: "text-orange-400",
          latitude: investigation.latitude,
          longitude: investigation.longitude,
          canonical_location: investigation.canonical_location || "",
        },
      ];
    }

    return [];
  }, [result, clusterPoints, investigation]);

  const threatClass =
    THREAT_COLORS[investigation?.threat_level] ||
    "text-slate-300 bg-slate-500/15 border-slate-500/30";

  const sourceCounts = useMemo(() => {
    const evidence = result?.source_evidence || [];

    return {
      telegram: evidence.filter((x) => x.iconType === "telegram").length,
      news: evidence.filter((x) => x.iconType === "news").length,
      whatsapp: evidence.filter((x) => x.iconType === "whatsapp").length,
    };
  }, [result]);

  const activeFilterCount =
    (filters.start_date ? 1 : 0) +
    (filters.end_date ? 1 : 0) +
    (filters.incident_subcategory ? 1 : 0);

  return (
    <div className="min-h-screen bg-[#0b0e14] text-white font-sans">
      {/* TOP BAR */}
      <div className="sticky top-0 z-30 bg-[#0b0e14]/95 backdrop-blur border-b border-[#1c2230]">
        <div className="px-4 py-3 flex items-center gap-3">
          <div className="flex items-center gap-3 shrink-0">
            <div className="w-10 h-10 rounded-xl bg-purple-500/15 text-purple-400 flex items-center justify-center">
              <Bot size={20} />
            </div>

            <div>
              <div className="text-base font-bold tracking-wide">
                Intelligence Explorer
              </div>
              <div className="text-[11px] text-slate-500">
                Layer 12 operational assistant
              </div>
            </div>
          </div>

          <div className="flex-1">
            <div className="flex items-center gap-2 bg-[#13171f] border border-[#262c3a] rounded-xl px-3 py-2">
              <Search size={17} className="text-slate-500 shrink-0" />

              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    runSearch();
                  }
                }}
                dir={isArabic(query) ? "rtl" : "ltr"}
                placeholder="Search incidents in Arabic, English or French..."
                className={`flex-1 bg-transparent outline-none text-sm text-white placeholder:text-slate-500 ${
                  isArabic(query) ? "text-right" : "text-left"
                }`}
              />

              <button
                onClick={() => runSearch()}
                disabled={loading}
                className="bg-purple-700 hover:bg-purple-600 disabled:opacity-50 text-white text-xs font-semibold px-4 py-2 rounded-lg"
              >
                {loading ? "Searching..." : "Search"}
              </button>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <div className="relative" ref={languagePanelRef}>
              <button
                onClick={() => setShowLanguagePanel((prev) => !prev)}
                className={`flex items-center gap-2 text-xs border px-3 py-2 rounded-lg ${
                  showLanguagePanel
                    ? "text-purple-300 border-purple-500/40 bg-purple-500/10"
                    : "text-slate-300 border-[#2b3444] bg-[#13171f]"
                }`}
              >
                Language{" "}
                <span className="text-white font-bold">
                  {LANG_LABELS[displayLanguage]}
                </span>
                <ChevronDown
                  size={13}
                  className={`transition-transform ${
                    showLanguagePanel ? "rotate-180" : ""
                  }`}
                />
              </button>

              {showLanguagePanel && (
                <div className="absolute right-0 mt-2 w-44 rounded-xl border border-[#2b3444] bg-[#11151f] shadow-2xl z-50 p-2">
                  {LANGUAGE_OPTIONS.map((language) => {
                    const active = displayLanguage === language.id;

                    return (
                      <button
                        key={language.id}
                        onClick={() => handleLanguageSelect(language.id)}
                        className={`w-full flex items-center justify-between gap-3 rounded-lg px-3 py-2 text-xs transition ${
                          active
                            ? "bg-purple-600/20 text-purple-200 border border-purple-500/40"
                            : "text-slate-300 hover:bg-[#1a1f29] border border-transparent"
                        }`}
                      >
                        <span
                          className="font-semibold"
                          dir={language.id === "ar" ? "rtl" : "ltr"}
                        >
                          {language.nativeLabel}
                        </span>

                        <span
                          className={`text-[10px] rounded-full px-2 py-0.5 ${
                            active
                              ? "bg-purple-500/25 text-purple-100"
                              : "bg-[#0b0e14] text-slate-500"
                          }`}
                        >
                          {language.short}
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            <button
              onClick={() => setShowFilters(true)}
              className={`flex items-center gap-2 text-xs border px-3 py-2 rounded-lg ${
                activeFilterCount
                  ? "text-purple-300 border-purple-500/40 bg-purple-500/10"
                  : "text-slate-300 border-[#2b3444] bg-[#13171f]"
              }`}
            >
              <Filter size={14} />
              Filters
              {activeFilterCount > 0 && (
                <span className="bg-purple-600 text-white text-[9px] rounded-full px-1.5">
                  {activeFilterCount}
                </span>
              )}
            </button>

            <button
              onClick={loadMeta}
              className="flex items-center gap-2 text-xs text-slate-300 border border-[#2b3444] bg-[#13171f] px-3 py-2 rounded-lg"
            >
              <RefreshCw size={14} /> Refresh
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="mx-4 mt-3 bg-red-500/10 border border-red-500/30 text-red-300 text-xs rounded-xl px-4 py-3">
          {error}
        </div>
      )}

      <div className="grid grid-cols-[270px_minmax(0,1fr)_340px] gap-4 p-4">
        {/* LEFT SIDEBAR */}
        <aside className="space-y-4">
          <div className="bg-[#11151f] border border-[#1c2230] rounded-2xl p-4">
            <SectionTitle
              icon={Search}
              title="Semantic Search"
              subtitle="Quick multilingual examples"
            />

            <div className="flex items-center gap-2 bg-[#0d1017] border border-[#262c3a] rounded-xl px-3 py-2 mb-3">
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                dir={isArabic(query) ? "rtl" : "ltr"}
                placeholder="غارة جوية على منطقة صور"
                className={`flex-1 bg-transparent outline-none text-xs text-slate-300 placeholder:text-slate-500 ${
                  isArabic(query) ? "text-right" : "text-left"
                }`}
              />

              <button
                onClick={() => runSearch()}
                className="w-8 h-8 rounded-lg bg-purple-600 flex items-center justify-center text-white shrink-0"
              >
                <Search size={14} />
              </button>
            </div>

            <div className="flex flex-col gap-2">
              {quickExamples.map((q) => (
                <button
                  key={q}
                  onClick={() => runSearch(q)}
                  dir={isArabic(q) ? "rtl" : "ltr"}
                  className="text-[11px] text-slate-300 bg-[#1a1f29] border border-[#262c3a] rounded-xl px-3 py-2 hover:border-purple-500 hover:text-white leading-relaxed text-left"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>


        </aside>

        {/* CENTER */}
        <main className="space-y-4 min-w-0">
          {!result && !loading && <EmptyState onExample={runSearch} />}

          {loading && (
            <div className="bg-[#11151f] border border-[#1c2230] rounded-2xl min-h-[420px] flex flex-col items-center justify-center">
              <Spinner label="Running Layer 12 intelligence search..." />
            </div>
          )}

          {result && !loading && !result.empty && (
            <>
              <div className="flex items-center gap-2 text-[11px] text-slate-500 px-1">
                <button
                  onClick={goHome}
                  className="flex items-center gap-1 hover:text-purple-300"
                >
                  <Home size={12} />
                  <span>Home</span>
                </button>

                <ChevronRight size={11} />

                <button
                  onClick={goBackOne}
                  disabled={!history.length}
                  className={`hover:text-purple-300 ${
                    !history.length ? "opacity-40 cursor-not-allowed" : ""
                  }`}
                >
                  Investigations
                </button>

                <ChevronRight size={11} />

                <span className="text-slate-300 truncate">
                  {investigation?.title}
                </span>
              </div>

              <section className="bg-[#11151f] border border-[#1c2230] rounded-2xl p-4">
                <div className="flex items-start justify-between gap-4 mb-4">
                  <div className="min-w-0">
                    <h1
                      dir={isArabic(investigation?.title) ? "rtl" : "ltr"}
                      className={`text-2xl font-bold leading-snug ${
                        isArabic(investigation?.title)
                          ? "text-right"
                          : "text-left"
                      }`}
                    >
                      {investigation?.title}
                    </h1>

                    <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-500 mt-2">
                      <span>ID: {investigation?.id || "—"}</span>
                      <span>🕐 {investigation?.article_date || "—"}</span>
                      {investigation?.event_id && (
                        <span>Event: {investigation.event_id}</span>
                      )}
                      <span>Source: {investigation?.source || "—"}</span>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <span
                      className={`flex items-center gap-1.5 text-xs font-bold border rounded-xl px-3 py-2 ${threatClass}`}
                    >
                      <AlertTriangle size={14} />
                      {investigation?.threat_level || "—"}
                    </span>

                    <span className="flex items-center gap-1.5 text-xs font-bold text-emerald-300 bg-emerald-500/15 border border-emerald-500/30 rounded-xl px-3 py-2">
                      {investigation?.status || "VERIFIED"} <CheckCircle2 size={14} />
                    </span>
                  </div>
                </div>

                <div className="grid grid-cols-4 gap-3">
                  <InfoCard
                    title="Threat Level"
                    value={investigation?.threat_label || investigation?.threat_level}
                    subtitle="Layer 6 / database"
                    icon={AlertTriangle}
                    color="text-red-300"
                  />

                  <InfoCard
                    title="Confidence"
                    value={`${investigation?.confidence_score || 0}%`}
                    subtitle="Layer 12 score"
                    icon={ShieldCheck}
                    color="text-emerald-300"
                  />

                  <InfoCard
                    title="Sources"
                    value={investigation?.sources_count || 0}
                    subtitle={`${sourceCounts.telegram} Telegram • ${sourceCounts.news} News`}
                    icon={Database}
                    color="text-blue-300"
                  />

                  <InfoCard
                    title="Reports"
                    value={investigation?.reports_count || 1}
                    subtitle="Layer 9 fusion"
                    icon={Layers}
                    color="text-purple-300"
                  />
                </div>

                <div className="grid grid-cols-3 gap-3 mt-3">
                  <InfoCard
                    title="Classification"
                    value={investigation?.classification_label}
                    subtitle="Layer 2 / Layer 4.1"
                    icon={Tag}
                    color="text-purple-300"
                  />

                  <InfoCard
                    title="Language"
                    value={`${result.query_language?.toUpperCase()} → ${result.display_language?.toUpperCase()}`}
                    subtitle="Multilingual"
                    icon={Globe2}
                    color="text-cyan-300"
                  />

                  <InfoCard
                    title="Location"
                    value={investigation?.location_name || "Not specified"}
                    subtitle="Layer 8"
                    icon={MapPin}
                    color="text-orange-300"
                  />
                </div>
              </section>

              <section className="grid grid-cols-2 gap-3 max-w-[620px]">
                <div className="bg-[#11151f] border border-[#1c2230] rounded-2xl p-2.5">
                  <SectionTitle icon={MapPin} title="Detected Locations" />

                  <div className="space-y-1.5 min-h-[62px]">
                    {(visibleDetectedLocations || []).length === 0 && (
                      <div className="text-xs text-slate-500">
                        No operational location detected.
                      </div>
                    )}

                    {(visibleDetectedLocations || []).slice(0, 2).map((l) => (
                      <div key={`${l.name}-${l.type}`} className="flex items-start gap-2.5">
                        <MapPin
                          size={15}
                          className={`${l.color || "text-orange-400"} mt-0.5 shrink-0`}
                        />
                        <div className="min-w-0">
                          <div className="text-xs text-white font-semibold truncate">
                            {l.name}
                          </div>
                          <div className="text-[10px] text-slate-500 mt-0.5">
                            {l.type || "Location"}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>

                  <button
                    onClick={() => setMapModal(true)}
                    className="mt-2 w-full flex items-center justify-center gap-2 text-[11px] text-slate-300 border border-[#262c3a] bg-[#1a1f29] rounded-xl py-1.5 hover:border-purple-500"
                  >
                    <MapIcon size={13} /> View Layer 9 Real Map
                  </button>
                </div>

                <div className="bg-[#11151f] border border-[#1c2230] rounded-2xl p-2.5">
                  <SectionTitle icon={Building2} title="Detected Entities" />

                  <div className="space-y-1.5 min-h-[62px]">
                    {(result.detected_entities || []).length === 0 && (
                      <div className="text-xs text-slate-500">
                        No actor/entity detected.
                      </div>
                    )}

                    {(result.detected_entities || []).slice(0, 2).map((e) => (
                      <div key={`${e.name}-${e.type}`} className="flex items-start gap-2.5">
                        <Building2
                          size={15}
                          className={`${e.color || "text-teal-400"} mt-0.5 shrink-0`}
                        />
                        <div>
                          <div className="text-xs text-white font-semibold">
                            {e.name}
                          </div>
                          <div className="text-[10px] text-slate-500 mt-0.5">
                            {e.type}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>

                  <button
                    onClick={() => setEntitiesModal(true)}
                    className="mt-2 w-full flex items-center justify-center gap-2 text-[11px] text-slate-300 border border-[#262c3a] bg-[#1a1f29] rounded-xl py-1.5 hover:border-purple-500"
                  >
                    <Eye size={13} /> Show All
                  </button>
                </div>
              </section>

              <section className="bg-[#11151f] border border-[#1c2230] rounded-2xl p-4">
                <div className="flex items-start justify-between gap-3">
                  <SectionTitle icon={Sparkles} title="AI Summary" />

                  <button
                    onClick={() => setShowExplanationInline((prev) => !prev)}
                    className="text-[11px] text-purple-300 border border-purple-500/30 bg-purple-500/10 rounded-xl px-3 py-1.5 hover:bg-purple-500/15 shrink-0"
                  >
                    {showExplanationInline ? "Hide explanation" : "Show explanation"}
                  </button>
                </div>

                <p
                  dir={result.display_language === "ar" ? "rtl" : "ltr"}
                  className={`text-xs text-slate-300 leading-6 ${
                    result.display_language === "ar" ? "text-right" : "text-left"
                  }`}
                >
                  {result.ai_summary}
                </p>

                <div className="flex flex-wrap gap-1.5 mt-3">
                  {(result.ai_tags || []).slice(0, 6).map((t) => (
                    <span
                      key={t}
                      className="text-[10px] text-slate-300 bg-[#1a1f29] border border-[#262c3a] rounded-full px-2 py-0.5"
                    >
                      {t}
                    </span>
                  ))}
                </div>

                {showExplanationInline && (
                  <div className="mt-4 grid grid-cols-1 lg:grid-cols-2 gap-3">
                    <div className="bg-[#0d1017] border border-[#263044] rounded-xl p-3">
                      <div className="text-[11px] text-slate-500 mb-2 uppercase tracking-wide">
                        Matched Keywords
                      </div>

                      <div className="flex flex-wrap gap-1.5">
                        {(result?.matched_keywords || []).length === 0 && (
                          <span className="text-xs text-slate-500">
                            No direct keyword matched.
                          </span>
                        )}

                        {(result?.matched_keywords || []).map((k) => (
                          <span
                            key={k}
                            dir={isArabic(k) ? "rtl" : "ltr"}
                            className="text-[11px] text-slate-200 bg-[#1a1f29] border border-[#262c3a] rounded-full px-2 py-0.5"
                          >
                            {k}
                          </span>
                        ))}
                      </div>
                    </div>

                    <div className="bg-[#0d1017] border border-[#263044] rounded-xl p-3">
                      <div className="text-[11px] text-slate-500 mb-2 uppercase tracking-wide">
                        Semantic Signals
                      </div>

                      <div className="flex flex-wrap gap-1.5">
                        {(result?.semantic_signals || []).length === 0 && (
                          <span className="text-xs text-slate-500">
                            No semantic signal available.
                          </span>
                        )}

                        {(result?.semantic_signals || []).map((s) => (
                          <span
                            key={s}
                            className="text-[11px] text-slate-200 bg-[#1a1f29] border border-[#262c3a] rounded-full px-2 py-0.5"
                          >
                            {s}
                          </span>
                        ))}
                      </div>
                    </div>

                    <div className="bg-[#0d1017] border border-[#263044] rounded-xl p-3 lg:col-span-2">
                      <div className="text-[11px] text-slate-500 mb-2 uppercase tracking-wide">
                        Backend Method
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                        {Object.entries(result?.method || {}).map(([k, v]) => (
                          <DetailRow
                            key={k}
                            label={k}
                            value={displayMethodValue(k, v)}
                          />
                        ))}
                      </div>
                    </div>
                  </div>
                )}
              </section>

              <section className="bg-[#11151f] border border-[#1c2230] rounded-2xl p-4">
                <SectionTitle
                  icon={FileText}
                  title={`Source Evidence (${result.source_evidence?.length || 0})`}
                  subtitle={`${sourceCounts.telegram} Telegram • ${sourceCounts.news} News • ${sourceCounts.whatsapp} WhatsApp`}
                />

                <div className="grid grid-cols-2 xl:grid-cols-3 gap-3">
                  {(result.source_evidence || []).slice(0, 6).map((s) => (
                    <button
                      key={`${s.id}-${s.title}`}
                      onClick={() => setSourceModal(s)}
                      className="text-left bg-[#0d1017] border border-[#262c3a] hover:border-purple-500 rounded-2xl p-3 min-h-[160px] flex flex-col transition"
                    >
                      <div className="flex items-center justify-between mb-2">
                        <div className="flex items-center gap-2">
                          <SourceIcon iconType={s.iconType} />
                          <span className="text-[11px] text-slate-400">
                            {s.type}
                          </span>
                        </div>

                        <span className="text-[10px] text-slate-500">
                          {s.language}
                        </span>
                      </div>

                      <div
                        dir={isArabic(s.title) ? "rtl" : "ltr"}
                        className={`text-sm text-white font-bold leading-snug truncate ${
                          isArabic(s.title) ? "text-right" : "text-left"
                        }`}
                      >
                        {s.title}
                      </div>

                      <div
                        dir={isArabic(s.body) ? "rtl" : "ltr"}
                        className={`text-xs text-slate-400 mt-2 leading-5 flex-1 overflow-hidden ${
                          isArabic(s.body) ? "text-right" : "text-left"
                        }`}
                        style={{
                          display: "-webkit-box",
                          WebkitLineClamp: 3,
                          WebkitBoxOrient: "vertical",
                        }}
                      >
                        {s.body}
                      </div>

                      <div className="flex items-center justify-between mt-2">
                        <span className="text-[10px] text-slate-500">
                          {s.sub}
                        </span>
                        <span className="text-[10px] text-purple-300">
                          View
                        </span>
                      </div>
                    </button>
                  ))}
                </div>

                {(result.source_evidence || []).length > 6 && (
                  <button
                    onClick={() => setTopMatchesModal(true)}
                    className="mt-3 w-full text-xs text-purple-300 border border-purple-500/30 bg-purple-500/10 rounded-xl py-2 hover:bg-purple-500/15"
                  >
                    View all evidence and top matches
                  </button>
                )}
              </section>
            </>
          )}
        </main>

        {/* RIGHT SIDEBAR */}
        <aside className="space-y-4">
          <div className="bg-[#11151f] border border-[#1c2230] rounded-2xl p-4">
            <SectionTitle
              icon={Search}
              title="Similar Incidents"
              subtitle="Retrieved operational matches"
            />

            <div className="space-y-3">
              {(result?.similar_incidents || []).length === 0 && (
                <div className="text-xs text-slate-500">
                  Search to show similar incidents.
                </div>
              )}

              {(result?.similar_incidents || []).slice(0, 5).map((item) => (
                <button
                  key={item.title}
                  onClick={() => runSimilarIncident(item)}
                  className="w-full text-left bg-[#0d1017] border border-[#262c3a] hover:border-purple-500 rounded-xl p-3"
                >
                  <div className="flex justify-between items-center gap-3">
                    <span className="text-sm text-white font-semibold">
                      {item.title}
                    </span>

                    <span className="text-xs text-purple-300 font-bold shrink-0">
                      {item.similarity}
                    </span>
                  </div>

                  <div className="text-[11px] text-slate-500 mt-1">
                    {fmt(item.count)} matching candidates
                  </div>
                </button>
              ))}
            </div>
          </div>

          <div className="bg-[#11151f] border border-[#1c2230] rounded-2xl p-4">
  <SectionTitle
    icon={ShieldCheck}
    title="ML Backend Used"
    subtitle="Full operational intelligence pipeline"
  />

  <div className="space-y-2">
    {[
      [
        "Controller",
        result?.method?.Controller ||
          "Layer 12 Operational Intelligence Assistant",
      ],
      [
        "Validation",
        result?.method?.Validation ||
          "Layer 1.5 Incident Verification",
      ],
      [
        "Classification",
        result?.method?.Classification ||
          `Layer 2 / Layer 4.1 ${
            investigation?.classification_label
              ? `• ${investigation.classification_label}`
              : ""
          }`,
      ],
      [
        "Threat",
        result?.method?.Threat ||
          `Layer 6 Threat Intelligence ${
            investigation?.threat_label
              ? `• ${investigation.threat_label}`
              : ""
          }`,
      ],
      [
        "Location",
        result?.method?.Location ||
          `Layer 8 Geographic Intelligence ${
            investigation?.location_name
              ? `• ${investigation.location_name}`
              : ""
          }`,
      ],
      [
        "Events",
        result?.method?.Events ||
          `Layer 9 Event Fusion ${
            investigation?.reports_count
              ? `• ${investigation.reports_count} reports`
              : ""
          }`,
      ],
      [
        "Multilingual",
        result?.method?.Multilingual ||
          "Layer 10 Report Templates",
      ],
      [
        "Retrieval",
        result?.method?.Retrieval ||
          "Layer 11 / Layer 12 Semantic + Hybrid Retrieval",
      ],
      [
        "Evidence Gate",
        result?.method?.EvidenceGate ||
          "Rule-based Filter + Optional Layer 1.5",
      ],
      [
        "Keywords",
        result?.method?.Keywords ||
          "Multilingual Incident Keyword Files",
      ],
    ].map(([k, v]) => (
      <div key={k} className="flex justify-between gap-3 text-xs">
        <span className="text-slate-500 shrink-0">{k}</span>

        <span className="text-slate-200 text-right font-semibold leading-5">
          {displayMethodValue(k, v)}
        </span>
      </div>
    ))}
  </div>
</div>

          <div className="bg-[#11151f] border border-[#1c2230] rounded-2xl p-4">
            <SectionTitle
              icon={Radar}
              title="Classification Path"
              subtitle="Layer 1 → Layer 12 decision flow"
            />

            <div className="space-y-2">
              {(result?.classification_path || []).map((c, i) => (
                <div key={`${c.level}-${c.label}`} className="flex items-center gap-2">
                  <div
                    className={`rounded-xl px-3 py-2 text-center flex-1 ${
                      c.active
                        ? "bg-purple-600 text-white"
                        : "bg-[#1a1f29] border border-[#262c3a] text-slate-300"
                    }`}
                  >
                    <div className="text-[10px] opacity-80">{c.level}</div>
                    <div className="text-xs font-semibold mt-0.5">{c.label}</div>
                  </div>

                  {i < (result?.classification_path || []).length - 1 && (
                    <ArrowRight size={13} className="text-slate-600" />
                  )}
                </div>
              ))}

              {!result && (
                <div className="text-xs text-slate-500 leading-5">
                  Search first to show the classification route used by the assistant.
                </div>
              )}
            </div>
          </div>


        </aside>
      </div>

      {showFilters && (
        <FilterModal
          filters={filters}
          setFilters={setFilters}
          onClose={() => setShowFilters(false)}
          onApply={(newFilters) => {
            if (query.trim()) {
              runSearch(query, newFilters);
            }
          }}
        />
      )}

      {mapModal && (
        <Modal
          title="Operational Locations Map"
          subtitle="Real OpenStreetMap view using coordinates from Layer 8, Layer 9, and the unified database."
          onClose={() => setMapModal(false)}
          wide
          bodyScrollable={false}
          bodyClassName="h-[calc(88vh-78px)] min-h-[420px]"
        >
          <div className="grid grid-cols-[1.5fr_0.9fr] gap-4 h-full overflow-hidden">
            <RealIncidentMap
              points={allOperationalMapPoints}
              height="100%"
              emptyLabel="No valid coordinates are available for this investigation."
            />

            <div className="space-y-3 h-full overflow-y-auto pr-1">
              <div className="bg-[#11151f] border border-[#263044] rounded-xl p-3">
                <div className="text-sm text-white font-bold mb-2">
                  Layer 9 Operational Cluster
                </div>
                <div className="text-xs text-slate-400 leading-5">
                  This real map combines Layer 9 fused event coordinates with the
                  detected Layer 8 / unified incident locations. The goal is to show
                  the final operational result in one map instead of separating the
                  process into two different maps.
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2">
                <InfoCard
                  title="Events"
                  value={fmt(result?.cluster?.incidents || 0)}
                  subtitle="Layer 9"
                  color="text-purple-300"
                  compact
                />

                <InfoCard
                  title="Reports"
                  value={fmt(result?.cluster?.reports || 0)}
                  subtitle="Fused"
                  color="text-blue-300"
                  compact
                />

                <InfoCard
                  title="Sources"
                  value={fmt(result?.cluster?.sources || 0)}
                  subtitle="Confirmed"
                  color="text-emerald-300"
                  compact
                />
              </div>

              {allOperationalMapPoints.length === 0 && (
                <div className="bg-[#11151f] border border-[#263044] rounded-xl p-3 text-xs text-slate-500">
                  No valid coordinate point was found.
                </div>
              )}

              {allOperationalMapPoints.map((p) => (
                <div
                  key={p.id}
                  className="bg-[#11151f] border border-[#263044] rounded-xl p-3"
                >
                  <DetailRow label="Location" value={p.name} />
                  <DetailRow label="Raw Name" value={p.rawName} />
                  <DetailRow label="Reports" value={fmt(p.reports)} />
                  <DetailRow label="Sources" value={fmt(p.sources)} />
                  <DetailRow label="Latitude" value={p.latitude?.toFixed(6)} />
                  <DetailRow label="Longitude" value={p.longitude?.toFixed(6)} />
                </div>
              ))}
            </div>
          </div>
        </Modal>
      )}

      {entitiesModal && (
        <Modal
          title="Detected Entities"
          subtitle="Actors and operational entities detected from the query and database tags."
          onClose={() => setEntitiesModal(false)}
        >
          <div className="space-y-3">
            {(result?.detected_entities || []).length === 0 && (
              <p className="text-sm text-slate-500">No entities were detected.</p>
            )}

            {(result?.detected_entities || []).map((e) => (
              <div
                key={`${e.name}-${e.type}`}
                className="bg-[#11151f] border border-[#263044] rounded-xl p-3"
              >
                <DetailRow label="Entity" value={e.name} />
                <DetailRow label="Type" value={e.type} />
              </div>
            ))}
          </div>
        </Modal>
      )}

      {sourceModal && (
        <Modal
          title="Source Evidence Details"
          subtitle="Full preview of the selected evidence item."
          onClose={() => setSourceModal(null)}
          wide
        >
          <div className="bg-[#11151f] border border-[#263044] rounded-xl p-4">
            <div className="flex items-center gap-2 mb-3">
              <SourceIcon iconType={sourceModal.iconType} size={17} />
              <span className="text-sm text-slate-300">{sourceModal.type}</span>
            </div>

            <DetailRow label="Source" value={sourceModal.title} />
            <DetailRow label="Language" value={sourceModal.language} />
            <DetailRow label="Threat" value={sourceModal.threat_level} />
            <DetailRow label="Location" value={sourceModal.location_name} />
            <DetailRow label="Date" value={sourceModal.sub} />

            <div className="mt-4">
              <div className="text-xs text-slate-500 mb-2">TEXT PREVIEW</div>
              <p
                dir={isArabic(sourceModal.body) ? "rtl" : "ltr"}
                className={`text-sm text-slate-300 leading-7 bg-[#0b0e14] border border-[#263044] rounded-xl p-3 ${
                  isArabic(sourceModal.body) ? "text-right" : "text-left"
                }`}
              >
                {sourceModal.body}
              </p>
            </div>
          </div>
        </Modal>
      )}

      {topMatchesModal && (
        <Modal
          title="Top Matches and Evidence"
          subtitle="Top retrieved operational incidents used by the backend."
          onClose={() => setTopMatchesModal(false)}
          wide
        >
          <div className="space-y-3">
            {(result?.top_matches || []).map((m) => (
              <div
                key={m.id}
                className="bg-[#11151f] border border-[#263044] rounded-xl p-4"
              >
                <div className="grid grid-cols-4 gap-3 mb-3">
                  <DetailRow label="ID" value={m.id} />
                  <DetailRow
                    label="Category"
                    value={m.incident_subcategory_label || m.incident_subcategory}
                  />
                  <DetailRow label="Threat" value={m.threat_level} />
                  <DetailRow label="Score" value={m.score} />
                </div>

                <p
                  dir={isArabic(m.text_preview) ? "rtl" : "ltr"}
                  className={`text-sm text-slate-300 leading-7 ${
                    isArabic(m.text_preview) ? "text-right" : "text-left"
                  }`}
                >
                  {m.text_preview}
                </p>
              </div>
            ))}
          </div>
        </Modal>
      )}

    </div>
  );
}