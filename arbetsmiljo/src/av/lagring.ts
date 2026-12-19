// Bygg ordlistan en gång i Docker. Portalen öppnar en skrivskyddad kopia.
// Inga användarfrågor eller kontouppgifter skrivs till sökfilen.
import { DatabaseSync } from "node:sqlite";
import { closeSync, openSync, readSync } from "node:fs";
import { createHash } from "node:crypto";
import { byggSokdata, type Sokdata } from "./rank";
import type { AvPost } from "./typer";

export function filhash(fil: string) {
  const fd = openSync(fil, "r");
  try {
    const buf = Buffer.alloc(1024 * 1024);
    const hash = createHash("sha256");
    let n;
    while ((n = readSync(fd, buf, 0, buf.length, null))) hash.update(buf.subarray(0,n));
    return hash.digest("hex");
  } finally { closeSync(fd); }
}

export function skrivSokfil(fil: string, poster: AvPost[], sha: string) {
  if (!/^[a-f0-9]{64}$/.test(sha) || poster.some(p=>!p.text.trim())) throw Error("Fel i källunderlaget");
  const { index, led, sektioner, medel } = byggSokdata(poster);
  const db = new DatabaseSync(fil);
  try {
    db.exec(`BEGIN;
      CREATE TABLE kallor (sha TEXT PRIMARY KEY, medel REAL);
      CREATE TABLE ord (term TEXT PRIMARY KEY, lista TEXT NOT NULL) WITHOUT ROWID;
      CREATE TABLE sammansatt (term TEXT PRIMARY KEY, lista TEXT NOT NULL) WITHOUT ROWID;
      CREATE TABLE avsnitt (id INTEGER PRIMARY KEY, meta TEXT NOT NULL, normal TEXT NOT NULL, original TEXT NOT NULL);`);
    db.prepare("INSERT INTO kallor VALUES (?, ?)").run(sha,medel);
    const ord = db.prepare("INSERT INTO ord VALUES (?, ?)");
    for(const [o,v] of index) ord.run(o,JSON.stringify(v));
    const delar = db.prepare("INSERT INTO sammansatt VALUES (?, ?)");
    for(const [o,v] of led) delar.run(o,JSON.stringify(v));
    const avsnitt = db.prepare("INSERT INTO avsnitt VALUES (?, ?, ?, ?)");
    const idn = new Map<string,number>();
    for(const [id,{text,...info}] of sektioner.entries()) {
      if (!idn.has(text)) idn.set(text,id);
      const meta = JSON.stringify({...info, textId:String(idn.get(text))});
      avsnitt.run(id,meta,text,poster[id].text);
    }
    db.exec("COMMIT");
  } finally { db.close(); }
}

export function oppnaSokfil(fil: string, sha: string): Sokdata & { stang:()=>void } {
  const db = new DatabaseSync(fil,{readOnly:true});
  try {
    db.exec("PRAGMA query_only=ON; PRAGMA cache_size=-16384; PRAGMA trusted_schema=OFF;");
    const kallor = db.prepare("SELECT sha, medel FROM kallor").get();
    if (!kallor || kallor.sha!==sha) throw Error("Sökfilen tillhör en annan källversion.");
    const ord = db.prepare("SELECT lista FROM ord WHERE term=?");
    const finns = db.prepare("SELECT 1 FROM ord WHERE term=?");
    const sammansatt = db.prepare("SELECT lista FROM sammansatt WHERE term=?");
    const original = db.prepare("SELECT original FROM avsnitt WHERE id=?");
    // SQL-frågan nedan används bara vid frassökning. Vanliga enskilda
    // sökord läser enbart ordlistor och de utvalda träffarnas original.
    const fras = db.prepare("SELECT normal FROM avsnitt WHERE id=?");
    const sektioner: Sokdata["sektioner"] = [];
    for(const rad of db.prepare("SELECT id,meta FROM avsnitt ORDER BY id").iterate()) {
      const id = sektioner.length;
      if (id!==rad.id) throw Error("Oväntad ordning i sökfilen.");
      const meta = JSON.parse(String(rad.meta));
      sektioner.push(Object.defineProperty(meta, "text", {get:()=>String(fras.get(id)!.normal)}));
    }
    return {
      index: {
        has: s=>!!finns.get(s),
        get: s=>{const r=ord.get(s);return r ? JSON.parse(String(r.lista)) : undefined;},
      },
      led: {get: s=>{const r=sammansatt.get(s);return r ? JSON.parse(String(r.lista)) : undefined;}},
      sektioner, medel:Number(kallor.medel), original:id=>String(original.get(id)!.original),
      stang:()=>db.close(),
    };
  } catch(e) { db.close(); throw e; }
}
