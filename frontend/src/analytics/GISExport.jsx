import { useState, useEffect, useCallback } from "react";

const API_BASE = "http://localhost:5000/api/analytics";

const isoDate = (d) => d?.toISOString().slice(0, 10) ?? "";

const fmtDisplay = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
};

const fmtDateTimeLocal = (iso) => {
  if (!iso) return "—";
  return `${iso} 00:00`;
};

const getDownloadFilename = (resp, fallback) => {
  const disposition = resp.headers.get("Content-Disposition") || "";
  const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
  const normalMatch = disposition.match(/filename="?([^"]+)"?/i);
  if (utf8Match?.[1]) return decodeURIComponent(utf8Match[1]);
  if (normalMatch?.[1]) return normalMatch[1];
  return fallback;
};
function getAuthToken() {
  return localStorage.getItem("cnrs_auth_token") || "";
}

function authJsonHeaders() {
  const token = getAuthToken();

  return {
    "Content-Type": "application/json",
    ...(token
      ? {
          Authorization: `Bearer ${token}`,
        }
      : {}),
  };
}
// ── Data mode definitions ────────────────────────────────────────────────────
const DATA_MODES = [
  {
    id: "realdata",
    icon: "📋",
    label: "Real Data",
    badge: "Incidents only",
    badgeColor: "bg-blue-900/50 text-blue-300",
    desc: "Incident records from the unified dataset — all fields except news text.",
  },
  {
    id: "realdata_text",
    icon: "📰",
    label: "Real Data + News Text",
    badge: "Includes article",
    badgeColor: "bg-teal-900/50 text-teal-300",
    desc: "Same as Real Data but also includes the original news article text.",
  },
  {
    id: "layer9",
    icon: "🧠",
    label: "Layer 9 (ML Events)",
    badge: "AI-fused",
    badgeColor: "bg-purple-900/50 text-purple-300",
    desc: "Machine-learning fused events with summaries (AR / EN / master) from Layer 9.",
  },
  {
    id: "both",
    icon: "🔀",
    label: "Both (Merged)",
    badge: "Wide table",
    badgeColor: "bg-amber-900/50 text-amber-300",
    desc: "Real Data columns + Layer 9 columns side-by-side in one table. CSV uses a single wide sheet; SHP exports two separate layers in one ZIP.",
  },
];

// ── Small UI components ──────────────────────────────────────────────────────

function Spinner() {
  return (
    <div className="flex items-center justify-center py-4">
      <div className="w-5 h-5 border-2 border-slate-600 border-t-violet-400 rounded-full animate-spin" />
    </div>
  );
}

function Checkbox({ checked, onChange }) {
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={checked}
      onClick={(e) => {
        e.stopPropagation();
        onChange();
      }}
      className={`w-4 h-4 rounded flex-shrink-0 flex items-center justify-center border transition-colors ${
        checked
          ? "bg-violet-600 border-violet-600"
          : "bg-transparent border-slate-600"
      }`}
    >
      {checked && (
        <span className="text-white text-xs font-bold leading-none">✓</span>
      )}
    </button>
  );
}

function DatePickerOverlay({ label, value, onChange, onClose }) {
  const [local, setLocal] = useState(value || "");
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60"
      onClick={onClose}
    >
      <div
        className="bg-[#1a1f29] border border-slate-700 rounded-xl p-5 w-72 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="text-xs font-semibold text-violet-400 mb-3">{label}</div>
        <input
          type="date"
          value={local}
          onChange={(e) => setLocal(e.target.value)}
          className="w-full bg-slate-900 border border-slate-700 text-slate-200 text-xs rounded-lg px-3 py-2 outline-none focus:border-violet-500 mb-4"
        />
        <div className="flex gap-2 justify-end">
          <button
            onClick={onClose}
            className="text-xs text-slate-400 hover:text-white px-3 py-1"
          >
            Cancel
          </button>
          <button
            onClick={() => {
              if (local) onChange(local);
              onClose();
            }}
            className="text-xs bg-violet-700 hover:bg-violet-600 text-white px-3 py-1 rounded-lg"
          >
            Apply
          </button>
        </div>
      </div>
    </div>
  );
}

