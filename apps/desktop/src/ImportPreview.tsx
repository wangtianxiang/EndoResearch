import { Review, History, type Upload } from "./Review";
import { useRef, useState } from "react";
import { call } from "./service";

const columns = { pair: "配对", batch: "批次", role: "角色", sample: "样本", gene: "基因", ct: "Ct", ct2: "第二复孔 Ct", plate: "板号", well: "孔位", group: "组别" };
type Mapping = Record<string, string>;
type Preview = {
  sha256: string; headers: string[]; mapping: Mapping; errors: string[]; warnings: string[];
  rows: { line: number; column: string; sample: string; gene: string; ct: string;
    plate: string; well: string; group: string; issues: string[] }[];
};

export function ImportPreview({ id, revision, disabled }: { id: string; revision: number; disabled: boolean }) {
  const seen = useRef(new Set<string>());
  const [upload, setUpload] = useState<Upload>();
  const [file, setFile] = useState<File>();
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState("");
  const [duplicate, setDuplicate] = useState(false);
  const [mapping, setMapping] = useState<Mapping>({});
  const [preview, show] = useState<Preview>();
  const [version, setVersion] = useState(0);
  const [limit, setLimit] = useState(100);

  async function read(source: File, fields: Mapping, fresh: boolean) {
    setBusy(true);
    setFailure("");
    if (fresh) {
      setFile(source);
      setDuplicate(false);
      show(undefined);
      setMapping({});
    }
    try {
      if (source.size > 1024 ** 2) throw Error();
      const bytes = new Uint8Array(await source.arrayBuffer());
      let binary = "";
      for (let i = 0; i < bytes.length; i += 8192) {
        binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
      }
      const format = source.name.split(".").pop()?.toLowerCase();
      const payload = { format, content: btoa(binary) };
      setUpload(payload);
      const result = await call<Preview>({ op: "qpcr.import", id, revision,
        file: payload, mapping: fields });
      if (result.errors.length) {
        setFailure(result.errors.join("；"));
        return;
      }
      if (fresh) setDuplicate(seen.current.has(result.sha256));
      seen.current.add(result.sha256);
      setMapping(result.mapping);
      setVersion(revision);
      setLimit(100);
      show(result);
    } catch {
      setFailure("预览失败，请核对文件大小、项目版本后重新选择。");
    } finally {
      setBusy(false);
    }
  }

  const [tick, refresh] = useState(0);
  return <><details id="import-data">
    <summary>CSV / XLSX 导入预览</summary>
    <small>只读预览，尚未复核。请选择 UTF-8 CSV 或 XLSX 第一张表，最大 1 MiB，无公式。</small>
    <input aria-label="选择检测文件" type="file" accept=".csv,.xlsx" disabled={disabled || busy}
      onChange={e => {
        const source = e.target.files?.[0];
        e.target.value = "";
        if (source) void read(source, {}, true);
      }} />
    {file && <p>{file.name}</p>}
    {failure && <div role="alert">{failure}</div>}
    {busy && <p>正在解析文件…</p>}
    {duplicate && <div role="alert">本次会话已预览过相同文件，未追加数据。</div>}
    {preview && file && <fieldset className="design" disabled={busy || disabled}>
      <legend>列映射</legend>
      <div className="parameters">{Object.entries(columns).map(([key, label]) =>
        <label key={key}>{label}列
          <select value={mapping[key] ?? ""} onChange={e => {
            const next = { ...mapping };
            if (e.target.value) next[key] = e.target.value;
            else delete next[key];
            setMapping(next);
            setVersion(0);
          }}>
            <option value="">不映射</option>
            {preview.headers.map(h => <option key={h}>{h}</option>)}
          </select>
        </label>)}</div>
      <button className="primary" onClick={() => void read(file, mapping, false)}>更新预览</button>
      <small>SHA-256 · {preview.sha256}</small>
      {version !== revision || disabled ? <p>列映射或项目已变更，请更新预览。</p> : <>
        {preview.warnings.map(w => <div key={w} role="alert">{w}</div>)}
        {upload && preview.rows.length > 0 && <Review key={preview.sha256} id={id} revision={revision}
          file={upload} mapping={mapping} saved={() => refresh(t => t + 1)} />}
        <strong>{preview.rows.length} 条记录 · {preview.rows.filter(r => r.issues.length).length} 条待检查</strong>
        <div className="samples"><table aria-label="检测数据预览">
          <thead><tr>{["行", "源列", "板", "孔", "组别", "样本", "基因", "Ct", "提示"].map(h => <th key={h}>{h}</th>)}</tr></thead>
          <tbody>{preview.rows.slice(0, limit).map((r, i) => <tr key={i}>
            <td>{r.line}</td><td>{r.column}</td><td>{r.plate}</td><td>{r.well}</td><td>{r.group}</td>
            <td>{r.sample}</td><td>{r.gene}</td><td>{r.ct}</td><td className="issues">{r.issues.join("；")}</td>
          </tr>)}</tbody>
        </table></div>
        {limit < preview.rows.length && <button onClick={() => setLimit(limit + 100)}>显示更多</button>}
      </>}
    </fieldset>}
  </details>
    <History id={id} revision={revision} tick={tick} />
  </>;
}
