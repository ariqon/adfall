import { createRequire } from "node:module";

const { parse } = createRequire(import.meta.url)("next/dist/compiled/node-html-parser");

/**
 * @typedef {object} AvPost
 * @property {"krav"|"allmant_rad"|"bilaga"|"overgang"} typ
 * @property {string} titel
 * @property {string} rubrik
 * @property {string} text
 * @property {string} url
 * @property {string} afs
 * @property {number|null} kap
 * @property {string} [paragraf]
 */

const block = /^(H[1-6]|DIV|SECTION|P|DL|DT|DD|FIGURE|FIGCAPTION|CAPTION|OL|UL|LI|TABLE|TR|BLOCKQUOTE)$/;
const rubrik = /^H[1-6]$/;
const enRad = s => s.replace(/[\u00ad\u200b]/g, "").replace(/\s+/gu, " ").trim();
const klass = (n, k) => n.classList?.contains(k);

// Behåll gränser mellan stycken, listpunkter och tabellceller utan att dela
// ord som innehåller länkar, kursiv text eller upphöjda tecken.
function innehall(n) {
  if (n.nodeType === 3) return n.text.replace(/\s+/gu, " ");
  const tag = n.tagName;
  if (/^(SCRIPT|STYLE|BUTTON|NOSCRIPT|SVG|TEMPLATE)$/.test(tag)) return "";
  if (tag === "BR") return "\n";
  if (tag === "IMG") return n.getAttribute("alt") || "";
  if (tag === "TR") {
    const celler = n.childNodes.filter(c => /^(TD|TH)$/.test(c.tagName));
    return "\n" + celler.map(c => enRad(innehall(c))).join(" | ") + "\n";
  }
  if (tag === "OL" || tag === "UL") {
    let i = Number(n.getAttribute("start") || 1);
    const typ = n.getAttribute("type");
    const punkter = n.childNodes.map(c => {
      if (c.tagName !== "LI") return innehall(c);
      if (c.getAttribute("value")) i = Number(c.getAttribute("value"));
      const markor = typ === "a" || typ === "A" ? String.fromCharCode(typ.charCodeAt(0) + i - 1) + ")" : i + ".";
      i++;
      return "\n" + (tag === "OL" ? markor : "•") + " " + innehall(c).trim() + "\n";
    });
    return "\n" + punkter.join("") + "\n";
  }
  let s = n.childNodes.map(innehall).join("");
  if (tag === "SUP" || tag === "SUB") {
    const siffror = tag === "SUP" ? "⁰¹²³⁴⁵⁶⁷⁸⁹" : "₀₁₂₃₄₅₆₇₈₉";
    s = s.replace(/\d/g, d => siffror[Number(d)]);
  }
  return block.test(tag) ? "\n" + s + "\n" : s;
}

function text(n) {
  return innehall(n).split("\n").map(enRad).filter(Boolean).join("\n");
}

// Gå igenom källan i läsordning. Vissa kapitel och bilagor har en extra
// behållare. Råd och tabeller är däremot egna block med interna rubriker.
function* delar(n) {
  for (const barn of n.childNodes) {
    if (barn.nodeType === 1 && !klass(barn, "general-recommendation") &&
        barn.tagName !== "TABLE" && barn.querySelector(".section-sign, .general-recommendation, h1, h2, h3, h4, h5, h6")) {
      yield* delar(barn);
    } else {
      yield barn;
    }
  }
}

// Bryt i första hand mellan stycken eller rader, sedan mellan ord. En enda
// mycket lång följd utan mellanrum får inte spräcka teckengränsen.
function* bitar(s) {
  while (s.length > 3500) {
    let i = s.lastIndexOf("\n", 3500);
    if (i <= 0) i = s.lastIndexOf(" ", 3500);
    if (i <= 0) i = s.codePointAt(3499) > 0xffff ? 3499 : 3500;
    yield s.slice(0, i).trimEnd();
    s = s.slice(i).trimStart();
  }
  if (s) yield s;
}

/** Extrahera föreskriftstext, råd till paragrafer, övergångar och bilagor.
 * Ingress och webbplatsens hjälptexter är inte egna bestämmelser.
 * @param {string} html
 * @param {string} url
 * @param {number} nummer
 * @returns {AvPost[]}
 */
