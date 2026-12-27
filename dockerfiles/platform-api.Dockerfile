FROM node:24-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 make g++ sqlite3 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY web/api/package*.json ./
RUN npm_config_build_from_source=true npm ci --omit=dev
COPY web/api/*.js ./
COPY web/api/config ./config
COPY web/api/database ./database
COPY web/api/middleware ./middleware
COPY web/api/routes ./routes
COPY web/api/services ./services
RUN groupadd --system ekosim && useradd --system --gid ekosim --no-create-home --shell /usr/sbin/nologin ekosim && mkdir -p /app/myDB && chown -R ekosim:ekosim /app
USER ekosim
EXPOSE 3001
CMD ["node", "server.js"]
