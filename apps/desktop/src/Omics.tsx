import { useEffect, useState } from "react";
import { call, ServiceError } from "./service";
import type { Upload } from "./Review";
import { OmicsReport, type Report } from "./OmicsReport";

type Sheet = { sheets: string[]; rows: string[][]; warning?: string };
type Rules = {
  sheet: string; layout: string; header: number; id: number; first: number; group: number;
  feature: number; value: number; missing: string; groups?: string[]; signature?: string;
};
type Matrix = { features: string[]; samples: string[]; groups: string[];
  values: (number | null)[][]; sha256: string; signature: string };
type Catalog = { templates: { name: string; rules: Rules }[];
  runs: { run_id: string; revision: number; comparison: typeof defaults }[] };
const initial: Rules = { sheet: "", layout: "features", header: 1, group: 2, id: 1,
  first: 2, feature: 3, value: 4, missing: "NA,N/A,ND" };
const defaults = { kind: "metabolite", scale: "linear", control: "", case: "", qc: "", blank: "", fold: 2, fdr: .05 };
const roles = { control: "对照组", case: "实验组", qc: "混合 QC 组", blank: "空白组" };

function Table({ rows }: { rows: string[][] }) {
  return <div className="samples"><table><thead><tr><th>行 / 列</th>
    {Array.from({ length: Math.max(0, ...rows.map(r => r.length)) }, (_, j) => <th key={j}>{j+1}</th>)}
  </tr></thead><tbody>{rows.map((row, i) => <tr key={i}><th>{i+1}</th>
    {row.map((v, j) => <td key={j}>{v}</td>)}</tr>)}</tbody></table></div>;
}