export function regler(html, url, nummer) {
  if (!Number.isInteger(nummer) || nummer < 1 || nummer > 15) throw new Error("Ogiltigt AFS-nummer");
  const afs = "AFS 2023:" + nummer;
  const fel = s => { throw new Error(afs + " " + s); };
  const main = parse(html).querySelector("main");
  const titel = enRad(main?.querySelector("h1")?.text ?? "");
  const rot = main?.querySelector(".root");
  const regler = rot?.querySelector(".rules");
  if (!titel || !regler) fel("saknar titel eller regeltext");
  const id = titel.match(/\bAFS\s*2023:\s*(\d+)\b/i);
  if (id && Number(id[1]) !== nummer) fel("stämmer inte med sidans titel");
  if (/[\u0000\ufffd]/u.test(titel + rot.text)) fel("innehåller skadad text");

  const lank = id => {
    const adress = new URL(url);
    adress.hash = id || "";
    return adress.href;
  };
  const poster = [];
  const sedda = new Set();
  const rubriker = [];
  let kap = null;
  let aktuell;
  function avsluta() {
    if (!aktuell) return;
    const { grund, krav, rad } = aktuell;
    if (!krav.length) fel((kap ? kap + " kap. " : "") + grund.paragraf + " § saknar innehåll");
    poster.push({ ...grund, typ: "krav", text: krav.join("\n\n") });
    if (rad.length) poster.push({ ...grund, typ: "allmant_rad", text: rad.join("\n\n") });
    aktuell = undefined;
  }
  for (const n of delar(regler)) {
    const s = text(n);
    if (rubrik.test(n.tagName)) {
      if (!s || /^Stöd och verktyg\b/i.test(s)) continue;
      // Tabellrubriken står mitt i 7 kap. 25 §. Även styckena och rådet
      // efter tabellerna tillhör denna paragraf fram till rubriken Rörledningar.
      if (nummer === 10 && kap === 7 && aktuell?.grund.paragraf === "25" &&
          enRad(s) === "Faropiktogram enligt CLP-förordningen") {
        aktuell.krav.push(s);
        continue;
      }
      avsluta();
      const kapitel = s.match(/^(\d+)\s*kap\b\.?/i);
      if (kapitel) kap = Number(kapitel[1]);
      const niva = Number(n.tagName[1]);
      rubriker.length = niva;
      rubriker[niva] = enRad(s);
    } else if (klass(n, "section-sign")) {
      avsluta();
      const m = s.match(/^([1-9]\d*)\s*([a-z]?)\s*§$/i);
      const ankare = n.getAttribute("id")?.trim();
      if (!m || !ankare) fel("skadad paragrafmarkör eller saknat ankare " + s);
      const paragraf = [m[1], m[2].toLowerCase()].filter(Boolean).join(" ");
      const nyckel = kap + "/" + paragraf;
      if (sedda.has(nyckel)) fel("dubblerad paragraf " + nyckel);
      sedda.add(nyckel);
      const grund = { afs, titel, kap, paragraf, rubrik: rubriker.filter(Boolean).join(" / ") || titel, url: lank(ankare) };
      aktuell = { grund, krav: [], rad: [] };
    } else if (klass(n, "general-recommendation")) {
      // En helt tom behållare utan rubrik kan förekomma i webbtexten.
      // Den är inget råd. Kontrollera fortfarande rubriker utan rådtext.
      if (!s && !enRad(n.text) && !n.querySelector("img, table, a, svg")) continue;
      const rad = s.replace(/^Allmänna råd\s*:?\s*/i, "");
      if (!aktuell || !rad) fel("saknar innehåll eller paragraf för allmänna råd, kapitel " +
        kap + ", paragraf " + aktuell?.grund.paragraf + ", textlängd " + s.length + ", rubrik " + rubriker.at(-1));
      aktuell.rad.push(rad);
    } else if (aktuell && s && !/^(?:Stöd och verktyg\b|Visa hela tabellen$)/i.test(s)) {
      aktuell.krav.push(s);
    }
  }
  avsluta();
  if (!sedda.size || sedda.size !== regler.querySelectorAll(".section-sign").length) fel("saknar paragrafer");

  for (const del of rot.querySelectorAll(".transitionalregulations, .appendices")) {
    const bilaga = klass(del, "appendices");
    const typ = bilaga ? "bilaga" : "overgang";
    let namn = bilaga ? "Bilagor" : "Övergångsbestämmelser";
    let ankare = del.getAttribute("id");
    let innehall = [];
    function spara() {
      for (const stycke of bitar(innehall.join("\n\n"))) {
        poster.push({ afs, titel, kap: null, typ, rubrik: namn, text: stycke, url: lank(ankare) });
      }
      innehall = [];
    }
    for (const n of delar(del)) {
      const s = text(n);
      if (!s || s === "Visa hela tabellen") continue;
      if (rubrik.test(n.tagName) && (bilaga ? /^Bilaga(?:\b|\d|or\b)/i : /^Övergångsbestämmelser/i).test(s)) {
        spara();
        namn = enRad(s);
        ankare = n.getAttribute("id") || n.parentNode.getAttribute("id") || del.getAttribute("id");
      } else {
        innehall.push(s);
      }
    }
    spara();
  }
  return poster;
}
