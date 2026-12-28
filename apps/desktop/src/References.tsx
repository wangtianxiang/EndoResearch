import { useState } from "react";
import { call } from "./service";

type Citation = {title:string; DOI?:string; PMID?:string; abstract?:string; is_oa?:boolean;
  author?:{family?:string;given?:string;literal?:string}[]; issued?:{"date-parts"?:number[][]}};
export type Entry = {record:Citation; locator:string; status:string};
export const defaults = {
  journal:"", guide:"", checked:"", font:"Calibri", size:11, spacing:1.5, style:"numeric",
  max_words:0, max_abstract:0, max_figures:0, max_tables:0, max_refs:0, required:""
};
export type Profile = typeof defaults;
const journals = ["Diabetes","Diabetes Care","Diabetologia","The Journal of Clinical Endocrinology & Metabolism",
  "Endocrinology","Metabolism","Molecular Metabolism","Cell Metabolism","Frontiers in Endocrinology",
  "International Journal of Obesity"];
const limits = {max_words:"全文字数",max_abstract:"摘要字数",max_figures:"图数",max_tables:"表数",max_refs:"文献数"};
const databases:Record<string,string> = {pubmed:"PubMed",europepmc:"Europe PMC",crossref:"Crossref",
  openalex:"OpenAlex",zotero:"Zotero 公开用户库",unpaywall:"Unpaywall",verify:"核对 DOI 或 PMID"};
type Props = {sources:{document_id:string;version:number;title:string}[]; address:{id:string;revision:number}; library:Entry[]; update:(v:Entry[])=>void;
  profile?:Profile; setProfile:(v:Profile)=>void; insert:(v:string)=>void; locked:boolean;
  run:(fn:()=>Promise<void>)=>Promise<void>};

function Title({item}:{item:Citation}) {
  return <div style={{overflowWrap:"anywhere"}}><strong>{item.title}</strong>
    <small>{item.author?.slice(0,3).map(a=>a.family||a.literal||a.given).join(", ")} {item.issued?.["date-parts"]?.[0]?.[0]}
      {item.DOI && " · DOI "+item.DOI}{item.PMID && " · PMID "+item.PMID}
      {typeof item.is_oa==="boolean" && (item.is_oa?" · 开放获取":" · 未标为开放获取")}</small>
    {item.abstract && <details><summary>查看摘要</summary><p>{item.abstract}</p></details>}</div>;
}

