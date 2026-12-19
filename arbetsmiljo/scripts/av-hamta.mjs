// Hämta bara från myndigheten. Kör vid bygge utan konto, användartext eller driftdata.
// Råfilerna finns bara i byggsteget. Samma källor används i alla tester och i produktion.
import { createRequire } from "node:module";
import { createHash } from "node:crypto";
import { writeFileSync, mkdirSync } from "node:fs";
import { setTimeout as vila } from "node:timers/promises";
const { parse } = createRequire(import.meta.url)("next/dist/compiled/node-html-parser");
const bas = "https://www.av.se";
const path = "/arbetsmiljoarbete-och-inspektioner/publikationer/foreskrifter/";
const karta = bas + "/om-oss/om-webbplatsen/webbkarta/";
const mappar = /^\/(?:arbetsmiljoarbete-och-inspektioner|halsa-och-sakerhet|inomhusmiljo|produktion-industri-och-logistik)\//;
const ovrigtStod = /^\/om-oss\/(?:lattlast|[^?#]*(?:nya-regler|tipsa-om-risker|byggarbetsmiljosamordning|projektering|arbetsmiljoarbete|missforhallanden))\//i;
// Dessa länkar är delsteg i formulär eller RSS-flöden, inte läsbara artiklar.
const teknisk = /\/(?:AddAffected|AddEntrepenor|rss-[^/]*)\/$/i;
const fil = /\.(?:pdf|docx?|xlsx?|odt|ods|rtf)$/i;
const historik = /upphavda-|forfattningshistorik|nyhetsarkiv|\/remisser\/|gamla-regel|paragrafnyck|\/arkiv\//;
const lagring = "av-underlag";
mkdirSync(lagring, { recursive: true });
function ren(rel, fran) {
  try {
    const u = new URL(rel, fran);
    if (u.origin !== bas || u.username || u.password || u.search || u.pathname.length > 420) return;
    return bas + u.pathname;
  } catch { return; }
}
let regler = [], nasta = 0;
async function hamta(url, html = true, djup = 0) {
  const rel = new URL(url).pathname;
  if (!ren(url, bas) || historik.test(rel) || regler.some(r => r.test(rel))) throw Error("robots");
  const pass = Math.max(nasta, Date.now());
  nasta = pass + 350;
  await vila(Math.max(0, pass - Date.now()));
  const r = await fetch(url, { signal: AbortSignal.timeout(18000), redirect: "manual",
    headers: { "user-agent": "humAIn-AFS-egen-drift/1.0" } });
  if (r.status >= 300 && r.status < 400 && djup < 3) {
    const mal = ren(r.headers.get("location") || "", url);
    await r.body?.cancel();
    if (mal && mal !== url && mal !== bas + "/") return hamta(mal,html,djup+1);
  }
  return kontroll(r, html);
}
async function kontroll(r, html) {
  if (!r.ok) throw Error("HTTP_" + r.status);
  if (html && !r.headers.get("content-type")?.includes("text/html")) throw Error("format");
  const delar = [];
  let size = 0;
  for await (const del of r.body) {
    size += del.length;
    if (size > (!html && /\.pdf$/i.test(r.url) ? 32 : 14) * 1024 * 1024) throw Error("storlek");
    delar.push(del);
  }
  return Buffer.concat(delar);
}
try {
  const robots = (await hamta(bas + "/robots.txt", false)).toString();
  let rorOss = false;
  for (const rad of robots.split(/\r?\n/)) {
    const [typ, regel] = rad.split("#")[0].trim().split(/:\s*/, 2);
    if (typ.toLowerCase() === "user-agent") rorOss = regel === "*" || /^humain-afs-egen-drift/i.test(regel);
    if (rorOss && typ.toLowerCase() === "disallow" && regel) {
      regler.push(new RegExp("^" + regel.split("*").map(x => x.replace(/[.\\^+?()[\]{}|]/g, "\\$&")).join(".*"), "i"));
    }
  }
  console.log("AV robots", regler.length);
} catch (e) { if (e.message !== "HTTP_404") throw e; }
const sidor = new Set(), filer = new Map(), klara = [], fel = [];
const las = (root, url) => {
  for (const a of root.querySelectorAll("a[href]")) {
    const lank = ren(a.getAttribute("href"), url);
    if (!lank) continue;
    const rel = new URL(lank).pathname;
    if (historik.test(rel) || teknisk.test(rel)) continue;
    const namn = a.text.replace(/\s+/g," ").trim().slice(0,220);
    if (fil.test(rel) && rel.startsWith("/globalassets/") && !/\/foreskrifter\//.test(rel)) {
      if (!filer.has(lank)) filer.set(lank,{ url:lank, namn:namn || rel.split("/").at(-1), sida:url });
    } else if (rel.endsWith("/") && !rel.startsWith(path) && (mappar.test(rel) || ovrigtStod.test(rel) ||
      /\/(?:checklist|rutin|vagled|riskbedom|blankett|mall|handlingsplan|e-tjanst|arbetsskada|tillbud)/i.test(rel))) {
      sidor.add(lank);
    }
  }
};
function spara(url, bytes, extra) {
  const hash = createHash("sha256").update(bytes).digest("hex");
  writeFileSync(lagring + "/" + hash, bytes);
  klara.push({ url, hash, ...extra });
}
const kartHtml = await hamta(karta);
const kartDom = parse(kartHtml.toString());
las(kartDom.querySelector("main") || kartDom, karta);
console.log("AV webbkarta", sidor.size, "sidor");
if (sidor.size < 100) throw Error("Ofullständig webbkarta");
for (let nr=1; nr<=15; nr++) {
  const url = bas + path + "afs-2023" + nr + "/";
  const bytes = await hamta(url);
  const dom = parse(bytes.toString());
  const antal = dom.querySelectorAll(".rules .section-sign").length;
  console.log("AV regel", nr, "paragrafer", antal, "råd", dom.querySelectorAll(".rules .general-recommendation").length);
  if (!antal) throw Error("Tom AFS " + nr);
  spara(url, bytes, { nr });
}
async function ko(lista, jobb, prestanda=3) {
  const iter = lista.values();
  await Promise.all(Array.from({ length:prestanda }, async () => {
    for (const mal of iter) {
      try { await jobb(mal); }
      catch (e) {
        const url = typeof mal === "string" ? mal : mal.url;
        const orsak = /^HTTP_|^format|^storlek|^robots|^innehall/.test(e.message) ? e.message : "hamtning";
        fel.push({ url, orsak });
        if (orsak === "HTTP_429" || fel.length > 70) throw Error("AV begränsar hämtning");
      }
      if ((klara.length + fel.length) % 80 === 0) console.log("AV behandlade", klara.length, "avvikelser",fel.length);
    }
  }));
}
const bearbetade = new Set();
async function sida(url) {
  bearbetade.add(url);
  const bytes = await hamta(url);
  const dom = parse(bytes.toString());
  const main = dom.querySelector("main") || dom.querySelector("#main");
  if (!main?.text?.trim() && !dom.querySelector("#main")?.text?.trim()) throw Error("innehall");
  las(main,url);
  spara(url, bytes, { sida:true });
}
await ko([...sidor],sida);
const fler = [...sidor].filter(s=>!bearbetade.has(s));
console.log("AV länkade sidor",fler.length);
if (fler.length > 750) throw Error("Avvikande antal sidor");
await ko(fler,sida);
for(let n=0;n<6 && sidor.size>bearbetade.size;n++) {
  if(sidor.size>1400) throw Error("Kontrollera webbkartans omfattning");
  await ko([...sidor].filter(s=>!bearbetade.has(s)),sida);
}
for(const url of sidor) if(!bearbetade.has(url)) fel.push({url,orsak:"vidare_lank"});
const dokument = [...filer.values()];
const praktiska = dokument.filter(f=>/checklist|rutin|blankett|mall|vagled|vägled|exempel|handlingsplan|riskbed.m|anvisni|instruktion|broschyr|anmal|ansok|skyddsrond|undersok|tillbud|arbetsmiljoplan|handbok|lathund|arbetsanpass|systematiskt|arbetsskada/i.test(f.namn + f.url));
console.log("AV filer",dokument.length, "praktiska",praktiska.length);
// Hämta alla dokument. Filnamnet påverkar enbart ordningen i kön.
const tillagg = dokument.filter(f=>!praktiska.includes(f));
console.log("AV ytterligare dokument",tillagg.length);
await ko([...praktiska,...tillagg], async f => spara(f.url,await hamta(f.url, false), { dokument:true, namn:f.namn, frankalla:f.sida }));
klara.sort((a,b)=>a.url.localeCompare(b.url));
writeFileSync(lagring + "/manifest.json", JSON.stringify({ hamtad:new Date().toISOString().slice(0,10),klara,fel,dokument }));
console.log("AV klara",klara.length,"avvikelser",fel.length,JSON.stringify(fel.reduce((r,x)=>{r[x.orsak]=(r[x.orsak]||0)+1;return r;},{})));
for(const a of fel) console.log("AV kunde inte hämta", a.orsak, a.url.slice(-110));
