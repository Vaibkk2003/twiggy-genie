"use client";
import { Fragment, type ReactNode } from "react";
import type { VegType } from "@/lib/types";
import { allergenLabel } from "@/lib/format";

/** Indian food-label mark: green square = veg, brown = non-veg, amber = egg. */
export function DietMark({ type, size = 14 }: { type: VegType; size?: number }) {
  const label = type === "veg" ? "Vegetarian" : type === "egg" ? "Contains egg" : "Non-vegetarian";
  return (
    <span className={`dietmark dietmark-${type}`} style={{ width: size, height: size }} title={label} aria-label={label} role="img">
      {type === "nonveg" ? <span className="dietmark-tri" /> : <span className="dietmark-dot" />}
    </span>
  );
}

export function Spice({ level }: { level: number }) {
  if (level <= 0) return <span className="spice spice-none">not spicy</span>;
  return (
    <span className={`spice spice-${level >= 4 ? "hot" : level >= 2 ? "med" : "mild"}`} title={`Spice ${level}/5`} aria-label={`Spice level ${level} of 5`}>
      <span className="spice-pips" aria-hidden>
        {[1, 2, 3, 4, 5].map((i) => <i key={i} className={i <= level ? "on" : ""} />)}
      </span>
      {level >= 4 ? "hot" : level >= 2 ? "medium" : "mild"}
    </span>
  );
}

export function AllergenChips({ allergens }: { allergens: string[] }) {
  if (!allergens.length) return null;
  return (
    <span className="chips">
      {allergens.map((a) => <span key={a} className="chip chip-allergen">{allergenLabel(a)}</span>)}
    </span>
  );
}

export function Spinner({ label }: { label?: string }) {
  return <span className="spinner" role="status" aria-label={label || "Loading"} />;
}

/** Minimal, safe Markdown: paragraphs, bullet/numbered lists, **bold**. Never injects HTML. */
export function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  const lines = text.replace(/\r/g, "").split("\n");
  let list: { ordered: boolean; items: string[] } | null = null;
  let para: string[] = [];
  const flushPara = () => {
    // keep the model's single line breaks ("Total: ...\nETA: ...") as <br/>
    if (para.length) blocks.push(<p key={blocks.length}>{para.map((l, i) => <Fragment key={i}>{i > 0 && <br />}{inline(l)}</Fragment>)}</p>);
    para = [];
  };
  const flushList = () => {
    if (list) {
      const items = list.items.map((it, i) => <li key={i}>{inline(it)}</li>);
      blocks.push(list.ordered ? <ol key={blocks.length}>{items}</ol> : <ul key={blocks.length}>{items}</ul>);
    }
    list = null;
  };
  for (const raw of lines) {
    const line = raw.trimEnd();
    const bullet = line.match(/^\s*(?:[-*•])\s+(.*)$/);
    const numbered = line.match(/^\s*\d+[.)]\s+(.*)$/);
    if (bullet || numbered) {
      flushPara();
      const ordered = !!numbered && !bullet;
      if (!list || list.ordered !== ordered) { flushList(); list = { ordered, items: [] }; }
      list.items.push((bullet || numbered)![1]);
    } else if (!line.trim()) {
      flushPara(); flushList();
    } else {
      flushList();
      para.push(line.trim().replace(/^#{1,6}\s+/, ""));
    }
  }
  flushPara(); flushList();
  return <div className="md">{blocks}</div>;
}

function inline(s: string): ReactNode {
  const parts = s.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((p, i) =>
    p.startsWith("**") && p.endsWith("**") && p.length > 4
      ? <strong key={i}>{p.slice(2, -2)}</strong>
      : <Fragment key={i}>{p.replace(/(^|\s)\*(?=\S)|(?<=\S)\*(?=\s|$)/g, "$1")}</Fragment>);
}
