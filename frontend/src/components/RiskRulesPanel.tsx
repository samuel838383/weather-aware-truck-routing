import { Info, ShieldAlert } from "lucide-react";

export function RiskRulesPanel() {
  const rows = [
    {
      metric: "Wind",
      low: "< 25 mph",
      moderate: "25–34 mph",
      high: "35–44 mph",
      severe: "45–54 mph",
      noTravel: "≥ 55 mph",
    },
    {
      metric: "Rain",
      low: "< 0.10 in/hr",
      moderate: "0.10–0.25",
      high: "0.25–0.50",
      severe: "0.50–1.00",
      noTravel: "> 1.00 in/hr",
    },
    {
      metric: "Snow",
      low: "< 0.5 in/hr",
      moderate: "0.5–1.0",
      high: "1.0–2.0",
      severe: "2.0–3.0",
      noTravel: "> 3.0 in/hr",
    },
  ];

  return (
    <div className="space-y-3 p-3 text-xs">
      <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
        <div className="mb-2 flex items-center gap-1.5 font-semibold text-slate-200">
          <Info className="h-3.5 w-3.5 text-sky-400" />
          Weather Threshold Matrix
        </div>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-[10px]">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="py-1 pr-2">Cond</th>
                <th className="py-1 pr-2 text-emerald-400">Low</th>
                <th className="py-1 pr-2 text-amber-400">Mod</th>
                <th className="py-1 pr-2 text-orange-400">High</th>
                <th className="py-1 pr-2 text-red-400">Severe</th>
                <th className="py-1 text-rose-400">No Trv</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70 font-mono text-slate-300">
              {rows.map((r) => (
                <tr key={r.metric}>
                  <td className="py-1.5 pr-2 font-sans font-semibold text-slate-200">{r.metric}</td>
                  <td className="py-1.5 pr-2">{r.low}</td>
                  <td className="py-1.5 pr-2">{r.moderate}</td>
                  <td className="py-1.5 pr-2">{r.high}</td>
                  <td className="py-1.5 pr-2">{r.severe}</td>
                  <td className="py-1.5">{r.noTravel}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="rounded-lg border border-amber-500/30 bg-amber-950/20 p-2.5">
        <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-amber-300">
          <ShieldAlert className="h-3.5 w-3.5" />
          Load Weight Escalation Rules
        </div>
        <ul className="space-y-1 text-[11px] text-slate-300">
          <li>• Wind ≥ 55 mph → <span className="font-semibold text-rose-400">No Travel</span> for any load</li>
          <li>• Wind 45–54 mph + &gt;30,000 lb → <span className="font-semibold text-rose-400">No Travel</span></li>
          <li>• Wind 35–44 mph + &gt;40,000 lb → <span className="font-semibold text-red-400">Severe</span></li>
        </ul>
      </div>

      <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
        <div className="mb-1 font-semibold text-slate-200">Recommendation Priority</div>
        <ol className="list-inside list-decimal space-y-0.5 text-[11px] text-slate-400">
          <li>Fewest No Travel &amp; Severe miles</li>
          <li>Fewest High-risk miles</li>
          <li>Lowest distance-weighted average risk</li>
          <li>Shortest estimated travel time</li>
        </ol>
      </div>
    </div>
  );
}
