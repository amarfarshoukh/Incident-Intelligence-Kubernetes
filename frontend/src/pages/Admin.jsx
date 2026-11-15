import { useEffect, useMemo, useState } from "react";
import {
  Pencil,
  Trash2,
  RotateCcw,
  Save,
  Plus,
  Search,
  RefreshCw,
  FolderOpen,
  AlertTriangle,
  X,
  Undo2,
} from "lucide-react";

const API_BASE = "/api";

function getAuthToken() {
  const keys = [
    "cnrs_auth_token",
    "authToken",
    "token",
    "access_token",
    "cnrs_token",
  ];

  for (const key of keys) {
    const value = localStorage.getItem(key) || sessionStorage.getItem(key);

    if (
      value &&
      value !== "false" &&
      value !== "null" &&
      value !== "undefined"
    ) {
      return value;
    }
  }

  return "";
}

function authHeaders(extra = {}) {
  const token = getAuthToken();

  return {
    ...extra,
    ...(token
      ? {
          Authorization: `Bearer ${token}`,
        }
      : {}),
  };
}

async function readJsonResponse(res) {
  const contentType = res.headers.get("content-type") || "";
  const text = await res.text();

  if (!text) {
    return {};
  }

  if (contentType.includes("application/json")) {
    try {
      return JSON.parse(text);
    } catch {
      throw new Error("Backend returned invalid JSON.");
    }
  }

  // This is the exact fix for: Unexpected token '<', "<!doctype ..." is not valid JSON.
  const cleaned = text.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
  throw new Error(
    cleaned.slice(0, 220) ||
      `Backend returned ${res.status} instead of JSON. Check Flask logs.`
  );
}

async function authFetch(url, options = {}) {
  const token = getAuthToken();

  if (!token) {
    throw new Error("Admin access required. Please login as admin first.");
  }

  const headers = authHeaders(options.headers || {});

  const res = await fetch(url, {
    ...options,
    headers,
  });

  if (!res.ok) {
    let message = `Admin request failed with status ${res.status}.`;

    try {
      const json = await readJsonResponse(res);
      message =
        json.error ||
        json.details ||
        json.message ||
        message;
    } catch (err) {
      message = err.message || message;
    }

    throw new Error(message);
  }

  return res;
}

const LANGS = [
  { key: "ar", label: "AR" },
  { key: "en", label: "EN" },
  { key: "fr", label: "FR" },
];

const emptyTaxonomyForm = {
  category: "",
  subcategory: "",
  keywords: {
    ar: "",
    en: "",
    fr: "",
  },
};

const emptyLocationForm = {
  filename: "",
  old_names: {
    ar: "",
    en: "",
    fr: "",
  },
  names: {
    ar: "",
    en: "",
    fr: "",
  },
  latitude: "",
  longitude: "",
};

function fmt(value) {
  return Number(value || 0).toLocaleString();
}

function isArabic(value = "") {
  return /[\u0600-\u06FF]/.test(String(value || ""));
}

function joinKeywords(list = []) {
  return Array.isArray(list) ? list.join("\n") : "";
}

function splitDisplay(value = "") {
  return String(value || "")
    .split("\n")
    .map((x) => x.trim())
    .filter(Boolean);
}

