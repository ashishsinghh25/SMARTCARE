import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import { useTheme } from "../context/ThemeContext";
import { addThemedTileLayer, closeMap, safe } from "./mapTiles";

function hospitalPinIcon(verified, selected) {
  const bg = selected ? "#dc2626" : verified ? "#15803d" : "#2563eb";
  const ring = selected ? "ring-4 ring-red-500/30 scale-110" : "";
  return L.divIcon({
    className: "",
    iconSize: [34, 34],
    iconAnchor: [17, 17],
    html: `
      <div style="background:${bg}" class="flex h-8 w-8 items-center justify-center rounded-xl border-2 border-white text-white shadow-md font-bold text-[12px] transition ${ring}">
        H+
      </div>
    `,
  });
}

function userPinIcon() {
  return L.divIcon({
    className: "",
    iconSize: [24, 24],
    iconAnchor: [12, 12],
    html: `
      <div class="relative flex h-6 w-6 items-center justify-center">
        <span class="sc-radar-ring absolute inset-0 rounded-full bg-blue-500/45"></span>
        <span class="relative h-3.5 w-3.5 rounded-full border-2 border-white bg-blue-600 shadow"></span>
      </div>
    `,
  });
}

export function HospitalMap({
  hospitals = [],
  userCoords = null,
  selectedId = null,
  onSelectHospital = null,
  heightClass = "h-[460px]",
}) {
  const { resolved } = useTheme();
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const groupRef = useRef(null);
  const [tileStatus, setTileStatus] = useState(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      center: [20.5937, 78.9629],
      zoom: 5,
      zoomControl: false,
      attributionControl: true,
    });
    L.control.zoom({ position: "bottomright" }).addTo(map);
    const lg = L.layerGroup().addTo(map);
    mapRef.current = map;
    groupRef.current = lg;
    return () => {
      closeMap(map);
      mapRef.current = null;
      groupRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const cleanup = addThemedTileLayer(map, resolved, {
      onError: () => setTileStatus({ theme: resolved, status: "error" }),
    });
    return cleanup;
  }, [resolved]);

  useEffect(() => {
    const map = mapRef.current;
    const lg = groupRef.current;
    if (!map || !lg) return;
    lg.clearLayers();

    const bounds = [];

    if (userCoords?.lat && userCoords?.lng) {
      bounds.push([userCoords.lat, userCoords.lng]);
      L.marker([userCoords.lat, userCoords.lng], { icon: userPinIcon() })
        .bindPopup("<strong>Your Location</strong>")
        .addTo(lg);
    }

    hospitals.forEach((h) => {
      if (h.latitude == null || h.longitude == null) return;
      bounds.push([h.latitude, h.longitude]);
      const isVer = h.smartcare_verified_data ? h.smartcare_verified_data.is_verified : h.is_verified;
      const isSel = h.id === selectedId;
      // Without a known position the route starts empty; a starting point is never made up.
      const start = userCoords?.lat && userCoords?.lng ? `${userCoords.lat}%2C${userCoords.lng}` : "";
      const navUrl = `https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route=${start}%3B${h.latitude}%2C${h.longitude}`;

      const m = L.marker([h.latitude, h.longitude], {
        icon: hospitalPinIcon(isVer, isSel),
        zIndexOffset: isSel ? 900 : 100,
      })
        .bindPopup(
          `<div style="min-width:190px">
            <strong>${safe(h.name)}</strong><br/>
            <span style="color:#64748b">${safe(h.city)}, ${safe(h.state)} ${safe(h.pincode)}</span><br/>
            ${h.hfr_facility_id ? `<span style="font-family:monospace;font-size:11px">HFR: ${safe(h.hfr_facility_id)}</span><br/>` : ""}
            <a href="${navUrl}" target="_blank" rel="noreferrer" style="color:#2563eb;font-weight:700">Open Navigation ↗</a>
          </div>`
        )
        .addTo(lg);

      if (onSelectHospital) {
        m.on("click", () => onSelectHospital(h));
      }
      if (isSel) {
        map.panTo([h.latitude, h.longitude], { animate: true });
      }
    });

    if (bounds.length >= 2 && !selectedId) {
      map.fitBounds(L.latLngBounds(bounds), { padding: [40, 40], maxZoom: 13 });
    } else if (bounds.length === 1) {
      map.setView(bounds[0], 14);
    }
  }, [hospitals, userCoords, selectedId, onSelectHospital]);

  return (
    <div className={`relative w-full overflow-hidden rounded-2xl border border-sc-border bg-sc-elevated ${heightClass}`}>
      <div ref={containerRef} className="h-full w-full z-0" />
      {tileStatus?.theme === resolved && (
        <div role="status" className="absolute left-3 top-3 z-[400] rounded-lg border border-sc-border bg-sc-surface/95 px-2.5 py-1.5 text-[12px] text-sc-muted shadow-sm">
          The map pictures could not be loaded.
        </div>
      )}
    </div>
  );
}
