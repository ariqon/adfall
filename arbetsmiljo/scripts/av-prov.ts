/** Körs bara på den nya källfilen i byggsteget. Alla frågor är fasta testdata. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Client } from "@modelcontextprotocol/client";
import { InMemoryTransport } from "@modelcontextprotocol/server";
import { avInfo, hamtaAv, sokAv } from "../src/av/index";
import type { AvPost } from "../src/av/typer";
import { avServer } from "../src/av/server";

process.env.AV_INDEX = "av-live.json";

const info = avInfo();
const poster: AvPost[] = (JSON.parse(readFileSync(process.env.AV_INDEX!, "utf8")).poster as AvPost[])
  .filter(p=>p.typ==="krav");
let prov = 0;
for (const p of poster) {
  const r = hamtaAv({afs:p.afs!,kap:p.kap??null,paragraf:p.paragraf!});
  assert.ok(r.status==="traff" && r.traffar[0]?.url===p.url && r.traffar[0]?.text===p.text);
  assert.ok(r.traffar.every(t=>t.afs===p.afs && t.paragraf===p.paragraf && t.kap===p.kap));
  prov++;
}
assert.equal(prov, info.paragrafer);
assert.equal(info.foreskrifter, 15);
assert.ok(info.rad>=450 && info.fulltext>0);
assert.ok(sokAv("AFS 2023:13 3 kap. 31 a §").traffar[0]?.paragraf==="31 a");
assert.equal(sokAv("AFS 2023:10 999 kap. 1 §").traffar.length,0);
assert.equal(sokAv("AFS 2023:2 6 §").traffar.length,0);
assert.equal(sokAv("AFS 2023:1 14 §").traffar[1]?.typ,"allmant_rad");
console.log("AV exakt",prov,"av",info.paragrafer,"samt bokstav, råd och felhänvisningar godkända.");
const fragor = ["rutiner för kränkande särbehandling","rutiner för arbetsanpassning","riskbedömning inför en omorganisation",
 "skyddsrond checklista","mall för handlingsplan","buller","asbestutbildning","anmäl allvarligt tillbud",
 "vilka rutiner behövs för första hjälpen","hur ofta ska vi följa upp SAM","ensamarbete vid hot om våld","minderårigas arbetstider",
 "blankett för riskbedömning vid förändringar i verksamheten","checklista introduktion",
 "rutiner för arbetsmiljöarbetet i byggprojekt","mall för arbetsmiljöpolicy"];
for(const [nr,f] of fragor.entries()) {
  const traff = sokAv(f).traffar;
  console.log("AV prov",nr+1,traff.slice(0,3).map(p=>p.afs ? [p.afs,p.kap,p.paragraf,p.typ].join("/") : p.titel.slice(0,48)).join(" | "));
  assert.ok(traff.length,"Saknar träff i fråga "+(nr+1));
}
for (const [nr,hafte,kap,paragraf] of [[1,2,2,"11"],[2,2,3,"5"],[3,1,null,"11"],[10,1,null,"14"],[11,2,5,"7"]] as const) {
  const grupp = sokAv(fragor[nr-1]).traffar.slice(0,3);
  assert.ok(grupp.some(x=>x.typ==="krav" && x.afs==="AFS 2023:"+hafte && x.kap===kap && x.paragraf===paragraf),
    "Saknar rätt bestämmelse bland de tre främsta i fråga "+nr);
}
const rtf = info.filer.filter(f=>/\.rtf$/i.test(f.url));
assert.ok(rtf.filter(f=>f.fulltext).length>=17, "Saknar text i arbetsmiljömallar");
assert.ok(sokAv(fragor[12]).traffar.some(x=>x.url.includes("08-2-blankett-riskbedomning") && x.text.length>150),
  "Riskbedömningsmallen saknas i söksvaret");
console.log("AV relevans 5 av 5 rätt bestämmelse bland tre främsta, mall för riskbedömning har sökbar text.");
const [a,b]=InMemoryTransport.createLinkedPair();
const server=avServer();
await server.connect(b);
const klient=new Client({name:"av-kontroll",version:"1"});
await klient.connect(a as never);
try {
  assert.deepEqual((await klient.listTools()).tools.map(t=>t.name),["afs_hamta_paragraf","afs_sok"]);
  for (const h of info.haften) {
    const p = poster.find(x=>x.afs===h.afs && x.typ==="krav")!;
    const svar=await klient.callTool({name:"afs_hamta_paragraf", arguments:{afs:h.afs,kap:p.kap,paragraf:Number(p.paragraf)}});
    assert.ok(!svar.isError && (svar.structuredContent as {status?:string})?.status==="traff",h.afs);
  }
  for(const f of fragor) {
    const svar=await klient.callTool({name:"afs_sok", arguments:{fraga:f}});
    assert.ok(!svar.isError && (svar.structuredContent as {status?:string})?.status==="traff");
  }
  console.log("AV MCP",info.foreskrifter,"häftesprov och",fragor.length,"fritextanrop godkända. Minne MB",Math.round(process.memoryUsage().rss/1048576));
} finally { await klient.close(); await server.close(); }