function RestoreModal({
  type,
  items,
  onClose,
  onRestore,
}) {
  const isTaxonomy = type === "taxonomy";

  return (
    <div className="fixed inset-0 z-[9999] bg-black/70 backdrop-blur-sm flex items-center justify-center p-6">
      <div className="w-[80vw] h-[80vh] bg-slate-950 border border-slate-700 rounded-2xl shadow-2xl flex flex-col overflow-hidden">
        <div className="px-5 py-3 border-b border-slate-800 flex items-center justify-between shrink-0">
          <div>
            <h2 className="text-sm font-bold text-slate-100 uppercase tracking-wide">
              Restore Deleted {isTaxonomy ? "Taxonomy Entries" : "Locations"}
            </h2>
            <p className="text-[11px] text-slate-500 mt-1">
              Deleted entries are soft-deleted and can be restored with one click.
            </p>
          </div>

          <button
            onClick={onClose}
            className="w-8 h-8 rounded-lg border border-slate-700 bg-slate-900 text-slate-400 hover:text-white flex items-center justify-center"
          >
            <X size={15} />
          </button>
        </div>

        <div className="flex-1 overflow-auto p-4">
          {items.length === 0 && (
            <div className="h-full flex items-center justify-center text-slate-500 text-sm">
              No deleted {isTaxonomy ? "taxonomy entries" : "locations"} to restore.
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            {items.map((item) => {
              const title = isTaxonomy
                ? `${item.category}.${item.subcategory}`
                : item.names?.ar || item.names?.en || item.names?.fr || item.filename;

              const subtitle = isTaxonomy
                ? `Deleted at ${item.deleted_at}`
                : `${item.filename} • Deleted at ${item.deleted_at}`;

              return (
                <div
                  key={item.id}
                  className="bg-slate-900 border border-slate-700 rounded-xl p-4 flex items-center justify-between gap-4"
                >
                  <div className="min-w-0">
                    <div
                      dir={isArabic(title) ? "rtl" : "ltr"}
                      className="text-slate-100 font-semibold text-sm truncate"
                    >
                      {title}
                    </div>
                    <div className="text-slate-500 text-[11px] mt-1 truncate">
                      {subtitle}
                    </div>

                    {isTaxonomy && (
                      <div className="text-slate-600 text-[10px] mt-1">
                        AR: {item.keywords?.ar?.length || 0} • EN:{" "}
                        {item.keywords?.en?.length || 0} • FR:{" "}
                        {item.keywords?.fr?.length || 0}
                      </div>
                    )}
                  </div>

                  <button
                    onClick={() => onRestore(item)}
                    className="bg-orange-700 hover:bg-orange-600 text-white text-[11px] px-3 py-1.5 rounded-lg flex items-center gap-1.5 shrink-0"
                  >
                    <RotateCcw size={13} />
                    Restore
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}

function Admin() {
  const [summary, setSummary] = useState(null);
  const [geoFiles, setGeoFiles] = useState([]);

  const [taxonomyLang, setTaxonomyLang] = useState("en");
  const [locationLang, setLocationLang] = useState("en");

  const [taxonomyRows, setTaxonomyRows] = useState([]);
  const [locationRows, setLocationRows] = useState([]);

  const [taxonomyPage, setTaxonomyPage] = useState(1);
  const [locationPage, setLocationPage] = useState(1);

  const [taxonomyPagination, setTaxonomyPagination] = useState({
    page: 1,
    pages: 1,
    total: 0,
    page_size: 5,
  });

  const [locationPagination, setLocationPagination] = useState({
    page: 1,
    pages: 1,
    total: 0,
    page_size: 5,
  });

  const [selectedGeoFile, setSelectedGeoFile] = useState("");
  const [taxonomySearch, setTaxonomySearch] = useState("");
  const [locationSearch, setLocationSearch] = useState("");

  const [taxonomyForm, setTaxonomyForm] = useState(emptyTaxonomyForm);
  const [locationForm, setLocationForm] = useState(emptyLocationForm);

  const [deletedTaxonomy, setDeletedTaxonomy] = useState([]);
  const [deletedLocations, setDeletedLocations] = useState([]);

  const [restoreModal, setRestoreModal] = useState(null);

  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");
  const hasAdminToken = Boolean(getAuthToken());

  const selectedGeoMeta = useMemo(() => {
    return geoFiles.find((f) => f.filename === selectedGeoFile);
  }, [geoFiles, selectedGeoFile]);

  const loadSummary = async () => {
    const res = await authFetch(`${API_BASE}/admin/summary`);
    const json = await readJsonResponse(res);

    if (json.success) {
      setSummary(json.summary);
    } else {
      throw new Error(json.error || "Failed to load summary.");
    }
  };

  const loadGeoFiles = async () => {
    const res = await authFetch(`${API_BASE}/admin/geojson-files`);
    const json = await readJsonResponse(res);

    if (json.success) {
      setGeoFiles(json.files || []);

      if (!selectedGeoFile && json.files?.length) {
        setSelectedGeoFile(json.files[0].filename);
        setLocationForm((prev) => ({
          ...prev,
          filename: json.files[0].filename,
        }));
      }
    } else {
      throw new Error(json.error || "Failed to load geojson files.");
    }
  };

  const loadTaxonomy = async () => {
    const params = new URLSearchParams({
      lang: taxonomyLang,
      page: String(taxonomyPage),
      page_size: "5",
      q: taxonomySearch,
    });

    const res = await authFetch(`${API_BASE}/admin/taxonomy?${params}`);
    const json = await readJsonResponse(res);

    if (json.success) {
      setTaxonomyRows(json.rows || []);
      setTaxonomyPagination(json.pagination);
    } else {
      throw new Error(json.error || "Failed to load taxonomy.");
    }
  };

  const loadLocations = async () => {
    if (!selectedGeoFile) return;

    const params = new URLSearchParams({
      lang: locationLang,
      file: selectedGeoFile,
      page: String(locationPage),
      page_size: "5",
      q: locationSearch,
    });

    const res = await authFetch(`${API_BASE}/admin/locations?${params}`);
    const json = await readJsonResponse(res);

    if (json.success) {
      setLocationRows(json.rows || []);
      setLocationPagination(json.pagination);
    } else {
      throw new Error(json.error || "Failed to load locations.");
    }
  };

  const loadDeleted = async () => {
    const [taxRes, locRes] = await Promise.all([
      authFetch(`${API_BASE}/admin/taxonomy/deleted`),
      authFetch(`${API_BASE}/admin/locations/deleted`),
    ]);

    const taxJson = await readJsonResponse(taxRes);
    const locJson = await readJsonResponse(locRes);

    if (taxJson.success) {
      setDeletedTaxonomy(taxJson.items || []);
    }

    if (locJson.success) {
      setDeletedLocations(locJson.items || []);
    }
  };

  const reloadAll = async () => {
    if (!getAuthToken()) {
      setMessage("Admin access required. Please login as admin first.");
      return;
    }

    setLoading(true);

    try {
      await loadSummary();
      await loadGeoFiles();
      await loadTaxonomy();
      await loadLocations();
      await loadDeleted();
    } catch (err) {
      setMessage(err.message || "Failed to load admin data.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    reloadAll();
  }, []);

  useEffect(() => {
    loadTaxonomy().catch((err) => setMessage(err.message));
  }, [taxonomyLang, taxonomyPage]);

  useEffect(() => {
    loadLocations().catch((err) => setMessage(err.message));
  }, [locationLang, locationPage, selectedGeoFile]);

  const handleSearchTaxonomy = () => {
    setTaxonomyPage(1);
    loadTaxonomy().catch((err) => setMessage(err.message));
  };

  const handleSearchLocations = () => {
    setLocationPage(1);
    loadLocations().catch((err) => setMessage(err.message));
  };

  const editTaxonomy = (row) => {
    setTaxonomyForm({
      category: row.category,
      subcategory: row.subcategory,
      keywords: {
        ar: joinKeywords(row.keywords?.ar || []),
        en: joinKeywords(row.keywords?.en || []),
        fr: joinKeywords(row.keywords?.fr || []),
      },
    });
  };

  const resetTaxonomyForm = () => {
    setTaxonomyForm(emptyTaxonomyForm);
  };

  const saveTaxonomy = async () => {
    setLoading(true);
    setMessage("");

    try {
      const res = await authFetch(`${API_BASE}/admin/taxonomy`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(taxonomyForm),
      });

      const json = await readJsonResponse(res);

      if (!json.success) {
        throw new Error(json.error || "Failed to save taxonomy.");
      }

      setMessage("Taxonomy saved successfully.");
      resetTaxonomyForm();
      await reloadAll();
    } catch (err) {
      setMessage(err.message);
    }

    setLoading(false);
  };

  const deleteTaxonomy = async (row) => {
    const ok = window.confirm(
      `Delete ${row.category}.${row.subcategory}? It will be restorable from Admin.`
    );

    if (!ok) return;

    setLoading(true);
    setMessage("");

    try {
      const res = await authFetch(`${API_BASE}/admin/taxonomy`, {
        method: "DELETE",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          category: row.category,
          subcategory: row.subcategory,
        }),
      });

      const json = await readJsonResponse(res);

      if (!json.success) {
        throw new Error(json.error || "Failed to delete taxonomy.");
      }

      setMessage("Taxonomy deleted and saved to restore log.");
      await reloadAll();
    } catch (err) {
      setMessage(err.message);
    }

    setLoading(false);
  };

  const restoreTaxonomy = async (item) => {
    setLoading(true);
    setMessage("");

    try {
      const res = await authFetch(`${API_BASE}/admin/taxonomy/restore`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          id: item.id,
        }),
      });

      const json = await readJsonResponse(res);

      if (!json.success) {
        throw new Error(json.error || "Failed to restore taxonomy.");
      }

      setMessage("Taxonomy restored successfully.");
      await reloadAll();
    } catch (err) {
      setMessage(err.message);
    }

    setLoading(false);
  };

  const editLocation = (row) => {
    setLocationForm({
      filename: row.filename,
      old_names: {
        ar: row.names?.ar || "",
        en: row.names?.en || "",
        fr: row.names?.fr || "",
      },
      names: {
        ar: row.names?.ar || "",
        en: row.names?.en || "",
        fr: row.names?.fr || "",
      },
      latitude: row.latitude || "",
      longitude: row.longitude || "",
    });
  };

  const resetLocationForm = () => {
    setLocationForm({
      ...emptyLocationForm,
      filename: selectedGeoFile || "",
    });
  };

  const saveLocation = async () => {
    setLoading(true);
    setMessage("");

    try {
      const payload = {
        ...locationForm,
        filename: locationForm.filename || selectedGeoFile,
      };

      const res = await authFetch(`${API_BASE}/admin/locations`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      const json = await readJsonResponse(res);

      if (!json.success) {
        throw new Error(json.error || "Failed to save location.");
      }

      setMessage("Location saved successfully.");
      resetLocationForm();
      await reloadAll();
    } catch (err) {
      setMessage(err.message);
    }

    setLoading(false);
  };

  const deleteLocation = async (row) => {
    const ok = window.confirm(
      `Delete location "${row.name}" from ${row.filename}? It will be restorable.`
    );

    if (!ok) return;

    setLoading(true);
    setMessage("");

    try {
      const res = await authFetch(`${API_BASE}/admin/locations`, {
        method: "DELETE",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          filename: row.filename,
          names: row.names,
        }),
      });

      const json = await readJsonResponse(res);

      if (!json.success) {
        throw new Error(json.error || "Failed to delete location.");
      }

      setMessage("Location deleted and saved to restore log.");
      await reloadAll();
    } catch (err) {
      setMessage(err.message);
    }

    setLoading(false);
  };

  const restoreLocation = async (item) => {
    setLoading(true);
    setMessage("");

    try {
      const res = await authFetch(`${API_BASE}/admin/locations/restore`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          id: item.id,
        }),
      });

      const json = await readJsonResponse(res);

      if (!json.success) {
        throw new Error(json.error || "Failed to restore location.");
      }

      setMessage("Location restored successfully.");
      await reloadAll();
    } catch (err) {
      setMessage(err.message);
    }

    setLoading(false);
  };

  const updateTaxonomyKeyword = (lang, value) => {
    setTaxonomyForm((prev) => ({
      ...prev,
      keywords: {
        ...prev.keywords,
        [lang]: value,
      },
    }));
  };

  const updateLocationName = (lang, value) => {
    setLocationForm((prev) => ({
      ...prev,
      names: {
        ...prev.names,
        [lang]: value,
      },
    }));
  };

  const statCards = [
    {
      icon: "🗂",
      label: "Total Incident Categories",
      value: summary?.total_categories || 0,
      sub: "All Languages",
      color: "bg-violet-950",
    },
    {
      icon: "📋",
      label: "Total Incident Subcategories",
      value: summary?.total_subcategories || 0,
      sub: "All Languages",
      color: "bg-violet-950",
    },
    {
      icon: "📍",
      label: "Total Locations",
      value: summary?.total_locations || 0,
      sub: "All Levels & Languages",
      color: "bg-teal-950",
    },
    {
      icon: "♻️",
      label: "Deleted / Restorable",
      value: (summary?.deleted_locations || 0) + (summary?.deleted_taxonomy || 0),
      sub: "Recovery Logs",
      color: "bg-orange-950",
    },
  ];

  if (!hasAdminToken) {
    return (
      <div className="h-screen bg-slate-950 text-slate-200 flex items-center justify-center p-6">
        <div className="w-full max-w-md bg-slate-900 border border-slate-700 rounded-2xl p-6 text-center shadow-2xl">
          <div className="w-12 h-12 rounded-xl bg-orange-950 border border-orange-700 flex items-center justify-center mx-auto mb-4">
            <AlertTriangle size={22} className="text-orange-300" />
          </div>
          <h1 className="text-sm font-bold text-slate-100 uppercase tracking-wide">
            Admin Access Required
          </h1>
          <p className="text-xs text-slate-400 mt-2 leading-relaxed">
            The Admin panel can only load taxonomy and GeoJSON management files after an admin login.
          </p>
          <button
            onClick={() => {
              window.location.href = "/login";
            }}
            className="mt-5 bg-violet-700 hover:bg-violet-600 text-white text-xs font-semibold rounded-lg px-4 py-2"
          >
            Go to Login
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="h-screen bg-slate-950 text-slate-200 text-xs flex flex-col overflow-hidden">
      {message && (
        <div className="border-b border-slate-800 bg-slate-900 px-3 py-1.5 text-[11px] text-blue-300 flex items-center justify-between shrink-0">
          <span>{message}</span>
          <button
            onClick={() => setMessage("")}
            className="text-slate-500 hover:text-white"
          >
            ×
          </button>
        </div>
      )}

      <div className="flex flex-col gap-2 p-2 flex-1 overflow-hidden min-h-0">
        {/* STAT CARDS */}
        <div className="grid grid-cols-4 gap-2 shrink-0">
          {statCards.map((s) => (
            <div
              key={s.label}
              className="bg-slate-800 rounded-xl p-1.5 flex items-center gap-2"
            >
              <div
                className={`w-9 h-9 rounded-lg ${s.color} flex items-center justify-center text-lg flex-shrink-0`}
              >
                {s.icon}
              </div>
              <div>
                <div className="text-[10px] text-slate-500 uppercase tracking-wide leading-tight">
                  {s.label}
                </div>
                <div className="text-base font-bold text-slate-100 leading-tight mt-0.5">
                  {fmt(s.value)}
                </div>
                <div className="text-[10px] text-slate-500">{s.sub}</div>
              </div>
            </div>
          ))}
        </div>

        {/* MAIN TABLES ROW */}
        <div className="grid grid-cols-2 gap-2.5 flex-[0.85] min-h-0">
          {/* INCIDENT CATEGORIES TABLE */}
          <div className="bg-slate-800 rounded-xl overflow-hidden flex flex-col min-h-0">
            <div className="px-4 py-2.5 border-b border-slate-700 flex justify-between items-start">
              <div>
                <h2 className="text-[11px] font-semibold text-slate-100 uppercase tracking-wide">
                  Incident Categories & Subcategories
                </h2>
                <p className="text-[10px] text-slate-500 mt-0.5">
                  Add, edit, delete and restore taxonomy entries and keywords.
                </p>
              </div>

              <div className="flex items-center gap-1">
                {LANGS.map((lang) => (
                  <button
                    key={lang.key}
                    onClick={() => {
                      setTaxonomyLang(lang.key);
                      setTaxonomyPage(1);
                    }}
                    className={`w-6 h-6 rounded-full text-[9px] font-bold border flex items-center justify-center ${
                      taxonomyLang === lang.key
                        ? "bg-violet-700 border-violet-600 text-white"
                        : "bg-slate-900 border-slate-600 text-slate-400 hover:border-slate-400"
                    }`}
                  >
                    {lang.label}
                  </button>
                ))}

                <button
                  onClick={() => setRestoreModal("taxonomy")}
                  className="h-6 px-2 rounded-full bg-orange-950 border border-orange-700 text-orange-300 text-[9px] font-semibold hover:bg-orange-900 flex items-center gap-1"
                  title="Restore deleted taxonomy"
                >
                  <Undo2 size={11} />
                  Restore
                </button>

                <button
                  onClick={reloadAll}
                  className="w-6 h-6 rounded-full bg-slate-900 border border-slate-600 text-slate-400 hover:text-white flex items-center justify-center"
                  title="Refresh admin data"
                >
                  <RefreshCw size={12} />
                </button>
              </div>
            </div>

            <div className="px-2.5 pt-2 flex items-center gap-1">
              <div className="flex-1 flex items-center bg-slate-950 border border-slate-700 rounded-lg px-2">
                <Search size={12} className="text-slate-500 mr-1" />
                <input
                  value={taxonomySearch}
                  onChange={(e) => setTaxonomySearch(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") handleSearchTaxonomy();
                  }}
                  placeholder="Search taxonomy..."
                  className="bg-transparent outline-none text-[10px] py-1.5 flex-1"
                />
              </div>

              <button
                onClick={handleSearchTaxonomy}
                className="bg-violet-700 hover:bg-violet-600 text-white text-[10px] rounded-lg px-2 py-1.5"
              >
                Search
              </button>
            </div>

            <div className="p-2.5 flex-1 overflow-auto">
              <table className="w-full border-collapse">
                <thead>
                  <tr>
                    {["Category", "Subcategory", "Keywords Count", "Actions"].map(
                      (h) => (
                        <th
                          key={h}
                          className="text-[10px] text-slate-500 uppercase tracking-wide pb-2 text-left border-b border-slate-700 px-1.5"
                        >
                          {h}
                        </th>
                      )
                    )}
                  </tr>
                </thead>
                <tbody>
                  {taxonomyRows.map((row) => (
                    <tr
                      key={row.id}
                      className="border-b border-slate-700/50"
                    >
                      <td className="py-1.5 px-1.5 text-slate-300">
                        <span className="inline-flex items-center justify-center w-5 h-5 rounded text-[10px] mr-1 bg-violet-950 text-violet-400">
                          ⚠
                        </span>
                        <span className="text-[10px]">{row.category}</span>
                      </td>
                      <td className="py-1.5 px-1.5 text-slate-300 text-[11px]">
                        {row.subcategory}
                      </td>
                      <td className="py-1.5 px-1.5">
                        <span className="bg-blue-950 text-blue-300 text-[10px] font-semibold px-2 py-0.5 rounded-full">
                          {row.keywords_count}
                        </span>
                      </td>
                      <td className="py-1.5 px-1.5">
                        <div className="flex items-center gap-2">
                          <button
                            onClick={() => editTaxonomy(row)}
                            className="w-7 h-7 rounded-md bg-slate-900 border border-slate-700 flex items-center justify-center text-blue-400 hover:bg-slate-800"
                            title="Edit taxonomy"
                          >
                            <Pencil size={14} />
                          </button>

                          <button
                            onClick={() => deleteTaxonomy(row)}
                            className="w-7 h-7 rounded-md bg-slate-900 border border-slate-700 flex items-center justify-center text-red-400 hover:bg-slate-800"
                            title="Delete taxonomy and keep restorable"
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}

                  {taxonomyRows.length === 0 && (
                    <tr>
                      <td
                        colSpan={4}
                        className="py-4 text-center text-slate-500 text-[11px]"
                      >
                        No taxonomy entries found. Check the keyword file parser or file paths.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>

              <div className="flex items-center justify-between mt-2">
                <span className="text-[10px] text-slate-500">
                  Showing page {taxonomyPagination.page} of{" "}
                  {taxonomyPagination.pages} — {taxonomyPagination.total} entries
                </span>
                <div className="flex gap-1">
                  <button
                    disabled={taxonomyPage <= 1}
                    onClick={() => setTaxonomyPage((p) => Math.max(1, p - 1))}
                    className="w-5 h-5 rounded text-[10px] border flex items-center justify-center bg-transparent border-slate-600 text-slate-400 hover:border-slate-400 disabled:opacity-30"
                  >
                    ‹
                  </button>
                  <span className="w-5 h-5 rounded text-[10px] border flex items-center justify-center bg-violet-700 border-violet-700 text-white">
                    {taxonomyPagination.page}
                  </span>
                  <button
                    disabled={taxonomyPage >= taxonomyPagination.pages}
                    onClick={() =>
                      setTaxonomyPage((p) =>
                        Math.min(taxonomyPagination.pages, p + 1)
                      )
                    }
                    className="w-5 h-5 rounded text-[10px] border flex items-center justify-center bg-transparent border-slate-600 text-slate-400 hover:border-slate-400 disabled:opacity-30"
                  >
                    ›
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* LOCATIONS TABLE */}
          <div className="bg-slate-800 rounded-xl overflow-hidden flex flex-col min-h-0">
            <div className="px-4 py-2.5 border-b border-slate-700 flex justify-between items-start">
              <div>
                <h2 className="text-[11px] font-semibold text-slate-100 uppercase tracking-wide">
                  Locations Management
                </h2>

                <p className="text-[10px] text-slate-500 mt-0.5">
                  Add, edit, delete and restore multilingual GeoJSON locations.
                </p>
              </div>

              <div className="flex items-center gap-1">
                {LANGS.map((lang) => (
                  <button
                    key={lang.key}
                    onClick={() => {
                      setLocationLang(lang.key);
                      setLocationPage(1);
                    }}
                    className={`w-6 h-6 rounded-full text-[9px] font-bold border flex items-center justify-center ${
                      locationLang === lang.key
                        ? "bg-teal-700 border-teal-600 text-white"
                        : "bg-slate-900 border-slate-600 text-slate-400 hover:border-slate-400"
                    }`}
                  >
                    {lang.label}
                  </button>
                ))}

                <button
                  onClick={() => setRestoreModal("locations")}
                  className="h-6 px-2 rounded-full bg-orange-950 border border-orange-700 text-orange-300 text-[9px] font-semibold hover:bg-orange-900 flex items-center gap-1"
                  title="Restore deleted locations"
                >
                  <Undo2 size={11} />
                  Restore
                </button>
              </div>
            </div>

            <div className="px-2.5 pt-2 grid grid-cols-2 gap-1">
              <select
                value={selectedGeoFile}
                onChange={(e) => {
                  setSelectedGeoFile(e.target.value);
                  setLocationForm((prev) => ({
                    ...prev,
                    filename: e.target.value,
                  }));
                  setLocationPage(1);
                }}
                className="bg-slate-950 border border-slate-700 rounded-lg px-2 py-1.5 text-slate-200 text-[10px] outline-none"
              >
                {geoFiles.map((file) => (
                  <option key={file.filename} value={file.filename}>
                    {file.filename}
                  </option>
                ))}
              </select>

              <div className="flex items-center gap-1">
                <div className="flex-1 flex items-center bg-slate-950 border border-slate-700 rounded-lg px-2">
                  <Search size={12} className="text-slate-500 mr-1" />
                  <input
                    value={locationSearch}
                    onChange={(e) => setLocationSearch(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") handleSearchLocations();
                    }}
                    placeholder="Search location..."
                    className="bg-transparent outline-none text-[10px] py-1.5 flex-1 min-w-0"
                  />
                </div>

                <button
                  onClick={handleSearchLocations}
                  className="bg-teal-700 hover:bg-teal-600 text-white text-[10px] rounded-lg px-2 py-1.5"
                >
                  Go
                </button>
              </div>
            </div>

            <div className="p-2.5 flex-1 overflow-auto">
              <table className="w-full border-collapse">
                <thead>
                  <tr>
                    {["Location Name", "Type", "Latitude", "Longitude", "Actions"].map(
                      (h) => (
                        <th
                          key={h}
                          className="text-[10px] text-slate-500 uppercase tracking-wide pb-2 text-left border-b border-slate-700 px-1.5"
                        >
                          {h}
                        </th>
                      )
                    )}
                  </tr>
                </thead>
                <tbody>
                  {locationRows.map((row) => (
                    <tr
                      key={row.id}
                      className="border-b border-slate-700/50"
                    >
                      <td
                        className="py-1.5 px-1.5 text-slate-100 font-medium text-[11px]"
                        dir={isArabic(row.name) ? "rtl" : "ltr"}
                      >
                        {row.name}
                      </td>
                      <td className="py-1.5 px-1.5">
                        <span className="bg-blue-950 text-blue-300 text-[9px] font-semibold px-1.5 py-0.5 rounded-full">
                          {row.type}
                        </span>
                      </td>
                      <td className="py-1.5 px-1.5 text-slate-300 text-[10px]">
                        {row.latitude ? Number(row.latitude).toFixed(5) : "—"}
                      </td>
                      <td className="py-1.5 px-1.5 text-slate-300 text-[10px]">
                        {row.longitude ? Number(row.longitude).toFixed(5) : "—"}
                      </td>
                      <td className="py-1.5 px-1.5">
                        <div className="flex items-center gap-2">
                          <button
                            disabled={row.read_only}
                            onClick={() => editLocation(row)}
                            className="w-7 h-7 rounded-md bg-slate-900 border border-slate-700 flex items-center justify-center text-blue-400 hover:bg-slate-800 disabled:opacity-30"
                            title="Edit location"
                          >
                            <Pencil size={14} />
                          </button>

                          <button
                            disabled={row.read_only}
                            onClick={() => deleteLocation(row)}
                            className="w-7 h-7 rounded-md bg-slate-900 border border-slate-700 flex items-center justify-center text-red-400 hover:bg-slate-800 disabled:opacity-30"
                            title="Delete location and keep restorable"
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}

                  {locationRows.length === 0 && (
                    <tr>
                      <td
                        colSpan={5}
                        className="py-4 text-center text-slate-500 text-[11px]"
                      >
                        No locations found.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>

              <div className="flex items-center justify-between mt-2">
                <span className="text-[10px] text-slate-500">
                  Showing page {locationPagination.page} of{" "}
                  {locationPagination.pages} — {locationPagination.total} locations
                </span>
                <div className="flex gap-1">
                  <button
                    disabled={locationPage <= 1}
                    onClick={() => setLocationPage((p) => Math.max(1, p - 1))}
                    className="w-5 h-5 rounded text-[10px] border flex items-center justify-center bg-transparent border-slate-600 text-slate-400 hover:border-slate-400 disabled:opacity-30"
                  >
                    ‹
                  </button>
                  <span className="w-5 h-5 rounded text-[10px] border flex items-center justify-center bg-teal-700 border-teal-700 text-white">
                    {locationPagination.page}
                  </span>
                  <button
                    disabled={locationPage >= locationPagination.pages}
                    onClick={() =>
                      setLocationPage((p) =>
                        Math.min(locationPagination.pages, p + 1)
                      )
                    }
                    className="w-5 h-5 rounded text-[10px] border flex items-center justify-center bg-transparent border-slate-600 text-slate-400 hover:border-slate-400 disabled:opacity-30"
                  >
                    ›
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* FORMS ROW — same large style, no restore row stealing space */}
        <div className="grid grid-cols-2 gap-2 flex-[1.25] min-h-0">
          {/* ADD / EDIT CATEGORY FORM */}
          <div className="bg-slate-800 rounded-xl overflow-hidden flex flex-col min-h-0">
            <div className="px-4 py-2 border-b border-slate-700 flex items-center justify-between">
              <h2 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wide">
                Add / Edit Category & Subcategory
              </h2>

              <button
                onClick={resetTaxonomyForm}
                className="text-[10px] text-violet-300 hover:text-white flex items-center gap-1"
              >
                <Plus size={12} />
                New
              </button>
            </div>

            <div className="p-2.5 flex flex-col gap-2 h-full">
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="text-[10px] text-slate-500 block mb-1">
                    Category
                  </label>
                  <input
                    value={taxonomyForm.category}
                    onChange={(e) =>
                      setTaxonomyForm((prev) => ({
                        ...prev,
                        category: e.target.value,
                      }))
                    }
                    placeholder="hydrometeorological_hazard"
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200 text-[11px] outline-none"
                  />
                </div>
                <div>
                  <label className="text-[10px] text-slate-500 block mb-1">
                    Subcategory
                  </label>
                  <input
                    value={taxonomyForm.subcategory}
                    onChange={(e) =>
                      setTaxonomyForm((prev) => ({
                        ...prev,
                        subcategory: e.target.value,
                      }))
                    }
                    placeholder="flood"
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200 text-[11px] outline-none"
                  />
                </div>
              </div>

              <button
                onClick={resetTaxonomyForm}
                className="w-full bg-violet-700 hover:bg-violet-600 text-white text-[11px] font-semibold rounded-lg py-1.5 transition"
              >
                + Add New Category / Subcategory
              </button>

              <div className="grid grid-cols-3 gap-2">
                {[
                  {
                    lang: "ar",
                    title: "Keywords (Arabic)",
                    badge: "عربي",
                    rtl: true,
                    color: "text-slate-400",
                  },
                  {
                    lang: "en",
                    title: "Keywords (English)",
                    badge: "EN",
                    rtl: false,
                    color: "text-blue-400",
                  },
                  {
                    lang: "fr",
                    title: "Keywords (French)",
                    badge: "FR",
                    rtl: false,
                    color: "text-emerald-400",
                  },
                ].map((kp) => (
                  <div
                    key={kp.lang}
                    className="bg-slate-950 border border-slate-700 rounded-lg p-1.5 flex flex-col h-24"
                  >
                    <div className="flex justify-between items-center mb-1.5">
                      <span className="text-[9px] font-semibold text-slate-400 uppercase tracking-wide">
                        {kp.title}
                      </span>
                      <span className={`text-[10px] font-bold ${kp.color}`}>
                        {kp.badge}
                      </span>
                    </div>

                    <textarea
                      value={taxonomyForm.keywords[kp.lang]}
                      onChange={(e) =>
                        updateTaxonomyKeyword(kp.lang, e.target.value)
                      }
                      dir={kp.rtl ? "rtl" : "ltr"}
                      placeholder="One keyword per line"
                      className={`flex-1 resize-none bg-transparent outline-none text-[10px] text-slate-300 leading-snug ${
                        kp.rtl ? "text-right" : ""
                      }`}
                    />

                    <div className="text-[9px] text-slate-600 mt-1">
                      {splitDisplay(taxonomyForm.keywords[kp.lang]).length} keywords
                    </div>
                  </div>
                ))}
              </div>

              <div className="flex justify-end mt-auto pt-2 shrink-0">
                <button
                  onClick={saveTaxonomy}
                  disabled={loading}
                  className="bg-violet-700 hover:bg-violet-600 text-white text-[11px] font-semibold rounded-lg px-4 py-1.5 transition flex items-center gap-1.5 disabled:opacity-50"
                >
                  <Save size={13} />
                  Save Taxonomy Entry
                </button>
              </div>
            </div>
          </div>

          {/* ADD / EDIT LOCATION FORM */}
          <div className="bg-slate-800 rounded-xl overflow-hidden flex flex-col min-h-0">
            <div className="px-4 py-2 border-b border-slate-700 flex items-center justify-between">
              <h2 className="text-[11px] font-semibold text-slate-400 uppercase tracking-wide">
                Add / Edit Location
              </h2>

              <button
                onClick={resetLocationForm}
                className="text-[10px] text-teal-300 hover:text-white flex items-center gap-1"
              >
                <Plus size={12} />
                New
              </button>
            </div>

            <div className="p-2.5 flex flex-col gap-2 h-full min-h-0">
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="text-[10px] text-slate-500 block mb-1">
                    GeoJSON File
                  </label>
                  <select
                    value={locationForm.filename || selectedGeoFile}
                    onChange={(e) =>
                      setLocationForm((prev) => ({
                        ...prev,
                        filename: e.target.value,
                      }))
                    }
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200 text-[11px] outline-none"
                  >
                    {geoFiles.map((file) => (
                      <option key={file.filename} value={file.filename}>
                        {file.filename}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="text-[10px] text-slate-500 block mb-1">
                    File Type
                  </label>
                  <div className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-400 text-[11px] flex items-center gap-1">
                    <FolderOpen size={12} />
                    {selectedGeoMeta?.type || "location"}
                    {selectedGeoMeta?.read_only && (
                      <span className="text-red-400 ml-1">Read-only</span>
                    )}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2 flex-1 min-h-0">
                {[
                  {
                    lang: "en",
                    label: "Location Name (English)",
                    rtl: false,
                  },
                  {
                    lang: "fr",
                    label: "Location Name (French)",
                    rtl: false,
                  },
                  {
                    lang: "ar",
                    label: "Location Name (Arabic)",
                    rtl: true,
                  },
                ].map((f) => (
                  <div key={f.lang}>
                    <label className="text-[10px] text-slate-500 block mb-1">
                      {f.label}
                    </label>
                    <input
                      type="text"
                      value={locationForm.names[f.lang]}
                      onChange={(e) => updateLocationName(f.lang, e.target.value)}
                      dir={f.rtl ? "rtl" : "ltr"}
                      className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200 text-[11px] outline-none"
                    />
                  </div>
                ))}
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="text-[10px] text-slate-500 block mb-1">
                    Latitude
                  </label>
                  <input
                    type="text"
                    value={locationForm.latitude}
                    onChange={(e) =>
                      setLocationForm((prev) => ({
                        ...prev,
                        latitude: e.target.value,
                      }))
                    }
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200 text-[11px] outline-none"
                  />
                </div>
                <div>
                  <label className="text-[10px] text-slate-500 block mb-1">
                    Longitude
                  </label>
                  <input
                    type="text"
                    value={locationForm.longitude}
                    onChange={(e) =>
                      setLocationForm((prev) => ({
                        ...prev,
                        longitude: e.target.value,
                      }))
                    }
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200 text-[11px] outline-none"
                  />
                </div>
              </div>

              <div className="flex justify-end mt-auto">
                <button
                  onClick={saveLocation}
                  disabled={loading || selectedGeoMeta?.read_only}
                  className="bg-teal-700 hover:bg-teal-600 text-white text-[11px] font-semibold rounded-lg px-4 py-1.5 transition flex items-center gap-1.5 disabled:opacity-50"
                >
                  <Save size={13} />
                  Save Location
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* FOOTER */}
      <div className="border-t border-slate-800 px-3 py-1.5 shrink-0 text-[10px] text-slate-500 flex items-center gap-2">
        <AlertTriangle size={12} className="text-orange-400" />
        Active files are edited safely with automatic backups. Deleted entries are recoverable from Restore buttons.
      </div>

      {restoreModal === "taxonomy" && (
        <RestoreModal
          type="taxonomy"
          items={deletedTaxonomy}
          onClose={() => setRestoreModal(null)}
          onRestore={restoreTaxonomy}
        />
      )}

      {restoreModal === "locations" && (
        <RestoreModal
          type="locations"
          items={deletedLocations}
          onClose={() => setRestoreModal(null)}
          onRestore={restoreLocation}
        />
      )}
    </div>
  );
}

export default Admin;