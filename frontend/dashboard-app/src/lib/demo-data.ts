import type { EnvironmentReading, Incident } from "./types";
export const DEMO_ENVIRONMENT: EnvironmentReading = {
  temperature: 18, humidity: 65, windSpeed: 8, aqi: 92, pm25: 26,
  condition: "Illustrative conditions", source: "Simulated example",
};
export const DEMO_INCIDENTS: Incident[] = [{
  id: "demo-1", title: "Illustrative haze report", summary: "Simulated observation only; not a real incident.",
  category: "unclear", status: "review", location: "Vadodara (example)", latitude: 22.3, longitude: 73.18,
  createdAt: "", source: "simulated",
}];
