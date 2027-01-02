import { SERVIDOR, K } from "./config";

export type Item = {
  id: string;
  kind: "song" | "album" | "artist" | "playlist";
  title: string;
  artist: string;
  album: string | null;
  thumb: string | null;
  duration: number | null;
};

const qs = (o: Record<string, string>) =>
  Object.entries(o).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");

export async function buscar(term: string, tipo = "songs"): Promise<Item[]> {
  const r = await fetch(`${SERVIDOR}/search?${qs({ q: term, type: tipo, k: K })}`);
  if (!r.ok) throw new Error(`búsqueda ${r.status}`);
  const j = await r.json();
  return j.items ?? [];
}

export async function browse(id: string): Promise<Item[]> {
  const r = await fetch(`${SERVIDOR}/browse?${qs({ id, k: K })}`);
  if (!r.ok) throw new Error(`browse ${r.status}`);
  const j = await r.json();
  return j.items ?? [];
}

export const urlStream = (id: string) => `${SERVIDOR}/stream/${id}?${qs({ k: K })}`;

export const despertar = () => fetch(`${SERVIDOR}/health`).catch(() => {});

export const mmss = (s: number | null) =>
  s ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}` : "";
