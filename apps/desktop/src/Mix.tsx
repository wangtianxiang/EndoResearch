import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import "./mix.css";
import { call } from "./service";

const inputs = {
  compound: "化合物", vehicle: "溶剂", stock: "母液浓度 (mM)", overage: "配制余量 (%)",
  vehiclePct: "加样液溶剂 (%)", mediumPct: "培养基溶剂 (%)", limit: "终溶剂上限 (%)",
  minimum: "最小移液量 (μL)", events: "实际加药次数",
};
const limits = {
  inventory: "可用母液库存 (μL)", stockLimit: "母液溶解度上限 (mM)", workingLimit: "加样液溶解度上限 (mM)",
  finalLimit: "终液溶解度上限 (μM)", conditions: "溶解条件与依据",
};
const tolerances = {
  tolerance: "相对偏差上限 (%)", zeroTolerance: "零浓度绝对偏差上限 (μM)", minR2: "最低 R²",
};
const measurements = {
  measured: ["直接实测终浓度 (μM)", "每行：完整组名=实测浓度"],
  calibration: ["校准点", "每行：标准浓度 (μM),信号"],
  readings: ["样本信号", "每行：完整组名=信号"],
};
export type Mix = Record<keyof typeof inputs, string> & Partial<Record<
  keyof typeof limits | keyof typeof tolerances | keyof typeof measurements, string>>;
export function MixFields({ mix, change }: { mix: Mix; change: (value: Mix) => void }) {
  const fields = (labels: Record<string, string>) => <div className="parameters">
    {Object.entries(labels).map(([key, label]) => <label key={key}>{label}
      <input value={mix[key as keyof Mix] ?? ""} maxLength={100}
        onChange={e => change({ ...mix, [key]: e.target.value })} />
    </label>)}
  </div>;
  return <details className="mix-fields">
    <summary>配液参数</summary>
    <small>示例值仅用于演示。母液和稀释液使用同一溶剂比例，零浓度组使用等体积稀释液。</small>
    {fields(inputs)}
    <h4>库存与溶解度</h4>
    <small>按全部板、全部次数及余量检查库存。请分别查证三种溶液的上限，记录溶剂、温度和来源。留空时仅可预览用量。</small>
    {fields(limits)}
    <details>
      <summary>浓度检测与校准</summary>
      <small>自选一种方式：直接填写各组实测终浓度，或同时填写校准点和各组信号。每组仅一个读数，修改设计后请重新核对。此处不连接仪器。</small>
      {fields(tolerances)}
      <small>线性校准使用带截距的最小二乘法。提供至少三种标准浓度及最低 R²，禁止外推。对照组目标为零时使用绝对偏差。</small>
      {Object.entries(measurements).map(([key, [label, hint]]) =>
        <label key={key}>{label}
          <textarea value={mix[key as keyof Mix] ?? ""} maxLength={8192} rows={3}
            placeholder={hint} onChange={e => change({ ...mix, [key]: e.target.value })} />
        </label>)}
    </details>
  </details>;
}

type Report = {
  errors: string[]; warnings: string[]; filename?: string; total: string;
  solvent: string; events: number;
  quality: { status: "review" | "ready"; demand: string; remaining: string; inventory: string;
    curve: string; steps: string[] };
  rows: { label: string; count: number; target: string; required: string; stock: string;
    diluent: string; addition: string; medium: string; observed: string; deviation: string }[];
};
type Query = { id: string; revision: number; plate: number; scope: string };

async function request(query: Query, op: "mix.calculate" | "mix.export"): Promise<Report> {
  return call<Report>({ ...query, op });
}

function Checklist({ query, steps }: { query: Query; steps: string[] }) {
  const [done, mark] = useState<number[]>([]);
  const title = "第 " + query.plate + " 板 · 单次操作清单 · 修订 " + query.revision;
  const list = <ol>{steps.map((step, i) => <li key={i}>
    <label><input type="checkbox" checked={done.includes(i)}
      onChange={e => mark(e.target.checked ? [...done, i] : done.filter(v => v !== i))} />
      {step}</label>
  </li>)}</ol>;
  return <details className="mix-checklist">
    <summary>{title} · {done.length}/{steps.length}</summary>
    <small>按现场规程复核后使用。勾选仅临时记录，切换范围、修改或关闭后会重置。</small>
    {list}
    <button onClick={() => window.print()}>打印本板操作清单</button>
    {createPortal(<div className="mix-print">
      <h2>{title}</h2><p>项目 {query.id} · 执行人 __________ · 日期 __________</p>
      {list}
    </div>, document.body)}
  </details>;
}

