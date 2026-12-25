import { FigureEditor } from "./FigureEditor";
import { useEffect, useState } from "react";
import { call, ServiceError } from "./service";

export type Upload = { format?: string; content: string };
type Project = { id: string; revision: number };
type QC = { sha256: string; checks: { sample: string; plate: string; gene: string; role: string;
  flags: string[]; sources: string[]; spread: string | null }[] };
type Run = { run_id: string; source_revision: number; target: string };
export type Report = {
  rows: { line: number; column: string; plate: string; well: string; gene: string }[];
  run_id: string; qc: QC; source_revision: number; baseline: number; incomplete: string[]; skipped: string[];
  options: { target: string; control: string; reference: string; reason: string; exclude: string[] };
  points: { sample: string; group: string; delta: number; ddct: number; expression: number; sources: string[] }[];
  summary: { group: string; n: number; mean: number; sd: number | null; sem: number | null }[];
};
type Stats = { method: string; anova_p?: number; comparisons: {
  group: string; p: number; effect: number; low: number; high: number }[] };

function message(e: unknown) {
  return e instanceof ServiceError && e.detail ? e.detail : "请检查输入及项目版本后重试。";
}

export function Review({ id, revision, file, mapping, saved }: Project &
  { file: Upload; mapping: Record<string, string>; saved: () => void }) {
  const [qc, show] = useState<QC>();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [values, set] = useState({ reference: "36B4", target: "", control: "", reason: "", exclude: "" });
  const [reviewed, confirm] = useState(false);
  const [calibrated, verify] = useState(false);
  const labels = { reference: "归一化内参", target: "分析目标", control: "对照组名",
    exclude: "排除来源（行:列，逗号分隔）", reason: "保留或排除理由" };
  async function run() {
    setBusy(true);
    setNote("");
    try {
      if (!qc) show(await call<QC>({ op: "qpcr.qc", id, revision, file, mapping }));
      else {
        const options = { ...values, reviewed, calibrated, sha256: qc.sha256,
          exclude: values.exclude.split(/[,，]/).map(x => x.trim()).filter(Boolean) };
        const receipt = await call<{ run_id: string }>({ op: "qpcr.analyze", id, revision, file, mapping, options });
        setNote("已保存分析 " + receipt.run_id + "，可在分析历史查看。");
        confirm(false);
        saved();
      }
    } catch (e) { setNote(message(e)); }
    finally { setBusy(false); }
  }
  return <fieldset className="design" disabled={busy}>
    <legend>数据质控与人工复核</legend>
    {qc && <>
      <small>未复核 · 熔解曲线未评估。极差大于 0.50 标记。缺失和未扩增不作为数值参与计算。</small>
      <div className="samples"><table><thead><tr><th>板 / 样本</th><th>基因</th><th>来源</th><th>极差</th><th>提示</th></tr></thead>
        <tbody>{qc.checks.map((c, i) => <tr key={i}><td>{c.plate} / {c.sample}</td>
          <td>{c.gene} · {c.role}</td><td>{c.sources.join(", ")}</td><td>{c.spread ?? "—"}</td>
          <td className="issues">{c.flags.join("；")}</td></tr>)}</tbody></table></div>
      <div className="parameters">{(Object.keys(labels) as (keyof typeof labels)[]).map(k =>
        <label key={k}>{labels[k]}<input value={values[k]} maxLength={k === "reason" ? 500 : 4096}
          onChange={e => { set({ ...values, [k]: e.target.value }); confirm(false); }} /></label>)}</div>
      <label className="check"><input type="checkbox" checked={calibrated}
        onChange={e => { verify(e.target.checked); confirm(false); }} />跨板已校准且可比</label>
      <label className="check"><input type="checkbox" checked={reviewed}
        onChange={e => confirm(e.target.checked)} />已复核全部标记和独立样本，确认扩增效率相近且接近倍增</label>
    </>}
    <button className="primary" disabled={!!qc && (!reviewed || !values.reason.trim())}
      onClick={() => void run()}>{qc ? "确认并保存分析" : "运行质控"}</button>
    {note && <p aria-live="polite">{note}</p>}
  </fieldset>;
}

