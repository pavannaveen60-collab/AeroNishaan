"use client";

import { useEffect, useState } from "react";
import AppShell from "@/components/app-shell";
import { fetchDashboardData } from "@/lib/api";
import { DEFAULT_AREA, CITIES, type Area } from "@/lib/locations";
import type { EnvironmentReading } from "@/lib/types";

export default function WeatherPage() {
  const [area, setArea] = useState<Area>(DEFAULT_AREA);
  const [environment, setEnvironment] = useState<EnvironmentReading>({});
  useEffect(() => {
    let saved: Area | null = null;
    try {
      saved = JSON.parse(localStorage.getItem("aero_area") || "null") as Area | null;
      if (!saved) {
        saved = JSON.parse(sessionStorage.getItem("aero_area") || "null") as Area | null;
        if (saved) localStorage.setItem("aero_area", JSON.stringify(saved));
      }
    } catch {}
    if (saved) {
      const timer = window.setTimeout(() => setArea(saved), 0);
      return () => window.clearTimeout(timer);
    }
  }, []);
  useEffect(() => {
    let active = true;
    fetchDashboardData(area).then(result => { if (active) setEnvironment(result.environment ?? {}); });
    return () => { active = false; };
  }, [area]);
  const metrics = [
    ["Temperature", environment.temperature === undefined ? "Unavailable" : `${environment.temperature}°C`],
    ["Feels like", environment.apparentTemperature === undefined ? "Unavailable" : `${environment.apparentTemperature}°C`],
    ["Condition", environment.condition ?? "Unavailable"],
    ["Humidity", environment.humidity === undefined ? "Unavailable" : `${environment.humidity}%`],
    ["Wind", environment.windSpeed === undefined ? "Unavailable" : `${environment.windSpeed} km/h${environment.windDirection === undefined ? "" : ` · ${environment.windDirection}°`}`],
    ["Visibility", environment.visibility === undefined ? "Unavailable" : `${environment.visibility.toFixed(1)} km`],
    ["US AQI", environment.aqi === undefined ? "Unavailable" : String(environment.aqi)],
    ["PM2.5", environment.pm25 === undefined ? "Unavailable" : `${environment.pm25} µg/m³`],
    ["PM10", environment.pm10 === undefined ? "Unavailable" : `${environment.pm10} µg/m³`],
    ["NO2", environment.no2 === undefined ? "Unavailable" : `${environment.no2} µg/m³`],
    ["O3", environment.o3 === undefined ? "Unavailable" : `${environment.o3} µg/m³`],
    ["CO", environment.co === undefined ? "Unavailable" : `${environment.co} µg/m³`],
  ];
  return <AppShell title="Weather & air">
    <div className="page-toolbar"><label>Location<select value={area.id} onChange={event => { const next = CITIES.find(c => c.id === event.target.value) ?? area; setArea(next); localStorage.setItem("aero_area", JSON.stringify(next)); }}>{CITIES.map(city => <option key={city.id} value={city.id}>{city.label}</option>)}</select></label><small>Updated: {environment.timestamp ?? "Unavailable"}</small></div>
    <section className="metric-page-grid">{metrics.map(([label, value]) => <article key={label}><small>{label}</small><strong>{value}</strong></article>)}</section>
    <section className="info-panel"><h2>Data sources</h2><p>{environment.source || "Not provided"}</p><p>Readings are model-based estimates and are not scientific measurements.</p></section>
  </AppShell>;
}
