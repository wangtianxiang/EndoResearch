import { PlatePlanner } from "./PlatePlanner";
import { Manuscripts } from "./Manuscripts";
import { Assistant } from "./Assistant";
import { Omics } from "./Omics";
import { Qpcr } from "./Qpcr";
import { PlateEditor } from "./PlateEditor";
import { DesignEditor } from "./DesignEditor";
import { useState } from "react";
import { createRoot } from "react-dom/client";
import { useProjects } from "./projects";
import { ArrowRight, Bot, FlaskConical, LayoutGrid, NotebookPen, ShieldCheck } from "lucide-react";
import "./style.css";

function App() {
  const [assistant, setAssistant] = useState(false);
  const [inFlight, setInFlight] = useState(false);
  const store = useProjects();
  const { project, fields, edit, select, busy, dirty, saving, failure } = store;
  const { name, draft } = fields;
  const [panel, showPanel] = useState(true);
  const [wide, expand] = useState(false);
  const recent = store.recent.flatMap(id => store.entries.filter(entry => entry.id === id));
  const others = store.entries.filter(entry => !store.recent.includes(entry.id));
  const options = (entries: typeof recent) => entries.map(e =>
    <option key={e.id} value={e.id}>{e.title} · {e.id.slice(0, 8)}</option>);

  function navigate(target: "papers" | "omics" | "experiment" | "import-data" | "saved-results" | "restore" | "enlarge") {
    if (target === "experiment") setAssistant(false);
    showPanel(true);
    expand(target === "restore");
    requestAnimationFrame(() => {
      const el = document.getElementById(target);
      if (!el) return;
      if (el instanceof HTMLDetailsElement) {
        const outer = el.parentElement?.closest("details");
        if (outer) outer.open = true;
        el.open = true;
      }
      const control = el.querySelector("summary") ?? el;
      control.focus();
      control.scrollIntoView({ block: "center" });
    });
  }
  const [title, setTitle] = useState("");
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const locked = busy || saving || dirty || !!store.conflict;
  const planner = project && <PlatePlanner key={project.id + JSON.stringify(project.design.plan)} id={project.id} revision={project.revision}
    design={project.design} ready={!!project.layout} prompt={draft} assistant={assistant} wait={setInFlight}
    disabled={locked || inFlight} blocked={inFlight || busy} edit={text => edit({...fields,draft:text})}
    apply={async (proposal,digest) => {
      const ok = await select({op:"plate.apply",id:project.id,revision:project.revision,proposal,digest});
      if (ok) {
        showPanel(true);
        requestAnimationFrame(() => document.getElementById("board")?.scrollIntoView({block:"start"}));
      }
    }} />;

  return <>
    <header>
      <strong><FlaskConical /> EndoResearch</strong>
      <nav aria-label="工作模式">
        <button disabled={inFlight} aria-pressed={!assistant} onClick={() => { expand(false); setAssistant(false); }}><LayoutGrid />普通模式</button>
        <button disabled={inFlight} aria-pressed={assistant} onClick={() => setAssistant(true)}><Bot />Agent 模式</button>
      </nav>
      <span><ShieldCheck /> 本地项目</span>
    </header>
    <main>
      {store.desktop && <section className="library">
        <div className="row">
          <strong>{project?.title ?? "本地项目"}</strong>
          <small role="status">{busy ? "正在载入…" : store.conflict ? "版本冲突" : saving || dirty ? "尚未保存" :
            project ? "已保存 · 修订 " + project.revision : "新建项目以保存草稿"}</small>
        </div>
        <div className="row">
          <input aria-label="项目名称" placeholder="项目名称" maxLength={100}
            value={title} onChange={e => setTitle(e.target.value)} />
          <button className="primary" disabled={!title.trim() || inFlight || busy || saving || (dirty && !failure)}
            onClick={() => void select({ op: "create", title, ...(project && !failure ? { name: "", draft: "" } : fields) })
              .then(() => { setTitle(""); setConfirmDiscard(false); })}>{(dirty || store.conflict) && failure ? "另存为新项目" : "新建项目"}</button>
        </div>
        <div className="row">
          <select aria-label="打开项目" disabled={inFlight || locked || (!project && !!(name || draft))} value=""
            onChange={e => void select({ op: "open", id: e.target.value })}>
            <option value="" disabled>打开项目（{store.entries.length}）</option>
            {recent.length > 0 && <optgroup label="最近项目">{options(recent)}</optgroup>}
            {others.length > 0 && <optgroup label="全部其他项目">{options(others)}</optgroup>}
          </select>
          <button disabled={inFlight || locked || !project || !project.can_undo}
            onClick={() => project && void select({ op: "undo", id: project.id, revision: project.revision })}>
            撤销上次保存</button>
        </div>
        {project && <div className="tools shortcuts" aria-label="项目快捷操作" role="group">
          <button disabled={busy || inFlight} onClick={() => navigate("experiment")}>继续实验</button>
          <button disabled={locked || inFlight} onClick={() => navigate("import-data")}>快捷导入</button>
          <button disabled={locked || inFlight} onClick={() => navigate("saved-results")}>查看分析历史</button>
          <button disabled={locked || inFlight} onClick={() => navigate("papers")}>报告与论文</button>
          <button disabled={locked || inFlight} onClick={() => navigate("omics")}>组学分析</button>
        </div>}
        {store.difference && !locked && <p className="design-diff">设计变更 · {store.difference}。已保存的分析与图形保留原始数据。</p>}
        {store.syncNote && !store.conflict && <small aria-live="polite">{store.syncNote}</small>}
        {(failure || store.conflict) && <div role="alert">{failure}
          {store.conflict ? <>
            <p>磁盘修订 {store.conflict}。输入新项目名称可另存草稿，原项目保持不变。</p>
            {confirmDiscard ? <>
              <button disabled={busy || inFlight} onClick={() => { setConfirmDiscard(false); void store.discard(); }}>
                确认放弃本地草稿</button>
              <button disabled={busy} onClick={() => setConfirmDiscard(false)}>取消</button>
            </> : <button disabled={busy} onClick={() => setConfirmDiscard(true)}>放弃草稿并刷新</button>}
          </> : dirty && <button onClick={store.resume}>重试保存</button>}
        </div>}
      </section>}
      {project && !assistant && <nav className="plate-nav" aria-label="排板流程">
        {["实验分组","配液参数","Agent 排板","孔位调整","用量与清单"].map((label,i) =>
          <button key={label} onClick={() => {
            const node = document.querySelector([".overrides",".mix-fields","#planner","#board",".mix-summary"][i]);
            if (node instanceof HTMLDetailsElement) node.open=true;
            node?.scrollIntoView({block:"start"});
          }}>{i+1} · {label}</button>)}
      </nav>}
      <div className={assistant && wide ? "wide-workspace" : assistant && project && panel ? "split-workspace" : project && !assistant ? "plate-studio" : ""}>
      {assistant ? <section hidden={wide}>
        <Bot className="symbol" />
        <h1>研究助手</h1>
        <p>{project ? "仅在确认发送后才会向所选服务提交问题。" : "尚未连接模型。请先新建或打开项目。"}</p>
        <label htmlFor="prompt">问题草稿</label>
        <textarea id="prompt" disabled={busy || inFlight} maxLength={10000} rows={4} value={draft} onChange={e => edit({ ...fields, draft: e.target.value })} />
        {planner}
        <small>当前实验 · {name.trim() || "未命名"}</small>
        {project && <button disabled={locked || inFlight} onClick={() => {
          window.dispatchEvent(new Event("endo:draft")); navigate("papers");
        }}>根据问题准备报告或论文</button>}
        {project && <Assistant key={project.id} id={project.id} revision={project.revision} prompt={draft}
          busy={inFlight} wait={setInFlight} locked={locked} panel={panel} toggle={() => showPanel(!panel)} enlarge={() => navigate("restore")}
          workbench={() => navigate("experiment")} />}
      </section> : <section>
        <NotebookPen className="symbol" />
        <h1>实验工作台</h1>
        <p>{project ? "实验名称和问题草稿自动保存在本机。" : "当前草稿尚未关联项目，关闭窗口后将清空。"}</p>
        <label htmlFor="experiment">实验名称</label>
        <input disabled={busy || inFlight} id="experiment" placeholder="例如：代谢研究预实验" maxLength={100}
          value={name} onChange={e => edit({ ...fields, name: e.target.value })} />
        {project && fields.design && <DesignEditor design={fields.design} disabled={busy || inFlight}
          roster={dirty || saving ? undefined : project.roster}
          change={design => edit({ ...fields, design })} />}
        <button className="primary" disabled={inFlight} onClick={() => setAssistant(true)}>前往研究助手 <ArrowRight /></button>
      </section>}
      <div hidden={assistant && !panel}>
      {assistant && wide && <button className="primary" id="restore" onClick={() => navigate("enlarge")}>返回对话</button>}
      {!assistant && planner}
      {project && project.design && <div id="board" hidden={dirty || saving}>
        <PlateEditor key={project.id} project={project} design={project.design} disabled={locked || inFlight}
          act={action => void select({ ...action, id: project.id, revision: project.revision })} />
      </div>}
      {project && fields.design && <div>
        <Manuscripts key={"papers-" + project.id} id={project.id} revision={project.revision}
          disabled={locked || inFlight} assistant={assistant} prompt={draft} />
        <Omics key={"omics-" + project.id} id={project.id} revision={project.revision} disabled={locked || inFlight} />
        <Qpcr key={project.id} id={project.id} revision={project.revision} design={fields.design}
          roster={project.roster} pending={locked || inFlight} disabled={busy || inFlight} change={design => edit({ ...fields, design })} />
      </div>}

      </div>
      </div>
    </main>
  </>;
}

createRoot(document.getElementById("root")!).render(<App />);