// ── Main component ───────────────────────────────────────────────────────────

export default function GISExport() {
  // Meta from server
  const [incidentTypes, setIncidentTypes]   = useState([]);
  const [sourceList, setSourceList]         = useState([]);
  const [exportOptions, setExportOptions]   = useState([]);
  const [layer9Available, setLayer9Available] = useState(false);
  const [metaLoading, setMetaLoading]       = useState(true);

  // Filters
  const [selectedTypes, setSelectedTypes]       = useState([]);
  const [selectedSources, setSelectedSources]   = useState([]);
  const [selectedLanguages, setSelectedLanguages] = useState(["ar", "en", "fr"]);
  const [availableLanguages, setAvailableLanguages] = useState({
    ar: 1,
    en: 1,
    fr: 1,
  });
  // Data mode: "realdata" | "realdata_text" | "layer9" | "both"
  const [dataMode, setDataMode] = useState("realdata");

  // Export format: "csv" | "shp"
  const [exportFormat, setExportFormat] = useState("csv");

  // Additional options
  const [options, setOptions] = useState({
    geometry:   true,
    source:     true,
    confidence: true,
    compress:   false,
  });

  // Date range
  const [startDate, setStartDate]       = useState("");
  const [endDate, setEndDate]           = useState("");
  const [activeRange, setActiveRange]   = useState("30days");
  const [latestDate, setLatestDate]     = useState(null);

  const [showFromPicker, setShowFromPicker]     = useState(false);
  const [showToPicker, setShowToPicker]         = useState(false);
  const [showCustomRange, setShowCustomRange]   = useState(false);

  // Estimate
  const [estimate, setEstimate]   = useState({ records: 0, estimated_size_mb: 0 });
  const [estimating, setEstimating] = useState(false);

  // Download state
  const [downloading, setDownloading]     = useState(false);
  const [downloadError, setDownloadError] = useState("");

  // ── Fetch metadata ─────────────────────────────────────────────────────────
  useEffect(() => {
    setMetaLoading(true);
    setDownloadError("");

    fetch(`${API_BASE}/gis-export`)
      .then((r) => {
        if (!r.ok) throw new Error(`Server error ${r.status}`);
        return r.json();
      })
      .then((d) => {
        const apiTypes   = d.incidentTypes   ?? [];
        const apiSources = d.sources         ?? [];
        const apiOptions = d.exportOptions   ?? [];

        setIncidentTypes(apiTypes);
        setSourceList(apiSources);
        setExportOptions(apiOptions);
        setLayer9Available(d.layer9_available ?? false);

        setSelectedTypes(apiTypes.map((t) => t.id));
        setSelectedSources(apiSources.map((s) => s.id));

        if (d.latest_date) {
          setLatestDate(d.latest_date);
          const end   = new Date(d.latest_date);
          const start = new Date(d.latest_date);
          start.setDate(end.getDate() - 30);
          setEndDate(isoDate(end));
          setStartDate(isoDate(start));
        }

        setMetaLoading(false);
      })
      .catch(() => {
        setDownloadError("Could not load GIS export metadata.");
        setMetaLoading(false);
      });
  }, []);

  // ── Date range presets ─────────────────────────────────────────────────────
  const applyRange = useCallback(
    (range) => {
      if (!latestDate) return;
      setActiveRange(range);
      const end   = new Date(latestDate);
      const start = new Date(latestDate);
      if (range === "24h")    start.setDate(end.getDate() - 1);
      if (range === "7days")  start.setDate(end.getDate() - 7);
      if (range === "30days") start.setDate(end.getDate() - 30);
      setEndDate(isoDate(end));
      setStartDate(isoDate(start));
    },
    [latestDate]
  );

  // ── Toggle helpers ─────────────────────────────────────────────────────────
  const toggleType   = (id)   => setSelectedTypes((p)   => p.includes(id)   ? p.filter((x) => x !== id)   : [...p, id]);
  const toggleSource = (id)   => setSelectedSources((p) => p.includes(id)   ? p.filter((x) => x !== id)   : [...p, id]);
const toggleLang = (lang) => {
  if ((availableLanguages[lang] ?? 0) === 0) return;

  setSelectedLanguages((p) =>
    p.includes(lang)
      ? p.filter((x) => x !== lang)
      : [...p, lang]
  );
};
  const toggleOption = (key)  => setOptions((p) => ({ ...p, [key]: !p[key] }));

  // ── Payload builder ────────────────────────────────────────────────────────
  const buildPayload = () => ({
    incident_types: selectedTypes,
    sources:        selectedSources,
    languages:      selectedLanguages,
    start_date:     startDate,
    end_date:       endDate,
    export_format:  exportFormat,
    data_mode:      dataMode,
    options,
  });
  const buildFilenamePreview = () => {
    const typePart =
      selectedTypes.length === 1
        ? selectedTypes[0].replace(/[^A-Za-z0-9]/g, "-").toUpperCase()
        : selectedTypes.length > 1
        ? `${selectedTypes.length}TYPES`
        : "ALLTYPES";

    const sourcePart =
      selectedSources.length === 1
        ? selectedSources[0].replace(/[^A-Za-z0-9]/g, "-").toUpperCase().slice(0, 30)
        : selectedSources.length > 1
        ? `${selectedSources.length}SRC`
        : "ALLSRC";

    const langPart =
      selectedLanguages.length > 0
        ? [...selectedLanguages].sort().map((x) => x.toUpperCase()).join("-")
        : "ALLLANG";

    const modePart =
      dataMode === "realdata"
        ? "RealData"
        : dataMode === "realdata_text"
        ? "RealData-Text"
        : dataMode === "layer9"
        ? "Layer9"
        : "Both";

    const ext = options.compress || exportFormat === "shp" ? "zip" : exportFormat;

    return `cnrs_${startDate.replace(/-/g, "")}_${endDate.replace(/-/g, "")}_${typePart}_${sourcePart}_${langPart}_${modePart}.${ext}`;
  };
  // ── Estimate fetch ─────────────────────────────────────────────────────────
  useEffect(() => {
    if (!startDate || !endDate || selectedTypes.length === 0) {
      setEstimate({ records: 0, estimated_size_mb: 0 });
      return;
    }

    const controller = new AbortController();
    setEstimating(true);

    fetch(`${API_BASE}/gis-export/estimate`, {
      method:  "POST",
      headers: { "Content-Type": "application/json" },
      signal:  controller.signal,
      body:    JSON.stringify(buildPayload()),
    })
      .then((r) => r.json())
      .then((d) => {
        setEstimate({
          records:          d.records          ?? 0,
          estimated_size_mb: d.estimated_size_mb ?? 0,
        });
        setEstimating(false);
      })
      .catch(() => setEstimating(false));

    return () => controller.abort();
  }, [
    selectedTypes, selectedSources, selectedLanguages,
    startDate, endDate, exportFormat, dataMode, options,
  ]);
  useEffect(() => {
    if (!startDate || !endDate || selectedTypes.length === 0) {
      setAvailableLanguages({ ar: 0, en: 0, fr: 0 });
      setSelectedLanguages([]);
      return;
    }

    const controller = new AbortController();

    fetch(`${API_BASE}/gis-export/languages`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: controller.signal,
      body: JSON.stringify({
        incident_types: selectedTypes,
        sources: selectedSources,
        start_date: startDate,
        end_date: endDate,
        data_mode: dataMode,
        options,
      }),
    })
      .then((r) => r.json())
      .then((d) => {
        const available = d.available_languages ?? { ar: 0, en: 0, fr: 0 };

        setAvailableLanguages(available);

        setSelectedLanguages((prev) =>
          prev.filter((lang) => (available[lang] ?? 0) > 0)
        );
      })
      .catch(() => {
        setAvailableLanguages({
          ar: 1,
          en: 1,
          fr: 1,
        });
      });

    return () => controller.abort();
  }, [
    selectedTypes,
    selectedSources,
    startDate,
    endDate,
    dataMode,
  ]);
  // ── Download handler ───────────────────────────────────────────────────────
