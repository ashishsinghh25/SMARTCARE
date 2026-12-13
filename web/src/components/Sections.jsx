import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Ambulance, ArrowRight, BrainCircuit, CalendarDays, Check, FolderHeart, Globe, Hospital, Info, MapPin, Phone, Search, Siren, Stethoscope } from "lucide-react";
import duskWide from "../assets/home/hospital-dusk.webp";
import duskPhone from "../assets/home/hospital-dusk-phone.webp";
import recordsPhoto from "../assets/home/records.webp";
import { usePatientLink } from "../hooks/usePatientLink";
import { tileAddress } from "./tileAddress";

// The building blocks of the SMARTCARE look. The home page and the dashboards use the same ones.

export const outlineButton =
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-full border border-sc-border bg-sc-surface px-5 py-2.5 text-xs font-semibold hover:border-sc-primary/60 hover:bg-sc-elevated";

/** Small blue dash + eyebrow, a heading whose second part is blue, one line of text and an action on the right. */
export function SectionHead({ eyebrow, title, accent, text, action, as: Tag = "h2", className = "" }) {
  return (
    <div className={`flex flex-wrap items-end justify-between gap-x-6 gap-y-3 ${className}`}>
      <div className="min-w-0">
        {eyebrow && (
          <p className="flex items-center gap-2.5 text-xs font-medium text-sc-muted">
            <span aria-hidden="true" className="h-[3px] w-6 rounded-full bg-sc-primary" /> {eyebrow}
          </p>
        )}
        <Tag className="mt-1.5 text-xl font-bold tracking-tight sm:text-2xl">
          {title}
          {accent && <span className="text-sc-accent"> {accent}</span>}
        </Tag>
        {text && <p className="mt-1 max-w-3xl text-sm text-sc-muted">{text}</p>}
      </div>
      {action}
    </div>
  );
}

/**
 * A band with the hospital at dusk on the right, dark in both themes. size "hero" is the top of the home page and
 * of the patient dashboard, "slim" the top of the other dashboards.
 */
export function PhotoBand({ size = "slim", children, className = "" }) {
  const hero = size === "hero";
  return (
    <section className={`dark relative bg-sc-night text-sc-text ${className}`}>
      <picture className="rounded-[inherit]">
        {hero && <source media="(max-width: 767px)" srcSet={duskPhone} />}
        <img
          src={duskWide}
          alt=""
          className={`absolute right-0 h-full rounded-[inherit] object-cover ${
            hero ? "bottom-0 w-full object-[60%_60%] opacity-45 md:w-[68%] md:opacity-100 md:[mask-image:linear-gradient(90deg,transparent,#000_42%)]" : "top-0 w-full object-[50%_62%] opacity-30 sm:w-[62%] sm:opacity-90 sm:[mask-image:linear-gradient(90deg,transparent,#000_55%)]"
          }`}
        />
      </picture>
      {/* a little evening blue over the photo */}
      <div aria-hidden="true" className="absolute inset-0 rounded-[inherit] bg-gradient-to-r from-sc-night/70 via-blue-950/40 to-blue-950/30" />
      {hero && <div aria-hidden="true" className="absolute inset-x-0 bottom-0 h-28 rounded-[inherit] bg-gradient-to-t from-sc-night to-transparent" />}
      <div className="relative">{children}</div>
    </section>
  );
}

/** The small card on the picture. */
export function BetterCare({ className = "" }) {
  return (
    <div className={`items-center gap-4 rounded-2xl border border-white/15 bg-sc-night/75 px-5 py-3.5 text-sm ${className}`}>
      <svg viewBox="0 0 64 28" className="h-7 w-14 text-teal-300" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M2 15h14l4-7 6 17 7-23 6 20 4-7h19" />
      </svg>
      <p className="leading-snug">
        <span className="block font-semibold">Better Care.</span>
        <span className="text-sc-muted">A Healthier Tomorrow.</span>
      </p>
    </div>
  );
}

/**
 * The round search field. suggest(text) returns [{ key, icon, label, note, link }]; choosing one opens it,
 * Enter without a choice calls onSearch(text).
 */
