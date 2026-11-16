import { useEffect, useState } from "react";
import { MapContainer, TileLayer, CircleMarker, Popup } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import apiFetch from "../services/apiFetch";

const colors = { critical: "#f43f5e", high: "#f97316", medium: "#eab308", low: "#38bdf8", very_low: "#34d399" };

export default function LiveMap() {
  const [filters, setFilters] = useState({ location: "", category: "", threat: "" });
  const [options, setOptions] = useState({ locations: [], categories: [], threats: [] });
  const [items, setItems] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch("/api/incidents/filters").then(r => r.json()).then(setOptions).catch(() => setError("Could not load map filters."));
  }, []);

  useEffect(() => {
    let active = true;
    const query = new URLSearchParams(filters);
    apiFetch(`/api/incidents/map?${query}`).then(async r => {
      if (!r.ok) throw new Error("Could not load incident markers.");
      return r.json();
    }).then(data => { if (active) { setItems(data.items); setError(""); } })
      .catch(e => { if (active) setError(e.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [filters]);

  function select(key, value) { setLoading(true); setFilters(current => ({ ...current, [key]: value })); }

  return <div className="bg-[#0b0e14] text-white p-4 md:p-6 min-h-full">
    <div className="flex flex-wrap justify-between gap-3 mb-4">
      <div><p className="text-xs uppercase tracking-widest text-blue-400">Incident geography</p>
        <h1 className="text-2xl font-bold">Live Map</h1>
        <p className="text-sm text-slate-400">Database-backed map of synthetic demonstration incidents. This is not a live incident feed.</p></div>
      <div className="bg-[#111827] border border-[#2b3444] rounded-xl px-4 py-2 text-sm">{loading ? "Loading..." : `${items.length} markers`}</div>
    </div>
    <div className="flex flex-wrap gap-2 mb-4">
      {[["location", "All locations", options.locations], ["category", "All categories", options.categories], ["threat", "All threats", options.threats]].map(([key, label, list]) =>
        <select key={key} aria-label={label} value={filters[key]} onChange={e => select(key, e.target.value)} className="bg-[#111827] border border-[#2b3444] rounded-lg px-3 py-2 text-sm text-slate-200 min-w-40">
          <option value="">{label}</option>{list?.map(value => <option key={value} value={value}>{value.replaceAll("_", " ")}</option>)}
        </select>)}
    </div>
    {error && <p role="alert" className="text-red-300 mb-3">{error}</p>}
    <div className="dashboard-dark-map h-[min(68vh,650px)] min-h-[380px] border border-[#2b3444] rounded-2xl overflow-hidden bg-[#111827]">
      <MapContainer center={[33.8547, 35.8623]} zoom={8} zoomAnimation={false} style={{ height: "100%", width: "100%" }}>
        <TileLayer attribution="&copy; OpenStreetMap contributors" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
        {items.map(item => <CircleMarker key={item.id} center={[item.latitude, item.longitude]} radius={6} pathOptions={{ color: colors[item.threat] || "#60a5fa", fillColor: colors[item.threat] || "#60a5fa", fillOpacity: 0.7 }}>
          <Popup><strong>{item.location}</strong><br />{item.category?.replaceAll("_", " ")} · {item.threat}<br />{item.date}<br />{item.text}</Popup>
        </CircleMarker>)}
      </MapContainer>
    </div>
    <p className="text-xs text-slate-500 mt-3">Marker colors indicate threat level. Incidents sharing coordinates overlap; select a location or category to narrow the map.</p>
  </div>;
}
