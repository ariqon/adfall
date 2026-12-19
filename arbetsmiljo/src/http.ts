import { createServer } from "node:http";
import { Readable } from "node:stream";
import { WebStandardStreamableHTTPServerTransport } from "@modelcontextprotocol/server";
import { avServer } from "./av/server";
import { avInfo } from "./av/index";

export function httpServer() {
  // Kontrollera källfil och sökindex innan porten öppnas.
  const info = avInfo();
  return createServer({ requestTimeout: 20000, headersTimeout: 10000 }, async (req, res) => {
    res.setHeader("Cache-Control", "no-store");
    const port = req.socket.localPort;
    const host = req.headers.host;
    if (host !== "localhost:" + port && host !== "127.0.0.1:" + port) {
      res.writeHead(403).end();
      return;
    }
    const origin = "http://" + host;
    if (req.headers.origin !== undefined && req.headers.origin !== origin) {
      res.writeHead(403).end();
      return;
    }
    if (req.url === "/health" && req.method === "GET") {
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify({ status: "ok", hamtad: info.hamtad, foreskrifter: info.foreskrifter }));
      return;
    }
    if (req.url !== "/mcp") {
      res.writeHead(404).end();
      return;
    }
    if (req.method !== "POST") {
      res.writeHead(405, { Allow: "POST" }).end();
      return;
    }
    const server = avServer();
    try {
      const transport = new WebStandardStreamableHTTPServerTransport({
        sessionIdGenerator: undefined,
        enableJsonResponse: true,
        maxRequestBodySize: 64 * 1024,
      });
      await server.connect(transport);
      const headers = new Headers();
      for (let i = 0; i < req.rawHeaders.length; i += 2) {
        headers.append(req.rawHeaders[i], req.rawHeaders[i + 1]);
      }
      const request = new Request(origin + "/mcp", {
        method: "POST", headers, body: Readable.toWeb(req) as ReadableStream<Uint8Array>, duplex: "half",
      } as RequestInit);
      const response = await transport.handleRequest(request);
      const body = Buffer.from(await response.arrayBuffer());
      res.writeHead(response.status, Object.fromEntries(response.headers)).end(body);
    } catch {
      if (!res.headersSent) res.writeHead(500);
      res.end();
    } finally {
      await server.close();
    }
  });
}
