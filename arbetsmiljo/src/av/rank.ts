import { BEGREPP, STOPPORD, ordklass, stam } from "../afs/termer";
import type { AvPost } from "./typer";

type Referens = { afs?: string; kap?: number; paragraf?: string };

function afsNr(s = "") {
  return s.toLowerCase().replace(/^afs\s*/, "").replace(/\s/g, "").replace(/:0+([1-9])/, ":$1");
}

function paragrafNr(s = "") {
  return s.toLowerCase().replace(/[\s§]/g, "").replace(/^0+(?=\d)/, "");
}

function bilagaNr(s: string) {
  return /\bbilaga\s*(\d+[a-z]?)\b/i.exec(s)?.[1]?.toLowerCase();
}

// Läs hänvisningar i ordning. Ett nytt kapitel ersätter det förra, men gäller
// aldrig bakåt för paragrafer som redan fått en kapitelangivelse.
const markor = new RegExp([
  /(?:\bafs\s*)?(\d{4}\s*:\s*\d+)/,
  /(\d+)\s*kap(?:itel|itlet)?\b\.?/,
  /\bkap(?:itel|itlet)?\b\.?\s*(\d+)/,
  /(\d+\s*[a-z]?(?:\s*(?:,|och|samt|eller|[-–])\s*\d+\s*[a-z]?)*)\s*(?:§+|paragraf(?:en)?\b)/,
  /(?:§+|\bparagraf(?:en)?\b)\s*(\d+(?:[a-z]|\s+[a-hj-z]\b)?)/,
].map(re => re.source).join("|"), "gu");

export function tolka(s: string) {
  const refs: Referens[] = [];
  let del: Referens = {};
  let klar = false;
  const text = s.replace(/\s+/g, " ").replace(markor, (_, afs, kap, kapFore, efter, fore) => {
    if (afs) {
      if (!del.afs && refs.length) {
        del.afs = afsNr(afs);
        for (const r of refs) r.afs ??= afsNr(afs);
      } else {
        if (!klar && del.afs) refs.push(del);
        del = { afs: afsNr(afs), kap: del.afs ? undefined : del.kap };
        klar = false;
      }
    } else if (kap || kapFore) {
      const nytt = Number(kap || kapFore);
      if (klar && del.kap === undefined) {
        for (const r of refs) if (r.afs === del.afs) r.kap ??= nytt;
      } else klar = false;
      del.kap = nytt;
    } else {
      const lista: string = efter || fore;
      for (const m of lista.matchAll(/([-–])?\s*(\d+(?:\s*[a-z]\b)?)/g)) {
        const paragraf = paragrafNr(m[2]);
        if (m[1]) {
          const start = Number(refs.at(-1)?.paragraf);
          for (let steg = 1; steg <= 50 && start + steg < Number(paragraf); steg++) {
            refs.push({ ...del, paragraf: String(start + steg) });
          }
        }
        refs.push({ ...del, paragraf });
      }
      klar = true;
    }
    return " ";
  });
  if (!klar && (del.afs || del.kap !== undefined)) refs.push(del);
  return { refs, text };
}

const extraStopp = new Set(("du vem står hittar hitta sök söker leta läs skicka ladda ner länk länka " +
  "källa källor arbetsmiljöverket arbetsmiljöverkets bestämmelse bestämmelser ang säger " +
  "tänka exempel ex bland giltig aktuell senaste inför behövs finnas").split(" "));

function ord(s: string) {
  return (s.normalize("NFC").toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [])
    .filter(x => x.length > 1 && !STOPPORD.has(x) && !extraStopp.has(x));
}

function rot(s: string) {
  // Bestämd form av ett-ord och neutrum av adjektiv.
  return stam(s.replace(/^(.{4,}[^aeiouyåäö])ets?$/, "$1").replace(/(lig|isk)t$/, "$1"));
}

