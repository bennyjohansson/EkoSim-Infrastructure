# Legacy standalone API build; keep it on the supported Web Node runtime.
FROM node:24-bookworm-slim

# Install build dependencies for native modules
RUN apt-get update && apt-get install -y --no-install-recommends python3 make g++ sqlite3 curl && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Copy package files first for better caching
COPY api/package*.json ./

# Install dependencies with proper build environment
RUN npm install

# Copy all API source code including subdirectories
COPY api/ ./

# Create data directory for database with proper permissions
RUN mkdir -p /app/data && chmod 755 /app/data

# Create non-root user for security
RUN groupadd --gid 1001 nodejs && \
  useradd --uid 1001 --gid nodejs --no-create-home nodejs && \
  chown -R nodejs:nodejs /app

USER nodejs

# Expose port
EXPOSE 3001

# Health check
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD curl -f http://localhost:3001/health || exit 1

# Start the API server  
CMD ["node", "server.js"]
