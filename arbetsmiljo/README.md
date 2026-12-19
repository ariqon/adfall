# Arbetsmiljö i din egen AI

Kör en lokal MCP-server för Arbetsmiljöverkets föreskrifter och vägledning. Du behöver inget konto hos humAIn. Din AI-klient behöver stöd för lokala MCP-servrar.

## Starta med Docker

Kör i mappen `arbetsmiljo`.

```sh
docker build -t humain-arbetsmiljo .
docker run --rm -p 127.0.0.1:8100:8100 humain-arbetsmiljo
```

Välj Streamable HTTP i klienten och ange `http://127.0.0.1:8100/mcp`. Kontrollera servern i en annan terminal med `curl http://127.0.0.1:8100/health`. Svaret visar när materialet hämtades och antalet föreskrifter.

Servern saknar inloggning. Behåll porten på loopback och använd ett privat nät för containern. En molntjänst kan normalt inte nå din dator. Exponera ingen öppen port på internet. Fjärråtkomst kräver egen autentisering, behörighetskontroll och TLS.

## Kör direkt med Node.js 24.12

```sh
npm ci --ignore-scripts
npm run build
npm test
npm start
```

För stdio kan klienten starta `npm run --silent stdio` med den här mappen som arbetskatalog. Då behövs ingen HTTP-server.

## Testa och uppdatera

Dockerbygget kör källkontroller och `npm test`. Det senare startar en lokal MCP-klient och testar både `afs_sok` och `afs_hamta_paragraf` över HTTP och stdio. Testet kontrollerar att 14 § i AFS 2023:1 ger ett krav och ett separat allmänt råd med länk till av.se.

Bygget hämtar 15 föreskrifter i serien AFS 2023 och utvalt stödmaterial från [Arbetsmiljöverket](https://www.av.se/). Det kräver internet och kan ta flera minuter. Ändringar på av.se kan göra att bygget avbryts. Sökningen använder sedan ett lokalt index. Kontrollera alltid den aktuella lydelsen i originalkällan.

Uppdatera med `docker build --no-cache -t humain-arbetsmiljo .` och starta om containern med den nya avbilden. Med Node.js stoppar du först servern och kör om bygg-, test- och startkommandona. Uppdateringen sker inte automatiskt.
