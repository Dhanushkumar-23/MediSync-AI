import React, { useMemo, useState } from 'react';
import { ArrowRight, MapPin, ShieldAlert, TrendingUp } from 'lucide-react';
import { Facility, RedistributionRecommendation } from '@/types';
import { Badge, RiskBadge } from '@/components/ui';

interface IndiaNetworkMapProps {
  facilities: Facility[];
  recommendations?: RedistributionRecommendation[];
  selectedRecommendationId?: number | null;
  selectedFacilityId?: number | null;
  onSelectFacility?: (fac: Facility) => void;
  onSelectRecommendation?: (rec: RedistributionRecommendation) => void;
}

// Bounding box covering Maharashtra demonstration region (simulated coordinates)
const MIN_LAT = 16.0;
const MAX_LAT = 21.8;
const MIN_LON = 72.1;
const MAX_LON = 79.9;
const SVG_W = 820;
const SVG_H = 440;
const PAD_X = 64;
const PAD_Y = 44;

function project(lat: number, lon: number): { x: number; y: number } {
  const xNorm = (lon - MIN_LON) / (MAX_LON - MIN_LON);
  const yNorm = 1 - (lat - MIN_LAT) / (MAX_LAT - MIN_LAT);
  return {
    x: PAD_X + xNorm * (SVG_W - PAD_X * 2),
    y: PAD_Y + yNorm * (SVG_H - PAD_Y * 2),
  };
}

