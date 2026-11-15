require("dotenv").config();
const { Pool } = require("pg");

// One pool shares database connections across API requests.
if (!process.env.DATABASE_URL)
  throw new Error("Set DATABASE_URL before starting the backend.");
const pool = new Pool({ connectionString: process.env.DATABASE_URL });
module.exports = pool;
