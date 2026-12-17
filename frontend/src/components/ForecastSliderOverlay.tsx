import { Pause, Play, RotateCcw } from "lucide-react";
import type { HeatmapFrame, HeatmapMetric } from "../types/routing";
import { RISK_COLORS, formatEta, riskSlugFromScore } from "../utils/riskStyles";

interface ForecastSliderOverlayProps {
  frames: HeatmapFrame[];
  hourOffset: number;
  isPlaying: boolean;
  metric: HeatmapMetric;
  tripDurationHours: number;
  onChangeHour: (hour: number) => void;
  onTogglePlay: () => void;
  onChangeMetric: (metric: HeatmapMetric) => void;
}

const METRICS: { id: HeatmapMetric; label: string }[] = [
  { id: "risk", label: "Combined Risk" },
  { id: "wind", label: "Wind (mph)" },
  { id: "rain", label: "Rain (in/hr)" },
  { id: "snow", label: "Snow (in/hr)" },
];

export function ForecastSliderOverlay({
  frames,
  hourOffset,
  isPlaying,
  metric,
  tripDurationHours,
  onChangeHour,
  onTogglePlay,
  onChangeMetric,
}: ForecastSliderOverlayProps) {
  const frame = frames[hourOffset] || frames[0];
  if (!frame) return null;

  const peakSlug = riskSlugFromScore(frame.max_risk_score);
  const peakStyle = RISK_COLORS[peakSlug];
  const tripPct = Math.min(100, Math.max(0, (tripDurationHours / 48) * 100));

  return (
    <div className="pointer-events-auto rounded-2xl border border-slate-700/80 bg-slate-950/90 p-3.5 shadow-2xl backdrop-blur-xl">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={onTogglePlay}
            className="flex h-8 w-8 items-center justify-center rounded-lg bg-sky-500 text-slate-950 shadow transition hover:bg-sky-400"
            title={isPlaying ? "Pause 48h forecast animation" : "Play 48h forecast animation"}
          >
            {isPlaying ? <Pause className="h-4 w-4 fill-current" /> : <Play className="h-4 w-4 fill-current" />}
          </button>
          <button
            type="button"
            onClick={() => onChangeHour(0)}
            className="flex h-8 w-8 items-center justify-center rounded-lg border border-slate-700 bg-slate-900 text-slate-300 transition hover:border-slate-500 hover:text-white"
            title="Reset to Departure (0h)"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </button>

          <div>
            <div className="flex items-center gap-2">
              <span className="font-mono text-xs font-bold text-sky-400">
                T + {hourOffset}h
              </span>
              <span className="text-xs font-medium text-slate-200">
                {formatEta(frame.timestamp_iso)}
              </span>
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${peakStyle.badgeBg} ${peakStyle.text}`}
              >
                Corridor Peak: {peakStyle.label}
              </span>
            </div>
            <div className="text-[10px] text-slate-400">
              0–48h Corridor Forecast Heatmap · Active trip window: 0h – {tripDurationHours.toFixed(1)}h
            </div>
          </div>
        </div>

        {/* Metric toggle pills */}
        <div className="flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-900/90 p-0.5">
          {METRICS.map((m) => (
            <button
              key={m.id}
              type="button"
              onClick={() => onChangeMetric(m.id)}
              className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition ${
                metric === m.id
                  ? "bg-sky-500/20 text-sky-300 ring-1 ring-sky-500/40"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {m.label}
            </button>
          ))}
        </div>
      </div>

      {/* Slider track with active trip window indicator */}
      <div className="relative mt-3 flex items-center">
        <div className="pointer-events-none absolute left-0 right-0 h-2 rounded-full bg-slate-800">
          <div
            className="h-full rounded-full bg-sky-500/35"
            style={{ width: `${tripPct}%` }}
            title="Active Trip Duration Window"
          />
        </div>
        <input
          type="range"
          min={0}
          max={48}
          step={1}
          value={hourOffset}
          onChange={(e) => onChangeHour(Number(e.target.value))}
          aria-label="0 to 48 hour forecast slider"
          className="forecast-slider relative z-10 w-full"
        />
      </div>

      <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-slate-500">
        <span>+0h (Departure)</span>
        <span>+12h</span>
        <span>+24h</span>
        <span>+36h</span>
        <span>+48h</span>
      </div>
    </div>
  );
}
