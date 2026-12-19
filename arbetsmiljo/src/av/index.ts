import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { sok as precisionsprov } from "../afs/index";
import { skapaSokning, tolka, type Sokdata } from "./rank";
import { filhash, oppnaSokfil } from "./lagring";
import type { AvPost, AvSvar } from "./typer";

type Sida = { titel: string; url: string };
type Hafte = Sida & { afs: string; paragrafer: number; kapitel: number; rad: number; bilagedelar: number };
export type AvInfo = {
  hamtad: string; foreskrifter: number; paragrafer: number; rad: number;
  vagledningar: number; dokument: number; fulltext: number; poster: number;
  haften: Hafte[]; sidor: Sida[]; filer: (Sida & { fulltext: boolean })[];
  avvikelser: { url: string; orsak: string }[];
};
type Kallfil = { info: AvInfo; poster: AvPost[]; kallSha?: string; sokSha?: string };
const ansvar = "Kontrollera originalet hos Arbetsmiljöverket. En sökträff avgör inte om en regel gäller i ett enskilt fall. Läs bilagor, fotnoter och tabeller i original.";
const nummer = (s: string | number) => String(s).replace(/\s/g, "").toLowerCase();
const nyckel = (afs: string, kap: number | null, par: string | number) => [nummer(afs),kap ?? "-",nummer(par)].join("/");
const tillaten = (url: string) => {
  const u = new URL(url);
  return u.origin === "https://www.av.se" && !u.username && !u.password && !u.search;
};

export function byggAv({ info, poster }: Kallfil, sokdata?: Sokdata) {
  const bas = new Map(info.haften.map(h=>[nummer(h.afs),h]));
  const karta = new Map<string,AvPost[]>();
  if (info.poster !== poster.length || info.foreskrifter !== bas.size || !poster.length ||
      [...info.sidor,...info.filer,...info.haften,...info.avvikelser].some(s=>!tillaten(s.url))) throw Error("Felaktig källförteckning.");
  for (const p of poster) {
    if (((!sokdata || p.paragraf) && !p.text.trim()) || !tillaten(p.url)) throw Error("Felaktig AV-post.");
    if (!p.paragraf || !p.afs) continue;
    const h = bas.get(nummer(p.afs));
    if (!h || p.url.split("#")[0] !== h.url || !!h.kapitel !== !!p.kap) throw Error("Felaktig paragrafhänvisning.");
    const id = nyckel(p.afs,p.kap ?? null,p.paragraf);
    const grupp = karta.get(id) ?? [];
    if (grupp.some(x=>x.typ===p.typ)) throw Error("Dubblerad paragraf.");
    grupp.push(p);
    karta.set(id,grupp);
  }
  if (karta.size !== info.paragrafer || [...karta.values()].some(ps=>ps[0].typ!=="krav")) throw Error("Ofullständigt paragrafregister.");
  let sokning = sokdata ? skapaSokning(poster, sokdata) : undefined;
  function svar(traffar: AvPost[], fortydligande?: string, exakt = false): AvSvar {
    return { status:traffar.length ? "traff" : "underlag_saknas", traffar, hamtad:info.hamtad, ansvar,
      tackning: !traffar.length ? "ingen" : exakt && !fortydligande ? "full" : "delvis",
      ...(fortydligande ? {fortydligande} : {}) };
  }
  function uppslag({afs,kap,paragraf}: {afs:string;kap:number|null;paragraf:string|number}): AvSvar {
    const h = bas.get(nummer(afs));
    if (!h) return svar([],"Ange en av de indexerade föreskrifterna, till exempel AFS 2023:1.");
    if (h.kapitel && !kap) return svar([],"Ange även kapitel i "+h.afs+".");
    if (!h.kapitel && kap !== null) return svar([],h.afs+" har inga kapitel. Lämna kapitlet tomt.");
    const p = karta.get(nyckel(h.afs,kap,paragraf));
    return p ? svar(p, undefined, true) : svar([],"Hänvisningen saknas. Kontrollera numret, kapitlet och eventuell bokstav i originalet.");
  }
  function sok(fraga: string, fran = 0): AvSvar {
    const { refs } = tolka(fraga.normalize("NFC").toLowerCase());
    const exakta = refs.filter(r=>r.paragraf);
    if (exakta.length) {
      const ut = new Set<AvPost>();
      const saknas = new Set<string>();
      for (const r of exakta.slice(0,10)) {
        if (!r.afs) { saknas.add("Vilken AFS gäller paragrafen?"); continue; }
        const del = uppslag({afs:"AFS "+r.afs,kap:r.kap??null,paragraf:r.paragraf!});
        del.traffar.forEach(p=>ut.add(p));
        if (del.fortydligande) saknas.add(del.fortydligande);
      }
      if (exakta.length>10) saknas.add("Sök på högst tio paragrafer åt gången.");
      return svar([...ut],[...saknas].join(" ")||undefined,true);
    }
    if (fraga.includes("§")) return svar([],"Ange föreskriftsnummer, kapitel där det finns och paragraf.");
    sokning ??= skapaSokning(poster);
    const forslag = sokning(fraga, fran + 19);
    // De fem testade ämnenas regler används för att prioritera en källa.
    // Texten kommer alltid ur det nya indexet. Övriga ämnen följer den breda sökningen.
    const prec = refs.length ? undefined : precisionsprov(fraga);
    const valda = new Set<AvPost>();
    const praktisk = /mall|checklist|blankett|broschyr|vägledning|formulär|ladda ner/i.test(fraga);
    if (prec?.status === "traff" && !praktisk) for (const t of prec.traffar) {
      for (const p of karta.get(nyckel(t.afs,t.kap,t.paragraf)) ?? []) valda.add(p);
    }
    const antal = valda.size;
    for (const p of forslag) {
      if (valda.size >= fran + 7) break;
      valda.add(p);
    }
    const resultat = svar([...valda].slice(fran,fran+7), praktisk || fran ? undefined : prec?.fortydligande);
    if (!fran && antal && prec?.villkor?.length) resultat.villkor = prec.villkor;
    return resultat;
  }
  return { info, uppslag, sok };
}

// En upplaga och ett sökindex per serverprocess, även när Next delar upp rutterna.
const globalt = globalThis as typeof globalThis & { __humainAv?: ReturnType<typeof byggAv> };
function index() {
  if (!globalt.__humainAv) {
    const fil = process.env.AV_INDEX;
    if (!fil) throw Error("AV-index saknas.");
    const bytes = readFileSync(fil);
    if (createHash("sha256").update(bytes).digest("hex") !== readFileSync(fil+".sha256","utf8").trim()) throw Error("AV-källkontrollen misslyckades.");
    const data = JSON.parse(bytes.toString()) as Kallfil;
    if (data.info.foreskrifter !== 15 || data.info.paragrafer < 1863 || data.info.vagledningar < 350) throw Error("Ofullständigt AV-index.");
    if (data.sokSha || data.kallSha) {
      if (!data.kallSha || !data.sokSha || filhash(fil+".sqlite")!==data.sokSha) throw Error("Fel i sökfilen.");
      const sokdata = oppnaSokfil(fil+".sqlite",data.kallSha);
      try { globalt.__humainAv = byggAv(data, sokdata); }
      catch (e) { sokdata.stang(); throw e; }
    } else globalt.__humainAv = byggAv(data);
  }
  return globalt.__humainAv;
}
export const avInfo = () => index().info;
export const sokAv = (fraga: string, fran = 0) => index().sok(fraga, fran);
export const hamtaAv = (ref: {afs: string; kap:number|null; paragraf:string|number}) => index().uppslag(ref);
