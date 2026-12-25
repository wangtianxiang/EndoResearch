import { MixSummary } from "./Mix";
import { useState } from "react";
import { LockKeyhole, UnlockKeyhole, Undo2, ArrowLeftRight } from "lucide-react";
import type { Design, Roster } from "./DesignEditor";

type Mode = "balanced" | "sequential";
export type Layout = {
  rows: number; cols: number; mode: Mode; locked: number[];
  wells: ([string, number] | null)[];
};
export type PlateAction =
  | { op: "plate.arrange"; mode: Mode; reset?: boolean }
  | { op: "plate.lock"; source: number }
  | { op: "plate.swap"; source: number; target: number };

type Props = {
  project: { id: string; revision: number; layout: Layout | null; roster: Roster; can_undo: boolean };
  design: Design;
  disabled: boolean;
  act: (action: PlateAction | { op: "undo" }) => void;
};

const colors = ["#b6e7de", "#d4defd", "#ffdfab", "#e8d3f9", "#fecdd3", "#cae8ad"];

export function PlateEditor({ project, design, disabled, act }: Props) {
  const { layout, roster } = project;
  const key = "endo.plate." + project.id;
  const [page, setPage] = useState(() => Number(localStorage.getItem(key)) || 0);
  const [selected, select] = useState(() => Number(localStorage.getItem(key + ".well")) || 0);
  const [source, setSource] = useState<{ index: number; revision: number }>();
  const [zoom, setZoom] = useState(100);
  const [drag, setDrag] = useState<number>();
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
  const current = page >= 0 && page < count ? page : 0;
  const active = selected >= 0 && selected < wells.length ? selected : 0;
  const start = source?.revision === project.revision ? source.index : undefined;
  const samples = new Map(roster.samples.map(s => [s.id, s]));
  const groups = new Map(design.groups.map((g, index) => [g.id, { ...g, index }]));
  function describe(index: number) {
    const coord = String.fromCharCode(65 + Math.floor(index % size / cols)) + (index % cols + 1);
    const address = "板 " + (Math.floor(index / size) + 1) + " · " + coord;
    const item = wells[index];
    const sample = item && samples.get(item[0]);
    const group = sample && groups.get(sample.group_id);
    const label = group && sample ? "G" + (group.index + 1) + "-" + sample.index : "空孔";
    const dose = group ? group.concentration + " " + group.unit : "";
    const fixed = locked.includes(index);
    const detail = [address, label, group?.label, dose, item && "重复 " + item[1], fixed && "已锁定"]
      .filter(Boolean).join(" · ");
    return { coord, label, dose, detail, fixed, group, item, address };
  }
  function focus(index: number) {
    select(index);
    localStorage.setItem(key + ".well", String(index));
  }
  function switchPlate(next: number) {
    setPage(next);
    localStorage.setItem(key, String(next));
    focus(next * size);
  }
  function swap(from: number, to: number) {
    if (disabled || from === to || locked.includes(from) || locked.includes(to)) return;
    setSource(undefined);
    focus(to);
    act({ op: "plate.swap", source: from, target: to });
  }
  const info = describe(active);
  return <section className="plates" aria-label="培养板">
    <div className="row">
      <h2>培养板</h2>
      <small>{layout.mode === "balanced" ? "均衡" : "顺序"}排板 · {locked.length} 个锁孔</small>
    </div>
    <div className="tools">
      <select aria-label="切换培养板" value={current} onChange={e => switchPlate(Number(e.target.value))}>
        {Array.from({ length: count }, (_, i) => <option key={i} value={i}>第 {i + 1} 板</option>)}
      </select>
      {(["balanced", "sequential"] as const).map(mode =>
        <button key={mode} disabled={disabled} onClick={() => act({ op: "plate.arrange", mode })}>
          {mode === "balanced" ? "均衡排板" : "顺序排板"}
        </button>)}
      <button disabled={disabled || !project.can_undo} onClick={() => act({ op: "undo" })}>
        <Undo2 />撤销上次操作</button>
      <label>缩放 <input type="range" aria-label="孔板缩放" min="80" max="160" step="10"
        value={zoom} onChange={e => setZoom(Number(e.target.value))} /></label>
    </div>
    <div className="legend">{design.groups.map((g, i) =>
      <span key={g.id}><i style={{ background: colors[i % colors.length] }} />G{i + 1} {g.label}</span>)}</div>
    <div className="plate-scroll">
      <div className="well-grid" style={{ gridTemplateColumns: "repeat(" + cols + ", " + zoom + "px)" }}>
        {Array.from({ length: size }, (_, offset) => {
          const i = current * size + offset;
          const well = describe(i);
          return <button key={i} className="well" aria-label={well.detail} title={well.detail}
            aria-pressed={active === i} disabled={disabled} draggable={!well.fixed}
            onDragStart={e => { e.dataTransfer.setData("text/plain", String(i)); setDrag(i); }}
            onDragEnd={() => setDrag(undefined)}
            onDragOver={e => { if (drag !== undefined && !well.fixed) e.preventDefault(); }}
            onDrop={e => { e.preventDefault(); if (drag !== undefined) swap(drag, i); setDrag(undefined); }}
            onClick={() => focus(i)}>
            <svg viewBox="0 0 100 100" aria-hidden="true">
              <circle cx="50" cy="50" r="46" stroke={well.fixed ? "#192f41" : "#b5c9d1"}
                strokeWidth={well.fixed ? 3 : 1} fill={well.group ? colors[well.group.index % colors.length] : "white"} />
              <text x="50" y="29">{well.coord}{well.fixed ? " 锁" : ""}</text>
              <text x="50" y="54" fontWeight="bold">{well.label}</text>
              <text x="50" y="75">{well.dose.length <= 10 ? well.dose : "见详情"}</text>
            </svg>
          </button>;
        })}
      </div>
    </div>
    <div className="well-info" aria-live="polite">
      <b>{info.detail}</b>
      {info.item && <div>样本 ID <code>{info.item[0]}</code></div>}
      {start !== undefined && <div>交换起点为 {describe(start).address}，可切换培养板选择目标孔。</div>}
    </div>
    <div className="tools">
      <button disabled={disabled} onClick={() => act({ op: "plate.lock", source: active })}>
        {info.fixed ? <UnlockKeyhole /> : <LockKeyhole />}{info.fixed ? "解锁" : "锁定"}选中孔</button>
      {start === undefined ? <button disabled={disabled || info.fixed}
        onClick={() => setSource({ index: active, revision: project.revision })}>
        <ArrowLeftRight />设为交换起点</button> : <>
        <button disabled={disabled || start === active || info.fixed} onClick={() => swap(start, active)}>确认交换</button>
        <button onClick={() => setSource(undefined)}>取消交换</button>
      </>}
    </div>
    <small>同板可拖放交换。锁孔在重新排板时保留位置，空孔也可锁定。</small>
    {!disabled && <MixSummary id={project.id} revision={project.revision} plate={current + 1} mix={design.mix} />}
  </section>;
}
