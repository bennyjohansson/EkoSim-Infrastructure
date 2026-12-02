FROM node:20-alpine
RUN apk add --no-cache python3 make g++ sqlite
WORKDIR /app
COPY web/api/package*.json ./
RUN npm ci --omit=dev
COPY web/api/*.js ./
COPY web/api/config ./config
COPY web/api/database ./database
COPY web/api/middleware ./middleware
COPY web/api/routes ./routes
COPY web/api/services ./services
RUN addgroup -S ekosim && adduser -S -G ekosim ekosim && mkdir -p /app/myDB && chown -R ekosim:ekosim /app
USER ekosim
EXPOSE 3001
CMD ["node", "server.js"]
