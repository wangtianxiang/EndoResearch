import { useEffect, useState } from "react";
import { call } from "./service";
import type { Report } from "./Review";

type Spec = { kind: string; error: string; title: string; ylabel: string; color: string;
  order: string[]; width: number; height: number; font: number };
type Version = { figure_id: string; version: number; spec: Spec };
type Preview = { png: string; anchors: { sample: string; x: number; y: number }[] };

export function FigureEditor({ id, revision, report }: { id: string; revision: number; report: Report }) {
  const initial = { kind: "scatter", error: "sem", title: report.options.target.slice(0, 80),
    ylabel: "Relative expression", color: "#087f75", order: report.summary.map(g => g.group),
    width: 840, height: 520, font: 12 };
  const [spec, edit] = useState<Spec>(initial);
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
  useEffect(() => {
    const reload = () => { refresh(n => n + 1); note("图形列表已更新，请选择新版。"); };
    window.addEventListener("endo:figures", reload);
    return () => window.removeEventListener("endo:figures", reload);
  }, []);
  useEffect(() => {
    let active = true;
    call<{ figures: Version[] }>({ op: "figure.list", id, revision, run_id })
      .then(r => { if (active) list(r.figures); })
      .catch(() => { if (active) note("无法列出图形，请重新打开分析。"); });
    return () => { active = false; };
  }, [id, revision, run_id, tick]);

  function change(patch: Partial<Spec>) {
    edit({ ...spec, ...patch });
    preview(undefined);
    focus("");
    note("");
  }
  async function act(op: string) {
    lock(true);
    note("");
    try {
      if (op === "figure.preview") {
        preview(await call<Preview>({ ...query, op, spec }));
      } else {
        const key = selected && { figure_id: selected.figure_id, version: selected.version };
        if (op === "figure.export") {
          const result = await call<{ files: string[] }>({ ...query, ...key, op });
          note("已导出至 exports/" + result.files[0].split("/")[0] + " · SVG / PNG / PDF / CSV");
        } else {
          const v = await call<Version>({ ...query, ...key, op, spec });
          const saved = { ...v, spec };
          list([saved, ...items]);
          select(saved);
          note("已保存图形版本 " + v.version);
        }
      }
    } catch { note("请检查图形版本、参数、配对 ID 或导出权限。旧版需先选择最新版本。"); }
    finally { lock(false); }
  }
  return <details><summary>科研图与导出</summary>
    <fieldset className="design" disabled={busy}>
      <legend>图形设置</legend>
      <label>图形版本<select value={selected ? String(items.findIndex(v => v.figure_id === selected.figure_id && v.version === selected.version)) : ""}
        onChange={e => {
          const saved = e.target.value ? items[Number(e.target.value)] : undefined;
          select(saved);
          change(saved?.spec ?? initial);
        }}><option value="">新图形</option>
        {items.map((v, i) => <option key={i} value={i}>{v.spec.title} · {v.figure_id.slice(0, 8)} · v{v.version}</option>)}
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
        <button onClick={() => void act(selected ? "figure.update" : "figure.create")}>保存图形版本</button>
        <button disabled={!selected || JSON.stringify(spec) !== JSON.stringify(selected.spec)}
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
