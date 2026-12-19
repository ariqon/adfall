import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { regler } from "./av-regler.mjs";
import { dokumentPoster } from "./av-filer.mjs";
const { parse } = createRequire(import.meta.url)("next/dist/compiled/node-html-parser");
const sha = bytes => createHash("sha256").update(bytes).digest("hex");
const underlag = JSON.parse(readFileSync("av-underlag/manifest.json","utf8"));
const poster = [], haften = [], sidor = [], avvikelser = [...underlag.fel];
const dokument = new Map(underlag.dokument.map(d=>[d.url,{url:d.url,titel:d.namn,fulltext:false}]));
const minsta = [16,95,132,19,40,48,51,3,52,306,342,160,499,14,86];
const normalt = s => s.replace(/[\u00ad\u200b]/g,"").replace(/\s+/g," ").trim();
function vagledning(html,url) {
  const dom = parse(html);
  const main = dom.querySelector("main") || dom.querySelector("#main");
  if (!main) throw Error("Saknar artikel");
  for (const n of main.querySelectorAll("nav, aside, script, style, form, noscript, iframe, svg, footer, .breadcrumb, .share, .listen, .read-speaker, .rsbtn, .pagination")) n.remove();
  // Många praktiska rutiner är utfällbara. Knapptexten är då rubriken.
  for (const n of main.querySelectorAll("button")) if (!n.closest("h2, h3, h4, h5, h6")) n.remove();
  const titel = normalt(main.querySelector("h1")?.text || dom.querySelector("title")?.text || "");
  if (!titel) return [];
  const delar = [];
  let rubrik = titel, ankare = url, stycken = [];
  function spara(){
    const text = stycken.join("\n\n").trim();
    if (text) delar.push({typ:"vagledning",titel,rubrik,url:ankare,text});
    stycken = [];
  }
  const upprepad = new Set();
  for (const n of main.querySelectorAll("h2, h3, h4, h5, h6, p, li, dt, dd, tr, figcaption, summary, blockquote, .preamble, .ingress")) {
    if (n.querySelector("p, li, tr, h2, h3, h4, h5, h6")) continue;
    const s = n.tagName === "TR" ? n.querySelectorAll("td, th").map(c=>normalt(c.text)).join(" | ") : normalt(n.text);
    if (!s || /^(Lyssna|Stäng|Skriv ut|Till toppen|Dela sidan|Senast uppdaterad|Var informationen till hjälp)/i.test(s)) continue;
    if (/^H[2-6]$/.test(n.tagName)) {
      spara();
      rubrik = s;
      const mal = new URL(url);
      mal.hash = n.getAttribute("id") || "";
      ankare = mal.href;
    } else {
      const nyckel = rubrik + "\n" + s;
      if (upprepad.has(nyckel)) continue;
      upprepad.add(nyckel);
      if (stycken.join("").length + s.length > 2000) spara();
      stycken.push(s);
    }
  }
  spara();
  if (!delar.length) return [{typ:"vagledning",titel,rubrik:titel,url,text:"Länksida hos Arbetsmiljöverket. Öppna källan för innehåll."}];
  return delar;
}

for(const k of underlag.klara.sort((a,b)=>(a.nr??100)-(b.nr??100))) {
  if (!/^[a-f0-9]{64}$/.test(k.hash)) throw Error("Ogiltig källfil");
  const bytes = readFileSync("av-underlag/"+k.hash);
  if (sha(bytes) !== k.hash) throw Error("Källhash stämmer inte");
  if(k.nr) {
    const p = regler(bytes.toString(), k.url, k.nr);
    const krav = p.filter(x=>x.typ==="krav");
    const kapitel = new Set(krav.map(x=>x.kap).filter(Boolean)).size;
    const avsnitt = {afs:"AFS 2023:"+k.nr, titel:p[0].titel, url:k.url, paragrafer:krav.length, kapitel,
       rad:p.filter(x=>x.typ==="allmant_rad").length, bilagedelar:p.filter(x=>x.typ==="bilaga").length};
    console.log("AV tolkad",k.nr,krav.length,kapitel,avsnitt.rad,avsnitt.bilagedelar);
    if (krav.length < minsta[k.nr-1]) throw Error("Färre paragrafer än väntat i "+k.nr);
    haften.push(avsnitt);
    poster.push(...p);
  } else if(k.dokument) {
    try {
      const p = await dokumentPoster(bytes,k.url,k.namn);
      dokument.get(k.url).fulltext = true;
      poster.push(...p);
    } catch { avvikelser.push({url:k.url, orsak:"filformat"}); console.log("AV fil utan text",k.url.slice(-110)); }
  } else if (k.sida) {
    const p = vagledning(bytes.toString(),k.url);
    if (!p.length) { avvikelser.push({url:k.url,orsak:"sidtext"}); continue; }
    poster.push(...p);
    sidor.push({url:k.url, titel:p[0].titel});
  }
}
for(const d of dokument.values()) if (!d.fulltext) {
  poster.push({typ:"dokument",titel:d.titel,rubrik:"Dokumentlänk",text:"Endast titeln är sökbar. Öppna originalfilen för att läsa dokumentet.",url:d.url});
}
if(haften.length !== 15 || sidor.length<350) throw Error("Ofullständig import");
const info = { hamtad:underlag.hamtad, foreskrifter:haften.length, haften, sidor, filer:[...dokument.values()], avvikelser,
  paragrafer:haften.reduce((n,h)=>n+h.paragrafer,0), rad:haften.reduce((n,h)=>n+h.rad,0),
  vagledningar:sidor.length, dokument:dokument.size, fulltext:[...dokument.values()].filter(d=>d.fulltext).length,
  poster:poster.length, kallor:underlag.klara.map(k=>({url:k.url,hash:k.hash})) };
const data=JSON.stringify({info,poster});
writeFileSync("av.json",data);
writeFileSync("av.json.sha256",sha(data));
console.log("AV index",info.paragrafer,"paragrafer",info.rad,"råd",info.vagledningar,"sidor",info.dokument,"filer",info.fulltext,"textlästa",info.poster,"avsnitt",avvikelser.length,"avvikelser");
const mallar = info.filer.filter(f=>/\.rtf$/i.test(f.url));
console.log("AV RTF",mallar.filter(f=>f.fulltext).length,"av",mallar.length);
console.log("AV avvikelser",avvikelser.slice(0,10).map(a=>a.orsak+" "+a.url.slice(-48)).join(" | "));
