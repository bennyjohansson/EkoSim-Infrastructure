FROM node:20-alpine AS build
WORKDIR /build
COPY web/frontend/package*.json ./
RUN npm ci
COPY web/frontend ./
ENV VITE_BASE_PATH=/ekosim-app/
RUN npm run build
FROM nginx:alpine
COPY --from=build /build/dist /usr/share/nginx/html
COPY infra/platform/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
