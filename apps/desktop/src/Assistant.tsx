import { useEffect, useState, useRef } from "react";
import { call, ServiceError } from "./service";

type Message = { thread: string; message_id: string; prompt: string; reply: string; object: string;
  revision: number; provider: string };
type Payload = { project_id: string; tool: string } & Record<string, unknown>;
type Proposal = { payload: Payload; label: string; revision: number; prompt: string };
type Result = { revision: number; wells: ([string, number] | null)[];
  data: { runs: { run_id: string }[]; figures: { figure_id: string; version: number;
    spec: Record<string, unknown> }[]; samples: unknown[]; version: number } };

export function Assistant({ id, revision, prompt, locked, workbench, panel, toggle, enlarge, busy, wait }: {
  id: string; revision: number; prompt: string; locked: boolean; workbench: () => void;
  busy: boolean; wait: (active: boolean) => void;
  enlarge: () => void;
  panel: boolean; toggle: () => void;
}) {
  const [provider, pick] = useState("offline");
  const [scope, share] = useState("none");
  const [consent, review] = useState("");
  const [pending, sending] = useState("");
  const current = useRef("");
  const [messages, history] = useState<Message[]>([]);
  const [thread, choose] = useState(() => crypto.randomUUID() as string);
  const [proposal, propose] = useState<Proposal>();
  const [task, select] = useState("plate_get");
  const [plate, number] = useState("plate01");
  const [source, from] = useState("A1");
  const [target, to] = useState("B2");
  const [progress, note] = useState("");
  const [loading, setLoading] = useState(true);
  const ticket = JSON.stringify([id, thread, provider, scope, revision, prompt]);
  useEffect(() => { review(""); }, [ticket]);
  function switchThread(next: string) {
    review("");
    note("");
    choose(next);
  }
  useEffect(() => {
    let active = true;
    call<{ messages: Message[] }>({ op: "assistant.history", id }).then(r => {
      if (!active) return;
      history(r.messages);
      if (r.messages.length) choose(r.messages[r.messages.length - 1].thread);
    }).catch(() => { if (active) note("读取会话失败。"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [id]);
  const threads = Array.from(new Set([...messages.map(m => m.thread), thread]));
  const invoke = (payload: Payload, approved = false) =>
    call<Result>({ op: "assistant.tool", id, payload, approved });

  async function record(reply: string, object: string, version: number, text: string, source = "离线模拟") {
    const message_id = crypto.randomUUID();
    const message = { thread, prompt: text, reply, object, revision: version, provider: source };
    await call({ op: "assistant.note", id, message_id, message });
    history(old => [...old, { ...message, message_id }]);
    note("");
  }
  async function cancel() {
    const message_id = current.current;
    current.current = "";
    note("正在取消，已发送的内容无法撤回。");
    try { await call({ op: "assistant.cancel", id, message_id }); }
    catch { note("取消请求未送达，已停止接收回复。"); }
  }

  async function send() {
    const message_id = crypto.randomUUID();
    current.current = message_id;
    sending(message_id);
    review("");
    wait(true);
    note("等待模型回复…");
    try {
      const result = await call<{ reply: string; object: string }>({ op: "assistant.model",
        id, revision, provider, scope_model: scope, prompt, message_id, consent: consent === ticket });
      if (current.current === message_id) {
        sending("");
        note("正在保存回复…");
        await record(result.reply, result.object, revision, prompt, provider);
      }
    } catch (e) {
      note(e instanceof ServiceError && e.detail ? e.detail : "请求未完成，请检查连接。");
    } finally {
      if (!current.current) note("已停止接收，已发送的内容无法撤回。");
      current.current = "";
      sending("");
      wait(false);
    }
  }

  async function plan() {
    wait(true);
    note("正在读取项目…");
    try {
      const base = { project_id: id, tool: task };
      const input = prompt || task;
      if (task === "sample_list") {
        const r = await invoke(base);
        await record("独立样本数 " + r.data.samples.length, "样本清单", r.revision, input);
      } else if (task === "plate_get") {
        const r = await invoke({ ...base, object_id: plate });
        await record("首孔 A1 · " + (r.wells[0]?.[0] ?? "空孔"), plate, r.revision, input);
      } else {
        const write = { ...base, request_id: crypto.randomUUID(), expected_revision: revision };
        if (task === "figure_update") {
          const runs = await invoke({ ...base, tool: "analysis_list", expected_revision: revision });
          const run_id = runs.data.runs[0]?.run_id;
          if (!run_id) throw Error();
          const r = await invoke({ ...base, tool: "figure_list", run_id, expected_revision: revision });
          const fig = r.data.figures[0];
          if (!fig) throw Error();
          propose({ payload: { ...write, run_id, ...fig, spec: { ...fig.spec, color: "#2666c9" } },
            label: "图形 " + fig.figure_id + " v" + fig.version + " 改蓝色", revision, prompt: input });
        } else {
          propose({ payload: { ...write, object_id: plate, args: { mode: "swap", from: source, to: target } },
            label: plate + " · " + source + " ↔ " + target, revision, prompt: input });
        }
        note("");
      }
    } catch { note("请检查板号、版本或最新分析是否已保存图形。"); }
    finally { wait(false); }
  }
  async function approve(p: Proposal) {
    wait(true);
    note("正在提交…");
    try {
      const r = await invoke(p.payload, true);
      await record("已执行 " + p.label, p.label, r.revision, p.prompt);
      if (p.payload.tool === "figure_update") window.dispatchEvent(new Event("endo:figures"));
      propose(undefined);
      window.dispatchEvent(new Event("focus"));
    } catch (e) {
      const state = await call<{ committed: boolean }>({ op: "assistant.status", id,
        message_id: p.payload.request_id }).catch(() => undefined);
      if (state?.committed) {
        note("操作已提交，会话记录可能未保存，请查看最新版本。");
        propose(undefined);
      } else if (!state) note("提交结果未知，重试将沿用同一请求 ID。");
      else note(e instanceof ServiceError ? "未执行 · " + e.message : "未提交，请重试。");
    } finally { wait(false); }
  }
  return <div className="assistant">
    <p aria-live="polite">{provider === "offline" ? "离线模拟 · 不发送数据" :
      (provider === "codex" ? "Codex" : "DeepSeek") + (pending ? " · 请求进行中" : " · 当前无请求")}</p>
    <div className="tools">
      <select aria-label="会话历史" value={thread} disabled={loading || busy || !!proposal} onChange={e => switchThread(e.target.value)}>
        {threads.map((t, i) => <option key={t} value={t}>会话 {i + 1}</option>)}
      </select>
      <button disabled={loading || busy || !!proposal} onClick={() => switchThread(crypto.randomUUID())}>新会话</button>
      <button onClick={toggle}>{panel ? "收起工作区" : "展开工作区"}</button>
      <button id="enlarge" disabled={busy} onClick={enlarge}>放大工作区</button>
      <button disabled={busy} onClick={workbench}>在工作台打开</button>
    </div>
    <div className="conversation">{messages.filter(m => m.thread === thread).map(m =>
      <article key={m.message_id}><b>{m.prompt}</b><p>{m.reply}</p>
        <small>{m.provider} · {m.object} · 修订 {m.revision}{m.revision !== revision && " · 有新版本"}</small>
        {m.revision !== revision && <button disabled={busy || locked} onClick={workbench}>查看当前项目版本</button>}
      </article>)}</div>
    <label>提供方<select aria-label="提供方" disabled={loading || busy || !!proposal} value={provider}
      onChange={e => { pick(e.target.value); review(""); note(""); }}>
      <option value="offline">离线模拟</option><option value="codex">Codex App Server</option>
      <option value="deepseek">DeepSeek</option></select></label>
    {provider !== "offline" ? <div className="design">
      <label>允许发送的项目数据<select value={scope} disabled={busy}
        onChange={e => { share(e.target.value); review(""); }}>
        <option value="none">仅本次问题</option><option value="sample_list">本次问题与独立样本总数</option>
        <option value="project_open">本次问题与培养板总数</option></select></label>
      <p>将向 {provider === "codex" ? "OpenAI" : "DeepSeek"} 发送上方问题全文。不会附加历史或原始文件。
        仅在模型请求时回传所选数量。请勿输入密钥或可识别个人信息。</p>
      <label className="check"><input type="checkbox" disabled={busy || locked || !prompt.trim()}
        checked={ticket === consent} onChange={e => review(e.target.checked ? ticket : "")} />确认本次发送范围</label>
      {pending ? <button onClick={() => void cancel()}>停止请求</button> :
        <button className="primary" disabled={busy || locked || ticket !== consent || !prompt.trim()}
          onClick={() => void send()}>发送本次问题</button>}
    </div> : <fieldset className="design" disabled={loading || busy || !!proposal}>
      <legend>离线模拟 · 选择示例操作</legend>
      <div className="parameters">
        <label>工具<select aria-label="工具" value={task} onChange={e => select(e.target.value)}>
          <option value="plate_get">查看孔板</option><option value="sample_list">查看样本数</option>
          <option value="plate_move">交换孔位</option><option value="figure_update">最新图形改蓝色</option>
        </select></label>
        {task.startsWith("plate") && <label>板 ID<input value={plate} onChange={e => number(e.target.value)} /></label>}
        {task === "plate_move" && <>
          <label>起点孔<input value={source} onChange={e => from(e.target.value.toUpperCase())} /></label>
          <label>终点孔<input value={target} onChange={e => to(e.target.value.toUpperCase())} /></label></>}
      </div>
      <button className="primary" disabled={locked} onClick={() => void plan()}>运行模拟</button>
    </fieldset>}
    {proposal && <div className="roster">待批准 · 修订 {proposal.revision} · {proposal.label}
      <div className="tools">
        <button disabled={busy || locked || proposal.revision !== revision} onClick={() => void approve(proposal)}>批准此操作</button>
        <button disabled={busy} onClick={() => { propose(undefined); note("已取消，未执行。"); }}>取消操作</button>
      </div></div>}
    <small aria-live="polite">{loading ? "正在读取会话…" : progress}</small>
  </div>;
}
