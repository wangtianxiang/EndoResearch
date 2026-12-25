import { useEffect, useState } from "react";
import { call, ServiceError } from "./service";
import type { Report } from "./Review";

type Spec = { kind: string; error: string; title: string; ylabel: string; color: string;
  order: string[]; width: number; height: number; font: number };
type Version = { figure_id: string; version: number; spec: Spec };
type Preview = { png: string; anchors: { sample: string; x: number; y: number }[] };

function versionKey(v?: Version) {
  return v ? v.figure_id + "/" + v.version : "";
}

// Keep drafts private to this window. Only explicit saves create project versions.
function recall(key: string, fallback: Spec): Spec {
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw) return fallback;
    const value = JSON.parse(raw);
    if (Object.keys(fallback).every(k => Object.hasOwn(value, k) &&
      typeof value[k] === typeof fallback[k as keyof Spec]) && Array.isArray(value.order) &&
      JSON.stringify([...value.order].sort()) === JSON.stringify([...fallback.order].sort())) return value;
  } catch { /* Missing or invalid browser cache. */ }
  return fallback;
}

export function FigureEditor({ id, revision, report }: { id: string; revision: number; report: Report }) {
  const initial = { kind: "scatter", error: "sem", title: report.options.target.slice(0, 80),
    ylabel: "Relative expression", color: "#087f75", order: report.summary.map(g => g.group),
    width: 840, height: 520, font: 12 };
  const base = "endo.figure." + id + "." + report.run_id;
  const draftKey = (v?: Version) => base + ".draft." + versionKey(v);
  const [spec, edit] = useState<Spec>(() => recall(draftKey(), initial));
  const [discard, confirm] = useState(false);
  const [ready, enable] = useState(false);
  const [tick, refresh] = useState(0);
  const [items, list] = useState<Version[]>([]);
  const [selected, select] = useState<Version>();
  const [image, preview] = useState<Preview>();
  const [sample, focus] = useState("");
  const [message, note] = useState("");
  const [busy, lock] = useState(false);
  const point = report.points.find(p => p.sample === sample);
  const run_id = report.run_id;
  const query = { id, revision, run_id };
  const latest = selected && items.find(v => v.figure_id === selected.figure_id);
  const stale = !!latest && !!selected && latest.version > selected.version;
  const dirty = JSON.stringify(spec) !== JSON.stringify(selected?.spec ?? initial);
  function choose(v?: Version) {
    confirm(false);
    select(v);
    edit(recall(draftKey(v), v?.spec ?? initial));
    preview(undefined);
    focus("");
    note("");
    try { sessionStorage.setItem(base, versionKey(v)); }
    catch { note("浏览器缓存不可用，请及时保存图形。"); }
  }
  useEffect(() => {
    const reload = () => refresh(n => n + 1);
    window.addEventListener("endo:figures", reload);
    return () => window.removeEventListener("endo:figures", reload);
  }, []);
  useEffect(() => {
    let active = true;
    call<{ figures: Version[] }>({ op: "figure.list", id, revision, run_id })
      .then(r => {
        if (!active) return;
        list(r.figures);
        if (!ready) {
          let key = "";
          try { key = sessionStorage.getItem(base) ?? ""; } catch { /* No saved selection. */ }
          choose(r.figures.find(v => versionKey(v) === key));
          enable(true);
        }
      })
      .catch(() => { if (active) note("无法列出图形，请重新打开分析。"); });
    return () => { active = false; };
  }, [id, revision, run_id, tick]);

  function change(patch: Partial<Spec>) {
    confirm(false);
    const next = { ...spec, ...patch };
    edit(next);
    preview(undefined);
    focus("");
    note("");
    try { sessionStorage.setItem(draftKey(selected), JSON.stringify(next)); }
    catch { note("草稿缓存失败，切换前请保存图形。"); }
  }
  async function act(op: string) {
    confirm(false);
    lock(true);
    note("");
    try {
      if (op === "figure.preview") {
        preview(await call<Preview>({ ...query, op, spec }));
      } else {
        const key = op !== "figure.create" && selected && { figure_id: selected.figure_id, version: selected.version };
        if (op === "figure.export") {
          const result = await call<{ files: string[] }>({ ...query, ...key, op });
          note("已导出至 exports/" + result.files[0].split("/")[0] + " · SVG / PNG / PDF / CSV");
        } else {
          const v = await call<Version>({ ...query, ...key, op, spec });
          const saved = { ...v, spec };
          list(old => [saved, ...old.filter(v => versionKey(v) !== versionKey(saved))]);
          refresh(n => n + 1);
          select(saved);
          note("已保存图形版本 " + v.version);
          try {
            sessionStorage.removeItem(draftKey(selected));
            sessionStorage.setItem(base, versionKey(saved));
          } catch { note("图形已保存，未能更新本窗口缓存。"); }
        }
      }
    } catch (e) {
      if (e instanceof ServiceError && e.message === "STALE_FIGURE") refresh(n => n + 1);
      note("请检查图形版本、参数、配对 ID 或导出权限。旧版需先选择最新版本。");
    }
    finally { lock(false); }
  }
  return <details><summary>科研图与导出</summary>
    {!ready && message && <button onClick={() => refresh(n => n + 1)}>重试加载图形</button>}
    <fieldset className="design" disabled={busy || !ready}>
      <legend>图形设置</legend>
      {dirty && <div className="tools">本窗口有未保存的图形草稿。
        {discard ? <>
          <button onClick={() => {
            try { sessionStorage.removeItem(draftKey(selected)); choose(selected); }
            catch { note("未能清除本窗口草稿。"); }
          }}>确认放弃图形草稿</button>
          <button onClick={() => confirm(false)}>继续编辑</button>
        </> : <button onClick={() => confirm(true)}>放弃图形草稿</button>}
      </div>}
      {stale && <div role="alert">已有新版 v{latest.version}，当前版本不可覆盖。
        <button onClick={() => choose(latest)}>查看最新图形</button>
        <button onClick={() => void act("figure.create")}>另存为独立图形</button>
      </div>}
      <label>图形版本<select value={versionKey(selected)}
        onChange={e => choose(items.find(v => versionKey(v) === e.target.value))}>
        <option value="">新图形</option>
        {items.map(v => <option key={versionKey(v)} value={versionKey(v)}>{v.spec.title} · {v.figure_id.slice(0, 8)} · v{v.version}</option>)}
      </select></label>
      <div className="parameters">
        <label>图形样式<select value={spec.kind} onChange={e => change({ kind: e.target.value })}>
          <option value="scatter">散点与均值</option><option value="bar">柱叠散点</option>
          <option value="paired">配对连线</option></select></label>
        <label>误差线<select value={spec.error} onChange={e => change({ error: e.target.value })}>
          <option value="sd">SD</option><option value="sem">SEM</option></select></label>
        <label>点颜色<input type="color" value={spec.color} onChange={e => change({ color: e.target.value })} /></label>
        <label>图标题<input maxLength={80} value={spec.title} onChange={e => change({ title: e.target.value })} /></label>
        <label>纵轴标题<input maxLength={80} value={spec.ylabel} onChange={e => change({ ylabel: e.target.value })} /></label>
        {(["font", "width", "height"] as const).map(k => <label key={k}>
          {{ font: "字号 (8–20)", width: "宽度 (480–2400)", height: "高度 (360–1800)" }[k]}
          <input type="number" value={spec[k] || ""} onChange={e => change({ [k]: Number(e.target.value) })} /></label>)}
      </div>
      <div className="tools">组序
        {spec.order.map((g, i) => <button key={g} disabled={!i} onClick={() => {
          const order = [...spec.order];
          [order[i-1], order[i]] = [order[i], order[i-1]];
          change({ order });
        }}>← {g}</button>)}
      </div>
      <div className="tools">
        <button onClick={() => void act("figure.preview")}>生成预览</button>
        <button disabled={stale} onClick={() => void act(selected ? "figure.update" : "figure.create")}>保存图形版本</button>
        <button disabled={!selected || dirty}
          onClick={() => void act("figure.export")}>导出图形与源数据</button>
      </div>
      <small aria-live="polite">{busy ? "正在处理图形…" : message}</small>
      {image && <div className="plot">
        <img alt="相对表达量图" src={"data:image/png;base64," + image.png} />
        {image.anchors.map(a => <button aria-label={"定位样本 " + a.sample} key={a.sample}
          style={{ left: a.x * 100 + "%", top: a.y * 100 + "%" }} title={a.sample} onClick={() => focus(a.sample)} />)}
      </div>}
      {point && <p>{point.sample} · {point.group} · {point.expression} ·
        {report.rows.filter(r => point.sources.includes(r.line + ":" + r.column))
          .map(r => r.gene + " 板 " + r.plate + " " + r.well + " 来源 " + r.line + ":" + r.column).join(" / ")}</p>}
    </fieldset>
  </details>;
}
