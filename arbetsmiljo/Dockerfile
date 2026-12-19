FROM node:24.12-alpine AS paket
WORKDIR /app
COPY package.json package-lock.json ./

FROM paket AS bygg
RUN npm ci --no-fund --no-audit --ignore-scripts
COPY scripts/av-hamta.mjs scripts/
RUN node scripts/av-hamta.mjs
COPY scripts/ scripts/
RUN node scripts/av-bygg.mjs
COPY src/ src/
RUN node --import tsx scripts/av-lagra.ts && node --max-old-space-size=380 --import tsx scripts/av-prov.ts && npm test

FROM paket AS kor
RUN npm ci --omit=dev --ignore-scripts --no-fund --no-audit && npm cache clean --force
COPY src/ src/
COPY --from=bygg /app/av-live.json /app/av-live.json.sha256 /app/av-live.json.sqlite ./
ENV NODE_ENV=production TSX_DISABLE_CACHE=1
USER node
EXPOSE 8100
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 CMD ["node","-e","fetch('http://127.0.0.1:8100/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]
CMD ["node","--import","tsx","src/start.ts","--container"]
