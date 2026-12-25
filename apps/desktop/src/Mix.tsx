import { useEffect, useMemo, useState } from "react";
import { call } from "./service";

const inputs = {
  compound: "化合物", vehicle: "溶剂", stock: "母液浓度 (mM)", overage: "配制余量 (%)",
  vehiclePct: "加样液溶剂 (%)", mediumPct: "培养基溶剂 (%)", limit: "终溶剂上限 (%)",
  minimum: "最小移液量 (μL)", events: "实际加药次数",
};
export type Mix = Record<keyof typeof inputs, string>;
export function MixFields({ mix, change }: { mix: Mix; change: (value: Mix) => void }) {
  return <details className="mix-fields">
    <summary>配液参数</summary>
    <small>示例值仅用于演示。母液和稀释液使用同一溶剂比例，零浓度组使用等体积稀释液。</small>
    <div className="parameters">
      {(Object.keys(inputs) as (keyof Mix)[]).map(key =>
        <label key={key}>{inputs[key]}
          <input value={mix[key]} maxLength={100}
            onChange={e => change({ ...mix, [key]: e.target.value })} />
        </label>)}
    </div>
  </details>;
}

type Report = {
  errors: string[]; warnings: string[]; filename?: string; total: string;
  solvent: string; events: number;
  rows: { label: string; count: number; target: string; required: string; stock: string;
    diluent: string; addition: string; medium: string }[];
};
type Query = { id: string; revision: number; plate: number; scope: string };

async function request(query: Query, op: "mix.calculate" | "mix.export"): Promise<Report> {
  return call<Report>({ ...query, op });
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
  return <>
    <p>共 {report.events} 次 · 总量 {report.total} μL · 终溶剂 {report.solvent}%</p>
    {report.warnings.map(w => <p key={w} className="warning">{w}</p>)}
    <div className="samples" tabIndex={0}>
      <table aria-label="配液单">
        <thead><tr>{["组名", "孔数", "终浓度", "加样液 mM", "母液 μL", "稀释液 μL", "加样液 μL", "培养基 μL"]
          .map(title => <th key={title}>{title}</th>)}</tr></thead>
        <tbody>{report.rows.map(row => <tr key={row.label}>
          <td>{row.label}</td><td>{row.count}</td><td>{row.target}</td><td>{row.required}</td>
          <td>{row.stock}</td><td>{row.diluent}</td><td>{row.addition}</td><td>{row.medium}</td>
        </tr>)}</tbody>
      </table>
    </div>
    <small>母液与稀释液合计为加样液。总量包含培养基和加样液，已计余量。</small>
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
