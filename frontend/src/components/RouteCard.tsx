import { AlertTriangle, Award, Clock, Navigation, ShieldAlert, Wind } from "lucide-react";
import type { AnalyzedRoute } from "../types/routing";
import { RISK_COLORS, formatDuration } from "../utils/riskStyles";

interface RouteCardProps {
  route: AnalyzedRoute;
  isSelected: boolean;
  onSelect: () => void;
}

export function RouteCard({ route, isSelected, onSelect }: RouteCardProps) {
  const s = route.summary;
  const maxStyle = RISK_COLORS[s.max_risk_slug];
  const totalMi = Math.max(s.distance_miles, 0.1);

  const segments: { key: keyof typeof RISK_COLORS; miles: number; label: string }[] = [
    { key: "low", miles: s.low_miles, label: "Low" },
    { key: "moderate", miles: s.moderate_miles, label: "Mod" },
    { key: "high", miles: s.high_miles, label: "High" },
    { key: "severe", miles: s.severe_miles, label: "Sev" },
    { key: "no_travel", miles: s.no_travel_miles, label: "No Trv" },
  ];

  return (
    <button
      type="button"
      onClick={onSelect}
      className={`group w-full rounded-xl border p-3.5 text-left transition-all ${
        isSelected
          ? route.is_recommended
            ? "border-emerald-400/70 bg-slate-900/95 shadow-lg shadow-emerald-950/30 ring-1 ring-emerald-400/30"
            : "border-sky-400/70 bg-slate-900/95 shadow-lg shadow-sky-950/30 ring-1 ring-sky-400/30"
          : "border-slate-800 bg-slate-900/60 hover:border-slate-700 hover:bg-slate-900/90"
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            {route.is_recommended ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-emerald-300 ring-1 ring-emerald-500/40">
                <Award className="h-3 w-3" />
                Recommended #{route.rank}
              </span>
            ) : (
              <span className="inline-flex items-center rounded-full bg-slate-800 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-slate-300">
                Option #{route.rank}
              </span>
            )}
            <span
              className={`inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-semibold ${maxStyle.badgeBg} ${maxStyle.text}`}
            >
              Peak: {s.max_risk_level}
            </span>
          </div>
          <h3 className="mt-1.5 truncate text-sm font-semibold text-slate-100">{route.name}</h3>
        </div>
      </div>

      {/* Primary KPI row */}
      <div className="mt-2.5 grid grid-cols-3 gap-2 rounded-lg bg-slate-950/70 px-2.5 py-2 text-xs">
        <div>
          <div className="flex items-center gap-1 text-[10px] text-slate-400">
            <Navigation className="h-3 w-3" />
            Distance
          </div>
          <div className="font-mono font-semibold text-slate-100">
            {s.distance_miles.toLocaleString()} mi
          </div>
        </div>
        <div>
          <div className="flex items-center gap-1 text-[10px] text-slate-400">
            <Clock className="h-3 w-3" />
            Drive Time
          </div>
          <div className="font-mono font-semibold text-slate-100">
            {formatDuration(s.duration_minutes)}
          </div>
        </div>
        <div>
          <div className="flex items-center gap-1 text-[10px] text-slate-400">
            <Wind className="h-3 w-3" />
            Avg Risk
          </div>
          <div className="font-mono font-semibold text-slate-100">
            {s.average_risk.toFixed(2)} <span className="text-[10px] text-slate-500">/ 4</span>
          </div>
        </div>
      </div>

      {/* Risk Mileage Bar */}
      <div className="mt-2.5">
        <div className="flex h-2 w-full overflow-hidden rounded-full bg-slate-800">
          {segments.map((seg) =>
            seg.miles > 0 ? (
              <div
                key={seg.key}
                style={{ width: `${(seg.miles / totalMi) * 100}%` }}
                className={RISK_COLORS[seg.key].bg}
                title={`${seg.label}: ${seg.miles} mi`}
              />
            ) : null
          )}
        </div>
        <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] text-slate-400">
          {segments.map((seg) =>
            seg.miles > 0 ? (
              <span key={seg.key} className="inline-flex items-center gap-1">
                <span className={`h-1.5 w-1.5 rounded-full ${RISK_COLORS[seg.key].bg}`} />
                <span className="text-slate-300">{seg.label}:</span>
                <span className="font-mono">{seg.miles} mi</span>
              </span>
            ) : null
          )}
        </div>
      </div>

      {/* Rationale & Alerts */}
      <p className="mt-2 text-[11px] leading-relaxed text-slate-300">{route.recommendation_reason}</p>

      {s.load_escalations > 0 && (
        <div className="mt-1.5 inline-flex items-center gap-1 rounded-md bg-amber-500/10 px-2 py-0.5 text-[10px] font-medium text-amber-300">
          <AlertTriangle className="h-3 w-3" />
          Load weight escalated risk at {s.load_escalations} checkpoint{s.load_escalations > 1 ? "s" : ""}
        </div>
      )}

      {route.safety_warning && (
        <div className="mt-2 flex items-start gap-1.5 rounded-lg border border-rose-500/40 bg-rose-950/50 p-2 text-[11px] text-rose-200">
          <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" />
          <span>{route.safety_warning}</span>
        </div>
      )}
    </button>
  );
}
