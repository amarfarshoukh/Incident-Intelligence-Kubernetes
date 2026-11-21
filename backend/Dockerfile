FROM node:22-alpine

# Install available Alpine security updates
RUN apk upgrade --no-cache

WORKDIR /app

# Install production dependencies only
COPY package*.json ./
RUN npm ci --omit=dev && npm cache clean --force

# Copy application files
COPY . .

# Remove npm tools that are not needed at runtime
RUN rm -rf /usr/local/lib/node_modules/npm \
    /usr/local/bin/npm \
    /usr/local/bin/npx

# Run as a non-root user
USER node

EXPOSE 3000

# Start Express directly using Node.js
CMD ["node", "server.js"]