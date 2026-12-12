"use client";
import { useEffect, useRef, type ReactNode } from "react";
import type { Explain } from "@/lib/api";

const lead = (s?: string) => (s ? s.replace(/^For you:\s*/i, "").replace(/^./, (c) => c.toUpperCase()) : undefined);

/** A "plate": the conclusion as the headline, the chart, and a margin note that explains how to read it in plain words. */
export function ChartCard({ ex, personal, controls, children, summary }: {
  ex?: Explain; personal?: string; wide?: boolean; controls?: ReactNode; children: ReactNode; summary?: string;
}) {
  const headline = lead(personal) ?? ex?.title ?? "";
  const notes = useRef<HTMLDetailsElement>(null);
  useEffect(() => { if (window.innerWidth < 1000 && notes.current) notes.current.open = false; }, []);
  return (
    <section className="plate" aria-label={ex?.title ?? headline}>
      <div className="plate-art">
        <div className="plate-head"><h3>{headline}</h3>{controls}</div>
        <div role="img" aria-label={summary ?? headline}>{children}</div>
      </div>
      {ex && (
        <details className="notes" ref={notes} open>
          <summary>How to read this</summary>
          <p className="title">{ex.title}</p>
          <p><b>What you see</b>{ex.what}</p>
          <p><b>How to read it</b>{ex.how}</p>
          <p><b>Why it matters</b>{ex.why}</p>
        </details>
      )}
    </section>
  );
}

export function Tip({ active, payload, label, fmt }: { active?: boolean; payload?: any[]; label?: string; fmt?: (v: number, name: string) => string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="tooltip">
      <b>{label}</b>
      {payload.map((p, i) => (
        <div key={i} style={{ color: "var(--ink-2)" }}>
          <span style={{ color: p.color || p.fill }}>● </span>{p.name}: <b style={{ display: "inline" }}>{fmt ? fmt(p.value, p.name) : p.value}</b>
        </div>
      ))}
    </div>
  );
}
