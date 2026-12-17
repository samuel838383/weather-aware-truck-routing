import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  ArrowUpDown,
  Compass,
  Loader2,
  Navigation,
  Scale,
  ShieldCheck,
  Sparkles,
  Truck,
} from "lucide-react";
import { analyzeRoutes } from "./api/client";
import { CheckpointList } from "./components/CheckpointList";
import { ForecastSliderOverlay } from "./components/ForecastSliderOverlay";
import { LocationAutocomplete } from "./components/LocationAutocomplete";
import { RiskRulesPanel } from "./components/RiskRulesPanel";
import { RouteCard } from "./components/RouteCard";
import { WeatherMap } from "./components/WeatherMap";
import type {
  AnalyzeResponse,
  Checkpoint,
  HeatmapMetric,
  LocationResult,
  WeatherScenario,
} from "./types/routing";
import { RISK_COLORS, formatLocalDateTimeInput } from "./utils/riskStyles";

const PRESETS = [
  { label: "Chicago → Denver", origin: "Chicago, IL", dest: "Denver, CO", weight: 42000 },
  { label: "Seattle → Spokane", origin: "Seattle, WA", dest: "Spokane, WA", weight: 36000 },
  { label: "Buffalo → Cleveland", origin: "Buffalo, NY", dest: "Cleveland, OH", weight: 28000 },
];

