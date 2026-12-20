import type { EnvironmentReading, Incident, ReportCategory } from "./types";
import { DEFAULT_AREA, type Area } from "./locations";
const BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "").replace(/\/api\/v1$/, "") + "/api/v1";
export const cloudAuth = !!process.env.NEXT_PUBLIC_COGNITO_CLIENT_ID;
const domain = process.env.NEXT_PUBLIC_COGNITO_DOMAIN || "";
const clientId = process.env.NEXT_PUBLIC_COGNITO_CLIENT_ID || "";
const callback = () => window.location.origin + "/";
const base64url = (b: Uint8Array) => btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

export async function signIn() {
  sessionStorage.setItem("aero_return", window.location.pathname + window.location.search);
  const verifier = base64url(crypto.getRandomValues(new Uint8Array(32)));
  const state = crypto.randomUUID();
  sessionStorage.setItem("aero_pkce", verifier);
  sessionStorage.setItem("aero_state", state);
  const challenge = base64url(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier))));
  const query = new URLSearchParams({client_id:clientId,response_type:"code",scope:"openid email",redirect_uri:callback(),state,code_challenge:challenge,code_challenge_method:"S256"});
  window.location.assign(domain + "/oauth2/authorize?" + query);
}

export function isSignedIn() {
  if (!cloudAuth) return true;
  const token = sessionStorage.getItem("aero_id_token");
  if (!token) return false;
  try {
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return typeof payload.exp !== "number" || payload.exp * 1000 > Date.now();
  } catch {
    return false;
  }
}

export function signOut() {
  sessionStorage.removeItem("aero_id_token");
  sessionStorage.removeItem("aero_pkce");
  sessionStorage.removeItem("aero_state");
  window.location.assign(window.location.origin + "/");
}
export async function finishLogin() {
  if (!cloudAuth) return;
  const query = new URLSearchParams(location.search);
  const code = query.get("code");
  if (!code) return;
  const verifier = sessionStorage.getItem("aero_pkce");
  if (!verifier || query.get("state") !== sessionStorage.getItem("aero_state")) throw new Error("Invalid login state");
  const response = await fetch(domain + "/oauth2/token", {method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},
    body:new URLSearchParams({grant_type:"authorization_code",client_id:clientId,code,redirect_uri:callback(),code_verifier:verifier})});
  if (!response.ok) throw new Error("Sign-in failed");
  const token = await response.json();
  sessionStorage.setItem("aero_id_token", token.id_token);
  const returnTo = sessionStorage.getItem("aero_return") || "/";
  sessionStorage.removeItem("aero_pkce"); sessionStorage.removeItem("aero_state");
  sessionStorage.removeItem("aero_return");
  history.replaceState(null,"",returnTo);
}
function headers(): Record<string,string> {
  if (cloudAuth) {
    const token = sessionStorage.getItem("aero_id_token");
    return token ? {Authorization:"Bearer " + token} : {};
  }
  let owner = localStorage.getItem("aero_local_owner");
  if (!owner) { owner = crypto.randomUUID(); localStorage.setItem("aero_local_owner", owner); }
  return {"X-Owner-ID":owner};
}
async function api(path: string, init: RequestInit = {}) {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 45000);
  let response: Response;
  try {
    response = await fetch(BASE + path, {...init, headers:{...headers(),...init.headers}, cache:"no-store", signal:controller.signal});
  } catch (error) {
    if (controller.signal.aborted) throw new Error("The request timed out. Please retry.");
    if (error instanceof TypeError) throw new Error("Unable to reach AeroNishaan. Check your connection and try again.");
    throw new Error(error instanceof Error ? error.message : "API request failed");
  } finally {
    window.clearTimeout(timeout);
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(payload?.error?.details?.detail || payload?.error?.message || payload?.message || (typeof payload?.detail === "string" ? payload.detail : "") || `API returned ${response.status}`);
  }
  return response;
}
type ApiIncident = {
  id: string; category?: ReportCategory; description?: string; status: string;
  public_location?: {latitude:number;longitude:number}; created_at: string; seeded?:boolean;
  analysis?: {simulated?:boolean;title?:string}; report_id?: string;
}
function normalize(row:ApiIncident): Incident[] {
  if (
    !row.public_location ||
    row.status === "rejected" ||
    row.category === "irrelevant"
  ) return [];
  const {latitude,longitude} = row.public_location;
  return [{id:row.id,title:row.analysis?.title || ((row.category || "Unclear") + " observation"),summary:row.description || "Private observation awaiting review.",
    category:row.category || "unclear",status:row.status,location:`${latitude}, ${longitude} (approx.)`,latitude,longitude,
    createdAt:row.created_at,source:row.seeded || row.analysis?.simulated ? "simulated" : "api",reportId:row.report_id}];
}
let loginPromise: Promise<void> | undefined;
export async function fetchDashboardData(area:Area = DEFAULT_AREA): Promise<{connected:boolean;incidents:Incident[];environment?:EnvironmentReading}> {
  try {
    loginPromise ??= finishLogin();
    await loginPromise;
    const query = new URLSearchParams({lat:String(area.latitude),lon:String(area.longitude),label:area.label});
    const [env, incidents] = await Promise.all([
      api("/environment?" + query).then(r=>r.json()),
      api("/incidents").then(r=>r.json()).catch(()=>[] as ApiIncident[]),
    ]);
    return {connected:true,incidents:incidents.flatMap(normalize),environment:{
      temperature:env.weather?.temperature_c ?? undefined, humidity:env.weather?.relative_humidity_pct ?? undefined,
      windSpeed:env.weather?.wind_speed_kmh ?? undefined, aqi:env.aqi?.aqi_us ?? undefined, pm25:env.aqi?.pm2_5_ugm3 ?? undefined,
      visibility:env.weather?.visibility_m == null ? undefined : env.weather.visibility_m/1000,
      pm10:env.aqi?.pm10_ugm3 ?? undefined, apparentTemperature:env.weather?.apparent_temperature_c ?? undefined,
      windDirection:env.weather?.wind_direction_deg ?? undefined, no2:env.aqi?.no2_ugm3 ?? undefined,
      o3:env.aqi?.o3_ugm3 ?? undefined, co:env.aqi?.co_ugm3 ?? undefined,
      forecast:(env.weather?.forecast || []).map((item:{timestamp:string;temperature_c?:number;visibility_m?:number;weather_code?:number;precipitation_probability?:number})=>({
        timestamp:item.timestamp,temperature:item.temperature_c ?? undefined,visibility:item.visibility_m == null ? undefined : item.visibility_m/1000,weatherCode:item.weather_code ?? undefined,precipitationProbability:item.precipitation_probability ?? undefined,
      })),
      timestamp:env.timestamp,condition:weatherDescription(env.weather?.weather_code),source:(env.data_sources || []).join(" · ") + (env.simulated ? " · Some data unavailable/simulated" : ""),
    }};
  } catch { return {connected:false,incidents:[]}; }
}
export function weatherDescription(code?:number) {
  if (code == null) return "Conditions unavailable";
  if (code === 0) return "Clear";
  if (code <= 2) return "Partly cloudy";
  if (code === 3) return "Overcast";
  if (code <= 48) return "Fog";
  if (code <= 57) return "Drizzle";
  if (code <= 67) return "Rain";
  if (code <= 77) return "Snow";
  if (code <= 86) return "Showers";
  return "Thunderstorms";
}
export async function requestIncidentPdf(id:string) {
  return api(`/incidents/${encodeURIComponent(id)}/pdf`,{method:"POST"}).then(r=>r.blob());
}
export async function requestReportPdf(reportId:string) {
  return api(`/reports/${encodeURIComponent(reportId)}/pdf`,{method:"POST"}).then(r=>r.blob());
}