function Sheet({ query }: { query: Query }) {
  const [report, show] = useState<Report>();
  const [busy, setBusy] = useState(false);
  const [error, fail] = useState(false);
  useEffect(() => {
    let active = true;
    request(query, "mix.calculate").then(value => { if (active) show(value); })
      .catch(() => { if (active) fail(true); });
    return () => { active = false; };
  }, [query]);
  async function exportSheet(layout = false) {
    setBusy(true);
    try {
      const { id, revision, plate } = query;
      show(layout ? await call<Report>({ op: "plate.export", id, revision, plate }) :
        await request(query, "mix.export"));
    } catch {
      fail(true);
    } finally {
      setBusy(false);
    }
  }
  if (error) return <p role="alert">无法读取最新配液单，请检查项目权限并重新打开项目。</p>;
  if (!report) return <p>正在计算…</p>;
  if (report.errors.length) return <p role="alert">{report.errors.join("；")}</p>;
  const q = report.quality;
  return <>
    <div className="mix-balance">
      <b>{q.status === "ready" ? "配液参数已核算" : "配液参数待复核"}</b>
      <div>全部板累计需母液 {q.demand} μL</div>
      <div>{q.remaining ? "库存 " + q.inventory + " μL · 预计剩余 " + q.remaining + " μL" : "未填写库存"}</div>
      <small>按计划估算，未扣减实物库存。</small>
    </div>
    <p>共 {report.events} 次 · 总量 {report.total} μL · 终溶剂 {report.solvent}%</p>
    {report.warnings.map(w => <p key={w} className="warning">{w}</p>)}
    {q.curve && <small>{q.curve}</small>}
    <div className="samples" tabIndex={0}>
      <table aria-label="配液单">
        <thead><tr>{["组名", "孔数", "终浓度", "加样液 mM", "母液 μL", "稀释液 μL", "加样液 μL", "培养基 μL", "检测值 μM", "偏差"]
          .map(title => <th key={title}>{title}</th>)}</tr></thead>
        <tbody>{report.rows.map(row => <tr key={row.label}>
          <td>{row.label}</td><td>{row.count}</td><td>{row.target}</td><td>{row.required}</td>
          <td>{row.stock}</td><td>{row.diluent}</td><td>{row.addition}</td><td>{row.medium}</td>
          <td>{row.observed || "—"}</td><td>{row.deviation || "—"}</td>
        </tr>)}</tbody>
      </table>
    </div>
    <small>母液与稀释液合计为加样液。总量包含培养基和加样液，已计余量。</small>
    {q.steps.length > 0 ? <Checklist query={query} steps={q.steps} /> :
      <small>{query.scope === "plate" ? "请先处理复核提示，再生成本板操作清单。" : "切回本板单次范围查看操作清单。"}</small>}
    <div className="tools">
      {query.scope === "plate" && <button disabled={busy} onClick={() => void exportSheet(true)}>导出本板 SVG / PDF / CSV</button>}
      <button className="primary" disabled={busy} onClick={() => void exportSheet()}>导出配液单 CSV</button>
    </div>
    {report.filename && <p aria-live="polite">已保存到项目目录 exports/{report.filename}</p>}
  </>;
}

export function MixSummary({ id, revision, plate, mix }: Omit<Query, "scope"> & { mix: Mix }) {
  const [scope, setScope] = useState("plate");
  const query = useMemo(() => ({ id, revision, plate, scope }), [id, revision, plate, scope]);
  return <div className="mix-summary">
    <div className="row">
      <h2>配液与用量</h2>
      <select aria-label="配液汇总范围" value={scope} onChange={e => setScope(e.target.value)}>
        <option value="plate">第 {plate} 板 · 单次</option>
        <option value="all">全部板 · 单次</option>
        <option value="events">全部板 · 累计</option>
      </select>
    </div>
    <small>{mix.compound} · {mix.vehicle} · 母液 {mix.stock} mM · 余量 {mix.overage}%</small>
    <Sheet key={JSON.stringify(query)} query={query} />
  </div>;
}
