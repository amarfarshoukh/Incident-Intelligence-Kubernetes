const express = require("express");
const db = require("./db");
const { requireAuth } = require("./middleware/auth");
const app = express();
app.disable("x-powered-by");
app.use(express.json({ limit: "100kb" }));
// Express reads the URL and method, then sends JSON from the matching route.
app.get("/api/health", async (req, res) => {
  try {
    await db.query("SELECT 1");
    res.json({ status: "ok", database: "connected" });
  } catch (e) {
    res.status(503).json({ status: "error", database: "unavailable" });
  }
});
app.use("/api/auth", require("./routes/auth"));
app.use("/api/dashboard", requireAuth, require("./routes/dashboard"));
app.use("/api/analytics", requireAuth, require("./routes/analytics"));
app.use("/api/analytics", requireAuth, require("./routes/analytics_extra"));
app.use("/api/incidents", requireAuth, require("./routes/incidents"));
app.use("/api/ml-pipeline", requireAuth, require("./routes/ml"));
app.use("/api", requireAuth, (req, res) =>
  res
    .status(404)
    .json({
      success: false,
      error: "This feature is unavailable in the assignment version.",
    }),
);
app.use((error, req, res, next) => {
  // Expected validation errors are shown to the browser; other errors stay in the log.
  if (error.status === 400)
    return res.status(400).json({ success: false, error: error.message });
  console.error(error);
  res
    .status(500)
    .json({ success: false, error: "Server error. Check the backend log." });
});
if (require.main === module) {
  const port = Number(process.env.PORT || 3000);
  app.listen(port, () => console.log(`Express API listening on ${port}`));
}
module.exports = app;
