import { useEffect, useState } from "react";
import apiFetch from "../services/apiFetch";

function CountTable({ title, rows, columns, lookup }) {
  const max = Math.max(1, ...rows.flatMap(row => columns.map(column => lookup(row, column))));
  return <div className="bg-[#0f172a] border border-[#2b3444] rounded-2xl p-4 overflow-x-auto"><h2 className="font-semibold text-sm mb-3">{title}</h2><table className="text-xs w-full min-w-[550px]"><thead><tr><th className="text-left p-2 text-slate-400">{title.split(" × ")[0]}</th>{columns.map(x => <th key={x} className="p-2 text-slate-400 capitalize">{x.replaceAll("_", " ")}</th>)}</tr></thead><tbody>{rows.map(row => <tr key={row} className="border-t border-[#2b3444]"><th className="text-left p-2 font-medium capitalize">{row.replaceAll("_", " ")}</th>{columns.map(column => { const count = lookup(row, column); return <td key={column} className="text-center p-2"><span title={`${count} incidents`} className="block rounded p-2" style={{ background: `rgba(59,130,246,${0.08 + 0.65 * count / max})` }}>{count}</span></td>; })}</tr>)}</tbody></table></div>;
}

export default function CorrelationPage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const invalidRange = Boolean(startDate && endDate && startDate > endDate);
  useEffect(() => {
    if (invalidRange) return;
    apiFetch(`/api/analytics/comparisons?${new URLSearchParams({ start_date: startDate, end_date: endDate })}`).then(async r => { if (!r.ok) throw new Error("Could not load comparisons."); return r.json(); })
      .then(result => { setData(result); setError(""); }).catch(e => { setData(null); setError(e.message); });
  }, [startDate, endDate, invalidRange]);
  const visibleData = invalidRange ? null : data;
  const categoryThreat = visibleData?.category_threat || [];
  const locationCategory = visibleData?.location_category || [];
  const categories = [...new Set(categoryThreat.map(x => x.category))];
  const threats = [...new Set(categoryThreat.map(x => x.threat))];
  const locations = [...new Set(locationCategory.map(x => x.location))];
  return <div className="p-4 md:p-6 text-white">
    <p className="text-xs uppercase tracking-widest text-purple-400">Count comparisons</p><h1 className="text-2xl font-bold mb-1">Correlations</h1>
    <p className="text-sm text-slate-400 mb-5">These are SQL cross-tabulated incident counts from synthetic data. They show which labels occur together; they are not statistical correlation coefficients or evidence of causation.</p>
    <div className="flex flex-wrap gap-2 mb-4"><label className="text-xs text-slate-400">From<input aria-label="Comparisons from date" type="date" value={startDate} onChange={e => setStartDate(e.target.value)} className="block bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-sm text-white" /></label><label className="text-xs text-slate-400">To<input aria-label="Comparisons to date" type="date" value={endDate} onChange={e => setEndDate(e.target.value)} className="block bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-sm text-white" /></label></div>
    {(invalidRange || error) && <p role="alert" className="text-red-300 mb-3">{invalidRange ? "Start date must be on or before end date." : error}</p>}
    <div className="space-y-4"><CountTable title="Category × threat" rows={categories} columns={threats} lookup={(a,b) => categoryThreat.find(x => x.category === a && x.threat === b)?.count || 0} />
      <CountTable title="Location × category" rows={locations} columns={categories} lookup={(a,b) => locationCategory.find(x => x.location === a && x.category === b)?.count || 0} />
      <div className="bg-[#0f172a] border border-[#2b3444] rounded-2xl p-4"><h2 className="font-semibold text-sm mb-3">Source counts</h2><div className="flex flex-wrap gap-2">{visibleData?.sources.map(x => <span key={x.source} className="bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-xs">{x.source} · {x.count}</span>)}</div></div>
    </div>
  </div>;
}
