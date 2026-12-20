import React from "react";
import { Link } from "react-router-dom";
import { Heart } from "lucide-react";
import { BrandLockup } from "./Brand";

const LINKS = [
  ["/about", "About Us"],
  ["/about#privacy", "Privacy Policy"],
  ["/about#terms", "Terms of Service"],
  ["/about#contact", "Contact"],
];

/** The last line of every page: who made SMARTCARE. */
export function ProjectCredit({ className = "" }) {
  return (
    <p className={`text-center text-xs text-sc-muted ${className}`}>
      Just a student <abbr title="Design Thinking and Innovation" className="no-underline">DTI</abbr> project · Made by SNPSU students, Bangalore · 26CSE14
    </p>
  );
}

/** The foot of every page. It stays dark in both themes, like the picture at the top of the home page. */
export function PublicFooter() {
  return (
    <footer className="dark relative overflow-hidden border-t border-sc-border bg-sc-night text-sc-text">
      <svg viewBox="0 0 1440 160" preserveAspectRatio="none" aria-hidden="true" className="pointer-events-none absolute inset-0 h-full w-full text-sc-primary" fill="none" stroke="currentColor">
        <path d="M0 96C240 20 420 140 720 84S1180 10 1440 70" opacity="0.35" vectorEffect="non-scaling-stroke" />
        <path d="M0 120C280 60 460 160 760 110S1200 60 1440 108" opacity="0.18" vectorEffect="non-scaling-stroke" />
      </svg>
      <div className="relative mx-auto max-w-7xl px-4 py-8 sm:px-6">
        <div className="flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
          <Link to="/" aria-label="SMARTCARE home page">
            <BrandLockup />
          </Link>
          <nav aria-label="About SMARTCARE" className="flex flex-wrap gap-x-5 gap-y-2 text-sm text-sc-muted">
            {LINKS.map(([to, label]) => (
              <Link key={to} to={to} className="hover:text-sc-text hover:underline">
                {label}
              </Link>
            ))}
          </nav>
          <p className="flex items-center gap-2 text-sm">
            Made for a healthier India <Heart className="h-4 w-4 fill-red-500 text-red-500" aria-hidden="true" />
          </p>
        </div>
        <p className="mt-6 border-t border-sc-border pt-4 text-xs text-sc-muted">
          A student project, not an emergency service. In an emergency call{" "}
          <a href="tel:112" className="font-bold text-sc-text hover:underline">
            112
          </a>{" "}
          or{" "}
          <a href="tel:108" className="font-bold text-sc-text hover:underline">
            108
          </a>
          . Places and maps: ©{" "}
          <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer" className="underline hover:text-sc-text">
            OpenStreetMap contributors
          </a>{" "}
          and{" "}
          <Link to="/about#credits" className="underline hover:text-sc-text">
            other sources
          </Link>
          .
        </p>
        <ProjectCredit className="mt-4" />
      </div>
    </footer>
  );
}
