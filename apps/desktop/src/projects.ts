import { call, ServiceError } from "./service";
import type { Layout, PlateAction } from "./PlateEditor";
import type { Design, Roster } from "./DesignEditor";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { useEffect, useRef, useState } from "react";

type Fields = { name: string; draft: string; design?: Design };
type Entry = { id: string; title: string };
type Project = Entry & Fields & { revision: number; experiment_id: string; design: Design; roster: Roster; layout: Layout | null; can_undo: boolean };
type Request =
  | ((PlateAction | { op: "undo" }) & { id: string; revision: number })
  | { op: "plate.apply"; id: string; revision: number; proposal: Record<string, unknown>; digest: string }
  | { op: "list" }
  | { op: "open"; id: string }
  | ({ op: "create"; title: string } & Fields)
  | ({ op: "save"; id: string; revision: number } & Fields);

type Changes = { revision: number; cursor: number; events: { op: string }[] };
const conflictMessage = "其他窗口已更新项目。当前草稿保留在本机，自动保存已暂停。";

const recentKey = "endo.recent";
function recentIds(): string[] {
  try {
    const ids: unknown = JSON.parse(localStorage.getItem(recentKey) ?? "[]");
    return Array.isArray(ids) ? [...new Set(ids.filter(i => typeof i === "string"))].slice(0, 5) : [];
  } catch { return []; }
}

const lastKey = "endo.last";
const pendingKey = (id: string) => "endo.pending." + id;
const empty: Fields = { name: "", draft: "" };

function changed(project: Project, fields: Fields) {
  return project.name !== fields.name || project.draft !== fields.draft ||
    JSON.stringify(project.design) !== JSON.stringify(fields.design);
}

function designChanges(before: Design, after: Design) {
  const labels: Record<keyof Design, string> = {
    plan: "排板限制", source: "来源", period: "干预期", batch: "批次", n: "每组样本数", repeats: "技术重复",
    plate: "板型", volume: "终体积", addition: "加样体积", groups: "分组", mix: "配液设置", qpcr: "检测设置",
  };
  return (Object.keys(labels) as (keyof Design)[]).flatMap(key => {
    const a = before[key], b = after[key];
    if (JSON.stringify(a) === JSON.stringify(b)) return [];
    return typeof a === "string" && typeof b === "string"
      ? [labels[key] + " " + (a || "空") + " → " + (b || "空")] : [labels[key] + "已修改"];
  }).join("，");
}

