import { useEffect, useState } from "react";
import apiFetch from "../services/apiFetch";

export default function DataSourcesPage() {
  const [data, setData] = useState(null);
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    apiFetch("/api/analytics/datasources").then(async r => { if (!r.ok) throw new Error("Could not load data sources."); return r.json(); })
      .then(result => { setData(result); setError(""); }).catch(e => setError(e.message));
  }, []);
  const sources = (data?.sources || []).filter(x => x.name.toLowerCase().includes(search.toLowerCase()));
  const daily = data?.daily || [];
  const max = Math.max(1, ...daily.map(x => x.count));
  return <div className="p-4 md:p-6 text-white">
    <p className="text-xs uppercase tracking-widest text-emerald-400">Database inventory</p><h1 className="text-2xl font-bold mb-1">Data Sources</h1>
    <p className="text-sm text-slate-400 mb-5">Read-only summary of source labels in the synthetic PostgreSQL dataset. These are demonstration sources, not connected live feeds.</p>
    <input aria-label="Search sources" value={search} onChange={e => setSearch(e.target.value)} placeholder="Find a source" className="bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-sm mb-4 w-full max-w-sm" />
    {error && <p role="alert" className="text-red-300 mb-3">{error}</p>}
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">{sources.map(x => <div key={x.name} className="bg-[#0f172a] border border-[#2b3444] rounded-2xl p-4"><div className="flex justify-between gap-2"><h2 className="font-semibold">{x.name}</h2><span className="text-xs text-blue-300 capitalize">{x.type.replaceAll("_", " ")}</span></div><p className="text-3xl font-bold mt-4">{x.records}</p><p className="text-xs text-slate-500">incident records</p><div className="grid grid-cols-3 gap-2 mt-4 text-xs text-slate-300"><span>{x.locations} locations</span><span>{x.categories} categories</span><span>{x.high_threat} high/critical</span></div></div>)}</div>
    {!sources.length && data && <p className="text-slate-400 text-sm">No matching source labels.</p>}
    <div className="bg-[#0f172a] border border-[#2b3444] rounded-2xl p-4 mt-4"><h2 className="text-sm font-semibold mb-1">Recent database dates</h2><p className="text-xs text-slate-500 mb-4">Last 30 dates with incident records; gaps are not filled with invented values.</p><div className="flex gap-1 items-end h-32 overflow-x-auto">{daily.map(x => <div key={x.date} title={`${x.date}: ${x.count} incidents`} className="flex-1 min-w-2 bg-emerald-500/80 rounded-t" style={{ height: `${Math.max(3, 100 * x.count / max)}%` }} />)}</div></div>
  </div>;
}
