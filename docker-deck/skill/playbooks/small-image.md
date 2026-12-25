# A small and safe image

1. `slim .` for what the file gives away. 2. `slim build .` for the numbers now. 3. Change one thing. 4. `slim build .` again: it says how much smaller and faster. 5. Start the image and use it: small and broken is not better.

What brings most, in this order:
- **Two stages**: build in the big image, `COPY --from=build` only the result into a small one. Often 80% less.
- **The base**: `-slim` before `-alpine`. Alpine has another C library (musl): Python wheels and some Node modules then have to be compiled, or fail. Static programs (Go, Rust with musl): `gcr.io/distroless/static` or `scratch`.
- **.dockerignore**: `.git`, `node_modules`, `.env*`, test data, results of builds.
- **Order**: package files, install, then the source. Then a change in the source installs nothing again.
- **One RUN** for install and clean-up. Removing in a later RUN frees nothing.

```dockerfile
# syntax=docker/dockerfile:1
FROM node:22.23-slim AS build
WORKDIR /app
COPY package*.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY . .
RUN npm run build && npm prune --omit=dev

FROM node:22.23-slim
WORKDIR /app
ENV NODE_ENV=production
COPY --from=build --chown=node:node /app/node_modules ./node_modules
COPY --from=build --chown=node:node /app/dist ./dist
USER node
CMD ["node", "dist/server.js"]
```

Python: in the first stage `pip install --no-cache-dir --prefix=/install -r requirements.txt`, then `COPY --from=build /install /usr/local`.

**Secrets**: `RUN --mount=type=secret,id=npm,target=/root/.npmrc npm ci`, built with `--secret id=npm,src=$HOME/.npmrc`. An ARG, an ENV or a file deleted later stays readable: `slim image <image> --layers` shows them. Found one? Change the secret; building again is not enough.

**Releases**: pin the base with its digest, `node:22.23-slim@sha256:...`. `docker buildx imagetools inspect <image>` shows it.
