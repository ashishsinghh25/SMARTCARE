import React from "react";
import { useParams } from "react-router-dom";
import { LiveBookingTracker } from "../components/LiveBookingTracker";
import { PublicFooter } from "../components/PublicFooter";
import { PublicHeader } from "../components/PublicHeader";

// Read-only tracking page opened from a link the patient chose to share (e.g. with an emergency
// contact). It never shows the pickup address, pickup coordinates or phone numbers.
export function SharedBookingTrackPage() {
  const { token } = useParams();
  return (
    <div className="sc-page flex min-h-screen flex-col text-sc-text">
      <PublicHeader />
      <main className="w-full flex-1 mx-auto max-w-6xl space-y-5 px-4 py-6 sm:px-6">
        <h1 className="text-2xl font-extrabold tracking-tight">Shared ambulance tracking</h1>
        <LiveBookingTracker shareToken={token} heightClass="h-[380px] sm:h-[520px]" />
      </main>
      <PublicFooter />
    </div>
  );
}
