import { createHash } from "node:crypto";
import data from "./data/index.json";
import manifest from "./data/manifest.json";
import { validera } from "./validering";
import { INDEXVERSION, KALLOR } from "./kallor";
import { tolkaHanvisningar, visaHanvisning, type Hanvisning } from "./hanvisning";
import { BESTAMMELSE, avgransning, saknarStod, bedom, foljdfraga, obesvaradeDelar, satser, visaKod, type Kod } from "./tillampning";
import { valdsbild } from "./vald";
import type { Index, Post } from "./typer";

export const ANSVAR =
  "Bygger på Arbetsmiljöverkets föreskrifter och allmänna råd. Bedömningen av en enskild situation görs av användaren.";
export const INGET_STOD = "Jag hittar inget stöd i det här testurvalet.";
export const URVAL = "Urvalet omfattar fem bestämmelser och visar inte alla skyldigheter i regelverket.";
/** Högst så många uttryckliga hänvisningar behandlas per fråga. Fler redovisas som ej behandlade. */
export const MAX_HANVISNINGAR = 10;

const INDEX = data as Index;

export type Traff = Omit<Post, "id">;

export type Delutfall = "traff" | "utanfor_urvalet" | "behover_fortydligande" | "kalla_blockerad" | "ej_behandlad";

/** En del av frågan och vad urvalet ger för just den delen. */
export type Del = {
  del: string;
  utfall: Delutfall;
  /** Bestämmelser som ger stöd för delen, t.ex. "AFS 2023:2 5 kap. 8 §". */
  bestammelser: string[];
  forklaring: string;
};

export type Resultat = {
  status: "traff" | "underlag_saknas" | "kalla_blockerad";
  ansvar: string;
  indexversion: string;
  lydelse_per: string;
  traffar: Traff[];
  /** v1.2, valfria fält. Ändrar inte betydelsen av status eller traffar. */
  metod?: "uppslag" | "hanvisning" | "fritext_experimentell";
  tackning?: "full" | "delvis" | "ingen";
  delar?: Del[];
  villkor?: { bestammelse: string; text: string }[];
  fortydligande?: string;
  begransad?: boolean;
  urval?: string;
};

export type Bestammelse = { afs: string; kap: number | null; paragraf: number };

const nyckel = (b: Bestammelse) => `${b.afs}/${b.kap ?? "-"}/${b.paragraf}`;
const visa = (b: Bestammelse) => visaHanvisning({ afs: b.afs, kap: b.kap, paragraf: b.paragraf });

function tillTraff(p: Post): Traff {
  const { id: _id, ...rest } = p;
  return rest;
}

/** Krav före råd, i den ordning bestämmelserna står i källan. */
function posterFor(b: Bestammelse): Post[] {
  return INDEX.poster
    .filter((p) => p.afs === b.afs && p.kap === b.kap && p.paragraf === b.paragraf)
    .sort((x, y) => (x.typ === y.typ ? 0 : x.typ === "krav" ? -1 : 1));
}

function iTestomfattning(b: Bestammelse): boolean {
  return KALLOR.some((d) => d.afs === b.afs && d.bestammelser.some((x) => x.kap === b.kap && x.paragraf === b.paragraf));
}

/* ----------------------- Verifiering av källan ----------------------- */

type Manifest = {
  indexversion?: unknown;
  lydelse_per?: unknown;
  regelversion?: unknown;
  index_sha256?: unknown;
  dokument?: { afs?: unknown; url?: unknown; sha256?: unknown; sidor?: unknown; hamtad?: unknown }[];
};

/**
 * Obligatorisk kontroll före all leverans av text, beräknad en gång vid start:
 *  - indexets struktur och fullständighet (validera),
 *  - indexets SHA-256 mot manifestet,
 *  - manifestets form, version och dokument (ett per föreskrift i urvalet, rätt adress, PDF-hash),
 *  - att varje post pekar på sitt dokument och har manifestets hämtdatum.
 * Är något fel svarar båda sökfunktionerna kalla_blockerad utan text.
 */
