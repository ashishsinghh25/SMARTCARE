import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { io } from "socket.io-client";
import { Ambulance, BellRing, Building2, CalendarCheck, ChartLine, CircleHelp, Droplet, FileHeart, FlaskConical, LayoutDashboard, Pill, Settings, ShieldCheck, ShoppingBag, Siren, Sparkles, Stethoscope, Umbrella, Video, Wallet } from "lucide-react";
import { AccountProfilePanel } from "../components/AccountProfilePanel";
import { AmbulanceBookingPanel } from "../components/AmbulanceBookingPanel";
import { BloodDonors } from "../components/BloodDonors";
import { DashboardShell } from "../components/DashboardShell";
import { Card, LoadProblems, NotificationsPanel, Segments } from "../components/PartnerUI";
import { ActionMessage, SectionState } from "../components/StatusViews";
import { ThemeChooser } from "../components/ThemeToggle";
import { VideoVisits } from "../components/VideoVisits";
import { useAuth } from "../context/AuthContext";
import { useUserLocation } from "../hooks/useUserLocation";
import { apiFetch, getSocketUrl, getToken } from "../services/api";
import { ConnectedServices } from "../components/ConnectedServices";
import { Assistant } from "./patient/Assistant";
import { FleetDemo } from "./patient/FleetDemo";
import { HealthRecords } from "./patient/HealthRecords";
import { Benefits, MedicinesFamily } from "./patient/PatientCare";
import { DoctorSearch, MyAppointments } from "./patient/PatientDoctors";
import { PatientEmergency } from "./patient/PatientEmergency";
import { PatientHome, upcomingAppointments } from "./patient/PatientHome";
import { PatientInsurance } from "./patient/PatientInsurance";
import { PatientHospitals } from "./patient/PatientHospitals";
import { PatientAnalytics, PatientHelp, SearchResults } from "./patient/PatientInsights";
import { PatientHistoryPanel } from "./PatientHistoryPanel";
import { PatientLabTests } from "./PatientLabTests";
import { PatientPharmacy } from "./PatientPharmacy";

const ACTIVE_BOOKING = new Set(["requested", "accepted", "on_the_way", "arrived", "patient_picked_up", "reached_hospital"]);
const DEMO_OVER = new Set(["completed", "cancelled"]);

// id -> [page title, subtitle]
const PAGES = {
  overview: ["Dashboard"],
  hospitals: ["Find hospitals", "Compare hospitals near you or search all of India."],
  doctors: ["Find doctors", "Choose a doctor and book a time that suits you."],
  appointments: ["Appointments", "Your visits: upcoming, past and cancelled."],
  online: ["Online visits", "Waiting room and video call with your doctor."],
  sos: ["Emergency services", "Emergency numbers, your medical ID and the SOS demonstration."],
  ambulance: ["Ambulance", "Book an ambulance and follow it live on the map."],
  blood: ["Blood donors", "Find donors, ask for blood, or become a donor."],
  vault: ["Health records", "Reports, scans and prescriptions in one encrypted place."],
  labs: ["Lab tests", "Book a test and get the report in your health records."],
  pharmacy: ["Pharmacy", "Demo orders: no payment is taken and nothing is delivered."],
  care: ["Medicines & family", "Your daily medicines and the people you care for."],
  insurance: ["Insurance", "Your policies, their end dates and your claims."],
  abha: ["ABHA & benefits", "Health ID (practice version) and offers."],
  ai: ["AI assistant", "Health questions answered in plain words, and a check of your lab reports."],
  analytics: ["Analytics", "Charts made only from your own entries."],
  notifications: ["Notifications", "Everything SMARTCARE has told you."],
  settings: ["Settings", "Account, appearance, medical profile and history."],
  help: ["Help & support", "Answers to common questions."],
  integrations: ["System status", "Which services are live and which are simulated."],
};

