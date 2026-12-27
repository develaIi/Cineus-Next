import type { Entry } from "./client";
export const states = [
  "planned",
  "watching",
  "watched",
  "paused",
  "dropped",
] as const;
export const kinds = ["movie", "tv", "anime"] as const;
export const attributes = [
  "genres",
  "countries",
  "director",
  "cast",
  "tags",
  "collections",
] as const;
export const meta = [
  "name",
  "original",
  "kind",
  "year",
  "runtime",
  "premiere",
  "description",
  "ongoing",
  ...attributes,
  "related",
] as const;
export const today = () => new Date().toLocaleDateString("sv-SE");
export function avg(values: (number | null)[]) {
  const ns = values.filter((v): v is number => !!v);
  return ns.length
    ? +(ns.reduce((a, b) => a + b) / ns.length).toFixed(2)
    : null;
}
export function confidence(a: Entry, b: Entry) {
  if (Object.keys(a.external).some((p) => a.external[p] === b.external[p]))
    return 100;
  if (
    a.kind !== b.kind ||
    ![a.name, a.original].some(
      (n) =>
        n &&
        [b.name, b.original].some((s) => s.toLowerCase() === n.toLowerCase()),
    )
  )
    return 0;
  return a.year && a.year === b.year ? 90 : 55;
}
