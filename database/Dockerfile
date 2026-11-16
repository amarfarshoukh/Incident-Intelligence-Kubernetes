FROM postgres:16-alpine

# PostgreSQL runs these files once when its data volume is empty.
COPY schema.sql seed.sql /docker-entrypoint-initdb.d/
