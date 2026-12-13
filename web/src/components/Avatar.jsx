import React from "react";

function initialsOf(name) {
  return (name || "SC")
    .replace(/^dr\.?\s+/i, "")
    .split(/\s+/)
    .filter(Boolean)
    .map((p) => p[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
}

export function Avatar({ name, className = "h-10 w-10 text-xs" }) {
  return (
    <span aria-hidden="true" className={`inline-flex shrink-0 items-center justify-center rounded-full bg-sc-primary/15 font-bold text-sc-primary ${className}`}>
      {initialsOf(name)}
    </span>
  );
}

const PORTRAITS = [
  { skin: "#e6b48c", hair: "#2a1c18", long: true },
  { skin: "#c98f63", hair: "#171313", long: false },
  { skin: "#f0c5a0", hair: "#3b241b", long: true },
  { skin: "#b87d52", hair: "#14100f", long: false },
  { skin: "#d6a077", hair: "#6b7280", long: false },
];

// Which drawing belongs to which fictional doctor. A real doctor never gets a drawing, only initials.
const DRAWN_DOCTORS = { "doc-5": 0, "doc-4": 1, "doc-3": 2, "doc-2": 3, "doc-1": 4 };

/** A drawn doctor, not a photo: the demo doctors are fictional. */
function DoctorDrawing({ look, className }) {
  const { skin, hair, long } = PORTRAITS[look];
  return (
    <svg viewBox="0 0 80 80" aria-hidden="true" className={`${className} shrink-0 rounded-full`}>
      <rect width="80" height="80" fill="#c9d6f2" />
      {long && <path d="M22 32c0-13 8-20 18-20s18 7 18 20c0 12 2 18 4 24H18c2-6 4-12 4-24Z" fill={hair} />}
      <path d="M10 82c1-17 12-24 30-24s29 7 30 24Z" fill="#fff" />
      <path d="M31 58c2 6 5 10 9 14 4-4 7-8 9-14l-4-2H35Z" fill="#5b8def" />
      <path d="M34 46h12v12c0 4-3 6-6 6s-6-2-6-6Z" fill={skin} />
      <ellipse cx="40" cy="35" rx="13" ry="15.5" fill={skin} />
      <path d={long ? "M26 34c0-12 6-18 14-18s14 6 14 18c-5-2-9-6-11-10-3 5-10 9-17 10Z" : "M26 33c-2-13 5-20 14-20s16 6 14 20c-1-4-3-7-4-9-6 2-14 2-20 0-2 2-3 5-4 9Z"} fill={hair} />
      <path d="M35 43c2 2.5 8 2.5 10 0" stroke="#8a4b32" strokeWidth="1.600" fill="none" strokeLinecap="round" />
      <circle cx="34.800" cy="35.500" r="1.500" fill="#2a1c18" />
      <circle cx="45.200" cy="35.500" r="1.500" fill="#2a1c18" />
      <path d="M25 62c0 9 4 13 9 13m21-13c0 5-1 8-3 10" stroke="#33415f" strokeWidth="2.200" fill="none" strokeLinecap="round" />
      <circle cx="51" cy="73" r="3" fill="#33415f" />
    </svg>
  );
}

/** The picture of a doctor: the drawing of a demo doctor, or the initials of a real one. */
export function DoctorPicture({ id, name, className }) {
  return id in DRAWN_DOCTORS ? <DoctorDrawing look={DRAWN_DOCTORS[id]} className={className} /> : <Avatar name={name} className={className} />;
}