export const IndiaNetworkMap: React.FC<IndiaNetworkMapProps> = ({
  facilities,
  recommendations = [],
  selectedRecommendationId,
  selectedFacilityId,
  onSelectFacility,
  onSelectRecommendation,
}) => {
  const [hoveredFac, setHoveredFac] = useState<Facility | null>(null);

  const selectedRec = useMemo(
    () => recommendations.find((r) => r.id === selectedRecommendationId) || null,
    [recommendations, selectedRecommendationId]
  );

  const facPoints = useMemo(() => {
    const map = new Map<number, { fac: Facility; x: number; y: number }>();
    for (const f of facilities) {
      const { x, y } = project(f.latitude, f.longitude);
      map.set(f.id, { fac: f, x, y });
    }
    return map;
  }, [facilities]);

  const activeFac = hoveredFac || facilities.find((f) => f.id === selectedFacilityId) || null;

  // Approximate stylized Maharashtra state polygon outline in lat/lon for geographic context
  const stateOutline = useMemo(() => {
    const coords: Array<[number, number]> = [
      [20.1, 72.75],
      [21.4, 74.2],
      [21.6, 77.5],
      [21.3, 80.1],
      [19.5, 80.2],
      [18.2, 77.9],
      [17.2, 76.2],
      [16.1, 74.2],
      [15.8, 73.65],
      [17.5, 73.1],
      [19.0, 72.75],
    ];
    return coords
      .map(([la, lo], i) => {
        const p = project(la, lo);
        return `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`;
      })
      .join(' ') + ' Z';
  }, []);

  return (
    <div className="space-y-3">
      <div className="relative overflow-hidden rounded-xl border border-slate-200 bg-gradient-to-br from-slate-900 via-navy-900 to-slate-900 p-3 text-white">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1 text-xs">
          <div className="flex items-center gap-2 text-slate-200">
            <MapPin className="h-4 w-4 text-sky-400" />
            <span className="font-semibold">Maharashtra Healthcare Supply Network (Simulated Regional Coordinates)</span>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-[11px]">
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-red-500 ring-2 ring-red-400/40" /> Critical Shortage
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-amber-400" /> High Risk
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" /> Surplus / Healthy
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-0.5 w-4 bg-sky-400" /> Redistribution Corridor
            </span>
          </div>
        </div>

        <svg viewBox={`0 0 ${SVG_W} ${SVG_H}`} className="h-[360px] w-full select-none rounded-lg bg-slate-950/50">
          <defs>
            <marker id="arrow-sky" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#38bdf8" />
            </marker>
            <marker id="arrow-amber" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#fbbf24" />
            </marker>
          </defs>

          {/* Subtle lat/lon graticule */}
          {[17, 18, 19, 20, 21].map((lat) => {
            const p = project(lat, MIN_LON);
            return (
              <g key={`lat-${lat}`}>
                <line x1={0} y1={p.y} x2={SVG_W} y2={p.y} stroke="#1e293b" strokeDasharray="3 4" />
                <text x={8} y={p.y - 4} fill="#64748b" fontSize="9">
                  {lat}°N
                </text>
              </g>
            );
          })}
          {[73, 75, 77, 79].map((lon) => {
            const p = project(MIN_LAT, lon);
            return (
              <g key={`lon-${lon}`}>
                <line x1={p.x} y1={0} x2={p.x} y2={SVG_H} stroke="#1e293b" strokeDasharray="3 4" />
                <text x={p.x + 4} y={SVG_H - 8} fill="#64748b" fontSize="9">
                  {lon}°E
                </text>
              </g>
            );
          })}

          {/* Regional outline */}
          <path d={stateOutline} fill="#0f2544" fillOpacity="0.45" stroke="#334155" strokeWidth="1.5" />

          {/* Potential transfer connections */}
          {recommendations.slice(0, 12).map((rec) => {
            const src = facPoints.get(rec.source_facility_id);
            const dst = facPoints.get(rec.destination_facility_id);
            if (!src || !dst) return null;
            const isSelected = selectedRec?.id === rec.id;
            const mx = (src.x + dst.x) / 2;
            const my = (src.y + dst.y) / 2 - 28;
            return (
              <g
                key={rec.id}
                className="cursor-pointer"
                onClick={() => onSelectRecommendation && onSelectRecommendation(rec)}
              >
                <path
                  d={`M ${src.x} ${src.y} Q ${mx} ${my} ${dst.x} ${dst.y}`}
                  fill="none"
                  stroke={isSelected ? '#fbbf24' : '#38bdf8'}
                  strokeWidth={isSelected ? 3 : 1.4}
                  strokeOpacity={isSelected ? 0.98 : 0.4}
                  strokeDasharray={isSelected ? undefined : '5 4'}
                  markerEnd={isSelected ? 'url(#arrow-amber)' : 'url(#arrow-sky)'}
                />
              </g>
            );
          })}

          {/* Facility Markers */}
          {Array.from(facPoints.values()).map(({ fac, x, y }) => {
            const crit = fac.stats?.critical_stockouts ?? 0;
            const high = fac.stats?.high_stockouts ?? 0;
            const surplus = fac.stats?.surplus_medicines ?? 0;
            const isHighlighted =
              selectedFacilityId === fac.id ||
              selectedRec?.source_facility_id === fac.id ||
              selectedRec?.destination_facility_id === fac.id;

            const fill =
              crit > 0 ? '#ef4444' : high > 0 ? '#f59e0b' : surplus > 0 ? '#10b981' : '#38bdf8';

            return (
              <g
                key={fac.id}
                className="cursor-pointer"
                onMouseEnter={() => setHoveredFac(fac)}
                onMouseLeave={() => setHoveredFac(null)}
                onClick={() => onSelectFacility && onSelectFacility(fac)}
              >
                {crit > 0 && (
                  <circle cx={x} cy={y} r={16} fill="#ef4444" fillOpacity="0.22">
                    <animate attributeName="r" values="10;19;10" dur="2.2s" repeatCount="indefinite" />
                  </circle>
                )}
                {isHighlighted && (
                  <circle cx={x} cy={y} r={14} fill="none" stroke="#fbbf24" strokeWidth="2.5" />
                )}
                <circle cx={x} cy={y} r={8} fill={fill} stroke="#ffffff" strokeWidth="2" />
                <text x={x + 12} y={y - 3} fill="#f8fafc" fontSize="11" fontWeight="600">
                  {fac.code} · {fac.city}
                </text>
                <text x={x + 12} y={y + 10} fill="#94a3b8" fontSize="9.5">
                  {crit > 0 ? `${crit} critical` : `${surplus} surplus`} · {fac.stats?.usable_units ?? 0} units
                </text>
              </g>
            );
          })}
        </svg>

        {/* Bottom overlay detail strip */}
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-800/70 px-3 py-2 text-xs text-slate-200">
          {selectedRec ? (
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="amber">Selected Corridor</Badge>
              <span className="font-semibold text-white">{selectedRec.source_facility_code}</span>
              <ArrowRight className="h-3.5 w-3.5 text-amber-400" />
              <span className="font-semibold text-white">{selectedRec.destination_facility_code}</span>
              <span className="text-slate-300">
                · {selectedRec.medicine_name} ({selectedRec.recommended_quantity} units · {selectedRec.distance_km} km · ~
                {selectedRec.estimated_travel_hours}h simulated)
              </span>
            </div>
          ) : activeFac ? (
            <div className="flex flex-wrap items-center gap-3">
              <span className="font-semibold text-white">{activeFac.name}</span>
              <span className="text-slate-300">
                ({activeFac.latitude.toFixed(4)}°N, {activeFac.longitude.toFixed(4)}°E)
              </span>
              <span className="flex items-center gap-1 text-red-300">
                <ShieldAlert className="h-3.5 w-3.5" /> {activeFac.stats?.critical_stockouts ?? 0} critical
              </span>
              <span className="flex items-center gap-1 text-emerald-300">
                <TrendingUp className="h-3.5 w-3.5" /> {activeFac.stats?.surplus_medicines ?? 0} surplus
              </span>
            </div>
          ) : (
            <span className="text-slate-400">
              Hover or click any facility node or transfer corridor to inspect stock risk, coordinates, and simulated transit details.
            </span>
          )}
          <span className="text-[11px] text-slate-400">Simulated regional logistics model (not real-world routing)</span>
        </div>
      </div>
    </div>
  );
};
