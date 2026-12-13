import React from "react";
import { Link, NavLink } from "react-router-dom";
import { homeRouteFor, useAuth } from "../context/AuthContext";
import { BrandMark } from "./Brand";
import { ThemeToggle } from "./ThemeToggle";

/** Top bar of the pages that everybody can open (home, hospital search, hospital page). */
export function PublicHeader() {
  const { user } = useAuth();
  const link = ({ isActive }) => `rounded-full px-4 py-2 ${isActive ? "bg-sc-elevated text-sc-text" : "text-sc-muted hover:text-sc-text"}`;
  return (
    <header className="sticky top-0 z-[1100] border-b border-sc-border bg-sc-surface/90 backdrop-blur-md">
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
        <Link to="/" className="flex items-center gap-2.5" aria-label="SMARTCARE home page">
          <BrandMark className="h-9 w-9" />
          <span className="text-base font-extrabold tracking-wide sm:text-lg">SMARTCARE</span>
        </Link>
        <nav aria-label="Main" className="hidden items-center gap-1 text-sm font-medium md:flex">
          <NavLink to="/" end className={link}>
            Home
          </NavLink>
          <NavLink to="/hospitals" className={link}>
            Hospitals
          </NavLink>
        </nav>
        <div className="flex items-center gap-2 text-sm font-semibold">
          <ThemeToggle />
          {user ? (
            <Link to={homeRouteFor(user)} className="rounded-full bg-sc-primary px-4 py-2.5 text-white hover:bg-sc-primary-hover sm:px-5">
              Dashboard
            </Link>
          ) : (
            <>
              <Link to="/login" className="rounded-full border border-sc-border px-4 py-2.5 hover:bg-sc-elevated sm:px-5">
                Sign in
              </Link>
              <Link to="/register" className="hidden rounded-full bg-sc-primary px-5 py-2.5 text-white hover:bg-sc-primary-hover sm:block">
                Create account
              </Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
