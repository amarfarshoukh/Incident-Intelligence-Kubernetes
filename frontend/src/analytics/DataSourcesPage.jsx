import { useEffect, useState, useCallback } from "react";
import {
  Database,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Search,
  ChevronDown,
  Filter,
  Eye,
  MoreVertical,
  Star,
  Globe,
  MessageCircle,
  FileText,
  CloudRain,
  Landmark,
  X,
  RefreshCw,
  ExternalLink,
  Trash2,
  Edit2,
  RotateCcw,
} from "lucide-react";

const API_BASE = "http://localhost:5000/api/analytics";

const ICON_MAP = {
  Globe,
  MessageCircle,
  FileText,
  Database,
  CloudRain,
  Landmark,
};

const CARD_ICON_MAP = {
  Database,
  CheckCircle2,
  AlertTriangle,
  XCircle,
};

const TYPE_OPTIONS = [
  "All Types",
  "News & Media",
  "Social Media",
  "Telegram",
];

const STATUS_OPTIONS = ["All Status", "Active", "Degraded", "Inactive"];

function Spinner() {
  return (
    <div className="flex items-center justify-center w-full h-full py-6">
      <div className="w-6 h-6 border-2 border-slate-600 border-t-blue-400 rounded-full animate-spin" />
    </div>
  );
}

function Stars({ n }) {
  const value = Number(n || 0);
  const full = Math.floor(value);
  const half = value % 1 !== 0;

  return (
    <div className="flex items-center gap-0.5">
      {Array.from({ length: 5 }).map((_, i) => (
        <Star
          key={i}
          size={11}
          className={
            i < full
              ? "fill-amber-400 text-amber-400"
              : i === full && half
              ? "fill-amber-400/50 text-amber-400"
              : "text-slate-600"
          }
        />
      ))}
    </div>
  );
}

function DropdownMenu({ options, value, onChange, onClose }) {
  return (
    <div className="absolute top-8 left-0 z-50 bg-[#1a1f29] border border-[#2b3444] rounded-xl shadow-2xl py-1 min-w-[160px]">
      {options.map((o) => (
        <button
          key={o}
          onClick={() => {
            onChange(o);
            onClose();
          }}
          className={`w-full text-left px-3 py-1.5 text-[10px] hover:bg-[#222836] ${
            value === o ? "text-blue-400 font-semibold" : "text-slate-300"
          }`}
        >
          {o}
        </button>
      ))}
    </div>
  );
}

function FiltersPanel({ filters, onChange, onClose }) {
  const [local, setLocal] = useState(filters);

  return (
    <div className="absolute right-0 top-8 z-50 bg-[#1a1f29] border border-[#2b3444] rounded-xl shadow-2xl p-4 w-64">
      <div className="flex items-center justify-between mb-3">
        <span className="text-xs font-semibold text-white">Advanced Filters</span>
        <button onClick={onClose} className="text-slate-500 hover:text-white">
          <X size={13} />
        </button>
      </div>

      <div className="mb-3">
        <div className="text-[10px] text-slate-400 mb-1.5">Reliability</div>
        <div className="flex flex-col gap-1">
          {["5", "4+", "3+", "Any"].map((r) => (
            <label key={r} className="flex items-center gap-2 cursor-pointer">
              <input
                type="radio"
                name="reliability"
                checked={local.reliability === r}
                onChange={() =>
                  setLocal((p) => ({
                    ...p,
                    reliability: r,
                  }))
                }
                className="accent-blue-500"
              />
              <span className="text-[10px] text-slate-300">
                {r === "Any" ? "Any rating" : `${r} stars`}
              </span>
            </label>
          ))}
        </div>
      </div>

      <div className="flex gap-2 justify-end mt-2">
        <button
          onClick={onClose}
          className="text-xs text-slate-400 hover:text-white px-3 py-1"
        >
          Cancel
        </button>
        <button
          onClick={() => {
            onChange(local);
            onClose();
          }}
          className="text-xs bg-blue-600 hover:bg-blue-500 text-white px-3 py-1 rounded-lg"
        >
          Apply
        </button>
      </div>
    </div>
  );
}