// Närliggande sökord väger mindre än källans ord. En fråga får högst
// ett bidrag per begrepp och avsnitt, även när flera synonymer finns där.
const alternativ = new Map<string, Set<string>>();
for (const grupp of [
  ...["arbetsbelastning", "resurser", "uppföljning", "arbetsanpassning", "skriftliga",
    "ensamarbete", "våld", "hot", "utreda", "dokumentera"].map(k => [k, ...BEGREPP[k].filter(o => !o.includes(" "))]),
  ["sam", "arbetsmiljöarbete"], ["osa", "organisatorisk", "psykosocial"],
  ["bygg", "bygget", "byggarbete", "byggskedet", "byggprojekt", "byggarbetsplats", "byggnadsarbete", "byggarbetsmiljösamordning"],
  ["kränkningar", "kränkande", "mobbning", "mobbad", "trakasserier", "utfrysning", "särbehandling"],
  ["distansarbete", "hemarbete", "hemifrån", "distans"], ["hörselskydd", "hörselkåpor", "öronproppar"],
  ["buller", "bullrigt", "högljutt", "ljudnivå", "decibel"], ["värme", "varmt", "varm", "hetta", "temperatur"],
  ["kyla", "kallt", "kall", "temperatur"], ["ventilation", "luftkvalitet", "luftväxling"],
  ["lyfta", "lyft", "lyfter", "belastningsergonomi"], ["gravid", "gravida", "graviditet"],
  ["ungdom", "ungdomar", "minderårig", "sommarjobb", "barn", "tonåring"],
  ["arbetsolycka", "olycka", "olycksfall", "arbetsskada"], ["incident", "tillbud"],
  ["riskbedömning", "riskanalys", "riskbedöma"], ["skyddsrond", "arbetsmiljörond"],
  ["skyddsombud", "arbetsmiljöombud"], ["rutin", "säkerhetsrutin", "instruktion"],
  ["anmäla", "anmälan", "anmäler", "rapportera"], ["mall", "blankett", "formulär"],
  ["kemikalier", "kemisk"], ["skyddsutrustning", "skyddskläder"], ["skärm", "bildskärm", "datorarbete"],
  ["omorganisation", "omorganisera", "omstrukturering", "verksamhetsförändring", "organisationsförändring"],
]) {
  const former = grupp.map(rot);
  for (const o of former) alternativ.set(o, new Set([...(alternativ.get(o) ?? []), ...former]));
}

function fraser(s: string) {
  if (andradVerksamhet.test(s)) s += " omorganisation";
  if (/kontor/.test(s) && /varm|kall|temperatur|värme|kyla/.test(s)) s += " inomhus";
  if (/hur ofta|hur länge|förnya|upprepa/.test(s) && /utbildning/.test(s)) s += " kompletterande";
  return s.replace(/för mycket att göra|hinner inte med|går på knäna/g, "arbetsbelastning")
    .replace(/följa?s? upp|följer upp/g, "uppföljning")
    .replace(/asbestutbildning/g, "asbest utbildning")
    .replace(/skriv(?:a|er)? n(?:er|ed)/g, "dokumentera")
    .replace(/(?:jobba|arbeta)r? hemma\b/g, "hemarbete")
    .replace(/nästan (?:en )?olycka/g, "tillbud")
    .replace(/bedöm(?:a|er)? risk(?:er(?:na)?|en)?\b/g, "riskbedömning")
    .replace(/(?:dålig|instängd) luft/g, "luftkvalitet");
}

// I föreskrifterna beskrivs en omorganisation ofta som en ändring i
// verksamheten. En ändring i t.ex. maskinutrustning är ett annat ämne.
const andradVerksamhet = /(?:för)?ändr(?:ing(?:ar|en|arna)?|a|ar|as)\s+(?:(?:i|av|hela|vår)\s+){0,2}(?:verksamhet|organisation)/u;
const samAmnen = new Set([
  "sam", "arbetsmiljöarbete", "arbetsmiljöpolicy", "arbetsmiljörond", "skyddsrond",
  "riskbedömning", "riskbedöma", "riskanalys", "handlingsplan", "omorganisation",
  "omorganisera", "omstrukturering", "verksamhetsförändring", "organisationsförändring",
  "tillbud", "incident", "olycka", "olycksfall", "arbetsolycka", "arbetsskada",
].map(rot));
const andraBasamnen = new Set([
  "arbetsanpassning", "rehabilitering", "krisstöd", "hjälpen", "ensam", "ensamarbete",
  "hot", "våld", "hotad", "osa", "stress", "arbetsbelastning", "ohälsosam", "kränkande",
  "särbehandling", "mobbning", "mobbad", "distansarbete", "hemifrån", "hemarbete",
  "varmt", "kallt", "kontor", "temperatur", "inomhus", "termiskt", "klimat",
].map(rot));
// De här orden kan inte ensamma motivera en regel om ett särskilt arbete.
const allmannaTermer = new Set([
  "allvarlig", "inträffa", "hända", "förändring", "ändring", "ändra", "planera", "planerad",
  "dokumentera", "dokumentation", "skriftlig", "skriva", "göra", "uppföljning",
  "anmäla", "anmälan", "anmäler", "rapportera", "registrera", "rapportering",
  "utreda", "utredning", "undersöka", "undersökning", "förebygga", "hantering", "slå", "beskriva",
].map(rot));

