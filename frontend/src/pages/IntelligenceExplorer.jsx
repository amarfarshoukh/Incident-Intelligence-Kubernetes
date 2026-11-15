import { useEffect, useState } from "react";
import { Search, MapPin, Calendar, X, ChevronLeft, ChevronRight } from "lucide-react";
import apiFetch from "../services/apiFetch";

export default function IntelligenceExplorer() {
  const [options, setOptions] = useState({ locations: [], categories: [] });
  const [form, setForm] = useState({ q: "", location: "", category: "", start_date: "", end_date: "" });
  const [query, setQuery] = useState(form);
  const [page, setPage] = useState(1);
  const [results, setResults] = useState({ items: [], total: 0, pages: 0 });
  const [selected, setSelected] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch("/api/incidents/filters").then(r => r.json()).then(setOptions).catch(() => setError("Could not load search filters."));
  }, []);

  useEffect(() => {
    let active = true;
    apiFetch(`/api/incidents?${new URLSearchParams({ ...query, page })}`).then(async r => {
      const data = await r.json();
      if (!r.ok) throw new Error(data.error || "Search failed.");
      return data;
    }).then(data => { if (active) { setResults(data); setError(""); } })
      .catch(e => { if (active) setError(e.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [query, page]);

  function search(event) { event.preventDefault(); setLoading(true); setPage(1); setQuery({ ...form }); }
  function changePage(next) { setLoading(true); setPage(next); }
  async function details(id) {
    try {
      const response = await apiFetch(`/api/incidents/${id}`);
      if (!response.ok) throw new Error("Could not load incident details.");
      setSelected((await response.json()).incident);
    } catch (e) { setError(e.message); }
  }

  const input = "bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-slate-200 text-sm w-full";
  return <div className="bg-[#0b0e14] text-white p-4 md:p-6 min-h-full">
    <p className="text-xs uppercase tracking-widest text-blue-400">Database search</p>
    <h1 className="text-2xl font-bold mb-1">Incident Explorer</h1>
    <p className="text-sm text-slate-400 mb-5">Search synthetic demonstration incidents stored in PostgreSQL. Keyword matching is plain text search, not AI or semantic analysis.</p>
    <form onSubmit={search} className="bg-[#0f172a] border border-[#2b3444] rounded-2xl p-4 mb-5">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        <label className="text-xs text-slate-400 lg:col-span-2">Keyword<input aria-label="Keyword" value={form.q} onChange={e => setForm({ ...form, q: e.target.value })} placeholder="Search incident text" className={input + " mt-1"} /></label>
        <label className="text-xs text-slate-400">Location<select aria-label="Location" value={form.location} onChange={e => setForm({ ...form, location: e.target.value })} className={input + " mt-1"}><option value="">All locations</option>{options.locations?.map(x => <option key={x}>{x}</option>)}</select></label>
        <label className="text-xs text-slate-400">Category<select aria-label="Category" value={form.category} onChange={e => setForm({ ...form, category: e.target.value })} className={input + " mt-1"}><option value="">All categories</option>{options.categories?.map(x => <option key={x}>{x}</option>)}</select></label>
        <button type="submit" className="bg-blue-600 hover:bg-blue-500 rounded-lg px-4 py-2 text-sm font-semibold self-end flex justify-center items-center gap-2"><Search size={16} />Search</button>
        <label className="text-xs text-slate-400">From<input aria-label="From date" type="date" value={form.start_date} onChange={e => setForm({ ...form, start_date: e.target.value })} className={input + " mt-1"} /></label>
        <label className="text-xs text-slate-400">To<input aria-label="To date" type="date" value={form.end_date} onChange={e => setForm({ ...form, end_date: e.target.value })} className={input + " mt-1"} /></label>
      </div>
    </form>
    {error && <p role="alert" className="text-red-300 mb-3">{error}</p>}
    <div className="flex items-center justify-between mb-3 text-sm"><h2 className="font-semibold">Search results</h2><span className="text-slate-400">{loading ? "Loading..." : `${results.total} incidents`}</span></div>
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {results.items.map(item => <button key={item.id} onClick={() => details(item.id)} className="text-left bg-[#0f172a] border border-[#2b3444] hover:border-blue-600 rounded-xl p-4 min-w-0">
        <div className="flex justify-between gap-2 text-xs text-slate-400"><span className="truncate">#{item.id} · {item.category.replaceAll("_", " ")}</span><span className="capitalize text-orange-300">{item.threat}</span></div>
        <p className="text-sm text-slate-200 my-3 line-clamp-3">{item.text}</p>
        <div className="flex flex-wrap gap-3 text-xs text-slate-400"><span className="flex gap-1 items-center"><MapPin size={12} />{item.location}</span><span className="flex gap-1 items-center"><Calendar size={12} />{item.date}</span></div>
      </button>)}
    </div>
    {!loading && results.total === 0 && <p className="text-slate-400 text-sm p-5">No incidents match these filters.</p>}
    {results.pages > 1 && <div className="flex justify-center items-center gap-3 mt-5 text-sm"><button disabled={page === 1} onClick={() => changePage(page - 1)} className="disabled:opacity-40 bg-[#111827] border border-[#2b3444] rounded-lg p-2" aria-label="Previous page"><ChevronLeft size={18} /></button><span>Page {page} of {results.pages}</span><button disabled={page >= results.pages} onClick={() => changePage(page + 1)} className="disabled:opacity-40 bg-[#111827] border border-[#2b3444] rounded-lg p-2" aria-label="Next page"><ChevronRight size={18} /></button></div>}
    {selected && <div className="fixed inset-0 z-[10000] bg-black/75 flex items-center justify-center p-4" onClick={() => setSelected(null)}><div role="dialog" aria-label="Incident details" onClick={e => e.stopPropagation()} className="bg-[#0f172a] border border-[#2b3444] rounded-2xl max-w-xl w-full max-h-[85vh] overflow-auto p-5"><div className="flex justify-between"><h2 className="text-lg font-bold">Incident #{selected.id}</h2><button aria-label="Close details" onClick={() => setSelected(null)}><X size={20} /></button></div><p className="text-xs text-blue-300 mt-1">Synthetic demonstration record</p><p className="text-slate-200 my-5">{selected.text}</p><dl className="grid grid-cols-2 gap-3 text-sm">{[["Category", selected.category], ["Threat", selected.threat], ["Location", selected.location], ["Date", selected.date], ["Source", selected.source], ["Source type", selected.source_type], ["Language", selected.language], ["Coordinates", `${selected.latitude}, ${selected.longitude}`]].map(([label, value]) => <div key={label}><dt className="text-slate-500">{label}</dt><dd>{String(value).replaceAll("_", " ")}</dd></div>)}</dl></div></div>}
  </div>;
}
