import React, { Suspense, lazy, useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { ThemeProvider } from "./context/ThemeContext";
import { AuthProvider, effectiveRole, homeRouteFor, useAuth } from "./context/AuthContext";
import { ErrorBoundary, NotFoundPage } from "./components/StatusViews";
import { LandingPage } from "./pages/LandingPage";
import { LoginPage } from "./pages/LoginPage";
import { SERVER_WAKING_EVENT } from "./services/api";

// Every other page is its own file, loaded when it is opened. A patient never downloads the admin pages.
const page = (load, name) => lazy(() => load().then((module) => ({ default: module[name] })));
const AboutPage = page(() => import("./pages/AboutPage"), "AboutPage");
const RegisterPage = page(() => import("./pages/RegisterPage"), "RegisterPage");
const ForgotPasswordPage = page(() => import("./pages/ForgotPasswordPage"), "ForgotPasswordPage");
const ResetPasswordPage = page(() => import("./pages/ResetPasswordPage"), "ResetPasswordPage");
const LiveTrackPage = page(() => import("./pages/LiveTrackPage"), "LiveTrackPage");
const SharedBookingTrackPage = page(() => import("./pages/SharedBookingTrackPage"), "SharedBookingTrackPage");
const EmergencyIdPage = page(() => import("./pages/EmergencyIdPage"), "EmergencyIdPage");
const HospitalDiscoveryPage = page(() => import("./pages/HospitalDiscoveryPage"), "HospitalDiscoveryPage");
const HospitalProfilePage = page(() => import("./pages/HospitalProfilePage"), "HospitalProfilePage");
const PatientDashboard = page(() => import("./dashboards/PatientDashboard"), "PatientDashboard");
const DoctorDashboard = page(() => import("./dashboards/DoctorDashboard"), "DoctorDashboard");
const HospitalDashboard = page(() => import("./dashboards/HospitalDashboard"), "HospitalDashboard");
const StaffDashboard = page(() => import("./dashboards/StaffDashboard"), "StaffDashboard");
const DiagnosticDashboard = page(() => import("./dashboards/DiagnosticDashboard"), "DiagnosticDashboard");
const PharmacyDashboard = page(() => import("./dashboards/PharmacyDashboard"), "PharmacyDashboard");
const AmbulanceOperations = page(() => import("./dashboards/AmbulanceOperations"), "AmbulanceOperations");
const SuperAdminDashboard = page(() => import("./dashboards/SuperAdminDashboard"), "SuperAdminDashboard");

const Loading = () => <div className="p-10 text-center text-sm">Loading SMARTCARE...</div>;

/** The free server sleeps when nobody uses it. Without this note the first page would look broken. */
function ServerWaking() {
  const [waking, setWaking] = useState(false);
  useEffect(() => {
    const onChange = (event) => setWaking(event.detail);
    window.addEventListener(SERVER_WAKING_EVENT, onChange);
    return () => window.removeEventListener(SERVER_WAKING_EVENT, onChange);
  }, []);
  if (!waking) return null;
  return (
    <div role="status" className="fixed inset-x-4 bottom-4 z-[2000] mx-auto max-w-md rounded-2xl border border-sc-border bg-sc-surface p-4 text-sm text-sc-text shadow-clinical">
      <p className="font-semibold">The server is waking up</p>
      <p className="mt-1 text-sc-muted">It sleeps when nobody uses it. This can take about a minute. Please keep this page open.</p>
    </div>
  );
}

// Route guard: signed-in users only, and only the listed roles. Anyone else is sent to their own
// dashboard. This is a convenience for the screen; the backend checks every request itself.
function Protected({ roles, children }) {
  const { user, loading, connectionError, refresh } = useAuth();
  const { pathname, search } = useLocation();
  if (loading) return <Loading />;
  if (!user && connectionError) {
    // The session may still be valid: the server just could not be reached. Offer a retry instead
    // of sending the user to the login page.
    return (
      <div className="flex min-h-screen items-center justify-center bg-sc-bg p-6 text-sc-text">
        <div role="alert" className="max-w-md rounded-2xl border border-sc-border bg-sc-surface p-6 text-center">
          <p className="font-display text-base font-bold">Cannot reach the SMARTCARE server</p>
          <p className="mt-2 text-xs text-sc-muted">{connectionError}</p>
          <button type="button" onClick={refresh} className="mt-4 rounded-full bg-sc-primary px-4 py-2 text-xs font-bold text-white">
            Try again
          </button>
        </div>
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace state={{ from: pathname + search }} />;
  if (roles && !roles.includes(effectiveRole(user))) {
    const home = homeRouteFor(user);
    return <Navigate to={home === "/" ? "/" : home} replace />;
  }
  return children;
}

// A crash on one page shows a message; moving to another page clears it.
function RoutedBoundary({ children }) {
  const location = useLocation();
  return <ErrorBoundary resetKey={location.pathname}>{children}</ErrorBoundary>;
}

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
          <RoutedBoundary>
            <Suspense fallback={<Loading />}>
              <Routes>
                <Route path="/" element={<LandingPage />} />
                <Route path="/login" element={<LoginPage />} />
                <Route path="/register" element={<RegisterPage />} />
                <Route path="/forgot-password" element={<ForgotPasswordPage />} />
                <Route path="/reset-password" element={<ResetPasswordPage />} />
                <Route path="/about" element={<AboutPage />} />
                <Route path="/track/booking/:token" element={<SharedBookingTrackPage />} />
                <Route path="/track/:tripId" element={<LiveTrackPage />} />
                <Route path="/emergency" element={<EmergencyIdPage />} />
                <Route path="/hospitals" element={<HospitalDiscoveryPage />} />
                <Route path="/hospitals/:hospitalId" element={<HospitalProfilePage />} />
                <Route path="/dashboard/patient" element={<Protected roles={["patient"]}><PatientDashboard /></Protected>} />
                <Route path="/dashboard/doctor" element={<Protected roles={["doctor"]}><DoctorDashboard /></Protected>} />
                <Route path="/dashboard/hospital" element={<Protected roles={["hospital_admin"]}><HospitalDashboard /></Protected>} />
                <Route path="/dashboard/staff" element={<Protected roles={["hospital_staff"]}><StaffDashboard /></Protected>} />
                <Route path="/dashboard/driver" element={<Protected roles={["ambulance_driver"]}><StaffDashboard /></Protected>} />
                <Route path="/dashboard/diagnostics" element={<Protected roles={["diagnostic_admin"]}><DiagnosticDashboard /></Protected>} />
                <Route path="/dashboard/pharmacy" element={<Protected roles={["pharmacy_admin"]}><PharmacyDashboard /></Protected>} />
                <Route path="/dashboard/admin" element={<Protected roles={["super_admin"]}><SuperAdminDashboard /></Protected>} />
                <Route path="/dashboard/ambulance-operations" element={<Protected roles={["super_admin", "fleet_operator"]}><AmbulanceOperations /></Protected>} />
                <Route path="/dashboard" element={<Protected><DashboardHome /></Protected>} />
                <Route path="*" element={<NotFoundPage />} />
              </Routes>
            </Suspense>
          </RoutedBoundary>
          <ServerWaking />
        </BrowserRouter>
      </AuthProvider>
    </ThemeProvider>
  );
}

// "/dashboard" on its own: send the user to their role's dashboard.
function DashboardHome() {
  const { user } = useAuth();
  return <Navigate to={homeRouteFor(user)} replace />;
}
