import { MixSummary } from "./Mix";
import { useState } from "react";
import { LockKeyhole, UnlockKeyhole, Undo2, ArrowLeftRight, Scan, Columns2 } from "lucide-react";
import type { Design, Roster } from "./DesignEditor";
import "./PlateEditor.css";

const modes = { balanced: "均衡", sequential: "顺序", random: "随机" };
type Mode = keyof typeof modes;
type Batch = { action: "lock" | "unlock" | "swap" | "assign"; sources: number[]; targets?: number[] };
export type Layout = {
  rows: number; cols: number; mode: Mode; locked: number[];
  wells: ([string, number] | null)[];
};
export type PlateAction =
  | { op: "plate.arrange"; mode: Mode; reset?: boolean }
  | { op: "plate.lock"; source: number }
  | { op: "plate.batch"; batch: Batch }
  | { op: "plate.swap"; source: number; target: number };

type Props = {
  project: { id: string; revision: number; layout: Layout | null; roster: Roster; can_undo: boolean };
  design: Design;
  disabled: boolean;
  act: (action: PlateAction | { op: "undo" }) => void;
};

export const colors = ["#b6e7de", "#d4defd", "#ffdfab", "#e8d3f9", "#fecdd3", "#cae8ad"];
const empty = { revision: -1, picks: [] as number[], origin: [] as number[] };
const addUnique = (a: number[], b: number[]) => Array.from(new Set([...a, ...b]));
const sequence = (n: number) => Array.from({ length: n }, (_, i) => i);

