import { useState } from "react";
import {
  api,
  download,
  providers,
  headers,
  type S,
  type Options,
} from "./client";
import { t } from "./words";
import { meta } from "./logic";
import { Select, useApp } from "./ui";
export function Settings() {
  const { o, set, go, notice } = useApp();
  const [v, V] = useState(o),
    [keys, K] = useState<Record<string, string>>({}),
    [report, R] = useState(""),
    [error, E] = useState(""),
    [field, F] = useState("description");
  const change = (x: Partial<Options>) => V({ ...v, ...x });
  async function store(ready = false) {
    for (const p of ["TMDB", "Kinopoisk", "proxy"] as const)
      if (keys[p]) await api("/api/v1/credential", { p }, { value: keys[p] });
    K({});
    await set({ ...v, ready: ready || v.ready });
  }
  async function test() {
    E("");
    R(t("loading"));
    try {
      await store();
      await Promise.all(
        providers
          .filter((p) => v.enabled.includes(p))
          .map(async (p) => {
            const r = await api("/api/v1/diagnose", { p });
            R(
              (old) =>
                (old === t("loading") ? "" : old) +
                p +
                " · API " +
                t(r.API) +
                " · Images " +
                t(r.Images) +
                "\n",
            );
          }),
      );
    } catch (e) {
      E((e as Error).message);
      R("");
    }
  }
  const order = v.priority[v.lang]?.[field] || [];
  return (
    <>
      <div className="columns">
        <section className="panel">
          <h2>{o.ready ? t("settings") : t("welcome")}</h2>
          <div className="row">
            <label>
              {t("language")}
              <select
                value={v.lang}
                onChange={async (e) => {
                  const lang = e.target.value as Options["lang"];
                  change({ lang });
                  await set({ ...o, lang });
                }}
              >
                <option value="ru">Русский</option>
                <option value="en">English</option>
              </select>
            </label>
            <Select
              name="theme"
              values={["dark", "light", "system"] as const}
              value={v.theme}
              set={(theme) => change({ theme })}
            />
          </div>
          {(["auto", "tray"] as const).map((k) => (
            <label key={k}>
              <input
                type="checkbox"
                checked={v[k]}
                onChange={() => change({ [k]: !v[k] })}
              />
              {t(k)}
            </label>
          ))}
          <h3>{t("sources")}</h3>
          {providers.map((p) => (
            <label key={p}>
              <input
                type="checkbox"
                checked={v.enabled.includes(p)}
                onChange={() =>
                  change({
                    enabled: v.enabled.includes(p)
                      ? v.enabled.filter((a) => a !== p)
                      : [...v.enabled, p],
                  })
                }
              />
              {p}
            </label>
          ))}
          <small>{t("secret")}</small>
          {["TMDB", "Kinopoisk"].map((p) => (
            <label key={p}>
              {p} {p === "TMDB" ? "Read Access Token" : "API Key"}
              <input
                type="password"
                autoComplete="off"
                value={keys[p] || ""}
                onChange={(e) => K({ ...keys, [p]: e.target.value })}
              />
            </label>
          ))}
          <h3>
            {t("priority")} · {v.lang}
          </h3>
          <Select name="field" values={meta} value={field} set={F} />
          <div className="row">
            {providers.map((p) => (
              <button
                key={p}
                onClick={() =>
                  change({
                    priority: {
                      ...v.priority,
                      [v.lang]: {
                        ...v.priority[v.lang],
                        [field]: order.includes(p)
                          ? order.filter((x) => x !== p)
                          : [...order, p],
                      },
                    },
                  })
                }
              >
                {order.includes(p) && order.indexOf(p) + 1 + " · "}
                {p}
              </button>
            ))}
          </div>
        </section>
        <div>
          <section className="panel">
            <h2>{t("network")}</h2>
            <Select
              name="network"
              values={["system", "direct", "proxy"] as const}
              value={v.mode}
              set={(mode) => change({ mode })}
            />
            {v.mode === "proxy" && (
              <label>
                {t("proxy")}
                <input
                  type="password"
                  placeholder="socks5://user:password@host:port"
                  value={keys.proxy || ""}
                  onChange={(e) => K({ ...keys, proxy: e.target.value })}
                />
              </label>
            )}
            <label>
              <input
                type="checkbox"
                checked={v.doh}
                onChange={() => change({ doh: !v.doh })}
              />
              DNS over HTTPS · Google
            </label>
            <div className="row">
              <button onClick={test}>{t("test")}</button>
              {report && (
                <button onClick={() => navigator.clipboard.writeText(report)}>
                  {t("copy")}
                </button>
              )}
            </div>
            <pre>{report}</pre>
          </section>
          <section className="panel">
            <h2>{t("backup")}</h2>
            <label>
              {t("folder")}
              <input
                value={v.folder}
                onChange={(e) => change({ folder: e.target.value })}
              />
            </label>
            <div className="row">
              {(["zip", "json", "csv", "ics"] as const).map((f) => (
                <button key={f} onClick={() => download(f)}>
                  {f.toUpperCase()} ↓
                </button>
              ))}
            </div>
            <Transfer />
          </section>
        </div>
      </div>
      <footer>
        {error && <strong role="alert">{t(error)}</strong>}
        <button
          className="primary"
          onClick={async () => {
            try {
              await store(true);
              notice("done");
              if (!o.ready) go("home");
            } catch (e) {
              E((e as Error).message);
            }
          }}
        >
          {t(o.ready ? "save" : "start")}
        </button>
      </footer>
      <p>
        Cineus Next 0.1 · TVmaze (CC BY-SA 4.0) · Shikimori · Kinopoisk API
        Unofficial
      </p>
      <small>
        This product uses the TMDB API but is not endorsed or certified by TMDB.
      </small>
    </>
  );
}
function Transfer() {
  const { act } = useApp();
  const [token, T] = useState(""),
    [mapping, M] = useState<Record<string, string>>({}),
    [preview, P] = useState<S["Preview"]>(),
    [replace, Z] = useState(false),
    [busy, B] = useState(false),
    [job, J] = useState(""),
    [progress, G] = useState(0),
    [message, H] = useState("");
  async function check(file?: File) {
    B(true);
    H("");
    P(undefined);
    try {
      let id = token;
      if (file) {
        const form = new FormData();
        form.append("file", file);
        id = await api("/api/v1/upload", undefined, form);
        T(id);
        M({});
      }
      P(
        await api("/api/v1/preview", undefined, {
          token: id,
          mapping: file ? {} : mapping,
          replace,
        }),
      );
    } catch (e) {
      H((e as Error).message);
    } finally {
      B(false);
    }
  }
  async function apply() {
    B(true);
    G(0);
    try {
      const i = await api("/api/v1/import", undefined, {
        token,
        mapping,
        replace,
      });
      J(i);
      const r = await fetch("/api/v1/progress?i=" + i, { headers });
      const stream = r.body!.pipeThrough(new TextDecoderStream()).getReader();
      let text = "";
      while (true) {
        const { done, value } = await stream.read();
        if (done) break;
        text += value;
        const chunks = text.split("\n\n");
        text = chunks.pop()!;
        for (const line of chunks) {
          const state = JSON.parse(line.slice(6));
          G(state.progress);
          H(state.state);
          if (state.state === "done") {
            P(undefined);
            await act({ action: "save" });
          }
        }
      }
    } catch (e) {
      H((e as Error).message);
    } finally {
      B(false);
      J("");
    }
  }
  return (
    <>
      <h3>{t("import")}</h3>
      <label>
        CSV · XLSX · JSON · ZIP
        <input
          type="file"
          accept=".zip,.json,.xlsx,.csv"
          onChange={(e) => check(e.target.files?.[0])}
        />
      </label>
      {token && (
        <>
          <label>
            <input
              type="checkbox"
              checked={replace}
              onChange={() => {
                Z(!replace);
                P(undefined);
              }}
            />
            {t("replace")}
          </label>
          <button disabled={busy} onClick={() => check()}>
            {t("preview")}
          </button>
        </>
      )}
      {preview && (
        <>
          {!!preview.columns.length && (
            <details>
              <summary>{t("mapping")}</summary>
              {[...meta, "status", "score", "notes"].map((k) => (
                <label key={k}>
                  {t(k)}
                  <select
                    value={mapping[k] || ""}
                    onChange={(e) => M({ ...mapping, [k]: e.target.value })}
                  >
                    <option value="">—</option>
                    {preview.columns.map((v) => (
                      <option key={v}>{v}</option>
                    ))}
                  </select>
                </label>
              ))}
            </details>
          )}
          <h3>
            {t("preview")} · {preview.count}
          </h3>
          {preview.examples.map((s, i) => (
            <p key={i}>{s}</p>
          ))}
          <details>
            <summary>
              {t("warnings")} ({preview.warnings.length}) · {t("conflicts")} (
              {preview.conflicts.length})
            </summary>
            <p>{t("conflictHint")}</p>
            <pre>{[...preview.warnings, ...preview.conflicts].join("\n")}</pre>
          </details>
          <button
            disabled={
              busy ||
              !preview.count ||
              preview.warnings.some((w) => w.endsWith(" · invalid"))
            }
            onClick={apply}
          >
            {t("apply")}
          </button>
        </>
      )}
      {busy && <progress value={job ? progress : undefined} max="100" />}
      {job && (
        <button
          onClick={() => api("/api/v1/cancel", { i: job }, new FormData())}
        >
          {t("cancel")}
        </button>
      )}
      <p role="status">{t(message)}</p>
    </>
  );
}
