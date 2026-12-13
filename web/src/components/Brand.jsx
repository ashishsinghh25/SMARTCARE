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

/** Mark, name and (from a wide screen on) the tagline, the same on every page. */
export function BrandLockup({ markClass = "h-10 w-10", taglineClass = "block" }) {
  return (
    <span className="flex items-center gap-2 min-[360px]:gap-2.5">
      <BrandMark className={`${markClass} shrink-0`} />
      <span className="leading-tight">
        <span className="block text-base font-extrabold tracking-wide min-[360px]:text-lg">
          SMART<span className="text-sc-accent">CARE</span>
        </span>
        <span className={`text-[11px] text-sc-muted ${taglineClass}`}>{TAGLINE}</span>
      </span>
    </span>
  );
}
