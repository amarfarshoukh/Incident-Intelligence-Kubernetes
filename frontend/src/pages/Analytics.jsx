import { useState } from "react";

import {
  LayoutDashboard,
  BarChart3,
  Layers,
  MapPin,
  Flame,
  GitCompareArrows,
  Database,
  Download,
} from "lucide-react";

import OverviewPage from "../analytics/OverviewPage";
import IncidentTrendsPage from "../analytics/IncidentTrendsPage";
import IncidentTypesPage from "../analytics/IncidentTypesPage";
import GeospatialPage from "../analytics/GeospatialPage";
import HeatmapsPage from "../analytics/HeatmapsPage";
import CorrelationPage from "../analytics/CorrelationPage";
import DataSourcesPage from "../analytics/DataSourcesPage";
import GISExport from "../analytics/GISExport";

export default function Analytics() {

  const [activeTab, setActiveTab] = useState("overview");

  const tabs = [
    {
      id: "overview",
      label: "Overview",
      icon: LayoutDashboard,
    },
    {
      id: "incident-trends",
      label: "Incident Trends",
      icon: BarChart3,
    },
    {
      id: "incident-types",
      label: "Incident Types",
      icon: Layers,
    },
    { id: "geospatial", label: "Geospatial Analysis", icon: MapPin },
    { id: "heatmaps", label: "Heatmaps", icon: Flame },
    { id: "correlations", label: "Correlations", icon: GitCompareArrows },
    { id: "data-sources", label: "Data Sources", icon: Database },
    { id: "gis-export", label: "GIS Data Export", icon: Download },
  ];

  return (
    <div className="flex flex-col sm:flex-row min-h-screen bg-[#0b0e14] text-white overflow-x-auto">

      
    {/* LEFT SIDEBAR */}

    <div className="w-full sm:w-[190px] p-3 shrink-0">

    <div className="bg-[#0f172a] border border-[#2b3444] rounded-xl p-3 h-fit">

        <h2 className="text-[10px] uppercase tracking-wider text-slate-500 font-bold mb-3 px-2">
        Analytics
        </h2>

        <div className="flex flex-wrap sm:block gap-1 mt-2">

        {tabs.map((tab) => {

            const Icon = tab.icon;

            return (
            <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`w-auto sm:w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-[13px] transition
                ${
                activeTab === tab.id
? "bg-green-950 text-green-300 border border-green-800"
: "text-slate-300 hover:bg-[#1f2937]"
                }`}
            >
                <Icon size={14} />
                {tab.label}
            </button>
            );

        })}

        </div>

    </div>

    </div>

      {/* RIGHT CONTENT */}

      <div className="flex-1 overflow-auto">

        {activeTab === "overview" && <OverviewPage />}

        {activeTab === "incident-trends" && (
          <IncidentTrendsPage />
        )}

        {activeTab === "incident-types" && (
          <IncidentTypesPage />
        )}
        {activeTab === "geospatial" && <GeospatialPage />}
        {activeTab === "heatmaps" && <HeatmapsPage />}
        {activeTab === "correlations" && <CorrelationPage />}
        {activeTab === "data-sources" && <DataSourcesPage />}
        {activeTab === "gis-export" && <GISExport />}



      </div>

    </div>
     

  );
  
}
