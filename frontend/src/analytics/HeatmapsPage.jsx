import { useEffect, useState } from "react";
import { MapContainer, TileLayer, CircleMarker, Tooltip } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import apiFetch from "../services/apiFetch";

export default function HeatmapsPage() {
  const [range, setRange] = useState("Last 30 Days");
  const [threat, setThreat] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    apiFetch(`/api/analytics/heatmap?${new URLSearchParams({ range, threat })}`).then(async r => {
      if (!r.ok) throw new Error("Could not load heatmap counts.");
      return r.json();
    }).then(result => { if (active) { setData(result); setError(""); } }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [range, threat]);
  const locations = data?.locations || [];
  const max = Math.max(1, ...locations.map(x => x.count));
  const color = count => count >= max * 0.7 ? "#ef4444" : count >= max * 0.4 ? "#f97316" : "#eab308";
  return <div className="p-4 md:p-6 text-white">
    <p className="text-xs uppercase tracking-widest text-orange-400">Spatial density</p><h1 className="text-2xl font-bold mb-1">Heatmaps</h1>
    <p className="text-sm text-slate-400 mb-5">Synthetic incident counts by named location. Circle size and color represent relative counts, not a continuous density estimate.</p>
    <div className="flex flex-wrap gap-2 mb-4">
      <select aria-label="Time range" value={range} onChange={e => setRange(e.target.value)} className="bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-sm">{["Last 7 Days", "Last 30 Days", "Last Year"].map(x => <option key={x}>{x}</option>)}</select>
      <select aria-label="Threat level" value={threat} onChange={e => setThreat(e.target.value)} className="bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-sm"><option value="">All threats</option>{["very_low", "low", "medium", "high", "critical"].map(x => <option key={x}>{x}</option>)}</select>
      <span className="bg-[#0f172a] border border-[#2b3444] rounded-lg px-4 py-2 text-sm">{data?.meta.total_incidents ?? "..."} incidents</span>
    </div>
    {error && <p role="alert" className="text-red-300 mb-3">{error}</p>}
    <div className="grid grid-cols-1 xl:grid-cols-[2fr_1fr] gap-4">
      <div className="bg-[#0f172a] border border-[#2b3444] rounded-2xl overflow-hidden"><h2 className="p-4 border-b border-[#2b3444] text-sm font-semibold">Location count map</h2><div className="dashboard-dark-map h-[440px]"><MapContainer center={[33.8547, 35.8623]} zoom={8} zoomAnimation={false} style={{ width: "100%", height: "100%" }}><TileLayer attribution="&copy; OpenStreetMap contributors" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />{locations.map(x => <CircleMarker key={x.name} center={[x.latitude, x.longitude]} radius={8 + 22 * x.count / max} pathOptions={{ color: color(x.count), fillColor: color(x.count), fillOpacity: 0.52 }}><Tooltip>{x.name}: {x.count} incidents</Tooltip></CircleMarker>)}</MapContainer></div></div>
      <div className="bg-[#0f172a] border border-[#2b3444] rounded-2xl p-4"><h2 className="text-sm font-semibold mb-4">Highest-count locations</h2><div className="space-y-3">{locations.map((x, i) => <div key={x.name} className="flex items-center justify-between text-sm border-b border-[#2b3444] pb-2"><span className="text-slate-300">{i + 1}. {x.name}</span><strong style={{ color: color(x.count) }}>{x.count}</strong></div>)}</div></div>
    </div>
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 mt-4"><div className="bg-[#0f172a] border border-[#2b3444] rounded-2xl p-4"><h2 className="text-sm font-semibold mb-3">Monthly totals</h2>{data?.monthly.map(x => <div key={x.month} className="flex gap-3 items-center text-xs mb-2"><span className="w-16 text-slate-400">{x.month}</span><div className="flex-1 bg-slate-800 rounded h-3"><div className="bg-orange-500 h-3 rounded" style={{ width: `${100 * x.count / Math.max(1, ...data.monthly.map(y => y.count))}%` }} /></div><span>{x.count}</span></div>)}</div><div className="bg-[#0f172a] border border-[#2b3444] rounded-2xl p-4"><h2 className="text-sm font-semibold mb-3">Category totals</h2><div className="flex flex-wrap gap-2">{data?.categories.map(x => <span key={x.name} className="bg-[#111827] border border-[#2b3444] rounded-lg p-2 text-xs">{x.name.replaceAll("_", " ")} · {x.count}</span>)}</div></div></div>
  </div>;
}
