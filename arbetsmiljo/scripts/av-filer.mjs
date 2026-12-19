import { createRequire } from "node:module";
import { crc32, inflateRawSync } from "node:zlib";
import { extractText, getDocumentProxy } from "unpdf";

const { parse } = createRequire(import.meta.url)("next/dist/compiled/node-html-parser");
const MiB = 1024 * 1024;

function kontroll(ok) {
  if (!ok) throw new Error("Dokumentet saknar läsbar text eller kan inte läsas säkert.");
}

// Läser bara de XML-delar vi använder. Inga sökvägar skrivs till disk, inga
// relationer följs och inga externa program, makron eller formler körs.
// Zip64, flerdelade arkiv och krypterade dokument får bara en källänk.
function arkiv(fil, tillatet) {
  const slut = fil.lastIndexOf(Buffer.from([0x50, 0x4b, 5, 6]));
  kontroll(slut >= 0 && slut + 22 <= fil.length && fil.readUInt32LE(slut + 4) === 0);
  const antal = fil.readUInt16LE(slut + 10);
  let i = fil.readUInt32LE(slut + 16);
  kontroll(antal <= 2048 && i + fil.readUInt32LE(slut + 12) === slut);
  const delar = new Map();
  let budget = 12 * MiB;
  for (let k = 0; k < antal; k++) {
    kontroll(i + 46 <= slut && fil.readUInt32LE(i) === 0x02014b50);
    const post = i;
    const namnLangd = fil.readUInt16LE(i + 28);
    i += 46 + namnLangd + fil.readUInt16LE(i + 30) + fil.readUInt16LE(i + 32);
    kontroll(i <= slut);
    const namn = fil.toString("utf8", post + 46, post + 46 + namnLangd);
    if (!tillatet.test(namn)) continue;
    const metod = fil.readUInt16LE(post + 10);
    const storlek = fil.readUInt32LE(post + 24);
    const lokal = fil.readUInt32LE(post + 42);
    kontroll(!delar.has(namn) && delar.size < 65 && (metod === 0 || metod === 8));
    kontroll(!(fil.readUInt16LE(post + 8) & 1) && storlek > 0 && storlek <= 6 * MiB && storlek <= budget);
    kontroll(lokal + 30 < slut && fil.readUInt32LE(lokal) === 0x04034b50);
    const start = lokal + 30 + fil.readUInt16LE(lokal + 26) + fil.readUInt16LE(lokal + 28);
    const stop = start + fil.readUInt32LE(post + 20);
    kontroll(stop <= fil.readUInt32LE(slut + 16));
    const data = fil.subarray(start, stop);
    const xml = metod === 0 ? data : inflateRawSync(data, { maxOutputLength: storlek });
    kontroll(xml.length === storlek && crc32(xml) === fil.readUInt32LE(post + 16));
    budget -= storlek;
    delar.set(namn, xml);
  }
  kontroll(i === slut);
  return delar;
}

function xmlRot(bytes) {
  kontroll(bytes);
  const xml = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  kontroll(!/<!DOCTYPE|<!ENTITY/i.test(xml) && xml.split("<", 150001).length <= 150000);
  return parse(xml, { recognizeSelfClosing: true });
}

function skrivtext(bytes, format) {
  const word = format === "docx";
  const delar = arkiv(bytes, word ? /^word\/document\.xml$/ : /^content\.xml$/);
  const dom = xmlRot(delar.get(word ? "word/document.xml" : "content.xml"));
  const kropp = dom.querySelector(word ? "w\\:body" : "office\\:body");
  kontroll(kropp);
  for (const n of kropp.querySelectorAll("w\\:del, w\\:movefrom, office\\:annotation, text\\:tracked-changes")) n.remove();
  const stycken = kropp.querySelectorAll(word ? "w\\:p" : "text\\:p, text\\:h");
  return stycken.map(p => {
    if (!word) return p.text;
    return p.querySelectorAll("w\\:t, w\\:tab, w\\:br, w\\:cr").map(t =>
      t.rawTagName === "w:t" ? t.text : " ").join("");
  }).join("\n");
}

