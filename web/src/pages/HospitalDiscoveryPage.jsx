import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { Ambulance, Building2, Clock, Crosshair, GraduationCap, MapPin, Navigation, Phone, Route as RouteIcon, Search, Siren, SlidersHorizontal } from "lucide-react";
import { GoogleMap, googleDirectionsUrl } from "../components/GoogleMap";
import { PublicFooter } from "../components/PublicFooter";
import { PublicHeader } from "../components/PublicHeader";
import { SectionHead } from "../components/Sections";
import { SmartMap } from "../components/SmartMap";
import { useUserLocation } from "../hooks/useUserLocation";
import { apiFetch } from "../services/api";

// Kinds of place, as the search API names them. Pharmacies and labs appear only when chosen.
const KINDS = [
  ["", "All care"],
  ["hospital", "Hospitals"],
  ["multispecialty", "Multispeciality"],
  ["government", "Government"],
  ["nursing_home", "Nursing homes"],
  ["clinic", "Clinics"],
  ["dental", "Dental"],
  ["diagnostic", "Diagnostic centres"],
  ["pharmacy", "Pharmacies"],
];
const PAGE_SIZE = 20;
/** True where our own cross-checked directory already covers the place searched from. */
const covers = (directory, origin) =>
  Boolean(directory && origin?.lat != null) &&
  Math.hypot((origin.lat - directory.centre.latitude) * 111, (origin.lng - directory.centre.longitude) * 108) <= directory.radius_km;
