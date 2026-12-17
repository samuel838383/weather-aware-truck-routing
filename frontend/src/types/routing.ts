export type RiskSlug = "low" | "moderate" | "high" | "severe" | "no_travel";

export type RiskLabel = "Low" | "Moderate" | "High" | "Severe" | "No Travel";

export type HeatmapMetric = "risk" | "wind" | "rain" | "snow";

export type WeatherScenario = "live" | "winter_storm" | "high_wind";

export interface LocationResult {
  name: string;
  display_name: string;
  lat: number;
  lon: number;
  country?: string;
  admin1?: string;
}

export interface WeatherSample {
  wind_mph: number;
  wind_gusts_mph: number;
  rain_in_hr: number;
  snow_in_hr: number;
  temp_f: number;
  visibility_miles: number;
  weather_code: number;
  condition: string;
  forecast_note?: string | null;
}

export interface CheckpointRisk {
  level: RiskLabel;
  slug: RiskSlug;
  score: number;
  wind_risk: RiskLabel;
  rain_risk: RiskLabel;
  snow_risk: RiskLabel;
  load_escalated: boolean;
  reasons: string[];
}

export interface Checkpoint {
  index: number;
  mile: number;
  segment_miles: number;
  lat: number;
  lon: number;
  elapsed_minutes: number;
  eta_iso: string;
  is_origin: boolean;
  is_destination: boolean;
  weather: WeatherSample;
  risk: CheckpointRisk;
}

export interface RouteSummary {
  distance_miles: number;
  duration_minutes: number;
  average_risk: number;
  max_risk_level: RiskLabel;
  max_risk_slug: RiskSlug;
  no_travel_miles: number;
  severe_miles: number;
  high_miles: number;
  moderate_miles: number;
  low_miles: number;
  max_wind_mph: number;
  max_rain_in_hr: number;
  max_snow_in_hr: number;
  load_escalations: number;
  checkpoint_count: number;
}

export interface AnalyzedRoute {
  id: string;
  name: string;
  short_name: string;
  via: string;
  rank: number;
  is_recommended: boolean;
  recommendation_reason: string;
  safety_warning?: string | null;
  geometry: {
    type: "LineString";
    coordinates: [number, number][]; // [lon, lat]
  };
  summary: RouteSummary;
  checkpoints: Checkpoint[];
}

export type HeatmapPointTuple = [
  number, // 0: lon
  number, // 1: lat
  number, // 2: risk_score (0..4)
  number, // 3: wind_mph
  number, // 4: rain_in_hr
  number, // 5: snow_in_hr
  number  // 6: temp_f
];

export interface HeatmapFrame {
  hour_offset: number;
  timestamp_iso: string;
  max_risk_score: number;
  points: HeatmapPointTuple[];
}

export interface HeatmapData {
  point_count: number;
  fields: string[];
  frames: HeatmapFrame[];
}

export interface AnalyzeResponse {
  origin: LocationResult;
  destination: LocationResult;
  departure_time: string;
  load_weight_lbs: number;
  sample_interval_miles: 10 | 25 | 50;
  scenario: WeatherScenario;
  routes: AnalyzedRoute[];
  heatmap: HeatmapData;
}
