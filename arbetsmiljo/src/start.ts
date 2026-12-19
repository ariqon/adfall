import { fileURLToPath } from "node:url";
import { StdioServerTransport } from "@modelcontextprotocol/server/stdio";
import { avServer } from "./av/server";
import { httpServer } from "./http";

process.env.AV_INDEX ??= fileURLToPath(new URL("../av-live.json", import.meta.url));

if (process.argv.includes("--stdio")) {
  await avServer().connect(new StdioServerTransport());
} else {
  const host = process.argv.includes("--container") ? "0.0.0.0" : "127.0.0.1";
  httpServer().listen(8100, host, () => {
    console.error("humAIn Arbetsmiljö körs lokalt på http://127.0.0.1:8100/mcp");
  });
}
