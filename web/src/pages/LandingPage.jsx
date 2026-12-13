import React, { Suspense, lazy, useCallback, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Ambulance, ArrowRight, CalendarDays, ChevronDown, Hospital, LocateFixed, MapPin, Stethoscope } from "lucide-react";
import { DoctorPicture } from "../components/Avatar";
import { useDismiss } from "../components/NotificationBell";
import { DemoTag, localDay, rupees } from "../components/PartnerUI";
import { PublicFooter } from "../components/PublicFooter";
import { PublicHeader } from "../components/PublicHeader";
import { BetterCare, careSuggestions, cardRow, EmergencyStrip, HospitalCard, outlineButton, PhotoBand, RecordsBanner, SearchBox, SectionHead, ServiceTiles, useOnScreen } from "../components/Sections";
import { SectionState, useApiResource } from "../components/StatusViews";
import { usePublicFleet } from "../hooks/useDemoFleet";
import { usePatientLink } from "../hooks/usePatientLink";
import { useUserLocation } from "../hooks/useUserLocation";

const DemoFleetMap = lazy(() => import("../components/DemoFleetMap").then((m) => ({ default: m.DemoFleetMap })));

// label, the word that the speciality must contain
const FILTERS = [
  ["Nearest"],
  ["24×7 emergency", "24x7"],
  ["Heart", "cardiology"],
  ["Children", "paediatrics"],
  ["Women", "gynaecology"],
  ["Eyes", "ophthalmology"],
  ["Bones", "orthopaedics"],
];

const MORE = [
  ["Online visits", "online"],
  ["Lab tests", "labs"],
  ["Pharmacy (demo)", "pharmacy"],
  ["Medicines and family", "care"],
  ["Blood donors", "blood"],
  ["Insurance", "insurance"],
  ["ABHA and benefits", "abha"],
];

const PROVIDERS = [
  ["Doctor", "doctor"],
  ["Hospital", "hospital_admin"],
  ["Ambulance driver", "ambulance_driver"],
  ["Diagnostic centre", "diagnostic_admin"],
  ["Pharmacy", "pharmacy_admin"],
];

/** Where distances are measured from: the university of this project, or the visitor. */
function PlaceChip({ around, onUniversity, onMe, status }) {
  const [open, setOpen] = useState(false);
  const ref = useDismiss(open, () => setOpen(false));
  const choose = (action) => () => {
    setOpen(false);
    action();
  };
  const row = "flex w-full items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-sm hover:bg-sc-elevated";
  return (
    <div ref={ref} className="relative">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className={chip}>
        <MapPin className="h-4 w-4 text-sc-accent" /> {status === "detecting" ? "Finding you..." : around === "me" ? "Near me" : "Bengaluru"}
        <ChevronDown className="h-3.5 w-3.5" />
      </button>
      {open && (
        <div className="absolute left-0 top-[calc(100%+8px)] z-30 w-64 rounded-2xl border border-sc-border bg-sc-surface p-1.5 shadow-clinical-lg">
          <button type="button" onClick={choose(onUniversity)} className={row}>
            <MapPin className="h-4 w-4 text-sc-accent" /> Around Sapthagiri NPS University, Bengaluru
          </button>
          <button type="button" onClick={choose(onMe)} className={row}>
            <LocateFixed className="h-4 w-4 text-sc-accent" /> Around me
          </button>
        </div>
      )}
    </div>
  );
}

const chip = "inline-flex h-9 items-center gap-2 rounded-full border border-sc-border bg-sc-surface/80 px-4 text-[13px] font-medium hover:border-sc-primary/60 hover:bg-sc-elevated";

