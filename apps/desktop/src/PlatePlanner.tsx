import { useState } from "react";
import { Sparkles } from "lucide-react";
import type { Design, Roster } from "./DesignEditor";
import { colors, type Layout } from "./PlateEditor";
import { call, ServiceError } from "./service";
import "./planner.css";

type Proposal = Record<string, unknown>;
type Preview = {
  design: Design; roster: Roster; layout: Layout; notes: string[]; issues: string[];
  digest: string; quality: { demand?: string; remaining?: string };
};
type Props = {
  id: string; revision: number; design: Design; ready: boolean; prompt: string; assistant: boolean;
  edit: (text: string) => void; disabled: boolean; blocked: boolean; wait: (value: boolean) => void;
  apply: (proposal: Proposal, digest: string) => Promise<void>;
};
const examples = [
  ["浓度 × 时间", "按浓度0、5、10 μM和时间6、24 h交叉分组，每组3个样本，2个复孔，96孔板，随机种子42，避开边缘孔"],
  ["不等组样本", "对照组、低剂量组、高剂量组，终浓度0、5、10 μM，每组样本数分别为3、4、5，样本前缀CT、L、H，2个技术重复，24孔板，随机种子42"],
  ["跨板重复", "沿用当前分组，24孔板，每个样本2个技术重复，分散到不同板，随机种子17"],
];
const policies = { normal: "不限制", together: "同样本同板", separate: "同样本分散到不同板" };
const modes = { random: "随机", sequential: "顺序", balanced: "均衡" };
const instruction = "请在 answer 字符串中只写一行中文排板需求，格式示例为「浓度0、5 μM，每组3个样本，2个复孔，24孔板，随机种子12」。只改写用户明确要求的条件，禁止照抄示例、补全缺失值、改变数值、单位或省略限制。无法表达请回答无法解析。用户原文\n";

function Review({ result }: { result: Preview }) {
  const { design: d, roster: r, layout: l, quality: q } = result;
  const [page, setPage] = useState(0);
  const size = l.rows*l.cols;
  const samples = new Map(r.samples.map(s => [s.id, s]));
  const color = (index: number) => colors[index % colors.length];
  const m = d.mix;
  return <div className="plan-review">
    <strong>待确认 · {d.groups.length} 组 · {r.samples.length} 个样本 · {r.wells} 孔 · {r.plates} 板</strong>
    <p>{d.plate} 孔板 · {modes[l.mode]}{d.plan && ` · 种子 ${d.plan.seed} · ${d.plan.edge ? "留空边缘" : "使用边缘"} · 复孔${policies[d.plan.distribution]}`}</p>
    <div className="preview-columns">
      <div>
        <div className="mini-board" style={{gridTemplateColumns: `repeat(${l.cols}, 1fr)`}}>
          {l.wells.slice(page*size,(page+1)*size).map((well,i) => {
            const sample = well && samples.get(well[0]);
            const group = d.groups.findIndex(g => g.id === sample?.group_id);
            const position = String.fromCharCode(65+Math.floor(i/l.cols))+(i%l.cols+1);
            return <b key={i} title={position + (sample && well ? ` · ${d.groups[group].label} · 样本 ${sample.index} / 重复 ${well[1]}` : " 空")}
              style={{background: group < 0 ? undefined : color(group)}}>{group < 0 ? "" : group+1}</b>;
          })}
        </div>
        <div className="tools"><button disabled={!page} onClick={() => setPage(page-1)}>上一板</button>
          {page+1} / {r.plates}<button disabled={page+1 === r.plates} onClick={() => setPage(page+1)}>下一板</button></div>
      </div>
      <div className="samples"><table><thead><tr><th>组 / 前缀</th><th>终浓度</th><th>样本 × 复孔</th></tr></thead>
        <tbody>{d.groups.map((g,i) => <tr key={g.id}><td><b style={{background: color(i)}}>{i+1}</b> {g.label} / {g.prefix || "G"+(i+1)}</td>
          <td>{g.concentration} {g.unit}</td><td>{g.n || d.n} × {g.repeats || d.repeats}</td></tr>)}</tbody>
      </table></div>
    </div>
    <p>{m.compound} · 母液 {m.stock} mM · 每孔终体积 {d.volume} μL · 加样 {d.addition} μL · {m.events} 次 · 余量 {m.overage}%</p>
    <small>{m.vehicle} · 加样液溶剂 {m.vehiclePct}% · 基液溶剂 {m.mediumPct}% · 终溶剂上限 {m.limit}% · 最小移液量 {m.minimum} μL<br/>库存 {m.inventory || "未填"} μL · 总需 {q.demand || "待核对"} μL · 余 {q.remaining || "待核对"} μL<br/>
      溶解度上限（母液 / 加样液 / 终液） {m.stockLimit || "—"} mM / {m.workingLimit || "—"} mM / {m.finalLimit || "—"} μM · {m.conditions || "依据未填"}</small>
    {result.notes.map(note => <p className="warning" key={note}>{note}</p>)}
    {result.issues.map((issue,i) => <p role="alert" key={i}>{issue}</p>)}
  </div>;
}

