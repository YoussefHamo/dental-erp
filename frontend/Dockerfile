FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
# Where /api goes. The compose network resolves the api service as `api`; a PaaS sets its own
# private hostname (Railway: http://api.railway.internal:8000). Overriding the variable changes
# nothing else, and the default keeps `docker compose up` byte-identical to before.
ENV API_PROXY_TARGET=http://api:8000
# Render only this variable into the config, so nginx's own $variables survive envsubst.
ENV NGINX_ENVSUBST_FILTER=^API_PROXY_TARGET$
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
