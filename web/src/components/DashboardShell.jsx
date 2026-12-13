import React, { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ChevronDown, Home, LogOut, MapPin, Menu, Phone, Search, ShieldAlert, UserCog, X } from "lucide-react";
import { effectiveRole, useAuth } from "../context/AuthContext";
import { BrandMark, TAGLINE } from "./Brand";
import { NotificationBell, useDismiss } from "./NotificationBell";
import { ThemeSwitch } from "./ThemeToggle";

const ROLE_LABELS = {
  patient: "Patient",
  doctor: "Doctor",
  hospital_admin: "Hospital administrator",
  hospital_staff: "Hospital staff",
  ambulance_driver: "Ambulance driver",
  fleet_operator: "Demo fleet operator",
  diagnostic_admin: "Diagnostic centre",
  pharmacy_admin: "Pharmacy",
  super_admin: "Super admin",
};

export function initialsOf(name) {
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
    <span aria-hidden="true" className={`inline-flex shrink-0 items-center justify-center rounded-full bg-sc-primary/10 font-bold text-sc-primary ${className}`}>
      {initialsOf(name)}
    </span>
  );
}

function NavItems({ items, activeTab, onSelect }) {
  let lastGroup = null;
  return items.map((item) => {
    const heading = item.group && item.group !== lastGroup ? item.group : null;
    lastGroup = item.group || lastGroup;
    const active = activeTab === item.id;
    return (
      <React.Fragment key={item.id}>
        {heading && <p className="px-3.5 pb-1 pt-4 text-[12px] font-medium text-slate-400">{heading}</p>}
        <button
          type="button"
          aria-current={active ? "page" : undefined}
          onClick={() => onSelect(item.id)}
          className={`flex w-full items-center justify-between gap-2 rounded-2xl px-3.5 py-2.5 text-left text-sm font-medium ${
            active ? "bg-gradient-to-r from-blue-600 to-blue-600/40 text-white" : "text-slate-300 hover:bg-white/[0.06] hover:text-white"
          }`}
        >
          <span className="flex min-w-0 items-center gap-3 [&_svg]:h-[18px] [&_svg]:w-[18px] [&_svg]:shrink-0 [&_svg]:!text-current">
            {item.icon}
            <span className="truncate">{item.label}</span>
          </span>
          {item.badge ? <span className="rounded-full bg-sc-danger px-1.5 py-0.5 text-[11px] font-bold leading-none text-white">{item.badge}</span> : null}
        </button>
      </React.Fragment>
    );
  });
}

function SidePanel({ navItems, activeTab, onSelect, onLogout, showEmergency }) {
  return (
    <>
      <Link to="/" className="flex flex-col items-center px-5 pb-4 pt-6 text-center" aria-label="SMARTCARE home page">
        <BrandMark className="h-12 w-12" />
        <span className="mt-2 text-lg font-extrabold tracking-wide text-white">SMARTCARE</span>
        <span className="mt-0.5 max-w-[11rem] text-[11px] leading-4 text-slate-400">{TAGLINE}</span>
      </Link>
      <nav aria-label="Main" className="sc-nav-scroll min-h-0 flex-1 space-y-0.5 overflow-y-auto px-3 pb-3">
        <NavItems items={navItems} activeTab={activeTab} onSelect={onSelect} />
      </nav>
      <div className="space-y-3 border-t border-white/10 p-4">
        <ThemeSwitch />
        {showEmergency && (
          <a href="tel:112" className="flex items-center gap-3 rounded-2xl bg-white/[0.06] p-3 text-white hover:bg-white/10">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-sc-danger">
              <Phone className="h-4 w-4" />
            </span>
            <span className="text-xs leading-4">
              <span className="block font-bold">Emergency? Call 112</span>
              <span className="text-slate-400">SMARTCARE is a student prototype</span>
            </span>
          </a>
        )}
        <button type="button" onClick={onLogout} className="flex w-full items-center justify-center gap-2 rounded-2xl py-2 text-xs font-semibold text-slate-300 hover:bg-white/[0.06] hover:text-white">
          <LogOut className="h-4 w-4" /> Sign out
        </button>
      </div>
    </>
  );
}

function ProfileMenu({ user, accountTab, onTabChange, onLogout }) {
  const [open, setOpen] = useState(false);
  const ref = useDismiss(open, () => setOpen(false));
  const roleName = ROLE_LABELS[effectiveRole(user)] || user?.role;
  const item = "flex w-full items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-xs font-semibold hover:bg-sc-elevated";
  return (
    <div ref={ref} className="relative">
      <button type="button" aria-label="Your account" aria-expanded={open} onClick={() => setOpen(!open)} className="flex items-center gap-2.5 rounded-full py-0.5 pl-0.5 pr-0.5 hover:bg-sc-elevated md:pr-3">
        <Avatar name={user?.full_name} />
        <span className="hidden max-w-[10rem] text-left leading-tight md:block">
          <span className="block truncate text-sm font-semibold">{user?.full_name}</span>
          <span className="block truncate text-[12px] text-sc-muted">{roleName}</span>
        </span>
        <ChevronDown className="hidden h-4 w-4 text-sc-muted md:block" />
      </button>
      {open && (
        <div className="absolute right-0 top-[calc(100%+8px)] z-50 w-60 rounded-2xl border border-sc-border bg-sc-surface p-2 shadow-clinical-lg">
          <div className="px-3 py-2 md:hidden">
            <p className="truncate text-sm font-semibold">{user?.full_name}</p>
            <p className="text-[12px] text-sc-muted">{roleName}</p>
          </div>
          {accountTab && (
            <button
              type="button"
              className={item}
              onClick={() => {
                setOpen(false);
                onTabChange(accountTab);
              }}
            >
              <UserCog className="h-4 w-4" /> Account settings
            </button>
          )}
          <Link to="/" className={item}>
            <Home className="h-4 w-4" /> Home page
          </Link>
          <button type="button" className={`${item} text-sc-danger`} onClick={onLogout}>
            <LogOut className="h-4 w-4" /> Sign out
          </button>
        </div>
      )}
    </div>
  );
}