export function kontrolleraKalla(index: Index, m: Manifest): { giltig: boolean; fel: string[]; saknade: string[] } {
  const v = validera(index);
  const fel = [...v.fel];
  const sha = createHash("sha256").update(JSON.stringify(index, null, 2) + "\n").digest("hex");
  if (typeof m !== "object" || m === null) fel.push("manifest saknas");
  else {
    if (typeof m.index_sha256 !== "string") fel.push("manifestet saknar index_sha256");
    else if (m.index_sha256 !== sha) fel.push("indexet stämmer inte med manifestets SHA-256");
    if (m.indexversion !== INDEXVERSION || index.indexversion !== INDEXVERSION) fel.push("fel indexversion");
    if (m.lydelse_per !== index.lydelse_per) fel.push("manifest och index har olika lydelsedatum");
    if (typeof m.regelversion !== "number") fel.push("manifestet saknar regelversion");
    const dok = Array.isArray(m.dokument) ? m.dokument : [];
    for (const k of KALLOR) {
      const d = dok.filter((x) => x?.afs === k.afs);
      if (d.length !== 1) {
        fel.push(`${k.afs}: manifestet har ${d.length} dokument`);
        continue;
      }
      if (d[0].url !== k.pdf) fel.push(`${k.afs}: fel PDF-adress i manifestet`);
      if (typeof d[0].sha256 !== "string" || !/^[0-9a-f]{64}$/.test(d[0].sha256)) fel.push(`${k.afs}: PDF-hash saknas`);
      if (typeof d[0].hamtad !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(d[0].hamtad)) fel.push(`${k.afs}: hämtdatum saknas`);
      for (const p of index.poster.filter((x) => x.afs === k.afs)) {
        if (p.hamtad !== d[0].hamtad) fel.push(`${p.id}: hämtdatum skiljer sig från manifestet`);
      }
    }
    if (dok.length !== KALLOR.length) fel.push("manifestet har okända dokument");
  }
  return { giltig: fel.length === 0, fel, saknade: v.saknade };
}

const INDEXSKICK = kontrolleraKalla(INDEX, manifest as Manifest);

export function indexInfo() {
  const bestammelser = new Set(INDEX.poster.map((p) => nyckel(p)));
  return {
    indexversion: INDEX.indexversion,
    lydelse_per: INDEX.lydelse_per,
    poster: INDEX.poster.length,
    bestammelser: bestammelser.size,
    giltig: INDEXSKICK.giltig,
    fel: INDEXSKICK.fel,
  };
}

function bas(status: Resultat["status"], poster: Post[], extra: Partial<Resultat>): Resultat {
  return {
    status,
    ansvar: ANSVAR,
    indexversion: INDEX.indexversion,
    lydelse_per: INDEX.lydelse_per,
    traffar: poster.map(tillTraff),
    urval: URVAL,
    ...extra,
  };
}

/** Ogiltig källa: ingen text lämnas ut, oavsett vad som efterfrågas. */
function blockerad(metod: Resultat["metod"]): Resultat {
  return bas("kalla_blockerad", [], {
    metod,
    tackning: "ingen",
    delar: [{ del: "hela frågan", utfall: "kalla_blockerad", bestammelser: [], forklaring: "Källkontrollen godkände inte indexet. Ingen text visas förrän källan har kontrollerats." }],
  });
}

/* ------------------------- Uttryckliga delar ------------------------- */

const MED_KAPITEL = new Set<string>(KALLOR.filter((d) => d.bestammelser.some((x) => x.kap !== null)).map((d) => d.afs));
const UTAN_KAPITEL = new Set<string>(KALLOR.map((d) => d.afs).filter((a) => !MED_KAPITEL.has(a)));

