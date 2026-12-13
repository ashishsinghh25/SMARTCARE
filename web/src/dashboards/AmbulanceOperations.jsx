import React from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Ambulance, LayoutDashboard, MapPinned, Route, SlidersHorizontal } from "lucide-react";
import { DashboardShell } from "../components/DashboardShell";
import { effectiveRole, useAuth } from "../context/AuthContext";
import { DemoFleetPanel } from "./DemoFleetPanel";

const PAGES = {
  live: ["Live map", <MapPinned />, "Ambulance operations", "All simulated ambulances and what they are doing now"],
  vehicles: ["Vehicles", <Ambulance />, "Vehicles", "Status, speed, driver and booking of every demo ambulance"],
  trips: ["Trips", <Route />, "Trips", "Running and finished demo bookings"],
  settings: ["Simulation", <SlidersHorizontal />, "Simulation", "Size, area and speed of the demonstration"],
};

/** Full-page operations dashboard of the demo fleet, for super administrators and the demo fleet operator. */
export function AmbulanceOperations() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const view = PAGES[params.get("view")] ? params.get("view") : "live";
  const navItems = Object.entries(PAGES).map(([id, [label, icon]]) => ({ id, label, icon, group: "Demo fleet" }));
  if (effectiveRole(user) === "super_admin") navItems.push({ id: "admin", label: "Administrator", icon: <LayoutDashboard />, group: "SMARTCARE" });
  return (
    <DashboardShell
      title={PAGES[view][2]}
      subtitle={PAGES[view][3]}
      navItems={navItems}
      activeTab={view}
      onTabChange={(id) => (id === "admin" ? navigate("/dashboard/admin") : setParams(id === "live" ? {} : { view: id }))}
    >
      <DemoFleetPanel view={view} />
    </DashboardShell>
  );
}
