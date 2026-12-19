/**
 * Tolkning av uttryckliga AFS-hänvisningar (v1.2).
 *
 * Frågan delas upp i tecken (föreskrift, tal, ordningstal, "kap", "§", "paragraf", bindeord och
 * övriga ord) och läses från vänster till höger. Varje efterfrågad paragraf blir en egen del, så
 * att listor ("7 och 8 §§"), intervall ("7-8 §§"), upprepade paragrafer ("7 § och 8 §") och
 * kapitel före eller efter föreskriftsnumret bevaras. Delar av två olika hänvisningar kopplas
 * aldrig ihop via teckenavstånd: ett kapitel gäller bara efterföljande paragrafer tills ett nytt
 * kapitel eller en ny föreskrift anges, och tal som skiljs av vanliga ord läses inte ihop.
 *
 * Tolkningen avgör inte om hänvisningen finns i urvalet. Det gör src/afs/index.ts.
 */

export type Hanvisning = {
  /** "AFS 2023:2", eller null om ingen föreskrift angavs för delen. */
  afs: string | null;
  /** Kapitel, eller null om inget kapitel angavs. */
  kap: number | null;
  /** Paragraf, eller null när bara föreskriften angavs. */
  paragraf: number | null;
};

const ORDNINGSTAL: Record<string, number> = {
  första: 1, andra: 2, tredje: 3, fjärde: 4, femte: 5, sjätte: 6, sjunde: 7, åttonde: 8, nionde: 9,
  tionde: 10, elfte: 11, tolfte: 12, trettonde: 13, fjortonde: 14, femtonde: 15, sextonde: 16,
  sjuttonde: 17, artonde: 18, nittonde: 19, tjugonde: 20,
};

/** Ord som får stå mellan en paragraf och en efterföljande föreskrift: "8 § i AFS 2023:2". */
const MELLAN_PARAGRAF_OCH_AFS = new Set(["i", "av", "enligt", "ur", "inom", "från"]);

type Tecken =
  | { t: "afs"; v: string }
  | { t: "tal"; v: number }
  | { t: "ord"; v: number }
  | { t: "kap" }
  | { t: "para" }
  | { t: "pkt" }
  | { t: "och" }
  | { t: "streck" }
  | { t: "komma" }
  | { t: "annat"; s: string };

const TECKEN_RE = /afs\s*(\d{4})\s*:\s*(\d{1,3})(?!\d)|(\d{1,4})(?::[ae])?(?![\d:])|§§?|\p{L}+|,|[-–—]|\S/giu;

function tecken(fraga: string): Tecken[] {
  const ut: Tecken[] = [];
  for (const m of fraga.normalize("NFC").matchAll(TECKEN_RE)) {
    const s = m[0];
    const l = s.toLowerCase();
    if (m[1]) ut.push({ t: "afs", v: `AFS ${m[1]}:${Number(m[2])}` });
    else if (m[3]) ut.push({ t: "tal", v: Number(m[3]) });
    else if (s === "§" || s === "§§") ut.push({ t: "pkt" });
    else if (s === ",") ut.push({ t: "komma" });
    else if (/^[-–—]$/.test(s) || l === "till") ut.push({ t: "streck" });
    else if (["kap", "kapitel", "kapitlet", "kapitlets", "kapitlen"].includes(l)) ut.push({ t: "kap" });
    else if (["paragraf", "paragrafen", "paragrafens", "paragraferna"].includes(l)) ut.push({ t: "para" });
    else if (["och", "samt", "eller", "respektive"].includes(l)) ut.push({ t: "och" });
    else if (ORDNINGSTAL[l] !== undefined) ut.push({ t: "ord", v: ORDNINGSTAL[l] });
    else if (s === "." || s === ":") continue; // "kap.", "5:e"
    else ut.push({ t: "annat", s: l });
  }
  return ut;
}

/** Tal som väntar på enhet, t.ex. [7, "och", 8] eller [7, "-", 8]. */
type Vantande = { tal: number[]; intervall: boolean[] };

function expandera(v: Vantande): number[] {
  const ut: number[] = [];
  v.tal.forEach((n, i) => {
    if (i > 0 && v.intervall[i]) {
      const fran = v.tal[i - 1];
      for (let x = fran + 1; x <= n && x - fran <= 30; x++) ut.push(x);
    } else ut.push(n);
  });
  return [...new Set(ut)];
}

/**
 * Returnerar varje efterfrågad del i den ordning den står. Paragrafer utan föreskrift får den
 * föreskrift som följer direkt efter dem ("5 kap. 8 § AFS 2023:2", "14 § i AFS 2023:1"). Finns
 * ingen sådan förblir afs null, och anroparen ska begära förtydligande.
 */
