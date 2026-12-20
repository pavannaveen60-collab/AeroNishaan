import type { Language } from "./i18n";
import { CITIES } from "./locations";

export function formatObservationDate(value?: string, language: Language = "en") {
  if (!value) return language === "hi" ? "तिथि उपलब्ध नहीं" : "Date unavailable";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const formatted = new Intl.DateTimeFormat(language === "hi" ? "hi-IN" : "en-IN", {
    day: "numeric",
    month: "long",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZone: "Asia/Kolkata",
  }).format(date);
  if (language === "hi") {
    return `${formatted.replace(/am|pm/i, match => match.toLowerCase() === "am" ? "पूर्वाह्न" : "अपराह्न")} IST`;
  }
  return `${formatted} IST`;
}

export function locationLabel(latitude?: number, longitude?: number, fallback?: string) {
  if (latitude !== undefined && longitude !== undefined) {
    const nearest = [...CITIES].sort((a, b) =>
      Math.hypot(a.latitude - latitude, a.longitude - longitude) -
      Math.hypot(b.latitude - latitude, b.longitude - longitude)
    )[0];
    if (nearest && Math.hypot(nearest.latitude - latitude, nearest.longitude - longitude) < 1.5) return nearest.label;
  }
  return fallback || "Approximate observation area";
}

export function humanLabel(value?: unknown) {
  if (value === undefined || value === null || value === "") return "Unavailable";
  return String(value).replace(/[_-]+/g, " ").replace(/\b\w/g, char => char.toUpperCase());
}

export function relevanceLabel(value?: unknown) {
  const labels: Record<string,string> = {
    potentially_relevant: "Potential environmental observation",
    likely_irrelevant: "Does not appear to show an environmental incident",
    inconclusive: "Requires manual review",
    relevance_analysis_unavailable: "Relevance check unavailable",
  };
  return labels[String(value)] || humanLabel(value);
}

export function duplicateLabel(value: Record<string, unknown> | undefined) {
  if (!value) return "Check unavailable";
  if (value.status === "unavailable") return "Check unavailable";
  if (value.is_duplicate) return value.match_type === "exact_sha256" ? "Exact duplicate detected" : "Similar image detected";
  return "No duplicate match found";
}
