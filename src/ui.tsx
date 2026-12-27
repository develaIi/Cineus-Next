import {
  useEffect,
  useState,
  useRef,
  createContext,
  useContext,
  type ReactNode,
} from "react";
import { Film, X } from "lucide-react";
import { api, headers, type Options, type S, type Entry } from "./client";
import { t } from "./words";
export const Context = createContext<{
  o: Options;
  set: (o: Options) => Promise<void>;
  go: (page: string) => void;
  open: (id: string) => void;
  save: (x: Entry) => Promise<void>;
  act: (e: Partial<S["Edit"]>) => Promise<void>;
  notice: (s: string) => void;
  rev: number;
  add: (q?: string) => void;
  back: () => void;
}>(null!);
export const useApp = () => useContext(Context);
export function useLoad<T>(fn: () => Promise<T>, key: string) {
  const [state, set] = useState<{ data?: T; error?: string }>({});
  const { rev } = useApp();
  useEffect(() => {
    let on = true;
    set({});
    fn()
      .then((data) => {
        if (on) set({ data });
      })
      .catch((e) => {
        if (on) set({ error: e.message });
      });
    return () => {
      on = false;
    };
  }, [key, rev]);
  return state;
}
export function Feedback({ error }: { error?: string }) {
  return <p role="status">{t(error || "loading")}</p>;
}
export function Poster({
  hash,
  name,
  large = false,
}: {
  hash?: string | null;
  name: string;
  large?: boolean;
}) {
  const [img, set] = useState("");
  useEffect(() => {
    let on = true,
      url = "";
    set("");
    if (hash)
      fetch("/api/v1/image?h=" + hash + "&small=" + !large, { headers })
        .then((r) => (r.ok ? r.blob() : Promise.reject()))
        .then((b) => {
          if (on) set((url = URL.createObjectURL(b)));
        })
        .catch(() => {});
    return () => {
      on = false;
      URL.revokeObjectURL(url);
    };
  }, [hash, large]);
  return (
    <span className={"poster tone" + ((name.codePointAt(0) || 0) % 5)}>
      {img ? (
        <img alt="" src={img} />
      ) : (
        <>
          <Film aria-hidden />
          <strong>{name}</strong>
        </>
      )}
    </span>
  );
}
export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current!;
    d.showModal();
    return () => d.close();
  }, []);
  return (
    <dialog aria-label={title} ref={ref} onCancel={close}>
      <header>
        <h2>{title}</h2>
        <button aria-label={t("close")} onClick={close}>
          <X />
        </button>
      </header>
      {children}
    </dialog>
  );
}
export function Select<T extends string>({
  name,
  values,
  value,
  set,
  all = false,
}: {
  name: string;
  values: readonly T[];
  value: string;
  set: (x: T) => void;
  all?: boolean;
}) {
  return (
    <label>
      {t(name)}
      <select value={value} onChange={(e) => set(e.target.value as T)}>
        {all && <option value="">{t("all")}</option>}
        {values.map((v) => (
          <option key={v} value={v}>
            {t(v)}
          </option>
        ))}
      </select>
    </label>
  );
}
export function Rating({
  value,
  set,
}: {
  value?: number | null;
  set: (x: number | null) => void;
}) {
  return (
    <Select
      name="score"
      value={String(value || "")}
      values={Array.from({ length: 19 }, (_, i) => String(10 - i / 2))}
      set={(v) => set(+v || null)}
      all
    />
  );
}
export async function upload(file: File) {
  const f = new FormData();
  f.append("file", file);
  return api("/api/v1/poster", undefined, f);
}