export function PatientDashboard() {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const query = params.get("q") || "";
  const wanted = params.get("tab") || "overview";
  const tab = PAGES[wanted] || (wanted === "search" && query) ? wanted : "overview";
  // Every page has its own address, so Refresh and the Back button work.
  const go = useCallback(
    (id, q = "") => {
      setParams(id === "overview" ? {} : q ? { tab: id, q } : { tab: id });
      window.scrollTo({ top: 0 });
    },
    [setParams]
  );

  const [message, setMessage] = useState(null);
  const [loaded, setLoaded] = useState(false);
  const [loadErrors, setLoadErrors] = useState([]);
  const [activeTrip, setActiveTrip] = useState(null);
  const [data, setData] = useState({
    profile: null,
    hospitals: [],
    doctors: [],
    appointments: [],
    records: [],
    labBookings: [],
    benefits: [],
    wallet: [],
    reminders: [],
    family: [],
    trips: [],
    ambulanceBookings: [],
    fleet: [],
    freeAmbulances: [],
    notifications: [],
  });

  const { coords, status, errorMessage, refreshLocation } = useUserLocation({
    autoDetect: true,
    watch: true,
    minMoveMeters: 500,
    minIntervalMs: 15000,
    onSignificantMove: (c) => {
      apiFetch(`/hospitals/nearby?lat=${c.lat}&lng=${c.lng}`, { auth: false })
        .then((res) => setData((d) => ({ ...d, hospitals: res.hospitals || [] })))
        .catch(() => {});
    },
  });
  const gps = { coords, status, error: errorMessage, refresh: refreshLocation };
  const coordsRef = useRef(null);
  coordsRef.current = coords;

  // Every module loads on its own (master prompt §5): a failing request is listed with a Retry
  // button, and all the other modules still show their data.
  const reload = useCallback(async () => {
    const here = coordsRef.current;
    const sources = [
      ["profile", "your profile", "/patients/profile", (r) => r.profile],
      ["hospitals", "nearby hospitals", here ? `/hospitals/nearby?lat=${here.lat}&lng=${here.lng}` : "/hospitals/nearby", (r) => r.hospitals],
      ["doctors", "doctors", "/doctors", (r) => r.doctors],
      ["appointments", "appointments", "/appointments", (r) => r.appointments],
      ["records", "health records", "/records", (r) => r.records],
      ["labBookings", "lab tests", "/labs/bookings", (r) => r.bookings],
      ["benefits", "benefits", "/benefits", (r) => r.benefits],
      ["wallet", "claimed offers", "/benefits/wallet", (r) => r.wallet],
      ["reminders", "medicine reminders", "/medicines/reminders", (r) => r.reminders],
      ["family", "family", "/patients/family", (r) => r.family_members],
      ["trips", "SOS demonstrations", "/emergency/requests", (r) => r.trips],
      ["ambulanceBookings", "ambulance bookings", "/ambulance/bookings", (r) => r.bookings],
      ["fleet", "demo ambulances", "/emergency/fleet/public", (r) => r.ambulances.filter((a) => a.is_simulated)],
      ["freeAmbulances", "free ambulances", "/ambulance/bookings/options", (r) => r.ambulances],
      ["notifications", "notifications", "/notifications", (r) => r.notifications],
    ];
    const results = await Promise.allSettled(sources.map(([, , path]) => apiFetch(path)));
    const next = {};
    const failed = [];
    results.forEach((result, i) => {
      const [key, label, , pick] = sources[i];
      if (result.status === "fulfilled") next[key] = pick(result.value) || (key === "profile" ? null : []);
      else failed.push({ label, message: result.reason?.message || "could not be loaded" });
    });
    // The location may have arrived meanwhile: keep the newer list, which has distances.
    if (!here && coordsRef.current) delete next.hospitals;
    setData((d) => ({ ...d, ...next }));
    const running = next.trips?.find((t) => !DEMO_OVER.has(t.status));
    if (running) setActiveTrip(running);
    setLoadErrors(failed);
    setLoaded(true);
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  // Follow the running SOS demonstration over Socket.IO.
  useEffect(() => {
    if (!activeTrip?.id) return undefined;
    const tripId = activeTrip.id;
    const socket = io(getSocketUrl());
    // The trip room is private: join (and re-join after a reconnect) with this patient's token.
    socket.on("connect", () => socket.emit("join_trip_tracking", { trip_id: tripId, token: getToken() }));
    const update = (payload, changes) => {
      if (payload.trip_id === tripId) setActiveTrip((prev) => (prev ? { ...prev, ...changes(prev) } : prev));
    };
    socket.on("ambulance_location_update", (p) =>
      update(p, (prev) => ({
        ambulance_lat: p.lat,
        ambulance_lng: p.lng,
        speed_kmh: p.speed_kmh ?? prev.speed_kmh,
        heading_deg: p.heading_deg ?? prev.heading_deg,
        eta_minutes: p.eta_minutes ?? prev.eta_minutes,
        road_distance_km: p.road_distance_km ?? prev.road_distance_km,
        status: p.status ?? prev.status,
        gps_label: p.gps_label ?? prev.gps_label,
        last_location_update: p.updated_at,
      }))
    );
    socket.on("trip_status_update", (p) => {
      update(p, (prev) => ({
        status: p.status,
        eta_minutes: p.eta_minutes ?? prev.eta_minutes,
        road_distance_km: p.road_distance_km ?? prev.road_distance_km,
        timeline: p.timeline ?? prev.timeline,
        tracking_active: p.tracking_active,
        simulation_running: p.status === "completed" ? false : prev.simulation_running,
      }));
      if (p.trip_id === tripId && p.status === "completed") setMessage({ type: "success", text: "SOS demonstration: the simulated ambulance has reached the hospital." });
    });
    return () => {
      socket.emit("leave_trip_tracking", { trip_id: tripId });
      socket.disconnect();
    };
  }, [activeTrip?.id]);

  const runningTrip = activeTrip && !DEMO_OVER.has(activeTrip.status) ? activeTrip : null;
  const activeBooking = data.ambulanceBookings.find((b) => ACTIVE_BOOKING.has(b.status)) || null;
  // ?q=demo: simulated ambulances. ?q=real: registered drivers, also the start while such a booking runs.
  const ambulances = ["demo", "real"].includes(query) ? query : !loaded ? null : activeBooking ? "real" : "demo";
  const upcomingCount = upcomingAppointments(data.appointments).length;

  const navItems = useMemo(
    () => [
      { id: "overview", label: "Dashboard", icon: <LayoutDashboard /> },
      { id: "hospitals", label: "Find Hospitals", icon: <Building2 />, group: "Care" },
      { id: "doctors", label: "Find Doctors", icon: <Stethoscope />, group: "Care" },
      { id: "appointments", label: "Appointments", icon: <CalendarCheck />, badge: upcomingCount || null, group: "Care" },
      { id: "online", label: "Online Visits", icon: <Video />, group: "Care" },
      { id: "sos", label: "Emergency Services", icon: <Siren />, badge: runningTrip ? "DEMO" : null, group: "Emergency" },
      { id: "ambulance", label: "Ambulance Tracking", icon: <Ambulance />, badge: activeBooking ? "1" : null, group: "Emergency" },
      { id: "blood", label: "Blood Donors", icon: <Droplet />, group: "Emergency" },
      { id: "vault", label: "Health Records", icon: <FileHeart />, group: "My health" },
      { id: "labs", label: "Lab Tests", icon: <FlaskConical />, group: "My health" },
      { id: "pharmacy", label: "Pharmacy (Demo)", icon: <ShoppingBag />, group: "My health" },
      { id: "care", label: "Medicines & Family", icon: <Pill />, group: "My health" },
      { id: "insurance", label: "Insurance", icon: <Umbrella />, group: "My health" },
      { id: "abha", label: "ABHA & Benefits", icon: <Wallet />, group: "My health" },
      { id: "ai", label: "AI Assistant", icon: <Sparkles />, group: "My health" },
      { id: "analytics", label: "Analytics", icon: <ChartLine />, group: "My health" },
      { id: "notifications", label: "Notifications", icon: <BellRing />, group: "Account" },
      { id: "settings", label: "Settings", icon: <Settings />, group: "Account" },
      { id: "help", label: "Help & Support", icon: <CircleHelp />, group: "Account" },
      { id: "integrations", label: "System Status", icon: <ShieldCheck />, group: "Account" },
    ],
    [upcomingCount, Boolean(runningTrip), Boolean(activeBooking)]
  );

  const [title, subtitle] = tab === "search" ? [`Results for "${query}"`] : PAGES[tab];

  return (
    <DashboardShell
      title={title}
      subtitle={subtitle}
      hideTitle={tab === "overview"}
      navItems={navItems}
      activeTab={tab}
      onTabChange={go}
      onSearch={(text) => go("search", text)}
      searchPlaceholder="Search doctors, hospitals, treatments"
      location={{
        label: coords ? "Near me" : data.profile?.city || "Use my location",
        title: coords ? "Your device location is used for distances" : "Use my device location for distances",
        onClick: refreshLocation,
      }}
    >
      <div className="space-y-5">
        <ActionMessage message={message} onClose={() => setMessage(null)} />
        <LoadProblems problems={loadErrors.map((e) => `${e.label}: ${e.message}`)} onRetry={reload} />

        {tab === "overview" && <PatientHome user={user} data={data} loaded={loaded} gps={gps} activeTrip={runningTrip} activeBooking={activeBooking} go={go} />}
        {tab === "hospitals" && <PatientHospitals hospitals={data.hospitals} loaded={loaded} gps={gps} go={go} />}
        {tab === "doctors" && (
          <DoctorSearch
            doctors={data.doctors}
            loaded={loaded}
            initialQuery={query}
            go={go}
            onBooked={(text) => {
              setMessage({ type: "success", text });
              reload();
            }}
          />
        )}
        {tab === "appointments" && <MyAppointments appointments={data.appointments} loaded={loaded} reload={reload} onMessage={(text) => setMessage({ type: "success", text })} go={go} />}
        {tab === "online" && <VideoVisits role="patient" visitId={query} openVisit={(id) => go("online", id)} onBook={() => go("doctors")} />}
        {tab === "sos" && (
          <PatientEmergency
            profile={data.profile}
            hospitals={data.hospitals}
            fleet={data.fleet}
            gps={gps}
            activeTrip={activeTrip}
            setActiveTrip={setActiveTrip}
            pastTrips={data.trips}
            onTripStarted={(trip) => {
              setActiveTrip(trip);
              setMessage({ type: "success", text: "The SOS demonstration started. No real driver was sent. For real emergencies in India, call 112." });
              reload();
            }}
            go={go}
          />
        )}
        {tab === "ambulance" && (
          <>
            <Segments
              label="Which ambulances"
              value={ambulances}
              onChange={(id) => go("ambulance", id)}
              items={[
                ["demo", "Demo ambulances"],
                ["real", "Registered drivers"],
              ]}
            />
            {!ambulances && <SectionState loading />}
            {ambulances === "demo" && <FleetDemo gps={gps} />}
            {ambulances === "real" && <AmbulanceBookingPanel />}
          </>
        )}
        {tab === "blood" && <BloodDonors />}
        {tab === "vault" && <HealthRecords records={data.records} loaded={loaded} reload={reload} go={go} />}
        {tab === "labs" && <PatientLabTests />}
        {tab === "pharmacy" && <PatientPharmacy />}
        {tab === "care" && <MedicinesFamily reminders={data.reminders} family={data.family} reload={reload} />}
        {tab === "insurance" && <PatientInsurance records={data.records} go={go} />}
        {tab === "abha" && <Benefits benefits={data.benefits} wallet={data.wallet} records={data.records} reload={reload} />}
        {tab === "ai" && <Assistant go={go} records={data.records} recordId={query} />}
        {tab === "analytics" && <PatientAnalytics data={data} />}
        {tab === "notifications" && <NotificationsPanel />}
        {tab === "settings" && (
          <>
            <Card title="Appearance">
              <ThemeChooser />
            </Card>
            <AccountProfilePanel />
            <PatientHistoryPanel />
          </>
        )}
        {tab === "help" && <PatientHelp go={go} />}
        {tab === "integrations" && <ConnectedServices title="What is real and what is a demonstration" />}
        {tab === "search" && <SearchResults query={query} doctors={data.doctors} hospitals={data.hospitals} navItems={navItems} go={go} />}
      </div>
    </DashboardShell>
  );
}