export function PlatePlanner(props: Props) {
  const { id, revision, design, prompt, disabled, blocked, wait } = props;
  const [provider, choose] = useState("local");
  const [consent, confirm] = useState("");
  const [mode, arrange] = useState("random");
  const [seed, reseed] = useState(String(design.plan?.seed ?? 42));
  const [edge, exclude] = useState(design.plan?.edge ?? false);
  const [distribution, distribute] = useState<string>(design.plan?.distribution ?? "normal");
  const [autoAddition, suggest] = useState(false);
  const [axes, factors] = useState<{name:string; values:string}[]>([]);
  const [template, name] = useState("");
  const [list, catalog] = useState<{name:string; revision:number}[]>([]);
  const [notice, inform] = useState("");
  const [pending, show] = useState<{result: Preview; proposal: Proposal; ticket: string; translation?: string}>();
  const ticket = JSON.stringify([id,revision,prompt,provider,axes,mode,seed,edge,distribution,autoAddition,template]);
  const visible = pending?.ticket === ticket && !disabled;
  async function run(action: () => Promise<void>) {
    wait(true); inform(""); show(undefined); confirm("");
    try { await action(); }
    catch (e) { inform(e instanceof ServiceError && e.detail || "无法完成请求，请检查服务设置、项目版本或输入条件。"); }
    finally { wait(false); }
  }
  function preview(input?: Proposal) {
    void run(async () => {
      let translation;
      if (!input && provider !== "local") {
        if (consent !== ticket) return;
        const response = await call<{reply:string}>({ op:"assistant.model", id, revision, scope_model:"none",
          provider, consent:true, message_id:crypto.randomUUID(), prompt:instruction+prompt });
        translation = response.reply;
      }
      const proposal = input ?? {prompt: translation ?? prompt};
      const result = await call<Preview>({op:"plate.preview",id,revision,proposal});
      show({proposal, result, ticket, translation});
    });
  }
  async function refresh() {
    const result = await call<{blueprints:typeof list}>({op:"plate.templates",id,revision});
    catalog(result.blueprints);
    if (!result.blueprints.length) inform("本项目暂无模板。");
  }
  return <div className="plate-planner" id="planner">
    <strong><Sparkles/>Agent 排板助手</strong>
    <small>描述分组、样本数和排板要求。未指定的字段沿用当前设计，确认前仅预览。</small>
    {!props.assistant && <textarea aria-label="排板需求" placeholder="输入你的需求，或选择下方示例。与 Agent 问题草稿同步。" rows={3}
      value={prompt} maxLength={10000} disabled={blocked} onChange={e => props.edit(e.target.value)}/>}
    <div className="tools">示例{examples.map(([label,text]) => <button key={label} disabled={blocked} onClick={() => props.edit(text)}>{label}</button>)}</div>
    <div className="tools">
      <select aria-label="排板解析方式" disabled={blocked} value={provider} onChange={e => {choose(e.target.value); confirm(""); show(undefined);}}>
        <option value="local">本地解析 · 离线</option><option value="codex">Codex 改写</option><option value="deepseek">DeepSeek 改写</option>
      </select>
      {provider !== "local" && <label><input type="checkbox" checked={ticket===consent} disabled={disabled}
        onChange={e => confirm(e.target.checked ? ticket : "")}/>允许本次向 {provider==="codex"?"OpenAI":"DeepSeek"} 发送上方草稿全文和改写指令，不附带项目数据</label>}
      <button className="primary" disabled={disabled || !prompt.trim() || (provider!=="local" && ticket!==consent)}
        onClick={() => preview()}>生成排板预览</button>
    </div>
    <details><summary>多因素分组与排板限制</summary>
      <small>在现有组上交叉展开，多个水平用逗号分隔。手动预览只使用以下设置和已保存的设计。</small>
      {axes.map((a,i) => <div className="axis" key={i}>
        {(["name","values"] as const).map(k => <input key={k} aria-label={`因素${i+1}${k==="name"?"名称":"水平"}`}
          value={a[k]} placeholder={k==="name"?"因素名":"水平 1，水平 2"} disabled={blocked}
          onChange={e => factors(axes.map((v,j) => i===j ? {...v,[k]:e.target.value} : v))}/>)}
        <button disabled={blocked} onClick={() => factors(axes.filter((_,j) => i!==j))}>移除</button></div>)}
      <button disabled={blocked || axes.length>=6} onClick={() => factors([...axes,{name:"",values:""}])}>添加因素</button>
      <div className="parameters">
        <label>排板策略<select value={mode} onChange={e => arrange(e.target.value)}>{Object.entries(modes).map(([k,v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label>随机种子<input value={seed} onChange={e => reseed(e.target.value)}/></label>
        <label>复孔分布<select value={distribution} onChange={e => distribute(e.target.value)}>{Object.entries(policies).map(([k,v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      </div>
      <div className="tools">
        <label><input type="checkbox" checked={edge} onChange={e => exclude(e.target.checked)}/>避开边缘孔</label>
        <label><input type="checkbox" checked={autoAddition} onChange={e => suggest(e.target.checked)}/>自动推荐加样体积</label>
        <button disabled={disabled || !/^\d+$/.test(seed)} onClick={() => preview({mode,seed:Number(seed),edge,distribution,autoAddition,
          factors:axes.map(a => ({name:a.name.trim(),levels:a.values.split(/[,，、]/)}))})}>预览手动方案</button>
      </div>
    </details>
    <details><summary>本项目排板模板</summary>
      <input aria-label="排板方案名称" placeholder="排板方案名称" value={template} maxLength={80} onChange={e => name(e.target.value)}/>
      <div className="tools">
        <button disabled={disabled || !template.trim() || !props.ready} onClick={() => void run(async () => {
          await call({op:"plate.template",id,revision,template}); await refresh(); inform("已保存当前排板模板。");
        })}>保存当前排板</button>
        <button disabled={disabled} onClick={() => void run(refresh)}>查看模板</button>
        {list.map(t => <button key={t.name} disabled={disabled} onClick={() => preview({template:t.name})}>预览 {t.name} · r{t.revision}</button>)}
      </div>
    </details>
    {notice && <p role="status">{notice}</p>}
    {visible && pending && <>
      {pending.translation && <p>模型改写（请对照原文） · {pending.translation}</p>}
      <Review result={pending.result}/>
      <div className="tools">
        <button className="primary" disabled={!!pending.result.issues.length}
          onClick={() => void run(() => props.apply(pending.proposal,pending.result.digest))}>确认应用排板</button>
        <button onClick={() => show(undefined)}>放弃预览</button>
      </div>
    </>}
  </div>;
}