export default function App() {
  const [originText, setOriginText] = useState("Chicago, IL");
  const [destText, setDestText] = useState("Denver, CO");
  const [originLoc, setOriginLoc] = useState<LocationResult | null>(null);
  const [destLoc, setDestLoc] = useState<LocationResult | null>(null);
  const [departureLocal, setDepartureLocal] = useState(() => formatLocalDateTimeInput(new Date()));
  const [loadWeight, setLoadWeight] = useState<number>(38000);
  const [intervalMiles, setIntervalMiles] = useState<10 | 25 | 50>(25);
  const [scenario, setScenario] = useState<WeatherScenario>("live");

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<AnalyzeResponse | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string | null>(null);
  const [selectedCheckpoint, setSelectedCheckpoint] = useState<Checkpoint | null>(null);
  const [inspectorTab, setInspectorTab] = useState<"checkpoints" | "rules">("checkpoints");

  const [forecastHour, setForecastHour] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [heatmapMetric, setHeatmapMetric] = useState<HeatmapMetric>("risk");

  const selectedRoute = useMemo(() => {
    if (!analysis) return null;
    return analysis.routes.find((r) => r.id === selectedRouteId) || analysis.routes[0] || null;
  }, [analysis, selectedRouteId]);

  // Auto-advance 0-48h animation when playing
  useEffect(() => {
    if (!isPlaying || !analysis) return;
    const id = window.setInterval(() => {
      setForecastHour((prev) => (prev >= 48 ? 0 : prev + 1));
    }, 420);
    return () => window.clearInterval(id);
  }, [isPlaying, analysis]);

  const runAnalysis = async (overrides?: {
    origin?: string;
    dest?: string;
    weight?: number;
    scenarioOverride?: WeatherScenario;
  }) => {
    const oText = overrides?.origin ?? originText;
    const dText = overrides?.dest ?? destText;
    const weight = overrides?.weight ?? loadWeight;
    const activeScenario = overrides?.scenarioOverride ?? scenario;

    if (!oText.trim() || !dText.trim()) {
      setError("Please enter both an origin and a destination.");
      return;
    }

    setLoading(true);
    setError(null);
    setIsPlaying(false);
    setSelectedCheckpoint(null);

    try {
      const isoDeparture = new Date(departureLocal).toISOString();
      const res = await analyzeRoutes({
        origin: !overrides && originLoc ? originLoc : oText.trim(),
        destination: !overrides && destLoc ? destLoc : dText.trim(),
        departure_time: isoDeparture,
        load_weight_lbs: Number(weight) || 0,
        sample_interval_miles: intervalMiles,
        scenario: activeScenario,
      });

      setAnalysis(res);
      setOriginLoc(res.origin);
      setDestLoc(res.destination);
      setSelectedRouteId(res.routes[0]?.id || null);
      setForecastHour(0);
      setInspectorTab("checkpoints");
    } catch (err) {
      setError((err as Error).message || "Failed to analyze routes.");
    } finally {
      setLoading(false);
    }
  };

  const handleSwap = () => {
    setOriginText(destText);
    setDestText(originText);
    setOriginLoc(destLoc);
    setDestLoc(originLoc);
  };

  const applyPreset = (p: (typeof PRESETS)[number]) => {
    setOriginText(p.origin);
    setDestText(p.dest);
    setOriginLoc(null);
    setDestLoc(null);
    setLoadWeight(p.weight);
    void runAnalysis({ origin: p.origin, dest: p.dest, weight: p.weight });
  };

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-slate-950 text-slate-100">
      {/* Top Bar */}
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-800/90 bg-slate-950/95 px-4 py-2.5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-sky-500 to-emerald-500 text-slate-950 shadow-lg shadow-sky-950/40">
            <Truck className="h-5 w-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-bold tracking-tight text-white sm:text-base">
                RouteShield
              </h1>
              <span className="rounded-md bg-sky-500/15 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-sky-300 ring-1 ring-sky-500/30">
                Freight Dispatch
              </span>
            </div>
            <p className="text-[11px] text-slate-400">
              Weather-Aware Truck Routing · Load Risk &amp; 48h Corridor Forecast
            </p>
          </div>
        </div>

        {/* Quick Corridor Presets */}
        <div className="hidden items-center gap-1.5 md:flex">
          <span className="mr-1 text-[11px] font-medium text-slate-500">Quick Routes:</span>
          {PRESETS.map((p) => (
            <button
              key={p.label}
              type="button"
              disabled={loading}
              onClick={() => applyPreset(p)}
              className="rounded-lg border border-slate-800 bg-slate-900/80 px-2.5 py-1 text-[11px] font-medium text-slate-300 transition hover:border-sky-500/50 hover:bg-slate-800 hover:text-white disabled:opacity-50"
            >
              {p.label}
            </button>
          ))}
        </div>
      </header>

      {/* Main Content */}
      <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[440px_1fr]">
        {/* Left Dispatch Sidebar */}
        <aside className="flex min-h-0 flex-col border-r border-slate-800/90 bg-slate-950">
          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {/* Trip Parameters Card */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void runAnalysis();
              }}
              className="space-y-3 rounded-2xl border border-slate-800 bg-slate-900/60 p-3.5"
            >
              <div className="space-y-2.5">
                <LocationAutocomplete
                  label="Origin"
                  placeholder="City, State or lat, lon"
                  value={originText}
                  selectedLocation={originLoc}
                  accentColor="sky"
                  onChangeText={(txt) => {
                    setOriginText(txt);
                    setOriginLoc(null);
                  }}
                  onSelectLocation={(loc) => {
                    setOriginText(loc.name);
                    setOriginLoc(loc);
                  }}
                />

                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={handleSwap}
                    className="-my-1 inline-flex items-center gap-1 rounded-md border border-slate-700/80 bg-slate-900 px-2 py-0.5 text-[10px] font-medium text-slate-400 transition hover:border-slate-600 hover:text-slate-200"
                  >
                    <ArrowUpDown className="h-3 w-3" />
                    Swap
                  </button>
                </div>

                <LocationAutocomplete
                  label="Destination"
                  placeholder="City, State or lat, lon"
                  value={destText}
                  selectedLocation={destLoc}
                  accentColor="emerald"
                  onChangeText={(txt) => {
                    setDestText(txt);
                    setDestLoc(null);
                  }}
                  onSelectLocation={(loc) => {
                    setDestText(loc.name);
                    setDestLoc(loc);
                  }}
                />
              </div>

              {/* Departure & Load Weight */}
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Departure
                  </label>
                  <input
                    type="datetime-local"
                    value={departureLocal}
                    onChange={(e) => setDepartureLocal(e.target.value)}
                    required
                    className="w-full rounded-lg border border-slate-700/80 bg-slate-900/90 px-2.5 py-2 text-xs text-slate-100 focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-500/20"
                  />
                </div>

                <div>
                  <label className="mb-1 flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    <span>Load Weight (lb)</span>
                    <Scale className="h-3 w-3 text-slate-500" />
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={200000}
                    step={500}
                    value={loadWeight}
                    onChange={(e) => setLoadWeight(Math.max(0, Number(e.target.value)))}
                    required
                    className="w-full rounded-lg border border-slate-700/80 bg-slate-900/90 px-2.5 py-2 font-mono text-xs text-slate-100 focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-500/20"
                  />
                </div>
              </div>

              {/* Quick Load Presets + Active Rule Indicator */}
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <div className="flex items-center gap-1">
                  {[20000, 35000, 45000].map((w) => (
                    <button
                      key={w}
                      type="button"
                      onClick={() => setLoadWeight(w)}
                      className={`rounded-md px-2 py-0.5 font-mono text-[10px] transition ${
                        loadWeight === w
                          ? "bg-sky-500/20 text-sky-300 ring-1 ring-sky-500/40"
                          : "bg-slate-800/80 text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {(w / 1000).toFixed(0)}k lb
                    </button>
                  ))}
                </div>
                <span className="text-[10px] text-amber-300/90">
                  {loadWeight > 40000
                    ? "Active: >40k & >30k wind escalations"
                    : loadWeight > 30000
                    ? "Active: >30k wind escalation"
                    : "Standard load thresholds"}
                </span>
              </div>

              {/* Sampling Interval & Weather Mode */}
              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Sample Every
                  </label>
                  <div className="grid grid-cols-3 rounded-lg border border-slate-800 bg-slate-950/70 p-0.5">
                    {([10, 25, 50] as const).map((mi) => (
                      <button
                        key={mi}
                        type="button"
                        onClick={() => setIntervalMiles(mi)}
                        className={`rounded-md py-1 font-mono text-[11px] font-semibold transition ${
                          intervalMiles === mi
                            ? "bg-sky-500 text-slate-950"
                            : "text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {mi}m
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Weather Mode
                  </label>
                  <select
                    value={scenario}
                    onChange={(e) => setScenario(e.target.value as WeatherScenario)}
                    className="w-full rounded-lg border border-slate-700/80 bg-slate-900/90 px-2 py-1.5 text-[11px] text-slate-200 focus:border-sky-500 focus:outline-none"
                  >
                    <option value="live">Live Forecast (Open-Meteo)</option>
                    <option value="winter_storm">Test: Winter Storm Overlay</option>
                    <option value="high_wind">Test: High Crosswind Overlay</option>
                  </select>
                </div>
              </div>

              <button
                type="submit"
                disabled={loading}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-emerald-500 px-4 py-2.5 text-sm font-semibold text-slate-950 shadow-lg shadow-sky-950/40 transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {loading ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Generating 3 Routes &amp; 48h Forecast...
                  </>
                ) : (
                  <>
                    <Compass className="h-4 w-4" />
                    Analyze 3 Safe Routes
                  </>
                )}
              </button>

              {error && (
                <div className="flex items-start gap-2 rounded-lg border border-red-500/40 bg-red-950/40 p-2.5 text-xs text-red-200">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
                  <span>{error}</span>
                </div>
              )}
            </form>

            {/* 3 Route Options */}
            {analysis && (
              <div className="space-y-2.5">
                <div className="flex items-center justify-between px-0.5">
                  <h2 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-300">
                    <ShieldCheck className="h-4 w-4 text-emerald-400" />
                    3 Route Options
                  </h2>
                  <span className="text-[11px] text-slate-400">
                    {analysis.scenario === "live" ? "Live Open-Meteo" : "Simulated Storm Test"}
                  </span>
                </div>

                <div className="space-y-2.5">
                  {analysis.routes.map((route) => (
                    <RouteCard
                      key={route.id}
                      route={route}
                      isSelected={selectedRoute?.id === route.id}
                      onSelect={() => {
                        setSelectedRouteId(route.id);
                        setSelectedCheckpoint(null);
                      }}
                    />
                  ))}
                </div>
              </div>
            )}

            {/* Checkpoints & Rules Inspector */}
            <div className="overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/60">
              <div className="grid grid-cols-2 border-b border-slate-800 bg-slate-950/60">
                <button
                  type="button"
                  onClick={() => setInspectorTab("checkpoints")}
                  className={`py-2 text-xs font-semibold transition ${
                    inspectorTab === "checkpoints"
                      ? "border-b-2 border-sky-400 text-sky-300"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Checkpoints ({selectedRoute?.checkpoints.length ?? 0})
                </button>
                <button
                  type="button"
                  onClick={() => setInspectorTab("rules")}
                  className={`py-2 text-xs font-semibold transition ${
                    inspectorTab === "rules"
                      ? "border-b-2 border-sky-400 text-sky-300"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Risk &amp; Load Rules
                </button>
              </div>

              {inspectorTab === "checkpoints" ? (
                selectedRoute ? (
                  <div className="max-h-72 overflow-y-auto">
                    <CheckpointList
                      checkpoints={selectedRoute.checkpoints}
                      selectedCheckpointIndex={selectedCheckpoint?.index ?? null}
                      onSelectCheckpoint={(cp) => setSelectedCheckpoint(cp)}
                    />
                  </div>
                ) : (
                  <div className="p-4 text-center text-xs text-slate-500">
                    Analyze a route to inspect mile-by-mile weather checkpoints and ETAs.
                  </div>
                )
              ) : (
                <RiskRulesPanel />
              )}
            </div>
          </div>
        </aside>

        {/* Right Interactive Map & 48h Heatmap Stage */}
        <main className="relative min-h-[500px] flex-1 bg-slate-950">
          <WeatherMap
            origin={analysis?.origin ?? originLoc}
            destination={analysis?.destination ?? destLoc}
            routes={analysis?.routes ?? []}
            selectedRouteId={selectedRoute?.id ?? null}
            selectedCheckpoint={selectedCheckpoint}
            heatmap={analysis?.heatmap ?? null}
            forecastHour={forecastHour}
            heatmapMetric={heatmapMetric}
            onSelectRoute={(rid) => {
              setSelectedRouteId(rid);
              setSelectedCheckpoint(null);
            }}
            onSelectCheckpoint={(cp) => setSelectedCheckpoint(cp)}
          />

          {/* Top-Left Risk Legend */}
          <div className="pointer-events-none absolute left-4 top-4 z-10 flex flex-wrap items-center gap-2 rounded-xl border border-slate-700/80 bg-slate-950/85 px-3 py-2 text-[11px] shadow-xl backdrop-blur-md">
            <span className="font-semibold text-slate-300">Risk:</span>
            {(["low", "moderate", "high", "severe", "no_travel"] as const).map((slug) => (
              <span key={slug} className="inline-flex items-center gap-1 text-slate-300">
                <span className={`h-2.5 w-2.5 rounded-full ${RISK_COLORS[slug].bg}`} />
                {RISK_COLORS[slug].label}
              </span>
            ))}
            {analysis && (
              <span className="ml-1 inline-flex items-center gap-1 border-l border-slate-700 pl-2 text-sky-300">
                <span className="h-2.5 w-2.5 rounded-full bg-sky-400 ring-2 ring-sky-400/30" />
                Truck @ +{forecastHour}h
              </span>
            )}
          </div>

          {/* Initial Empty State Callout */}
          {!analysis && !loading && (
            <div className="pointer-events-none absolute inset-0 flex items-center justify-center p-6">
              <div className="pointer-events-auto max-w-md rounded-2xl border border-slate-700/80 bg-slate-950/90 p-6 text-center shadow-2xl backdrop-blur-xl">
                <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-sky-500/15 text-sky-400 ring-1 ring-sky-500/30">
                  <Navigation className="h-6 w-6" />
                </div>
                <h2 className="text-base font-bold text-white">Plan a Weather-Safe Haul</h2>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
                  Enter an origin, destination, departure time, and load weight to compare 3 real
                  truck routes against arrival-time weather forecasts and a 0–48h corridor heatmap.
                </p>
                <div className="mt-4 flex flex-wrap justify-center gap-2">
                  <button
                    type="button"
                    onClick={() => applyPreset(PRESETS[0])}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3.5 py-2 text-xs font-semibold text-slate-950 transition hover:bg-sky-400"
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    Run Chicago → Denver Demo
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Bottom 0-48h Forecast Slider Overlay */}
          {analysis && analysis.heatmap.frames.length > 0 && (
            <div className="pointer-events-none absolute bottom-4 left-4 right-4 z-10 mx-auto max-w-4xl">
              <ForecastSliderOverlay
                frames={analysis.heatmap.frames}
                hourOffset={forecastHour}
                isPlaying={isPlaying}
                metric={heatmapMetric}
                tripDurationHours={(selectedRoute?.summary.duration_minutes ?? 0) / 60}
                onChangeHour={(hr) => {
                  setIsPlaying(false);
                  setForecastHour(hr);
                }}
                onTogglePlay={() => setIsPlaying((p) => !p)}
                onChangeMetric={(m) => setHeatmapMetric(m)}
              />
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
