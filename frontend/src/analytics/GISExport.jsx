import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import apiFetch from "../services/apiFetch";

export default function GISExport() {
  const [options, setOptions] = useState({ categories: [], sources: [] });
  const [filters, setFilters] = useState({ type: "", source: "", start_date: "", end_date: "" });
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    apiFetch("/api/analytics/gis-export/meta").then(r => r.json()).then(setOptions).catch(() => setMessage("Could not load export filters."));
  }, []);
  async function download() {
    setBusy(true);
    setMessage("");
    try {
      const response = await apiFetch(`/api/analytics/gis-export.csv?${new URLSearchParams(filters)}`);
      if (!response.ok) throw new Error("CSV export failed. Check the selected dates.");
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = "synthetic-incidents.csv";
      link.click();
      URL.revokeObjectURL(url);
      setMessage("CSV downloaded.");
    } catch (e) { setMessage(e.message); }
    finally { setBusy(false); }
  }
  const input = "bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-sm text-white w-full mt-1";
  return <div className="p-4 md:p-6 text-white"><p className="text-xs uppercase tracking-widest text-blue-400">Geographic data</p><h1 className="text-2xl font-bold mb-1">GIS Data Export</h1><p className="text-sm text-slate-400 mb-5">Download synthetic incident coordinates and attributes as a CSV file for GIS tools or spreadsheets. Shapefile export is not included.</p>
    <div className="bg-[#0f172a] border border-[#2b3444] rounded-2xl p-5 max-w-2xl"><div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
      <label className="text-xs text-slate-400">Category<select aria-label="Export category" value={filters.type} onChange={e => setFilters({ ...filters, type: e.target.value })} className={input}><option value="">All categories</option>{options.categories?.map(x => <option key={x} value={x}>{x.replaceAll("_", " ")}</option>)}</select></label>
      <label className="text-xs text-slate-400">Source<select aria-label="Export source" value={filters.source} onChange={e => setFilters({ ...filters, source: e.target.value })} className={input}><option value="">All sources</option>{options.sources?.map(x => <option key={x}>{x}</option>)}</select></label>
      <label className="text-xs text-slate-400">From<input aria-label="Export from date" type="date" value={filters.start_date} onChange={e => setFilters({ ...filters, start_date: e.target.value })} className={input} /></label>
      <label className="text-xs text-slate-400">To<input aria-label="Export to date" type="date" value={filters.end_date} onChange={e => setFilters({ ...filters, end_date: e.target.value })} className={input} /></label>
    </div><button onClick={download} disabled={busy} className="mt-5 bg-blue-600 hover:bg-blue-500 disabled:opacity-50 rounded-lg px-4 py-2 text-sm font-semibold flex gap-2 items-center"><Download size={16} />{busy ? "Preparing..." : "Download CSV"}</button>{message && <p role="status" className="text-sm text-blue-300 mt-3">{message}</p>}</div>
    <p className="text-xs text-slate-500 mt-3">Fields include ID, text, language, category, threat, location, latitude, longitude, source, date, and synthetic flag. Coordinates are plain latitude/longitude.</p>
  </div>;
}
