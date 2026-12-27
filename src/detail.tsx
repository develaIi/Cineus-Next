import { useState } from "react";
import { api, list, type Entry, type S } from "./client";
import { t } from "./words";
import { avg, attributes, states, today } from "./logic";
import { Feedback, Poster, Select, Rating, useApp, useLoad } from "./ui";
export function Details({
  id,
  edit,
}: {
  id: string;
  edit: (x: Entry) => void;
}) {
  const { data: x, error } = useLoad(() => api("/api/v1/entry", { i: id }), id);
  const { act, save, back } = useApp();
  const [tab, T] = useState("overview"),
    [day, D] = useState(today()),
    [s, SN] = useState(""),
    [lo, L] = useState(1),
    [hi, H] = useState(1);
  if (!x) return <Feedback error={error} />;
  const watched = new Set(x.events.map((e) => e.episode)),
    seasons = [...new Set(x.episodes.map((a) => String(a.season)))],
    season = s || seasons[0],
    episodes = x.episodes.filter((e) => String(e.season) === season);
  const key = (e: S["Episode-Output"]) => e.season + "." + e.number;
  const next = x.episodes.find((a) => !watched.has(key(a)));
  const mark = (keys: string[], force = false) =>
    act({ action: "watch", day, ids: [id], keys, force });
  return (
    <>
      <button onClick={back}>← {t("back")}</button>
      <div className="detail">
        <div>
          <Poster hash={x.poster} name={x.name} large />
          <div className="row">
            <button onClick={() => edit(x)}>{t("edit")}</button>
            <button
              onClick={async () => {
                await act({
                  action: x.deleted ? "restore" : "delete",
                  ids: [id],
                });
                back();
              }}
            >
              {t(x.deleted ? "restore" : "delete")}
            </button>
          </div>
        </div>
        <section>
          <small>
            {t(x.kind)} · {x.year || "—"} · {x.runtime || "—"} {t("min")}
          </small>
          <h1>{x.name}</h1>
          <p>{x.original}</p>
          <div className="row">
            <Select
              name="status"
              values={states}
              value={x.status}
              set={(status) => act({ action: "state", ids: [id], day, status })}
            />
            <label>
              {t("date")}
              <input
                type="date"
                value={day}
                onChange={(e) => D(e.target.value)}
              />
            </label>
            <Rating value={x.score} set={(score) => save({ ...x, score })} />
            <strong>Ø {avg(x.episodes.map((a) => a.score)) ?? "—"}</strong>
          </div>
          {x.score && <Compare x={x} />}
          <div className="row">
            <button
              className="primary"
              onClick={() =>
                next
                  ? mark([key(next)])
                  : mark(x.episodes.length ? x.episodes.map(key) : [""], true)
              }
            >
              {next
                ? t("next") + " · " + key(next)
                : t(x.events.length ? "repeat" : "watch")}
            </button>
          </div>
          <div className="row tabs">
            {["overview", "episodes", "related", "history"].map((k) => (
              <button
                className={tab === k ? "active" : ""}
                key={k}
                onClick={() => T(k)}
              >
                {t(k)}
              </button>
            ))}
          </div>
          {tab === "overview" && (
            <>
              <p>{x.description || "—"}</p>
              {attributes.map(
                (k) =>
                  x[k].length > 0 && (
                    <p key={k}>
                      <b>{t(k)}</b> · {x[k].join(", ")}
                    </p>
                  ),
              )}
              <p>{x.notes}</p>
              <small>{Object.keys(x.external).join(" · ")}</small>
            </>
          )}
          {tab === "related" && <Relations x={x} />}
          {tab === "history" &&
            [...x.events].reverse().map((v) => (
              <div className="row" key={v.id}>
                {v.day} {v.inferred && t("inferred")} · {v.episode || x.name}
                <button
                  onClick={() =>
                    save({
                      ...x,
                      events: x.events.filter((a) => a.id !== v.id),
                    })
                  }
                >
                  {t("cancelWatch")}
                </button>
              </div>
            ))}
          {tab === "episodes" &&
            (!episodes.length ? (
              <button onClick={() => edit(x)}>{t("addSeason")}</button>
            ) : (
              <>
                <div className="row">
                  <Select
                    name="season"
                    values={seasons}
                    value={season}
                    set={SN}
                  />
                  <Rating
                    value={x.seasons[season]}
                    set={(v) => {
                      const a = { ...x.seasons };
                      if (v) a[season] = v;
                      else delete a[season];
                      save({ ...x, seasons: a });
                    }}
                  />
                  Ø {avg(episodes.map((e) => e.score)) ?? "—"}
                  <button onClick={() => mark(episodes.map(key))}>
                    {t("full")}
                  </button>
                </div>
                <div className="row">
                  <label>
                    {t("from")}
                    <input
                      type="number"
                      value={lo}
                      onChange={(e) => L(+e.target.value)}
                    />
                  </label>
                  <label>
                    {t("to")}
                    <input
                      type="number"
                      value={hi}
                      onChange={(e) => H(+e.target.value)}
                    />
                  </label>
                  <button
                    onClick={() =>
                      mark(
                        episodes
                          .filter((a) => a.number >= lo && a.number <= hi)
                          .map(key),
                      )
                    }
                  >
                    {t("range")}
                  </button>
                </div>
                {episodes.map((e) => (
                  <div className="row line" key={e.number}>
                    <b className="grow">
                      {e.special ? "✦ " + t("special") : ""} {key(e)} · {e.name}
                    </b>
                    <details>
                      <summary>{e.air || t("date")}</summary>
                      <label>
                        {t("premiere")}
                        <input
                          type="date"
                          value={e.air || ""}
                          onChange={(v) =>
                            save({
                              ...x,
                              episodes: x.episodes.map((a) =>
                                a === e
                                  ? { ...a, air: v.target.value || null }
                                  : a,
                              ),
                            })
                          }
                        />
                      </label>
                    </details>
                    <Rating
                      value={e.score}
                      set={(score) =>
                        save({
                          ...x,
                          episodes: x.episodes.map((a) =>
                            a === e ? { ...a, score } : a,
                          ),
                        })
                      }
                    />
                    <button onClick={() => mark([key(e)], true)}>
                      {watched.has(key(e)) ? "✓ " + t("repeat") : t("watch")}
                    </button>
                  </div>
                ))}
              </>
            ))}
        </section>
      </div>
    </>
  );
}
function Compare({ x }: { x: Entry }) {
  const { data } = useLoad(() => list({ score: x.score! }), String(x.score));
  return (
    <details>
      <summary>{t("compare")}</summary>
      <div className="row">
        {data
          ?.filter((v) => v.id !== x.id)
          .map((a) => (
            <span className="mini" key={a.id}>
              <Poster name={a.name} hash={a.poster} />
              {a.name}
            </span>
          ))}
      </div>
    </details>
  );
}
function Relations({ x }: { x: Entry }) {
  const [rows, R] = useState(x.related);
  return (
    <>
      {rows.map((r, i) => (
        <p key={i}>{r}</p>
      ))}
      {(["Shikimori", "Kinopoisk"] as const).map(
        (p) =>
          x.external[p] && (
            <button
              key={p}
              onClick={async () =>
                R([
                  ...rows,
                  ...(await api("/api/v1/related", { p, i: x.external[p] })),
                ])
              }
            >
              {p}
            </button>
          ),
      )}
    </>
  );
}