function EditSourceModal({ source, onClose, onSaved }) {
  const [displayName, setDisplayName] = useState(source.display_name || source.name);
  const [reliability, setReliability] = useState(String(source.reliability ?? 3));
  const [feedUrl, setFeedUrl] = useState(source.feed_url || "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const save = async () => {
    setSaving(true);
    setError("");

    try {
      const res = await fetch(
        `${API_BASE}/datasources/${encodeURIComponent(source.key)}`,
        {
          method: "PUT",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            display_name: displayName,
            reliability: Number(reliability),
            feed_url: feedUrl,
          }),
        }
      );

      const data = await res.json();

      if (!res.ok) {
        setError(data.error || "Failed to update source.");
        setSaving(false);
        return;
      }

      onSaved();
      onClose();
    } catch {
      setError("Network error while updating source.");
    }

    setSaving(false);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60"
      onClick={onClose}
    >
      <div
        className="bg-[#1a1f29] border border-[#2b3444] rounded-2xl p-5 w-[430px] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between mb-4">
          <div>
            <div className="text-white font-bold text-sm">Edit Source</div>
            <div className="text-[10px] text-slate-500 mt-0.5">
              This does not edit the original incidents. It only stores dashboard display overrides.
            </div>
          </div>
          <button onClick={onClose} className="text-slate-500 hover:text-white">
            <X size={16} />
          </button>
        </div>

        <div className="flex flex-col gap-3">
          <div>
            <label className="text-[10px] text-slate-400 block mb-1">
              Display Name
            </label>
            <input
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              className="w-full bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-xs text-white outline-none focus:border-blue-500"
            />
          </div>

          <div>
            <label className="text-[10px] text-slate-400 block mb-1">
              Reliability Override: {reliability} / 5
            </label>
            <input
              type="range"
              min="0"
              max="5"
              step="0.5"
              value={reliability}
              onChange={(e) => setReliability(e.target.value)}
              className="w-full accent-blue-500"
            />
          </div>

          <div>
            <label className="text-[10px] text-slate-400 block mb-1">
              Feed URL
            </label>
            <input
              value={feedUrl}
              onChange={(e) => setFeedUrl(e.target.value)}
              placeholder="https://..."
              className="w-full bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-xs text-white outline-none focus:border-blue-500"
            />
          </div>
        </div>

        {error && <p className="text-[10px] text-red-400 mt-3">{error}</p>}

        <div className="flex gap-2 justify-end mt-5">
          <button
            onClick={onClose}
            className="text-xs text-slate-400 hover:text-white px-3 py-1.5"
          >
            Cancel
          </button>
          <button
            onClick={save}
            disabled={saving}
            className="text-xs bg-blue-600 hover:bg-blue-500 disabled:bg-blue-900 text-white px-4 py-1.5 rounded-lg"
          >
            {saving ? "Saving..." : "Save Changes"}
          </button>
        </div>
      </div>
    </div>
  );
}

function SourceModal({ source, onClose, onEdit, onOpenFeed }) {
  if (!source) return null;

  const Icon = ICON_MAP[source.icon] || Database;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60"
      onClick={onClose}
    >
      <div
        className="bg-[#1a1f29] border border-[#2b3444] rounded-2xl p-6 w-[420px] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-3">
            <div
              className={`w-10 h-10 rounded-xl ${source.iconBg} flex items-center justify-center ${source.iconColor}`}
            >
              <Icon size={18} />
            </div>

            <div>
              <div className="text-white font-bold text-sm">
                {source.display_name || source.name}
              </div>
              <span className={`text-[9px] px-2 py-0.5 rounded-full ${source.typeColor}`}>
                {source.type}
              </span>
            </div>
          </div>

          <button onClick={onClose} className="text-slate-500 hover:text-white">
            <X size={16} />
          </button>
        </div>

        <div className="space-y-2 text-[11px]">
          {[
            ["Original Name", source.name],
            ["Description", source.desc],
            ["Status", source.status],
            ["Frequency", source.freq],
            ["Last Ingested", source.lastIngested],
            ["Total Records", source.records?.toLocaleString()],
            ["Confirmed Incidents", source.incidents?.toLocaleString()],
            ["Raw Source Type", source.raw_type],
            ["Feed URL", source.feed_url || "Not configured"],
          ].map(([label, val]) => (
            <div key={label} className="flex justify-between gap-3">
              <span className="text-slate-400 shrink-0">{label}</span>
              <span className="text-white font-medium text-right break-all">{val}</span>
            </div>
          ))}

          <div className="flex justify-between items-center">
            <span className="text-slate-400">Reliability</span>
            <Stars n={source.reliability} />
          </div>
        </div>

        <div className="flex gap-2 mt-5">
          <button
            onClick={() => onEdit(source)}
            className="flex-1 flex items-center justify-center gap-1.5 text-[10px] border border-[#2b3444] text-slate-300 py-1.5 rounded-lg hover:bg-[#222836]"
          >
            <Edit2 size={11} /> Edit
          </button>

          <button
            onClick={() => onOpenFeed(source)}
            className="flex-1 flex items-center justify-center gap-1.5 text-[10px] bg-blue-600 hover:bg-blue-500 text-white py-1.5 rounded-lg"
          >
            <ExternalLink size={11} /> Open Feed
          </button>
        </div>
      </div>
    </div>
  );
}