/** Photo-like drawing, name, speciality, fee and the next free time, which really is free. */
function DoctorCard({ doctor }) {
  const patient = usePatientLink();
  const tomorrow = localDay(1);
  const slots = useApiResource(`/slots/available?doctor_id=${encodeURIComponent(doctor.id)}&date=${tomorrow}`, { select: (r) => (r.slots || []).find((s) => s.available)?.slot_time || null });
  return (
    <Link {...patient("doctors", doctor.full_name)} className="flex flex-col items-center rounded-2xl border border-sc-border bg-sc-surface px-3 pb-4 pt-5 text-center shadow-clinical hover:border-sc-primary/60">
      <DoctorPicture id={doctor.id} name={doctor.full_name} className="h-[72px] w-[72px] text-xl" />
      <h3 className="mt-3 text-sm font-bold">{doctor.full_name}</h3>
      <p className="text-xs text-sc-muted">{doctor.speciality}</p>
      <p className="mt-2.5 flex items-center gap-1.5 text-xs font-semibold">
        <CalendarDays className="h-3.5 w-3.5 text-sc-accent" />
        {slots.loading ? "..." : slots.data ? `Tomorrow ${slots.data}` : "See free times"}
      </p>
      <p className="mt-1 text-xs text-sc-muted">{Number(doctor.consultation_fee) > 0 ? `Fee ${rupees(doctor.consultation_fee)}` : "Free visit"}</p>
      {doctor.is_simulated && (
        <span className="mt-2.5">
          <DemoTag show />
        </span>
      )}
    </Link>
  );
}

/** The simulated ambulances, moving now. Loaded only while this part is on the screen. */
function AmbulancePreview() {
  const patient = usePatientLink();
  const [ref, visible] = useOnScreen();
  const { fleet, error } = usePublicFleet(visible);
  const driving = fleet?.units.filter((u) => u.speed_kmh > 0).length;
  return (
    <section ref={ref} id="ambulance" aria-labelledby="ambulance-title" className="dark relative min-h-[430px] overflow-hidden rounded-2xl border border-sc-border bg-sc-surface text-sc-text shadow-clinical">
      {fleet?.reference && (
        <Suspense fallback={null}>
          <DemoFleetMap fleet={fleet} reference={fleet.reference} quiet label={false} card={false} className="absolute inset-0" heightClass="h-full" />
        </Suspense>
      )}
      <div className="pointer-events-none absolute inset-x-0 top-0 z-[500] bg-gradient-to-b from-sc-night via-sc-night/90 to-transparent px-5 pb-14 pt-5">
        <p className="flex items-center gap-2.5 text-sm font-bold">
          <span className="relative flex h-3 w-3">
            <span className="sc-radar-ring absolute inset-0 rounded-full bg-red-500" />
            <span className="relative h-3 w-3 rounded-full bg-red-500" />
          </span>
          Live <DemoTag show />
        </p>
        <h2 id="ambulance-title" className="mt-1 text-xl font-bold tracking-tight">
          Ambulance Tracking
        </h2>
        <p className="mt-0.5 text-sm text-sc-muted">
          {error && !fleet ? "The live map does not answer right now." : fleet ? `${fleet.units.length} simulated ambulances, ${driving} of them driving now` : "Loading the live map..."}
        </p>
        <Link {...patient("ambulance", "demo")} className={`pointer-events-auto mt-3 ${outlineButton}`}>
          View Live Map <ArrowRight className="h-4 w-4" />
        </Link>
      </div>
    </section>
  );
}

