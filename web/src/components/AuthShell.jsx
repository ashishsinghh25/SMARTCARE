import React from "react";
import { Link } from "react-router-dom";
import { Phone } from "lucide-react";
import duskPhoto from "../assets/home/hospital-dusk-phone.webp";
import { BrandLockup } from "./Brand";
import { ProjectCredit } from "./PublicFooter";
import { ThemeSwitch } from "./ThemeToggle";

export const authInput = "h-12 w-full rounded-xl border border-sc-border bg-sc-elevated px-4 text-sm outline-none focus:border-sc-primary";
export const authButton = "h-12 w-full rounded-full bg-sc-primary text-sm font-semibold text-white hover:bg-sc-primary-hover disabled:opacity-60";

/** Frame of the sign-in pages: the photo panel on large screens, the form column, and the 112 line. */
export function AuthShell({ children }) {
  return (
    <div className="sc-page min-h-screen p-3 text-sc-text lg:grid lg:grid-cols-12">
      <div className="dark relative hidden overflow-hidden rounded-2xl border border-sc-border bg-sc-night text-sc-text lg:col-span-5 lg:block">
        <img src={duskPhoto} alt="" className="absolute inset-x-0 bottom-0 h-[62%] w-full object-cover object-[40%_50%]" />
        <div aria-hidden="true" className="absolute inset-x-0 bottom-0 h-[62%] bg-gradient-to-b from-sc-night via-sc-night/25 to-sc-night/40" />
        <div className="relative space-y-12 p-10">
          <Link to="/" className="inline-block" aria-label="SMARTCARE home page">
            <BrandLockup />
          </Link>
          <div>
            <h2 className="max-w-md text-4xl font-extrabold leading-[1.1] tracking-tight">
              Your Health, Our <span className="text-sc-accent">Priority</span>
            </h2>
            <p className="mt-4 max-w-sm text-sm text-sc-muted">Your appointments, reports and bookings are waiting inside. Only you decide which doctor can open a report, and you can stop sharing at any time.</p>
          </div>
        </div>
      </div>

      <div className="flex min-h-[calc(100vh-1.5rem)] flex-col px-3 py-4 sm:px-8 lg:col-span-7">
        <div className="flex items-center justify-between">
          <Link to="/" className="lg:invisible" aria-label="SMARTCARE home page">
            <BrandLockup markClass="h-9 w-9" taglineClass="hidden" />
          </Link>
          <ThemeSwitch />
        </div>

        <div className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center py-8">{children}</div>

        <p className="flex items-center justify-center gap-2 text-center text-xs text-sc-muted">
          <Phone className="h-3.5 w-3.5 text-sc-danger" /> In an emergency call{" "}
          <a href="tel:112" className="font-bold text-sc-danger">
            112
          </a>
        </p>
        <ProjectCredit className="mt-2" />
      </div>
    </div>
  );
}

/** Message box of the sign-in pages: "error" (red), "warning" (amber) or "success" (green). */
export function AuthNotice({ type = "error", children }) {
  const look = {
    error: "border-red-500/30 bg-red-500/10 text-sc-danger",
    warning: "border-amber-500/30 bg-amber-500/10 text-sc-warning",
    success: "border-emerald-500/30 bg-emerald-500/10 text-sc-success",
  }[type];
  return (
    <div role={type === "error" ? "alert" : "status"} className={`mt-5 rounded-xl border px-4 py-3 text-sm ${look}`}>
      {children}
    </div>
  );
}
