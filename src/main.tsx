import { useEffect, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  House,
  LibraryBig,
  CalendarDays,
  ChartColumn,
  Trash2,
  Settings2,
  Search,
  Plus,
  ChevronRight,
  Play,
  LayoutGrid,
  List,
  Table,
  SlidersHorizontal,
  Clapperboard,
  Star,
  Sparkles,
  ArrowRight,
  Check,
} from "lucide-react";
import {
  api,
  list,
  edit,
  download,
  type Options,
  type Query,
  type Card,
  type Entry,
  type S,
} from "./client";
import { t, translate } from "./words";
import { kinds, states, attributes, today, meta } from "./logic";
import {
  Context,
  useApp,
  useLoad,
  Feedback,
  Poster,
  Modal,
  Rating,
  Select,
} from "./ui";
import { Settings } from "./settings";
import { Editor } from "./editor";
import { Details } from "./detail";
import "./style.css";
const nav = {
  home: House,
  library: LibraryBig,
  calendar: CalendarDays,
  stats: ChartColumn,
  trash: Trash2,
  settings: Settings2,
};
const filters: Query = {
  q: "",
  kind: "",
  year: 0,
  score: 0,
  runtime: 0,
  attr: {},
  status: "",
  sort: "added",
  cursor: 0,
  trash: false,
  suggest: false,
};
function App() {
  const [o, O] = useState<Options>(),
    [page, P] = useState("home"),
    [rev, V] = useState(0),
    [modal, M] = useState(""),
    [x, X] = useState<Entry>(),
    [q, Q] = useState(""),
    [f, F] = useState(filters),
    [msg, N] = useState(""),
    [canUndo, U] = useState(false),
    [offline, A] = useState(!navigator.onLine);
  const last = useRef({ page: "home", y: 0 }),
    timer = useRef(0);
  function notice(s: string, undo = false) {
    N(s);
    U(undo);
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => N(""), 6500);
  }
  useEffect(() => {
    api("/api/v1/settings")
      .then((v) => {
        O(v);
        if (!v.ready) P("settings");
      })
      .catch((e) => N(e.message));
    function key(e: KeyboardEvent) {
      if (
        (e.ctrlKey || e.metaKey) &&
        e.code === "KeyK" &&
        !document.querySelector("dialog")
      ) {
        e.preventDefault();
        M("commands");
      }
    }
    function err(e: PromiseRejectionEvent) {
      notice(e.reason.message || "error");
    }
    function online() {
      A(!navigator.onLine);
    }
    window.addEventListener("keydown", key);
    window.addEventListener("unhandledrejection", err);
    window.addEventListener("online", online);
    window.addEventListener("offline", online);
  }, []);
  function go(k: string) {
    P(k);
    M("");
    window.scrollTo(0, 0);
  }
  function open(i: string) {
    if (!page.startsWith("@")) last.current = { page, y: scrollY };
    go("@" + i);
  }
  function back() {
    go(last.current.page);
    setTimeout(() => window.scrollTo(0, last.current.y), 160);
  }
  function add(query = "") {
    X(undefined);
    Q(query);
    M("add");
  }
  async function act(e: Partial<S["Edit"]>) {
    await edit(e);
    if (e.action === "undo" || (e.action === "save" && !e.entries))
      O(await api("/api/v1/settings"));
    V((n) => n + 1);
    notice(e.action === "undo" ? "cancelled" : "done", e.action !== "undo");
  }
  async function save(v: Entry) {
    try {
      await act({ action: "save", entries: [v] });
    } catch (e) {
      if ((e as Error).message === "duplicate" && confirm(t("duplicate")))
        await act({ action: "save", entries: [v], force: true });
      else throw e;
    }
  }
  async function set(v: Options) {
    await api("/api/v1/configure", undefined, v);
    O(v);
  }
  if (!o) return <Feedback error={msg} />;
  translate(o.lang);
  document.documentElement.dataset.theme = o.theme;
  document.title = o.tray ? "Cineus Next • Tray" : "Cineus Next";
  return (
    <Context.Provider
      value={{ o, set, go, add, open, act, save, rev, notice, back }}
    >
      <aside>
        <div className="brand">
          <i>
            <Clapperboard />
          </i>
          <span>
            Cineus <em>Next</em>
          </span>
        </div>
        <nav>
          {Object.entries(nav).map(([k, Icon]) => (
            <button
              key={k}
              aria-label={t(k)}
              className={page === k ? "active" : ""}
              onClick={() => go(k)}
            >
              <Icon />
              <span>{t(k)}</span>
            </button>
          ))}
        </nav>
        <div className="profile">
          <i>CN</i>
          <span>
            {t("account")}
            <small>{t("local")}</small>
          </span>
        </div>
      </aside>
      <main>
        <header className="top">
          <button className="search" onClick={() => M("commands")}>
            <Search />
            {t("search")}
            <kbd>Ctrl K</kbd>
          </button>
          {offline && <small>{t("offline")}</small>}
          <button className="primary" onClick={() => add()}>
            <Plus />
            {t("add")}
          </button>
        </header>
        {page.startsWith("@") ? (
          <Details
            key={page}
            id={page.slice(1)}
            edit={(v) => {
              X(v);
              Q("");
              M("edit");
            }}
          />
        ) : (
          <>
            {page !== "home" && <h1>{t(page)}</h1>}
            {page === "home" && <Home />}
            {(page === "library" || page === "trash") && (
              <Library key={page} f={f} set={F} trash={page === "trash"} />
            )}
            {page === "settings" && <Settings />}
            {page === "calendar" && <Calendar />}
            {page === "stats" && <Stats />}
          </>
        )}
      </main>
      {modal && (
        <Modal close={() => M("")} title={t(modal)}>
          {modal === "commands" ? (
            <Commands
              choose={(s) => {
                F({ ...filters, q: s });
                go("library");
              }}
            />
          ) : (
            <Editor initial={x} query={q} close={() => M("")} />
          )}
        </Modal>
      )}
      {msg && (
        <div className="toast" role="status">
          {t(msg)}
          {canUndo && (
            <button onClick={() => act({ action: "undo" })}>{t("undo")}</button>
          )}
        </div>
      )}
    </Context.Provider>
  );
}
function Commands({ choose }: { choose: (s: string) => void }) {
  const [q, Q] = useState("");
  const { data } = useLoad(() => list({ q }), q);
  const { go, open, add, act } = useApp();
  return (
    <>
      <input
        aria-label={t("search")}
        autoFocus
        value={q}
        placeholder={t("search")}
        onChange={(e) => Q(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") choose(q);
        }}
      />
      <div className="row">
        {Object.keys(nav).map((k) => (
          <button key={k} onClick={() => go(k)}>
            {t(k)}
          </button>
        ))}
        <button onClick={() => add(q)}>+ {t("add")}</button>
        <button
          onClick={async () => {
            await act({ action: "undo" });
            go("library");
          }}
        >
          {t("undo")}
        </button>
      </div>
      {data?.slice(0, 10).map((a) => (
        <button className="wide" key={a.id} onClick={() => open(a.id)}>
          {a.name} · {a.year || t(a.kind)}
        </button>
      ))}
    </>
  );
}
function Empty() {
  const { add } = useApp();
  return (
    <section className="panel blank">
      <Clapperboard />
      <h2>{t("empty")}</h2>
      <button onClick={() => add()}>+ {t("add")}</button>
    </section>
  );
}
function Cards({
  rows,
  mode = "grid",
  select,
  ids = [],
  trash = false,
  suggest = false,
}: {
  rows: Card[];
  mode?: string;
  select?: (i: string) => void;
  ids?: string[];
  trash?: boolean;
  suggest?: boolean;
}) {
  const { open, act } = useApp();
  return (
    <div className={mode}>
      {rows.map((a) => (
        <article key={a.id} className={ids.includes(a.id) ? "picked" : ""}>
          <button
            className="card"
            onClick={() => (select ? select(a.id) : open(a.id))}
          >
            <Poster name={a.name} hash={a.poster} />
            {(a.score || a.average) && (
              <span className="badge">
                <Star />
                {a.score || "Ø " + a.average!.toFixed(1)}
              </span>
            )}
            <strong>{a.name}</strong>
            <small>
              {a.year || "—"} · {t(a.kind)}
            </small>
            <small>
              {t(a.status)} {a.total > 0 && " · " + a.done + "/" + a.total}
            </small>
          </button>
          {suggest && (
            <p>{a.reason ? t("because") + " · " + a.reason : t("plan")}</p>
          )}
          {select ? (
            <span>
              {ids.includes(a.id) ? "✓ " + t("selected") : t("choose")}
            </span>
          ) : trash ? (
            <button onClick={() => act({ action: "restore", ids: [a.id] })}>
              {t("restore")}
            </button>
          ) : suggest ? (
            <button onClick={() => act({ action: "hide", ids: [a.id] })}>
              {t("hidden")}
            </button>
          ) : a.next ? (
            <button
              className="next"
              aria-label={a.next + " " + t("next") + " " + a.name}
              onClick={() =>
                act({ action: "watch", ids: [a.id], keys: [a.next] })
              }
            >
              <Play />
              {a.next}
            </button>
          ) : null}
        </article>
      ))}
    </div>
  );
}
function Home() {
  const { go, add, open, act } = useApp();
  const { data, error } = useLoad(
    async () =>
      Promise.all([
        list(),
        list({ status: "watching" }),
        list({ status: "watched" }),
        api("/api/v1/calendar"),
        list({ suggest: true }),
      ]),
    "",
  );
  if (!data) return <Feedback error={error} />;
  const [recent, watching, seen, dates, picks] = data;
  const a = watching[0] || recent[0],
    fresh = seen.filter((c) => c.next);
  return (
    <>
      <section className="hero">
        <div>
          <small>
            <Sparkles />
            {t(a ? (watching.length ? "continue" : "recent") : "homeTitle")}
          </small>
          <h1>{a?.name || t("startHere")}</h1>
          <p>
            {a
              ? [
                  a.year || "",
                  t(a.kind),
                  a.total ? a.done + " / " + a.total : t(a.status),
                ]
                  .filter(Boolean)
                  .join("   ·   ")
              : t("first")}
          </p>
          <div className="row">
            {a?.next ? (
              <button
                className="primary"
                onClick={() =>
                  act({ action: "watch", ids: [a.id], keys: [a.next] })
                }
              >
                <Check />
                {t("next")} · {a.next}
              </button>
            ) : (
              <button className="primary" onClick={() => add()}>
                <Plus />
                {t("add")}
              </button>
            )}
            {a && (
              <button onClick={() => open(a.id)}>
                {t("more")}
                <ChevronRight />
              </button>
            )}
          </div>
        </div>
        {a?.poster && (
          <div className="heroArt">
            <Poster name={a.name} hash={a.poster} />
          </div>
        )}
      </section>
      {fresh.length > 0 && (
        <>
          <h2>{t("fresh")}</h2>
          <Cards rows={fresh.slice(0, 5)} />
        </>
      )}
      {watching.length > 1 && (
        <>
          <h2>{t("continue")}</h2>
          <Cards rows={watching.slice(1, 6)} />
        </>
      )}
      <div className="heading">
        <h2>{t("recent")}</h2>
        <button onClick={() => go("library")}>
          {t("library")}
          <ArrowRight />
        </button>
      </div>
      {recent.length ? <Cards rows={recent.slice(0, 6)} /> : <Empty />}
      <h2>{t("upcoming")}</h2>
      {dates
        .filter((r) => r.day >= today())
        .slice(0, 5)
        .map((r) => (
          <button
            key={r.id + r.key}
            className="wide"
            onClick={() => open(r.id)}
          >
            {r.day} · {r.label} {r.key}
          </button>
        ))}
      {!dates.some((r) => r.day >= today()) && <p>{t("empty")}</p>}
      {!!picks.length && (
        <>
          <h2>{t("tonight")}</h2>
          <Cards rows={picks.slice(0, 5)} suggest />
        </>
      )}
    </>
  );
}
function Library({
  f,
  set,
  trash,
}: {
  f: Query;
  set: (f: Query) => void;
  trash: boolean;
}) {
  const { o, set: options, act } = useApp();
  const [mode, M] = useState(localStorage.mode || "grid"),
    [show, H] = useState(false),
    [batch, B] = useState(false),
    [ids, I] = useState<string[]>([]),
    [diff, D] = useState<Entry[]>([]),
    [busy, W] = useState(false);
  const { data, error } = useLoad(
    () => list({ ...f, trash }),
    JSON.stringify(f),
  );
  function patch(v: Partial<Query>) {
    set({ ...f, cursor: 0, ...v });
  }
  async function bulk(action: S["Edit"]["action"], status?: Entry["status"]) {
    await act({
      action,
      ids,
      status,
      text: action === "tag" ? prompt(t("tags")) || "" : "",
    });
    I([]);
    B(false);
  }
  async function refresh() {
    W(true);
    try {
      const changes = await api("/api/v1/refresh", undefined, ids);
      D(changes);
    } finally {
      W(false);
    }
  }
  return (
    <>
      <div className="row">
        <input
          className="grow"
          placeholder={t("search")}
          aria-label={t("search")}
          value={f.q}
          onChange={(e) => patch({ q: e.target.value })}
        />
        <button className={show ? "active" : ""} onClick={() => H(!show)}>
          <SlidersHorizontal />
          {t("filters")}
        </button>
        {Object.entries({ grid: LayoutGrid, list: List, table: Table }).map(
          ([k, Icon]) => (
            <button
              aria-label={t(k)}
              key={k}
              className={mode === k ? "active" : ""}
              onClick={() => {
                M(k);
                localStorage.mode = k;
              }}
            >
              <Icon />
            </button>
          ),
        )}
        <button
          onClick={() => {
            B(!batch);
            I([]);
          }}
        >
          {t(batch ? "cancel" : "choose")}
        </button>
      </div>
      <div className="row">
        {["", ...kinds].map((k) => (
          <button
            className={f.kind === k ? "active" : ""}
            key={k}
            onClick={() => patch({ kind: k })}
          >
            {t(k || "all")}
          </button>
        ))}
        <Select
          name="sort"
          values={["added", "name", "year", "score", "runtime"] as const}
          value={f.sort}
          set={(sort) => patch({ sort })}
        />
        <button
          className={f.suggest ? "active" : ""}
          onClick={() => patch({ suggest: !f.suggest })}
        >
          <Sparkles />
          {t("tonight")}
        </button>
        <button onClick={() => set(filters)}>{t("reset")}</button>
      </div>
      {show && (
        <div className="panel row">
          <Select
            name="status"
            value={f.status}
            values={states}
            set={(status) => patch({ status })}
            all
          />
          <Rating
            value={f.score}
            set={(score) => patch({ score: score || 0 })}
          />
          {(["year", "runtime"] as const).map((k) => (
            <label key={k}>
              {t(k)} {k === "runtime" && t("max")}
              <input
                type="number"
                min="0"
                value={f[k] || ""}
                onChange={(e) => patch({ [k]: +e.target.value })}
              />
            </label>
          ))}
          {attributes.map((k) => (
            <label key={k}>
              {t(k)}
              <input
                value={f.attr[k] || ""}
                onChange={(e) =>
                  patch({ attr: { ...f.attr, [k]: e.target.value } })
                }
              />
            </label>
          ))}
          <button
            onClick={() => {
              const name = prompt(t("smart"));
              if (name)
                options({
                  ...o,
                  smart: { ...o.smart, [name]: { ...f, cursor: 0 } },
                });
            }}
          >
            + {t("smart")}
          </button>
        </div>
      )}
      <div className="row">
        {Object.entries(o.smart).map(([k, v]) => (
          <button key={k} onClick={() => set(v)}>
            ✦ {k}
          </button>
        ))}
        {Object.entries({
          status: f.status,
          year: f.year,
          score: f.score,
          runtime: f.runtime,
          ...f.attr,
        })
          .filter(([, v]) => v)
          .map(([k, v]) => (
            <button
              key={k}
              onClick={() =>
                patch(
                  k in f.attr
                    ? { attr: { ...f.attr, [k]: "" } }
                    : { [k]: typeof v === "string" ? "" : 0 },
                )
              }
            >
              {t(k)} · {t(String(v))} ×
            </button>
          ))}
      </div>
      {batch && (
        <div className="panel row">
          {t("selected")} · {ids.length}
          <button onClick={() => I(data?.map((a) => a.id) || [])}>
            {t("all")}
          </button>
          {ids.length > 0 && (
            <>
              <button onClick={() => bulk(trash ? "restore" : "delete")}>
                {t(trash ? "restore" : "delete")}
              </button>
              <Select
                name="status"
                values={states}
                value=""
                all
                set={(s) => s && bulk("state", s)}
              />
              <button onClick={() => bulk("tag")}>+ {t("tags")}</button>
              {ids.length === 2 && (
                <button onClick={() => bulk("merge")}>{t("merge")}</button>
              )}
              <button onClick={refresh}>{t("refresh")}</button>
            </>
          )}
          {busy && <progress />}
        </div>
      )}
      {!!diff.length && (
        <Modal title={t("changes")} close={() => D([])}>
          {diff.map((x) => (
            <Diff key={x.id} x={x} />
          ))}
          <button
            onClick={async () => {
              await act({ action: "refresh", entries: diff });
              D([]);
            }}
          >
            {t("apply")}
          </button>
        </Modal>
      )}
      {!data ? (
        <Feedback error={error} />
      ) : data.length ? (
        <Cards
          mode={mode}
          rows={data}
          trash={trash}
          suggest={f.suggest}
          ids={ids}
          select={
            batch
              ? (i) =>
                  I(ids.includes(i) ? ids.filter((a) => a !== i) : [...ids, i])
              : undefined
          }
        />
      ) : (
        <Empty />
      )}
      <div className="row">
        {f.cursor > 0 && (
          <button onClick={() => patch({ cursor: f.cursor - 60 })}>
            {t("prevPage")}
          </button>
        )}
        {data?.length === 60 && (
          <button
            onClick={() => {
              patch({ cursor: f.cursor + 60 });
              window.scrollTo(0, 0);
            }}
          >
            {t("nextPage")}
          </button>
        )}
      </div>
    </>
  );
}
function Diff({ x }: { x: Entry }) {
  const { data } = useLoad(() => api("/api/v1/entry", { i: x.id }), x.id);
  if (!data) return <progress />;
  const fields = meta.filter((k) => String(data[k]) !== String(x[k]));
  return (
    <section>
      <b>{x.name}</b>
      {fields.map((k) => (
        <p key={k}>
          {t(k)} · {String(data[k])} → {String(x[k])}
        </p>
      ))}
      <p>
        {t("episodes")} · {data.episodes.length} → {x.episodes.length}
      </p>
    </section>
  );
}
function Calendar() {
  const { open } = useApp();
  const { data, error } = useLoad(() => api("/api/v1/calendar"), "");
  const [month, M] = useState(today().slice(0, 7));
  const rows = data?.filter((r) => r.day.startsWith(month));
  return (
    <>
      <div className="row">
        <input
          aria-label={t("calendar")}
          type="month"
          value={month}
          onChange={(e) => M(e.target.value)}
        />
        <button onClick={() => download("ics")}>{t("export")} ICS ↓</button>
      </div>
      {!rows ? (
        <Feedback error={error} />
      ) : !rows.length ? (
        <Empty />
      ) : (
        rows.map((r) => (
          <button
            className="wide"
            key={r.id + r.key}
            onClick={() => open(r.id)}
          >
            <b>{r.day}</b> {r.label} · {r.key || t("premiere")}
          </button>
        ))
      )}
    </>
  );
}
function Stats() {
  const [start, A] = useState(today().slice(0, 4) + "-01-01"),
    [end, B] = useState(today());
  const { data, error } = useLoad(
    () => api("/api/v1/stats", { start, end }),
    start + end,
  );
  return (
    <>
      <div className="row">
        <label>
          {t("from")}
          <input
            type="date"
            value={start}
            onChange={(e) => A(e.target.value)}
          />
        </label>
        <label>
          {t("to")}
          <input type="date" value={end} onChange={(e) => B(e.target.value)} />
        </label>
        <Select
          name="year"
          values={Array.from({ length: 50 }, (_, i) =>
            String(new Date().getFullYear() - i),
          )}
          value={start.slice(0, 4)}
          set={(y) => {
            A(y + "-01-01");
            B(y + "-12-31");
          }}
        />
      </div>
      {!data ? (
        <Feedback error={error} />
      ) : !data.summary.views ? (
        <Empty />
      ) : (
        <div className="columns">
          {Object.entries(data)
            .reverse()
            .map(([k, v]) => (
              <section key={k} className="panel">
                <h2>{t(k)}</h2>
                {Object.entries(v).map(([label, n]) => (
                  <div key={label} className="row">
                    <span className="grow">
                      {k === "summary" ? t(label) : label}
                    </span>
                    {k !== "summary" && (
                      <meter
                        min="0"
                        max={Math.max(...Object.values(v))}
                        value={n}
                      />
                    )}
                    <b>{n}</b>
                  </div>
                ))}
              </section>
            ))}
        </div>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
