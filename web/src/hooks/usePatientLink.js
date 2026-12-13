import { homeRouteFor, useAuth } from "../context/AuthContext";

/**
 * Links from public pages into the patient dashboard: (tab, query) => props for <Link>.
 * Without a session the visitor signs in first and then lands on that tab.
 */
export function usePatientLink() {
  const { user } = useAuth();
  return (tab, query = "") => {
    const path = `/dashboard/patient?tab=${tab}${query ? `&q=${encodeURIComponent(query)}` : ""}`;
    if (!user) return { to: "/login", state: { from: path } };
    return { to: user.role === "patient" ? path : homeRouteFor(user) };
  };
}
