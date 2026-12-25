import type { Layout, PlateAction } from "./PlateEditor";
import type { Design, Roster } from "./DesignEditor";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { useEffect, useRef, useState } from "react";

type Fields = { name: string; draft: string; design?: Design };
type Entry = { id: string; title: string };
type Project = Entry & Fields & { revision: number; experiment_id: string; design: Design; roster: Roster; layout: Layout | null; can_undo: boolean };
type Request =
  | ((PlateAction | { op: "undo" }) & { id: string; revision: number })
  | { op: "list" }
  | { op: "open"; id: string }
  | ({ op: "create"; title: string } & Fields)
  | ({ op: "save"; id: string; revision: number } & Fields);

async function call<T>(payload: Request): Promise<T> {
  const request = payload.op === "plate.swap" ? { ...payload, request_id: crypto.randomUUID() } : payload;
  const result = JSON.parse(await invoke<string>("project", { request: JSON.stringify(request) }));
  if (result.error) throw new Error(result.error);
  return result;
}

const lastKey = "endo.last";
const pendingKey = (id: string) => "endo.pending." + id;
const empty: Fields = { name: "", draft: "" };

function changed(project: Project, fields: Fields) {
  return project.name !== fields.name || project.draft !== fields.draft ||
    JSON.stringify(project.design) !== JSON.stringify(fields.design);
}

export function useProjects() {
  const desktop = isTauri();
  const [entries, setEntries] = useState<Entry[]>([]);
  const [project, setProject] = useState<Project>();
  const [fields, setFields] = useState(empty);
  const [busy, setBusy] = useState(desktop);
  const [failure, setFailure] = useState("");
  const [retry, setRetry] = useState(0);
  const [saving, setSaving] = useState(false);
  const latest = useRef(empty);
  const dirty = !!project && changed(project, fields);

  function edit(next: Fields) {
    latest.current = next;
    setFields(next);
    if (project) {
      try {
        localStorage.setItem(pendingKey(project.id), JSON.stringify({ ...next, revision: project.revision }));
      } catch {
        setFailure("草稿缓存失败，请重试保存后再关闭。");
      }
    }
  }

  async function select(request: Exclude<Request, { op: "list" }>) {
    setBusy(true);
    setFailure("");
    try {
      const item = await call<Project>(request);
      const pending = localStorage.getItem(pendingKey(item.id));
      const restored = pending && JSON.parse(pending);
      const { name, draft } = restored || item;
      const design = restored?.design ?? item.design;
      const next = { name, draft, design: { ...design, mix: design.mix ?? item.design.mix } };
      if (typeof next.name !== "string" || typeof next.draft !== "string") throw new Error();
      localStorage.setItem(lastKey, item.id);
      if (request.op === "create" && project && dirty) {
        localStorage.removeItem(pendingKey(project.id));
      }
      setProject(item);
      setEntries(old => [{ id: item.id, title: item.title }, ...old.filter(e => e.id !== item.id)]);
      latest.current = next;
      setFields(next);
      if (restored && restored.revision !== item.revision &&
          changed(item, next)) {
        setFailure("恢复的草稿与磁盘版本冲突，请另存为新项目。");
      }
    } catch {
      setFailure("项目操作失败，请检查文件或权限后重试。");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (!desktop) return;
    async function start() {
      try {
        const { projects } = await call<{ projects: Entry[] }>({ op: "list" });
        setEntries(projects);
        const last = localStorage.getItem(lastKey);
        if (last) await select({ op: "open", id: last });
        await invoke("frontend_ready");
      } catch {
        setFailure("无法连接本地项目服务，请重新启动。");
      } finally {
        setBusy(false);
      }
    }
    void start();
  }, [desktop]);

  useEffect(() => {
    if (!project || saving || busy || failure) return;
    if (!dirty) {
      localStorage.removeItem(pendingKey(project.id));
      return;
    }
    const timer = window.setTimeout(async () => {
      setSaving(true);
      try {
        const item = await call<Project>({ ...fields, op: "save", id: project.id, revision: project.revision });
        setProject(item);
        if (latest.current !== fields) {
          localStorage.setItem(pendingKey(item.id), JSON.stringify({ ...latest.current, revision: item.revision }));
        }
      } catch (error) {
        setFailure(error instanceof Error && error.message === "STALE_REVISION"
          ? "其他窗口已更新项目，请另存为新项目以保留修改。"
          : "自动保存失败，草稿仍在窗口中。");
      } finally {
        setSaving(false);
      }
    }, 400);
    return () => window.clearTimeout(timer);
  }, [project, fields, saving, busy, failure, dirty, retry]);

  return { desktop, entries, project, fields, edit, select, busy, failure, dirty, saving,
    resume: () => { setFailure(""); setRetry(n => n + 1); } };
}