const format = new Set(["mall", "checklista", "blankett", "formulär", "rutin", "vägledning", "guide", "broschyr", "pdf", "dokument"].map(rot));
// Miljontals förekomster ryms i portalens minne när vi sparar ett heltal
// per avsnitt och ord. De två lägsta bitarna anger rubrik respektive titel.
const BAS = 65536;

export type Sokdata = {
  index: Pick<Map<string, number[]>, "get" | "has">;
  led: Pick<Map<string, string[]>, "get">;
  sektioner: { afs: string; paragraf: string; langd: number; rubrik: string; text: string; textId?: string; dokument: string }[];
  medel: number;
  original?: (id:number)=>string;
};

export function byggSokdata(poster: AvPost[]) {
  const index = new Map<string, number[]>();
  const cache = new Map<string, string>();
  let summa = 0;
  function ordstammar(s: string) {
    return ord(s).map(o => {
      if (!cache.has(o)) cache.set(o, rot(o));
      return cache.get(o)!;
    });
  }
  const sektioner = poster.map((p, id) => {
    const text = ordstammar(p.text);
    if (andradVerksamhet.test(p.text.toLowerCase())) text.push(rot("omorganisation"));
    const rubrik = ordstammar(p.rubrik);
    const titel = ordstammar(p.titel);
    const frekvens = new Map<string, number>();
    for (const o of text) frekvens.set(o, (frekvens.get(o) ?? 0) + 1);
    for (const o of new Set([...frekvens.keys(), ...rubrik, ...titel])) {
      if (!index.has(o)) index.set(o, []);
      const antal = Math.min(frekvens.get(o) ?? 0, BAS / 4 - 1);
      index.get(o)!.push(id * BAS + antal * 4 + (rubrik.includes(o) ? 2 : 0) + (titel.includes(o) ? 1 : 0));
    }
    summa += text.length;
    return {
      afs: afsNr(p.afs), paragraf: paragrafNr(p.paragraf), langd: text.length,
      rubrik: " " + rubrik.join(" ") + " ", text: " " + text.join(" ") + " ",
      dokument: p.afs || p.url.split("#")[0],
    };
  });
  const medel = summa / poster.length || 1;
  cache.clear();
  // Gruppera på fyra tecken, kontrollera sedan hela för- eller efterledet.
  // Då hittas även "skyddsrondsprotokoll" i ett urval utan ordet "skyddsrond".
  const led = new Map<string, string[]>();
  for (const o of index.keys()) {
    if (o.length < 7) continue;
    for (const del of [o.slice(0, 4), o.slice(-4)]) {
      if (!led.has(del)) led.set(del, []);
      led.get(del)!.push(o);
    }
  }

  return {index, led, sektioner, medel};
}