export function tolkaHanvisningar(fraga: string): Hanvisning[] {
  const tk = tecken(fraga);
  const ut: Hanvisning[] = [];
  let afs: string | null = null;
  let kap: number | null = null;
  let utanAfs: Hanvisning[] = [];
  let vant: Vantande = { tal: [], intervall: [] };
  let bindeord: "och" | "streck" | null = null;
  const nollstall = () => {
    vant = { tal: [], intervall: [] };
    bindeord = null;
  };
  const lagg = (paragraf: number) => {
    const h: Hanvisning = { afs, kap, paragraf };
    if (!afs) utanAfs.push(h);
    ut.push(h);
  };

  for (let i = 0; i < tk.length; i++) {
    const x = tk[i];
    const nasta = tk[i + 1];
    if (x.t === "afs") {
      for (const h of utanAfs) h.afs = x.v;
      utanAfs = [];
      afs = x.v;
      kap = null;
      nollstall();
      ut.push({ afs, kap: null, paragraf: null });
      continue;
    }
    if (x.t === "kap" && nasta?.t === "tal") {
      kap = nasta.v;
      i++;
      nollstall();
      continue;
    }
    if ((x.t === "tal" || x.t === "ord") && nasta?.t === "kap") {
      kap = x.v;
      i++;
      nollstall();
      continue;
    }
    if (x.t === "tal") {
      if (vant.tal.length && bindeord) {
        vant.tal.push(x.v);
        vant.intervall.push(bindeord === "streck");
      } else vant = { tal: [x.v], intervall: [false] };
      bindeord = null;
      continue;
    }
    if (x.t === "och" || x.t === "komma" || x.t === "streck") {
      if (vant.tal.length) bindeord = x.t === "streck" ? "streck" : "och";
      continue;
    }
    if (x.t === "pkt") {
      if (vant.tal.length && !bindeord) {
        for (const p of expandera(vant)) lagg(p);
      } else if (nasta?.t === "tal") {
        // "§ 8" och "§§ 7 och 8"
        const v: Vantande = { tal: [], intervall: [] };
        let b: "och" | "streck" | null = null;
        let j = i + 1;
        for (; j < tk.length; j++) {
          const y = tk[j];
          if (y.t === "tal" && (v.tal.length === 0 || b)) {
            v.tal.push(y.v);
            v.intervall.push(b === "streck");
            b = null;
          } else if ((y.t === "och" || y.t === "komma" || y.t === "streck") && v.tal.length && !b && tk[j + 1]?.t === "tal" && tk[j + 2]?.t !== "kap" && tk[j + 2]?.t !== "pkt") {
            b = y.t === "streck" ? "streck" : "och";
          } else break;
        }
        for (const p of expandera(v)) lagg(p);
        i = j - 1;
      }
      nollstall();
      continue;
    }
    if (x.t === "para") {
      if (nasta?.t === "tal") {
        lagg(nasta.v);
        i++;
      } else if (tk[i - 1]?.t === "ord") {
        lagg((tk[i - 1] as { v: number }).v);
      }
      nollstall();
      continue;
    }
    if (x.t === "ord") {
      nollstall();
      continue;
    }
    // Vanligt ord. Bryter väntande tal. Paragrafer utan föreskrift kopplas bara till en föreskrift
    // som följer direkt ("8 § i AFS 2023:2"), aldrig över andra ord.
    if (x.t === "annat" && !MELLAN_PARAGRAF_OCH_AFS.has(x.s)) utanAfs = [];
    nollstall();
  }

  // En föreskrift som har minst en efterfrågad paragraf är inte en egen del.
  const medParagraf = new Set(ut.filter((h) => h.paragraf !== null && h.afs).map((h) => h.afs));
  const resultat: Hanvisning[] = [];
  const sett = new Set<string>();
  for (const h of ut) {
    if (h.paragraf === null && h.afs && medParagraf.has(h.afs)) continue;
    const k = `${h.afs}/${h.kap ?? "-"}/${h.paragraf ?? "-"}`;
    if (sett.has(k)) continue;
    sett.add(k);
    resultat.push(h);
  }
  return resultat;
}

/** Kort, läsbar hänvisning för redovisning. */
export function visaHanvisning(h: Hanvisning): string {
  const d = h.afs ?? "(föreskrift saknas)";
  if (h.paragraf === null) return h.kap ? `${d} ${h.kap} kap.` : d;
  return `${d}${h.kap ? ` ${h.kap} kap.` : ""} ${h.paragraf} §`;
}
