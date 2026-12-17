import type { RiskSlug } from "../types/routing";

export const RISK_COLORS: Record<
  RiskSlug,
  {
    hex: string;
    bg: string;
    text: string;
    border: string;
    badgeBg: string;
    label: string;
  }
> = {
  low: {
    hex: "#10b981",
    bg: "bg-emerald-500",
    text: "text-emerald-400",
    border: "border-emerald-500/40",
    badgeBg: "bg-emerald-500/15",
    label: "Low",
  },
  moderate: {
    hex: "#f59e0b",
    bg: "bg-amber-500",
    text: "text-amber-400",
    border: "border-amber-500/40",
    badgeBg: "bg-amber-500/15",
    label: "Moderate",
  },
  high: {
    hex: "#f97316",
    bg: "bg-orange-500",
    text: "text-orange-400",
    border: "border-orange-500/40",
    badgeBg: "bg-orange-500/15",
    label: "High",
  },
  severe: {
    hex: "#ef4444",
    bg: "bg-red-500",
    text: "text-red-400",
    border: "border-red-500/40",
    badgeBg: "bg-red-500/15",
    label: "Severe",
  },
  no_travel: {
    hex: "#e11d48",
    bg: "bg-rose-600",
    text: "text-rose-400",
    border: "border-rose-500/50",
    badgeBg: "bg-rose-500/20",
    label: "No Travel",
  },
};

export function riskSlugFromScore(score: number): RiskSlug {
  if (score >= 4) return "no_travel";
  if (score === 3) return "severe";
  if (score === 2) return "high";
  if (score === 1) return "moderate";
  return "low";
}

export function formatDuration(minutes: number): string {
  const total = Math.max(0, Math.round(minutes));
  const hrs = Math.floor(total / 60);
  const mins = total % 60;
  if (hrs === 0) return `${mins}m`;
  return `${hrs}h ${mins.toString().padStart(2, "0")}m`;
}

export function formatEta(isoString: string): string {
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return isoString;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatLocalDateTimeInput(date: Date): string {
  const pad = (n: number) => n.toString().padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(
    date.getHours()
  )}:${pad(date.getMinutes())}`;
}
