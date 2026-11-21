FROM postgres:16-alpine

# Install available security updates
RUN apk upgrade --no-cache

# Install a lightweight privilege-switching utility
RUN apk add --no-cache su-exec

# Configure PostgreSQL to use su-exec instead of gosu
RUN sed -i 's/exec gosu postgres/exec su-exec postgres/' \
    /usr/local/bin/docker-entrypoint.sh \
    && grep -q 'exec su-exec postgres' /usr/local/bin/docker-entrypoint.sh

# Remove the original gosu binary and its compatibility symlink
RUN rm -f /usr/local/bin/gosu /usr/local/bin/su-exec

# Verify the replacement can switch to the PostgreSQL user
RUN /sbin/su-exec postgres true

# Initialize our demo database on first startup
COPY schema.sql seed.sql /docker-entrypoint-initdb.d/