export function LandingPage() {
  const navigate = useNavigate();
  const { hash, key } = useLocation();
  const patient = usePatientLink();
  const [filter, setFilter] = useState(0);
  const [around, setAround] = useState("university");
  const directory = useApiResource("/maps/directory", { select: (r) => (r.imported ? r : null) });
  const { coords, status, errorMessage, refreshLocation } = useUserLocation({ autoDetect: false, watch: false });
  const centre = directory.data?.centre;
  const origin = around === "me" && coords ? coords : centre && { lat: centre.latitude, lng: centre.longitude };
  const hospitals = useApiResource(
    origin ? `/maps/hospitals/nearby?lat=${origin.lat}&lng=${origin.lng}&radius_km=10&facility_category=hospital&include_mock=false&include_overpass=false` : null,
    { select: (r) => r.hospitals || [] }
  );
  const doctors = useApiResource("/doctors", { select: (r) => r.doctors || [] });

  // Verified doctors first, then the newest entries.
  const shownDoctors = useMemo(() => [...(doctors.data || [])].sort((a, b) => Number(Boolean(b.is_verified)) - Number(Boolean(a.is_verified)) || String(b.id).localeCompare(String(a.id))).slice(0, 4), [doctors.data]);
  const word = FILTERS[filter][1];
  const shownHospitals = (hospitals.data || []).filter((h) => !word || (word === "24x7" ? h.emergency_status === "24x7" : h.specialties?.some((s) => s.toLowerCase().includes(word)))).slice(0, 4);
  const suggest = useCallback((text) => careSuggestions(text, { hospitals: hospitals.data || [], doctors: doctors.data || [], patient }), [hospitals.data, doctors.data, patient]);

  // "/#doctors" and the like, from any page.
  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView();
  }, [hash, key]);

  const count = directory.data?.categories.find((c) => c.key === "hospital")?.count;
  const wrap = "mx-auto max-w-7xl px-4 sm:px-6";

  return (
    <div className="sc-page min-h-screen text-sc-text">
      <PublicHeader />
      <main>
        <PhotoBand size="hero">
          <div className={`${wrap} pb-16 pt-10 sm:pb-20 sm:pt-14 lg:pb-24 lg:pt-16`}>
            <div className="max-w-[35rem]">
              <h1 className="text-[2.6rem] font-extrabold leading-[1.06] tracking-tight sm:text-6xl lg:text-[4rem]">
                Your Health,
                <br />
                Our <span className="bg-gradient-to-r from-blue-300 to-blue-500 bg-clip-text text-transparent">Priority</span>
              </h1>
              <p className="mt-4 max-w-md text-base text-slate-300 sm:text-lg">Find hospitals, book appointments, track ambulances and manage your health, all in one place.</p>
              <SearchBox
                className="mt-6"
                placeholder="Search hospitals, doctors or specialities"
                suggest={suggest}
                onPick={(link) => navigate(link.to, { state: link.state })}
                onSearch={(text) => navigate(text ? `/hospitals?q=${encodeURIComponent(text)}` : "/hospitals")}
              />
              <div className="mt-3.5 flex flex-wrap gap-2">
                <PlaceChip
                  around={around}
                  status={status}
                  onUniversity={() => setAround("university")}
                  onMe={() => {
                    setAround("me");
                    refreshLocation();
                  }}
                />
                <Link to="/hospitals" className={chip}>
                  Hospitals
                </Link>
                <a href="#doctors" className={chip}>
                  Doctors
                </a>
                <a href="#ambulance" className={chip}>
                  Ambulance
                </a>
              </div>
              {around === "me" && errorMessage && (
                <p role="status" className="mt-3 text-sm text-amber-200">
                  {errorMessage} Distances are shown from the university.
                </p>
              )}
            </div>
            <BetterCare className="absolute right-[max(1.5rem,calc((100vw-80rem)/2+1.5rem))] top-7 hidden lg:flex" />
          </div>
        </PhotoBand>

        <div className={`${wrap} relative z-10 -mt-9 sm:-mt-11`}>
          <EmergencyStrip />
        </div>

        <section id="hospitals" className={`${wrap} pt-12`}>
          <SectionHead
            eyebrow="Discover Hospitals"
            title="Find the Best"
            accent="Hospitals Near You"
            text={count ? `${count} real hospitals within ${directory.data.radius_km} km, nearest first. Details come from public sources; nobody has rated them here yet.` : "Real hospitals, nearest first."}
            action={
              <Link to="/hospitals" className={outlineButton}>
                View All Hospitals <ArrowRight className="h-4 w-4" />
              </Link>
            }
          />
          <div role="group" aria-label="Show" className="sc-swipe -mx-4 mt-5 flex gap-2 overflow-x-auto px-4 pb-1 text-xs font-semibold sm:mx-0 sm:flex-wrap sm:px-0">
            {FILTERS.map(([label], i) => (
              <button key={label} type="button" aria-pressed={filter === i} onClick={() => setFilter(i)} className={`shrink-0 rounded-full px-4 py-2 ${filter === i ? "bg-sc-primary text-white" : "border border-sc-border bg-sc-surface text-sc-muted hover:text-sc-text"}`}>
                {label}
              </button>
            ))}
          </div>
          <div className="mt-4">
            <SectionState
              loading={(directory.loading || hospitals.loading) && !hospitals.data}
              error={directory.error || hospitals.error}
              onRetry={directory.error ? directory.reload : hospitals.reload}
              isEmpty={shownHospitals.length === 0}
              emptyText={around === "me" ? "Our list covers the area around the university in Bengaluru. Open all hospitals to search around you." : "No hospital in the list matches this."}
            >
              <div className={cardRow}>
                {shownHospitals.map((h) => (
                  <HospitalCard key={h.id} hospital={h} />
                ))}
              </div>
            </SectionState>
          </div>
        </section>

        <div className={`${wrap} grid gap-x-8 gap-y-12 pt-14 lg:grid-cols-[1.75fr_1fr]`}>
          <section id="doctors">
            <SectionHead
              eyebrow="Our Doctors"
              title="Expert Care,"
              accent="Always Near You"
              text="Choose a doctor, pick a free time and follow the visit in your dashboard."
              action={
                <Link {...patient("doctors")} className={outlineButton}>
                  View All Doctors <ArrowRight className="h-4 w-4" />
                </Link>
              }
            />
            <div className="mt-5">
              <SectionState loading={doctors.loading} error={doctors.error} onRetry={doctors.reload} isEmpty={shownDoctors.length === 0} emptyText="No doctor can be booked yet.">
                <div className="grid grid-cols-2 gap-3 sm:gap-4 md:grid-cols-4">
                  {shownDoctors.map((d) => (
                    <DoctorCard key={d.id} doctor={d} />
                  ))}
                </div>
                {shownDoctors.some((d) => d.is_simulated) && <p className="mt-3 text-xs text-sc-muted">Demo doctors are fictional and drawn. The booking itself works, with a test payment.</p>}
              </SectionState>
            </div>
          </section>
          <AmbulancePreview />
        </div>

        <section className={`${wrap} pt-14`}>
          <SectionHead eyebrow="Our Services" title="Complete" accent="Healthcare Solutions" />
          <ServiceTiles className="mt-5" />
          <p className="mt-4 flex flex-wrap items-center gap-2 text-xs">
            <span className="text-sc-muted">Also here:</span>
            {MORE.map(([label, tab]) => (
              <Link key={tab} {...patient(tab)} className="rounded-full border border-sc-border px-3.5 py-1.5 font-medium hover:border-sc-primary/60 hover:bg-sc-elevated">
                {label}
              </Link>
            ))}
          </p>
        </section>

        <div id="records" className={`${wrap} pt-12`}>
          <RecordsBanner />
        </div>

        <section className={`${wrap} pb-14 pt-10`}>
          <div className="flex flex-col gap-4 rounded-2xl border border-sc-border bg-sc-surface p-5 shadow-clinical lg:flex-row lg:items-center lg:justify-between">
            <div>
              <h2 className="text-base font-bold">Do you work in healthcare?</h2>
              <p className="text-sm text-sc-muted">Your account is checked by the administrator before patients see you.</p>
            </div>
            <div className="flex flex-wrap gap-2">
              {PROVIDERS.map(([label, role]) => (
                <Link key={role} to={`/register?role=${role}`} className={outlineButton}>
                  {label}
                </Link>
              ))}
            </div>
          </div>
        </section>
      </main>
      <PublicFooter />
    </div>
  );
}
