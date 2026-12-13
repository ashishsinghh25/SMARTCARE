import React, { useEffect, useRef, useState } from "react";

// Hand-made SVG charts (no chart library). They only ever draw the numbers they are given.

export const CHART_COLORS = ["var(--sc-chart-1)", "var(--sc-chart-2)", "var(--sc-chart-3)"];

export const RANGES = [
  ["1M", "1 month"],
  ["3M", "3 months"],
  ["6M", "6 months"],
  ["1Y", "1 year"],
];

/** Time slots that end today: weeks for 1M and 3M, calendar months for 6M and 1Y. */
export function timeBuckets(range) {
  const end = new Date();
  end.setHours(24, 0, 0, 0); // midnight tonight
  if (range === "6M" || range === "1Y") {
    const months = range === "6M" ? 6 : 12;
    return Array.from({ length: months }, (_, i) => {
      const start = new Date(end.getFullYear(), new Date().getMonth() - (months - 1 - i), 1);
      const stop = new Date(start.getFullYear(), start.getMonth() + 1, 1);
      return {
        start,
        end: stop,
        label: start.toLocaleDateString("en-IN", { month: "short" }),
        title: start.toLocaleDateString("en-IN", { month: "long", year: "numeric" }),
      };
    });
  }
  const weeks = range === "1M" ? 5 : 13;
  const day = (d) => d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  return Array.from({ length: weeks }, (_, i) => {
    const stop = new Date(end);
    stop.setDate(stop.getDate() - 7 * (weeks - 1 - i));
    const start = new Date(stop);
    start.setDate(start.getDate() - 7);
    const last = new Date(stop);
    last.setDate(last.getDate() - 1);
    return { start, end: stop, label: day(last), title: `${day(start)} to ${day(last)}` };
  });
}

/** How many of the given dates (ISO text) fall into each slot. Unreadable dates are ignored. */
export function countByBucket(buckets, dates) {
  const times = dates.map((d) => new Date(/^\d{4}-\d{2}-\d{2}$/.test(d) ? `${d}T00:00:00` : d).getTime());
  return buckets.map((b) => times.filter((t) => t >= b.start.getTime() && t < b.end.getTime()).length);
}

/** The same slots for ready-made daily counts: { "2026-12-01": 3, ... }. */
export function sumByBucket(buckets, perDay) {
  const days = Object.entries(perDay || {}).map(([day, n]) => [new Date(`${day}T00:00:00`).getTime(), n]);
  return buckets.map((b) => days.reduce((sum, [t, n]) => (t >= b.start.getTime() && t < b.end.getTime() ? sum + n : sum), 0));
}

function niceMax(value) {
  if (value <= 4) return 4;
  const step = 10 ** Math.floor(Math.log10(value));
  return [1, 2, 4, 5, 8, 10].map((m) => m * step).find((m) => m >= value && m % 4 === 0) || Math.ceil(value / 4) * 4;
}

/** Monotone curve: smooth, but never rises above or drops below the real points. */
function curve(points) {
  if (points.length < 3) return points.map(([x, y], i) => `${i ? "L" : "M"}${x} ${y}`).join("");
  const slope = points.slice(1).map(([x, y], i) => (y - points[i][1]) / (x - points[i][0]));
  const tangent = points.map((_, i) => {
    if (i === 0) return slope[0];
    if (i === points.length - 1) return slope[i - 1];
    if (slope[i - 1] * slope[i] <= 0) return 0;
    return (2 * slope[i - 1] * slope[i]) / (slope[i - 1] + slope[i]);
  });
  return points
    .map(([x, y], i) => {
      if (!i) return `M${x} ${y}`;
      const [px, py] = points[i - 1];
      const dx = (x - px) / 3;
      return `C${px + dx} ${py + tangent[i - 1] * dx} ${x - dx} ${y - tangent[i] * dx} ${x} ${y}`;
    })
    .join("");
}

