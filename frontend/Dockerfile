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
# The resolver nginx asks for the api's address: the entrypoint overwrites this default with the
# nameservers in /etc/resolv.conf when NGINX_ENTRYPOINT_LOCAL_RESOLVERS is set. The default is
# Docker's embedded DNS, so the config still renders if that script were ever missing.
ENV NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
ENV NGINX_LOCAL_RESOLVERS=127.0.0.11
ENV NGINX_ENVSUBST_FILTER=^(API_PROXY_TARGET|NGINX_LOCAL_RESOLVERS)$
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
