export type ReportCategory = "fog" | "mist" | "smog" | "haze" | "smoke" | "open_waste_burning" | "industrial_emissions" | "dust" | "vehicle_smoke" | "unclear" | "irrelevant";
export type ApiConnection = "checking" | "connected" | "demo";
export type ForecastReading = {timestamp:string; temperature?:number; visibility?:number; weatherCode?:number; precipitationProbability?:number};
export type EnvironmentReading = {
  temperature?: number; humidity?: number; windSpeed?: number; aqi?: number; pm25?: number;
  timestamp?: string; condition?: string; source?: string; visibility?:number; pm10?:number; forecast?:ForecastReading[];
  apparentTemperature?: number; windDirection?: number; no2?: number; o3?: number; co?: number;
};
export type Incident = {
  id: string; title: string; summary: string; category: ReportCategory; status: string;
  location: string; latitude: number; longitude: number; createdAt: string;
  source: "api" | "simulated"; confidence?: number; reportId?: string;
};