function useWidth() {
  const ref = useRef(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    if (!ref.current) return undefined;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

export function RangePicker({ value, onChange }) {
  return (
    <div role="group" aria-label="Time range" className="flex gap-1 rounded-full bg-sc-elevated p-1">
      {RANGES.map(([id, name]) => (
        <button
          key={id}
          type="button"
          aria-label={name}
          aria-pressed={value === id}
          onClick={() => onChange(id)}
          className={`rounded-full px-3 py-1 text-[12px] font-semibold ${value === id ? "bg-sc-primary text-white" : "text-sc-muted hover:text-sc-text"}`}
        >
          {id}
        </button>
      ))}
    </div>
  );
}

/**
 * Lines over time with a legend, a crosshair tooltip (mouse, touch, arrow keys) and a table view.
 * buckets: [{ label, title }], series: [{ label, values }] with at most three series.
 */
export function TrendChart({ name, buckets, series, height = 230, emptyText = "Nothing in this period." }) {
  const [ref, width] = useWidth();
  const [active, setActive] = useState(null);
  const total = series.reduce((sum, s) => sum + s.values.reduce((a, b) => a + b, 0), 0);
  const top = niceMax(Math.max(0, ...series.flatMap((s) => s.values)));
  const pad = { left: 30, right: 14, top: 10, bottom: 26 };
  const innerW = Math.max(1, width - pad.left - pad.right);
  const innerH = height - pad.top - pad.bottom;
  const x = (i) => pad.left + (buckets.length === 1 ? innerW / 2 : (i / (buckets.length - 1)) * innerW);
  const y = (v) => pad.top + innerH - (v / top) * innerH;
  const every = Math.max(1, Math.ceil(buckets.length / Math.max(2, Math.floor(innerW / 62))));
  const move = (clientX) => {
    const box = ref.current.getBoundingClientRect();
    const i = Math.round(((clientX - box.left - pad.left) / innerW) * (buckets.length - 1));
    setActive(Math.min(buckets.length - 1, Math.max(0, i)));
  };

  return (
    <figure aria-label={name}>
      <div className="flex flex-wrap gap-x-5 gap-y-1 text-[12px] text-sc-muted">
        {series.map((s, i) => (
          <span key={s.label} className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: CHART_COLORS[i] }} /> {s.label}
          </span>
        ))}
      </div>
      <div ref={ref} className="relative mt-2" style={{ height }}>
        {total === 0 ? (
          <div className="flex h-full items-center justify-center rounded-2xl border border-dashed border-sc-border px-6 text-center text-xs text-sc-muted">{emptyText}</div>
        ) : (
          width > 0 && (
            <>
              <svg
                width={width}
                height={height}
                role="img"
                tabIndex={0}
                aria-label={`${name}. Use the left and right arrow keys to read the values.`}
                className="block touch-pan-y rounded-xl"
                onPointerMove={(e) => move(e.clientX)}
                onPointerDown={(e) => move(e.clientX)}
                onPointerLeave={() => setActive(null)}
                onBlur={() => setActive(null)}
                onKeyDown={(e) => {
                  if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
                  e.preventDefault();
                  const step = e.key === "ArrowLeft" ? -1 : 1;
                  setActive((a) => Math.min(buckets.length - 1, Math.max(0, (a === null ? buckets.length - 1 : a + step))));
                }}
              >
                {[0, 1, 2, 3, 4].map((n) => {
                  const v = (top / 4) * n;
                  return (
                    <g key={n}>
                      <line x1={pad.left} x2={width - pad.right} y1={y(v)} y2={y(v)} stroke="var(--sc-border)" strokeWidth="1" />
                      <text x={pad.left - 8} y={y(v) + 4} textAnchor="end" fontSize="11" fill="var(--sc-text-secondary)">
                        {v}
                      </text>
                    </g>
                  );
                })}
                {buckets.map((b, i) =>
                  (buckets.length - 1 - i) % every === 0 ? (
                    <text key={b.title} x={x(i)} y={height - 6} textAnchor={i === buckets.length - 1 ? "end" : i === 0 ? "start" : "middle"} fontSize="11" fill="var(--sc-text-secondary)">
                      {b.label}
                    </text>
                  ) : null
                )}
                {active !== null && <line x1={x(active)} x2={x(active)} y1={pad.top} y2={pad.top + innerH} stroke="var(--sc-text-secondary)" strokeWidth="1" opacity="0.5" />}
                {series.map((s, i) => {
                  const points = s.values.map((v, n) => [x(n), y(v)]);
                  return (
                    <g key={s.label}>
                      {series.length === 1 && <path d={`${curve(points)}L${x(points.length - 1)} ${y(0)}L${x(0)} ${y(0)}Z`} fill={CHART_COLORS[i]} opacity="0.1" />}
                      <path d={curve(points)} fill="none" stroke={CHART_COLORS[i]} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                      {(active !== null ? [active] : [points.length - 1]).map((n) => (
                        <circle key={n} cx={x(n)} cy={y(s.values[n])} r="4.5" fill={CHART_COLORS[i]} stroke="var(--sc-surface)" strokeWidth="2" />
                      ))}
                    </g>
                  );
                })}
              </svg>
              {active !== null && (
                <div
                  aria-live="polite"
                  className="pointer-events-none absolute top-2 z-10 min-w-[9rem] rounded-xl border border-sc-border bg-sc-surface px-3 py-2 text-[12px] shadow-clinical-lg"
                  style={x(active) > width / 2 ? { right: width - x(active) + 12 } : { left: x(active) + 12 }}
                >
                  <p className="mb-1 font-semibold">{buckets[active].title}</p>
                  {series.map((s, i) => (
                    <p key={s.label} className="flex items-center justify-between gap-4">
                      <span className="inline-flex items-center gap-1.5 text-sc-muted">
                        <span className="h-0.5 w-3 rounded" style={{ background: CHART_COLORS[i] }} /> {s.label}
                      </span>
                      <span className="font-semibold tabular-nums">{s.values[active]}</span>
                    </p>
                  ))}
                </div>
              )}
            </>
          )
        )}
      </div>
      {total > 0 && (
        <details className="mt-2 text-[12px] text-sc-muted">
          <summary className="inline-block font-medium hover:text-sc-text">Show as a table</summary>
          <div className="mt-2 max-h-56 overflow-auto">
            <table className="w-full text-left">
              <thead>
                <tr>
                  <th className="py-1 pr-3 font-semibold">Period</th>
                  {series.map((s) => (
                    <th key={s.label} className="py-1 pl-3 text-right font-semibold">
                      {s.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {buckets.map((b, n) => (
                  <tr key={b.title} className="border-t border-sc-border">
                    <td className="py-1 pr-3">{b.title}</td>
                    {series.map((s) => (
                      <td key={s.label} className="py-1 pl-3 text-right tabular-nums">
                        {s.values[n]}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </figure>
  );
}

/** A tiny line under a number. Draws nothing when there is no movement to show. */
export function Sparkline({ values, color = CHART_COLORS[0] }) {
  const max = Math.max(...values, 0);
  if (values.length < 3 || max === 0) return null;
  const points = values.map((v, i) => [2 + (i / (values.length - 1)) * 116, 25 - (v / max) * 21]);
  return (
    <svg viewBox="0 0 120 28" preserveAspectRatio="none" className="h-7 w-full" aria-hidden="true">
      <path d={`${curve(points)}L118 28L2 28Z`} fill={color} opacity="0.1" />
      <path d={curve(points)} fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** Horizontal bars for comparing a few named counts; every value is written out. */
export function BarList({ rows, emptyText = "Nothing yet.", color = CHART_COLORS[0] }) {
  const max = Math.max(0, ...rows.map(([, n]) => n));
  if (!max) return <p className="py-4 text-xs text-sc-muted">{emptyText}</p>;
  return (
    <ul className="space-y-3 text-xs">
      {rows.map(([label, n]) => (
        <li key={label}>
          <div className="flex justify-between gap-3">
            <span className="truncate text-sc-muted">{label}</span>
            <span className="font-semibold tabular-nums">{n.toLocaleString("en-IN")}</span>
          </div>
          <div className="mt-1 h-2 rounded-full bg-sc-elevated">
            <div className="h-2 rounded-full" style={{ width: n ? `${Math.max(2, (n / max) * 100)}%` : 0, background: color }} />
          </div>
        </li>
      ))}
    </ul>
  );
}