export function References({sources,address,library,update,profile,setProfile,insert,locked,run}:Props) {
  const [encoding,format]=useState("csl");
  const [results,preview]=useState<Citation[]>();
  const [database,source]=useState("pubmed");
  const [query,ask]=useState("");
  const [approval,consent]=useState("");
  const ticket=JSON.stringify([address,database,query]);
  const [noTemplate,missing]=useState(false);
  const p=profile||defaults;
  const patch=(changes:Partial<Profile>)=>setProfile({...p,...changes});
  const change=(i:number,delta:Partial<Entry>)=>update(library.map((e,j)=>i===j?{...e,...delta}:e));
  async function lookup() {
    consent(""); preview(undefined);
    const req={...address,consent:approval===ticket};
    if(database==="verify") preview([(await call<{metadata:Citation}>({...req,op:"reference.verify",identifier:query})).metadata]);
    else preview((await call<{matches:Citation[]}>({...req,op:"reference.search",database,query})).matches);
  }
  async function read(file:File) {
    preview(undefined);
    if(file.size>1024**2) throw new Error();
    const bibliography=new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer());
    preview((await call<{records:Citation[]}>({...address,op:"reference.parse",encoding,bibliography})).records);
  }
  return <>
    <details><summary>文献库与引文 · {library.length} 条</summary>
      <p>按加入顺序编号。请核对题名和作者再保存，已保存的题录不可删除或替换。修改后点“保存新版本”。</p>
      <div className="parameters">
        <label>题录格式<select value={encoding} onChange={e=>format(e.target.value)}>
          <option value="csl">CSL JSON</option><option value="ris">RIS</option>
          <option value="bibtex">BibTeX</option><option value="endnote">EndNote XML</option></select></label>
        <label>本地导入题录（UTF-8，最多 1 MiB）<input type="file" onChange={e=>{
          const f=e.target.files?.[0]; if(f) void run(()=>read(f)); e.target.value="";
        }}/></label>
      </div>
      <details><summary>联网检索与标识符核对</summary>
        <label>文献服务<select value={database} onChange={e=>{source(e.target.value);ask("");consent("");preview(undefined);}}>
          {Object.entries(databases).map(([v,t])=><option key={v} value={v}>{t}</option>)}</select></label>
        <label>{database==="verify"?"DOI 或 PMID":database==="zotero"?"公开用户数字 ID":database==="unpaywall"?"DOI 空格 联系邮箱":"检索词"}
          <input maxLength={256} value={query} onChange={e=>{ask(e.target.value);consent("");preview(undefined);}}/></label>
        <p>将发送给 {database==="verify"?"Crossref（DOI）或 PubMed（PMID）":databases[database]}。请勿填写患者信息。</p>
        {database==="openalex" && <small>如已在 Windows 凭据管理器设置 EndoResearch/openalex，将同时向 OpenAlex 提交该服务的访问凭据。请勿在检索词中输入密钥。</small>}
        <pre>{query}</pre>
        <label className="check"><input type="checkbox" checked={ticket===approval} onChange={e=>consent(e.target.checked?ticket:"")}/>同意本次发送以上查询</label>
        <button disabled={!query.trim()||ticket!==approval} onClick={()=>run(lookup)}>发送查询</button>
      </details>
      {results && <h4>题录预览 · {results.length} 条</h4>}
      {results?.length===0 && <p>没有找到可用题录。请核对查询、检查公开库权限或手动选择其他数据库。</p>}
      {results?.map((r,i)=>{
        const added=library.some(({record:a})=>(a.DOI && a.DOI.toLowerCase()===r.DOI?.toLowerCase())||
          (a.PMID && a.PMID===r.PMID)||a.title===r.title);
        return <div key={i}><Title item={r}/><button disabled={added||library.length>=250}
          onClick={()=>update([...library,{record:r,locator:"",status:"unverified"}])}>{added?"已有同名或同编号题录":"加入文献库"}</button></div>;
      })}
      {library.map((entry,i)=><fieldset key={i}>
        <legend>文献 {i+1}</legend><Title item={entry.record}/>
        <label>作者核对状态<select value={entry.status} onChange={e=>change(i,{status:e.target.value})}>
          <option value="unverified">未核对</option><option value="metadata">已核题录</option>
          <option value="abstract">已读摘要</option><option value="fulltext">已核原文（需填写位置）</option></select></label>
        <label>支持位置与论点<input maxLength={500} value={entry.locator} onChange={e=>change(i,{locator:e.target.value})}/></label>
        <button disabled={locked} onClick={()=>insert("[[ref:"+(i+1)+"]]")}>插入引文到本节末尾</button>
      </fieldset>)}
    </details>
    <details><summary>投稿模板与格式检查</summary>
      <p>期刊名称仅供选择。请按最新作者指南填写，0 表示不检查。保存后点“核对证据”查看提示。</p>
      <label>从已保存文档复用模板<select value="" onChange={async e=>{
        const [document_id,version]=e.target.value.split(":");
        missing(false); if(document_id) await run(async()=>{
          const {document}=await call<{document:{profile?:Profile}}>({...address,op:"document.get",document_id,version:Number(version)});
          if(document.profile) setProfile(document.profile); else missing(true);
        });
      }}><option value="">选择模板来源</option>
      {sources.map(d=><option key={d.document_id+":"+d.version} value={d.document_id+":"+d.version}>{d.title} · v{d.version}</option>)}</select></label>
      {noTemplate && <small>此版本未设置模板，请选择其他版本。</small>}
      <label>目标期刊<input list="journals" value={p.journal} onChange={e=>patch({journal:e.target.value})}/></label>
      <datalist id="journals">{journals.map(j=><option key={j} value={j}/>)}</datalist>
      <label>作者指南网址<input placeholder="https://" value={p.guide} onChange={e=>patch({guide:e.target.value})}/></label>
      <label>指南核对日期<input type="date" value={p.checked} onChange={e=>patch({checked:e.target.value})}/></label>
      <div className="parameters">
        <label>Word 西文字体<select value={p.font} onChange={e=>patch({font:e.target.value})}>
          {["Arial","Calibri","Times New Roman"].map(f=><option key={f}>{f}</option>)}</select></label>
        <label>正文字号<select value={p.size} onChange={e=>patch({size:+e.target.value})}>
          {[10,11,12].map(v=><option key={v}>{v}</option>)}</select></label>
        <label>行距<select value={p.spacing} onChange={e=>patch({spacing:+e.target.value})}>
          {[1,1.5,2].map(v=><option key={v}>{v}</option>)}</select></label>
        <label>引文格式<select value={p.style} onChange={e=>patch({style:e.target.value})}>
          <option value="numeric">顺序编号</option><option value="author-year">作者与年份</option></select></label>
        {Object.entries(limits).map(([k,name])=><label key={k}>{name}上限<input type="number" min={0} max={1000000}
          value={p[k as keyof Profile]} onChange={e=>patch({[k]:Number(e.target.value)})}/></label>)}
      </div>
      <label>必需章节（逗号分隔）<input value={p.required} placeholder="伦理声明,作者贡献,利益冲突,基金,数据可用性,AI 使用声明"
        onChange={e=>patch({required:e.target.value})}/></label>
    </details>
  </>;
}
