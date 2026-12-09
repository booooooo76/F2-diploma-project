# Клієнт збирається в статичні файли і роздається Caddy разом із проксуванням /api.
FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build-only

FROM caddy:2-alpine
# Caddy працює без прав root; порти 80/443 дозволяє capability cap_net_bind_service
# бінарного файлу caddy з офіційного образу.
RUN addgroup -S web && adduser -S -G web -H web \
  && mkdir -p /data/caddy /config/caddy \
  && chown -R web:web /data /config
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
USER web
