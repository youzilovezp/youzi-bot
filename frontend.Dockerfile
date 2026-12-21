# 前端镜像：node 构建 → nginx 托管静态 + 反代 /api
FROM node:22-alpine AS build

WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
# 不钉 --registry：lockfile 里的 resolved 指向官方源，npm 会按
# replace-registry-host（默认 npmjs）把它改写成用户配置的 registry。
# 所以国内用户设了 npm 镜像照样走镜像，海外用户默认走官方源，两边都不用改仓库。
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /web/dist /usr/share/nginx/html
COPY config/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