const handleDownload = async () => {
  if (downloading) return;

  setDownloading(true);
  setDownloadError("");

  const endpoint =
    exportFormat === "csv"
      ? `${API_BASE}/gis-export/download/csv`
      : `${API_BASE}/gis-export/download/shp`;

  const payload = buildPayload();

  try {
    const resp = await fetch(endpoint, {
      method: "POST",
      headers: authJsonHeaders(),
      body: JSON.stringify(payload),
    });

    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));

      if (err.authorization_required) {
        setDownloadError(
          "Download request sent to Level 1 for authorization. You will receive a bell notification when it is approved or denied."
        );

        window.dispatchEvent(new Event("cnrs-notifications-refresh"));

        setDownloading(false);
        return;
      }

      setDownloadError(err.error || "Export failed. Try again.");
      setDownloading(false);
      return;
    }

    const fallback = buildFilenamePreview();
    const filename = getDownloadFilename(resp, fallback);

    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");

    a.href = url;
    a.download = filename;

    document.body.appendChild(a);
    a.click();
    a.remove();

    URL.revokeObjectURL(url);

    setDownloadError("");
    window.dispatchEvent(new Event("cnrs-notifications-refresh"));
  } catch {
    setDownloadError("Network error. Check your connection.");
  }

  setDownloading(false);
};

  // ── Derived display values ─────────────────────────────────────────────────
  const fmt = (n) => (n ?? 0).toLocaleString();

  const summaryTimeRange =
    startDate && endDate
      ? `${fmtDisplay(startDate)} – ${fmtDisplay(endDate)}`
      : "—";

  const languageLabel =
    selectedLanguages.length === 0
      ? "None"
      : selectedLanguages.map((x) => x.toUpperCase()).join(", ");
  
  const activeModeObj = DATA_MODES.find((m) => m.id === dataMode);

  // ── Layer9 warning when unavailable ───────────────────────────────────────
  const layer9WarnNeeded =
    !layer9Available && (dataMode === "layer9" || dataMode === "both");

