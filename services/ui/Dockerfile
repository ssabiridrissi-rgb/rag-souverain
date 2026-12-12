# Contexte de build = racine du dépôt (comme les autres services)
# Static build: done on the build machine's architecture, the result runs anywhere
FROM --platform=$BUILDPLATFORM node:22-alpine AS build
WORKDIR /app
COPY services/ui/package.json services/ui/package-lock.json ./
# --ignore-scripts : aucun script d'installation des paquets npm ne s'exécute pendant le build
RUN npm ci --ignore-scripts
COPY services/ui/ ./
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY services/ui/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s CMD wget -qO- http://127.0.0.1:8080/ >/dev/null || exit 1
