FROM docker.m.daocloud.io/library/node:20-alpine AS builder

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm config set registry https://registry.npmmirror.com \
    && npm ci

COPY . .
RUN npm run build

FROM docker.m.daocloud.io/library/node:20-alpine

WORKDIR /app

ENV NODE_ENV=production

COPY --from=builder /app/dist ./dist
COPY server.js ./server.js

EXPOSE 80
CMD ["node", "server.js"]