function Results({ report, id, revision }: Project & { report: Report }) {
  const [method, choose] = useState("welch");
  const [stats, setStats] = useState<Stats>();
  const [error, fail] = useState("");
  const [busy, wait] = useState(false);
  async function compute() {
    fail("");
    wait(true);
    setStats(undefined);
    try { setStats(await call<Stats>({ op: "stats.run", id, revision, method, run_id: report.run_id })); }
    catch (e) { fail(message(e)); }
    finally { wait(false); }
  }
  const { options } = report;
  return <>
    <small>{options.target} / {options.reference} · {options.control} 基准 ΔCt {report.baseline}
      · 修订 {report.source_revision} · {report.qc.sha256}</small>
    {report.source_revision !== revision && <p className="warning">此分析来自修订 {report.source_revision}，当前项目为修订 {revision}。图形与统计仍使用原始分析数据。</p>}
    <p>复核理由：{options.reason}。排除：{options.exclude.join(", ") || "无"}。
      缺失或未扩增：{report.skipped.join(", ") || "无"}。未能归一化：{report.incomplete.join(", ") || "无"}。</p>
    <div className="samples"><table><thead><tr><th>样本</th><th>组别</th><th>ΔCt</th><th>ΔΔCt</th><th>相对量</th><th>来源</th></tr></thead>
      <tbody>{report.points.map(p => <tr key={p.sample}><td>{p.sample}</td><td>{p.group}</td>
        <td>{p.delta}</td><td>{p.ddct}</td><td>{p.expression}</td><td>{p.sources.join(", ")}</td></tr>)}</tbody></table></div>
    <div className="samples"><table><thead><tr><th>组别</th><th>n</th><th>相对量均值</th><th>SD</th><th>SEM</th></tr></thead>
      <tbody>{report.summary.map(r => <tr key={r.group}><td>{r.group}</td><td>{r.n}</td><td>{r.mean}</td>
        <td>{r.sd ?? "—"}</td><td>{r.sem ?? "—"}</td></tr>)}</tbody></table></div>
    <small>双侧检验使用独立样本 ΔCt，每组至少 2 个样本。配对需匹配 ID，多组要求正态同方差。批次混杂请单独建模。</small>
    <div className="tools"><select aria-label="检验方法" disabled={busy} value={method}
      onChange={e => { choose(e.target.value); setStats(undefined); fail(""); }}>
      <option value="welch">独立 Welch t</option><option value="paired">配对 t</option>
      <option value="dunnett">单因素 ANOVA + Dunnett</option></select>
      <button disabled={busy} onClick={() => void compute()}>运行统计</button></div>
    {error && <p role="alert">{error}</p>}
    {stats?.anova_p != null && <p>ANOVA p = {stats.anova_p}，对照比较使用 Dunnett 校正。</p>}
    <FigureEditor id={id} revision={revision} report={report} />
    {stats?.comparisons.map(c => <p key={c.group}>{c.group} − {options.control} · ΔCt 差 {c.effect}
      ，95% CI [{c.low}, {c.high}]，p = {c.p}</p>)}
  </>;
}

export function History({ id, revision, tick }: Project & { tick: number }) {
  const [open, toggle] = useState(false);
  const [runs, list] = useState<Run[]>([]);
  const [selected, select] = useState("");
  const [report, setReport] = useState<Report>();
  const [error, fail] = useState(false);
  useEffect(() => {
    if (!open) return;
    let active = true;
    fail(false);
    setReport(undefined);
    async function load() {
      const { runs } = await call<{ runs: Run[] }>({ op: "analysis.list", id, revision });
      if (!active) return;
      list(runs);
      const run_id = selected || runs[0]?.run_id;
      if (!run_id) return;
      const value = await call<Report>({ op: "analysis.get", id, revision, run_id });
      if (active) setReport(value);
    }
    void load().catch(() => { if (active) fail(true); });
    return () => { active = false; };
  }, [id, revision, tick, open, selected]);
  return <details id="saved-results" onToggle={e => toggle(e.currentTarget.open)}>
    <summary>分析历史与统计</summary>
    {error ? <p>读取失败，请重新展开。</p> : !runs.length ? <p>尚无分析，请在导入预览后运行质控并复核。</p> :
      <select aria-label="分析版本" value={selected || runs[0].run_id} onChange={e => select(e.target.value)}>
        {runs.map(r => <option key={r.run_id} value={r.run_id}>{r.target} · 修订 {r.source_revision} · {r.run_id.slice(0, 8)}</option>)}
      </select>}
    {report && <Results key={report.run_id} report={report} id={id} revision={revision} />}
  </details>;
}
