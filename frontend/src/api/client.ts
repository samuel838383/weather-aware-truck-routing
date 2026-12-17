import type { AnalyzeResponse, LocationResult, WeatherScenario } from "../types/routing";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export interface AnalyzeParams {
  origin: string | { lat: number; lon: number; display_name?: string; name?: string };
  destination: string | { lat: number; lon: number; display_name?: string; name?: string };
  departure_time: string;
  load_weight_lbs: number;
  sample_interval_miles: 10 | 25 | 50;
  scenario: WeatherScenario;
}

export async function searchLocations(query: string, signal?: AbortSignal): Promise<LocationResult[]> {
  if (query.trim().length < 2) return [];
  const res = await fetch(`${API_BASE}/api/geocode/?q=${encodeURIComponent(query.trim())}&limit=5`, {
    signal,
  });
  if (!res.ok) return [];
  const data = await res.json();
  return data.results || [];
}

export async function analyzeRoutes(params: AnalyzeParams): Promise<AnalyzeResponse> {
  const res = await fetch(`${API_BASE}/api/routes/analyze/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Request failed with status ${res.status}`);
  }
  return data as AnalyzeResponse;
}
