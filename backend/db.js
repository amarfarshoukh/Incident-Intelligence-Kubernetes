require("dotenv").config();
const { Pool } = require("pg");

// One pool shares database connections across API requests.
if (!process.env.DATABASE_URL && !process.env.PGHOST)
  throw new Error("Set DATABASE_URL or PostgreSQL connection variables before starting the backend.");
// Local runs can use DATABASE_URL; Docker Compose supplies PGHOST, PGUSER, etc.
const pool = process.env.DATABASE_URL
  ? new Pool({ connectionString: process.env.DATABASE_URL })
  : new Pool();
module.exports = pool;
