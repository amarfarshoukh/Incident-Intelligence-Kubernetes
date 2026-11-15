const express = require("express");
const db = require("../db");
const router = express.Router();
// These are documented results from the original FYP, not models running here.
const layers = [
  {
    id: "data",
    layer: "Data Foundation",
    title: "Demonstration Dataset",
    short_title: "Dataset",
    category: "Data",
    status: "Connected",
    purpose: "Provide synthetic records for the assignment dashboard.",
    model: "PostgreSQL",
    main_metric_label: "Records",
    main_metric_value: "Live database",
    output: "unified_incidents_dataset",
    color: "#38bdf8",
    icon: "Database",
  },
  {
    id: "l41",
    layer: "Layer 4.1",
    title: "Fine-Tuned Hybrid Operational Classifier",
    short_title: "Best Classifier",
    category: "Historical FYP",
    status: "Historical",
    purpose:
      "Original FYP classifier result; no model runs in this application.",
    model: "Fine-tuned embeddings + TF-IDF + metadata",
    main_metric_label: "Historical accuracy",
    main_metric_value: "88.08%",
    accuracy: 88.08,
    output: "Original FYP result",
    color: "#22c55e",
    icon: "Award",
  },
  {
    id: "l11",
    layer: "Layer 11",
    title: "Multilingual Semantic Retrieval",
    short_title: "Retrieval",
    category: "Historical FYP",
    status: "Historical",
    purpose: "Original FYP retrieval result; no semantic index is loaded.",
    model: "SentenceTransformer triplet learning",
    main_metric_label: "Historical Top-10",
    main_metric_value: "91.10%",
    top1: 75.39,
    top5: 87.94,
    top10: 91.1,
    output: "Original FYP result",
    color: "#38bdf8",
    icon: "Globe2",
  },
  {
    id: "l12",
    layer: "Layer 12",
    title: "Operational Intelligence Assistant",
    short_title: "Assistant",
    category: "Historical FYP",
    status: "Historical",
    purpose:
      "Original FYP evaluation; the assistant is unavailable in this assignment version.",
    model: "Layer 8–11 integration",
    main_metric_label: "Historical category accuracy",
    main_metric_value: "85.90%",
    accuracy: 85.9,
    output: "Original FYP result",
    color: "#c084fc",
    icon: "Bot",
  },
];
router.get("/", async (req, res, next) => {
  try {
    const result =
      await db.query(`SELECT COUNT(*)::int AS total_records,COUNT(*) FILTER (WHERE is_incident)::int AS incident_records,
    COUNT(*) FILTER (WHERE NOT is_incident)::int AS non_incident_records,MAX(article_date) AS latest_date,
    COUNT(*) FILTER (WHERE language='ar')::int AS ar,COUNT(*) FILTER (WHERE language='en')::int AS en,
    COUNT(*) FILTER (WHERE language='fr')::int AS fr FROM unified_incidents_dataset`);
    const r = result.rows[0];
    res.json({
      synthetic: true,
      historical_metrics: true,
      overview: {
        project_name: "CNRS-L Operational Intelligence Platform",
        subtitle: "Synthetic assignment database and historical FYP metrics",
        total_records: r.total_records,
        incident_records: r.incident_records,
        non_incident_records: r.non_incident_records,
        latest_date: r.latest_date
          ? new Date(r.latest_date).toISOString().slice(0, 10)
          : null,
        completed_layers: 0,
        total_layers: layers.length,
        best_classifier_accuracy: 88.08,
        best_retrieval_top10: 91.1,
        assistant_category_accuracy: 85.9,
      },
      language_distribution: [
        { label: "Arabic", value: r.ar, color: "#22c55e" },
        { label: "English", value: r.en, color: "#3b82f6" },
        { label: "French", value: r.fr, color: "#ec4899" },
      ],
      layers,
      workflow: [
        "Synthetic Data",
        "PostgreSQL",
        "Express API",
        "React Dashboard",
      ],
      retrieval_progression: [
        { label: "Historical Layer 5", top1: 65.8, top5: 84.6, top10: 90.9 },
        { label: "Historical Layer 11", top1: 75.39, top5: 87.94, top10: 91.1 },
      ],
      accuracy_progression: [],
      table_status: { demo_available: true },
    });
  } catch (e) {
    next(e);
  }
});
module.exports = router;