function* kalkylblad(bytes) {
  const delar = arkiv(bytes, /^xl\/(sharedStrings|worksheets\/sheet\d+)\.xml$/);
  const text = n => n.querySelectorAll("t").map(t => t.text).join("");
  const ord = delar.has("xl/sharedStrings.xml")
    ? xmlRot(delar.get("xl/sharedStrings.xml")).querySelectorAll("si").map(text) : [];
  let kvar = MiB;
  for (const [namn, fil] of delar) {
    const blad = /sheet(\d+)\.xml$/.exec(namn);
    if (!blad) continue;
    const rader = [];
    for (const rad of xmlRot(fil).querySelectorAll("sheetdata row")) {
      if (/^(1|true)$/.test(rad.getAttribute("hidden"))) continue;
      const celler = [];
      for (const cell of rad.querySelectorAll("c")) {
        if (cell.querySelector("f")) continue;
        const typ = cell.getAttribute("t");
        const v = cell.querySelector("v")?.text.trim();
        if (typ === "s") kontroll(/^\d+$/.test(v) && Number(v) < ord.length);
        const s = typ === "s" ? ord[Number(v)] : typ === "inlineStr" ? text(cell) : v;
        if (!s || typ === "e") continue;
        kvar -= s.length + 3;
        kontroll(kvar >= 0);
        celler.push(s);
      }
      if (celler.length) rader.push(celler.join(" | "));
    }
    yield { nr: blad[1], text: rader.join("\n") };
  }
}

