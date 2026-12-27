import type { components, paths } from "./api";
export type S = components["schemas"];
export type Entry = S["Entry-Output"];
export type Card = S["Card"];
export type Options = S["Options"];
export type Query = S["Query"];
export type Result = S["Result"];
export type Art = S["Art-Output"];
export type Source = paths["/api/v1/search"]["get"]["parameters"]["query"]["p"];
export const providers: Source[] = ["TVmaze", "Shikimori", "TMDB", "Kinopoisk"];
const token = location.hash.slice(1) || sessionStorage.session || "";
sessionStorage.session = token;
history.replaceState(null, "", "/");
export const headers = { "X-Session": token };
type Path = Extract<keyof paths, `/api/v1/${string}`>;
type Method<K extends Path> = Exclude<paths[K]["get" | "post"], undefined>;
type Output<K extends Path> =
  Method<K> extends {
    responses: { 200: { content: { "application/json": infer T } } };
  }
    ? T
    : never;
type Args<K extends Path> =
  Method<K> extends { parameters: { query: infer T } } ? T : undefined;
type Body<K extends Path> =
  Method<K> extends {
    requestBody: { content: { "application/json": infer T } };
  }
    ? T extends object
      ? Partial<T>
      : T
    : FormData;
export async function api<K extends Path>(
  path: K,
  q?: Args<K>,
  body?: Body<K>,
): Promise<Output<K>> {
  const u = new URL(path, location.origin);
  if (q)
    for (const [k, v] of Object.entries(q)) u.searchParams.set(k, String(v));
  const form = body instanceof FormData;
  const res = await fetch(u, {
    method: body ? "POST" : "GET",
    headers: form
      ? headers
      : { ...headers, "Content-Type": "application/json" },
    body: form ? body : body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json();
  if (!res.ok) throw Error(data.code || "input");
  return data;
}
export function edit(body: Partial<S["Edit"]>) {
  return api("/api/v1/edit", undefined, body);
}
export function list(f: Partial<Query> = {}) {
  return api("/api/v1/catalog", undefined, f);
}
export async function download(fmt: "csv" | "json" | "ics" | "zip") {
  const id = await api("/api/v1/export", { fmt });
  const a = document.createElement("a");
  a.href = "/download/" + id;
  a.download = "Cineus." + fmt;
  a.click();
}
