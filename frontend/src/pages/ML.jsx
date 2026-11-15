import apiFetch from "../services/apiFetch";
import { useEffect, useMemo, useState } from "react";
import {
  Database,
  ShieldCheck,
  SlidersHorizontal,
  Tags,
  Network,
  GitMerge,
  Layers,
  Brain,
  Award,
  Search,
  AlertTriangle,
  Flame,
  FileText,
  MapPin,
  Combine,
  Languages,
  Globe2,
  Bot,
  CheckCircle2,
  ArrowRight,
  RefreshCw,
  Activity,
  Workflow,
  X,
  Eye,
} from "lucide-react";

const API_BASE = "/api";

const ICONS = {
  Database,
  ShieldCheck,
  SlidersHorizontal,
  Tags,
  Network,
  GitMerge,
  Layers,
  Brain,
  Award,
  Search,
  AlertTriangle,
  Flame,
  FileText,
  MapPin,
  Combine,
  Languages,
  Globe2,
  Bot,
};

function fmt(n) {
  if (n === null || n === undefined) return "—";
  if (typeof n === "string") return n;
  return Number(n).toLocaleString();
}

function pct(n) {
  if (n === null || n === undefined) return "—";
  return `${Number(n).toFixed(2)}%`;
}

function Spinner() {
  return (
    <div className="flex items-center justify-center h-full py-10">
      <div className="w-7 h-7 border-2 border-slate-600 border-t-violet-400 rounded-full animate-spin" />
    </div>
  );
}

function StatusPill({ status }) {
  const map = {
    Completed: "bg-emerald-500/15 text-emerald-400 border-emerald-500/25",
    Selected: "bg-violet-500/15 text-violet-400 border-violet-500/25",
    "Best Model": "bg-amber-500/15 text-amber-400 border-amber-500/25",
    Improved: "bg-orange-500/15 text-orange-400 border-orange-500/25",
    Integrated: "bg-pink-500/15 text-pink-400 border-pink-500/25",
    Ready: "bg-blue-500/15 text-blue-400 border-blue-500/25",
    Evaluation: "bg-purple-500/15 text-purple-400 border-purple-500/25",
    Connected: "bg-emerald-500/15 text-emerald-400 border-emerald-500/25",
  };

  return (
    <span
      className={`px-2 py-0.5 rounded-full border text-[9px] font-semibold whitespace-nowrap ${
        map[status] || "bg-slate-500/15 text-slate-400 border-slate-500/25"
      }`}
    >
      {status}
    </span>
  );
}

function MetricCard({
  title,
  value,
  subtitle,
  icon: Icon,
  color = "text-violet-400",
  bg = "bg-violet-500/15",
}) {
  return (
    <div className="bg-[#11151f] border border-[#1c2230] rounded-xl p-3 flex items-center gap-3 min-w-0">
      <div
        className={`w-10 h-10 rounded-xl ${bg} ${color} flex items-center justify-center shrink-0`}
      >
        <Icon size={18} />
      </div>

      <div className="min-w-0">
        <div className="text-[10px] text-slate-500 uppercase tracking-wide truncate">
          {title}
        </div>
        <div className="text-lg font-bold text-white leading-tight truncate">
          {value}
        </div>
        <div className="text-[9px] text-slate-500 truncate">{subtitle}</div>
      </div>
    </div>
  );
}