export function SearchBox({ placeholder, onSearch, onPick, suggest, className = "" }) {
  const id = useId();
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [at, setAt] = useState(-1);
  const boxRef = useRef(null);
  const rows = useMemo(() => (suggest && text.trim().length > 1 ? suggest(text.trim()) : []), [suggest, text]);
  const shown = open && rows.length > 0;

  useEffect(() => setAt(-1), [text]);
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => !boxRef.current?.contains(e.target) && setOpen(false);
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const pick = (row) => {
    setOpen(false);
    onPick(row.link);
  };
  const onKeyDown = (e) => {
    if (e.key === "Escape") setOpen(false);
    if (!rows.length || !["ArrowDown", "ArrowUp"].includes(e.key)) return;
    e.preventDefault();
    setOpen(true);
    const step = e.key === "ArrowDown" ? 1 : -1;
    setAt((i) => (i + step + rows.length + (i < 0 && step < 0 ? 1 : 0)) % rows.length);
  };
  return (
    <form
      ref={boxRef}
      role="search"
      onSubmit={(e) => {
        e.preventDefault();
        if (shown && rows[at]) pick(rows[at]);
        else {
          setOpen(false);
          onSearch(text.trim());
        }
      }}
      className={`relative z-20 ${className}`}
    >
      <div className="flex h-[52px] items-center gap-3 rounded-full border border-sc-primary/50 bg-sc-surface/90 pl-5 pr-1.5 focus-within:border-sc-primary focus-within:ring-2 focus-within:ring-sc-primary/30">
        <MapPin className="h-5 w-5 shrink-0 text-sc-accent" aria-hidden="true" />
        <input
          type="search"
          role="combobox"
          aria-label={placeholder}
          aria-expanded={shown}
          aria-controls={`${id}-list`}
          aria-activedescendant={shown && at >= 0 ? `${id}-${at}` : undefined}
          aria-autocomplete="list"
          autoComplete="off"
          maxLength={100}
          value={text}
          placeholder={placeholder}
          onChange={(e) => {
            setText(e.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={onKeyDown}
          className="h-full w-full min-w-0 bg-transparent text-sm outline-none placeholder:text-sc-muted"
        />
        <button type="submit" aria-label="Search" className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-sc-primary text-white hover:bg-sc-primary-hover">
          <Search className="h-[18px] w-[18px]" />
        </button>
      </div>
      <ul id={`${id}-list`} role="listbox" aria-label="Suggestions" hidden={!shown} className="absolute inset-x-0 top-[calc(100%+8px)] max-h-80 overflow-y-auto rounded-2xl border border-sc-border bg-sc-surface p-1.5 shadow-clinical-lg">
        {rows.map((row, i) => (
          <li
            key={row.key}
            id={`${id}-${i}`}
            role="option"
            aria-selected={i === at}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => pick(row)}
            onMouseEnter={() => setAt(i)}
            className={`flex cursor-pointer items-center gap-3 rounded-xl px-3 py-2.5 text-sm ${i === at ? "bg-sc-elevated" : ""}`}
          >
            <row.icon className="h-4 w-4 shrink-0 text-sc-accent" />
            <span className="min-w-0 flex-1 truncate font-medium">{row.label}</span>
            <span className="shrink-0 text-xs text-sc-muted">{row.note}</span>
          </li>
        ))}
      </ul>
    </form>
  );
}

/** Suggestions from what is already loaded: hospitals by name, specialities, bookable doctors. */
export function careSuggestions(text, { hospitals = [], doctors = [], patient }) {
  const needle = text.toLowerCase();
  const specialities = new Map();
  hospitals.forEach((h) => (h.specialties || []).forEach((s) => specialities.set(s, (specialities.get(s) || 0) + 1)));
  return [
    ...[...specialities]
      .filter(([name]) => name.toLowerCase().includes(needle))
      .sort((a, b) => b[1] - a[1])
      .slice(0, 2)
      .map(([name, count]) => ({ key: `s-${name}`, icon: Stethoscope, label: name, note: `${count} ${count === 1 ? "hospital" : "hospitals"}`, link: { to: `/hospitals?specialty=${encodeURIComponent(name)}` } })),
    ...hospitals
      .filter((h) => h.name.toLowerCase().includes(needle))
      .slice(0, 5)
      .map((h) => ({ key: h.id, icon: Hospital, label: h.name, note: h.distance_km != null ? `${h.distance_km} km` : h.city, link: { to: `/hospitals/${h.id}` } })),
    ...doctors
      .filter((d) => `${d.full_name} ${d.speciality}`.toLowerCase().includes(needle))
      .slice(0, 3)
      .map((d) => ({ key: d.id, icon: Stethoscope, label: d.full_name, note: `${d.speciality}${d.is_simulated ? ", demo" : ""}`, link: patient("doctors", d.full_name) })),
  ];
}

// One row needs about 1200 pixels; beside the side panel of a dashboard there is less room.
const STRIP = {
  page: { row: "xl:flex xl:flex-row", line: "xl:border-r xl:pr-5", buttons: "xl:order-none", note: "xl:max-w-[13.5rem] xl:border-l xl:pl-5" },
  dashboard: {
    row: "min-[1600px]:flex min-[1600px]:flex-row",
    line: "min-[1600px]:border-r min-[1600px]:pr-5",
    buttons: "min-[1600px]:order-none",
    note: "min-[1600px]:max-w-[13.5rem] min-[1600px]:border-l min-[1600px]:pl-5",
  },
};

/** 112, 108 and the ambulance booking in one slim strip. The note is important: nothing is dispatched from here. */
export function EmergencyStrip({ inDashboard = false }) {
  const patient = usePatientLink();
  const at = STRIP[inDashboard ? "dashboard" : "page"];
  return (
    <section
      aria-labelledby="emergency-access"
      className={`dark relative flex flex-col gap-4 overflow-hidden rounded-2xl border border-sc-border bg-[#0d1528] bg-gradient-to-r from-red-950/80 via-red-950/30 to-transparent p-4 text-sc-text sm:grid sm:grid-cols-[1fr_15rem] sm:items-center sm:gap-x-5 sm:p-5 ${at.row}`}
    >
      <div className={`flex items-center gap-4 border-white/15 ${at.line}`}>
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-red-500/15 text-red-400">
          <Siren className="h-7 w-7" />
        </span>
        <div>
          <h2 id="emergency-access" className="text-base font-bold">
            <span className="text-red-400">Emergency</span> Access
          </h2>
          <p className="text-xs text-sc-muted">In a medical emergency, call for help immediately.</p>
        </div>
      </div>
      <div className={`grid flex-1 grid-cols-2 gap-2.5 sm:order-last sm:col-span-2 sm:grid-cols-[1fr_1fr_1.6fr] ${at.buttons}`}>
        {[
          ["112", "All emergencies"],
          ["108", "Ambulance"],
        ].map(([number, words]) => (
          <a key={number} href={`tel:${number}`} aria-label={`Call ${number}, ${words}`} className="flex min-h-[50px] items-center justify-center gap-2.5 rounded-full border border-red-400/40 bg-red-700 px-4 py-1.5 text-white hover:bg-red-600">
            <Phone className="h-5 w-5 shrink-0" />
            <span className="leading-tight">
              <span className="block text-lg font-bold leading-5">{number}</span>
              <span className="block whitespace-nowrap text-[11px]">{words}</span>
            </span>
          </a>
        ))}
        <Link {...patient("ambulance", "demo")} className="col-span-2 flex min-h-[50px] items-center justify-center gap-2 whitespace-nowrap rounded-full border border-white/25 bg-white/5 px-3 text-sm font-semibold hover:bg-white/10 sm:col-span-1">
          <Ambulance className="h-5 w-5 shrink-0" /> Book Ambulance <span className="text-xs font-medium text-sc-muted">(demo)</span>
          <ArrowRight className="h-4 w-4 shrink-0" />
        </Link>
      </div>
      <p className={`flex items-center gap-3 border-white/15 text-xs text-sc-muted ${at.note}`}>
        <Info className="h-5 w-5 shrink-0" /> SMARTCARE does not automatically dispatch emergency assistance.
      </p>
    </section>
  );
}

// A photo in web/src/assets/hospitals named like the hospital's ID is shown on its card by itself.
const ownPhotos = Object.fromEntries(
  Object.entries(import.meta.glob("../assets/hospitals/*.{jpg,jpeg,png,webp}", { eager: true, import: "default" })).map(([path, url]) => [path.split("/").pop().replace(/\.\w+$/, ""), url])
);

/** The real place of a hospital on the map, as a picture. No free photos of these buildings exist. */
function PlacePicture({ lat, lng, zoom = 17 }) {
  const size = 2 ** zoom;
  const x = ((lng + 180) / 360) * size;
  const rad = (lat * Math.PI) / 180;
  const y = ((1 - Math.log(Math.tan(rad) + 1 / Math.cos(rad)) / Math.PI) / 2) * size;
  const tiles = [];
  for (let dx = -1; dx <= 1; dx += 1) for (let dy = -1; dy <= 1; dy += 1) tiles.push([Math.floor(x) + dx, Math.floor(y) + dy]);
  return (
    <div aria-hidden="true" className="absolute inset-0 overflow-hidden bg-sc-elevated">
      <div className="sc-place absolute left-1/2 top-1/2">
        {tiles.map(([tx, ty]) => (
          <img key={`${tx}-${ty}`} src={tileAddress(zoom, tx, ty)} alt="" loading="lazy" width="256" height="256" className="absolute max-w-none" style={{ left: (tx - x) * 256, top: (ty - y) * 256 }} />
        ))}
      </div>
      <span className="absolute left-1/2 top-1/2 h-16 w-16 -translate-x-1/2 -translate-y-1/2 rounded-full bg-sc-primary/25 blur-md" />
      <span className="absolute left-1/2 top-1/2 flex h-10 w-10 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border-2 border-white bg-sc-primary text-white shadow-lg">
        <Hospital className="h-5 w-5" />
      </span>
    </div>
  );
}

const KIND_WORDS = { nursing_home: "Nursing home", clinic: "Clinic", dental: "Dental", diagnostic: "Diagnostics", pharmacy: "Pharmacy" };

/** Hospital cards: side by side to swipe on a phone, a grid from a tablet on. */
export const cardRow = "sc-swipe -mx-4 flex snap-x scroll-px-4 gap-3 overflow-x-auto px-4 pb-1 [&>a]:w-[78%] [&>a]:shrink-0 [&>a]:snap-start sm:mx-0 sm:grid sm:grid-cols-2 sm:gap-4 sm:overflow-visible sm:px-0 sm:[&>a]:w-auto lg:grid-cols-4";

/** One hospital with its picture, what its public entry says, and the distance. */
export function HospitalCard({ hospital: h }) {
  const photo = ownPhotos[h.id];
  const [lat, lng] = [h.latitude ?? h.lat, h.longitude ?? h.lng];
  const specialities = h.specialties?.length || 0;
  const badge = h.emergency_status === "24x7" ? "24×7 emergency" : h.emergency_status === "department" ? "Emergency department" : null;
  const kind = KIND_WORDS[h.facility_category] || (specialities > 4 ? "Multi-Speciality" : h.specialties?.[0] || "Hospital");
  return (
    <Link to={`/hospitals/${h.id}`} className="group relative flex flex-col overflow-hidden rounded-2xl border border-sc-border bg-sc-surface shadow-clinical hover:border-sc-primary/60">
      <div className="relative h-32 overflow-hidden">
        {photo ? <img src={photo} alt={h.name} className="h-full w-full object-cover" /> : lat != null && <PlacePicture lat={lat} lng={lng} />}
        <div aria-hidden="true" className="absolute inset-x-0 bottom-0 h-12 bg-gradient-to-t from-sc-surface to-transparent" />
        {badge && (
          <span className="absolute right-2.5 top-2.5 inline-flex items-center gap-1.5 rounded-full bg-emerald-950 px-2.5 py-1 text-[11px] font-semibold text-emerald-200">
            <span className="h-2 w-2 rounded-full bg-emerald-400" /> {badge}
          </span>
        )}
        {h.is_simulated && <span className="absolute left-2.5 top-2.5 rounded-full bg-amber-950 px-2.5 py-1 text-[11px] font-semibold text-amber-200">SIMULATED DEMO</span>}
      </div>
      <div className="flex flex-1 items-end justify-between gap-3 px-4 pb-4 pt-2">
        <div className="min-w-0 self-start">
          <h3 className="line-clamp-2 text-[15px] font-bold leading-snug">{h.name}</h3>
          <p className="mt-2 flex items-center gap-1.5 text-xs text-sc-muted">
            <Stethoscope className="h-3.5 w-3.5 shrink-0 text-sc-accent" />
            {specialities > 0 ? `${specialities} ${specialities === 1 ? "speciality" : "specialities"} listed` : "Specialities not published"}
          </p>
          <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-sc-muted">
            {h.distance_km != null && (
              <span className="inline-flex items-center gap-1.5 font-semibold text-sc-text">
                <MapPin className="h-3.5 w-3.5 text-sc-accent" /> {h.distance_km} km
              </span>
            )}
            <span>{kind}</span>
          </p>
        </div>
        <span aria-hidden="true" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-sc-border group-hover:border-sc-primary group-hover:bg-sc-primary group-hover:text-white">
          <ArrowRight className="h-4 w-4" />
        </span>
      </div>
    </Link>
  );
}

/** The six services. The same tiles lead visitors to the sign-in and patients straight to the page. */
export function ServiceTiles({ className = "" }) {
  const patient = usePatientLink();
  const tiles = [
    ["Online Appointments", "Choose a doctor and a free time", CalendarDays, "text-blue-500 dark:text-blue-400 bg-blue-500/15", patient("doctors")],
    ["Ambulance Booking", "Follow the vehicle live (demo)", Ambulance, "text-emerald-600 dark:text-emerald-400 bg-emerald-500/15", patient("ambulance", "demo")],
    ["Hospital Search", "By distance, name or speciality", Hospital, "text-indigo-500 dark:text-indigo-400 bg-indigo-500/15", { to: "/hospitals" }],
    ["Health Records", "Reports and scans, encrypted", FolderHeart, "text-amber-600 dark:text-amber-400 bg-amber-500/15", patient("vault")],
    ["AI Health Assistant", "Ask in plain words, or by voice", BrainCircuit, "text-rose-500 dark:text-rose-400 bg-rose-500/15", patient("ai")],
    ["Multilingual Support", "Questions in 7 Indian languages", Globe, "text-teal-600 dark:text-teal-300 bg-teal-500/15", patient("ai")],
  ];
  return (
    <div className={`grid grid-cols-3 gap-2.5 sm:gap-4 xl:grid-cols-6 ${className}`}>
      {tiles.map(([title, note, Icon, tone, link]) => (
        <Link key={title} {...link} className="flex flex-col items-center rounded-2xl border border-sc-border bg-sc-surface px-2.5 py-4 text-center shadow-clinical hover:border-sc-primary/60 sm:px-3 sm:py-5">
          <span className={`flex h-12 w-12 items-center justify-center rounded-full ${tone}`}>
            <Icon className="h-6 w-6" />
          </span>
          <span className="mt-2.5 max-w-[8.5rem] text-[13px] font-semibold leading-snug sm:mt-3 sm:text-sm">{title}</span>
          <span className="mt-1 hidden text-xs text-sc-muted sm:block">{note}</span>
        </Link>
      ))}
    </div>
  );
}

export function RecordsBanner({ className = "" }) {
  const patient = usePatientLink();
  return (
    <section className={`overflow-hidden rounded-2xl border border-sc-border bg-sc-surface shadow-clinical md:flex md:items-stretch ${className}`}>
      <div className="relative h-36 shrink-0 overflow-hidden md:h-auto md:w-[32%] md:[mask-image:linear-gradient(90deg,#000_66%,transparent)]">
        <img src={recordsPhoto} alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover object-left-bottom" />
        <svg viewBox="0 0 64 72" aria-hidden="true" className="absolute left-[68%] top-1/2 h-24 w-[5.4rem] -translate-x-1/2 -translate-y-1/2 drop-shadow-[0_10px_24px_rgb(8_30_90/0.6)]">
          <path d="M32 3 59 13v21c0 18-12 29-27 35C17 63 5 52 5 34V13Z" fill="#2563eb" stroke="#bfdbfe" strokeWidth="3" />
          <path d="M32 3 59 13v21c0 18-12 29-27 35Z" fill="#1d4ed8" opacity="0.65" />
          <path d="M32 22v26M19 35h26" stroke="#fff" strokeWidth="8" strokeLinecap="round" />
        </svg>
      </div>
      <div className="flex-1 p-5 sm:p-7">
        <h2 className="text-xl font-bold tracking-tight">
          Your Health Records, <span className="text-sc-accent">Always With You</span>
        </h2>
        <p className="mt-1.5 max-w-xl text-sm text-sc-muted">Keep reports, prescriptions and your health history in one encrypted place, and open them from any device after signing in.</p>
        <Link {...patient("vault")} className="mt-4 inline-flex items-center gap-2 rounded-full bg-sc-primary px-5 py-2.5 text-sm font-semibold text-white hover:bg-sc-primary-hover">
          Manage Records <ArrowRight className="h-4 w-4" />
        </Link>
      </div>
      <ul className="flex flex-wrap gap-x-6 gap-y-3 px-5 pb-6 text-sm sm:px-7 md:my-7 md:w-[15.5rem] md:shrink-0 md:flex-col md:justify-center md:border-l md:border-sc-border md:pb-0">
        {["Secure & Private", "Easy Access", "Share with Doctors"].map((point) => (
          <li key={point} className="flex items-center gap-2.5">
            <span className="flex h-5 w-5 items-center justify-center rounded-full bg-sc-success text-white">
              <Check className="h-3.5 w-3.5" strokeWidth={3} />
            </span>
            {point}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Calls back once the element comes near the screen, so a live map does not load before anybody scrolls to it. */
export function useOnScreen() {
  const ref = useRef(null);
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const observer = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting), { rootMargin: "200px" });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return [ref, visible];
}
