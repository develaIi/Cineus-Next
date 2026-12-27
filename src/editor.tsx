import { useState, useEffect } from "react";
import { Lock, Plus, Search } from "lucide-react";
import {
  api,
  list,
  providers,
  type Entry,
  type Result,
  type Source,
  type Art,
  type Card,
} from "./client";
import { confidence, kinds, meta, states, today } from "./logic";
import { t } from "./words";
import { Poster, Select, Rating, upload, useApp } from "./ui";
const source = (x: Entry) => Object.keys(x.external)[0] as Source;
export function Editor({
  initial,
  query = "",
  close,
}: {
  initial?: Entry;
  query?: string;
  close: () => void;
}) {
  const { o, save } = useApp();
  const [x, set] = useState(initial),
    [q, Q] = useState(query),
    [results, R] = useState<Result[]>([]),
    [busy, B] = useState<Record<string, string>>({}),
    [error, E] = useState(""),
    [loading, L] = useState(false),
    [language, F] = useState(""),
    [width, W] = useState(0),
    [similar, C] = useState<Card[]>([]);
  const patch = (v: Partial<Entry>) => set((old) => old && { ...old, ...v });
  const [selected, S] = useState<Result[]>([]);
  const [links, U] = useState<{ p: Source; item: [string, string] }[]>([]);
  const [attempt, A] = useState(0);
  useEffect(() => {
    if (!x?.score) {
      C([]);
      return;
    }
    list({ score: x.score })
      .then((a) => C(a.filter((y) => y.id !== x.id)))
      .catch(() => {});
  }, [x?.score]);
  useEffect(() => {
    if (!q.trim()) return;
    let active = true;
    const timer = setTimeout(() => {
      R([]);
      B(Object.fromEntries(o.enabled.map((p) => [p, "loading"])));
      for (const p of providers.filter((p) => o.enabled.includes(p)))
        api("/api/v1/search", { p, q })
          .then((a) => {
            if (active) {
              R((old) => [...old, ...a]);
              B((old) => ({ ...old, [p]: a.length ? "ok" : "none" }));
            }
          })
          .catch((e) => {
            if (active) B((old) => ({ ...old, [p]: e.message }));
          });
    }, 400);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [q, attempt]);
  function addArt(a: Art, select = true) {
    set((old) =>
      old
        ? {
            ...old,
            art: [...old.art.filter((v) => v.hash !== a.hash), a],
            ...(select
              ? {
                  poster: a.hash,
                  sources: { ...old.sources, poster: a.source },
                }
              : {}),
          }
        : old,
    );
  }
  async function file(f?: File) {
    if (f)
      try {
        addArt(await upload(f));
      } catch (e) {
        E((e as Error).message);
      }
  }
  useEffect(() => {
    function paste(e: ClipboardEvent) {
      if (x && e.clipboardData?.files[0]) file(e.clipboardData.files[0]);
    }
    window.addEventListener("paste", paste);
    return () => window.removeEventListener("paste", paste);
  }, [x]);
  async function pick(r: Result) {
    L(true);
    E("");
    const p = source(r.entry);
    try {
      const full = (
        await api("/api/v1/search", {
          p,
          q: r.entry.external[p],
          details: true,
        })
      )[0];
      const incoming = full.entry;
      S((old) => [...old.filter((a) => source(a.entry) !== p), full]);
      if (!x) set(incoming);
      else {
        const y = {
          ...x,
          external: { ...x.external, ...incoming.external },
          sources: { ...x.sources },
        };
        for (const k of meta) {
          const order = o.priority[o.lang]?.[k] || [],
            prior = x.sources[k] || "manual";
          if (
            prior !== "manual" &&
            order.includes(p) &&
            (!order.includes(prior) ||
              order.indexOf(p) < order.indexOf(prior)) &&
            incoming[k]
          ) {
            Object.assign(y, { [k]: incoming[k] });
            y.sources[k] = p;
          }
        }
        set(y);
      }
      U((old) => [...old, ...full.images.map((item) => ({ p, item }))]);
      if (full.images.length)
        try {
          addArt(await api("/api/v1/art", { p }, full.images[0]), !x?.poster);
        } catch (e) {
          E((e as Error).message);
        }
    } catch (e) {
      E((e as Error).message);
      if (!x && (e as Error).message !== "restricted") set(r.entry);
    } finally {
      L(false);
    }
  }
  async function gallery() {
    if (!x) return;
    L(true);
    for (const p of providers.filter((p) => x.external[p]))
      try {
        const images = await api("/api/v1/gallery", { p, i: x.external[p] });
        U((old) => [...old, ...images.map((item) => ({ p, item }))]);
        for (const item of images)
          try {
            addArt(await api("/api/v1/art", { p }, item), false);
          } catch (e) {
            E((e as Error).message);
          }
      } catch (e) {
        E((e as Error).message);
      }
    L(false);
  }
  async function submit() {
    if (!x?.name.trim()) {
      E("input");
      return;
    }
    L(true);
    E("");
    const y = structuredClone(x);
    if (y.status === "watched" && initial?.status !== "watched") {
      const seen = new Set(y.events.map((e) => e.episode));
      for (const k of y.episodes.length
        ? y.episodes.map((a) => a.season + "." + a.number)
        : [""])
        if (!seen.has(k))
          y.events.push({
            episode: k,
            id: crypto.randomUUID(),
            day: today(),
            inferred: false,
          });
    }
    try {
      await save(y);
      close();
    } catch (e) {
      E((e as Error).message);
    } finally {
      L(false);
    }
  }
  const groups: Result[][] = [];
  for (const r of results) {
    const found = groups.find((a) => confidence(a[0].entry, r.entry) >= 90);
    if (found) found.push(r);
    else groups.push([r]);
  }
  return (
    <>
      <div className="row">
        <label className="grow">
          {t("query")}
          <input
            autoFocus={!x}
            value={q}
            placeholder="TVmaze · TMDB · Shikimori · Kinopoisk"
            onChange={(e) => Q(e.target.value)}
          />
        </label>
        <button onClick={() => A(attempt + 1)}>
          <Search />
          {t("find")}
        </button>
        {!x && (
          <button
            onClick={async () =>
              set({ ...(await api("/api/v1/blank")), name: "" })
            }
          >
            <Plus />
            {t("manual")}
          </button>
        )}
      </div>
      {q && (
        <>
          <div className="row">
            {Object.entries(busy).map(([p, v]) => (
              <small key={p}>
                {p} · {t(v)}
              </small>
            ))}
            {!o.enabled.length && t("disabled")}
          </div>
          <div className="results">
            {groups.map((group) => (
              <div key={group[0].entry.id} className="row">
                <b className="grow">
                  {group[0].entry.name} · {group[0].entry.year || "—"} ·{" "}
                  {t(group[0].entry.kind)}
                </b>
                {group.length > 1 && (
                  <small>≈ {confidence(group[0].entry, group[1].entry)}%</small>
                )}
                {group.map((r) => (
                  <button
                    key={r.entry.id}
                    disabled={loading}
                    onClick={() => pick(r)}
                  >
                    {source(r.entry)} +
                  </button>
                ))}
              </div>
            ))}
          </div>
        </>
      )}
      {x && (
        <div className="editLayout">
          <section
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              file(e.dataTransfer.files[0]);
            }}
          >
            <Poster name={x.name} hash={x.poster} large />
            <label>
              {t("upload")}
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp"
                onChange={(e) => file(e.target.files?.[0])}
              />
            </label>
            <button disabled={loading} onClick={gallery}>
              {t("gallery")}
            </button>
            {links.length > 0 && (
              <button
                onClick={async () => {
                  for (const a of links)
                    try {
                      addArt(
                        await api("/api/v1/art", { p: a.p }, a.item),
                        false,
                      );
                    } catch (e) {
                      E((e as Error).message);
                    }
                }}
              >
                {t("retry")}
              </button>
            )}
            {x.art.length > 1 && (
              <>
                <label>
                  {t("language")}
                  <input value={language} onChange={(e) => F(e.target.value)} />
                </label>
                <label>
                  {t("resolution")}
                  <input
                    type="number"
                    value={width}
                    onChange={(e) => W(+e.target.value)}
                  />
                </label>
              </>
            )}
            <div className="art">
              {x.art
                .filter(
                  (a) => a.width >= width && a.language.includes(language),
                )
                .map((a) => (
                  <button key={a.hash} onClick={() => addArt(a)}>
                    <Poster name={x.name} hash={a.hash} />
                    {a.source} {a.width}×{a.height} {a.language}
                  </button>
                ))}
            </div>
          </section>
          <section>
            <div className="row">
              <Select
                name="status"
                values={states}
                value={x.status}
                set={(status) => patch({ status })}
              />
              <Rating value={x.score} set={(score) => patch({ score })} />
              <label>
                <input
                  type="checkbox"
                  checked={x.notify}
                  onChange={(e) => patch({ notify: e.target.checked })}
                />
                {t("notify")}
              </label>
            </div>
            {!!similar.length && (
              <div className="row">
                {t("compare")}
                {similar.slice(0, 5).map((c) => (
                  <span className="mini" key={c.id}>
                    <Poster name={c.name} hash={c.poster} />
                    {c.name}
                  </span>
                ))}
              </div>
            )}
            {selected.length > 1 && (
              <div className="row">
                {selected.map((r) => (
                  <button
                    key={r.entry.id}
                    onClick={() => {
                      const incoming = r.entry.episodes.filter(
                        (a) =>
                          !x.episodes.some(
                            (b) =>
                              a.number === b.number && a.season === b.season,
                          ),
                      );
                      patch({ episodes: [...x.episodes, ...incoming] });
                    }}
                  >
                    {t("episodes")} · {source(r.entry)} +
                  </button>
                ))}
              </div>
            )}
            {meta.map((k) => {
              const val = x[k],
                src = x.sources[k] || "manual";
              function change(v: unknown, p = "manual") {
                patch({ [k]: v, sources: { ...x!.sources, [k]: p } });
              }
              return (
                <div key={k} className="field">
                  <label>
                    <span>
                      {t(k)}{" "}
                      <small>
                        {src === "manual" ? (
                          <Lock aria-label={t("locked")} />
                        ) : (
                          src
                        )}
                      </small>
                    </span>
                    {k === "description" ? (
                      <textarea
                        rows={4}
                        value={x.description}
                        onChange={(e) => change(e.target.value)}
                      />
                    ) : k === "kind" ? (
                      <select
                        value={x.kind}
                        onChange={(e) => change(e.target.value)}
                      >
                        {kinds.map((v) => (
                          <option key={v} value={v}>
                            {t(v)}
                          </option>
                        ))}
                      </select>
                    ) : typeof val === "boolean" ? (
                      <input
                        type="checkbox"
                        checked={val}
                        onChange={(e) => change(e.target.checked)}
                      />
                    ) : (
                      <input
                        type={
                          typeof val === "number"
                            ? "number"
                            : k === "premiere"
                              ? "date"
                              : "text"
                        }
                        value={Array.isArray(val) ? val.join(",") : val || ""}
                        onBlur={() => {
                          if (Array.isArray(val))
                            patch({
                              [k]: val.map((s) => s.trim()).filter(Boolean),
                            });
                        }}
                        onChange={(e) =>
                          change(
                            Array.isArray(val)
                              ? e.target.value.split(",")
                              : typeof val === "number"
                                ? +e.target.value
                                : k === "premiere"
                                  ? e.target.value || null
                                  : e.target.value,
                          )
                        }
                      />
                    )}
                  </label>
                  {selected.map((r) => (
                    <button
                      key={r.entry.id}
                      onClick={() => change(r.entry[k], source(r.entry))}
                    >
                      {source(r.entry)} · {String(r.entry[k] ?? "—")}
                    </button>
                  ))}
                </div>
              );
            })}
            <label>
              {t("notes")}
              <textarea
                value={x.notes}
                onChange={(e) => patch({ notes: e.target.value })}
              />
            </label>
            {x.kind !== "movie" && <SeasonBuilder x={x} set={set} />}
          </section>
        </div>
      )}
      <footer>
        {error && <strong role="alert">{t(error)}</strong>}
        {loading && <progress />}
        {x && (
          <button
            className="primary"
            disabled={loading || !x.name.trim()}
            onClick={submit}
          >
            {t("save")}
          </button>
        )}
      </footer>
    </>
  );
}
export function SeasonBuilder({
  x,
  set,
}: {
  x: Entry;
  set: (x: Entry) => void;
}) {
  const [s, S] = useState(1),
    [n, N] = useState(12);
  return (
    <div className="row">
      <label>
        {t("season")}
        <input
          type="number"
          min="0"
          value={s}
          onChange={(e) => S(+e.target.value)}
        />
      </label>
      <label>
        {t("episodesCount")}
        <input
          type="number"
          min="1"
          value={n}
          onChange={(e) => N(+e.target.value)}
        />
      </label>
      <button
        disabled={n < 1 || s < 0 || n > 10000}
        onClick={() => {
          const es = [...x.episodes],
            keys = new Set(
              es.filter((a) => a.season === s).map((a) => a.number),
            );
          for (let i = 1; i <= n; i++)
            if (!keys.has(i))
              es.push({
                season: s,
                number: i,
                name: "",
                air: null,
                score: null,
                special: s === 0,
                runtime: 0,
              });
          set({
            ...x,
            episodes: es.sort(
              (a, b) => a.season - b.season || a.number - b.number,
            ),
          });
          S(s + 1);
        }}
      >
        {t("addSeason")} · {x.episodes.length}
      </button>
    </div>
  );
}