function LayerCard({ layer, selected, onClick }) {
  const Icon = ICONS[layer.icon] || Activity;

  return (
    <button
      onClick={onClick}
          className={`text-left rounded-xl border p-4 transition flex flex-col min-h-[205px] ${        selected
          ? "bg-violet-900/25 border-violet-500 shadow-lg shadow-violet-950/20"
          : "bg-[#11151f] border-[#1c2230] hover:border-slate-600"
      }`}
    >
      <div className="flex items-start justify-between gap-3 mb-2">
        <div className="flex items-center gap-2 min-w-0">
          <div
            className="w-11 h-11 rounded-xl flex items-center justify-center shrink-0"
            style={{
              backgroundColor: `${layer.color}22`,
              color: layer.color,
            }}
          >
            <Icon size={21} />
          </div>

          <div className="min-w-0 flex-1">
            <div className="text-xs text-slate-500 font-semibold">
              {layer.layer}
            </div>
            <div className="text-sm text-white font-bold leading-tight line-clamp-2 break-words">
              {layer.short_title}
            </div>
          </div>
        </div>

        <StatusPill status={layer.status} />
      </div>

      <div className="text-[10px] text-slate-400 leading-relaxed line-clamp-3 mb-2">
        {layer.purpose}
      </div>

      <div className="mt-auto bg-[#0b0e14] border border-[#1c2230] rounded-lg p-2">
        <div className="text-[10px] text-slate-500 uppercase tracking-wide">
          {layer.main_metric_label}
        </div>
        <div className="text-lg font-bold text-white">
          {layer.main_metric_value}
        </div>
        <div className="text-[10px] text-slate-500 truncate">
          {layer.output}
        </div>
      </div>
    </button>
  );
}

