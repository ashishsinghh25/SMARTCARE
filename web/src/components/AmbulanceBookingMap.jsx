import React, { useEffect, useState } from "react";
import { LiveAmbulanceMap } from "./LiveAmbulanceMap";
import { apiFetch } from "../services/api";

export function AmbulanceBookingMap({
  booking,
  ambulances = [],
  hospitals = [],
  pickupCoords = null,
  onSelectPickup = null,
  heightClass = "h-[420px]",
}) {
  const [routes, setRoutes] = useState({ toPickup: [], toHospital: [] });
  const [routeUnavailable, setRouteUnavailable] = useState(false);

  useEffect(() => {
    if (
      !booking?.ambulance_lat ||
      !booking?.ambulance_lng ||
      !booking?.hospital_lat ||
      !booking?.hospital_lng
    ) {
      setRoutes({ toPickup: [], toHospital: [] });
      setRouteUnavailable(false);
      return undefined;
    }

    let active = true;
    const fetchRoute = (originLat, originLng, destLat, destLng) =>
      apiFetch("/maps/route", {
        method: "POST",
        auth: false,
        body: JSON.stringify({
          origin_lat: originLat,
          origin_lng: originLng,
          dest_lat: destLat,
          dest_lng: destLng,
        }),
      });
    Promise.all([
      fetchRoute(booking.ambulance_lat, booking.ambulance_lng, booking.pickup_lat, booking.pickup_lng),
      fetchRoute(booking.pickup_lat, booking.pickup_lng, booking.hospital_lat, booking.hospital_lng),
    ])
      .then(([toPickup, toHospital]) => {
        if (!active) return;
        const roadRoutes = [toPickup.route, toHospital.route].every(
          (route) => route && ["osrm", "openrouteservice", "local_roads"].includes(route.provider)
        );
        if (!roadRoutes) {
          setRoutes({ toPickup: [], toHospital: [] });
          setRouteUnavailable(true);
          return;
        }
        setRoutes({
          toPickup: toPickup.route.waypoints || [],
          toHospital: toHospital.route.waypoints || [],
        });
        setRouteUnavailable(false);
      })
      .catch(() => {
        if (active) {
          setRoutes({ toPickup: [], toHospital: [] });
          setRouteUnavailable(true);
        }
      });
    return () => {
      active = false;
    };
  }, [
    booking?.id,
    booking?.ambulance_lat,
    booking?.ambulance_lng,
    booking?.hospital_lat,
    booking?.hospital_lng,
    booking?.pickup_lat,
    booking?.pickup_lng,
  ]);

  const trip = booking
    ? {
        id: booking.id,
        status: booking.status,
        patient_lat: booking.pickup_lat,
        patient_lng: booking.pickup_lng,
        hospital_lat: booking.hospital_lat,
        hospital_lng: booking.hospital_lng,
        hospital_name: booking.destination_hospital_name,
        ambulance_lat: booking.ambulance_lat,
        ambulance_lng: booking.ambulance_lng,
        vehicle_number: booking.vehicle_number,
        ambulance_type: booking.ambulance_type,
        driver_name: booking.driver_name,
        gps_label: booking.gps_label || "Awaiting verified driver GPS",
        route_to_patient: routes.toPickup,
        route_to_hospital: routes.toHospital,
      }
    : null;

  return (
    <div className="space-y-2">
      <LiveAmbulanceMap
        trip={trip}
        ambulances={trip ? [] : ambulances}
        hospitals={hospitals}
        pickupCoords={pickupCoords}
        onSelectPickup={onSelectPickup}
        heightClass={heightClass}
      />
      {routeUnavailable && (
        <p className="rounded-lg bg-sc-elevated px-3 py-2 text-xs text-sc-muted">
          Road routing is unavailable; map shows the recorded locations only.
        </p>
      )}
    </div>
  );
}
