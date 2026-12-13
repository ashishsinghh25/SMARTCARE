import React, { useId } from "react";

export const TAGLINE = "One Platform. Complete Healthcare Connectivity.";

/** The SMARTCARE mark: a heart drawn as one line with a medical cross inside. */
export function BrandMark({ className = "h-10 w-10" }) {
  const id = useId();
  return (
    <svg viewBox="0 0 48 44" className={className} fill="none" aria-hidden="true">
      <defs>
        <linearGradient id={id} x1="6" y1="4" x2="42" y2="40" gradientUnits="userSpaceOnUse">
          <stop stopColor="#A9CBFF" />
          <stop offset="0.45" stopColor="#5B93F7" />
          <stop offset="1" stopColor="#2563EB" />
        </linearGradient>
      </defs>
      <path d="M24 40.500S4 29.600 4 15.700C4 9.200 9 4 15.200 4 19 4 22.300 5.900 24 8.900 25.700 5.900 29 4 32.800 4 39 4 44 9.200 44 15.700c0 13.900-20 24.800-20 24.800Z" stroke={`url(#${id})`} strokeWidth="4.200" strokeLinejoin="round" />
      <path d="M24 13.500v13M17.500 20h13" stroke={`url(#${id})`} strokeWidth="4.200" strokeLinecap="round" />
    </svg>
  );
}

/** A quiet hospital-at-dusk drawing for banners. An illustration, not a photo of a real hospital. */
export function HospitalScene({ className = "" }) {
  const id = useId();
  const windows = (x, y, cols, rows, w, h, gapX, gapY, lit = []) =>
    Array.from({ length: rows * cols }, (_, i) => {
      const col = i % cols;
      const row = Math.floor(i / cols);
      return <rect key={`${x}-${i}`} x={x + col * gapX} y={y + row * gapY} width={w} height={h} rx="1.500" fill={lit.includes(i) ? "#FFE2A8" : "#33507F"} opacity={lit.includes(i) ? 0.9 : 0.75} />;
    });
  return (
    <svg viewBox="0 0 560 240" className={className} preserveAspectRatio="xMaxYMax slice" aria-hidden="true">
      <defs>
        <linearGradient id={`${id}a`} x1="0" y1="0" x2="0" y2="1">
          <stop stopColor="#E6EEFB" />
          <stop offset="1" stopColor="#A9BEDF" />
        </linearGradient>
        <linearGradient id={`${id}b`} x1="0" y1="0" x2="0" y2="1">
          <stop stopColor="#C9D8F0" />
          <stop offset="1" stopColor="#86A0CB" />
        </linearGradient>
        <linearGradient id={`${id}c`} x1="0" y1="0" x2="0" y2="1">
          <stop stopColor="#5F86C4" />
          <stop offset="1" stopColor="#2C4878" />
        </linearGradient>
      </defs>
      {/* far skyline */}
      <path d="M0 200V150h38v-22h44v34h30v-50h40v64h34v-34h36v58h338v0H560v40H0Z" fill="#5878AE" opacity="0.28" />
      {/* left wing */}
      <path d="M232 92h128v120H232Z" fill={`url(#${id}b)`} />
      <path d="M232 92h128v7H232Z" fill="#F3F7FE" />
      {windows(244, 110, 6, 4, 13, 15, 19, 25, [2, 9, 16, 19])}
      {/* main tower */}
      <path d="M352 44h150v168H352Z" fill={`url(#${id}a)`} />
      <path d="M352 44h150v8H352Z" fill="#FFFFFF" />
      {windows(366, 92, 7, 5, 12, 13, 18.500, 22, [1, 4, 12, 17, 24, 30])}
      {/* sign */}
      <rect x="403" y="14" width="48" height="48" rx="11" fill="#2563EB" />
      <path d="M427 25v26M414 38h26" stroke="#fff" strokeWidth="7.500" strokeLinecap="round" />
      {/* right glass block */}
      <path d="M502 78h58v134h-58Z" fill={`url(#${id}c)`} />
      {[92, 112, 132, 152, 172].map((y) => (
        <path key={y} d={`M502 ${y}h58`} stroke="#9DBBEA" strokeWidth="1.500" opacity="0.5" />
      ))}
      {[521, 541].map((x) => (
        <path key={x} d={`M${x} 78v134`} stroke="#9DBBEA" strokeWidth="1.500" opacity="0.5" />
      ))}
      {/* entrance */}
      <path d="M392 196h70v6h-70Z" fill="#DC2626" />
      <path d="M402 202h50v12h-50Z" fill="#1E335A" />
      <path d="M426 202h2v12h-2Z" fill="#8FB0E6" />
      {/* trees */}
      {[
        [216, 188, 25],
        [252, 198, 18],
        [342, 197, 18],
        [482, 199, 16],
        [538, 194, 21],
      ].map(([cx, cy, r]) => (
        <g key={cx}>
          <path d={`M${cx - 1.500} ${cy}h3v${222 - cy}h-3Z`} fill="#22304B" />
          <circle cx={cx} cy={cy} r={r} fill="#1F4A48" />
          <circle cx={cx - r * 0.35} cy={cy - r * 0.3} r={r * 0.6} fill="#2E6A5F" opacity="0.85" />
        </g>
      ))}
      <path d="M0 212h560v28H0Z" fill="#1B2B4B" />
      <path d="M0 225h560" stroke="#6C8AC0" strokeWidth="1.500" strokeDasharray="16 14" opacity="0.6" />
    </svg>
  );
}
