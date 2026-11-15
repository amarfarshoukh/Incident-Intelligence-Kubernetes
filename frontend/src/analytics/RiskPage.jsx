import { useEffect, useState } from "react";
import { Calendar, Filter, MoreHorizontal, Plus, Minus, Layers, AlertTriangle, X } from "lucide-react";

export default function RiskPage() {
  const [riskData, setRiskData] = useState(null);
  const [filterOptions, setFilterOptions] = useState({ incident_types: [], threat_levels: [] });

  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [threatFilter, setThreatFilter] = useState("");

  const [showFilters, setShowFilters] = useState(false);
  const [showMore, setShowMore] = useState(false);
  const [mapZoom, setMapZoom] = useState(1);
  const [showLayers, setShowLayers] = useState(true);

  // Load filter dropdown options once (real distinct DB values)
  useEffect(() => {
    fetch("http://localhost:5000/api/analytics/risk/filters")
      .then((res) => res.json())
      .then((data) => setFilterOptions(data))
      .catch((err) => console.error(err));
  }, []);

  // Fetch risk data. On first load (no dates chosen yet) the backend
  // defaults to the last 30 days from the latest incident in the DB;
  // we read that resolved range back from meta and store it so the
  // date inputs reflect what's actually being shown.
  useEffect(() => {
    const params = new URLSearchParams();
    if (startDate) params.set("start_date", startDate);
    if (endDate) params.set("end_date", endDate);
    if (typeFilter) params.set("type", typeFilter);
    if (threatFilter) params.set("threat", threatFilter);

const url =
  `http://localhost:5000/api/analytics/risk${
    params.toString() ? "?" + params.toString() : ""
  }`;
    fetch(url)
      .then((res) => res.json())
      .then((data) => {
        setRiskData(data);
        if (!startDate) setStartDate(data.meta.start_date);
        if (!endDate) setEndDate(data.meta.end_date);
      })
      .catch((err) => console.error(err));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startDate, endDate, typeFilter, threatFilter]);

  if (!riskData) {
    return (
      <div className="h-screen flex items-center justify-center bg-[#0b0e14] text-white">
        Loading Risk Assessment...
      </div>
    );
  }

  const riskByArea = riskData.risk_by_area || [];
  const riskGuide = riskData.risk_guide || [];
  const riskDrivers = riskData.risk_drivers || [];
  const sectorRadar = riskData.sector_radar || [];
  const riskTrendByArea = riskData.risk_trend_by_area || [];
  const scenarios = riskData.scenarios || [];
  const populationExposure = riskData.population_exposure || [];
  const riskAlerts = riskData.risk_alerts || [];
  const terrainPoints = riskData.terrain_points || [];
  const overallScore = riskData.risk_score_distribution?.score ?? 0;
  const overallLevel = riskData.risk_score_distribution?.level ?? "Very Low";

  const maxDriver = 1.0;

  const radarPoints = (data, key, scale, cx, cy, r) => {
    const n = data.length || 1;
    return data
      .map((d, i) => {
        const angle = (Math.PI * 2 * i) / n - Math.PI / 2;
        const dist = (d[key] / scale) * r;
        const x = cx + dist * Math.cos(angle);
        const y = cy + dist * Math.sin(angle);
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
  };

  const conic = (() => {
    let acc = 0;
    const stops = populationExposure.map((d) => {
      const pctNum = parseFloat(d.pct) || 0;
      const start = acc;
      acc += pctNum;
      return `${d.color} ${start}% ${acc}%`;
    });
    if (!stops.length) return "conic-gradient(#1a1f29 0% 100%)";
    return `conic-gradient(${stops.join(",")})`;
  })();

  // Gauge arc position for the overall score (0-100 mapped onto the
  // semi-circular needle path used by the original static gauge)
  const gaugeAngle = (overallScore / 100) * 180;

  const handleResetFilters = () => {
    setTypeFilter("");
    setThreatFilter("");
    setShowFilters(false);
  };

  const handleExport = () => {
    const params = new URLSearchParams();
    if (startDate) params.set("start_date", startDate);
    if (endDate) params.set("end_date", endDate);
    if (typeFilter) params.set("type", typeFilter);
    if (threatFilter) params.set("threat", threatFilter);
window.open(
  `http://localhost:5000/api/analytics/risk?${params.toString()}&format=export`,
  "_blank"
);
    setShowMore(false);
  };

  return (
    <div className="h-screen bg-[#0b0e14] text-white font-sans flex flex-col overflow-hidden relative">
      <div className="flex-1 p-3 flex flex-col gap-2 overflow-hidden min-h-0">
        {/* HEADER */}
        <div className="flex items-center justify-between shrink-0 relative">
          <div>
            <h1 className="text-xl font-bold tracking-wide">RISK ASSESSMENT</h1>
            <p className="text-slate-500 text-xs mt-0.5">
              Evaluate, prioritize, and monitor risk levels across areas, sectors, and populations.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <div className="flex items-center gap-2 text-xs text-slate-300 border border-[#2b3444] bg-[#1a1f29] px-3 py-2 rounded-lg">
              <Calendar size={14} />
              <input
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="bg-transparent outline-none text-slate-300 [&::-webkit-calendar-picker-indicator]:invert [&::-webkit-calendar-picker-indicator]:opacity-70 cursor-pointer"
              />
              <span className="text-slate-500">-</span>
              <input
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="bg-transparent outline-none text-slate-300 [&::-webkit-calendar-picker-indicator]:invert [&::-webkit-calendar-picker-indicator]:opacity-70 cursor-pointer"
              />
            </div>

            <div className="relative">
              <button
                onClick={() => setShowFilters((v) => !v)}
                className={`flex items-center gap-2 text-xs border px-3 py-2 rounded-lg hover:bg-[#222836] ${
                  typeFilter || threatFilter
                    ? "text-blue-300 border-blue-500/50 bg-blue-500/10"
                    : "text-slate-300 border-[#2b3444] bg-[#1a1f29]"
                }`}
              >
                <Filter size={14} />
                Filters
                {(typeFilter || threatFilter) && (
                  <span className="w-1.5 h-1.5 rounded-full bg-blue-400" />
                )}
              </button>

              {showFilters && (
                <div className="absolute right-0 top-full mt-1 w-56 bg-[#11151f] border border-[#2b3444] rounded-lg p-3 z-30 shadow-xl">
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-[10px] text-slate-400 font-semibold">FILTERS</span>
                    <button onClick={() => setShowFilters(false)} className="text-slate-500 hover:text-white">
                      <X size={12} />
                    </button>
                  </div>

                  <label className="text-[9px] text-slate-500">Incident Type</label>
                  <select
                    value={typeFilter}
                    onChange={(e) => setTypeFilter(e.target.value)}
                    className="w-full bg-[#0d1017] border border-[#2b3444] rounded-md text-[10px] text-slate-200 px-2 py-1.5 mt-1 mb-2 outline-none"
                  >
                    <option value="">All Types</option>
                    {filterOptions.incident_types.map((t) => (
                      <option key={t} value={t}>{t}</option>
                    ))}
                  </select>

                  <label className="text-[9px] text-slate-500">Threat Level</label>
                  <select
                    value={threatFilter}
                    onChange={(e) => setThreatFilter(e.target.value)}
                    className="w-full bg-[#0d1017] border border-[#2b3444] rounded-md text-[10px] text-slate-200 px-2 py-1.5 mt-1 mb-3 outline-none"
                  >
                    <option value="">All Threat Levels</option>
                    {filterOptions.threat_levels.map((t) => (
                      <option key={t} value={t}>{t}</option>
                    ))}
                  </select>

                  <button
                    onClick={handleResetFilters}
                    className="w-full text-[10px] text-slate-300 border border-[#2b3444] rounded-md py-1.5 hover:bg-[#1a1f29]"
                  >
                    Reset Filters
                  </button>
                </div>
              )}
            </div>

            <div className="relative">
              <button
                onClick={() => setShowMore((v) => !v)}
                className="w-8 h-8 flex items-center justify-center text-slate-400 border border-[#2b3444] bg-[#1a1f29] rounded-lg hover:bg-[#222836]"
              >
                <MoreHorizontal size={14} />
              </button>

              {showMore && (
                <div className="absolute right-0 top-full mt-1 w-44 bg-[#11151f] border border-[#2b3444] rounded-lg py-1 z-30 shadow-xl">
                  <button
                    onClick={handleExport}
                    className="w-full text-left text-[11px] text-slate-300 px-3 py-2 hover:bg-[#1a1f29]"
                  >
                    Export Risk Report
                  </button>
                  <button
                    onClick={() => window.location.reload()}
                    className="w-full text-left text-[11px] text-slate-300 px-3 py-2 hover:bg-[#1a1f29]"
                  >
                    Refresh Data
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* ROW 1: Risk by area | Score distribution | Driver impact */}
        <div className="grid grid-cols-12 gap-2 flex-[1.5] min-h-0">
          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 shrink-0">
              RISK LEVEL BY AREA <span className="text-slate-500 font-normal">(Composite Risk Index)</span>
            </h3>
            <div className="flex-1 relative min-h-0">
              <div className="absolute top-1 left-1 flex flex-col gap-1 z-10">
                <button
                  onClick={() => setMapZoom((z) => Math.min(z + 0.25, 3))}
                  className="w-6 h-6 bg-[#111827] border border-[#2b3444] rounded flex items-center justify-center text-slate-400 hover:bg-[#1a1f29]"
                >
                  <Plus size={11} />
                </button>
                <button
                  onClick={() => setMapZoom((z) => Math.max(z - 0.25, 1))}
                  className="w-6 h-6 bg-[#111827] border border-[#2b3444] rounded flex items-center justify-center text-slate-400 hover:bg-[#1a1f29]"
                >
                  <Minus size={11} />
                </button>
                <button
                  onClick={() => setShowLayers((v) => !v)}
                  className={`w-6 h-6 border border-[#2b3444] rounded flex items-center justify-center hover:bg-[#1a1f29] ${
                    showLayers ? "bg-blue-600 text-white" : "bg-[#111827] text-slate-400"
                  }`}
                >
                  <Layers size={11} />
                </button>
              </div>
              <svg
                viewBox="0 0 330 370"
                className="w-full h-full"
                style={{ transform: `scale(${mapZoom})`, transformOrigin: "50% 50%", transition: "transform 0.15s" }}
              >
                {riskByArea.map((a) => (
                  <g key={a.name}>
                    <path d={a.path} fill={a.color} fillOpacity={showLayers ? 0.75 : 0.25} stroke="#0b0e14" strokeWidth="2" />
                  </g>
                ))}
                <text x="260" y="40" fontSize="11" fill="#e2e8f0" fontWeight="bold">Akkar</text>
                <text x="175" y="65" fontSize="11" fill="#e2e8f0" fontWeight="bold">North</text>
                <text x="140" y="105" fontSize="11" fill="#e2e8f0" fontWeight="bold">Mount Lebanon</text>
                <text x="65" y="160" fontSize="10" fill="#e2e8f0">Beirut</text>
                <text x="185" y="175" fontSize="10" fill="#e2e8f0">Beqaa</text>
                <text x="70" y="255" fontSize="10" fill="#e2e8f0">South</text>
                <text x="90" y="305" fontSize="10" fill="#e2e8f0">Nabatieh</text>
              </svg>
              {showLayers && (
                <div className="absolute bottom-1 right-1 bg-[#11151f]/90 border border-[#2b3444] rounded-lg px-2.5 py-2 text-[9px] w-[110px]">
                  <div className="text-slate-300 font-semibold mb-1.5">Risk Level</div>
                  <div className="space-y-1 text-slate-300">
                    <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-red-500" />Very High</div>
                    <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-orange-500" />High</div>
                    <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-yellow-500" />Medium</div>
                    <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-lime-500" />Low</div>
                    <div className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-green-600" />Very Low</div>
                  </div>
                </div>
              )}
            </div>
          </div>

          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 shrink-0">RISK SCORE DISTRIBUTION</h3>
            <div className="flex-1 flex flex-col items-center justify-center min-h-0">
              <svg viewBox="0 0 200 110" className="w-44 h-24">
                <path d="M 15 100 A 85 85 0 0 1 70 22" fill="none" stroke="#22c55e" strokeWidth="14" strokeLinecap="round" />
                <path d="M 70 22 A 85 85 0 0 1 130 22" fill="none" stroke="#eab308" strokeWidth="14" strokeLinecap="round" />
                <path d="M 130 22 A 85 85 0 0 1 185 100" fill="none" stroke="#ef4444" strokeWidth="14" strokeLinecap="round" />
                <text x="15" y="100" fontSize="8" fill="#64748b">0</text>
                <text x="58" y="14" fontSize="8" fill="#64748b">25</text>
                <text x="93" y="10" fontSize="8" fill="#64748b">50</text>
                <text x="128" y="14" fontSize="8" fill="#64748b">75</text>
                <text x="178" y="100" fontSize="8" fill="#64748b">100</text>
                <g transform={`rotate(${gaugeAngle - 90} 100 100)`}>
                  <line x1="100" y1="100" x2="100" y2="30" stroke="#e2e8f0" strokeWidth="2" />
                  <circle cx="100" cy="100" r="4" fill="#e2e8f0" />
                </g>
              </svg>
              <div className="text-center -mt-2">
                <div className="text-3xl font-bold text-white">{overallScore}</div>
                <div className="text-orange-400 text-[10px] font-semibold">{overallLevel} Risk</div>
                <div className="text-slate-500 text-[8px] mt-0.5">Risk Score (0-100)</div>
              </div>
            </div>
            <div className="bg-[#111827] border border-[#2b3444] rounded-lg p-2 mt-1 shrink-0">
              <div className="text-[8px] text-slate-400 mb-1">RISK SCORE GUIDE</div>
              <div className="space-y-0.5 text-[8px]">
                {riskGuide.map((g) => (
                  <div key={g.range} className="flex justify-between">
                    <span className="text-slate-400">{g.range}</span>
                    <span className={g.color}>{g.level}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 shrink-0">RISK DRIVERS IMPACT</h3>
            <div className="flex-1 flex flex-col gap-1 min-h-0 overflow-y-auto pr-1">
              {riskDrivers.map((d) => (
                <div key={d.label} className="flex items-center gap-1.5 text-[9px]">
                  <span className="text-slate-300 w-24 shrink-0 text-[8px] truncate text-right">{d.label}</span>
                  <div className="flex-1 h-2 bg-[#111827] rounded-full relative overflow-hidden">
                    <div className="absolute left-1/2 top-0 bottom-0 w-px bg-slate-600" />
                    <div
                      className={`h-full ${d.color} rounded-full absolute`}
                      style={{
                        width: `${(Math.abs(d.value) / maxDriver) * 50}%`,
                        left: d.value >= 0 ? "50%" : `${50 - (Math.abs(d.value) / maxDriver) * 50}%`,
                      }}
                    />
                  </div>
                  <span className="text-slate-300 w-8 text-right shrink-0">{d.value.toFixed(2)}</span>
                </div>
              ))}
            </div>
            <div className="flex justify-between text-[7px] text-slate-500 mt-1 shrink-0">
              <span>0</span><span>0.2</span><span>0.4</span><span>0.6</span><span>0.8</span><span>1.0</span>
            </div>
            <div className="flex items-center justify-center gap-3 mt-1 text-[8px] text-slate-400 shrink-0">
              <span className="flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-red-500" />Risk Increasing</span>
              <span className="flex items-center gap-1"><span className="w-1.5 h-1.5 rounded-full bg-blue-500" />Risk Mitigating</span>
            </div>
          </div>
        </div>

        {/* ROW 2: Risk over space | Risk by sector | Risk trend by area */}
        <div className="grid grid-cols-12 gap-2 flex-[1.5] min-h-0">
          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 shrink-0">
              RISK OVER SPACE <span className="text-slate-500 font-normal">(TOP LOCATIONS)</span>
            </h3>
            <div className="flex-1 relative min-h-0">
              <svg viewBox="0 0 260 260" className="w-full h-full">
                <rect x="0" y="0" width="260" height="260" fill="#0a0f1a" />
                <div className="absolute top-1 left-1 flex flex-col gap-1 z-10">
  <button
    onClick={() => setTerrainZoom(z => Math.min(5, z * 1.25))}
    className="w-6 h-6 bg-[#111827] border border-[#2b3444] rounded flex items-center justify-center"
  >
    <Plus size={11} />
  </button>

  <button
    onClick={() => setTerrainZoom(z => Math.max(1, z * 0.8))}
    className="w-6 h-6 bg-[#111827] border border-[#2b3444] rounded flex items-center justify-center"
  >
    <Minus size={11} />
  </button>
</div>
                {terrainPoints.map((p, i) => (
                  <circle key={i} cx={p.x} cy={p.y} r={p.r} fill={p.color} opacity="0.55" style={{ filter: "blur(4px)" }} />
                ))}
                {terrainPoints.map((p, i) => (
                  <circle key={"c" + i} cx={p.x} cy={p.y} r={p.r / 3} fill={p.color} opacity="0.9" />
                ))}
                {terrainPoints.slice(0, 7).map((p, i) => (
                  <text key={"t" + i} x={p.x + 6} y={p.y - p.r - 2} fontSize="8" fill="#cbd5e1">
                    {p.name}
                  </text>
                ))}
              </svg>
              <div className="absolute top-1 right-1 text-[8px] text-slate-400 flex flex-col items-center">
                <span>High Risk</span>
                <div className="w-1.5 h-16 rounded-full bg-gradient-to-b from-red-500 via-yellow-500 to-green-500 my-1" />
                <span>Low Risk</span>
              </div>
              {terrainPoints.length === 0 && (
                <div className="absolute inset-0 flex items-center justify-center text-slate-500 text-[10px]">
                  No geo-tagged incidents in this range
                </div>
              )}
            </div>
          </div>

          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 shrink-0">RISK BY SECTOR</h3>
            <div className="flex-1 min-h-0">
              <svg viewBox="0 0 220 220" className="w-full h-full">
                {[20, 40, 60, 80, 100].map((r) => (
                  <polygon
                    key={r}
                    points={radarPoints(sectorRadar.map(() => ({ v: r })), "v", 100, 110, 110, 85)}
                    fill="none"
                    stroke="#2b3444"
                    strokeWidth="0.5"
                  />
                ))}
                {sectorRadar.map((d, i) => {
                  const angle = (Math.PI * 2 * i) / sectorRadar.length - Math.PI / 2;
                  const x = 110 + 95 * Math.cos(angle);
                  const y = 110 + 95 * Math.sin(angle);
                  return (
                    <text key={d.label} x={x} y={y} fontSize="9" fill="#94a3b8" textAnchor="middle">
                      {d.label}
                    </text>
                  );
                })}
                <polygon
                  points={radarPoints(sectorRadar, "threshold", 100, 110, 110, 85)}
                  fill="none"
                  stroke="#64748b"
                  strokeWidth="1.5"
                  strokeDasharray="4 3"
                />
                <polygon
                  points={radarPoints(sectorRadar, "current", 100, 110, 110, 85)}
                  fill="#ef4444"
                  fillOpacity="0.25"
                  stroke="#ef4444"
                  strokeWidth="2"
                />
              </svg>
            </div>
            <div className="flex items-center justify-center gap-4 text-[9px] text-slate-400 mt-1 shrink-0">
              <span className="flex items-center gap-1"><span className="w-2 h-0.5 bg-red-500" />Current Risk</span>
              <span className="flex items-center gap-1"><span className="w-2 h-0.5 border-t border-dashed border-slate-500" />Acceptable Threshold</span>
            </div>
          </div>

          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 shrink-0">
              RISK TREND BY AREA <span className="text-slate-500 font-normal">(vs Previous Period)</span>
            </h3>
            <div className="grid grid-cols-[1fr_auto_auto_auto_auto] gap-x-2 text-[7px] text-slate-500 mb-1 shrink-0">
              <span>Area</span><span>Now</span><span>Prev</span><span>Change</span><span>Trend</span>
            </div>
            <div className="flex-1 flex flex-col justify-between min-h-0">
              {riskTrendByArea.map((r) => (
                <div key={r.area} className="grid grid-cols-[1fr_auto_auto_auto_auto] gap-x-2 items-center text-[9px]">
                  <span className="text-white truncate">{r.area}</span>
                  <span className="text-slate-300">{r.score_current}</span>
                  <span className="text-slate-500">{r.score_previous}</span>
                  <span className={r.trend === "up" ? "text-red-400 font-semibold" : "text-emerald-400 font-semibold"}>{r.change}</span>
                  <svg viewBox="0 0 50 16" className="w-10 h-4">
                    <polyline
                      points={r.trend === "up" ? "0,12 12,10 24,11 36,5 50,2" : "0,4 12,6 24,5 36,10 50,12"}
                      fill="none"
                      stroke={r.trend === "up" ? "#ef4444" : "#22c55e"}
                      strokeWidth="1.5"
                    />
                  </svg>
                </div>
              ))}
              {riskTrendByArea.length === 0 && (
                <div className="text-center text-slate-500 text-[9px]">No comparable data for previous period</div>
              )}
            </div>
            <div className="text-[7px] text-slate-500 mt-1 shrink-0">Risk Score: 0 (Very Low) – 100 (Very High)</div>
          </div>
        </div>

        {/* ROW 3: Scenario simulation | Population exposure | Risk alerts */}
        <div className="grid grid-cols-12 gap-2 flex-1 min-h-0">
          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1.5 shrink-0">RISK SCENARIO SIMULATION</h3>
            <div className="flex-1 flex gap-1 min-h-0 overflow-hidden">
              {scenarios.map((s, i) => (
                <div key={s.name} className="flex items-center flex-1 min-w-0 gap-1">
                  <div className="flex-1 bg-[#111827] border border-[#2b3444] rounded-lg px-2 py-1.5 flex flex-col justify-between min-w-0 overflow-hidden">
                    <div className="text-[9px] text-slate-300 font-semibold truncate">{s.name}</div>
                    <div className="text-[9px] text-slate-500 mb-1">{s.sub}</div>
                    <svg viewBox="0 0 90 18" className="w-full h-5 my-1 shrink-0">
                      <polyline points={s.points} fill="none" stroke={s.color} strokeWidth="1.5" />
                    </svg>
                    <div className="text-[6px] text-slate-500">Projected Risk Score</div>
                    <div className="text-lg font-bold" style={{ color: s.color }}>{s.score}</div>
                  </div>
                  {i < scenarios.length - 1 && <span className="text-slate-600 text-xs shrink-0">›</span>}
                </div>
              ))}
            </div>
          </div>

          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
            <h3 className="text-white font-bold text-xs tracking-wide mb-1 shrink-0">POPULATION EXPOSURE TO HIGH RISK</h3>
            <div className="flex-1 flex items-center gap-3 min-h-0">
              <div
                className="w-24 h-24 rounded-full flex items-center justify-center shrink-0"
                style={{ background: conic }}
              >
                <div className="w-14 h-14 rounded-full bg-[#1a1f29] flex flex-col items-center justify-center">
                  <span className="text-white font-bold text-[13px]">{riskData.meta.total_incidents.toLocaleString()}</span>
                  <span className="text-[7px] text-slate-500">Incidents</span>
                </div>
              </div>
              <div className="space-y-1.5 text-[9px] flex-1 min-w-0">
                {populationExposure.map((p) => (
                  <div key={p.label} className="flex items-center justify-between gap-1">
                    <span className="flex items-center gap-1.5 text-slate-300">
                      <span className="w-2 h-2 rounded-full shrink-0" style={{ background: p.color }} />
                      {p.label}
                    </span>
                    <span className="text-white font-semibold whitespace-nowrap">{p.value} ({p.pct})</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="col-span-4 bg-[#1a1f29] border border-[#2b3444] rounded-xl p-3 flex flex-col min-h-0">
  <h3 className="text-white font-bold text-xs tracking-wide mb-1 shrink-0">
    RISK ALERTS <span className="text-slate-500 font-normal">(Top Priority Areas)</span>
  </h3>

  <div
    className="
      flex-1
      flex flex-col gap-1
      min-h-0
      overflow-y-auto
      pr-1
    "
  >
    {riskAlerts.map((a) => (
      <div
        key={a.area}
        className="flex items-center justify-between gap-2 shrink-0"
      >
        <div className="flex items-center gap-1.5 min-w-0">
          <AlertTriangle
            size={11}
            className="text-orange-400 shrink-0"
          />
          <span className="text-[9px] text-white truncate">
            {a.area}
          </span>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <span className={`text-[8px] font-semibold ${a.color}`}>
            {a.level}
          </span>
          <span className="text-[8px] text-slate-500">
            {a.trend}
          </span>
        </div>
      </div>
    ))}

    {riskAlerts.length === 0 && (
      <div className="text-center text-slate-500 text-[9px]">
        No high-priority areas in this range
      </div>
    )}
  </div>
</div>
        </div>
      </div>

      {(showFilters || showMore) && (
        <div
          className="fixed inset-0 z-20"
          onClick={() => {
            setShowFilters(false);
            setShowMore(false);
          }}
        />
      )}
    </div>
  );
}
