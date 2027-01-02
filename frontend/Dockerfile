# The built SPA behind Caddy, which also forwards /api to the backend: one
# origin, as ADR-0006 asks. The build output does not depend on the
# processor, so Node always runs on the building machine, never emulated.

FROM --platform=$BUILDPLATFORM node:22.23.3-alpine AS build
WORKDIR /src
# pnpm from the packageManager field of package.json.
RUN corepack enable
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
RUN pnpm build

FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /src/dist /srv
EXPOSE 80