/**
 * The frame of every dashboard: navy side panel, top bar and content.
 *
 * navItems: [{ id, label, icon, badge?, group? }]. Optional: onSearch(text) shows the search field,
 * location = { label, onClick, title } shows the place button, hideTitle is for pages with their own heading.
 */
export function DashboardShell({ title, subtitle, navItems = [], activeTab, onTabChange, onSearch, searchPlaceholder, location, hideTitle = false, children }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const ids = navItems.map((n) => n.id);
  const accountTab = ["settings", "account", "profile"].find((id) => ids.includes(id));

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [open]);

  const handleLogout = () => {
    logout();
    navigate("/login");
  };
  const select = (id) => {
    setOpen(false);
    onTabChange?.(id);
    window.scrollTo({ top: 0 });
  };
  const panel = { navItems, activeTab, onSelect: select, onLogout: handleLogout, showEmergency: user?.role === "patient" };

  return (
    <div className="flex min-h-screen bg-sc-bg text-sc-text">
      <aside className="sticky top-0 hidden h-screen w-[264px] shrink-0 p-3 pr-0 lg:block">
        <div className="flex h-full flex-col overflow-hidden rounded-3xl bg-sc-nav shadow-clinical-lg ring-1 ring-white/5">
          <SidePanel {...panel} />
        </div>
      </aside>

      {open && (
        <div className="fixed inset-0 z-[1200] lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <div className="absolute inset-0 bg-black/60" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 flex w-[min(19rem,86vw)] flex-col bg-sc-nav">
            <button type="button" onClick={() => setOpen(false)} aria-label="Close menu" className="absolute right-3 top-3 rounded-full p-2 text-slate-300 hover:bg-white/10">
              <X className="h-5 w-5" />
            </button>
            <SidePanel {...panel} />
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-[1100] flex items-center gap-2 bg-sc-bg/90 px-4 py-3 backdrop-blur-md sm:gap-3 sm:px-6">
          <button type="button" onClick={() => setOpen(true)} className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full border border-sc-border bg-sc-surface lg:hidden" aria-label="Menu">
            <Menu className="h-[18px] w-[18px]" />
          </button>
          {onSearch ? (
            <form
              role="search"
              onSubmit={(e) => {
                e.preventDefault();
                if (query.trim()) onSearch(query.trim());
              }}
              className="flex h-11 min-w-0 flex-1 items-center gap-2.5 rounded-full border border-sc-border bg-sc-surface px-4 focus-within:border-sc-primary lg:max-w-2xl"
            >
              <Search className="h-[18px] w-[18px] shrink-0 text-sc-muted" />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                maxLength={100}
                aria-label={searchPlaceholder || "Search"}
                placeholder={searchPlaceholder || "Search"}
                className="w-full min-w-0 bg-transparent text-sm outline-none placeholder:text-sc-muted"
              />
            </form>
          ) : (
            <div className="min-w-0 flex-1">
              <h1 className="truncate text-base font-bold sm:text-xl">{title}</h1>
              {subtitle && <p className="hidden truncate text-xs text-sc-muted sm:block">{subtitle}</p>}
            </div>
          )}
          <div className="ml-auto flex shrink-0 items-center gap-2 sm:gap-3">
            {location && (
              <button type="button" onClick={location.onClick} title={location.title} className="hidden h-11 items-center gap-2 rounded-full border border-sc-border bg-sc-surface px-4 text-sm font-medium hover:bg-sc-elevated xl:inline-flex">
                <MapPin className="h-4 w-4 text-sc-primary" /> <span className="max-w-[11rem] truncate">{location.label}</span>
              </button>
            )}
            <NotificationBell onViewAll={ids.includes("notifications") ? () => select("notifications") : undefined} />
            <ProfileMenu user={user} accountTab={accountTab} onTabChange={select} onLogout={handleLogout} />
          </div>
        </header>

        {user?.verification_status === "pending_verification" && (
          <div role="status" className="mx-4 mt-1 flex items-center gap-2.5 rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs font-medium text-sc-warning sm:mx-6">
            <ShieldAlert className="h-4 w-4 shrink-0" />
            <span>Waiting for verification: an administrator is checking your details. Some actions stay locked until then.</span>
          </div>
        )}

        <main className="flex-1 px-4 pb-8 pt-2 sm:px-6">
          {onSearch && !hideTitle && (
            <div className="mb-5 mt-1">
              <h1 className="text-xl font-bold sm:text-2xl">{title}</h1>
              {subtitle && <p className="mt-0.5 text-sm text-sc-muted">{subtitle}</p>}
            </div>
          )}
          {children}
        </main>
      </div>
    </div>
  );
}
