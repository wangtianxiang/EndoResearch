import { useEffect, useState } from "react";
import { call } from "./service";
import type { Design, Roster } from "./DesignEditor";
import { ImportPreview } from "./ImportPreview";

const labels = {
  targets: "目标基因（逗号分隔）", reference: "内参基因", repeats: "PCR 技术复孔数",
  ntc: "每板每基因 NTC 孔数", reaction: "反应总体积", mix: "预混液", primers: "引物合计",
  template: "单孔模板", stock: "每样本模板库存", extra: "配制余量 (%)",
};
export type QpcrConfig = Record<keyof typeof labels | "size" | "scope", string>;
type Well = { well: string; assay_id: string; role: "target" | "reference" | "ntc";
  sample_id: string | null; tech_index: number };
type Plan = {
  errors: string[]; warnings: string[]; plate_count: number; cols: number; water: string;
  wells: Well[]; recipes: { assay_id: string; count: number; mix: string; primers: string;
    water: string; ntc_water: string }[];
  balances: { sample_id: string; used: string; remaining: string }[];
};
type Props = {
  id: string; revision: number; roster: Roster; design: Design; disabled: boolean; pending: boolean;
  change: (value: Design) => void;
};
const roles = { target: "目标", reference: "内参", ntc: "NTC" };

function Layout({ plan, roster, design }: Pick<Props, "roster" | "design"> & { plan: Plan }) {
  const [index, select] = useState(0);
  const names = new Map(roster.samples.map(s => [
    s.id, design.groups.find(g => g.id === s.group_id)?.label + " · " + s.index,
  ]));
  const current = plan.wells[index];
  function describe(w: Well) {
    return [w.well, roles[w.role], w.assay_id, w.sample_id && names.get(w.sample_id),
      "复孔 " + w.tech_index].filter(Boolean).join(" · ");
  }
  return <>
    <div className="well-info">{describe(current)} {current.sample_id}</div>
    <div className="plate-scroll">
      <div className="well-grid" style={{ gridTemplateColumns: "repeat(" + plan.cols + ", 96px)" }}>
        {plan.wells.map((w, i) => <button key={w.well} className={w.role} aria-pressed={i === index}
          title={describe(w)} aria-label={describe(w)} onClick={() => select(i)}>
          <b>{w.well} · {roles[w.role]}</b>
          <div>{w.assay_id} / {w.tech_index}</div>
          <div>{w.sample_id ? names.get(w.sample_id) : "无模板"}</div>
        </button>)}
      </div>
    </div>
    <h3>本板 Master Mix · μL</h3>
    <small>每个样本孔水量 {plan.water} μL。预混液、引物和水含余量，模板单独核算。NTC 补水另列，不含余量。</small>
    <div className="samples"><table>
      <thead><tr>{["基因", "孔数", "预混液", "引物", "水", "NTC 补水"].map(h => <th key={h}>{h}</th>)}</tr></thead>
      <tbody>{plan.recipes.map(r => <tr key={r.assay_id}><td>{r.assay_id}</td><td>{r.count}</td>
        <td>{r.mix}</td><td>{r.primers}</td><td>{r.water}</td><td>{r.ntc_water}</td></tr>)}</tbody>
    </table></div>
    <details><summary>全部板模板余额 · μL</summary>
      <div className="samples"><table><thead><tr><th>样本</th><th>消耗</th><th>剩余</th></tr></thead>
        <tbody>{plan.balances.map(b => <tr key={b.sample_id}><td title={b.sample_id}>{names.get(b.sample_id)}</td>
          <td>{b.used}</td><td>{b.remaining}</td></tr>)}</tbody>
      </table></div>
    </details>
  </>;
}

function Result({ id, revision, design, roster }: Props) {
  const [page, setPage] = useState(1);
  const [plan, setPlan] = useState<Plan>();
  const [failed, fail] = useState(false);
  const [retry, retryPlan] = useState(0);
  useEffect(() => {
    let active = true;
    fail(false);
    call<Plan>({ op: "qpcr.plan", id, revision, plate: page })
      .then(r => { if (active) setPlan(r); }).catch(() => { if (active) fail(true); });
    return () => { active = false; };
  }, [id, revision, page, retry]);
  if (failed) return <div role="alert">排板读取失败。<button onClick={() => retryPlan(retry + 1)}>重试排板</button></div>;
  if (plan?.errors.length) return <div role="alert">{plan.errors.join("；")}</div>;
  return <>
    {plan && <div className="tools">
      <strong>{plan.plate_count} 块 PCR 板</strong>
      <select aria-label="切换 PCR 板" value={page} onChange={e => { setPlan(undefined); setPage(Number(e.target.value)); }}>
        {Array.from({ length: plan.plate_count }, (_, i) => <option key={i} value={i + 1}>第 {i + 1} 板</option>)}
      </select>
      <small>{plan.wells.length} / {design.qpcr.size} 孔已使用</small>
    </div>}
    {plan ? <>
      {plan.warnings.map(w => <div role="alert" key={w}>{w}</div>)}
      <Layout plan={plan} design={design} roster={roster} />
    </> : <p>正在计算 PCR 方案…</p>}
  </>;
}

export function Qpcr(props: Props) {
  const { id, revision, design, change, disabled } = props;
  const [open, setOpen] = useState(false);
  const p = design.qpcr;
  function update(key: keyof QpcrConfig, value: string) {
    change({ ...design, qpcr: { ...p, [key]: value } });
  }
  return <section className="plates qpcr">
    <details onToggle={e => setOpen(e.currentTarget.open)}>
      <summary>qPCR 实验设计与排板</summary>
      <fieldset className="design" disabled={disabled}>
        <legend>检测与反应体系</legend>
        <small>示例参数仅供核对。体积单位为 μL，模板库存按每个样本相同的起始量计算。</small>
        <div className="parameters">
          <label>PCR 板型<select value={p.size} onChange={e => update("size", e.target.value)}>
            <option value="96">96 孔</option><option value="384">384 孔</option>
          </select></label>
          <label>每板内参范围<select value={p.scope} onChange={e => update("scope", e.target.value)}>
            <option value="all">全部样本</option><option value="local">仅本板样本</option>
          </select></label>
          {(Object.keys(labels) as (keyof typeof labels)[]).map(k => <label key={k}>{labels[k]}
            <input value={p[k]} maxLength={100} onChange={e => update(k, e.target.value)} />
          </label>)}
        </div>
      </fieldset>
      {open && (disabled || props.pending ? <small>等待保存或解决版本冲突后更新排板。</small> :
        <Result key={revision} {...props} />)}
      <ImportPreview id={id} revision={revision} disabled={disabled || props.pending} />
    </details>
  </section>;
}