// RTF från Word. Läs bara visningstexten och hoppa över metadata, bilder,
// fältinstruktioner och inbäddade objekt. En byte per tecken i källan behövs
// för att \binN ska kunna hoppas över exakt, även när binärdata innehåller {}.
function rtfText(bytes) {
  const fil = bytes.toString("latin1").trimEnd();
  kontroll(/^\{\\rtf1\b/.test(fil) && fil.endsWith("}"));
  const ansi = new TextDecoder("windows-1252").decode(Uint8Array.from({ length: 256 }, (_, i) => i));
  const dolt = new Set(("fonttbl colortbl stylesheet info filetbl revtbl rsidtbl generator " +
    "pict object objdata shp shpinst shprslt shppict nonshppict fldinst datafield " +
    "annotation comment author doccomm userprops datastore xmlnstbl listtable listoverridetable " +
    "footer footerl footerr footerf headerf mmathpr latentstyles").split(" "));
  const tecken = new Map([
    ["par", "\n"], ["line", "\n"], ["page", "\n"], ["row", "\n"], ["nestrow", "\n"],
    ["cell", " | "], ["nestcell", " | "], ["tab", " "], ["~", " "], ["_", "-"],
    ["bullet", "• "], ["endash", "\u2013"], ["emdash", "\u2014"], ["lquote", "‘"], ["rquote", "’"],
    ["ldblquote", "“"], ["rdblquote", "”"], ["\\", "\\"], ["{", "{"], ["}", "}"],
  ]);
  const kontrollord = /([a-zA-Z]{1,32})(-?\d{1,10})? ?/y;
  const vanlig = /[^{}\\\r\n]+/y;
  const stack = [];
  let grupp = { hoppa: false, dold: false, struken: false, uc: 1 };
  let reserv = 0, i = 0, text = "";
  function skriv(s) {
    if (grupp.hoppa || grupp.dold || grupp.struken) return;
    if (reserv) {
      const antal = Math.min(s.length, reserv);
      reserv -= antal;
      s = s.slice(antal);
    }
    kontroll(text.length + s.length <= MiB);
    text += s;
  }
  while (i < fil.length) {
    const c = fil[i++];
    if (c === "{" || c === "}") {
      reserv = 0;
      if (c === "{") {
        kontroll(stack.length < 128);
        stack.push(grupp);
        grupp = { ...grupp };
      } else {
        kontroll(stack.length && (stack.length > 1 || i === fil.length));
        grupp = stack.pop();
      }
      continue;
    }
    if (c === "\r" || c === "\n") continue;
    if (c !== "\\") {
      vanlig.lastIndex = i - 1;
      const s = vanlig.exec(fil)[0];
      i = vanlig.lastIndex;
      if (!grupp.hoppa && !grupp.dold && !grupp.struken) {
        kontroll(s.length <= MiB + reserv);
        skriv(s.replace(/[\x80-\xff]/g, b => ansi[b.charCodeAt(0)]));
      }
      continue;
    }
    kontroll(i < fil.length);
    kontrollord.lastIndex = i;
    const match = kontrollord.exec(fil);
    if (!match) {
      const symbol = fil[i++];
      if (symbol === "*") grupp.hoppa = true;
      else if (symbol === "'") {
        const hex = fil.slice(i, i + 2);
        kontroll(/^[\da-f]{2}$/i.test(hex));
        skriv(ansi[Number.parseInt(hex, 16)]);
        i += 2;
      } else if (tecken.has(symbol)) skriv(tecken.get(symbol));
      continue;
    }
    i = kontrollord.lastIndex;
    const ord = match[1].toLowerCase(), tal = Number(match[2]);
    if (ord === "bin") {
      kontroll(tal >= 0 && tal <= fil.length - i);
      i += tal;
    } else if (dolt.has(ord)) grupp.hoppa = true;
    else if (!grupp.hoppa) {
      if (ord === "ansicpg") kontroll(tal === 1252);
      else if (ord === "v") grupp.dold = tal !== 0;
      else if (ord === "deleted") grupp.struken = tal !== 0;
      else if (ord === "plain") grupp.dold = grupp.struken = false;
      else if (ord === "uc") {
        kontroll(tal >= 0 && tal <= 32);
        grupp.uc = tal;
      } else if (ord === "u") {
        kontroll(tal >= -32768 && tal <= 65535);
        reserv = 0;
        skriv(String.fromCharCode(tal & 65535));
        reserv = grupp.uc;
      } else if (tecken.has(ord)) skriv(tecken.get(ord));
    }
  }
  kontroll(stack.length === 0 && text.isWellFormed());
  return text.replace(/\p{Cc}/gu, c => c === "\n" ? c : " ").split("\n").map(rad => {
    let start = 0, slut = rad.length;
    while (start < slut && (rad[start] === " " || rad[start] === "|")) start++;
    while (slut > start && (rad[slut - 1] === " " || rad[slut - 1] === "|")) slut--;
    return rad.slice(start, slut);
  }).join("\n");
}

/**
 * Textutdrag för sökning. Fel ger anroparen möjlighet att visa endast länken.
 * @param {Buffer} bytes
 * @param {string} url
 * @param {string} titel
 * @returns {Promise<import("../src/av/typer").AvPost[]>}
 */
export async function dokumentPoster(bytes, url, titel) {
  const kalla = new URL(url);
  kontroll(kalla.origin === "https://www.av.se" && !kalla.username && !kalla.password);
  const format = kalla.pathname.split(".").pop().toLowerCase();
  const maxBytes = (format === "pdf" ? 32 : 14) * MiB;
  kontroll(Buffer.isBuffer(bytes) && bytes.length > 0 && bytes.length <= maxBytes && titel?.trim());
  const poster = [];
  let kvar = MiB;
  function laggTill(s, etikett, lank = kalla.href) {
    kvar -= s.length;
    kontroll(kvar >= 0);
    s = s.replace(/[\u00ad\u200b]/g, "").split(/\r?\n/).map(x => x.replace(/\s+/gu, " ").trim()).filter(Boolean).join("\n");
    if (!/\p{L}/u.test(s)) return;
    let del = 0;
    while (s) {
      let i = s.length;
      if (i > 3500) {
        i = s.lastIndexOf("\n", 3500);
        if (i < 700) i = s.lastIndexOf(" ", 3500);
        if (i < 1) i = s.codePointAt(3499) > 0xffff ? 3499 : 3500;
      }
      del++;
      const bit = del > 1 || i < s.length ? ", del " + del : "";
      const rubrik = etikett + bit + ". Textutdrag. Layout och tabeller kan saknas.";
      poster.push({ typ: "dokument", titel: titel.trim(), rubrik, text: s.slice(0, i).trimEnd(), url: lank });
      s = s.slice(i).trimStart();
    }
  }

  if (format === "pdf") {
    kontroll(bytes.subarray(0, 1024).includes("%PDF-"));
    const pdf = await getDocumentProxy(new Uint8Array(bytes), {
      isEvalSupported: false, useSystemFonts: false, disableFontFace: true,
      useWorkerFetch: false, maxImageSize: 1, verbosity: 0,
    });
    try {
      kontroll(pdf.numPages <= 550);
      for (let sida = 1; sida <= pdf.numPages; sida++) {
        const { text } = await extractText(pdf, { pages: [sida], mergePages: false });
        kalla.hash = "page=" + sida;
        laggTill(text[0], "PDF, sida " + sida, kalla.href);
      }
    } finally {
      await pdf.loadingTask.destroy();
    }
  } else if (format === "rtf") {
    laggTill(rtfText(bytes), "RTF");
  } else if (format === "xlsx") {
    for (const blad of kalkylblad(bytes)) laggTill(blad.text, "XLSX, blad " + blad.nr);
  } else if (["docx", "odt", "ods"].includes(format)) {
    laggTill(skrivtext(bytes, format), format.toUpperCase());
  } else {
    throw new Error("Filformatet stöds inte.");
  }
  kontroll(poster.length);
  return poster;
}
