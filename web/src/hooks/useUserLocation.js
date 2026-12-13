import { useCallback, useEffect, useRef, useState } from "react";

export function haversineMeters(lat1, lng1, lat2, lng2) {
  const R = 6371000;
  const toRad = (deg) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLng = toRad(lng2 - lng1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(Math.max(0, 1 - a)));
}

/**
 * Separates browser geolocation lifecycle from Leaflet map initialization.
 * Never hardcodes fallback coordinates; surfaces permission/error states honestly.
 */
export function useUserLocation({
  autoDetect = true,
  watch = true,
  minMoveMeters = 500,
  minIntervalMs = 15000,
  onSignificantMove = null,
} = {}) {
  const [coords, setCoords] = useState(null); // { lat, lng, accuracy, timestamp }
  const [status, setStatus] = useState(autoDetect ? "detecting" : "idle"); // idle | detecting | granted | denied | unavailable | timeout | error
  const [errorMessage, setErrorMessage] = useState(null);

  const watchIdRef = useRef(null);
  const lastNotifiedRef = useRef({ lat: null, lng: null, ts: 0 });
  const moveCallbackRef = useRef(onSignificantMove);

  useEffect(() => {
    moveCallbackRef.current = onSignificantMove;
  }, [onSignificantMove]);

  const handleSuccess = useCallback(
    (pos, forceNotify = false) => {
      const next = {
        lat: Number(pos.coords.latitude.toFixed(6)),
        lng: Number(pos.coords.longitude.toFixed(6)),
        accuracy: pos.coords.accuracy ? Math.round(pos.coords.accuracy) : null,
        timestamp: pos.timestamp || Date.now(),
      };
      setCoords(next);
      setStatus("granted");
      setErrorMessage(null);

      const prev = lastNotifiedRef.current;
      const now = Date.now();
      const elapsedOk = now - prev.ts >= minIntervalMs;
      const movedDist =
        prev.lat != null && prev.lng != null
          ? haversineMeters(prev.lat, prev.lng, next.lat, next.lng)
          : Infinity;

      if (forceNotify || prev.lat == null || (movedDist >= minMoveMeters && elapsedOk)) {
        lastNotifiedRef.current = { lat: next.lat, lng: next.lng, ts: now };
        moveCallbackRef.current?.(next);
      }
    },
    [minIntervalMs, minMoveMeters]
  );

  const handleError = useCallback((err) => {
    if (!err) {
      setStatus("error");
      setErrorMessage("Unable to determine your current location. Search manually by city, state, or PIN.");
      return;
    }
    if (err.code === 1) {
      setStatus("denied");
      setErrorMessage("Please enable location permission to find nearby hospitals.");
    } else if (err.code === 2) {
      setStatus("unavailable");
      setErrorMessage("GPS signal is unavailable right now. Please search manually by city, state, or PIN.");
    } else if (err.code === 3) {
      setStatus("timeout");
      setErrorMessage("Location request timed out. Tap My Current Location to retry or search manually.");
    } else {
      setStatus("error");
      setErrorMessage(err.message || "Unable to retrieve location.");
    }
  }, []);

  const refreshLocation = useCallback(() => {
    if (typeof navigator === "undefined" || !navigator.geolocation) {
      setStatus("unavailable");
      setErrorMessage("Browser geolocation is unavailable on this device. Please search manually by city, state, or PIN.");
      return;
    }
    setStatus("detecting");
    setErrorMessage(null);
    navigator.geolocation.getCurrentPosition(
      (pos) => handleSuccess(pos, true),
      handleError,
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 10000 }
    );
  }, [handleError, handleSuccess]);

  useEffect(() => {
    if (!autoDetect) return undefined;
    if (typeof navigator === "undefined" || !navigator.geolocation) {
      setStatus("unavailable");
      setErrorMessage("Browser geolocation is unavailable on this device. Please search manually by city, state, or PIN.");
      return undefined;
    }

    setStatus("detecting");
    navigator.geolocation.getCurrentPosition(
      (pos) => handleSuccess(pos, true),
      handleError,
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 15000 }
    );

    if (watch) {
      watchIdRef.current = navigator.geolocation.watchPosition(
        (pos) => handleSuccess(pos, false),
        (err) => {
          // Only downgrade state if we haven't already obtained valid coords OR if user revoked permission
          if (err?.code === 1) handleError(err);
        },
        { enableHighAccuracy: true, timeout: 15000, maximumAge: 10000 }
      );
    }

    return () => {
      if (watchIdRef.current != null && navigator.geolocation?.clearWatch) {
        navigator.geolocation.clearWatch(watchIdRef.current);
        watchIdRef.current = null;
      }
    };
  }, [autoDetect, watch, handleError, handleSuccess]);

  return {
    coords,
    status,
    errorMessage,
    refreshLocation,
  };
}
