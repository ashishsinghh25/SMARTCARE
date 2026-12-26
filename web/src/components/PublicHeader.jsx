import React, { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { Ambulance, ChevronDown, ClipboardPlus, Hospital, Menu, Phone, Stethoscope, X } from "lucide-react";
import { homeRouteFor, useAuth } from "../context/AuthContext";
import { usePatientLink } from "../hooks/usePatientLink";
import { BrandLockup } from "./Brand";
import { InstallAppButton } from "./InstallAppButton";
import { useDismiss } from "./NotificationBell";
import { ThemeSwitch } from "./ThemeToggle";

// label, icon, tab in the patient dashboard, address for everybody else
const MAIN_LINKS = [
  ["Hospitals", Hospital, "hospitals", "/hospitals"],
  ["Doctors", Stethoscope, "doctors", "/#doctors"],
  ["Ambulance", Ambulance, "ambulance", "/#ambulance"],
  ["Health Records", ClipboardPlus, "vault", "/#records"],
];

function useMainLinks() {
  const { user } = useAuth();
  const { pathname, search } = useLocation();
  return MAIN_LINKS.map(([label, Icon, tab, address]) => {
    const to = user?.role === "patient" ? `/dashboard/patient?tab=${tab}` : address;
    const active = pathname + search === to || (tab === "hospitals" && pathname.startsWith("/hospitals"));
    return { label, Icon, to, active };
  });
}

/** Everything else SMARTCARE offers, in three groups. [label, props for <Link>] */
function useExplore() {
  const patient = usePatientLink();
  return [
    [
      "Find care",
      [
        ["All hospitals", { to: "/hospitals" }],
        ["Open 24 hours for emergencies", { to: "/hospitals?emergency=1" }],
        ["Clinics", { to: "/hospitals?category=clinic" }],
        ["Diagnostic centres", { to: "/hospitals?category=diagnostic" }],
        ["Pharmacies", { to: "/hospitals?category=pharmacy" }],
      ],
    ],
    [
      "My health",
      [
        ["Appointments", patient("appointments")],
        ["Online visits", patient("online")],
        ["Lab tests", patient("labs")],
        ["Medicines and family", patient("care")],
        ["AI health assistant", patient("ai")],
        ["Blood donors", patient("blood")],
      ],
    ],
    [
      "For care providers",
      [
        ["Doctors", { to: "/register?role=doctor" }],
        ["Hospitals", { to: "/register?role=hospital_admin" }],
        ["Ambulance drivers", { to: "/register?role=ambulance_driver" }],
        ["Diagnostic centres", { to: "/register?role=diagnostic_admin" }],
        ["Pharmacies", { to: "/register?role=pharmacy_admin" }],
      ],
    ],
  ];
}

function ExploreGroups({ className }) {
  return (
    <div className={className}>
      {useExplore().map(([title, links]) => (
        <div key={title}>
          <p className="px-3 pb-1 text-xs font-semibold text-sc-muted">{title}</p>
          {links.map(([label, link]) => (
            <Link key={label} {...link} className="block rounded-lg px-3 py-2 text-sm font-medium hover:bg-sc-elevated">
              {label}
            </Link>
          ))}
        </div>
      ))}
    </div>
  );
}

function Explore() {
  const [open, setOpen] = useState(false);
  const ref = useDismiss(open, () => setOpen(false));
  const { key } = useLocation();
  useEffect(() => setOpen(false), [key]);
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="inline-flex h-10 items-center gap-1.5 rounded-full border border-sc-primary/40 bg-sc-primary/15 px-4 hover:bg-sc-primary/25"
      >
        Explore <ChevronDown className={`h-4 w-4 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && <ExploreGroups className="absolute left-0 top-[calc(100%+10px)] z-50 grid w-[40rem] grid-cols-3 gap-2 rounded-2xl border border-sc-border bg-sc-surface p-4 shadow-clinical-lg" />}
    </div>
  );
}

/**
 * The bar at the top of every page, public or not: brand, the same links, the theme switch and, as children,
 * what belongs to this page (sign in, or bell and account). before: a menu button for small screens.
 */
export function TopBar({ before, children, wide = false }) {
  const links = useMainLinks();
  return (
    <header className="sticky top-0 z-[1100] border-b border-sc-border bg-sc-bg/95 text-sc-text">
      <div className={`mx-auto flex h-16 items-center justify-between gap-3 px-4 sm:px-6 lg:h-[72px] ${wide ? "" : "max-w-7xl"}`}>
        <div className="flex min-w-0 items-center gap-3">
          {before}
          <Link to="/" aria-label="SMARTCARE home page">
            <BrandLockup markClass="h-8 w-8 min-[360px]:h-9 min-[360px]:w-9 lg:h-10 lg:w-10" taglineClass={wide ? "hidden min-[1400px]:block" : "hidden xl:block"} />
          </Link>
        </div>
        <nav aria-label="Main" className={`hidden items-center gap-1 text-sm font-medium ${wide ? "xl:flex" : "lg:flex"}`}>
          <Explore />
          {links.map(({ label, Icon, to, active }) => (
            <Link
              key={label}
              to={to}
              aria-current={active ? "page" : undefined}
              className={`inline-flex h-10 items-center gap-2 whitespace-nowrap rounded-full px-3 ${active ? "bg-sc-elevated" : "text-sc-text/85 hover:bg-sc-elevated hover:text-sc-text"}`}
            >
              <Icon className="h-4 w-4 text-sc-accent" /> {label}
            </Link>
          ))}
        </nav>
        <div className="flex shrink-0 items-center gap-2 sm:gap-3">
          {/* On a small phone there is no room next to the name: there it is in the menu. */}
          <InstallAppButton className={wide ? "hidden sm:inline-flex" : "hidden min-[400px]:inline-flex"} />
          <ThemeSwitch className="hidden sm:inline-flex" />
          {children}
        </div>
      </div>
    </header>
  );
}

/** Top bar of the pages that everybody can open. On a small screen the links open over the whole page. */
export function PublicHeader() {
  const { user } = useAuth();
  const links = useMainLinks();
  const { key } = useLocation();
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [key]);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => e.key === "Escape" && setOpen(false);
    const wide = window.matchMedia("(min-width: 1024px)");
    const onWide = () => wide.matches && setOpen(false);
    document.addEventListener("keydown", onKey);
    wide.addEventListener("change", onWide);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      wide.removeEventListener("change", onWide);
      document.body.style.overflow = "";
    };
  }, [open]);

  const account = user ? { to: homeRouteFor(user), label: "Dashboard" } : { to: "/login", label: "Sign in" };
  return (
    <>
      <TopBar>
        <Link to={account.to} className="inline-flex h-10 items-center rounded-full bg-sc-primary px-3.5 text-sm min-[360px]:px-4 font-semibold text-white hover:bg-sc-primary-hover sm:px-6">
          {account.label}
        </Link>
        <button
          type="button"
          aria-label={open ? "Close menu" : "Menu"}
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="inline-flex h-10 w-10 items-center justify-center rounded-full border border-sc-border bg-sc-surface lg:hidden"
        >
          {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </TopBar>
      {open && (
        <div className="sc-page fixed inset-x-0 bottom-0 top-16 z-[1090] overflow-y-auto px-4 pb-8 pt-4 text-sc-text lg:hidden">
          <nav aria-label="Main" className="grid grid-cols-2 gap-2 text-sm font-semibold">
            {links.map(({ label, Icon, to }) => (
              <Link key={label} to={to} className="flex items-center gap-2.5 rounded-xl border border-sc-border bg-sc-surface p-3.5">
                <Icon className="h-5 w-5 text-sc-accent" /> {label}
              </Link>
            ))}
          </nav>
          <div className="mt-3 grid grid-cols-2 gap-2 text-sm font-bold text-white">
            {[
              ["112", "All emergencies"],
              ["108", "Ambulance"],
            ].map(([number, words]) => (
              <a key={number} href={`tel:${number}`} className="flex items-center justify-center gap-2 rounded-full bg-sc-danger py-2.5">
                <Phone className="h-4 w-4" /> {number}
                <span className="text-xs font-medium">{words}</span>
              </a>
            ))}
          </div>
          <InstallAppButton inMenu className="mt-3 flex w-full justify-center" />
          <ExploreGroups className="mt-5 grid gap-5 sm:grid-cols-3" />
          <div className="mt-5 flex items-center justify-between rounded-xl border border-sc-border bg-sc-surface px-4 py-2.5 text-sm font-medium sm:hidden">
            Light or dark <ThemeSwitch />
          </div>
        </div>
      )}
    </>
  );
}
