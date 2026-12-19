/**
 * Källkonfiguration för testurvalet. Sidnummer räknas fram av importen ur PDF:en,
 * de anges inte här. Ikraftträdande och avsaknad av ändringar är kontrollerat mot
 * Arbetsmiljöverkets författningshistorik 2026-12-12 (se docs/v1/KALLOR.md).
 */
export type KallDokument = {
  afs: "AFS 2023:1" | "AFS 2023:2";
  titel: string;
  pdf: string;
  webb: string;
  ikraft: string;
  harKapitel: boolean;
  /** Förväntade posttyper per bestämmelse. Används för att validera ett nytt index. */
  bestammelser: { kap: number | null; paragraf: number; typer: ("krav" | "allmant_rad")[] }[];
};

export const INDEXVERSION = "afs-v1-2026-12-12";
export const LYDELSE_PER = "2026-12-12";

export const KALLOR: KallDokument[] = [
  {
    afs: "AFS 2023:1",
    titel:
      "Arbetsmiljöverkets föreskrifter och allmänna råd (AFS 2023:1) om systematiskt arbetsmiljöarbete – grundläggande skyldigheter för dig med arbetsgivaransvar",
    pdf: "https://www.av.se/globalassets/filer/publikationer/foreskrifter/systematiskt-arbetsmiljoarbete-grundlaggande-skyldigheter-for-dig-med-arbetsgivaransvar-afs2023-1.pdf",
    webb: "https://www.av.se/arbetsmiljoarbete-och-inspektioner/publikationer/foreskrifter/afs-20231/",
    ikraft: "2025-01-01",
    harKapitel: false,
    bestammelser: [{ kap: null, paragraf: 14, typer: ["krav", "allmant_rad"] }],
  },
  {
    afs: "AFS 2023:2",
    titel:
      "Arbetsmiljöverkets föreskrifter och allmänna råd (AFS 2023:2) om planering och organisering av arbetsmiljöarbete – grundläggande skyldigheter för dig med arbetsgivaransvar",
    pdf: "https://www.av.se/globalassets/filer/publikationer/foreskrifter/planering-och-organisering-av-arbetsmiljoarbete-grundlaggande-skyldigheter-for-dig-med-arbetsgivaransvar-afs2023-2.pdf",
    webb: "https://www.av.se/arbetsmiljoarbete-och-inspektioner/publikationer/foreskrifter/afs-20232/",
    ikraft: "2025-01-01",
    harKapitel: true,
    bestammelser: [
      { kap: 2, paragraf: 6, typer: ["krav", "allmant_rad"] },
      { kap: 3, paragraf: 5, typer: ["krav"] },
      { kap: 5, paragraf: 7, typer: ["krav", "allmant_rad"] },
      { kap: 5, paragraf: 8, typer: ["krav"] },
    ],
  },
];