const longDate = (iso) => (iso ? new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" }) : "");

/**
 * Hospital search with filters, map and routes. Used by the public page and by the patient dashboard.
 * The address can start it: ?q=, ?specialty=, ?category= (see KINDS), ?emergency=1.
 */
export function HospitalFinder() {
  const [params] = useSearchParams();
  const [directory, setDirectory] = useState(undefined); // undefined = not loaded yet
  const [mapView, setMapView] = useState("all");
  const [shown, setShown] = useState(PAGE_SIZE);
  const [showFilters, setShowFilters] = useState(false);
  const [nearbyResult, setNearbyResult] = useState(false);
  const [meta, setMeta] = useState({ states: [], specialties: [], ownership_types: [], diseases: [] });
  const [indiaStates, setIndiaStates] = useState([]);
  const [indiaDistricts, setIndiaDistricts] = useState([]);
  const [specialtiesCat, setSpecialtiesCat] = useState([]);
  const [hospitals, setHospitals] = useState([]);
  const [pagination, setPagination] = useState({ page: 1, total: 0, total_pages: 1 });
  const [classCounts, setClassCounts] = useState({ verified: 0, unverified: 0, simulated: 0 });
  const [mockNotice, setMockNotice] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [loading, setLoading] = useState(false);
  const [liveSearch, setLiveSearch] = useState(false);

  const [radiusKm, setRadiusKm] = useState(10);
  const [nearbyOnlyMode, setNearbyOnlyMode] = useState(true);
  const [manualAreaCoords, setManualAreaCoords] = useState(null);
  const [manualQuery, setManualQuery] = useState("");
  const [manualErr, setManualErr] = useState(null);
  const [searchError, setSearchError] = useState(null);
  const [overpassInfo, setOverpassInfo] = useState({ status: null, serviceDegraded: false });
  const [focusTrigger, setFocusTrigger] = useState(0);
  const lastAreaSearchTsRef = useRef(0);
  const lastFetchKeyRef = useRef("");

  const [filters, setFilters] = useState({
    q: params.get("q") || "",
    state: "",
    district: "",
    city: "",
    pincode: "",
    ownership: "",
    specialty: params.get("specialty") || "",
    treatment: "",
    facility_category: KINDS.some(([id]) => id === params.get("category")) ? params.get("category") : "",
    classification: "",
    disease: "",
    status: "",
    emergency_only: params.get("emergency") === "1",
    verified_only: false,
    include_overpass: null, // null = decide by place: our directory where it exists, live map search elsewhere
    page: 1,
  });
  const [diseaseMatch, setDiseaseMatch] = useState(null);
  const [emergencyMode, setEmergencyMode] = useState(false);
  const [emergencyType, setEmergencyType] = useState("cardiac");
  const [emergencyResult, setEmergencyResult] = useState(null);
  const [travelMode, setTravelMode] = useState("DRIVE");
  const [activeRoute, setActiveRoute] = useState(null);

  const handleSignificantGpsMove = useCallback(() => {
    setManualAreaCoords(null);
    setNearbyOnlyMode(true);
  }, []);

  const {
    coords: userCoords,
    status: locationStatus,
    errorMessage: locationError,
    refreshLocation,
  } = useUserLocation({
    autoDetect: true,
    watch: true,
    minMoveMeters: 500,
    minIntervalMs: 15000,
    onSignificantMove: handleSignificantGpsMove,
  });

  const activeOrigin = manualAreaCoords || userCoords;

  const showCampus = useCallback((centre) => {
    setManualErr(null);
    setNearbyOnlyMode(true);
    setManualAreaCoords({ lat: centre.latitude, lng: centre.longitude, label: "Sapthagiri College" });
  }, []);

  useEffect(() => {
    apiFetch("/maps/directory", { auth: false })
      .then((res) => setDirectory(res.imported ? res : null))
      .catch(() => setDirectory(null));
    apiFetch("/hfr/meta/locations", { auth: false })
      .then((res) => setMeta(res))
      .catch(() => {});
    apiFetch("/hfr/hospitals/search?per_page=1", { auth: false })
      .then((res) => {
        setClassCounts(res.classification_counts || { verified: 0, unverified: 0, simulated: 0 });
        setMockNotice(res.mock_data_notice || null);
      })
      .catch(() => {});
    apiFetch("/hospitals/states", { auth: false })
      .then((res) => setIndiaStates(res.states || []))
      .catch(() => {});
    apiFetch("/specialties", { auth: false })
      .then((res) => setSpecialtiesCat(res.specialties || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    const qs = filters.state ? `?state=${encodeURIComponent(filters.state)}` : "";
    apiFetch(`/hospitals/districts${qs}`, { auth: false })
      .then((res) => setIndiaDistricts(res.districts || []))
      .catch(() => setIndiaDistricts([]));
  }, [filters.state]);

  // No origin given = use the current one; null = search without a place.
  const searchHospitals = async (overrideFilters, overrideOrigin, opts = {}) => {
    const effFilters = overrideFilters || filters;
    const effOrigin = overrideOrigin !== undefined ? overrideOrigin : activeOrigin;
    const effRadius = opts.radiusKm ?? radiusKm;
    const liveMap = effFilters.include_overpass ?? !covers(directory, effOrigin);
    const hasExplicitNationwideFilter = Boolean(
      effFilters.state || effFilters.district || effFilters.city || effFilters.pincode || effFilters.q || effFilters.treatment || effFilters.status
    );
    const useNearbyEndpoint =
      (opts.nearbyMode ?? (nearbyOnlyMode && !hasExplicitNationwideFilter)) && effOrigin?.lat != null && effOrigin?.lng != null;

    const reqKey = JSON.stringify({
      useNearbyEndpoint,
      effRadius,
      lat: effOrigin?.lat,
      lng: effOrigin?.lng,
      effFilters,
      liveMap,
    });
    if (!opts.force && reqKey === lastFetchKeyRef.current) return;
    lastFetchKeyRef.current = reqKey;

    setLoading(true);
    setSearchError(null);
    setOverpassInfo({ status: null, serviceDegraded: false });
    try {
      const query = new URLSearchParams();
      if (effFilters.q) query.set("q", effFilters.q);
      if (effFilters.state) query.set("state", effFilters.state);
      if (effFilters.district) query.set("district", effFilters.district);
      if (effFilters.city) query.set("city", effFilters.city);
      if (effFilters.pincode) query.set("pincode", effFilters.pincode);
      if (effFilters.ownership) query.set("ownership", effFilters.ownership);
      if (effFilters.specialty) query.set("specialty", effFilters.specialty);
      if (effFilters.treatment) query.set("treatment", effFilters.treatment);
      if (effFilters.disease) query.set("disease", effFilters.disease);
      if (effFilters.status) query.set("status", effFilters.status);
      if (effFilters.facility_category) query.set("facility_category", effFilters.facility_category);
      if (effFilters.classification) query.set("classification", effFilters.classification);
      if (effFilters.emergency_only) query.set("emergency_only", "true");
      if (effFilters.verified_only) query.set("verified_only", "true");
      query.set("include_overpass", "false");
      if (effOrigin?.lat != null && effOrigin?.lng != null) {
        query.set("lat", String(effOrigin.lat));
        query.set("lng", String(effOrigin.lng));
      }
      query.set("page", String(effFilters.page || 1));
      query.set("per_page", "20");

      if (useNearbyEndpoint || effFilters.facility_category) {
        if (effRadius > 0) query.set("radius_km", String(effRadius));
        // Do not display sample MOCK records as real facilities unless user asks for Simulated Samples
        if (effFilters.classification !== "SIMULATED") {
          query.set("include_mock", "false");
        }
        const showList = (res) => {
          const list = res.hospitals || [];
          setHospitals(list);
          setNearbyResult(true);
          setPagination({ page: 1, total: list.length, total_pages: 1 });
        };
        const own = await apiFetch(`/maps/hospitals/nearby?${query.toString()}`, { auth: false });
        showList(own);
        if (liveMap) {
          const noAnswer = "Our own list has no match here and the live OpenStreetMap search is not answering. Please try again in a few minutes.";
          // The live map search can take many seconds, so our own list is shown first.
          setLiveSearch(true);
          query.set("include_overpass", "true");
          try {
            const res = await apiFetch(`/maps/hospitals/nearby?${query.toString()}`, { auth: false, timeoutMs: 45000 });
            if (reqKey !== lastFetchKeyRef.current) return; // another search started meanwhile
            showList(res);
            setOverpassInfo({ status: res.overpass_status, serviceDegraded: res.overpass_status === "overpass_unavailable" });
            if (res.service_degraded) setSearchError(noAnswer);
          } catch {
            if (reqKey !== lastFetchKeyRef.current) return;
            setOverpassInfo({ status: "overpass_unavailable", serviceDegraded: true });
            if (!own.hospitals?.length) setSearchError(noAnswer);
          }
        }
      } else if (effFilters.district || effFilters.treatment || effFilters.status) {
        setNearbyResult(false);
        const res = await apiFetch(`/hospitals?${query.toString()}`, { auth: false });
        setHospitals(res.hospitals || []);
        setPagination(res.pagination || { page: 1, total: 0, total_pages: 1 });
        setMockNotice(res.integrity_notice || null);
      } else {
        setNearbyResult(false);
        const res = await apiFetch(`/hfr/hospitals/search?${query.toString()}`, { auth: false });
        setHospitals(res.hospitals || []);
        setPagination(res.pagination || { page: 1, total: 0, total_pages: 1 });
        setClassCounts(res.classification_counts || { verified: 0, unverified: 0, simulated: 0 });
        setMockNotice(res.mock_data_notice || null);
      }

      if (effFilters.disease) {
        const dm = await apiFetch(`/aggregation/disease-map?q=${encodeURIComponent(effFilters.disease)}`, { auth: false });
        setDiseaseMatch(dm);
      } else {
        setDiseaseMatch(null);
      }
    } catch {
      setSearchError("Hospital search is temporarily unavailable. Please try again.");
    } finally {
      if (reqKey === lastFetchKeyRef.current) {
        setLoading(false);
        setLiveSearch(false);
      }
    }
  };

  // Without a location, start at the campus this directory was made for instead of an empty search.
  useEffect(() => {
    if (directory && !manualAreaCoords && !userCoords && !filters.q && ["denied", "unavailable", "timeout", "error"].includes(locationStatus)) showCampus(directory.centre);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [directory, locationStatus]);
  useEffect(() => setShown(PAGE_SIZE), [hospitals]);

  // Give the browser a moment to find the visitor first, unless the search does not need a place.
  const locationWait = (locationStatus === "detecting" && !manualAreaCoords && !filters.q) || directory === undefined;
  useEffect(() => {
    if (locationWait) return;
    searchHospitals();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    locationWait,
    userCoords?.lat,
    userCoords?.lng,
    manualAreaCoords?.lat,
    manualAreaCoords?.lng,
    radiusKm,
    filters.page,
    filters.emergency_only,
    filters.verified_only,
    filters.facility_category,
    filters.specialty,
    filters.classification,
    filters.include_overpass,
  ]);

  const locateMe = () => {
    setManualAreaCoords(null);
    setManualErr(null);
    setNearbyOnlyMode(true);
    setFocusTrigger((t) => t + 1);
    refreshLocation();
  };

  const resetToCurrentLocation = () => {
    setManualAreaCoords(null);
    setManualErr(null);
    setNearbyOnlyMode(true);
    setRadiusKm(10);
    setFilters((f) => ({ ...f, q: "", state: "", district: "", city: "", pincode: "", page: 1 }));
    setFocusTrigger((t) => t + 1);
    if (userCoords) {
      searchHospitals({ ...filters, q: "", state: "", district: "", city: "", pincode: "", page: 1 }, userCoords, {
        nearbyMode: true,
        radiusKm: 10,
      });
    } else {
      refreshLocation();
    }
  };

  const handleSearchThisArea = ({ lat, lng }) => {
    const now = Date.now();
    if (now - lastAreaSearchTsRef.current < 1500) return; // throttled
    lastAreaSearchTsRef.current = now;
    const area = { lat, lng, label: "the middle of the map" };
    setManualAreaCoords(area);
    setNearbyOnlyMode(true);
    searchHospitals(null, area, { nearbyMode: true });
  };

  const jumpToManualLocation = async (e) => {
    e?.preventDefault?.();
    setManualErr(null);
    const query = manualQuery.trim();
    if (!query) return;
    try {
      const res = await apiFetch("/maps/geocode", {
        method: "POST",
        auth: false,
        body: JSON.stringify({ address: query }),
      });
      if (res?.lat != null && res?.lng != null && res.found !== false) {
        const area = { lat: Number(res.lat), lng: Number(res.lng), label: res.formatted_address || query };
        setManualAreaCoords(area);
        setNearbyOnlyMode(true);
        searchHospitals(filters, area, { nearbyMode: true });
      } else {
        setManualErr(`"${query}" was not found on the map, so hospitals with this word are shown.`);
        setNearbyOnlyMode(false);
        searchHospitals({ ...filters, q: query, page: 1 }, null, { nearbyMode: false });
      }
    } catch {
      setManualErr("The place search did not answer, so hospitals with this word are shown.");
      setNearbyOnlyMode(false);
      searchHospitals({ ...filters, q: query, page: 1 }, null, { nearbyMode: false });
    }
  };

  const runEmergencyFinder = async (type = emergencyType) => {
    setLoading(true);
    try {
      if (!activeOrigin) {
        setManualErr("Your location is needed for this. Allow it in the browser, or enter a city or PIN code.");
        return;
      }
      const res = await apiFetch("/maps/emergency-finder", {
        method: "POST",
        auth: false,
        body: JSON.stringify({ emergency_type: type, lat: activeOrigin.lat, lng: activeOrigin.lng }),
      });
      setEmergencyResult(res);
      setHospitals(res.hospitals || []);
      setPagination({ page: 1, total: (res.hospitals || []).length, total_pages: 1 });
      setNearbyResult(false);
    } catch (err) {
      setSearchError(err.message || "The emergency finder did not answer. In an emergency call 112.");
    } finally {
      setLoading(false);
    }
  };

  const previewRouteToHospital = async (h, mode = travelMode) => {
    if (h?.latitude == null || h.longitude == null) return;
    if (!activeOrigin) {
      setManualErr("Your location is needed for a route. Allow it in the browser, or enter a city or PIN code.");
      return;
    }
    setSelectedId(h.id);
    try {
      const res = await apiFetch("/maps/route", {
        method: "POST",
        auth: false,
        body: JSON.stringify({ origin_lat: activeOrigin.lat, origin_lng: activeOrigin.lng, dest_lat: h.latitude, dest_lng: h.longitude, travel_mode: mode }),
      });
      setActiveRoute({ ...res.route, hospital_name: h.name });
    } catch (err) {
      setManualErr(err.message || "The route could not be calculated.");
    }
  };

  const selectFromMap = (h) => {
    setSelectedId(h.id);
    document.getElementById(`hospital-${h.id}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  };
  const setFilter = (key, value) => setFilters((f) => ({ ...f, [key]: value, page: 1 }));
  const selected = hospitals.find((h) => h.id === selectedId) || null;
  const onGoogle = selected || hospitals.find((h) => h.latitude != null) || null;
  const extraFilters = ["state", "district", "pincode", "ownership", "status", "classification", "treatment", "disease"].filter((k) => filters[k]).length;
  const input = "h-11 w-full rounded-xl border border-sc-border bg-sc-elevated px-3 text-sm outline-none focus:border-sc-primary";
  const option = (value, label = value) => (
    <option key={value} value={value}>
      {label}
    </option>
  );
  const noLocation = ["denied", "unavailable", "timeout", "error"].includes(locationStatus) && !manualAreaCoords;

  // Where the data comes from: beside the list on a computer, below it on a phone.
  const notes = (
    <>
      {directory && (
        <p className="text-xs text-sc-muted">
          {directory.total} real places within {directory.radius_km} km of Sapthagiri College were compiled from public sources on {longDate(directory.checked_at)}. They are listed, not verified by SMARTCARE, so call before you travel. Data:{" "}
          {directory.attribution.map((a, i) => (
            <React.Fragment key={a.url}>
              {i > 0 && ", "}
              <a href={a.url} target="_blank" rel="noreferrer" className="text-sc-primary hover:underline">
                {a.name.split(",")[0]}
              </a>
            </React.Fragment>
          ))}
          .
        </p>
      )}
      <p className="text-xs text-sc-muted">
        In the registry: {classCounts.verified} verified, {classCounts.unverified} real but not verified, {classCounts.simulated} simulated.
        {overpassInfo.serviceDegraded ? " OpenStreetMap search is slow right now, so some places may be missing." : ""}
      </p>
      {mockNotice && <p className="text-xs text-sc-muted">{mockNotice}</p>}
    </>
  );

  return (
    <div className="space-y-5">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const next = { ...filters, page: 1 };
          setFilters(next);
          searchHospitals(next, undefined, { force: true });
        }}
        className="space-y-4 rounded-2xl border border-sc-border bg-sc-surface p-4 shadow-clinical sm:p-5"
      >
        <div className="flex gap-2.5">
          <label className="flex h-11 min-w-0 flex-1 items-center gap-2.5 rounded-full border border-sc-border bg-sc-elevated px-3.5 focus-within:border-sc-primary">
            <Search className="h-4 w-4 shrink-0 text-sc-muted" />
            <input type="search" value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} aria-label="Hospital name, ID or treatment" placeholder="Hospital name, ID or treatment" className="w-full bg-transparent text-sm outline-none" />
          </label>
          <button type="submit" disabled={loading && !liveSearch} className="h-11 rounded-full bg-sc-primary px-4 text-sm sm:px-6 font-semibold text-white hover:bg-sc-primary-hover disabled:opacity-60">
            {loading && !liveSearch ? "Searching..." : "Search"}
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-2.5 text-xs font-medium">
          <button type="button" onClick={resetToCurrentLocation} className="inline-flex h-10 items-center gap-2 rounded-full border border-sc-border px-3.5 hover:bg-sc-elevated">
            <Crosshair className="h-4 w-4 text-sc-primary" /> {locationStatus === "detecting" ? "Finding you..." : "Near me"}
          </button>
          {directory && (
            <button
              type="button"
              aria-pressed={manualAreaCoords?.lat === directory.centre.latitude}
              onClick={() => showCampus(directory.centre)}
              className={`inline-flex h-10 items-center gap-2 rounded-full border px-3.5 hover:bg-sc-elevated ${manualAreaCoords?.lat === directory.centre.latitude ? "border-sc-primary text-sc-primary" : "border-sc-border"}`}
            >
              <GraduationCap className="h-4 w-4 text-sc-primary" /> Sapthagiri College
            </button>
          )}
          <select
            aria-label="Distance"
            value={radiusKm}
            onChange={(e) => {
              setNearbyOnlyMode(true);
              setRadiusKm(Number(e.target.value));
            }}
            className="h-10 rounded-full border border-sc-border bg-sc-surface px-3"
          >
            {[3, 5, 10, 20, 50].map((km) => option(km, `Within ${km} km`))}
          </select>
          <select aria-label="Speciality" value={filters.specialty} onChange={(e) => setFilter("specialty", e.target.value)} className="h-10 max-w-[13rem] rounded-full border border-sc-border bg-sc-surface px-3">
            {option("", "All specialities")}
            {(specialtiesCat.length > 0 ? specialtiesCat.map((x) => x.name) : meta.specialties || []).map((s) => option(s))}
          </select>
          <button type="button" aria-expanded={showFilters} onClick={() => setShowFilters((v) => !v)} className="inline-flex h-10 items-center gap-2 rounded-full border border-sc-border px-3.5 hover:bg-sc-elevated">
            <SlidersHorizontal className="h-4 w-4" /> Filters{extraFilters ? ` (${extraFilters})` : ""}
          </button>
          <label className="inline-flex h-10 cursor-pointer items-center gap-2 px-1">
            <input type="checkbox" checked={filters.emergency_only} onChange={(e) => setFilter("emergency_only", e.target.checked)} /> Emergency care
          </label>
          <label className="inline-flex h-10 cursor-pointer items-center gap-2 px-1">
            <input type="checkbox" checked={filters.verified_only} onChange={(e) => setFilter("verified_only", e.target.checked)} /> Verified only
          </label>
          <button
            type="button"
            aria-pressed={emergencyMode}
            onClick={() => {
              const next = !emergencyMode;
              setEmergencyMode(next);
              setActiveRoute(null);
              if (next) runEmergencyFinder(emergencyType);
              else searchHospitals(null, undefined, { force: true });
            }}
            className={`ml-auto inline-flex h-10 items-center gap-2 rounded-full px-4 font-semibold ${emergencyMode ? "bg-sc-danger text-white" : "bg-sc-danger/10 text-sc-danger hover:bg-sc-danger/15"}`}
          >
            <Siren className="h-4 w-4" /> {emergencyMode ? "Close emergency finder" : "Emergency finder"}
          </button>
        </div>

        <div role="group" aria-label="Kind of place" className="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1 text-xs font-semibold [scrollbar-width:none]">
          {KINDS.map(([id, label]) => (
            <button
              key={id || "all"}
              type="button"
              aria-pressed={filters.facility_category === id}
              onClick={() => setFilter("facility_category", id)}
              className={`shrink-0 rounded-full px-3.5 py-2 ${filters.facility_category === id ? "bg-sc-primary text-white" : "bg-sc-elevated text-sc-muted hover:text-sc-text"}`}
            >
              {label}
            </button>
          ))}
        </div>

        {showFilters && (
          <div className="grid gap-3 border-t border-sc-border pt-4 text-xs sm:grid-cols-2 lg:grid-cols-4">
            <label>
              <span className="mb-1 block font-medium text-sc-muted">State</span>
              <select value={filters.state} onChange={(e) => setFilters({ ...filters, state: e.target.value, district: "" })} className={input}>
                {option("", "All states and territories")}
                {(indiaStates.length > 0 ? indiaStates.map((s) => s.state_name) : meta.states || []).map((s) => option(s))}
              </select>
            </label>
            <label>
              <span className="mb-1 block font-medium text-sc-muted">District</span>
              <select value={filters.district} onChange={(e) => setFilters({ ...filters, district: e.target.value })} className={input}>
                {option("", "All districts")}
                {indiaDistricts.map((d) => (
                  <option key={`${d.state_lgd_code}-${d.district_lgd_code}`} value={d.district_name}>
                    {d.district_name} {!filters.state ? `(${d.state_name})` : ""}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span className="mb-1 block font-medium text-sc-muted">PIN code or city</span>
              <input value={filters.pincode} onChange={(e) => setFilters({ ...filters, pincode: e.target.value })} className={input} />
            </label>
            <label>
              <span className="mb-1 block font-medium text-sc-muted">Treatment</span>
              <input value={filters.treatment} onChange={(e) => setFilters({ ...filters, treatment: e.target.value })} placeholder="Example: bypass" className={input} />
            </label>
            <label>
              <span className="mb-1 block font-medium text-sc-muted">Illness</span>
              <select value={filters.disease} onChange={(e) => setFilters({ ...filters, disease: e.target.value })} className={input}>
                {option("", "Any")}
                {meta.diseases?.map((d) => option(d.name, `${d.name} (${d.icd10_code})`))}
              </select>
            </label>
            <label>
              <span className="mb-1 block font-medium text-sc-muted">Owner</span>
              <select value={filters.ownership} onChange={(e) => setFilters({ ...filters, ownership: e.target.value })} className={input}>
                {option("", "All")}
                {option("Government")}
                {option("Private")}
                {option("Trust", "Trust or charity")}
                {option("Other")}
              </select>
            </label>
            <label>
              <span className="mb-1 block font-medium text-sc-muted">Data source</span>
              <select value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value, page: 1 })} className={input}>
                {option("", "All")}
                {option("ABDM registered")}
                {option("Hospital verified")}
                {option("Source listed")}
                {option("Pending verification")}
                {option("MOCK", "Simulated samples")}
              </select>
            </label>
            <label>
              <span className="mb-1 block font-medium text-sc-muted">Real or simulated</span>
              <select value={filters.classification} onChange={(e) => setFilter("classification", e.target.value)} className={input}>
                {option("", "All")}
                {option("GENUINE", "Real only")}
                {option("VERIFIED", "Real and verified")}
                {option("UNVERIFIED", "Real, not verified yet")}
                {option("SIMULATED", "Simulated samples only")}
              </select>
            </label>
            <label className="flex cursor-pointer items-center gap-2 self-end pb-3 font-medium sm:col-span-2">
              <input type="checkbox" checked={filters.include_overpass ?? !covers(directory, activeOrigin)} onChange={(e) => setFilter("include_overpass", e.target.checked)} /> Also search OpenStreetMap live (slow, unchecked entries)
            </label>
          </div>
        )}
      </form>

      {emergencyMode && (
        <section className="space-y-3 rounded-2xl border border-red-500/30 bg-red-500/10 p-4 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <a href="tel:112" className="mr-2 inline-flex items-center gap-2 rounded-full bg-sc-danger px-4 py-2.5 font-semibold text-white">
              <Phone className="h-4 w-4" /> Call 112 first
            </a>
            {[
              ["cardiac", "Heart"],
              ["trauma", "Accident"],
              ["stroke", "Stroke"],
              ["respiratory", "Breathing"],
              ["maternity", "Pregnancy"],
            ].map(([id, label]) => (
              <button
                key={id}
                type="button"
                aria-pressed={emergencyType === id}
                onClick={() => {
                  setEmergencyType(id);
                  runEmergencyFinder(id);
                }}
                className={`rounded-full px-4 py-2 font-semibold ${emergencyType === id ? "bg-sc-danger text-white" : "bg-sc-surface"}`}
              >
                {label}
              </button>
            ))}
          </div>
          <p className="text-sc-muted">Only hospitals that state 24-hour emergency care are shown. A nearby hospital ranks above a distant one. {emergencyResult?.disclaimer}</p>
        </section>
      )}

      {(manualErr || noLocation || manualAreaCoords) && (
        <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-sc-border bg-sc-surface px-4 py-3 text-xs shadow-clinical">
          <MapPin className="h-4 w-4 shrink-0 text-sc-primary" />
          <p className="min-w-[12rem] flex-1" role="status">
            {manualErr || (manualAreaCoords ? `Showing places around ${manualAreaCoords.label}.` : locationError)}
          </p>
          <form onSubmit={jumpToManualLocation} className="flex flex-1 gap-2">
            <input value={manualQuery} onChange={(e) => setManualQuery(e.target.value)} aria-label="City, state or PIN code" placeholder="City, state or PIN code" className="h-10 min-w-[10rem] flex-1 rounded-xl border border-sc-border bg-sc-elevated px-3" />
            <button type="submit" className="h-10 rounded-full bg-sc-primary px-4 font-semibold text-white">
              Go
            </button>
          </form>
          {manualAreaCoords && userCoords && (
            <button type="button" onClick={resetToCurrentLocation} className="font-semibold text-sc-primary hover:underline">
              Back to my location
            </button>
          )}
          {noLocation && (
            <button type="button" onClick={locateMe} className="font-semibold text-sc-primary hover:underline">
              Try GPS again
            </button>
          )}
        </div>
      )}

      {diseaseMatch?.results?.length > 0 && (
        <section className="space-y-3 rounded-2xl border border-sc-border bg-sc-surface p-5 text-xs shadow-clinical">
          <p className="text-sc-muted">{diseaseMatch.policy_note}</p>
          {diseaseMatch.results.map((r) => (
            <div key={r.disease_id} className="space-y-1 rounded-xl bg-sc-elevated p-4">
              <p className="text-sm font-bold">
                {r.name}: {r.mapped_specialties.join(", ")}
              </p>
              <p className="text-sc-success">Confirmed treatment at: {r.verified_treatment_hospitals.map((v) => v.name).join(", ") || "no hospital yet"}</p>
              {r.simulated_treatment_hospitals?.length > 0 && <p className="text-sc-warning">Simulated demo hospitals (fictional): {r.simulated_treatment_hospitals.map((s) => s.name).join(", ")}</p>}
              {r.related_specialty_only_hospitals.length > 0 && <p className="text-sc-muted">Right speciality, treatment not confirmed: {r.related_specialty_only_hospitals.map((s) => s.name).join(", ")}</p>}
            </div>
          ))}
        </section>
      )}

      <div className="grid gap-5 lg:grid-cols-12">
        <div className="order-2 space-y-4 lg:order-1 lg:col-span-7">
          <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs text-sc-muted" role="status">
            <p className={searchError ? "font-semibold text-sc-danger" : "text-sm font-semibold text-sc-text"}>
              {locationWait
                ? "Waiting for your location..."
                : loading && !liveSearch
                ? "Searching..."
                : liveSearch && hospitals.length === 0
                ? "Our own list has no match here. Checking OpenStreetMap, this can take up to a minute..."
                : searchError || `${pagination.total.toLocaleString("en-IN")} ${pagination.total === 1 ? "place" : "places"} found${nearbyResult ? ` within ${radiusKm} km` : ""}${liveSearch ? ". Still checking OpenStreetMap..." : ""}`}
            </p>
            {pagination.total_pages > 1 && (
              <span>
                Page {pagination.page} of {pagination.total_pages}
              </span>
            )}
          </div>

          {hospitals.slice(0, shown).map((h) => {
            const sv = h.smartcare_verified_data || {};
            const reg = h.registry_info || {};
            const open = selectedId === h.id;
            const specialties = [h.verified_specialties, h.specialties, sv.all_specialties, reg.registered_specialties, h.registered_specialties].find((x) => x?.length) || [];
            // Google starts from the visitor's own position unless another starting point was chosen here.
            const navUrl = googleDirectionsUrl(h.latitude, h.longitude, manualAreaCoords);
            const simulated = h.is_mock_data || h.record_classification === "SIMULATED";
            const phone = known(h.emergency_phone) || known(h.phone);
            const listed = h.directory;
            return (
              <article key={h.id} id={`hospital-${h.id}`} className={`scroll-mt-24 rounded-2xl border bg-sc-surface p-5 shadow-clinical ${open ? "border-sc-primary" : "border-sc-border"}`}>
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <SourceBadge hospital={h} />
                    <h2 className="mt-1.5 text-base font-bold">{h.name}</h2>
                    {listed?.former_names?.length > 0 && <p className="text-xs text-sc-muted">Formerly {listed.former_names.join(", ")}</p>}
                    <p className="text-xs text-sc-muted">{[h.address, h.city, h.district, h.state, h.pincode].filter(known).filter((x, i, all) => all.indexOf(x) === i).join(", ") || "Address not given"}</p>
                  </div>
                  {h.distance_km != null && (
                    <p className="shrink-0 text-right">
                      <span className="block text-lg font-bold tabular-nums">{h.distance_km} km</span>
                      {h.estimated_travel_minutes != null && <span className="text-xs text-sc-muted">about {h.estimated_travel_minutes} min</span>}
                    </p>
                  )}
                </div>
                <p className="mt-3 text-xs">
                  {[h.ownership_type, h.facility_type].filter((x) => known(x) && x !== "Not stated").join(", ")}
                  {specialties.length > 0 && (
                    <span className="text-sc-muted">
                      {[h.ownership_type, h.facility_type].some((x) => known(x) && x !== "Not stated") ? ", " : ""}
                      {specialties.slice(0, 3).join(", ")}
                      {specialties.length > 3 ? ` and ${specialties.length - 3} more` : ""}
                    </span>
                  )}
                </p>
                {(["24x7", "department"].includes(h.emergency_status) || h.ambulance_service || listed?.opening_hours_text) && (
                  <p className="mt-2 flex flex-wrap gap-1.5 text-[11px] font-semibold">
                    {["24x7", "department"].includes(h.emergency_status) && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-sc-danger/10 px-2.5 py-1 text-sc-danger">
                        <Siren className="h-3.5 w-3.5" /> {h.emergency_status === "24x7" ? "24×7 emergency" : "Emergency department, hours not stated"}
                      </span>
                    )}
                    {h.ambulance_service && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-sc-elevated px-2.5 py-1">
                        <Ambulance className="h-3.5 w-3.5" /> Own ambulance
                      </span>
                    )}
                    {listed?.opening_hours_text && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-sc-elevated px-2.5 py-1">
                        <Clock className="h-3.5 w-3.5" /> {listed.opening_hours_text}
                      </span>
                    )}
                  </p>
                )}

                {open && (
                  <dl className="mt-4 grid gap-3 rounded-xl bg-sc-elevated p-4 text-xs sm:grid-cols-2">
                    {[
                      ["Phone", simulated && h.phone ? `${h.phone} (fictional)` : h.phone],
                      ["Emergency care", h.emergency_status_label || h.emergency_services || (sv.emergency_24x7 ? "Open 24 hours" : "")],
                      ...(listed
                        ? [
                            ["Emergency phone", h.emergency_phone],
                            ["Website", known(h.website)],
                          ]
                        : []),
                      ["ICU beds", h.icu_availability || (sv.icu_beds_total != null ? `${sv.icu_beds_available} free of ${sv.icu_beds_total}` : "")],
                      ["Confirmed treatments", (sv.sample_treatments || (h.verified_treatments || []).map((t) => t.treatment_name)).join(", ")],
                      ["Specialities", specialties.join(", ")],
                      ["Government facility ID (HFR)", h.hfr_facility_id],
                      ["Data from", simulated ? "Simulated sample" : listed?.label || reg.source_type || h.data_source || h.source_label],
                      ["Position", h.latitude != null ? `${Number(h.latitude).toFixed(5)}, ${Number(h.longitude).toFixed(5)}` : ""],
                    ].map(([label, value]) => (
                      <div key={label} className="min-w-0">
                        <dt className="text-sc-muted">{label}</dt>
                        <dd className="break-words font-medium">{value || "Not available"}</dd>
                      </div>
                    ))}
                  </dl>
                )}

                <div className="mt-4 flex flex-wrap gap-2 text-xs font-semibold">
                  <Link to={`/hospitals/${h.id}`} state={String(h.id).startsWith("osm-") ? { osmFacility: h } : undefined} className="rounded-full bg-sc-primary px-4 py-2.5 text-white hover:bg-sc-primary-hover">
                    {["clinic", "dental", "diagnostic", "pharmacy"].includes(h.category) ? "View page" : "View hospital"}
                  </Link>
                  <button type="button" aria-expanded={open} onClick={() => setSelectedId(open ? null : h.id)} className="rounded-full border border-sc-border px-4 py-2.5 hover:bg-sc-elevated">
                    {open ? "Less" : "Details"}
                  </button>
                  {phone && !simulated && (
                    <a href={`tel:${phone.replace(/\s/g, "")}`} className="inline-flex items-center gap-1.5 rounded-full border border-sc-border px-4 py-2.5 hover:bg-sc-elevated">
                      <Phone className="h-4 w-4 text-sc-primary" /> {phone}
                    </a>
                  )}
                  {h.latitude != null && (
                    <button type="button" onClick={() => previewRouteToHospital(h)} className="inline-flex items-center gap-1.5 rounded-full border border-sc-border px-4 py-2.5 hover:bg-sc-elevated">
                      <RouteIcon className="h-4 w-4 text-sc-primary" /> Route
                    </button>
                  )}
                  {navUrl && (
                    <a href={navUrl} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-full border border-sc-border px-4 py-2.5 hover:bg-sc-elevated">
                      <Navigation className="h-4 w-4 text-sc-primary" /> Google Maps
                    </a>
                  )}
                </div>
              </article>
            );
          })}

          {hospitals.length > shown && (
            <button type="button" onClick={() => setShown((n) => n + PAGE_SIZE)} className="w-full rounded-2xl border border-sc-border bg-sc-surface py-3 text-xs font-semibold hover:bg-sc-elevated">
              Show {Math.min(PAGE_SIZE, hospitals.length - shown)} more of {hospitals.length}
            </button>
          )}

          {hospitals.length === 0 && !loading && !locationWait && (
            <div className="flex flex-col items-center gap-3 rounded-2xl border border-dashed border-sc-border p-10 text-center text-sm">
              <Building2 className="h-8 w-8 text-sc-muted" />
              <p className="text-sc-muted">{searchError || "Nothing found. Try a larger distance, another word or fewer filters."}</p>
              {radiusKm < 50 && nearbyResult && !searchError && (
                <button type="button" onClick={() => setRadiusKm(radiusKm < 20 ? 20 : 50)} className="rounded-full bg-sc-primary px-4 py-2.5 text-xs font-semibold text-white">
                  Search within {radiusKm < 20 ? "20 km" : "50 km"}
                </button>
              )}
            </div>
          )}

          {pagination.total_pages > 1 && (
            <div className="flex items-center justify-center gap-3 pt-1 text-xs font-semibold">
              <button type="button" disabled={filters.page <= 1} onClick={() => setFilters({ ...filters, page: filters.page - 1 })} className="rounded-full border border-sc-border bg-sc-surface px-5 py-2.5 disabled:opacity-40">
                Previous
              </button>
              <button type="button" disabled={filters.page >= pagination.total_pages} onClick={() => setFilters({ ...filters, page: filters.page + 1 })} className="rounded-xl border border-sc-border bg-sc-surface px-5 py-2.5 disabled:opacity-40">
                Next
              </button>
            </div>
          )}
        </div>

        <div className="order-1 lg:order-2 lg:col-span-5">
          <div className="space-y-3 lg:sticky lg:top-24">
            <div role="group" aria-label="Map" className="flex gap-1.5 text-xs font-semibold">
              {[
                ["all", "All places"],
                ["google", "Google Maps"],
              ].map(([id, label]) => (
                <button key={id} type="button" aria-pressed={mapView === id} onClick={() => setMapView(id)} className={`rounded-full px-3.5 py-2 ${mapView === id ? "bg-sc-primary text-white" : "bg-sc-elevated text-sc-muted hover:text-sc-text"}`}>
                  {label}
                </button>
              ))}
            </div>
            {mapView === "google" && (
              <>
                <GoogleMap latitude={onGoogle?.latitude} longitude={onGoogle?.longitude} name={onGoogle?.name} heightClass="h-[340px] lg:h-[500px]" />
                <p className="text-xs text-sc-muted">Shows one place at a time. Press Details on a place in the list to see it here.</p>
              </>
            )}
            {mapView === "all" && <SmartMap
              hospitals={hospitals}
              userCoords={userCoords}
              manualAreaCoords={manualAreaCoords}
              locationStatus={locationStatus}
              selectedId={selectedId}
              routeWaypoints={activeRoute?.waypoints || []}
              alternativeRoutes={activeRoute?.alternative_routes || []}
              focusTrigger={focusTrigger}
              onSelectHospital={selectFromMap}
              onLocateMe={locateMe}
              onSearchThisArea={handleSearchThisArea}
              heightClass="h-[340px] lg:h-[560px]"
            />}
            {activeRoute && (
              <div className="space-y-3 rounded-2xl border border-sc-border bg-sc-surface p-4 text-xs shadow-clinical">
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-bold">{activeRoute.hospital_name}</p>
                    <p className="text-sc-muted">
                      {activeRoute.distance_km} km, about {activeRoute.eta_minutes} min
                    </p>
                  </div>
                  <a href={activeRoute.osm_directions_url} target="_blank" rel="noreferrer" className="shrink-0 rounded-full bg-sc-primary px-4 py-2.5 font-semibold text-white">
                    Open directions
                  </a>
                </div>
                <div role="group" aria-label="Way of travelling" className="flex flex-wrap gap-1.5">
                  {[
                    ["DRIVE", "Car"],
                    ["TWO_WHEELER", "Two-wheeler"],
                    ["WALK", "Walk"],
                    ["BICYCLE", "Bicycle"],
                  ].map(([id, label]) => (
                    <button
                      key={id}
                      type="button"
                      aria-pressed={travelMode === id}
                      onClick={() => {
                        setTravelMode(id);
                        previewRouteToHospital(hospitals.find((x) => x.id === selectedId), id);
                      }}
                      className={`rounded-full px-3 py-1.5 font-semibold ${travelMode === id ? "bg-sc-primary text-white" : "bg-sc-elevated text-sc-muted"}`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div className="hidden space-y-3 lg:block">{notes}</div>
          </div>
        </div>
        <div className="order-3 space-y-3 lg:hidden">{notes}</div>
      </div>
    </div>
  );
}

/** A usable value, or null for empty text and the API's "Not available". */
function known(value) {
  const text = String(value ?? "").trim();
  return text && !/^(not available|address unavailable)/i.test(text) ? text : null;
}

const GOOD_SOURCES = ["ABDM HFR Registered", "SMARTCARE Registered", "ABDM registered", "Hospital verified"];

/** One honest line about where an entry comes from. */
function SourceBadge({ hospital: h }) {
  const simulated = h.is_mock_data || h.record_classification === "SIMULATED" || h.nationwide_status === "MOCK" || /MOCK|SIMULATED/.test(h.source_label || "");
  const label = simulated
    ? "SIMULATED DEMO"
    : h.directory
    ? `Listed by ${h.directory.separate_sources} public sources, checked ${longDate(h.directory.checked_at)}`
    : h.source_label || h.nationwide_status || (h.record_classification === "VERIFIED" || h.smartcare_verified_data?.is_verified ? "SMARTCARE Registered" : "Not verified yet");
  const tone = simulated ? "bg-amber-500/15 text-sc-warning" : GOOD_SOURCES.includes(label) ? "bg-emerald-500/10 text-sc-success" : "bg-sc-primary/10 text-sc-primary";
  return <span className={`inline-block rounded-full px-2.5 py-0.5 text-[11px] font-bold ${tone}`}>{label}</span>;
}

export function HospitalDiscoveryPage() {
  const { search } = useLocation(); // a link with other search words starts the search again
  return (
    <div className="sc-page flex min-h-screen flex-col text-sc-text">
      <PublicHeader />
      <main className="w-full flex-1 mx-auto max-w-7xl px-4 py-7 sm:px-6">
        <SectionHead as="h1" className="mb-5" eyebrow="Discover Hospitals" title="Find a" accent="Hospital in India" text="Search by name, place, speciality or illness. Every result says where its data comes from." />
        <HospitalFinder key={search} />
      </main>
      <PublicFooter />
    </div>
  );
}