function ContextMenu({
  source,
  pos,
  onView,
  onEdit,
  onRefresh,
  onRemove,
  onOpenFeed,
  onClose,
}) {
  const items = [
    { label: "View Details", icon: Eye, action: onView },
    { label: "Edit Source", icon: Edit2, action: onEdit },
    { label: "Open Feed", icon: ExternalLink, action: onOpenFeed },
    { label: "Refresh", icon: RefreshCw, action: onRefresh },
    { label: "Remove", icon: Trash2, action: onRemove, danger: true },
  ];

  return (
    <div
      className="fixed z-50 bg-[#1a1f29] border border-[#2b3444] rounded-xl shadow-2xl py-1 w-40"
      style={{
        top: pos.y,
        left: pos.x,
      }}
      onClick={(e) => e.stopPropagation()}
    >
      {items.map(({ label, icon: Icon, action, danger }) => (
        <button
          key={label}
          onClick={() => {
            action(source);
            onClose();
          }}
          className={`w-full text-left flex items-center gap-2 px-3 py-1.5 text-[10px] hover:bg-[#222836] ${
            danger ? "text-red-400" : "text-slate-300"
          }`}
        >
          <Icon size={11} /> {label}
        </button>
      ))}
    </div>
  );
}

export default function DataSourcesPage() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  const [search, setSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState("All Types");
  const [statusFilter, setStatusFilter] = useState("All Status");
  const [advFilters, setAdvFilters] = useState({ reliability: "Any" });

  const [showTypeDD, setShowTypeDD] = useState(false);
  const [showStatusDD, setShowStatusDD] = useState(false);
  const [showFiltersPanel, setShowFiltersPanel] = useState(false);

  const [viewSource, setViewSource] = useState(null);
  const [editSource, setEditSource] = useState(null);
  const [contextMenu, setContextMenu] = useState(null);
  const [toast, setToast] = useState("");

  const loadData = useCallback(async () => {
    setLoading(true);

    try {
      const res = await fetch(`${API_BASE}/datasources`);
      const json = await res.json();
      setData(json);
    } catch {
      setToast("Could not load data sources.");
    }

    setLoading(false);
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  useEffect(() => {
    const handler = () => {
      setShowTypeDD(false);
      setShowStatusDD(false);
      setShowFiltersPanel(false);
      setContextMenu(null);
    };

    document.addEventListener("click", handler);
    return () => document.removeEventListener("click", handler);
  }, []);

  const showToast = (message) => {
    setToast(message);
    setTimeout(() => setToast(""), 2500);
  };

  const openFeed = (source) => {
    if (!source?.feed_url) {
      showToast("No feed URL configured for this source. Use Edit Source to add one.");
      return;
    }

    window.open(source.feed_url, "_blank", "noopener,noreferrer");
  };

  const removeSource = async (source) => {
    const ok = window.confirm(
      `Remove "${source.display_name || source.name}" from the dashboard inventory?\n\nThis will not delete incidents from the database.`
    );

    if (!ok) return;

    try {
      const res = await fetch(
        `${API_BASE}/datasources/${encodeURIComponent(source.key)}/remove`,
        {
          method: "POST",
        }
      );

      const json = await res.json();

      if (!res.ok) {
        showToast(json.error || "Remove failed.");
        return;
      }

      showToast("Source hidden from dashboard.");
      loadData();
    } catch {
      showToast("Network error while removing source.");
    }
  };

  const resetDefaults = async () => {
    const ok = window.confirm(
      "Restore dashboard defaults?\n\nThis will undo edited names, reliability overrides, feed URLs, and removed sources."
    );

    if (!ok) return;

    try {
      const res = await fetch(`${API_BASE}/datasources/reset`, {
        method: "POST",
      });

      const json = await res.json();

      if (!res.ok) {
        showToast(json.error || "Reset failed.");
        return;
      }

      showToast("Dashboard sources restored to defaults.");
      loadData();
    } catch {
      showToast("Network error while resetting defaults.");
    }
  };

  const sources = data?.sources ?? [];

  const filtered = sources.filter((s) => {
    const name = (s.display_name || s.name || "").toLowerCase();

    if (search && !name.includes(search.toLowerCase())) return false;
    if (typeFilter !== "All Types" && s.type !== typeFilter) return false;
    if (statusFilter !== "All Status" && s.status !== statusFilter) return false;

    if (advFilters.reliability !== "Any") {
      const min =
        advFilters.reliability === "5"
          ? 5
          : advFilters.reliability === "4+"
          ? 4
          : 3;

      if (s.reliability < min) return false;
    }

    return true;
  });

  const summaryCards = data?.summaryCards ?? [];
  const sourcesByType = data?.sourcesByType ?? [];
  const ingestion =
    data?.ingestionStatus ?? {
      dates: [],
      activeLine: [],
      degradedLine: [],
      inactiveLine: [],
      maxIngestion: 20,
    };

  const conic = (() => {
    if (!sourcesByType.length) return "#1a1f29";

    let acc = 0;

    const stops = sourcesByType.map((d) => {
      const pctNum = parseFloat(d.pct);
      const start = acc;
      acc += pctNum;
      return `${d.hex} ${start}% ${acc}%`;
    });

    return `conic-gradient(${stops.join(",")})`;
  })();

  const totalSources = sourcesByType.reduce((a, b) => a + b.count, 0);

  const toPath = (arr, w, h, max) => {
    if (!arr.length) return "";
    const step = w / Math.max(arr.length - 1, 1);
    return arr
      .map((v, i) => `${(i * step).toFixed(1)},${(h - (v / max) * h).toFixed(1)}`)
      .join(" ");
  };

  const maxY = ingestion.maxIngestion || 20;

  const activeFiltersCount =
    (typeFilter !== "All Types" ? 1 : 0) +
    (statusFilter !== "All Status" ? 1 : 0) +
    (advFilters.reliability !== "Any" ? 1 : 0);

  return (
    <div
      className="h-screen bg-[#0b0e14] text-white font-sans flex flex-col overflow-hidden"
      onClick={() => {
        setShowTypeDD(false);
        setShowStatusDD(false);
        setShowFiltersPanel(false);
        setContextMenu(null);
      }}
    >
      <div className="flex-1 p-3 flex flex-col gap-2 overflow-hidden min-h-0">
        <div className="flex items-center justify-between shrink-0">
          <div>
            <h1 className="text-xl font-bold tracking-wide">DATA SOURCES</h1>
            <p className="text-slate-500 text-xs mt-0.5">
              Manage and monitor all data sources feeding the platform.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={loadData}
              className="flex items-center gap-1.5 text-xs text-slate-300 border border-[#2b3444] bg-[#111827] px-3 py-2 rounded-lg hover:bg-[#222836]"
            >
              <RefreshCw size={13} /> Refresh
            </button>

            <button
              onClick={resetDefaults}
              className="flex items-center gap-1.5 text-xs text-slate-300 border border-[#2b3444] bg-[#111827] px-3 py-2 rounded-lg hover:bg-[#222836]"
            >
              <RotateCcw size={13} /> Restore Defaults
            </button>
          </div>
        </div>

        {toast && (
          <div className="shrink-0 bg-blue-500/10 border border-blue-500/30 text-blue-300 text-[10px] rounded-lg px-3 py-1.5">
            {toast}
          </div>
        )}

        <div className="grid grid-cols-4 gap-2 shrink-0">
          {loading
            ? Array.from({ length: 4 }).map((_, i) => (
                <div
                  key={i}
                  className="bg-[#1a1f29] border border-[#2b3444] rounded-xl px-3 py-2.5 h-[68px] animate-pulse"
                />
              ))
            : summaryCards.map((c) => {
                const Icon = CARD_ICON_MAP[c.icon] || Database;

                return (
                  <div
                    key={c.label}
                    className="bg-[#1a1f29] border border-[#2b3444] rounded-xl px-3 py-2.5 flex items-center gap-3"
                  >
                    <div
                      className={`w-11 h-11 rounded-full ${c.iconBg} flex items-center justify-center ${c.iconColor} shrink-0`}
                    >
                      <Icon size={20} />
                    </div>

                    <div>
                      <div className="text-[10px] text-slate-400">{c.label}</div>
                      <div className="text-2xl font-bold leading-tight">{c.value}</div>
                      <div className="text-[9px] text-slate-500">{c.sub}</div>
                    </div>
                  </div>
                );
              })}
        </div>

        <div className="grid grid-cols-2 gap-2 flex-[1.1] min-h-0">
          <div className="bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-2 shrink-0">
              SOURCES BY TYPE
            </h3>

            {loading ? (
              <Spinner />
            ) : (
              <div className="flex-1 flex items-center gap-5 min-h-0">
                <div
                  className="w-24 h-24 rounded-full flex items-center justify-center shrink-0"
                  style={{ background: conic }}
                >
                  <div className="w-14 h-14 rounded-full bg-[#1a1f29] flex flex-col items-center justify-center">
                    <span className="text-white font-bold text-base">
                      {totalSources}
                    </span>
                    <span className="text-[8px] text-slate-500">Total</span>
                  </div>
                </div>

                <div
                  className="space-y-1.5 text-[10px] flex-1 overflow-y-auto"
                  style={{
                    scrollbarWidth: "thin",
                    scrollbarColor: "#2b3444 transparent",
                  }}
                >
                  {sourcesByType.map((t) => (
                    <div
                      key={t.label}
                      className="flex items-center justify-between gap-2"
                    >
                      <span className="flex items-center gap-1.5 text-slate-300">
                        <span className={`w-2 h-2 rounded-full ${t.color} shrink-0`} />
                        {t.label}
                      </span>
                      <span className="text-white font-semibold shrink-0">
                        {t.count} ({t.pct})
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <div className="flex items-center justify-between mb-1 shrink-0">
              <h3 className="text-white font-bold text-xs tracking-wide">
                INGESTION STATUS
              </h3>

              <div className="flex items-center gap-3 text-[9px] text-slate-400">
                <span className="flex items-center gap-1">
                  <span className="w-2 h-0.5 bg-emerald-500" /> Active
                </span>
                <span className="flex items-center gap-1">
                  <span className="w-2 h-0.5 bg-yellow-500" /> Degraded
                </span>
                <span className="flex items-center gap-1">
                  <span className="w-2 h-0.5 bg-red-500" /> Inactive
                </span>
              </div>
            </div>

            {loading ? (
              <Spinner />
            ) : (
              <>
                <div className="flex-1 flex gap-2 min-h-0">
                  <div className="flex flex-col justify-between text-[8px] text-slate-500 shrink-0">
                    {[maxY, Math.round(maxY * 0.75), Math.round(maxY * 0.5), Math.round(maxY * 0.25), 0].map(
                      (v) => (
                        <span key={v}>{v}</span>
                      )
                    )}
                  </div>

                  <div className="flex-1 min-h-0">
                    <svg
                      viewBox="0 0 400 130"
                      preserveAspectRatio="none"
                      className="w-full h-full"
                    >
                      {ingestion.activeLine.length > 0 &&
                        (() => {
                          const step =
                            400 / Math.max(ingestion.activeLine.length - 1, 1);

                          return (
                            <>
                              <polyline
                                points={toPath(ingestion.activeLine, 400, 130, maxY)}
                                fill="none"
                                stroke="#22c55e"
                                strokeWidth="2"
                              />

                              {ingestion.activeLine.map((v, i) => (
                                <circle
                                  key={`a-${i}`}
                                  cx={i * step}
                                  cy={130 - (v / maxY) * 130}
                                  r="3"
                                  fill="#22c55e"
                                />
                              ))}

                              <polyline
                                points={toPath(ingestion.degradedLine, 400, 130, maxY)}
                                fill="none"
                                stroke="#eab308"
                                strokeWidth="2"
                              />

                              {ingestion.degradedLine.map((v, i) => (
                                <circle
                                  key={`d-${i}`}
                                  cx={i * step}
                                  cy={130 - (v / maxY) * 130}
                                  r="3"
                                  fill="#eab308"
                                />
                              ))}

                              <polyline
                                points={toPath(ingestion.inactiveLine, 400, 130, maxY)}
                                fill="none"
                                stroke="#ef4444"
                                strokeWidth="2"
                              />

                              {ingestion.inactiveLine.map((v, i) => (
                                <circle
                                  key={`i-${i}`}
                                  cx={i * step}
                                  cy={130 - (v / maxY) * 130}
                                  r="3"
                                  fill="#ef4444"
                                />
                              ))}
                            </>
                          );
                        })()}
                    </svg>
                  </div>
                </div>

                <div className="flex justify-between text-[8px] text-slate-500 mt-1 pl-5 shrink-0">
                  {ingestion.dates.map((d) => (
                    <span key={d}>{d}</span>
                  ))}
                </div>
              </>
            )}
          </div>
        </div>

        <div className="bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col flex-[2] min-h-0">
          <div className="flex items-center justify-between mb-2 shrink-0">
            <h3 className="text-white font-bold text-xs tracking-wide">
              DATA SOURCES INVENTORY
            </h3>

            <div className="flex items-center gap-2">
              <div className="flex items-center gap-1.5 bg-[#111827] border border-[#2b3444] rounded-lg px-2 py-1.5 w-48">
                <Search size={12} className="text-slate-500 shrink-0" />
                <input
                  placeholder="Search sources..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  className="bg-transparent outline-none text-[10px] text-white placeholder:text-slate-500 flex-1"
                />
                {search && (
                  <button
                    onClick={() => setSearch("")}
                    className="text-slate-500 hover:text-white"
                  >
                    <X size={10} />
                  </button>
                )}
              </div>

              <div className="relative" onClick={(e) => e.stopPropagation()}>
                <button
                  onClick={() => {
                    setShowTypeDD((v) => !v);
                    setShowStatusDD(false);
                    setShowFiltersPanel(false);
                  }}
                  className={`flex items-center gap-1 text-[10px] border border-[#2b3444] bg-[#111827] px-2 py-1.5 rounded-lg ${
                    typeFilter !== "All Types"
                      ? "text-blue-400 border-blue-500/40"
                      : "text-slate-300"
                  }`}
                >
                  {typeFilter} <ChevronDown size={10} />
                </button>

                {showTypeDD && (
                  <DropdownMenu
                    options={TYPE_OPTIONS}
                    value={typeFilter}
                    onChange={setTypeFilter}
                    onClose={() => setShowTypeDD(false)}
                  />
                )}
              </div>

              <div className="relative" onClick={(e) => e.stopPropagation()}>
                <button
                  onClick={() => {
                    setShowStatusDD((v) => !v);
                    setShowTypeDD(false);
                    setShowFiltersPanel(false);
                  }}
                  className={`flex items-center gap-1 text-[10px] border border-[#2b3444] bg-[#111827] px-2 py-1.5 rounded-lg ${
                    statusFilter !== "All Status"
                      ? "text-blue-400 border-blue-500/40"
                      : "text-slate-300"
                  }`}
                >
                  {statusFilter} <ChevronDown size={10} />
                </button>

                {showStatusDD && (
                  <DropdownMenu
                    options={STATUS_OPTIONS}
                    value={statusFilter}
                    onChange={setStatusFilter}
                    onClose={() => setShowStatusDD(false)}
                  />
                )}
              </div>

              <div className="relative" onClick={(e) => e.stopPropagation()}>
                <button
                  onClick={() => {
                    setShowFiltersPanel((v) => !v);
                    setShowTypeDD(false);
                    setShowStatusDD(false);
                  }}
                  className={`flex items-center gap-1 text-[10px] border border-[#2b3444] bg-[#111827] px-2 py-1.5 rounded-lg ${
                    activeFiltersCount > 0
                      ? "text-blue-400 border-blue-500/40"
                      : "text-slate-300"
                  }`}
                >
                  <Filter size={10} /> Filters
                  {activeFiltersCount > 0 && (
                    <span className="bg-blue-600 text-white text-[8px] rounded-full px-1">
                      {activeFiltersCount}
                    </span>
                  )}
                </button>

                {showFiltersPanel && (
                  <FiltersPanel
                    filters={advFilters}
                    onChange={setAdvFilters}
                    onClose={() => setShowFiltersPanel(false)}
                  />
                )}
              </div>
            </div>
          </div>

          <div className="grid grid-cols-[1.6fr_1fr_1.8fr_1fr_0.8fr_1.3fr_1fr_0.6fr] gap-x-2 text-[8px] text-slate-500 border-b border-[#2b3444] pb-1.5 shrink-0">
            <span>SOURCE NAME</span>
            <span>TYPE</span>
            <span>DESCRIPTION</span>
            <span>FREQUENCY</span>
            <span>STATUS</span>
            <span>LAST INGESTED</span>
            <span>RELIABILITY</span>
            <span>ACTIONS</span>
          </div>

          {loading ? (
            <Spinner />
          ) : filtered.length === 0 ? (
            <div className="flex items-center justify-center flex-1 text-slate-600 text-xs">
              No sources match your filters.
            </div>
          ) : (
            <div
              className="flex-1 overflow-y-auto min-h-0 divide-y divide-[#222836]"
              style={{
                scrollbarWidth: "thin",
                scrollbarColor: "#2b3444 transparent",
              }}
            >
              {filtered.map((s) => {
                const Icon = ICON_MAP[s.icon] || Database;

                return (
                  <div
                    key={s.key}
                    className="grid grid-cols-[1.6fr_1fr_1.8fr_1fr_0.8fr_1.3fr_1fr_0.6fr] gap-x-2 items-center text-[10px] py-1.5 hover:bg-[#1e2430] rounded transition-colors"
                  >
                    <span className="flex items-center gap-2 min-w-0">
                      <span
                        className={`w-7 h-7 rounded-lg ${s.iconBg} flex items-center justify-center ${s.iconColor} shrink-0`}
                      >
                        <Icon size={13} />
                      </span>
                      <span className="text-white font-medium truncate">
                        {s.display_name || s.name}
                      </span>
                    </span>

                    <span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[8px] font-medium whitespace-nowrap ${s.typeColor}`}
                      >
                        {s.type}
                      </span>
                    </span>

                    <span className="text-slate-400 truncate" title={s.desc}>
                      {s.desc}
                    </span>

                    <span className="text-slate-300">{s.freq}</span>

                    <span className="flex items-center gap-1.5">
                      <span className={`w-1.5 h-1.5 rounded-full ${s.statusDot}`} />
                      <span className={s.statusColor}>{s.status}</span>
                    </span>

                    <span className="text-slate-400 text-[9px]">
                      {s.lastIngested}
                    </span>

                    <Stars n={s.reliability} />

                    <span className="flex items-center gap-2 text-slate-400">
                      <button
                        onClick={() => setViewSource(s)}
                        className="hover:text-white transition-colors"
                        title="View details"
                      >
                        <Eye size={13} />
                      </button>

                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          setContextMenu({
                            source: s,
                            x: e.clientX,
                            y: e.clientY,
                          });
                        }}
                        className="hover:text-white transition-colors"
                        title="More options"
                      >
                        <MoreVertical size={13} />
                      </button>
                    </span>
                  </div>
                );
              })}
            </div>
          )}

          <div className="shrink-0 pt-1.5 text-[9px] text-slate-500 border-t border-[#222836] mt-1">
            Showing {filtered.length} of {sources.length} sources
            {(search || typeFilter !== "All Types" || statusFilter !== "All Status") && (
              <button
                onClick={() => {
                  setSearch("");
                  setTypeFilter("All Types");
                  setStatusFilter("All Status");
                  setAdvFilters({
                    reliability: "Any",
                  });
                }}
                className="ml-2 text-blue-400 hover:text-blue-300"
              >
                Clear filters
              </button>
            )}
          </div>
        </div>
      </div>

      {viewSource && (
        <SourceModal
          source={viewSource}
          onClose={() => setViewSource(null)}
          onEdit={(s) => {
            setViewSource(null);
            setEditSource(s);
          }}
          onOpenFeed={openFeed}
        />
      )}

      {editSource && (
        <EditSourceModal
          source={editSource}
          onClose={() => setEditSource(null)}
          onSaved={loadData}
        />
      )}

      {contextMenu && (
        <ContextMenu
          source={contextMenu.source}
          pos={{
            x: contextMenu.x,
            y: contextMenu.y,
          }}
          onView={(s) => setViewSource(s)}
          onEdit={(s) => setEditSource(s)}
          onRefresh={loadData}
          onRemove={removeSource}
          onOpenFeed={openFeed}
          onClose={() => setContextMenu(null)}
        />
      )}
    </div>
  );
}