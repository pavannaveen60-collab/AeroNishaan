"use client";

import { useEffect, useState } from "react";
import AppShell from "@/components/app-shell";
import { fetchDashboardData, weatherDescription } from "@/lib/api";
import { DEFAULT_AREA, CITIES, type Area } from "@/lib/locations";
import type { EnvironmentReading } from "@/lib/types";

export default function ForecastPage() {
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
  useEffect(() => { let active=true; fetchDashboardData(area).then(r=>{if(active)setEnvironment(r.environment??{});}); return()=>{active=false}; }, [area]);
  const forecast = environment.forecast ?? [];
  const temperatures = forecast.map(item=>item.temperature).filter((v):v is number=>v!==undefined);
  const min=temperatures.length ? Math.min(...temperatures) : 0;
  const max=temperatures.length ? Math.max(...temperatures) : 1;
  return <AppShell title="Weather forecast">
    <div className="page-toolbar"><label>Location<select value={area.id} onChange={event=>{const next=CITIES.find(c=>c.id===event.target.value)??area;setArea(next);localStorage.setItem("aero_area",JSON.stringify(next));}}>{CITIES.map(city=><option key={city.id} value={city.id}>{city.label}</option>)}</select></label></div>
    {forecast.length ? <>
      <section className="trend-chart" aria-label="Temperature trend">      {forecast.map((item)=>{const temp=item.temperature;const height=temp===undefined?0:16+((temp-min)/(max-min||1))*84;return <div key={item.timestamp}><i style={{height:`${height}%`}} /><small>{new Date(item.timestamp).toLocaleTimeString("en-IN",{hour:"numeric",timeZone:"Asia/Kolkata"})}</small>{temp!==undefined&&<strong>{temp}°</strong>}</div>;})}</section>
      <section className="forecast-page-grid">{forecast.map(item=>{const date=new Date(item.timestamp);return <article key={item.timestamp}><small>{date.toLocaleDateString("en-IN",{weekday:"short",month:"short",day:"numeric",timeZone:"Asia/Kolkata"})}</small><strong>{date.toLocaleTimeString("en-IN",{hour:"numeric",minute:"2-digit",timeZone:"Asia/Kolkata"})}</strong><h3>{item.temperature===undefined?"—":`${item.temperature}°C`}</h3><p>{weatherDescription(item.weatherCode)}</p><p>Rain: {item.precipitationProbability===undefined?"Unavailable":`${item.precipitationProbability}%`}</p><p>Visibility: {item.visibility===undefined?"Unavailable":`${item.visibility.toFixed(1)} km`}</p></article>;})}</section>
    </>:<section className="info-panel"><p>Forecast unavailable from the API.</p></section>}
  </AppShell>;
}
