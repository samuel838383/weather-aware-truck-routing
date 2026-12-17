import { useEffect, useRef, useState } from "react";
import { Loader2, MapPin } from "lucide-react";
import { searchLocations } from "../api/client";
import type { LocationResult } from "../types/routing";

interface LocationAutocompleteProps {
  label: string;
  placeholder: string;
  value: string;
  selectedLocation: LocationResult | null;
  accentColor?: "sky" | "emerald";
  onChangeText: (text: string) => void;
  onSelectLocation: (loc: LocationResult) => void;
}

export function LocationAutocomplete({
  label,
  placeholder,
  value,
  selectedLocation,
  accentColor = "sky",
  onChangeText,
  onSelectLocation,
}: LocationAutocompleteProps) {
  const [results, setResults] = useState<LocationResult[]>([]);
  const [isOpen, setIsOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  useEffect(() => {
    const q = value.trim();
    if (q.length < 2 || (selectedLocation && selectedLocation.name === value)) {
      setResults([]);
      setIsOpen(false);
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setLoading(true);
      try {
        const items = await searchLocations(q, controller.signal);
        setResults(items);
        setIsOpen(items.length > 0);
        setActiveIndex(-1);
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          setResults([]);
        }
      } finally {
        setLoading(false);
      }
    }, 280);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [value, selectedLocation]);

  const handleSelect = (loc: LocationResult) => {
    onSelectLocation(loc);
    setIsOpen(false);
    setResults([]);
  };

  const dotClass = accentColor === "emerald" ? "text-emerald-400" : "text-sky-400";

  return (
    <div ref={containerRef} className="relative">
      <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-400">
        {label}
      </label>
      <div className="relative">
        <MapPin className={`pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 ${dotClass}`} />
        <input
          type="text"
          value={value}
          placeholder={placeholder}
          onChange={(e) => onChangeText(e.target.value)}
          onFocus={() => {
            if (results.length > 0 && !selectedLocation) setIsOpen(true);
          }}
          onKeyDown={(e) => {
            if (!isOpen || results.length === 0) return;
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setActiveIndex((prev) => (prev + 1) % results.length);
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setActiveIndex((prev) => (prev <= 0 ? results.length - 1 : prev - 1));
            } else if (e.key === "Enter" && activeIndex >= 0) {
              e.preventDefault();
              handleSelect(results[activeIndex]);
            } else if (e.key === "Escape") {
              setIsOpen(false);
            }
          }}
          className="w-full rounded-lg border border-slate-700/80 bg-slate-900/90 py-2 pl-9 pr-8 text-sm text-slate-100 placeholder-slate-500 transition focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-500/20"
        />
        {loading && (
          <Loader2 className="absolute right-2.5 top-1/2 h-4 w-4 -translate-y-1/2 animate-spin text-slate-400" />
        )}
      </div>

      {isOpen && results.length > 0 && (
        <ul className="absolute z-50 mt-1 max-h-52 w-full overflow-y-auto rounded-lg border border-slate-700 bg-slate-900/95 p-1 shadow-2xl backdrop-blur-md">
          {results.map((item, idx) => (
            <li key={`${item.lat}-${item.lon}-${idx}`}>
              <button
                type="button"
                onClick={() => handleSelect(item)}
                className={`flex w-full flex-col rounded-md px-2.5 py-1.5 text-left transition ${
                  idx === activeIndex ? "bg-sky-500/20 text-sky-200" : "hover:bg-slate-800/90"
                }`}
              >
                <span className="text-xs font-medium text-slate-100">{item.name}</span>
                <span className="truncate text-[11px] text-slate-400">{item.display_name}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
