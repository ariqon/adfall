import assert from "node:assert/strict";
import { once } from "node:events";
import { Client, StreamableHTTPClientTransport } from "@modelcontextprotocol/client";
import { StdioClientTransport } from "@modelcontextprotocol/client/stdio";
import { httpServer } from "../src/http";

process.env.AV_INDEX ??= "av-live.json";
async function prova(transport: StreamableHTTPClientTransport | StdioClientTransport, namn: string) {
  const klient = new Client({ name: "afs-test", version: "1.0" });
  try {
    await klient.connect(transport);
    const { tools } = await klient.listTools();
    assert.deepEqual(tools.map(t => t.name).sort(), ["afs_hamta_paragraf", "afs_sok"]);
    for (const [name, args] of [
      ["afs_hamta_paragraf", { afs: "AFS 2023:1", kap: null, paragraf: 14 }],
      ["afs_sok", { fraga: "AFS 2023:1 14 §" }],
    ] as const) {
      const svar = await klient.callTool({ name, arguments: args });
      assert(!svar.isError);
      const data = svar.structuredContent as {status:string;traffar:{paragraf:number;kalla_url:string;typ:string}[]};
      assert.equal(data.status, "traff");
      assert.equal(data.traffar[0].paragraf, 14);
      assert.equal(data.traffar[0].typ, "krav");
      assert.equal(data.traffar[1].typ, "allmant_rad");
      assert.equal(new URL(data.traffar[0].kalla_url).origin, "https://www.av.se");
    }
    console.log("Kontroll av båda verktygen godkänd via", namn);
  } finally {
    await klient.close();
  }
}

const server = httpServer().listen(0, "127.0.0.1");
await once(server, "listening");
try {
  const bind = server.address();
  assert(bind && typeof bind === "object");
  const url = new URL("http://127.0.0.1:" + bind.port + "/mcp");
  assert.equal((await fetch(new URL("/health", url))).status, 200);
  assert.equal((await fetch(url)).status, 405);
  assert.equal((await fetch(url, { method: "POST", headers: { origin: "https://example.org" } })).status, 403);
  await prova(new StreamableHTTPClientTransport(url), "Streamable HTTP");
} finally {
  server.close();
}
await prova(new StdioClientTransport({
  command: process.execPath, args: ["--import", "tsx", "src/start.ts", "--stdio"],
  env: { AV_INDEX: process.env.AV_INDEX },
}), "stdio");
