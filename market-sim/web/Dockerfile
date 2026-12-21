# 前端镜像：先构建静态文件，再用 nginx-unprivileged 提供服务。
# 对应 docs/SECURITY.md：不用普通 nginx（root + 80 端口），
# 用 nginxinc/nginx-unprivileged（普通用户 + 8080 端口）。

# 第一阶段：构建。VITE_USE_MOCK=false 让前端请求真后端（/api 由 nginx 代理）。
FROM node:20-alpine AS build
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN VITE_USE_MOCK=false npm run build

# 第二阶段：运行。只复制产物和 nginx 配置，不带源码和 node_modules。
FROM nginxinc/nginx-unprivileged:1.31-alpine
COPY --from=build /build/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 8080
