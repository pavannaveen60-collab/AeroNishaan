"use client";

import { useEffect, useRef, useState } from "react";
import type { Incident } from "@/lib/types";

type IncidentMapProps = {
  incidents: Incident[];
  selectedIncidentId: string;
  onSelectIncident: (id: string) => void;
};

export default function IncidentMap({ incidents, selectedIncidentId, onSelectIncident }: IncidentMapProps) {
  const mapContainer = useRef<HTMLDivElement>(null);
  const mapRef = useRef<import("maplibre-gl").Map | null>(null);
  const markersRef = useRef<import("maplibre-gl").Marker[]>([]);
  const [mapReady, setMapReady] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let map: import("maplibre-gl").Map | undefined;

    void import("maplibre-gl").then((maplibre) => {
      if (cancelled || !mapContainer.current) return;
      const token = "pk.eyJ1IjoiaGVtYW50aGJhdmltYW5lMDEiLCJhIjoiY214azJrcndvMGNrMjMwb2h0cWR2YjBldiJ9.e5cMpN6v9ImIaNfMncgkEA";
      const instance = new maplibre.Map({
        container: mapContainer.current,
        style: `https://api.mapbox.com/styles/v1/mapbox/streets-v11?access_token=${token}`,
        center: [77.21, 28.61],
        zoom: 12.4,
        attributionControl: false,
        cooperativeGestures: true,
      });
      instance.addControl(new maplibre.NavigationControl({ showCompass: false }), "top-right");
      instance.addControl(new maplibre.AttributionControl({ compact: true }), "bottom-right");
      instance.on("error", (e: maplibre.MaplibreError) => console.error("MapLibre error:", e));
      instance.once("load", () => setMapReady(true));
      map = instance;
      mapRef.current = instance;
    });

    return () => {
      cancelled = true;
      markersRef.current.forEach((marker) => marker.remove());
      markersRef.current = [];
      map?.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    void import("maplibre-gl").then((maplibre) => {
      if (cancelled || !mapRef.current) return;
      markersRef.current.forEach((marker) => marker.remove());
      markersRef.current = incidents.map((incident, index) => {
        const element = document.createElement("button");
        element.type = "button";
        element.className = `map-pin${incident.id === selectedIncidentId ? " map-pin-active" : ""}`;
        element.textContent = String(index + 1).padStart(2, "0");
        element.setAttribute("aria-label", `Select ${incident.title} at approximate location`);
        element.addEventListener("click", () => onSelectIncident(incident.id));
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
    const selected = incidents.find((incident) => incident.id === selectedIncidentId);
    if (selected) mapRef.current?.easeTo({ center: [selected.longitude, selected.latitude], duration: 650 });
  }, [incidents, selectedIncidentId]);

  return <div ref={mapContainer} className="map-canvas" aria-label="Interactive incident map" />;
}
