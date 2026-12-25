import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { ArrowRight, Bot, FlaskConical, LayoutGrid, NotebookPen, ShieldCheck } from "lucide-react";
import "./style.css";

function App() {
  const [assistant, setAssistant] = useState(false);
  const [name, setName] = useState("");
  const [draft, setDraft] = useState("");
  const [error, setError] = useState(false);

  useEffect(() => {
    if (isTauri()) void invoke("frontend_ready").catch(() => setError(true));
  }, []);

  return <>
    <header>
      <strong><FlaskConical /> EndoResearch</strong>
      <nav aria-label="工作模式">
        <button aria-pressed={!assistant} onClick={() => setAssistant(false)}><LayoutGrid />普通模式</button>
        <button aria-pressed={assistant} onClick={() => setAssistant(true)}><Bot />Agent 模式</button>
      </nav>
      <span><ShieldCheck /> 本地离线</span>
    </header>
    <main>
      {error && <p role="alert">桌面连接失败，请重新启动应用。</p>}
      {assistant ? <section>
        <Bot className="symbol" />
        <h1>研究助手</h1>
        <p>尚未连接模型。输入仅暂存在当前窗口，不会发送。</p>
        <label htmlFor="prompt">问题草稿</label>
        <textarea id="prompt" rows={4} value={draft} onChange={e => setDraft(e.target.value)} />
        <small>当前实验 · {name.trim() || "未命名"}</small>
      </section> : <section>
        <NotebookPen className="symbol" />
        <h1>实验工作台</h1>
        <p>为实验起个名字，切换模式时可以继续编辑。关闭窗口后草稿将清空。</p>
        <label htmlFor="experiment">实验名称</label>
        <input id="experiment" placeholder="例如：代谢研究预实验" maxLength={100}
          value={name} onChange={e => setName(e.target.value)} />
        <button className="primary" onClick={() => setAssistant(true)}>前往研究助手 <ArrowRight /></button>
      </section>}
    </main>
  </>;
}

createRoot(document.getElementById("root")!).render(<App />);