/** Avgör en uttrycklig hänvisning till en paragraf. Ersätter aldrig med en annan paragraf. */
function avgorParagraf(h: Hanvisning): Del & { b?: Bestammelse } {
  const del = visaHanvisning(h);
  if (!h.afs) {
    return { del, utfall: "behover_fortydligande", bestammelser: [], forklaring: "Ange vilken föreskrift paragrafen hör till, till exempel AFS 2023:2." };
  }
  if (!KALLOR.some((d) => d.afs === h.afs)) {
    return { del, utfall: "utanfor_urvalet", bestammelser: [], forklaring: `${h.afs} ingår inte i testurvalet.` };
  }
  if (UTAN_KAPITEL.has(h.afs) && h.kap !== null) {
    return { del, utfall: "utanfor_urvalet", bestammelser: [], forklaring: `${h.afs} har inga kapitel. Hänvisningen går inte att följa.` };
  }
  if (MED_KAPITEL.has(h.afs) && h.kap === null) {
    return { del, utfall: "behover_fortydligande", bestammelser: [], forklaring: `${h.afs} är indelad i kapitel, så paragrafnumret räcker inte för att peka ut en bestämmelse. Ange kapitel i formen "${h.afs} <kapitel> kap. ${h.paragraf} §".` };
  }
  const b: Bestammelse = { afs: h.afs, kap: h.kap, paragraf: h.paragraf! };
  if (posterFor(b).length) return { del, utfall: "traff", bestammelser: [visa(b)], forklaring: "Finns i testurvalet.", b };
  if (iTestomfattning(b)) return { del, utfall: "kalla_blockerad", bestammelser: [], forklaring: "Ingår i urvalet men källan är inte kontrollerad." };
  return { del, utfall: "utanfor_urvalet", bestammelser: [], forklaring: "Bestämmelsen ingår inte i testurvalet. Ingen annan paragraf visas i stället." };
}

function sammanfoga(delar: Del[], valda: Bestammelse[], metod: Resultat["metod"], villkor: Resultat["villkor"] = []): Resultat {
  const unika = [...new Map(valda.map((b) => [nyckel(b), b])).values()];
  const poster = unika.flatMap(posterFor);
  const traff = delar.filter((d) => d.utfall === "traff").length;
  const tackning: Resultat["tackning"] = traff === 0 ? "ingen" : traff === delar.length ? "full" : "delvis";
  const fortydliganden = delar.filter((d) => d.utfall === "behover_fortydligande").map((d) => d.forklaring);
  const status: Resultat["status"] = poster.length
    ? "traff"
    : delar.some((d) => d.utfall === "kalla_blockerad")
      ? "kalla_blockerad"
      : "underlag_saknas";
  return bas(status, poster, {
    metod,
    tackning,
    delar,
    villkor: villkor.length ? villkor : undefined,
    fortydligande: fortydliganden.length ? fortydliganden.join(" ") : undefined,
    begransad: delar.some((d) => d.utfall === "ej_behandlad") || undefined,
  });
}

/* ------------------------------ Uppslag ------------------------------ */

/** Exakt uppslag (normalflödet). Faller aldrig tillbaka till en närliggande paragraf. */
export function hamtaParagraf(b: Bestammelse): Resultat {
  if (!INDEXSKICK.giltig) return blockerad("uppslag");
  const d = avgorParagraf({ afs: b.afs, kap: b.kap, paragraf: b.paragraf });
  return sammanfoga([d], d.b ? [d.b] : [], "uppslag");
}

/* ------------------------------- Sökning ------------------------------ */

function bestammelseFor(k: Kod): Bestammelse {
  return BESTAMMELSE[k];
}

/** Fritext (experimentell): tillämpningsvillkoren i src/afs/tillampning.ts, eventuellt begränsat till en föreskrift. */
function fritext(fraga: string, begransa?: (b: Bestammelse) => boolean): Resultat {
  const bedomt = bedom(fraga).filter((x) => !begransa || begransa(bestammelseFor(x.kod)));
  const valda = bedomt.map((x) => bestammelseFor(x.kod));
  const villkor = bedomt.map((x) => ({ bestammelse: visaKod(x.kod), text: x.villkor }));
  if (!valda.length) {
    const fraga2 = foljdfraga(fraga);
    if (fraga2) {
      return sammanfoga([{ del: fraga.trim(), utfall: "behover_fortydligande", bestammelser: [], forklaring: fraga2 }], [], "fritext_experimentell");
    }
    return sammanfoga([{ del: fraga.trim(), utfall: "utanfor_urvalet", bestammelser: [], forklaring: avgransning(fraga) ?? INGET_STOD }], [], "fritext_experimentell");
  }
  const koder = bedomt.map(x => x.kod);
  const saknas = obesvaradeDelar(fraga, koder);
  const tackta = satser(fraga).filter(s => !saknas.includes(s));
  const delar: Del[] = [{
    del: tackta.join(" · ") || koder.map(visaKod).join(", "),
    utfall: "traff", bestammelser: valda.map(visa),
    forklaring: "Källtexten behandlar ämnet. Kontrollera villkoren för den aktuella situationen.",
  }];
  for (const del of saknas) {
    delar.push({ del, utfall: "utanfor_urvalet", bestammelser: [], forklaring: avgransning(del) ?? "Källan täcker inte hela denna del av frågan." });
  }
  for (const fraga of new Set(bedomt.map(x => x.fraga))) {
    if (fraga) delar.push({ del: "Förtydligande", utfall: "behover_fortydligande", bestammelser: [], forklaring: fraga });
  }
  return sammanfoga(delar, valda, "fritext_experimentell", villkor);
}