export function PlateEditor({ project, design, disabled, act }: Props) {
  const { layout, roster, revision } = project;
  const storage = "endo.plate." + project.id;
  const [selected, select] = useState(() => Number(localStorage.getItem(storage + ".well")) || 0);
  const [source, setSource] = useState<{ index: number; revision: number }>();
  const [zoom, setZoom] = useState(92);
  const [drag, setDrag] = useState<number>();
  const [bulk, setBulk] = useState(false);
  const [selection, setSelection] = useState(empty);
  const [box, setBox] = useState<{ from: number; to: number; revision: number }>();
  const [compare, setCompare] = useState(false);
  const [other, setOther] = useState(1);
  if (roster.errors.length) return null;
  if (!layout) return <section className="plates">
    <h2>培养板需要重新排布</h2>
    <p>板型或样本已变化。重新排板会清除原来的位置和锁孔，也可以撤销设计修改。</p>
    <button className="primary" disabled={disabled} onClick={() =>
      act({ op: "plate.arrange", mode: "balanced", reset: true })}>确认重新排板</button>
  </section>;

  const { rows, cols, wells, locked } = layout;
  const size = rows * cols;
  const count = wells.length / size;
  const plateOf = (i: number) => Math.floor(i / size);
  const rowOf = (i: number) => Math.floor(i % size / cols);
  const reserved = (i: number) => !!design.plan?.edge &&
    (rowOf(i) === 0 || rowOf(i) === rows - 1 || i % cols === 0 || i % cols === cols - 1);
  const raw = Number.isInteger(selected) && selected >= 0 && selected < wells.length ? selected : 0;
  const active = reserved(raw) ? plateOf(raw) * size + cols + 1 : raw;
  const current = plateOf(active);
  const dual = compare && count > 1;
  const next = other < count && other !== current ? other : (current + 1) % count;
  const start = source?.revision === revision ? source.index : undefined;
  const { picks, origin } = selection.revision === revision ? selection : empty;
  const lockedSet = new Set(locked);
  const samples = new Map(roster.samples.map(s => [s.id, s]));
  const groups = new Map(design.groups.map((g, index) => [g.id, { ...g, index }]));
  function describe(index: number) {
    const coord = String.fromCharCode(65 + rowOf(index)) + (index % cols + 1);
    const address = "板 " + (plateOf(index) + 1) + " · " + coord;
    const item = wells[index];
    const sample = item && samples.get(item[0]);
    const group = sample && groups.get(sample.group_id);
    const label = group && sample ? (group.prefix || "G" + (group.index + 1)) + "-" + sample.index :
      reserved(index) ? "预留" : "空孔";
    const dose = group ? group.concentration + " " + group.unit : "";
    const fixed = lockedSet.has(index);
    const detail = [address, label, group?.label, dose, item && "重复 " + item[1], fixed && "已锁定"]
      .filter(Boolean).join(" · ");
    return { coord, label, dose, detail, fixed, group, item, address };
  }
  function focus(index: number) {
    if (dual && plateOf(index) === next) setOther(current);
    select(index);
    localStorage.setItem(storage, String(plateOf(index)));
    localStorage.setItem(storage + ".well", String(index));
  }
  function swap(from: number, to: number) {
    if (disabled || from === to || lockedSet.has(from) || lockedSet.has(to) || reserved(from) || reserved(to)) return;
    setSource(undefined);
    focus(to);
    act({ op: "plate.swap", source: from, target: to });
  }
  function choose(indices: number[]) {
    setSelection({ revision, origin, picks: indices.filter(i => !reserved(i)) });
  }
  function toggle(indices: number[]) {
    const usable = indices.filter(i => !reserved(i));
    const incoming = new Set(usable);
    choose(usable.every(i => picked.has(i)) ? picks.filter(i => !incoming.has(i)) : addUnique(picks, usable));
  }
  function rectangle(from: number, to: number) {
    const a = Math.min(rowOf(from),rowOf(to)), b = Math.max(rowOf(from),rowOf(to));
    const left = Math.min(from % cols,to % cols), right = Math.max(from % cols,to % cols);
    return sequence(size).filter(i => rowOf(i) >= a && rowOf(i) <= b && i % cols >= left && i % cols <= right)
      .map(i => i + plateOf(from) * size).filter(i => !reserved(i));
  }
  const info = describe(active);
  const picked = new Set(picks);
  const original = new Set(origin);
  const marking = new Set(box?.revision === revision ? rectangle(box.from, box.to) : []);
  const canMove = picks.length > 0 && !picks.some(i => lockedSet.has(i));
  const paired = canMove && picks.length === origin.length;
  function batch(action: Batch["action"]) {
    const move = action === "swap" || action === "assign";
    act({ op: "plate.batch", batch: move ? { action, sources: origin, targets: picks } : { action, sources: picks } });
  }
  function board(page: number) {
    const indices = sequence(size).map(i => i + page * size);
    const cell = dual ? Math.round(zoom * .78) : zoom;
    return <div className="culture-board" key={page}>
      <div className="culture-caption">
        <b>第 {page + 1} 板</b>
        <small>{indices.filter(i => wells[i]).length} / {indices.filter(i => !reserved(i)).length} 个可用孔已分配</small>
        {bulk && <button disabled={disabled} onClick={() => toggle(indices)}>全选本板</button>}
      </div>
      <div className="plate-scroll">
        <div className="well-grid" style={{ gridTemplateColumns: "repeat(" + cols + ", " + cell + "px)" }}
          onPointerLeave={() => setBox(undefined)}>
          {indices.map(i => {
            const well = describe(i);
            const movable = !bulk && !well.fixed && !reserved(i);
            return <button key={i} className={"well" + (reserved(i) ? " reserved" : "") +
              (original.has(i) ? " from" : "") + (marking.has(i) ? " marking" : "")}
              aria-label={well.detail} title={well.detail} aria-pressed={bulk ? picked.has(i) : active === i}
              disabled={disabled || reserved(i)} draggable={movable}
              onDragStart={e => { e.dataTransfer.setData("text/plain", String(i)); setDrag(i); }}
              onDragEnd={() => setDrag(undefined)}
              onDragOver={e => { if (drag !== undefined && movable) e.preventDefault(); }}
              onDrop={e => { e.preventDefault(); if (drag !== undefined && movable) swap(drag, i); setDrag(undefined); }}
              onPointerDown={e => { if (bulk && !e.shiftKey && e.button === 0) setBox({ from: i, to: i, revision }); }}
              onPointerEnter={e => { if (box && e.buttons === 1 && plateOf(box.from) === page) setBox({ ...box, to: i }); }}
              onPointerUp={() => {
                if (box?.revision === revision && box.from !== i && plateOf(box.from) === page) {
                  toggle(rectangle(box.from, i)); focus(i);
                }
                setBox(undefined);
              }}
              onPointerCancel={() => setBox(undefined)}
              onClick={e => {
                if (bulk) toggle(e.shiftKey && current === page ? rectangle(active, i) : [i]);
                focus(i);
              }}>
              <svg viewBox="0 0 100 100" aria-hidden="true">
                <circle cx="50" cy="50" r="46" stroke={well.fixed ? "#192f41" : "#b5c9d1"}
                  strokeWidth={well.fixed ? 3 : 1} fill={well.group ? colors[well.group.index % colors.length] : "white"} />
                <text x="50" y="29">{well.coord}{well.fixed ? " 锁" : ""}</text>
                <text x="50" y="54" fontWeight="bold">{well.label.length > 10 ? well.label.slice(0, 8)+"…" : well.label}</text>
                <text x="50" y="75">{well.dose.length <= 10 ? well.dose : "见详情"}</text>
              </svg>
            </button>;
          })}
        </div>
      </div>
      {bulk && <div className="culture-range">
        <b>整行</b>{sequence(rows).map(r =>
          <button key={r} disabled={disabled} aria-label={`板 ${page+1} 选第 ${String.fromCharCode(65+r)} 行`}
            onClick={() => toggle(indices.filter(i => rowOf(i) === r))}>{String.fromCharCode(65 + r)}</button>)}
        <b>整列</b>{sequence(cols).map(c =>
          <button key={c} disabled={disabled} aria-label={`板 ${page+1} 选第 ${c+1} 列`}
            onClick={() => toggle(indices.filter(i => i % cols === c))}>{c + 1}</button>)}
      </div>}
    </div>;
  }

  return <section className="plates culture" aria-label="培养板">
    <div className="row">
      <h2>培养板</h2>
      <small>{modes[layout.mode]}排板 · {locked.length} 个锁孔</small>
    </div>
    <div className="tools">
      <select aria-label="切换培养板" value={current} onChange={e => focus(Number(e.target.value) * size + (design.plan?.edge ? cols + 1 : 0))}>
        {sequence(count).map(i => <option key={i} value={i}>第 {i + 1} 板</option>)}
      </select>
      {(Object.keys(modes) as Mode[]).map(mode =>
        <button key={mode} disabled={disabled} aria-pressed={layout.mode === mode}
          onClick={() => act({ op: "plate.arrange", mode })}>{modes[mode]}排板</button>)}
      <button disabled={disabled || !project.can_undo} onClick={() => act({ op: "undo" })}>
        <Undo2 />撤销上次操作</button>
      <button aria-pressed={dual} disabled={count < 2} onClick={() => setCompare(!dual)}><Columns2/>对比双板</button>
      {dual && <select aria-label="对比培养板" value={next} onChange={e => setOther(Number(e.target.value))}>
        {sequence(count).filter(i => i !== current).map(i => <option key={i} value={i}>第 {i+1} 板</option>)}
      </select>}
    </div>
    <div className="legend">{design.groups.map((g, i) =>
      <span key={g.id}><i style={{ background: colors[i % colors.length] }} />{g.prefix || "G"+(i+1)} {g.label}</span>)}</div>
    <div className="tools culture-options">
      <button aria-pressed={bulk} onClick={() => { setBulk(!bulk); setSelection(empty); setSource(undefined); setBox(undefined); }}>
        <Scan/>批量选择</button>
      <label>缩放 <input type="range" aria-label="孔板缩放" min="60" max="160" step="4"
        value={zoom} onChange={e => setZoom(Number(e.target.value))} /></label>
      {layout.mode === "random" && <small>种子 {design.plan?.seed ?? 42}</small>}
      {design.plan?.edge && <small>外圈预留 · 不可分配</small>}
    </div>
    <div className={"culture-stage"+(dual ? " compare" : "")}>
      <div className="culture-trays">{(dual ? [current, next].sort((a,b) => a-b) : [current]).map(board)}</div>
      <aside className="culture-details">
        <div className="well-info" aria-live="polite">
          <b>{info.detail}</b>
          {info.item && <div>样本 ID <code>{info.item[0]}</code></div>}
          {start !== undefined && <div>交换起点为 {describe(start).address}，可切换培养板选择目标孔。</div>}
        </div>
        {bulk ? <>
          <strong>{origin.length ? "目标孔" : "已选"} {picks.length} 孔</strong>
          <small>点击多选或拖动框选，按 Shift 点击可扩展矩形。选择顺序即配对顺序。</small>
          <div className="tools">
            <button disabled={!picks.length} onClick={() => choose([])}>清空选择</button>
            {origin.length === 0 ? <>
              <button disabled={disabled || !picks.length} onClick={() => batch("lock")}>批量锁定</button>
              <button disabled={disabled || !picks.length} onClick={() => batch("unlock")}>批量解锁</button>
              <button disabled={disabled || !canMove} onClick={() => setSelection({ revision, picks: [], origin: picks })}>
                设为批量起点</button>
            </> : <>
              <button disabled={disabled || !paired || picks.some(i => original.has(i))} onClick={() => batch("swap")}>批量交换</button>
              <button disabled={disabled || !paired || origin.some(i => !wells[i])} onClick={() => batch("assign")}>分配到目标孔</button>
              <button onClick={() => setSelection(empty)}>取消批量操作</button>
            </>}
          </div>
          {origin.length > 0 && <small>已暂存 {origin.length} 个起点，选择等量目标，可跨板。交换要求两组不重叠。分配可重叠，被替换的内容按序回填腾出的孔。</small>}
          {!!picks.length && !canMove && <small>选区含锁孔，解锁后才能移动。</small>}
          <ol className="culture-pairs">{(origin.length ? origin : picks).map((i, j) =>
            <li key={i}>{describe(i).address} · {describe(i).label}
              {origin.length > 0 && (picks[j] === undefined ? " → 待选" : " → " + describe(picks[j]).address)}</li>)}</ol>
        </> : <>
          <div className="tools">
            <button disabled={disabled || reserved(active)} onClick={() => act({ op: "plate.lock", source: active })}>
              {info.fixed ? <UnlockKeyhole/> : <LockKeyhole/>}{info.fixed ? "解锁" : "锁定"}选中孔</button>
            {start === undefined ? <button disabled={disabled || info.fixed || reserved(active)}
              onClick={() => setSource({ index: active, revision })}>
              <ArrowLeftRight/>设为交换起点</button> : <>
              <button disabled={disabled || start === active || info.fixed || reserved(active)}
                onClick={() => swap(start, active)}>确认交换</button>
              <button onClick={() => setSource(undefined)}>取消交换</button>
            </>}
          </div>
          <small>拖放交换位置，或先选起点再跨板交换。锁孔在重新排板时保留位置，空孔也能锁定。</small>
        </>}
      </aside>
    </div>
    {!disabled && <MixSummary id={project.id} revision={revision} plate={current + 1} mix={design.mix} />}
  </section>;
}
