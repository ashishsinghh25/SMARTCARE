import React from "react";
import { AmbulanceDriverDashboard } from "../components/AmbulanceDriverDashboard";
import { effectiveRole, useAuth } from "../context/AuthContext";
import { StaffFleetDashboard } from "./StaffFleetDashboard";

/** Hospital staff and ambulance drivers share one sign-in area with different screens. */
export function StaffDashboard() {
  const { user } = useAuth();
  return effectiveRole(user) === "ambulance_driver" ? <AmbulanceDriverDashboard /> : <StaffFleetDashboard />;
}