export function savePdf(blob:Blob, id:string) {
  const url=URL.createObjectURL(blob);
  const anchor=document.createElement("a");
  anchor.href=url;
  anchor.download=`aeronishaan-${id}.pdf`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(()=>URL.revokeObjectURL(url),30000);
}

export async function submitPhoto(file:File, latitude:number, longitude:number) {
  const session = await api("/uploads",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({content_type:file.type})}).then(r=>r.json());
  const upload = await api(`/uploads/${session.id}/content`,{method:"PUT",headers:{"Content-Type":file.type},body:file}).then(r=>r.json());
  if (upload.status === "retake") throw new Error("Photo quality too low. Please take a clearer picture.");
  const report = await api("/reports",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({upload_id:session.id,latitude,longitude,privacy_approved:true})}).then(r=>r.json());
  const analysis = report.analysis ?? null;
  let preview: Blob | undefined;
  try {
    if (!report.duplicate_submission) preview = await api(`/uploads/${session.id}/review`).then(r=>r.blob());
  } catch {
    // Persistence success must not depend on optional review-image retrieval.
  }
  return {id:report.id as string,incidentId:report.incident_id as string | undefined,preview,upload,report,analysis,duplicate:report.duplicate_submission === true};
}
export async function analyzePhoto(id:string) {
  return api(`/reports/${id}/analyze`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({privacy_approved:true})}).then(r=>r.json());
}

export async function retryReportAnalysis(reportId:string) {
  return api(`/reports/${encodeURIComponent(reportId)}/analyze`, {
    method:"POST",
    headers:{"Content-Type":"application/json"},
    body:JSON.stringify({privacy_approved:true}),
  }).then(r=>r.json());
}

export async function deleteReport(reportId:string): Promise<void> {
  await api(`/reports/${encodeURIComponent(reportId)}`, {method:"DELETE"});
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export async function fetchReports(): Promise<any[]> {
  return api("/reports").then(r => r.json());
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export async function fetchIncidents(): Promise<any[]> {
  return api("/incidents").then(r => r.json()).catch(() => []);
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export async function fetchReport(reportId:string): Promise<any> {
  return api(`/reports/${encodeURIComponent(reportId)}`).then(r=>r.json());
}

export async function fetchSanitizedReportImage(reportId:string): Promise<string> {
  const blob = await api(`/reports/${encodeURIComponent(reportId)}/image`).then(r=>r.blob());
  return URL.createObjectURL(blob);
}

export type NearbyCommunityAlert = {
  id: string; category: string; distance_km: number; observed_at: string; expires_at: string;
};

export async function getNearbyCommunityAlerts(latitude: number, longitude: number): Promise<NearbyCommunityAlert[]> {
  const result = await api("/reports/community-alerts/nearby", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({latitude, longitude}),
  }).then(response => response.json());
  if (!Array.isArray(result.alerts)) throw new Error("Invalid nearby alert response.");
  return result.alerts;
}

export async function getCommunityAlertStatus(reportId: string): Promise<boolean> {
  const result = await api("/reports/community-alerts/publish/" + encodeURIComponent(reportId)).then(response => response.json());
  return result.shared === true;
}

export async function setCommunityAlertSharing(reportId: string, share: boolean): Promise<boolean> {
  const result = await api("/reports/community-alerts/publish/" + encodeURIComponent(reportId), {
    method: share ? "POST" : "DELETE",
  }).then(response => response.json());
  return result.shared === true;
}