const canDownload =
  !downloading &&
  selectedTypes.length > 0 &&
  selectedLanguages.length > 0 &&
  !!startDate &&
  !!endDate &&
  !layer9WarnNeeded;

  // ── Render ─────────────────────────────────────────────────────────────────
  return (
    <div className="bg-[#0b0e14] text-slate-200 text-xs flex flex-col">
      <div className="flex">
        <main className="flex flex-col p-3 gap-2">

          {/* Header */}
          <div className="flex items-center justify-between shrink-0">
            <div>
              <h1 className="text-xl font-bold tracking-wide">GIS DATA EXPORT</h1>
              <p className="text-slate-500 text-xs mt-0.5">
                Export incident data for ArcGIS, QGIS and other geospatial platforms.
              </p>
            </div>
          </div>

          <div className="flex-1 flex flex-col gap-3">

            {/* ── Row 1: Incident Type · Time Range · Sources ────────────── */}
            <div className="grid grid-cols-3 gap-4">

              {/* 1. Incident Type */}
              <div>
                <div className="text-xs font-semibold text-violet-400 uppercase tracking-widest mb-1">
                  1. Incident Type
                </div>
                <p className="text-xs text-slate-500 mb-2">Select one or more incident types</p>

                {metaLoading ? (
                  <Spinner />
                ) : (
                  <>
                    <div
                      className="flex flex-col gap-1 max-h-44 overflow-y-auto pr-1"
                      style={{ scrollbarWidth: "thin", scrollbarColor: "#3b3f50 transparent" }}
                    >
                      {incidentTypes.map((t) => (
                        <div
                          key={t.id}
                          onClick={() => toggleType(t.id)}
                          className="flex items-center gap-2 cursor-pointer group"
                        >
                          <Checkbox
                            checked={selectedTypes.includes(t.id)}
                            onChange={() => toggleType(t.id)}
                          />
                          <span
                            className={`text-[11px] flex-1 truncate ${
                              selectedTypes.includes(t.id) ? "text-slate-100" : "text-slate-400"
                            }`}
                            title={t.label}
                          >
                            {t.label}
                          </span>
                          <span
                            className={`text-xs font-semibold px-2 py-0.5 rounded ${t.color} text-white shrink-0`}
                          >
                            {fmt(t.count)}
                          </span>
                        </div>
                      ))}
                    </div>
                    <div className="flex items-center justify-between mt-2">
                      <span className="text-xs text-violet-400 font-semibold">
                        {selectedTypes.length} selected
                      </span>
                      <div className="flex gap-2">
                        <button
                          onClick={() => setSelectedTypes(incidentTypes.map((t) => t.id))}
                          className="text-xs text-slate-500 hover:text-slate-300"
                        >
                          Select all
                        </button>
                        <button
                          onClick={() => setSelectedTypes([])}
                          className="text-xs text-slate-500 hover:text-slate-300"
                        >
                          Clear all
                        </button>
                      </div>
                    </div>
                  </>
                )}
              </div>

              {/* 2. Time Range */}
              <div>
                <div className="text-xs font-semibold text-violet-400 uppercase tracking-widest mb-1">
                  2. Time Range
                </div>
                <p className="text-xs text-slate-500 mb-2">Select time range for the data</p>

                <div className="flex flex-col gap-2">
                  <div>
                    <label className="text-xs text-slate-500 block mb-1">From</label>
                    <button
                      onClick={() => setShowFromPicker(true)}
                      className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 flex items-center justify-between hover:border-slate-500 transition"
                    >
                      <span className="text-[11px] text-slate-200">{fmtDateTimeLocal(startDate)}</span>
                      <span className="text-slate-500 text-[12px]">📅</span>
                    </button>
                  </div>
                  <div>
                    <label className="text-xs text-slate-500 block mb-1">To</label>
                    <button
                      onClick={() => setShowToPicker(true)}
                      className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 flex items-center justify-between hover:border-slate-500 transition"
                    >
                      <span className="text-[11px] text-slate-200">{fmtDateTimeLocal(endDate)}</span>
                      <span className="text-slate-500 text-[12px]">📅</span>
                    </button>
                  </div>
                  <div className="grid grid-cols-3 gap-1.5">
                    {[["24h", "Last 24h"], ["7days", "Last 7 Days"], ["30days", "Last 30 Days"]].map(
                      ([key, label]) => (
                        <button
                          key={key}
                          onClick={() => applyRange(key)}
                          className={`py-1.5 rounded-lg text-xs font-medium transition ${
                            activeRange === key
                              ? "bg-violet-700 text-white"
                              : "bg-slate-800 text-slate-400 hover:bg-slate-700 border border-slate-700"
                          }`}
                        >
                          {label}
                        </button>
                      )
                    )}
                  </div>
                  <button
                    onClick={() => setShowCustomRange(true)}
                    className="w-full flex items-center justify-center gap-2 bg-slate-900 border border-slate-700 rounded-lg py-2 text-[11px] text-slate-400 hover:bg-slate-800 transition"
                  >
                    Custom Range 📅
                  </button>
                </div>
              </div>

              {/* 3. Sources */}
              <div>
                <div className="text-xs font-semibold text-violet-400 uppercase tracking-widest mb-1">
                  3. Source(s)
                </div>
                <p className="text-xs text-slate-500 mb-2">Select one or more data sources</p>

                {metaLoading ? (
                  <Spinner />
                ) : (
                  <>
                    <div
                      className="flex flex-col gap-2 max-h-44 overflow-y-auto pr-1"
                      style={{ scrollbarWidth: "thin", scrollbarColor: "#3b3f50 transparent" }}
                    >
                      {sourceList.map((s) => (
                        <div
                          key={s.id}
                          onClick={() => toggleSource(s.id)}
                          className="flex items-center gap-2 cursor-pointer"
                        >
                          <Checkbox
                            checked={selectedSources.includes(s.id)}
                            onChange={() => toggleSource(s.id)}
                          />
                          <span className="text-base shrink-0">{s.icon}</span>
                          <span
                            className={`flex-1 text-[11px] truncate ${
                              selectedSources.includes(s.id) ? "text-slate-200" : "text-slate-400"
                            }`}
                            title={s.label}
                          >
                            {s.label}
                          </span>
                          <span className={`text-[11px] font-semibold shrink-0 ${s.color}`}>
                            {fmt(s.count)}
                          </span>
                        </div>
                      ))}
                    </div>
                    <div className="flex items-center justify-between mt-2">
                      <span className="text-xs text-violet-400 font-semibold">
                        {selectedSources.length} selected
                      </span>
                      <div className="flex gap-2">
                        <button
                          onClick={() => setSelectedSources(sourceList.map((s) => s.id))}
                          className="text-xs text-slate-500 hover:text-slate-300"
                        >
                          Select all
                        </button>
                        <button
                          onClick={() => setSelectedSources([])}
                          className="text-xs text-slate-500 hover:text-slate-300"
                        >
                          Clear all
                        </button>
                      </div>
                    </div>
                  </>
                )}
              </div>
            </div>

            {/* ── Row 2: Data Mode · Export Format+Options · Summary ─────── */}
            <div className="grid grid-cols-3 gap-4">

              {/* 4. Data Mode */}
              <div>
                <div className="text-xs font-semibold text-violet-400 uppercase tracking-widest mb-1">
                  4. Data Mode
                </div>
                <p className="text-xs text-slate-500 mb-2">Choose what data to export</p>

                <div className="flex flex-col gap-1.5">
                  {DATA_MODES.map((mode) => {
                    const unavailable =
                      !layer9Available &&
                      (mode.id === "layer9" || mode.id === "both");
                    return (
                      <button
                        key={mode.id}
                        disabled={unavailable}
                        onClick={() => !unavailable && setDataMode(mode.id)}
                        className={`flex items-start gap-2.5 p-2.5 rounded-xl border text-left transition ${
                          dataMode === mode.id
                            ? "border-violet-600 bg-violet-900/20"
                            : unavailable
                            ? "border-slate-800 bg-slate-900/30 opacity-40 cursor-not-allowed"
                            : "border-slate-700 bg-slate-900 hover:border-slate-600"
                        }`}
                      >
                        {/* Radio dot */}
                        <div
                          className={`mt-0.5 w-3.5 h-3.5 rounded-full border-2 flex items-center justify-center flex-shrink-0 ${
                            dataMode === mode.id ? "border-violet-500" : "border-slate-600"
                          }`}
                        >
                          {dataMode === mode.id && (
                            <div className="w-1.5 h-1.5 rounded-full bg-violet-500" />
                          )}
                        </div>

                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span className="text-base leading-none">{mode.icon}</span>
                            <span className="text-[11px] font-semibold text-slate-100">
                              {mode.label}
                            </span>
                            <span
                              className={`text-[9px] font-semibold px-1.5 py-0.5 rounded-full ${mode.badgeColor}`}
                            >
                              {mode.badge}
                            </span>
                            {unavailable && (
                              <span className="text-[9px] text-red-400">Unavailable</span>
                            )}
                          </div>
                          <p className="text-[10px] text-slate-500 mt-0.5 leading-relaxed">
                            {mode.desc}
                          </p>
                        </div>
                      </button>
                    );
                  })}
                </div>

                {layer9WarnNeeded && (
                  <p className="text-[10px] text-amber-400 mt-1.5">
                    ⚠ Layer 9 table not found on this server. Choose Real Data instead.
                  </p>
                )}
              </div>

              {/* 5. Export Format + Options + Languages */}
              <div className="flex flex-col gap-3">
                {/* Export Format */}
                <div>
                  <div className="text-xs font-semibold text-violet-400 uppercase tracking-widest mb-1">
                    5. Export Format
                  </div>
                  <p className="text-xs text-slate-500 mb-2">Choose the file format</p>

                  <div className="grid grid-cols-2 gap-2">
                    {[
                      {
                        id:   "csv",
                        icon: "📗",
                        label: "CSV",
                        desc:  "Spreadsheet — Excel, Google Sheets, etc.",
                      },
                      {
                        id:   "shp",
                        icon: "💜",
                        label: "Shapefile",
                        desc:  "ArcGIS, QGIS and other GIS tools.",
                      },
                    ].map((f) => (
                      <button
                        key={f.id}
                        onClick={() => setExportFormat(f.id)}
                        className={`flex flex-col items-start p-2.5 rounded-xl border text-left transition ${
                          exportFormat === f.id
                            ? "border-violet-600 bg-violet-900/20"
                            : "border-slate-700 bg-slate-900 hover:border-slate-600"
                        }`}
                      >
                        <div className="flex items-center gap-2 mb-1.5">
                          <div
                            className={`w-3.5 h-3.5 rounded-full border-2 flex items-center justify-center flex-shrink-0 ${
                              exportFormat === f.id ? "border-violet-500" : "border-slate-600"
                            }`}
                          >
                            {exportFormat === f.id && (
                              <div className="w-1.5 h-1.5 rounded-full bg-violet-500" />
                            )}
                          </div>
                          <span className="text-[11px] font-semibold text-slate-100">
                            {f.label}
                          </span>
                        </div>
                        <div className="flex gap-1.5 items-start">
                          <span className="text-xl flex-shrink-0">{f.icon}</span>
                          <span className="text-[10px] text-slate-400 leading-relaxed">
                            {f.desc}
                          </span>
                        </div>
                      </button>
                    ))}
                  </div>
                </div>

                {/* Export Options */}
                <div>
                  <div className="text-xs font-semibold text-violet-400 uppercase tracking-widest mb-1.5">
                    6. Export Options
                  </div>
                  <div className="flex flex-col gap-1.5">
                    {exportOptions.map((opt) => (
                      <div
                        key={opt.id}
                        onClick={() => toggleOption(opt.id)}
                        className="flex items-center gap-2 cursor-pointer"
                      >
                        <Checkbox
                          checked={!!options[opt.id]}
                          onChange={() => toggleOption(opt.id)}
                        />
                        <span
                          className={`text-[11px] ${
                            options[opt.id] ? "text-slate-200" : "text-slate-500"
                          }`}
                        >
                          {opt.label}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Languages */}
                <div>
  <div className="text-[10px] text-violet-400 mb-1 uppercase tracking-wider">
    Languages
  </div>

  <div className="flex items-center gap-4">
    {[
      { id: "ar", label: "Arabic" },
      { id: "en", label: "English" },
      { id: "fr", label: "French" },
    ].map((lang) => {
      const available = (availableLanguages[lang.id] ?? 0) > 0;
      const checked = selectedLanguages.includes(lang.id);

      return (
        <div
          key={lang.id}
          onClick={() => available && toggleLang(lang.id)}
          className={`flex items-center gap-1 ${
            available ? "cursor-pointer" : "cursor-not-allowed opacity-40"
          }`}
          title={
            available
              ? `${availableLanguages[lang.id]} records available`
              : "No data available for current filters"
          }
        >
          <Checkbox
            checked={checked}
            onChange={() => available && toggleLang(lang.id)}
          />

          <span
            className={`text-[10px] ${
              checked ? "text-slate-200" : "text-slate-500"
            }`}
          >
            {lang.label}
          </span>
        </div>
      );
    })}
  </div>
</div>
              </div>

              {/* 7. Summary + Download */}
              <div className="flex flex-col gap-3">
                <div>
                  <div className="text-xs font-semibold text-violet-400 uppercase tracking-widest mb-2">
                    7. Summary
                  </div>

                  {/* Active data mode pill */}
                  {activeModeObj && (
                    <div
                      className={`inline-flex items-center gap-1.5 px-2 py-1 rounded-lg text-[10px] font-semibold mb-2 ${activeModeObj.badgeColor}`}
                    >
                      <span>{activeModeObj.icon}</span>
                      <span>{activeModeObj.label}</span>
                    </div>
                  )}

                  <div className="flex flex-col gap-1.5">
                    {[
                      {
                        label: "Incident Types",
                        value: `${selectedTypes.length} selected`,
                      },
                      { label: "Time Range",  value: summaryTimeRange },
                      {
                        label: "Sources",
                        value: `${selectedSources.length} selected`,
                      },
                      { label: "Languages",  value: languageLabel },
                      { label: "Format",     value: exportFormat.toUpperCase() },
                      {
                        label: "Est. Records",
                        value: estimating ? "Calculating…" : `~${fmt(estimate.records)}`,
                      },
                      {
                        label: "Est. Size",
                        value: estimating
                          ? "Calculating…"
                          : `~${estimate.estimated_size_mb} MB`,
                      },
                    ].map((row) => (
                      <div
                        key={row.label}
                        className="flex items-start justify-between gap-2"
                      >
                        <span className="text-[11px] text-slate-500 flex-shrink-0">
                          {row.label}
                        </span>
                        <span className="text-[11px] text-slate-200 text-right">
                          {row.value}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Filename preview */}
                {startDate && endDate && (
  <div className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2">
    <div className="text-[9px] text-slate-500 uppercase tracking-wider mb-0.5">
      Filename preview
    </div>
    <p className="text-[9px] text-slate-300 break-all leading-relaxed">
      {buildFilenamePreview()}
    </p>
  </div>
)}

                {/* Download error */}
                {downloadError && (
                  <p className="text-[10px] text-red-400">{downloadError}</p>
                )}

                {/* Download button */}
                <button
                  onClick={handleDownload}
                  disabled={!canDownload}
                  className={`w-full font-semibold text-sm rounded-xl py-3 flex items-center justify-center gap-2 transition mt-auto ${
                    !canDownload
                      ? "bg-violet-900/40 text-violet-400 cursor-not-allowed"
                      : "bg-violet-700 hover:bg-violet-600 active:scale-[0.98] text-white"
                  }`}
                >
                  {downloading ? (
                    <>
                      <div className="w-4 h-4 border-2 border-violet-300 border-t-white rounded-full animate-spin" />
                      Preparing…
                    </>
                  ) : (
                    <>
                      <span className="text-base">⬇</span>
                      Download Data
                    </>
                  )}
                </button>
              </div>
            </div>
          </div>

          {/* Footer */}
          <div className="border-t border-slate-800 px-5 py-2 text-xs text-slate-500 flex items-center justify-center gap-2 flex-shrink-0">
            🔒 All data is handled in accordance with CNRS data policies and operational security protocols.
          </div>
        </main>
      </div>

      {/* ── Date pickers ──────────────────────────────────────────────────── */}
      {showFromPicker && (
        <DatePickerOverlay
          label="Select Start Date"
          value={startDate}
          onChange={(v) => { setStartDate(v); setActiveRange(""); }}
          onClose={() => setShowFromPicker(false)}
        />
      )}

      {showToPicker && (
        <DatePickerOverlay
          label="Select End Date"
          value={endDate}
          onChange={(v) => { setEndDate(v); setActiveRange(""); }}
          onClose={() => setShowToPicker(false)}
        />
      )}

      {showCustomRange && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60"
          onClick={() => setShowCustomRange(false)}
        >
          <div
            className="bg-[#1a1f29] border border-slate-700 rounded-xl p-5 w-80 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="text-xs font-semibold text-violet-400 mb-4">
              Custom Date Range
            </div>
            <div className="flex flex-col gap-3 mb-4">
              <div>
                <label className="text-[10px] text-slate-400 block mb-1">From</label>
                <input
                  type="date"
                  defaultValue={startDate}
                  id="custom-start"
                  className="w-full bg-slate-900 border border-slate-700 text-slate-200 text-xs rounded-lg px-3 py-2 outline-none focus:border-violet-500"
                />
              </div>
              <div>
                <label className="text-[10px] text-slate-400 block mb-1">To</label>
                <input
                  type="date"
                  defaultValue={endDate}
                  id="custom-end"
                  className="w-full bg-slate-900 border border-slate-700 text-slate-200 text-xs rounded-lg px-3 py-2 outline-none focus:border-violet-500"
                />
              </div>
            </div>
            <div className="flex gap-2 justify-end">
              <button
                onClick={() => setShowCustomRange(false)}
                className="text-xs text-slate-400 hover:text-white px-3 py-1"
              >
                Cancel
              </button>
              <button
                onClick={() => {
                  const s = document.getElementById("custom-start").value;
                  const e = document.getElementById("custom-end").value;
                  if (s) setStartDate(s);
                  if (e) setEndDate(e);
                  setActiveRange("");
                  setShowCustomRange(false);
                }}
                className="text-xs bg-violet-700 hover:bg-violet-600 text-white px-3 py-1 rounded-lg"
              >
                Apply
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}