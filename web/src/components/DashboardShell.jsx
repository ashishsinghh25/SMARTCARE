import React, { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ChevronDown, Home, LogOut, MapPin, Menu, Phone, Search, ShieldAlert, UserCog, X } from "lucide-react";
import { effectiveRole, useAuth } from "../context/AuthContext";
import { Avatar } from "./Avatar";
import { NotificationBell, useDismiss } from "./NotificationBell";
import { ProjectCredit } from "./PublicFooter";
import { InstallAppButton } from "./InstallAppButton";
import { TopBar } from "./PublicHeader";
import { outlineButton, PhotoBand, SectionHead } from "./Sections";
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

function NavItems({ items, activeTab, onSelect }) {
  let lastGroup = null;
  return items.map((item) => {
    const heading = item.group && item.group !== lastGroup ? item.group : null;
    lastGroup = item.group || lastGroup;
    const active = activeTab === item.id;
    return (
      <React.Fragment key={item.id}>
        {heading && <p className="px-3.5 pb-1 pt-4 text-[12px] font-medium text-sc-muted">{heading}</p>}
        <button
          type="button"
          aria-current={active ? "page" : undefined}
          onClick={() => onSelect(item.id)}
          className={`flex w-full items-center justify-between gap-2 rounded-full px-3.5 py-2.5 text-left text-sm font-medium ${
            active ? "bg-sc-primary text-white" : "text-sc-text/85 hover:bg-sc-elevated hover:text-sc-text"
          }`}
        >
          <span className={`flex min-w-0 items-center gap-3 [&_svg]:h-[18px] [&_svg]:w-[18px] [&_svg]:shrink-0 ${active ? "[&_svg]:!text-white" : "[&_svg]:!text-sc-accent"}`}>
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
      <nav aria-label="Dashboard" className="sc-nav-scroll min-h-0 flex-1 space-y-0.5 overflow-y-auto p-3">
        <NavItems items={navItems} activeTab={activeTab} onSelect={onSelect} />
      </nav>
      <div className="space-y-2 border-t border-sc-border p-3">
        {showEmergency && (
          <div className="rounded-2xl bg-sc-danger/10 p-3">
            <p className="text-xs font-semibold">Emergency? Call now</p>
            <div className="mt-2 grid grid-cols-2 gap-2">
              {["112", "108"].map((number) => (
                <a key={number} href={`tel:${number}`} className="flex items-center justify-center gap-1.5 rounded-full bg-red-700 py-2 text-sm font-bold text-white hover:bg-red-600">
                  <Phone className="h-4 w-4" /> {number}
                </a>
              ))}
            </div>
          </div>
        )}
        <InstallAppButton inMenu className="flex w-full justify-center sm:hidden" />
        <button type="button" onClick={onLogout} className="flex w-full items-center justify-center gap-2 rounded-full py-2 text-xs font-semibold text-sc-muted hover:bg-sc-elevated hover:text-sc-text">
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
      <button type="button" aria-label="Your account" aria-expanded={open} onClick={() => setOpen(!open)} className="flex items-center gap-2.5 rounded-full p-0.5 hover:bg-sc-elevated lg:border lg:border-sc-border lg:bg-sc-surface lg:pr-3">
        <Avatar name={user?.full_name} />
        <span className="hidden max-w-[9rem] text-left leading-tight lg:block">
          <span className="block truncate text-sm font-semibold">{user?.full_name}</span>
          <span className="block truncate text-[12px] text-sc-muted">{roleName}</span>
        </span>
        <ChevronDown className="hidden h-4 w-4 text-sc-muted lg:block" />
      </button>
      {open && (
        <div className="absolute right-0 top-[calc(100%+8px)] z-50 w-60 rounded-2xl border border-sc-border bg-sc-surface p-2 shadow-clinical-lg">
          <div className="px-3 py-2 lg:hidden">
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
 * The frame of every dashboard: the top bar of the home page, the side panel and the content.
 *
 * navItems: [{ id, label, icon, badge?, group? }]; the first one is the start page and gets the picture band.
 * Optional: onSearch(text) shows the search field, location = { label, onClick, title } shows the place button,
 * hideTitle is for pages with their own heading.
 */
export function DashboardShell({ title, subtitle, navItems = [], activeTab, onTabChange, onSearch, searchPlaceholder, location, hideTitle = false, children }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const ids = navItems.map((n) => n.id);
  const accountTab = ["settings", "account", "profile"].find((id) => ids.includes(id));
  const current = navItems.find((n) => n.id === activeTab);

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
    <div className="sc-page min-h-screen text-sc-text">
      <TopBar
        wide
        before={
          <button type="button" onClick={() => setOpen(true)} className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-sc-border bg-sc-surface lg:hidden" aria-label="Menu">
            <Menu className="h-[18px] w-[18px]" />
          </button>
        }
      >
        <NotificationBell onViewAll={ids.includes("notifications") ? () => select("notifications") : undefined} />
        <ProfileMenu user={user} accountTab={accountTab} onTabChange={select} onLogout={handleLogout} />
      </TopBar>

      {open && (
        <div className="fixed inset-0 z-[1200] lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <div className="absolute inset-0 bg-black/60" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 flex w-[min(19rem,86vw)] flex-col border-r border-sc-border bg-sc-surface">
            <div className="flex items-center justify-between gap-2 border-b border-sc-border px-4 py-3">
              <ThemeSwitch />
              <button type="button" onClick={() => setOpen(false)} aria-label="Close menu" className="rounded-full p-2 hover:bg-sc-elevated">
                <X className="h-5 w-5" />
              </button>
            </div>
            <SidePanel {...panel} />
          </aside>
        </div>
      )}

      <div className="flex">
        <aside className="sticky top-[72px] hidden h-[calc(100vh-72px)] w-[256px] shrink-0 py-5 pl-5 lg:block">
          <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-sc-border bg-sc-surface shadow-clinical">
            <SidePanel {...panel} />
          </div>
        </aside>

        <main className="flex min-h-[calc(100vh-72px)] min-w-0 flex-1 flex-col px-4 pb-8 pt-5 sm:px-6">
          {user?.verification_status === "pending_verification" && (
            <div role="status" className="mb-5 flex items-center gap-2.5 rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs font-medium text-sc-warning">
              <ShieldAlert className="h-4 w-4 shrink-0" />
              <span>Waiting for verification: an administrator is checking your details. Some actions stay locked until then.</span>
            </div>
          )}
          {!hideTitle &&
            (current && current === navItems[0] ? (
              <PhotoBand className="mb-5 rounded-2xl border border-sc-border">
                <div className="flex min-h-[132px] flex-col justify-center px-5 py-6 sm:min-h-[150px] sm:px-8">
                  <SectionHead as="h1" eyebrow={ROLE_LABELS[effectiveRole(user)]} title={title} text={subtitle} className="max-w-xl" />
                </div>
              </PhotoBand>
            ) : (
              <SectionHead
                as="h1"
                className="mb-5"
                eyebrow={current?.group || "SMARTCARE"}
                title={title}
                text={subtitle}
                action={
                  onSearch && (
                    <div className="flex w-full items-center gap-2 md:w-auto">
                      <QuickSearch placeholder={searchPlaceholder} onSearch={onSearch} />
                      {location && (
                        <button type="button" onClick={location.onClick} title={location.title} className={`${outlineButton} hidden h-11 sm:inline-flex`}>
                          <MapPin className="h-4 w-4 text-sc-accent" /> <span className="max-w-[11rem] truncate">{location.label}</span>
                        </button>
                      )}
                    </div>
                  )
                }
              />
            ))}
          {children}
          <ProjectCredit className="mt-auto pt-10" />
        </main>
      </div>
    </div>
  );
}

/** The search field next to the heading of a page. */
function QuickSearch({ placeholder = "Search", onSearch }) {
  const [query, setQuery] = useState("");
  return (
    <form
      role="search"
      onSubmit={(e) => {
        e.preventDefault();
        if (query.trim()) onSearch(query.trim());
      }}
      className="flex h-11 min-w-0 flex-1 items-center gap-2.5 rounded-full border border-sc-border bg-sc-surface pl-4 pr-1 focus-within:border-sc-primary md:w-80 md:flex-none"
    >
      <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} maxLength={100} aria-label={placeholder} placeholder={placeholder} className="h-full w-full min-w-0 bg-transparent text-sm outline-none placeholder:text-sc-muted" />
      <button type="submit" aria-label="Search" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-sc-primary text-white hover:bg-sc-primary-hover">
        <Search className="h-4 w-4" />
      </button>
    </form>
  );
}
