import { useState } from "react";

type Num = number | null;
type Row = { feature: string; n_control: number; n_case: number; missing: number;
  qc_cv: Num; blank_mean: Num; fc: Num; log2fc: Num; p: Num; fdr: Num; significant: boolean;
  difference: Num; low: Num; high: Num; flags: string[] };
const figures = { pca: "PCA 得分图", volcano: "火山图", heatmap: "热图" };
type Plot = keyof typeof figures;
export type Report = {
  run_id: string; source_revision: number; sha256: string; images: Record<Plot,string>; spec: object;
  comparison: { control: string; case: string; kind: string; scale: string; qc: string; blank: string;
    fold: number; fdr: number };
  result: { rows: Row[]; warnings: string[]; tested: number;
    samples: { sample: string; group: string; missing: number }[];
    pca: { explained: number[]; features: number; scores: {sample: string; pc1: number; pc2: number}[] } };
};
function fmt(value: Num) { return value == null ? "—" : Number(value.toPrecision(5)).toString(); }

export function OmicsReport({report}: {report: Report}) {
  const {result, comparison: opt} = report;
  const [plot, select] = useState<Plot>("pca");
  const [filter, search] = useState("");
  const [only, narrow] = useState(false);
  const [limit, more] = useState(100);
  const visible = result.rows.filter(r => (!only || r.significant) && r.feature.toLowerCase().includes(filter.toLowerCase()));
  const scores = new Map(result.pca.scores.map(s => [s.sample, s]));
  return <div className="omics-report">
    <h3>{opt.kind === "expression" ? "基因表达" : "代谢组"} · {opt.case} 相对 {opt.control}</h3>
    <small>来源修订 {report.source_revision} · SHA-256 {report.sha256}</small>
    <div className="mix-summary">
      <strong>{result.rows.filter(r => r.significant).length} 个特征达到筛选标准</strong>
      {result.rows.length} 个特征中 {result.tested} 个参与 BH 校正 · FDR ≤ {opt.fdr}，双向倍数 ≥ {opt.fold}
      <small>输入为{opt.scale === "linear" ? "线性丰度，FC 为两组均值之比" : "log₂ 值，log₂FC 为两组均值之差"}。
        双侧独立 Welch t 检验；均值差和 95% 置信区间均在输入尺度上，方向为实验组减对照组。</small>
      {result.warnings.map(w => <small key={w} className="warning">{w}</small>)}
    </div>
    <details><summary>样本质控与主成分得分</summary>
      <div className="samples"><table><thead><tr><th>样本</th><th>组别</th><th>缺失数</th><th>PC1</th><th>PC2</th></tr></thead>
        <tbody>{result.samples.map(s => <tr key={s.sample}><td>{s.sample}</td><td>{s.group}</td><td>{s.missing}</td>
          <td>{fmt(scores.get(s.sample)?.pc1 ?? null)}</td><td>{fmt(scores.get(s.sample)?.pc2 ?? null)}</td></tr>)}</tbody>
      </table></div>
    </details>
    <div className="tools">
      <input aria-label="查找特征" placeholder="查找特征" value={filter} onChange={e => search(e.target.value)} />
      <label><input type="checkbox" checked={only} onChange={e => narrow(e.target.checked)} />仅看达到标准的特征</label>
    </div>
    <div className="samples"><table><thead><tr>{["特征","FC","log₂FC","p","FDR","达标","对照 n","实验 n","缺失","QC CV %","空白均值","均值差","95% 下限","95% 上限","提示"]
      .map(title => <th key={title}>{title}</th>)}</tr></thead>
      <tbody>{visible.slice(0,limit).map(r => <tr key={r.feature}>
        <th>{r.feature}</th><td>{fmt(r.fc)}</td><td>{fmt(r.log2fc)}</td><td>{fmt(r.p)}</td><td>{fmt(r.fdr)}</td>
        <td>{r.significant ? "是" : "否"}</td><td>{r.n_control}</td><td>{r.n_case}</td><td>{r.missing}</td>
        <td>{fmt(r.qc_cv)}</td><td>{fmt(r.blank_mean)}</td><td>{fmt(r.difference)}</td><td>{fmt(r.low)}</td>
        <td>{fmt(r.high)}</td><td>{r.flags.join(" · ")}</td>
      </tr>)}</tbody></table></div>
    {visible.length > limit && <button onClick={() => more(limit+100)}>显示更多特征</button>}
    <small>向右滚动看质控和区间。— 表示未定义或未测。QC（{opt.qc || "未指定"}）和空白（{opt.blank || "未指定"}）按线性尺度汇总。筛选只改变表格显示。</small>
    <div className="tools">{(Object.keys(figures) as Plot[]).map(key =>
      <button key={key} aria-pressed={key === plot} onClick={() => select(key)}>{figures[key]}</button>)}</div>
    <img alt={figures[plot]} src={"data:image/png;base64," + report.images[plot]} />
    <small>{plot === "pca" ? "使用非空白样本中完整且有变化的特征，按行标准化。点间距离帮助查看样本差异，不能代替统计检验。" :
      plot === "volcano" ? "横轴为 log₂FC，纵轴为 −log₁₀ FDR。仅展示两者均可计算的特征。" :
      "展示输入标准差最高的至多 30 个完整可变特征。颜色表示同一行的标准化值，范围 −3 至 3。"}</small>
    <details><summary>图形参数（Figure Spec）</summary><pre>{JSON.stringify(report.spec,null,2)}</pre></details>
  </div>;
}
