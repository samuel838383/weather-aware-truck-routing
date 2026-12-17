import { useEffect, useMemo, useRef } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type {
  AnalyzedRoute,
  Checkpoint,
  HeatmapData,
  HeatmapMetric,
  LocationResult,
} from "../types/routing";
import { RISK_COLORS, formatEta } from "../utils/riskStyles";

interface WeatherMapProps {
  origin: LocationResult | null;
  destination: LocationResult | null;
  routes: AnalyzedRoute[];
  selectedRouteId: string | null;
  selectedCheckpoint: Checkpoint | null;
  heatmap: HeatmapData | null;
  forecastHour: number;
  heatmapMetric: HeatmapMetric;
  onSelectRoute: (routeId: string) => void;
  onSelectCheckpoint: (cp: Checkpoint) => void;
}

const DARK_STYLE: maplibregl.StyleSpecification = {
  version: 8,
  sources: {
    "carto-dark": {
      type: "raster",
      tiles: [
        "https://a.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}@2x.png",
        "https://b.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}@2x.png",
        "https://c.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}@2x.png",
      ],
      tileSize: 256,
      attribution: "&copy; OpenStreetMap contributors &copy; CARTO",
    },
  },
  layers: [
    {
      id: "carto-dark-layer",
      type: "raster",
      source: "carto-dark",
      minzoom: 0,
      maxzoom: 19,
    },
  ],
};

const EMPTY_FC: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

function buildHeatmapGeoJSON(
  heatmap: HeatmapData | null,
  hourOffset: number,
  metric: HeatmapMetric
): GeoJSON.FeatureCollection {
  if (!heatmap || !heatmap.frames.length) return EMPTY_FC;
  const frame = heatmap.frames[hourOffset] || heatmap.frames[0];
  if (!frame) return EMPTY_FC;

  return {
    type: "FeatureCollection",
    features: frame.points.map((pt) => {
      const [lon, lat, riskScore, windMph, rainIn, snowIn] = pt;
      let weight = 0.06;
      if (metric === "risk") {
        if (riskScore === 0) weight = 0.06;
        else if (riskScore === 1) weight = 0.42;
        else if (riskScore === 2) weight = 0.68;
        else if (riskScore === 3) weight = 0.9;
        else weight = 1.0;
      } else if (metric === "wind") {
        weight = Math.min(1.0, Math.max(0.05, windMph / 55));
      } else if (metric === "rain") {
        weight = rainIn <= 0.01 ? 0.04 : Math.min(1.0, Math.max(0.15, rainIn / 1.0));
      } else if (metric === "snow") {
        weight = snowIn <= 0.02 ? 0.04 : Math.min(1.0, Math.max(0.15, snowIn / 3.0));
      }

      return {
        type: "Feature",
        geometry: { type: "Point", coordinates: [lon, lat] },
        properties: { weight, riskScore, windMph, rainIn, snowIn },
      };
    }),
  };
}

function nearestCoordIndex(coords: [number, number][], lat: number, lon: number, startIdx: number): number {
  let bestIdx = startIdx;
  let bestDist = Infinity;
  for (let i = startIdx; i < coords.length; i++) {
    const dx = coords[i][0] - lon;
    const dy = coords[i][1] - lat;
    const d = dx * dx + dy * dy;
    if (d < bestDist) {
      bestDist = d;
      bestIdx = i;
    }
    if (i > startIdx + 25 && d > bestDist * 4) break;
  }
  return bestIdx;
}

function buildSegmentedRouteGeoJSON(route: AnalyzedRoute | null): GeoJSON.FeatureCollection {
  if (!route || route.geometry.coordinates.length < 2) return EMPTY_FC;
  const coords = route.geometry.coordinates;
  const cps = route.checkpoints;

  if (!cps.length) {
    return {
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          geometry: { type: "LineString", coordinates: coords },
          properties: { color: RISK_COLORS.low.hex, slug: "low" },
        },
      ],
    };
  }

  // Locate vertex index for each checkpoint monotonically along polyline
  const cpIndices: number[] = [0];
  let cursor = 0;
  for (let i = 1; i < cps.length - 1; i++) {
    cursor = nearestCoordIndex(coords, cps[i].lat, cps[i].lon, cursor);
    cpIndices.push(cursor);
  }
  cpIndices.push(coords.length - 1);

  const features: GeoJSON.Feature[] = [];
  for (let i = 0; i < cps.length; i++) {
    const prevIdx = i === 0 ? 0 : Math.floor((cpIndices[i - 1] + cpIndices[i]) / 2);
    const nextIdx =
      i === cps.length - 1
        ? coords.length - 1
        : Math.max(prevIdx + 1, Math.ceil((cpIndices[i] + cpIndices[i + 1]) / 2));

    const slice = coords.slice(prevIdx, Math.min(coords.length, nextIdx + 1));
    if (slice.length >= 2) {
      const slug = cps[i].risk.slug;
      features.push({
        type: "Feature",
        geometry: { type: "LineString", coordinates: slice },
        properties: { color: RISK_COLORS[slug].hex, slug },
      });
    }
  }

  return { type: "FeatureCollection", features };
}

