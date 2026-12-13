import { useEffect } from "react";
import { useMap } from "react-leaflet";
import { addThemedTileLayer } from "./mapTiles";

export function ThemedTileLayer({ theme, onError }) {
  const map = useMap();

  useEffect(
    () => addThemedTileLayer(map, theme, { onError }),
    [map, theme, onError]
  );

  return null;
}