export function skapaSokning(poster: AvPost[], data: Sokdata = byggSokdata(poster)): (fraga: string, max?: number) => AvPost[] {
  const {index, led, sektioner, medel} = data;
  if (poster.length !== sektioner.length) throw Error("Fel antal indexposter");
  return (fraga, max = 5) => {
    if (!(max >= 1) || !poster.length) return [];
    const { refs, text } = tolka(fraga.normalize("NFC").toLowerCase());
    const bilaga = bilagaNr(text);
    const angiven = refs.length > 0 || !!bilaga;
    const exakt = refs.some(r => r.paragraf) || !!bilaga;
    const villRad = /allmän(?:na|t) råd/.test(text);
    const villKrav = /\b(?:krav|regler|föreskrifter|måste|ska|skyldig)\b/.test(text);
    const villDok = /mall|checklist|blankett|formulär|broschyr|pdf/.test(text);
    const villGuide = /vägledning|guide|hur gör|steg för steg/.test(text);
    const anmalTillbud = /anmäl|rapportera/.test(text) && /tillbud|arbetsolyck|arbetsskada/.test(text);
    const forstaHjalpen = /första hjälpen/.test(text);
    const termer = new Map<string, "amne" | "format" | "generisk">();
    for (const o of ord(fraser(text.replace(/allmän(?:na|t) råd/g, " ")))) {
      const k = rot(o);
      termer.set(k, format.has(k) ? "format" : k === "byggarbetsplats" ? "amne" : ordklass(o));
      if (termer.size >= 32) break;
    }
    const amnen = [...termer.values()].filter(x => x === "amne").length;
    const sakfragor = [...termer.keys()].filter(k => termer.get(k) === "amne");
    const samFraga = !angiven && (sakfragor.some(k => samAmnen.has(k))
      || (termer.has(rot("rutin")) && termer.has(rot("skriftlig"))));
    const basfraga = !angiven && sakfragor.some(k => andraBasamnen.has(k));
    const fras = [...termer.keys()].filter(o => termer.get(o) !== "generisk").join(" ");
    const poang = new Float64Array(poster.length);
    const stod = new Uint8Array(poster.length);
    const sarskilt = new Uint8Array(poster.length);
    const direkt = new Uint8Array(poster.length);
    const direktTerm = new Uint8Array(poster.length);
    const formatstod = new Uint8Array(poster.length);
    const basta = new Float64Array(poster.length);
    const kandidater = new Set<number>();
    for (const [k, klass] of termer) {
      const sakord = klass === "amne" && !samAmnen.has(k) && !andraBasamnen.has(k) && !allmannaTermer.has(k);
      const traffade: number[] = [];
      const ordval = new Map<string, number>([[k, 1]]);
      for (const a of alternativ.get(k) ?? []) if (a !== k) ordval.set(a, 0.67);
      if (k.length >= 5 || k === "mall") {
        for (const del of [k.slice(0, 4), k.slice(-4)]) {
          for (const a of led.get(del) ?? []) {
            if (a.length >= k.length + 3 && (a.startsWith(k) || a.endsWith(k)) && !ordval.has(a)) ordval.set(a, 0.47);
          }
        }
      }
      if (!index.has(k) && k.length < 80) {
        for (let i = 5; i <= k.length - 3; i++) {
          for (const a of [k.slice(0, i), k.slice(-i)]) if (index.has(a)) ordval.set(a, 0.42);
        }
      }
      for (const [o, vikt] of ordval) {
        const lista = index.get(o);
        if (!lista) continue;
        const idf = Math.log(1 + (poster.length - lista.length + 0.5) / (lista.length + 0.5));
        for (const forekomst of lista) {
          const id = Math.floor(forekomst / BAS);
          const antal = (forekomst % BAS) >>> 2;
          const rubrik = forekomst & 2, titel = forekomst & 1;
          if (klass === "amne" && vikt >= 0.6) {
            if (antal || rubrik || !poster[id].afs) direktTerm[id] = 1;
            if (sakord) sarskilt[id] = 1;
          }
          const tf = antal / (0.4 + 0.6 * sektioner[id].langd / medel);
          // BM25 med kortare rubriker som egen signal. En hel föreskrifts
          // titel återkommer i många avsnitt och väger därför mindre.
          const titelvikt = poster[id].afs ? 0.25 : rubrik ? 0.5 : 1.5;
          const varde = vikt * idf * (2.2 * tf / (1.2 + tf) + (rubrik ? 2 : 0) + (titel ? titelvikt : 0));
          if (!basta[id]) traffade.push(id);
          basta[id] = Math.max(basta[id], varde);
        }
      }
      for (const id of traffade) {
        poang[id] += basta[id] * (klass === "generisk" ? 0.2 : 1);
        direkt[id] += direktTerm[id];
        direktTerm[id] = 0;
        basta[id] = 0;
        if (klass === "amne") stod[id]++;
        if (klass === "format") formatstod[id]++;
        kandidater.add(id);
      }
    }
    if (angiven) sektioner.forEach((s, id) => {
      const p = poster[id];
      const rattBilaga = !bilaga || (p.typ === "bilaga" && bilagaNr(p.rubrik) === bilaga);
      const rattDel = !refs.length || refs.some(r => (!r.afs || r.afs === s.afs) && (r.kap === undefined || r.kap === p.kap)
        && (!r.paragraf || r.paragraf === s.paragraf));
      if (rattBilaga && rattDel) kandidater.add(id);
      else kandidater.delete(id);
    });
    const rankade: { id: number; poang: number }[] = [];
    for (const id of kandidater) {
      const s = sektioner[id], p = poster[id];
      if (!exakt && !stod[id] && (amnen || (!refs.length && !formatstod[id]))) continue;
      if (!angiven && amnen > 1 && !direkt[id] && stod[id] < 2) continue;
      // Vid breda frågor krävs ytterligare ämnesstöd för specialregler.
      // Enbart "riskbedömning" pekar t.ex. inte ut reglerna om dykning.
      // Explicita hänvisningar, instruktioner och blanketter påverkas inte.
      if ((samFraga || basfraga) && s.afs && s.afs !== "2023:1" && !sarskilt[id]) {
        const allman = s.afs === "2023:12" || (s.afs === "2023:2" && (p.kap ?? 0) <= 6);
        if (!basfraga || !allman) continue;
      }
      let v = poang[id] * (1 + stod[id] / Math.max(1, amnen));
      if (fras.includes(" ")) {
        if (s.rubrik.includes(" " + fras + " ")) v *= 1.8;
        else if (s.text.includes(" " + fras + " ")) v *= 1.35;
      }
      if (angiven) v += 5;
      if (p.typ === "krav") v *= villKrav || exakt ? 1.45 : 1.08;
      if (p.typ === "allmant_rad" && villRad) v *= 2;
      if (p.typ === "dokument" && villDok) v *= 1.7;
      // Forskningsrapporter och äldre statistik är bra bakgrund men ska
      // inte skymma ett direkt svar i en rutin eller en föreskrift.
      if (p.typ === "dokument" && /rapport|statistik|kunskapssammanstallning|utvardering|arsredovisning|forskning|pressmeddelande|remiss|dodsfall/i.test(p.url)
          && !/rapport\b|rapporter\b|statistik|kunskapssammanställning|utvärdering|årsredovisning|forskning|pressmeddelande|remiss|dödsfall/i.test(text)) v *= 0.38;
      if (p.typ === "dokument" && /\.rtf$/.test(p.url) && /mall|blankett|rtf/.test(text)) v *= 1.35;
      if (p.typ === "vagledning" && anmalTillbud && /^anmäl .*?(?:tillbud|personskador|arbetsskada)/i.test(p.titel)) v *= 2;
      if (p.typ === "vagledning" && forstaHjalpen && /första hjälpen/i.test(p.titel)) v *= 1.7;
      if (p.typ === "dokument" && /mall/.test(text) && /mall för/i.test(p.titel) && direkt[id] === amnen) v *= 1.5;
      if (p.typ === "vagledning" && villGuide) v *= 1.5;
      if (formatstod[id]) v *= 1.4;
      rankade.push({ id, poang: v });
    }
    rankade.sort((a, b) => b.poang - a.poang || a.id - b.id);
    // Lyft den allmänna bestämmelsen när hela frågan täcks av dess text.
    // Vid önskemål om praktiskt underlag behåller mallar och guider sin plats.
    if (samFraga && sakfragor.every(k => samAmnen.has(k)) && !villGuide && !villDok && !villRad) {
      const grund = rankade.find(r => sektioner[r.id].afs === "2023:1" && poster[r.id].typ === "krav"
        && direkt[r.id] === amnen && !sarskilt[r.id]);
      if (grund && grund !== rankade[0]) {
        grund.poang = rankade[0].poang;
        rankade.unshift(...rankade.splice(rankade.indexOf(grund), 1));
      }
    }

    // Låt en annan källa med jämförbar relevans komma före upprepningar.
    // Återanvänd textsträngarna i indexet. Att kopiera in hela texten i
    // varje nyckel fördubblar tillfälligt textmängden vid en bred sökning.
    const sett = new Map<string, Set<string>>();
    const antal = new Map<string, number>();
    const urval = [];
    for (const r of rankade) {
      if (!angiven && r.poang < rankade[0].poang * 0.19) break;
      const s = sektioner[r.id], p = poster[r.id];
      const nyckel = [s.dokument, p.kap, s.paragraf, p.typ].join("|");
      const avsnitt = sett.get(nyckel) ?? new Set<string>();
      const textId = s.textId ?? s.text;
      if (avsnitt.has(textId)) continue;
      avsnitt.add(textId);
      sett.set(nyckel, avsnitt);
      const n = antal.get(s.dokument) ?? 0;
      antal.set(s.dokument, n + 1);
      urval.push({ id: r.id, poang: r.poang / (1 + (angiven ? 0 : 0.42 * n)) });
      if (angiven && urval.length >= max) break;
    }
    return urval.sort((a, b) => b.poang - a.poang).slice(0, max).map(r => {
      const p = poster[r.id];
      return p.text || !data.original ? p : { ...p, text: data.original(r.id) };
    });
  };
}