/**
 * Sökning. Uttryckliga hänvisningar avgörs först och var för sig. Utan hänvisningar prövas
 * tillämpningsvillkoren (experimentell fritext). Text lämnas aldrig ut från ett ogiltigt index.
 */
export function sok(fraga: string): Resultat {
  const harHanvisning = tolkaHanvisningar(fraga);
  if (!INDEXSKICK.giltig) return blockerad(harHanvisning.length ? "hanvisning" : "fritext_experimentell");
  if (!harHanvisning.length) return fritext(fraga);

  const delar: Del[] = [];
  const valda: Bestammelse[] = [];
  const villkor: NonNullable<Resultat["villkor"]> = [];
  harHanvisning.forEach((h, i) => {
    if (i >= MAX_HANVISNINGAR) {
      if (i === MAX_HANVISNINGAR) delar.push({ del: `${harHanvisning.length - MAX_HANVISNINGAR} hänvisningar till`, utfall: "ej_behandlad", bestammelser: [], forklaring: `Högst ${MAX_HANVISNINGAR} hänvisningar behandlas per fråga.` });
      return;
    }
    if (h.paragraf !== null) {
      const d = avgorParagraf(h);
      const { b, ...del } = d;
      delar.push(del);
      if (b) valda.push(b);
      return;
    }
    // Bara föreskrift: fritext begränsad till den föreskriften.
    if (!h.afs || !KALLOR.some((d) => d.afs === h.afs)) {
      delar.push({ del: visaHanvisning(h), utfall: "utanfor_urvalet", bestammelser: [], forklaring: `${h.afs ?? "Föreskriften"} ingår inte i testurvalet.` });
      return;
    }
    const r = fritext(fraga, (b) => b.afs === h.afs && (h.kap === null || b.kap === h.kap));
    // Behåll begränsningar och motfrågor även när bara föreskriften angavs.
    delar.push(...(r.delar ?? []));
    for (const t of r.traffar) valda.push({ afs: t.afs, kap: t.kap, paragraf: t.paragraf });
    villkor.push(...(r.villkor ?? []));
  });
  if (valda.length && harHanvisning.some(h => h.paragraf !== null)) {
    const koder = (Object.keys(BESTAMMELSE) as Kod[]).filter(k =>
      valda.some(b => nyckel(b) === nyckel(BESTAMMELSE[k])));
    const satserIFraga = satser(fraga);
    const bilder = satserIFraga.map(valdsbild);
    if ((koder.includes("D") || koder.includes("E")) && !bilder.some(b => b.typ === "uttryckligt")) {
      const behov = bilder.find(b => b.fraga)?.fraga;
      if (behov && !delar.some(d => d.forklaring === behov)) {
        delar.push({ del: "Förtydligande", utfall: "behover_fortydligande", bestammelser: [], forklaring: behov });
      }
    }
    for (const del of satserIFraga.filter(s => saknarStod(s, koder))) {
      if (!delar.some(d => d.del === del)) delar.push({
        del, utfall: "utanfor_urvalet", bestammelser: [],
        forklaring: "Uppslaget visar paragrafen men ger inte stöd för hela sakfrågan.",
      });
    }
  }
  return sammanfoga(delar, valda, "hanvisning", villkor);
}

/** Förklaring av fritextbedömningen, för felsökning och prov. */
export function forklara(fraga: string) {
  const bedomning = bedom(fraga);
  return { hanvisningar: tolkaHanvisningar(fraga), bedomning, obesvarade: obesvaradeDelar(fraga, bedomning.map(x => x.kod)) };
}
