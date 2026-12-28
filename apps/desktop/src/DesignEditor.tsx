import type { QpcrConfig } from "./Qpcr";
import { MixFields, type Mix } from "./Mix";
import { Plus, Trash2 } from "lucide-react";

type Group = { n?: string; repeats?: string; prefix?: string; conditions?: Record<string, string>; id: string; label: string; concentration: string; unit: string };
export type Design = {
  plan?: { seed: number; edge: boolean; distribution: "normal" | "separate" | "together" };
  qpcr: QpcrConfig; mix: Mix; source: string; period: string; batch: string; n: string; repeats: string;
  plate: string; volume: string; addition: string; groups: Group[];
};
export type Roster = {
  samples: { id: string; group_id: string; index: number }[];
  errors: string[];
  wells?: number; plates?: number; spare?: number;
};

type Props = {
  design: Design;
  roster?: Roster;
  disabled: boolean;
  change: (next: Design) => void;
};

export function DesignEditor({ design, roster, disabled, change }: Props) {
  const groups = design.groups;
  const replace = (group: Group) => change({
    ...design, groups: groups.map(g => g.id === group.id ? group : g),
  });
  const field = (key: Exclude<keyof Design, "groups" | "plate" | "mix" | "qpcr" | "plan">, label: string, hint = "") =>
    <label>{label}
      <input value={design[key]} maxLength={100} placeholder={hint}
        onChange={e => change({ ...design, [key]: e.target.value })} />
    </label>;
  const byId = new Map(groups.map(g => [g.id, g]));

  return <fieldset className="design" disabled={disabled}>
    <legend>实验设计</legend>
    <div className="parameters">
      {field("source", "细胞来源", "选填")}
      {field("period", "干预期", "选填，含单位")}
      {field("batch", "批次", "选填")}
      {field("n", "每组独立样本数 n")}
      {field("repeats", "每个样本技术重复数")}
      <label>培养板规格
        <select value={design.plate} onChange={e => change({ ...design, plate: e.target.value })}>
          {["6", "12", "24", "48", "96"].map(size => <option key={size} value={size}>{size} 孔</option>)}
        </select>
      </label>
      {field("volume", "每孔终体积 (μL)")}
      {field("addition", "每孔加样体积 (μL)")}
    </div>
    <MixFields mix={design.mix} change={mix => change({ ...design, mix })} />
    <div className="row">
      <strong>实验分组</strong>
      <button disabled={groups.length >= 32} onClick={() => change({
        ...design, groups: [...groups, { id: crypto.randomUUID(), label: "", concentration: "", unit: "μM" }],
      })}><Plus />添加组</button>
    </div>
    <div className="group-line"><b>组名</b><b>终浓度</b><b>单位</b></div>
    {groups.map((group, index) => {
      const prefix = "第 " + (index + 1) + " 组";
      return <div className="group-line" key={group.id}>
        <input aria-label={prefix + "名称"} maxLength={100} value={group.label}
          onChange={e => replace({ ...group, label: e.target.value })} />
        <input aria-label={prefix + "终浓度"} maxLength={100} value={group.concentration}
          onChange={e => replace({ ...group, concentration: e.target.value })} />
        <select aria-label={prefix + "单位"} value={group.unit}
          onChange={e => replace({ ...group, unit: e.target.value })}>
          {["nM", "μM", "mM"].map(unit => <option key={unit}>{unit}</option>)}
        </select>
        <button disabled={groups.length === 1} aria-label={"删除" + prefix}
          onClick={() => change({ ...design, groups: groups.filter(g => g.id !== group.id) })}><Trash2 /></button>
      </div>;
    })}
    <details className="overrides">
      <summary>分组独立设置 · 样本数、复孔与前缀</summary>
      <small>留空使用全局默认值。前缀最长 12 字，各组不能相同。</small>
      {groups.map((group, i) => <div key={group.id}>
        <strong>{group.label}</strong>
        <div className="parameters">{(["n","repeats","prefix"] as const).map((key,j) =>
          <label key={key}>{["样本数","复孔","前缀"][j]}
            <input aria-label={`第 ${i+1} 组${["样本数","复孔","前缀"][j]}`}
              placeholder={key === "prefix" ? "G"+(i+1) : design[key]} value={group[key] ?? ""}
              onChange={e => replace({ ...group, [key]: e.target.value })} />
          </label>)}</div>
      </div>)}
    </details>
    <small>每个技术重复占用一个孔，不计入独立样本数。更改单位不会自动换算数值。</small>
    {!roster ? <p>保存后自动更新样本清单</p> : roster.errors.length ?
      <ul role="alert">{roster.errors.map(message => <li key={message}>{message}</li>)}</ul> :
      <div className="roster">
        <div className="row" aria-live="polite">
          <strong>{roster.samples.length} 个独立样本</strong>
          <b>{roster.plates} 块培养板</b>
          <small>使用 {roster.wells} 孔 · 剩余 {roster.spare} 孔</small>
        </div>
        <details>
          <summary>查看样本清单</summary>
          <div className="samples" tabIndex={0}>
            <table>
              <thead><tr><th>组名</th><th>组内序号</th><th>终浓度</th><th>样本 ID</th></tr></thead>
              <tbody>{roster.samples.map(sample => {
                const group = byId.get(sample.group_id)!;
                return <tr key={sample.id}><td>{group.label}</td><td>{sample.index}</td>
                  <td>{group.concentration} {group.unit}</td><td><code>{sample.id}</code></td></tr>;
              })}</tbody>
            </table>
          </div>
        </details>
      </div>}
  </fieldset>;
}
