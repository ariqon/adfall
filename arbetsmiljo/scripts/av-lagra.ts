import { readFileSync, writeFileSync, renameSync, rmSync } from "node:fs";
import { createHash } from "node:crypto";
import { filhash, skrivSokfil } from "../src/av/lagring";
import type { AvPost } from "../src/av/typer";

const fil = "av.json";
const sha = filhash(fil);
if (sha!==readFileSync(fil+".sha256","utf8").trim()) throw Error("Fel vid källkontrollen");
const data = JSON.parse(readFileSync(fil,"utf8"));
const temporar = "av-live.json.sqlite.ny";
rmSync(temporar, {force:true});
skrivSokfil(temporar, data.poster, sha);
renameSync(temporar, "av-live.json.sqlite");
// Exakta uppslag läses alltid ur den lilla källfilen. Övriga utdrag
// hämtas från den kontrollerade sökfilen i samma ordning.
for (const p of data.poster as AvPost[]) if (!p.paragraf) p.text = "";
const kort = JSON.stringify({...data,kallSha:sha,sokSha:filhash("av-live.json.sqlite")});
writeFileSync("av-live.json",kort);
writeFileSync("av-live.json.sha256",createHash("sha256").update(kort).digest("hex"));
console.log("AV sökfil förberedd för",data.poster.length,"avsnitt.");
