export type Typ = "krav" | "allmant_rad";

/** En post i källindexet: krav eller allmänna råd för en bestämmelse. */
export type Post = {
  id: string;
  afs: "AFS 2023:1" | "AFS 2023:2";
  kap: number | null;
  paragraf: number;
  typ: Typ;
  rubrik: string;
  text: string;
  kalla_url: string;
  kalla_sida: number;
  kalla_namn: string;
  giltig_fran: string;
  giltig_till: string | null;
  hamtad: string;
};

export type Index = {
  indexversion: string;
  lydelse_per: string;
  status: "preliminar";
  poster: Post[];
};
