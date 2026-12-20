"use client";

import { useEffect, useRef, useState } from "react";
import type { Area } from "@/lib/locations";
import type { Incident } from "@/lib/types";

type IncidentMapProps = {
  area: Area;
  incidents: Incident[];
  selectedIncidentId: string;
  onSelectIncident: (id: string) => void;
  currentArea?: Area | null;
  locationAccuracy?: number;
  recenterSignal?: number;
  zoomSignal?: number;
};

export default function IncidentMap({ area, incidents, selectedIncidentId, onSelectIncident, currentArea, recenterSignal = 0, zoomSignal }: IncidentMapProps) {
  const mapContainer = useRef<HTMLDivElement>(null);
  const mapRef = useRef<import("maplibre-gl").Map | null>(null);
  const markersRef = useRef<import("maplibre-gl").Marker[]>([]);
  const [mapReady, setMapReady] = useState(false);
  const [tileError, setTileError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const initialArea = useRef(area);


  useEffect(() => {
    let cancelled = false;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setMapReady(false); setTileError(false);
    let map: import("maplibre-gl").Map | undefined;

    void import("maplibre-gl").then((maplibre) => {
      if (cancelled || !mapContainer.current) return;
      maplibre.setWorkerUrl(new URL("/maplibre-gl-worker.mjs", window.location.origin).href + "?v=" + maplibre.getVersion());
      const instance = new maplibre.Map({
        container: mapContainer.current,
        style: process.env.NEXT_PUBLIC_MAP_STYLE_URL || {
          version: 8,
          sources: { osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, maxzoom: 19, attribution: '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>' } },
          layers: [{id:"osm",type:"raster",source:"osm"}],
        },
        center: [initialArea.current.longitude, initialArea.current.latitude],
        zoom: 11,
        maxZoom: 19,
        attributionControl: false,
        cooperativeGestures: true,
      });
      instance.addControl(new maplibre.NavigationControl({ showCompass: false }), "top-right");
      instance.addControl(new maplibre.AttributionControl({ compact: true }), "bottom-right");
      instance.on("error", () => { if (!cancelled) setTileError(true); });
      instance.once("load", () => setMapReady(true));
      map = instance;
      mapRef.current = instance;
    }).catch(() => { if (!cancelled) setTileError(true); });

    return () => {
      cancelled = true;
      markersRef.current.forEach((marker) => marker.remove());
      markersRef.current = [];
      map?.remove();
      mapRef.current = null;
    };
  }, [attempt]);

  useEffect(() => {
    let cancelled = false;
    void import("maplibre-gl").then((maplibre) => {
      if (cancelled || !mapRef.current) return;
      markersRef.current.forEach((marker) => marker.remove());
      const groups = new Map<string, typeof incidents>();
      incidents.forEach(incident => {
        const key = `${incident.latitude.toFixed(3)},${incident.longitude.toFixed(3)}`;
        groups.set(key,[...(groups.get(key)||[]),incident]);
      });
      markersRef.current = [...groups.entries()].flatMap(([, group]) => {
        const incident = group[0];
        const element = document.createElement("button");
        element.type = "button";
        const category = incident.category;
        const style = category === "smoke" ? "smoke" :
          category === "fog" ? "fog" :
          category === "smog" ? "smog" :
          category === "dust" ? "dust" : "pending";
        element.className = `map-pin map-pin-${style}${group.some(item=>item.id === selectedIncidentId) ? " map-pin-active" : ""}`;
        element.textContent = group.length > 1 ? String(group.length) : "";
        element.setAttribute("aria-label", group.length > 1 ? `Select overlapping observations, ${group.length} reports` : `Select ${incident.title} at approximate location`);
        element.addEventListener("click", () => onSelectIncident(group.find(item=>item.id === selectedIncidentId)?.id || incident.id));
        return new maplibre.Marker({ element, anchor: "bottom" })
          .setLngLat([incident.longitude, incident.latitude])
          .addTo(mapRef.current!);
      });
    });
    return () => {
      cancelled = true;
    };
  }, [incidents, selectedIncidentId, onSelectIncident, mapReady]);

  useEffect(() => {
    if (mapReady) mapRef.current?.jumpTo({center:[area.longitude, area.latitude],zoom:11});
  }, [area, mapReady]);

  useEffect(() => {
    if (!mapReady || recenterSignal <= 0) return;
    const target = area;
    mapRef.current?.flyTo({ center: [target.longitude, target.latitude], zoom: 13, duration: 800 });
  }, [recenterSignal, area, mapReady]);

  useEffect(() => {
    if (mapReady && zoomSignal !== undefined) mapRef.current?.zoomTo(zoomSignal, {duration:250});
  }, [zoomSignal, mapReady]);

  useEffect(() => {
    if (!mapReady || !currentArea) return;
    let marker: import("maplibre-gl").Marker | undefined;
    let cancelled = false;
    void import("maplibre-gl").then((maplibre) => {
      if (cancelled) return;
      const element = document.createElement("div");
      element.className = "current-location-marker";
      element.innerHTML = '<span></span>';
      marker = new maplibre.Marker({element})
        .setLngLat([currentArea.longitude, currentArea.latitude])
        .addTo(mapRef.current!);
    });
    return () => { cancelled = true; marker?.remove(); };
  }, [currentArea, mapReady]);

  useEffect(() => {
    const selected = incidents.find((incident) => incident.id === selectedIncidentId);
    if (selected) mapRef.current?.easeTo({ center: [selected.longitude, selected.latitude], duration: 650 });
  }, [incidents, selectedIncidentId]);

  return <div className="map-wrapper"><div ref={mapContainer} className="map-canvas" aria-label="Interactive incident map" />{tileError && <div className="tile-notice" role="status">Map loading problem. Some tiles may be missing. <button type="button" onClick={() => setAttempt(n => n+1)}>Retry</button> · <a href={`https://www.openstreetmap.org/#map=11/${area.latitude}/${area.longitude}`} target="_blank" rel="noreferrer">Open map</a></div>}</div>;
}