function SelectedLayerDetails({ layer }) {
  if (!layer) return null;

  const Icon = ICONS[layer.icon] || Activity;

  const rows = [
    ["Layer", layer.layer],
    ["Category", layer.category],
    ["Status", layer.status],
    ["Model / Method", layer.model],
    ["Main Metric", `${layer.main_metric_label}: ${layer.main_metric_value}`],
    ["Output", layer.output],
  ];

  if (layer.accuracy !== null && layer.accuracy !== undefined)
    rows.push(["Accuracy", pct(layer.accuracy)]);

  if (layer.macro_f1 !== null && layer.macro_f1 !== undefined)
    rows.push(["Macro F1", pct(layer.macro_f1)]);

  if (layer.weighted_f1 !== null && layer.weighted_f1 !== undefined)
    rows.push(["Weighted F1", pct(layer.weighted_f1)]);

  if (layer.recall !== null && layer.recall !== undefined)
    rows.push(["Recall", pct(layer.recall)]);

  if (layer.precision !== null && layer.precision !== undefined)
    rows.push(["Precision", pct(layer.precision)]);

  if (layer.threat_accuracy !== null && layer.threat_accuracy !== undefined)
    rows.push(["Threat Accuracy", pct(layer.threat_accuracy)]);

  if (layer.location_accuracy !== null && layer.location_accuracy !== undefined)
    rows.push(["Location Accuracy", pct(layer.location_accuracy)]);

  if (layer.top10 !== null && layer.top10 !== undefined)
    rows.push(["Top-10 Retrieval", pct(layer.top10)]);

  if (layer.end_to_end !== null && layer.end_to_end !== undefined)
    rows.push(["End-to-End", pct(layer.end_to_end)]);

  return (
    <div className="bg-[#11151f] border border-[#1c2230] rounded-xl p-3 flex flex-col min-h-0">
      <div className="flex items-center justify-between gap-2 mb-2 shrink-0">
        <h3 className="text-white font-bold text-sm tracking-wide">
          SELECTED LAYER DETAILS
        </h3>
        <StatusPill status={layer.status} />
      </div>

      <div className="flex items-center gap-3 mb-3 shrink-0">
        <div
          className="w-12 h-12 rounded-xl flex items-center justify-center shrink-0"
          style={{
            backgroundColor: `${layer.color}22`,
            color: layer.color,
          }}
        >
          <Icon size={22} />
        </div>

        <div className="min-w-0">
          <div className="text-base font-bold text-white truncate">
            {layer.title}
          </div>
          <div className="text-xs text-slate-500 leading-relaxed line-clamp-2">
            {layer.purpose}
          </div>
        </div>
      </div>

      <div
        className="flex-1 overflow-y-auto space-y-1.5 pr-1"
        style={{
          scrollbarWidth: "thin",
          scrollbarColor: "#2b3444 transparent",
        }}
      >
        {rows.map(([label, value]) => (
          <div
            key={label}
              className="flex justify-between gap-3 text-xs border-b border-[#1c2230] pb-1.5"          >
            <span className="text-slate-500 shrink-0">{label}</span>
            <span className="text-slate-200 text-right font-medium">
              {value}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

function RetrievalComparison({ data }) {
  return (
    <div className="bg-[#11151f] border border-[#1c2230] rounded-xl p-3 flex flex-col min-h-0 overflow-hidden">
      <div className="flex items-center justify-between gap-2 mb-2 shrink-0">
        <h3 className="text-white font-bold text-xs tracking-wide">
          RETRIEVAL INTELLIGENCE
        </h3>
        <span className="text-[9px] text-cyan-300 bg-cyan-500/10 border border-cyan-500/20 rounded-full px-2 py-0.5">
          Semantic Search
        </span>
      </div>

      <div className="grid grid-cols-3 gap-1.5 flex-1 min-h-0 overflow-hidden">
        {data.map((row) => (
          <div
            key={row.label}
            className="bg-[#0b0e14] border border-[#1c2230] rounded-xl px-2.5 py-2 flex flex-col min-h-0 overflow-hidden"
          >
            <div className="flex items-start justify-between gap-1.5 mb-2 shrink-0">
              <div className="min-w-0">
                <div className="text-[12px] text-white font-bold leading-tight truncate">
                  {row.label}
                </div>
                <div className="text-[9px] text-slate-500 leading-tight mt-0.5">
                  Retrieval score
                </div>
              </div>

              <Search size={12} className="text-cyan-400 shrink-0 mt-0.5" />
            </div>

            <div className="flex-1 flex flex-col justify-evenly gap-1.5 min-h-0">
              {[
                ["Top-1", row.top1],
                ["Top-5", row.top5],
                ["Top-10", row.top10],
              ].map(([label, value]) => (
                <div key={label} className="min-w-0">
                  <div className="flex justify-between items-center text-[10px] mb-0.5 gap-1">
                    <span className="text-slate-400 shrink-0">{label}</span>
                    <span className="text-white font-semibold text-[10px] shrink-0">
                      {pct(value)}
                    </span>
                  </div>

                  <div className="h-1.5 bg-[#1c2230] rounded-full overflow-hidden">
                    <div
                      className="h-full bg-cyan-500 rounded-full"
                      style={{
                        width: `${value}%`,
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function WorkflowStrip({ workflow }) {
  return (
    <div className="bg-[#11151f] border border-[#1c2230] rounded-xl px-3 py-2 shrink-0">
      <div className="flex items-center gap-2 mb-2">
        <Workflow size={14} className="text-violet-400" />
        <h3 className="text-white font-bold text-sm tracking-wide">
          END-TO-END PIPELINE WORKFLOW
        </h3>
      </div>

     <div className="flex items-center justify-between gap-1 w-full overflow-hidden">
  {workflow.map((step, i) => (
    <div
      key={`${step}-${i}`}
      className="flex items-center min-w-0 flex-1"
    >
      <div className="bg-[#0b0e14] border border-[#263044] rounded-lg px-2.5 py-1.5 text-[10px] text-slate-100 font-bold whitespace-nowrap text-center w-full">
        {step}
      </div>

      {i < workflow.length - 1 && (
        <ArrowRight
          size={14}
          className="text-slate-600 mx-1 shrink-0"
        />
      )}
    </div>
  ))}
</div>
    </div>
  );
}

function LayersPopup({ layers, selectedLayer, setSelectedId, onClose }) {
  return (
    <div
      className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center"
      onClick={onClose}
    >
      <div
className="w-[90vw] h-[90vh] bg-[#0b0e14] border border-[#263044] rounded-2xl shadow-2xl p-5 flex flex-col gap-4"        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between shrink-0">
          <div>
            <h2 className="text-2xl font-bold tracking-wide text-white">
              PROJECT AI / ML LAYERS EXPLORER
            </h2>
            <p className="text-sm text-slate-400 mt-1">
              Click any layer to inspect its purpose, model, metrics, and output.
            </p>
          </div>

          <button
            onClick={onClose}
            className="w-8 h-8 rounded-lg bg-[#11151f] border border-[#263044] text-slate-400 hover:text-white hover:border-violet-500 flex items-center justify-center"
          >
            <X size={16} />
          </button>
        </div>

        <div className="grid grid-cols-[1.8fr_1fr] gap-3 flex-1 min-h-0">
          <div
            className="grid grid-cols-3 gap-2 overflow-y-auto pr-1"
            style={{
              scrollbarWidth: "thin",
              scrollbarColor: "#2b3444 transparent",
            }}
          >
            {layers.map((layer) => (
              <LayerCard
                key={layer.id}
                layer={layer}
                selected={selectedLayer?.id === layer.id}
                onClick={() => setSelectedId(layer.id)}
              />
            ))}
          </div>

          <SelectedLayerDetails layer={selectedLayer} />
        </div>
      </div>
    </div>
  );
}

export default function ML() {
  const [data, setData] = useState(null);
  const [selectedId, setSelectedId] = useState("l41");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showLayersPopup, setShowLayersPopup] = useState(false);

  const load = async () => {
    setLoading(true);
    setError("");

    try {
      const res = await apiFetch(`${API_BASE}/ml-pipeline`);

      if (!res.ok) {
        throw new Error(`Server error ${res.status}`);
      }

      const json = await res.json();
      setData(json);

      if (!json.layers?.find((l) => l.id === selectedId)) {
        setSelectedId(json.layers?.[0]?.id || "");
      }
    } catch {
      setError(
        "Could not load ML pipeline data. Check the Express backend."
      );
    }

    setLoading(false);
  };

  useEffect(() => {
    load();
  }, []);

  const selectedLayer = useMemo(() => {
    return data?.layers?.find((l) => l.id === selectedId) || data?.layers?.[0];
  }, [data, selectedId]);

  const langTotal = useMemo(() => {
    return (data?.language_distribution || []).reduce(
      (s, x) => s + Number(x.value || 0),
      0
    );
  }, [data]);

  if (loading) {
    return (
      <div className="h-screen bg-[#0b0e14] text-white">
        <Spinner />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="h-screen bg-[#0b0e14] text-white p-4">
        <div className="bg-red-500/10 border border-red-500/30 text-red-300 rounded-xl p-4 text-sm">
          {error}
        </div>
      </div>
    );
  }

  const overview = data.overview;

  return (
    <div className="min-h-screen lg:h-screen bg-[#0b0e14] text-white font-sans flex flex-col overflow-visible lg:overflow-hidden">
      <div className="flex-1 p-3 flex flex-col gap-2 overflow-visible lg:overflow-hidden min-h-0">
        {/* HEADER */}
        <div className="flex items-center justify-between shrink-0">
          <div>
            <h1 className="text-xl font-bold tracking-wide">ML PIPELINE</h1>
            <p className="text-slate-500 text-xs mt-0.5">
              Synthetic demo dataset and historical FYP results; no model is running.
            </p>
          </div>

          <button
            onClick={load}
            className="flex items-center gap-2 bg-[#11151f] border border-[#1c2230] hover:border-violet-500 text-slate-300 text-xs px-3 py-2 rounded-lg"
          >
            <RefreshCw size={13} />
            Refresh
          </button>
        </div>

        {/* KPI ROW */}
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 shrink-0">
          <MetricCard
            title="Unified Records"
            value={fmt(overview.total_records)}
            subtitle={`Latest date: ${overview.latest_date || "—"}`}
            icon={Database}
            color="text-cyan-400"
            bg="bg-cyan-500/15"
          />

          <MetricCard
            title="Confirmed Incidents"
            value={fmt(overview.incident_records)}
            subtitle="Synthetic incident rows"
            icon={ShieldCheck}
            color="text-emerald-400"
            bg="bg-emerald-500/15"
          />

          <MetricCard
            title="Best Classifier"
            value={pct(overview.best_classifier_accuracy)}
            subtitle="Historical FYP result"
            icon={Award}
            color="text-amber-400"
            bg="bg-amber-500/15"
          />

          <MetricCard
            title="Best Retrieval"
            value={pct(overview.best_retrieval_top10)}
            subtitle="Historical FYP result"
            icon={Search}
            color="text-blue-400"
            bg="bg-blue-500/15"
          />

          <MetricCard
            title="Assistant Accuracy"
            value={pct(overview.assistant_category_accuracy)}
            subtitle="Historical FYP result"
            icon={Bot}
            color="text-purple-400"
            bg="bg-purple-500/15"
          />
        </div>

        {/* WORKFLOW */}
        <WorkflowStrip workflow={data.workflow} />

        {/* MAIN AREA */}
        <div className="grid grid-cols-1 lg:grid-cols-[1.4fr_1fr] gap-2 flex-1 min-h-0">
          {/* LEFT SIDE */}
          <div className="min-h-0">
            {/* BUTTON INSTEAD OF FULL LAYER GRID */}
            <button
              onClick={() => setShowLayersPopup(true)}
              className="group bg-[#11151f] border border-[#1c2230] hover:border-violet-500 rounded-xl p-6 h-full w-full flex flex-col justify-center transition text-left overflow-hidden"
            >
              <div className="flex items-start gap-4">
                <div className="w-14 h-14 rounded-2xl bg-violet-500/15 text-violet-400 flex items-center justify-center shrink-0 border border-violet-500/20">
                  <Eye size={26} />
                </div>

                <div className="min-w-0 flex-1">
                  <h3 className="text-white font-bold text-lg tracking-wide">
                    PROJECT AI / ML LAYERS
                  </h3>

                  <div className="mt-3 inline-flex items-center gap-2.5 bg-violet-500/15 border border-violet-500/30 text-violet-200 rounded-2xl px-4 py-2 shadow-lg shadow-violet-950/10">
                    <CheckCircle2 size={16} className="text-emerald-400 shrink-0" />
                    <span className="text-2xl font-black leading-none tracking-tight">
                      {overview.completed_layers}/{overview.total_layers}
                    </span>
                    <span className="text-[11px] font-bold uppercase tracking-[0.18em] text-violet-300">
                      implemented
                    </span>
                  </div>

                  <p className="text-[12px] text-slate-400 mt-4 max-w-xl leading-relaxed">
                    Review the original FYP results and the demonstration dataset. No model runs in this version.
                  </p>

                  <div className="flex flex-wrap gap-2 mt-4">
                    {[
                      ["Models", Brain],
                      ["Metrics", Activity],
                      ["Outputs", Layers],
                    ].map(([label, Icon]) => (
                      <span
                        key={label}
                        className="inline-flex items-center gap-1.5 text-[10px] text-slate-300 bg-[#0b0e14] border border-[#263044] rounded-full px-2.5 py-1"
                      >
                        <Icon size={11} className="text-violet-400" />
                        {label}
                      </span>
                    ))}
                  </div>
                </div>
              </div>

              <div className="mt-6 inline-flex items-center gap-2 text-violet-300 text-xs font-semibold group-hover:text-violet-200 transition">
                View full AI / ML layer explorer
                <ArrowRight size={15} />
              </div>
            </button>
          </div>

          {/* RIGHT SIDE */}
          <div className="grid grid-rows-[1.2fr_1fr] gap-2 min-h-0">
            <RetrievalComparison data={data.retrieval_progression} />

            <div className="bg-[#11151f] border border-[#1c2230] rounded-xl p-3 flex flex-col min-h-0">
              <h3 className="text-white font-bold text-xs tracking-wide mb-3 shrink-0">
                LANGUAGE DISTRIBUTION
              </h3>

              <div className="flex-1 flex flex-col justify-center gap-3">
                {data.language_distribution.map((d) => {
                  const value = Number(d.value || 0);
                  const percentage =
                    langTotal > 0 ? (value / langTotal) * 100 : 0;

                  return (
                    <div key={d.label}>
                      <div className="flex justify-between text-[10px] mb-1">
                        <span className="text-slate-300">{d.label}</span>
                        <span className="text-white font-semibold">
                          {fmt(value)} ({percentage.toFixed(1)}%)
                        </span>
                      </div>

                      <div className="h-2 bg-[#1c2230] rounded-full overflow-hidden">
                        <div
                          className="h-full rounded-full"
                          style={{
                            width: `${percentage}%`,
                            backgroundColor: d.color,
                          }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      </div>

      {showLayersPopup && (
        <LayersPopup
          layers={data.layers}
          selectedLayer={selectedLayer}
          setSelectedId={setSelectedId}
          onClose={() => setShowLayersPopup(false)}
        />
      )}
    </div>
  );
}
