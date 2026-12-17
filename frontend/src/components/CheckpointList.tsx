import { AlertTriangle, CloudRain, CloudSnow, Wind } from "lucide-react";
import type { Checkpoint } from "../types/routing";
import { RISK_COLORS, formatEta } from "../utils/riskStyles";

interface CheckpointListProps {
  checkpoints: Checkpoint[];
  selectedCheckpointIndex: number | null;
  onSelectCheckpoint: (cp: Checkpoint) => void;
}

export function CheckpointList({
  checkpoints,
  selectedCheckpointIndex,
  onSelectCheckpoint,
}: CheckpointListProps) {
  return (
    <div className="divide-y divide-slate-800/80">
      {checkpoints.map((cp) => {
        const style = RISK_COLORS[cp.risk.slug];
        const isSelected = selectedCheckpointIndex === cp.index;

        return (
          <button
            key={cp.index}
            type="button"
            onClick={() => onSelectCheckpoint(cp)}
            className={`w-full px-3 py-2.5 text-left transition ${
              isSelected ? "bg-sky-500/15" : "hover:bg-slate-800/60"
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs font-semibold text-slate-100">
                  {cp.is_origin ? "Origin (0 mi)" : cp.is_destination ? `Dest (${cp.mile} mi)` : `Mile ${cp.mile}`}
                </span>
                <span className="text-[11px] text-slate-400">{formatEta(cp.eta_iso)}</span>
              </div>
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ${style.badgeBg} ${style.text} border ${style.border}`}
              >
                {cp.risk.load_escalated && <AlertTriangle className="h-2.5 w-2.5" />}
                {cp.risk.level}
              </span>
            </div>

            <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-300">
              <span className="inline-flex items-center gap-1 font-mono">
                <Wind className="h-3 w-3 text-sky-400" />
                {cp.weather.wind_mph} mph
              </span>
              <span className="inline-flex items-center gap-1 font-mono">
                <CloudRain className="h-3 w-3 text-blue-400" />
                {cp.weather.rain_in_hr.toFixed(2)} in/h
              </span>
              <span className="inline-flex items-center gap-1 font-mono">
                <CloudSnow className="h-3 w-3 text-indigo-300" />
                {cp.weather.snow_in_hr.toFixed(2)} in/h
              </span>
              <span className="ml-auto font-mono text-slate-400">{cp.weather.temp_f}°F</span>
            </div>

            {cp.risk.score > 0 && (
              <p className="mt-1 text-[10px] leading-snug text-slate-400">{cp.risk.reasons.join(" · ")}</p>
            )}
          </button>
        );
      })}
    </div>
  );
}
