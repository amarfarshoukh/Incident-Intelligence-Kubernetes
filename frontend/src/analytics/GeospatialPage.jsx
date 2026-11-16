import { useEffect, useState } from "react";
import { MapContainer, TileLayer, CircleMarker, Tooltip } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import apiFetch from "../services/apiFetch";

export default function GeospatialPage() {
  const [data, setData] = useState(null);
  const [type, setType] = useState("");
  const [threat, setThreat] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [error, setError] = useState("");
  const invalidRange = Boolean(startDate && endDate && startDate > endDate);
  useEffect(() => {
    if (invalidRange) return;
    let active = true;
    apiFetch(`/api/analytics/geospatial?${new URLSearchParams({ type, threat, start_date: startDate, end_date: endDate })}`).then(async r => {
      if (!r.ok) throw new Error("Could not load geospatial analysis.");
      return r.json();
    }).then(result => { if (active) { setData(result); setError(""); } })
      .catch(e => { if (active) { setData(null); setError(e.message); } });
    return () => { active = false; };
  }, [type, threat, startDate, endDate, invalidRange]);
  const visibleData = invalidRange ? null : data;
  const categories = visibleData?.categories || [];
  const locations = visibleData?.locations || [];
  return <div className="p-4 md:p-6 text-white">
    <p className="text-xs text-blue-400 uppercase tracking-widest">Spatial intelligence</p>
    <h1 className="text-2xl font-bold mb-1">Geospatial Analysis</h1>
    <p className="text-slate-400 text-sm mb-5">Synthetic demonstration incidents grouped by named location. Marker size shows incident count; no clustering or border-distance model is used.</p>
    <div className="flex flex-wrap gap-2 mb-4">
      <select aria-label="Incident type" value={type} onChange={e => setType(e.target.value)} className="bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-sm"><option value="">All incident types</option>{categories.map(x => <option key={x.name} value={x.name}>{x.name.replaceAll("_", " ")}</option>)}</select>
      <select aria-label="Threat level" value={threat} onChange={e => setThreat(e.target.value)} className="bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-sm"><option value="">All threat levels</option>{["very_low", "low", "medium", "high", "critical"].map(x => <option key={x}>{x}</option>)}</select>
      <label className="text-xs text-slate-400">From<input aria-label="Geospatial from date" type="date" value={startDate} onChange={e => setStartDate(e.target.value)} className="block bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-sm text-white" /></label>
      <label className="text-xs text-slate-400">To<input aria-label="Geospatial to date" type="date" value={endDate} onChange={e => setEndDate(e.target.value)} className="block bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-sm text-white" /></label>
      <div className="bg-[#0f172a] border border-[#2b3444] rounded-lg px-4 py-2 text-sm">{visibleData?.meta.total_incidents ?? "..."} incidents</div>
    </div>
    {(invalidRange || error) && <p role="alert" className="text-red-300 mb-3">{invalidRange ? "Start date must be on or before end date." : error}</p>}
    <div className="grid grid-cols-1 xl:grid-cols-[2fr_1fr] gap-4">
      <div className="bg-[#0f172a] border border-[#2b3444] rounded-2xl overflow-hidden"><div className="p-4 border-b border-[#2b3444] text-sm font-semibold">Incident locations</div><div className="dashboard-dark-map h-[440px]">
        <MapContainer center={[33.8547, 35.8623]} zoom={8} zoomAnimation={false} style={{ height: "100%", width: "100%" }}><TileLayer attribution="&copy; OpenStreetMap contributors" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />{locations.map(x => <CircleMarker key={x.name} center={[x.latitude, x.longitude]} radius={Math.max(8, Math.min(28, 6 + x.count / 3))} pathOptions={{ color: "#3b82f6", fillColor: "#3b82f6", fillOpacity: 0.5 }}><Tooltip>{x.name}: {x.count} incidents</Tooltip></CircleMarker>)}</MapContainer>
      </div></div>
      <div className="bg-[#0f172a] border border-[#2b3444] rounded-2xl p-4"><h2 className="text-sm font-semibold mb-4">Locations by count</h2><div className="space-y-3">{locations.map(x => <div key={x.name}><div className="flex justify-between text-xs mb-1"><span>{x.name}</span><span className="text-slate-400">{x.count} · {x.high_threat} high/critical</span></div><div className="bg-slate-800 h-2 rounded"><div className="bg-blue-500 h-2 rounded" style={{ width: `${100 * x.count / (locations[0]?.count || 1)}%` }} /></div></div>)}</div></div>
    </div>
    <div className="bg-[#0f172a] border border-[#2b3444] rounded-2xl p-4 mt-4"><h2 className="text-sm font-semibold mb-3">Incident types in selected locations</h2><div className="flex flex-wrap gap-2">{categories.map(x => <span key={x.name} className="border border-[#2b3444] bg-[#111827] rounded-lg px-3 py-2 text-xs">{x.name.replaceAll("_", " ")} · {x.count}</span>)}</div></div>
  </div>;
}