export function Omics({ id, revision, disabled }: { id: string; revision: number; disabled: boolean }) {
  const [opened, open] = useState(false);
  const [busy, wait] = useState(false);
  const [filename, remember] = useState("");
  const [file, upload] = useState<Upload>();
  const [sheet, show] = useState<Sheet>();
  const [rules, map] = useState(initial);
  const [matrix, preview] = useState<Matrix>();
  const [version, stamp] = useState(0);
  const [comparison, choose] = useState(defaults);
  const [template, name] = useState("");
  const [catalog, list] = useState<Catalog>({ templates: [], runs: [] });
  const [refresh, tick] = useState(0);
  const [report, display] = useState<Report>();
  const [failure, fail] = useState("");
  const [message, note] = useState("");
  const [confirmed, confirm] = useState(false);
  const ready = matrix && version === revision;

  useEffect(() => {
    if (!opened) return;
    let current = true;
    const update = () => tick(v => v+1);
    window.addEventListener("endo:omics", update);
    call<Catalog>({ op: "omics.catalog", id, revision }).then(c => {
      if (current) list(c);
    }).catch(() => { if (current) fail("无法读取历史，重新展开组学分析后重试。"); });
    return () => { current = false; window.removeEventListener("endo:omics", update); };
  }, [opened, id, revision, refresh]);

  async function run(task: () => Promise<void>) {
    wait(true); fail(""); note("");
    try { await task(); }
    catch (e) {
      fail(e instanceof ServiceError && e.detail || "操作未完成。请核对文件、项目修订和历史记录后重试。");
    } finally { wait(false); }
  }
  function change(next: Rules) {
    map(next); preview(undefined); confirm(false); fail(""); note("");
  }
  async function inspect(source: Upload, rule: Rules) {
    change(rule); show(undefined);
    const view = await call<Sheet>({ op: "omics.inspect", id, revision, file: source, sheet: rule.sheet });
    map({ ...rule, sheet: rule.sheet || view.sheets[0] }); show(view);
  }
  async function read(source: File) {
    remember(source.name); upload(undefined); show(undefined); change(initial); display(undefined); name("");
    if (source.size > 1024 ** 2) { fail("文件超过 1 MiB，请拆分后再试。"); return; }
    const bytes = new Uint8Array(await source.arrayBuffer());
    let binary = "";
    for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i+8192));
    const payload = { format: source.name.split(".").pop()?.toLowerCase(), content: btoa(binary) };
    upload(payload); await inspect(payload, initial);
  }
  async function check() {
    preview(undefined); confirm(false);
    const data = await call<Matrix>({ op: "omics.preview", id, revision, file, rules });
    preview(data); stamp(revision); choose({ ...defaults, kind: comparison.kind, scale: comparison.scale });
  }
  async function save() {
    await call({ op: "omics.template", id, revision, file, rules, template });
    tick(v => v+1); name(""); note("模板已保存。下次选择文件后可在当前项目中复用。");
  }
  async function load(run_id: string) {
    display(undefined);
    display(await call<Report>({ op: "omics.get", id, revision, run_id }));
  }
  async function analyze() {
    const saved = await call<{run_id: string}>({ op: "omics.analyze", id, revision, file, rules, comparison });
    tick(v => v+1); confirm(false); await load(saved.run_id);
    document.getElementById("omics-history")?.scrollIntoView({ block: "center" });
  }
  async function output() {
    const saved = await call<{filename:string}>({ op: "omics.export", id, revision, run_id: report?.run_id });
    note("已导出至项目目录 exports/" + saved.filename);
  }
  const index = (key: "header" | "id" | "group" | "first" | "feature" | "value", label: string) =>
    <label>{label}<input type="number" min={key === "group" && rules.layout !== "long" ? 0 : 1}
      value={rules[key]} onChange={e => change({ ...rules, [key]: Number(e.target.value) })} /></label>;
  const features = rules.layout === "features";
  return <section className="plates qpcr omics">
    <details id="omics" onToggle={e => open(e.currentTarget.open)}>
      <summary>代谢组与基因表达分析</summary>
      <p>使用已归一化的连续丰度或表达量。仅适用于两个独立组，不适用于原始测序计数、配对或批次校正。</p>
      <fieldset className="design" disabled={busy || disabled}>
        <legend>1　选择数据表</legend>
        <input type="file" aria-label="选择组学文件" accept=".xlsx,.csv" onChange={e => {
          const source = e.target.files?.[0]; if (source) void run(() => read(source));
        }} />
        <small>纯值 XLSX 或 UTF-8 CSV，最多 1 MiB。预览前 15 行、60 列，行列号从 1 开始。</small>
        {file && <>
          <small>当前文件 · {filename}</small>
          <div className="parameters">
            <label>复用导入模板<select value="" onChange={e => {
              const t = catalog.templates.find(t => t.name === e.target.value);
              if (t) void run(() => inspect(file, { ...initial, ...t.rules }));
            }}><option value="">选择本项目模板</option>
              {catalog.templates.map(t => <option key={t.name}>{t.name}</option>)}</select></label>
            {sheet && <label>工作表<select value={rules.sheet} onChange={e => {
              const next = { ...initial, sheet: e.target.value };
              void run(() => inspect(file, next));
            }}>{sheet.sheets.map(s => <option key={s}>{s}</option>)}</select></label>}
          </div>
          {sheet?.warning && <p role="alert">{sheet.warning}</p>}
          {sheet && !!sheet.rows.length && <Table rows={sheet.rows} />}
        </>}
      </fieldset>
      {sheet && !!sheet.rows.length && <fieldset className="design" disabled={busy || disabled}>
        <legend>2　告诉软件怎样读表</legend>
        {rules.signature && <div className="tools">已套用模板，预览时核对结构。
          <button onClick={() => change({ ...rules, signature: undefined })}>解除模板并重新映射</button></div>}
        <label>每行代表什么？
          <select value={rules.layout} disabled={!!rules.signature} onChange={e => change({ ...initial, sheet: rules.sheet,
            layout: e.target.value, first: e.target.value === "features" ? 2 : 3 })}>
            <option value="features">一个特征，样本横向排列</option>
            <option value="samples">一个样本，特征横向排列</option>
            <option value="long">一次测量，样本、组别、特征、数值各占一列</option>
          </select>
        </label>
        <small>{features ? "表头写样本编号，另一行写组别。" : "表头写列名，下面是数据。"}
          {rules.layout !== "long" && "没有分组时填 0，按样本顺序输入组名。首个数值列以右全部作为测量值。"}</small>
        <fieldset className="parameters" disabled={!!rules.signature}>
          {index("header", "表头行号")}{index("id", features ? "特征编号列" : "样本编号列")}
          {index("group", features ? "组别行号" : "组别列号")}
          {rules.layout === "long" ? <>{index("feature", "特征列号")}{index("value", "数值列号")}</> : index("first", "首个数值列")}
          <label>缺失标记<input value={rules.missing} onChange={e => change({ ...rules, missing: e.target.value })} /></label>
        </fieldset>
        {rules.group === 0 && rules.layout !== "long" && <label>按顺序填写组名，用逗号分隔（不保存到模板）
          <input value={rules.groups?.join(",") || ""} placeholder="A,A,B,B,QC,QC"
            onChange={e => change({ ...rules, groups: e.target.value.split(/[,，]/) })} /></label>}
        <button className="primary" onClick={() => run(check)}>预览组学矩阵</button>
        {matrix && !ready && <p role="alert">项目已更新，请重新预览。</p>}
      </fieldset>}
      {matrix && ready && <fieldset className="design" disabled={busy || disabled}>
        <legend>3　核对样本并选择比较</legend>
        <b>{matrix.features.length} 个特征 · {matrix.samples.length} 个样本</b>
        <div className="samples"><table><thead><tr><th>样本</th><th>组别</th>
          {matrix.features.slice(0,5).map(f => <th key={f}>{f}</th>)}</tr></thead>
          <tbody>{matrix.samples.map((s,i) => <tr key={s}><td>{s}</td><td>{matrix.groups[i]}</td>
            {matrix.values.slice(0,5).map((r,j) => <td key={j}>{r[i] ?? "缺失"}</td>)}</tr>)}</tbody></table></div>
        <small>显示全部样本和前五个特征。确认排列正确后，可保存读取规则供下次复用。</small>
        <div className="parameters"><label>模板名称<input value={template} maxLength={80} onChange={e => name(e.target.value)} /></label>
          <button disabled={!template.trim()} onClick={() => run(save)}>保存导入模板</button></div>
        <div className="parameters" onChange={() => confirm(false)}>
          <label>数据类型<select value={comparison.kind} onChange={e => choose({...comparison,kind:e.target.value})}>
            <option value="metabolite">代谢组</option><option value="expression">基因表达</option></select></label>
          <label>输入尺度<select value={comparison.scale} onChange={e => choose({...comparison,scale:e.target.value})}>
            <option value="linear">线性丰度</option><option value="log2">已经转换为 log₂</option></select></label>
          {(Object.keys(roles) as (keyof typeof roles)[]).map(k => <label key={k}>{roles[k]}
            <select aria-label={roles[k]} value={comparison[k]} onChange={e => choose({...comparison,[k]:e.target.value})}>
              <option value="">{k === "case" || k === "control" ? "请选择" : "无"}</option>
              {[...new Set(matrix.groups)].map(g => <option key={g}>{g}</option>)}</select></label>)}
          <label>FDR 上限<input type="number" step=".01" min="0" max="1" value={comparison.fdr}
            onChange={e => choose({...comparison,fdr:Number(e.target.value)})} /></label>
          <label>双向倍数阈值<input type="number" min="1" step=".1" value={comparison.fold}
            onChange={e => choose({...comparison,fold:Number(e.target.value)})} /></label>
        </div>
        <label className="check"><input type="checkbox" checked={confirmed} onChange={e => confirm(e.target.checked)} />
          已核对分组和尺度，确认样本独立并将文件副本与结果保存到本项目</label>
        <button className="primary" disabled={!confirmed || !comparison.control || !comparison.case}
          onClick={() => run(analyze)}>运行并保存组学分析</button>
      </fieldset>}
      <h3 id="omics-history">组学分析历史</h3>
      <div className="tools">
        <select aria-label="组学分析版本" value={report?.run_id || ""} disabled={busy || disabled}
          onChange={e => { const key = e.target.value; if (key) void run(() => load(key)); }}>
          <option value="">选择已保存的结果</option>
          {catalog.runs.map(r => <option key={r.run_id} value={r.run_id}>
            {r.comparison.case} / {r.comparison.control} · 修订 {r.revision} · {r.run_id.slice(0,8)}</option>)}
        </select>
        {report && <button disabled={busy || disabled} onClick={() => run(output)}>导出组学图表与脚本</button>}
      </div>
      {busy && <small aria-live="polite">正在处理，请稍候…</small>}
      {failure && <p role="alert">{failure}</p>}
      {message && <p aria-live="polite">{message}</p>}
      {report && <OmicsReport key={report.run_id} report={report} />}
    </details>
  </section>;
}