function buildTruckPositionGeoJSON(
  route: AnalyzedRoute | null,
  forecastHour: number
): GeoJSON.FeatureCollection {
  if (!route || !route.checkpoints.length) return EMPTY_FC;
  const targetMins = forecastHour * 60;
  if (targetMins < 0 || targetMins > route.summary.duration_minutes) return EMPTY_FC;

  const cps = route.checkpoints;
  let lat = cps[0].lat;
  let lon = cps[0].lon;

  for (let i = 0; i < cps.length - 1; i++) {
    const a = cps[i];
    const b = cps[i + 1];
    if (targetMins >= a.elapsed_minutes && targetMins <= b.elapsed_minutes) {
      const span = b.elapsed_minutes - a.elapsed_minutes;
      const t = span > 0 ? (targetMins - a.elapsed_minutes) / span : 0;
      lat = a.lat + t * (b.lat - a.lat);
      lon = a.lon + t * (b.lon - a.lon);
      break;
    }
  }

  return {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        geometry: { type: "Point", coordinates: [lon, lat] },
        properties: { hour: forecastHour },
      },
    ],
  };
}

export function WeatherMap({
  origin,
  destination,
  routes,
  selectedRouteId,
  selectedCheckpoint,
  heatmap,
  forecastHour,
  heatmapMetric,
  onSelectRoute,
  onSelectCheckpoint,
}: WeatherMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const mapLoadedRef = useRef(false);
  const popupRef = useRef<maplibregl.Popup | null>(null);
  const onSelectRouteRef = useRef(onSelectRoute);
  const onSelectCheckpointRef = useRef(onSelectCheckpoint);
  onSelectRouteRef.current = onSelectRoute;
  onSelectCheckpointRef.current = onSelectCheckpoint;

  const selectedRoute = useMemo(
    () => routes.find((r) => r.id === selectedRouteId) || routes[0] || null,
    [routes, selectedRouteId]
  );

  // Initialize MapLibre once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: DARK_STYLE,
      center: [-96.5, 39.5],
      zoom: 3.7,
      attributionControl: false,
    });

    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    map.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");

    map.on("load", () => {
      mapLoadedRef.current = true;

      // Sources
      map.addSource("weather-heatmap-src", { type: "geojson", data: EMPTY_FC });
      map.addSource("unselected-routes-src", { type: "geojson", data: EMPTY_FC });
      map.addSource("selected-route-full-src", { type: "geojson", data: EMPTY_FC });
      map.addSource("selected-route-segs-src", { type: "geojson", data: EMPTY_FC });
      map.addSource("checkpoints-src", { type: "geojson", data: EMPTY_FC });
      map.addSource("endpoints-src", { type: "geojson", data: EMPTY_FC });
      map.addSource("truck-src", { type: "geojson", data: EMPTY_FC });

      // 1. WebGL Corridor Weather Heatmap
      map.addLayer({
        id: "weather-heatmap-layer",
        type: "heatmap",
        source: "weather-heatmap-src",
        paint: {
          "heatmap-weight": ["get", "weight"],
          "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 3, 0.9, 8, 1.6],
          "heatmap-color": [
            "interpolate",
            ["linear"],
            ["heatmap-density"],
            0.0,
            "rgba(15, 23, 42, 0)",
            0.08,
            "rgba(14, 165, 233, 0.16)",
            0.25,
            "rgba(16, 185, 129, 0.36)",
            0.48,
            "rgba(245, 158, 11, 0.62)",
            0.7,
            "rgba(249, 115, 22, 0.78)",
            0.86,
            "rgba(239, 68, 68, 0.88)",
            1.0,
            "rgba(225, 29, 72, 0.95)",
          ],
          "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 3, 28, 6, 46, 9, 68],
          "heatmap-opacity": 0.85,
        },
      });

      // 2. Unselected alternative routes (clickable)
      map.addLayer({
        id: "unselected-routes-layer",
        type: "line",
        source: "unselected-routes-src",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: {
          "line-color": "#94a3b8",
          "line-width": 3.5,
          "line-opacity": 0.6,
          "line-dasharray": [2, 1.5],
        },
      });

      // Invisible wider hit target for unselected routes
      map.addLayer({
        id: "unselected-routes-hit",
        type: "line",
        source: "unselected-routes-src",
        paint: { "line-color": "#000000", "line-width": 16, "line-opacity": 0.0 },
      });

      // 3. Selected route outer casing + risk-colored segments
      map.addLayer({
        id: "selected-route-casing",
        type: "line",
        source: "selected-route-full-src",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: {
          "line-color": "#020617",
          "line-width": 8.5,
          "line-opacity": 0.85,
        },
      });

      map.addLayer({
        id: "selected-route-segs",
        type: "line",
        source: "selected-route-segs-src",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: {
          "line-color": ["get", "color"],
          "line-width": 5,
          "line-opacity": 0.96,
        },
      });

      // 4. Sampled Checkpoints
      map.addLayer({
        id: "checkpoints-layer",
        type: "circle",
        source: "checkpoints-src",
        paint: {
          "circle-radius": [
            "case",
            ["boolean", ["get", "isSelected"], false],
            9,
            ["interpolate", ["linear"], ["zoom"], 3, 4.5, 8, 7],
          ],
          "circle-color": ["get", "color"],
          "circle-stroke-width": [
            "case",
            ["boolean", ["get", "isSelected"], false],
            3,
            1.5,
          ],
          "circle-stroke-color": "#f8fafc",
        },
      });

      // 5. Origin / Destination pins
      map.addLayer({
        id: "endpoints-layer",
        type: "circle",
        source: "endpoints-src",
        paint: {
          "circle-radius": 8,
          "circle-color": ["get", "color"],
          "circle-stroke-width": 2.5,
          "circle-stroke-color": "#0f172a",
        },
      });

      // 6. Live simulated truck position along route at slider hour
      map.addLayer({
        id: "truck-halo-layer",
        type: "circle",
        source: "truck-src",
        paint: {
          "circle-radius": 13,
          "circle-color": "rgba(56, 189, 248, 0.28)",
          "circle-stroke-width": 1.5,
          "circle-stroke-color": "rgba(56, 189, 248, 0.8)",
        },
      });
      map.addLayer({
        id: "truck-core-layer",
        type: "circle",
        source: "truck-src",
        paint: {
          "circle-radius": 6,
          "circle-color": "#38bdf8",
          "circle-stroke-width": 2,
          "circle-stroke-color": "#0f172a",
        },
      });

      // Interactions
      map.on("click", "unselected-routes-hit", (e) => {
        const rid = e.features?.[0]?.properties?.routeId;
        if (rid) onSelectRouteRef.current(rid);
      });

      map.on("mouseenter", "unselected-routes-hit", () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", "unselected-routes-hit", () => {
        map.getCanvas().style.cursor = "";
      });

      map.on("mouseenter", "checkpoints-layer", () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", "checkpoints-layer", () => {
        map.getCanvas().style.cursor = "";
      });

      map.on("click", "checkpoints-layer", (e) => {
        const feat = e.features?.[0];
        if (!feat || !feat.properties) return;
        const cpJson = feat.properties.cpJson;
        if (cpJson) {
          const cp: Checkpoint = JSON.parse(cpJson);
          onSelectCheckpointRef.current(cp);
        }
      });
    });

    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      mapLoadedRef.current = false;
    };
  }, []);

  // Update routes + checkpoints + endpoints + fit bounds when routes or selectedRoute changes
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapLoadedRef.current) return;

    const unselectedSrc = map.getSource("unselected-routes-src") as maplibregl.GeoJSONSource | undefined;
    const fullSrc = map.getSource("selected-route-full-src") as maplibregl.GeoJSONSource | undefined;
    const segsSrc = map.getSource("selected-route-segs-src") as maplibregl.GeoJSONSource | undefined;
    const cpSrc = map.getSource("checkpoints-src") as maplibregl.GeoJSONSource | undefined;
    const endSrc = map.getSource("endpoints-src") as maplibregl.GeoJSONSource | undefined;

    if (!unselectedSrc || !fullSrc || !segsSrc || !cpSrc || !endSrc) return;

    const unselectedFeatures: GeoJSON.Feature[] = routes
      .filter((r) => !selectedRoute || r.id !== selectedRoute.id)
      .map((r) => ({
        type: "Feature",
        geometry: r.geometry,
        properties: { routeId: r.id },
      }));
    unselectedSrc.setData({ type: "FeatureCollection", features: unselectedFeatures });

    if (selectedRoute) {
      fullSrc.setData({
        type: "FeatureCollection",
        features: [{ type: "Feature", geometry: selectedRoute.geometry, properties: {} }],
      });
      segsSrc.setData(buildSegmentedRouteGeoJSON(selectedRoute));

      cpSrc.setData({
        type: "FeatureCollection",
        features: selectedRoute.checkpoints.map((cp) => ({
          type: "Feature",
          geometry: { type: "Point", coordinates: [cp.lon, cp.lat] },
          properties: {
            color: RISK_COLORS[cp.risk.slug].hex,
            isSelected: selectedCheckpoint?.index === cp.index,
            cpJson: JSON.stringify(cp),
          },
        })),
      });
    } else {
      fullSrc.setData(EMPTY_FC);
      segsSrc.setData(EMPTY_FC);
      cpSrc.setData(EMPTY_FC);
    }

    const endpoints: GeoJSON.Feature[] = [];
    if (origin) {
      endpoints.push({
        type: "Feature",
        geometry: { type: "Point", coordinates: [origin.lon, origin.lat] },
        properties: { color: "#38bdf8" },
      });
    }
    if (destination) {
      endpoints.push({
        type: "Feature",
        geometry: { type: "Point", coordinates: [destination.lon, destination.lat] },
        properties: { color: "#10b981" },
      });
    }
    endSrc.setData({ type: "FeatureCollection", features: endpoints });
  }, [routes, selectedRoute, selectedCheckpoint, origin, destination]);

  // Fit bounds when a new route batch arrives
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapLoadedRef.current || routes.length === 0) return;

    const bounds = new maplibregl.LngLatBounds();
    for (const r of routes) {
      for (const coord of r.geometry.coordinates) {
        bounds.extend(coord);
      }
    }
    if (!bounds.isEmpty()) {
      map.fitBounds(bounds, {
        padding: { top: 60, bottom: 165, left: 60, right: 60 },
        duration: 750,
      });
    }
  }, [routes]);

  // Fast 60fps heatmap + truck marker update on slider scrub
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapLoadedRef.current) return;

    const hmSrc = map.getSource("weather-heatmap-src") as maplibregl.GeoJSONSource | undefined;
    if (hmSrc) {
      hmSrc.setData(buildHeatmapGeoJSON(heatmap, forecastHour, heatmapMetric));
    }

    const truckSrc = map.getSource("truck-src") as maplibregl.GeoJSONSource | undefined;
    if (truckSrc) {
      truckSrc.setData(buildTruckPositionGeoJSON(selectedRoute, forecastHour));
    }
  }, [heatmap, forecastHour, heatmapMetric, selectedRoute]);

  // Show popup & smoothly center when a checkpoint is selected
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapLoadedRef.current) return;

    if (popupRef.current) {
      popupRef.current.remove();
      popupRef.current = null;
    }

    if (!selectedCheckpoint) return;

    const cp = selectedCheckpoint;
    const style = RISK_COLORS[cp.risk.slug];
    const html = `
      <div class="min-w-[210px] space-y-1.5 text-xs">
        <div class="flex items-center justify-between gap-2">
          <span class="font-mono font-bold text-slate-100">Mile ${cp.mile}</span>
          <span style="color:${style.hex}" class="font-semibold">${cp.risk.level} Risk</span>
        </div>
        <div class="text-[11px] text-slate-400">ETA: ${formatEta(cp.eta_iso)}</div>
        <div class="grid grid-cols-2 gap-x-3 gap-y-1 rounded bg-slate-900/90 p-1.5 font-mono text-[11px]">
          <span>Wind: ${cp.weather.wind_mph} mph</span>
          <span>Temp: ${cp.weather.temp_f}°F</span>
          <span>Rain: ${cp.weather.rain_in_hr.toFixed(2)} in/h</span>
          <span>Snow: ${cp.weather.snow_in_hr.toFixed(2)} in/h</span>
        </div>
        <div class="text-[10px] leading-snug text-slate-300">${cp.risk.reasons.join(" · ")}</div>
      </div>
    `;

    const popup = new maplibregl.Popup({ offset: 14, maxWidth: "280px" })
      .setLngLat([cp.lon, cp.lat])
      .setHTML(html)
      .addTo(map);
    popupRef.current = popup;

    map.easeTo({
      center: [cp.lon, cp.lat],
      duration: 450,
    });
  }, [selectedCheckpoint]);

  return <div ref={containerRef} className="h-full w-full" />;
}
