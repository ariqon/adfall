import { KALLOR } from "./kallor";
import type { Index, Post } from "./typer";

/**
 * Validering av ett källindex. Används både av importen (för en kandidat innan den får ersätta
 * det gamla indexet) och av appen själv (hälsokontroll och sökning). Ren funktion utan I/O.
 */
export type Dokumentinfo = { afs: string; sidor: number; sha256: string; url: string };

export type Valideringsutfall = { giltig: boolean; fel: string[]; saknade: string[] };

const nyckel = (p: { afs: string; kap: number | null; paragraf: number }) => `${p.afs}/${p.kap ?? "-"}/${p.paragraf}`;

export function forvantadePoster(): { afs: string; kap: number | null; paragraf: number; typ: "krav" | "allmant_rad" }[] {
  return KALLOR.flatMap((d) => d.bestammelser.flatMap((b) => b.typer.map((typ) => ({ afs: d.afs, kap: b.kap, paragraf: b.paragraf, typ }))));
}

/**
 * Kontrollerar struktur och fullständighet: varje förväntad post finns exakt en gång, rätt typ,
 * sidnummer inom PDF:en, länk till rätt PDF och sida, och en text som ser hel ut.
 * `dokument` är valfritt: utan det kontrolleras inte sidantal och PDF-adress.
 */
export function validera(index: Index, dokument?: Dokumentinfo[]): Valideringsutfall {
  const fel: string[] = [];
  const saknade: string[] = [];
  if (!index || !Array.isArray(index.poster)) return { giltig: false, fel: ["index saknar poster"], saknade: forvantadePoster().map((p) => `${nyckel(p)} ${p.typ}`) };
  const forv = forvantadePoster();
  for (const f of forv) {
    const traff = index.poster.filter((p) => nyckel(p) === nyckel(f) && p.typ === f.typ);
    if (traff.length === 0) saknade.push(`${nyckel(f)} ${f.typ}`);
    if (traff.length > 1) fel.push(`${nyckel(f)} ${f.typ}: finns ${traff.length} gånger`);
  }
  for (const p of index.poster) {
    if (!forv.some((f) => nyckel(f) === nyckel(p) && f.typ === p.typ)) fel.push(`${nyckel(p)} ${p.typ}: ingår inte i testurvalet`);
    if (p.typ !== "krav" && p.typ !== "allmant_rad") fel.push(`${p.id}: okänd typ`);
    if (typeof p.text !== "string" || p.text.trim().length < 40) fel.push(`${p.id}: text saknas eller är för kort`);
    else if (!/[.:;)]\s*$/.test(p.text.trim())) fel.push(`${p.id}: texten verkar avbruten`);
    if (!Number.isInteger(p.kalla_sida) || p.kalla_sida < 1) fel.push(`${p.id}: ogiltigt sidnummer`);
    const dok = KALLOR.find((d) => d.afs === p.afs);
    const info = dokument?.find((d) => d.afs === p.afs);
    if (dok && !p.kalla_url.startsWith(`${dok.pdf}#page=`)) fel.push(`${p.id}: länken pekar inte på föreskriftens PDF`);
    if (p.kalla_url !== `${p.kalla_url.split("#")[0]}#page=${p.kalla_sida}`) fel.push(`${p.id}: länkens sida stämmer inte med sidnumret`);
    if (info && p.kalla_sida > info.sidor) fel.push(`${p.id}: sida ${p.kalla_sida} finns inte (PDF:en har ${info.sidor} sidor)`);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(p.giltig_fran ?? "")) fel.push(`${p.id}: giltig_fran saknas`);
  }
  if (saknade.length) fel.push(`saknade poster: ${saknade.join(", ")}`);
  return { giltig: fel.length === 0, fel, saknade };
}

/** Skillnader i text mellan två index, per post-id. */
export function textavvikelser(gammalt: Index, nytt: Index): string[] {
  const g = new Map<string, Post>(gammalt.poster.map((p) => [p.id, p]));
  const ut: string[] = [];
  for (const p of nytt.poster) {
    const q = g.get(p.id);
    if (!q) ut.push(`${p.id}: ny post`);
    else {
      if (q.text !== p.text) ut.push(`${p.id}: texten har ändrats`);
      if (q.kalla_sida !== p.kalla_sida) ut.push(`${p.id}: sida ${q.kalla_sida} → ${p.kalla_sida}`);
      if (q.rubrik !== p.rubrik) ut.push(`${p.id}: rubriken har ändrats`);
    }
  }
  for (const id of g.keys()) if (!nytt.poster.some((p) => p.id === id)) ut.push(`${id}: posten har försvunnit`);
  return ut;
}