export function useProjects() {
  const desktop = isTauri();
  const [recent, setRecent] = useState(recentIds);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [project, setProject] = useState<Project>();
  const [fields, setFields] = useState(empty);
  const [busy, setBusy] = useState(desktop);
  const [failure, setFailure] = useState("");
  const [retry, setRetry] = useState(0);
  const [saving, setSaving] = useState(false);
  const [conflict, setConflict] = useState<number>();
  const [difference, describe] = useState("");
  const [syncNote, setSyncNote] = useState("");
  const generation = useRef(0);
  const cursor = useRef({ id: "", after: 0 });
  const latest = useRef(empty);
  const cached = useRef<string | null>(null);
  function cache(id: string, values: Fields, revision: number) {
    const raw = JSON.stringify({ ...values, revision });
    localStorage.setItem(pendingKey(id), raw);
    cached.current = raw;
  }
  function clearCache(id: string) {
    if (cached.current && localStorage.getItem(pendingKey(id)) === cached.current) {
      localStorage.removeItem(pendingKey(id));
    }
    cached.current = null;
  }
  const dirty = !!project && changed(project, fields);

  function edit(next: Fields) {
    generation.current++;
    latest.current = next;
    setSyncNote("");
    setFields(next);
    if (project) {
      try {
        cache(project.id, next, conflict ? 0 : project.revision);
      } catch {
        setFailure("草稿缓存失败，请重试保存后再关闭。");
      }
    }
  }

  async function select(request: Exclude<Request, { op: "list" }>, discard = false) {
    generation.current++;
    setBusy(true);
    setFailure("");
    try {
      const item = await call<Project>(request);
      const pending = request.op === "open" && !discard ? localStorage.getItem(pendingKey(item.id)) : null;
      const restored = pending && JSON.parse(pending);
      const { name, draft } = restored || item;
      const design = restored?.design ?? item.design;
      const next = { name, draft, design: { ...design, mix: design.mix ?? item.design.mix, qpcr: design.qpcr ?? item.design.qpcr } };
      if (typeof next.name !== "string" || typeof next.draft !== "string") throw new Error();
      const nextRecent = [item.id, ...recentIds().filter(id => id !== item.id)].slice(0, 5);
      setRecent(nextRecent);
      try {
        localStorage.setItem(lastKey, item.id);
        localStorage.setItem(recentKey, JSON.stringify(nextRecent));
      } catch { /* History is optional. A storage quota must not turn a successful write into a retry. */ }
      if (project && (discard || request.op === "create")) {
        clearCache(project.id);
      }
      cached.current = pending;
      setConflict(undefined);
      setSyncNote("");
      describe("");
      setProject(item);
      setEntries(old => [{ id: item.id, title: item.title }, ...old.filter(e => e.id !== item.id)]);
      latest.current = next;
      setFields(next);
      if (restored && restored.revision !== item.revision &&
          changed(item, next)) {
        setConflict(item.revision);
        setFailure(conflictMessage);
      }
      return true;
    } catch (error) {
      setFailure(error instanceof ServiceError && error.detail || "项目操作失败，请检查文件或权限后重试。");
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

  // A late IPC result must never replace a newer edit, save or project switch.
  useEffect(() => {
    if (!project || busy || saving || conflict) return;
    const { id, revision, design } = project;
    if (cursor.current.id !== id) cursor.current = { id, after: 0 };
    let stopped = false;
    let polling = false;
    async function check() {
      if (polling || document.hidden) return;
      polling = true;
      const ticket = generation.current;
      const stale = () => stopped || ticket !== generation.current;
      try {
        const changes = await call<Changes>({ op: "project.changes", id, after: cursor.current.after });
        if (stale()) return;
        cursor.current.after = changes.cursor;
        if (changes.events.some(e => e.op.startsWith("document."))) window.dispatchEvent(new Event("endo:documents"));
        if (changes.events.some(e => e.op.startsWith("omics."))) window.dispatchEvent(new Event("endo:omics"));
        if (changes.events.some(e => e.op === "figure.update" || e.op === "figure.create")) {
          window.dispatchEvent(new Event("endo:figures"));
        }
        if (changes.revision === revision) {
          setSyncNote(old => old.startsWith("同步失败") ? "" : old);
          return;
        }
        if (dirty) {
          setConflict(changes.revision);
          setFailure(conflictMessage);
          return;
        }
        const updated = await call<Project>({ op: "open", id });
        if (stale()) return;
        const next = { name: updated.name, draft: updated.draft, design: updated.design };
        latest.current = next;
        describe(designChanges(design, updated.design));
        setProject(updated);
        setFields(next);
        setFailure("");
        setSyncNote("已同步外部修改 · 修订 " + updated.revision);
      } catch {
        if (!stale()) setSyncNote("同步失败，将自动重试。");
      } finally {
        polling = false;
      }
    }
    const timer = window.setInterval(check, 2000);
    window.addEventListener("focus", check);
    document.addEventListener("visibilitychange", check);
    return () => {
      stopped = true;
      window.clearInterval(timer);
      window.removeEventListener("focus", check);
      document.removeEventListener("visibilitychange", check);
    };
  }, [project, busy, saving, dirty, conflict]);

  useEffect(() => {
    if (!project || saving || busy || failure || conflict) return;
    if (!dirty) {
      clearCache(project.id);
      return;
    }
    const timer = window.setTimeout(async () => {
      generation.current++;
      setSaving(true);
      try {
        const item = await call<Project>({ ...fields, op: "save", id: project.id, revision: project.revision });
        describe(designChanges(project.design, item.design));
        setProject(item);
        if (latest.current !== fields) {
          cache(item.id, latest.current, item.revision);
        }
      } catch (error) {
        if (error instanceof ServiceError && error.message === "STALE_REVISION") {
          setConflict(error.revision ?? project.revision);
          setFailure(conflictMessage);
        } else {
          setFailure("自动保存失败，草稿仍在窗口中。");
        }
      } finally {
        setSaving(false);
      }
    }, 400);
    return () => window.clearTimeout(timer);
  }, [project, fields, saving, busy, failure, dirty, retry, conflict]);

  return { desktop, entries, recent, project, fields, edit, select, busy, failure, dirty, saving,
    difference, syncNote, conflict,
    discard: () => project && select({ op: "open", id: project.id }, true),
    resume: () => { setFailure(""); setRetry(n => n + 1); } };
}
