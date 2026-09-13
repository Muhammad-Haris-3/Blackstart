"use client";

/**
 * The absence map.
 *
 * Two views of the same geography, and the point is that they look alike:
 *
 *   Coverage gaps   how much of the 134-month panel a county never appears in
 *   Non-IOU share   how much of it is served by cooperatives and municipals
 *
 * Coverage in America's only national outage archive is graded by who owns the
 * wires and not at all by how rich the county is, so the two maps are near
 * mirrors. That resemblance is the finding, which is why they are a toggle on
 * one map rather than two figures a reader has to hold in their head at once.
 *
 * Two encoding decisions worth knowing before changing anything:
 *
 *   Absence, not coverage.  The median county appears in 97% of the panel, so
 *   a light-to-dark ramp on *coverage* paints the entire country at the dark
 *   end and hides the story. Encoding 1 - share puts "seen throughout" at the
 *   pale end where it recedes and lets the gaps come forward.
 *
 *   One channel, one meaning.  The sequential ramp carries measured values,
 *   including a measured zero. Texture is reserved strictly for "we could not
 *   resolve this" -- the 22 counties with no ownership match -- so a hatch can
 *   never be mistaken for a real low value.
 *
 * Rendered with d3-geo directly rather than react-simple-maps, which peers on
 * React 16-18 and will not install against the React 19 this app ships.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { geoAlbersUsa, geoPath } from "d3-geo";
import { feature, mesh } from "topojson-client";
import type { Feature, FeatureCollection, Geometry } from "geojson";
import TableView, { DataTable } from "@/components/TableView";
import {
  METRICS,
  RAMP,
  bandIndex,
  parseCoverage,
  type County,
  type CoveragePayload,
  type Metric,
} from "@/lib/coverage";

const WIDTH = 975;
const HEIGHT = 610;

import {
  GROUND,
  SURFACE,
  INK,
  INK_SOFT,
  HATCH as HATCH_INK,
  HATCH_BG,
  SURFACE_RAISED,
  INK_MUTED,
  RULE_STRONG,
  RULE_FAINT,
  MAP_EDGE,
} from "@/lib/tokens";

interface Props {
  topoUrl?: string;
  dataUrl?: string;
}

interface Hover {
  county: County;
  x: number;
  y: number;
}

export default function AbsenceMap({
  topoUrl = "/data/counties.topo.json",
  dataUrl = "/data/coverage.json",
}: Props) {
  const [features, setFeatures] = useState<Feature<Geometry>[] | null>(null);
  const [outline, setOutline] = useState<Geometry | null>(null);
  const [counties, setCounties] = useState<Map<string, County> | null>(null);
  const [meta, setMeta] = useState<CoveragePayload["meta"] | null>(null);
  const [metric, setMetric] = useState<Metric>("share");
  const [hover, setHover] = useState<Hover | null>(null);
  const [error, setError] = useState<string | null>(null);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;

    (async () => {
      try {
        const [topoRes, dataRes] = await Promise.all([
          fetch(topoUrl),
          fetch(dataUrl),
        ]);
        if (!topoRes.ok || !dataRes.ok) {
          throw new Error(`topo ${topoRes.status}, coverage ${dataRes.status}`);
        }
        const topo = await topoRes.json();
        const payload = (await dataRes.json()) as CoveragePayload;
        if (cancelled) return;

        // The export writes a single TopoJSON object; take whichever key it
        // landed on rather than hardcoding a name that could change.
        const objectKey = Object.keys(topo.objects)[0];
        const fc = feature(
          topo,
          topo.objects[objectKey],
        ) as unknown as FeatureCollection<Geometry>;

        // The exterior boundary as one path. Pale fills recede toward the
        // surface by design; without an outline the landmass stops reading as
        // a landmass at the light end of the ramp.
        setOutline(
          mesh(topo, topo.objects[objectKey], (a, b) => a === b) as Geometry,
        );
        setFeatures(fc.features);
        setCounties(parseCoverage(payload));
        setMeta(payload.meta);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e));
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [topoUrl, dataUrl]);

  // geoAlbersUsa places Alaska and Hawaii in insets and returns null outside
  // the United States, which is the behaviour wanted: a stray territory draws
  // nothing rather than a spike across the Pacific.
  const path = useMemo(
    () =>
      geoPath(
        geoAlbersUsa().scale(1300).translate([WIDTH / 2, HEIGHT / 2]),
      ),
    [],
  );

  const spec = METRICS[metric];

  // The map's text equivalent. A row per county would be 3,144 rows nobody
  // reads; the bands are what the choropleth actually encodes, and they are
  // the same bands the M0 analysis reports, so the two cannot drift apart.
  const bands = useMemo(() => {
    if (!counties) return null;
    const rows = spec.bandLabels.map((label) => ({ label, n: 0, pop: 0 }));
    const unresolved = { n: 0, pop: 0 };
    let totalPop = 0;
    for (const c of counties.values()) {
      const pop = c.pop ?? 0;
      totalPop += pop;
      const v = spec.encode(c);
      // Null is its own row, never folded into the lowest band. Counting the
      // 22 unresolved counties as "no cooperatives here" is the precise
      // mistake this map exists to argue against.
      if (v === null) {
        unresolved.n += 1;
        unresolved.pop += pop;
        continue;
      }
      const row = rows[bandIndex(v, spec.breaks)];
      row.n += 1;
      row.pop += pop;
    }
    return { rows, unresolved, totalPop };
  }, [counties, spec]);

  if (error) {
    return (
      <div className="rounded border border-red-300 bg-red-50 p-4 text-sm text-red-800">
        Could not load map data: {error}
        <div className="mt-1">
          Expected <code>{topoUrl}</code> and <code>{dataUrl}</code> under{" "}
          <code>web/public/</code>.
        </div>
      </div>
    );
  }

  if (!features || !counties || !meta) {
    return (
      <div
        className="flex h-[420px] items-center justify-center text-sm"
        style={{ color: INK_SOFT }}
      >
        Loading map…
      </div>
    );
  }

  return (
    <div ref={wrapRef} className="relative w-full">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2
            className="text-xl font-semibold tracking-tight"
            style={{ color: INK }}
          >
            The counties America&rsquo;s outage record cannot see
          </h2>
          <p className="mt-1 max-w-xl text-sm" style={{ color: INK_SOFT }}>
            {spec.caption}.
          </p>
        </div>

        <div
          role="group"
          aria-label="Choose metric"
          className="flex overflow-hidden rounded-md border text-sm"
          style={{ borderColor: RULE_STRONG }}
        >
          {(Object.keys(METRICS) as Metric[]).map((key) => (
            <button
              key={key}
              type="button"
              onClick={() => setMetric(key)}
              aria-pressed={metric === key}
              className="px-3 py-1.5 transition-colors"
              style={
                metric === key
                  ? { background: INK, color: GROUND }
                  : { background: SURFACE_RAISED, color: INK_SOFT }
              }
            >
              {METRICS[key].label}
            </button>
          ))}
        </div>
      </div>

      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className="h-auto w-full"
        role="img"
        aria-label={`United States counties by ${spec.label}`}
      >
        <defs>
          {/* Texture is the accessibility channel and means exactly one
              thing here: not resolvable. It is never used for a value. */}
          <pattern
            id="nodata"
            width={5}
            height={5}
            patternUnits="userSpaceOnUse"
            patternTransform="rotate(45)"
          >
            <rect width={5} height={5} style={{ fill: HATCH_BG }} />
            <line
              x1={0}
              y1={0}
              x2={0}
              y2={5}
              style={{ stroke: HATCH_INK }}
              strokeWidth={1.4}
            />
          </pattern>
        </defs>

        <g>
          {features.map((f) => {
            const fips =
              (f.properties?.fips as string | undefined) ??
              (f.id != null ? String(f.id) : undefined);
            const d = path(f);
            if (!d || !fips) return null;

            const county = counties.get(fips);
            const value = county ? spec.encode(county) : null;
            const missing = value === null;

            return (
              <path
                key={fips}
                d={d}
                style={{
                  fill: missing
                    ? "url(#nodata)"
                    : RAMP[bandIndex(value, spec.breaks)],
                  stroke: missing ? HATCH_INK : MAP_EDGE,
                }}
                strokeWidth={missing ? 0.5 : 0.18}
                onMouseEnter={(e) => {
                  if (!county) return;
                  const box = wrapRef.current?.getBoundingClientRect();
                  setHover({
                    county,
                    x: e.clientX - (box?.left ?? 0),
                    y: e.clientY - (box?.top ?? 0),
                  });
                }}
                onMouseMove={(e) => {
                  const box = wrapRef.current?.getBoundingClientRect();
                  setHover((h) =>
                    h
                      ? {
                          ...h,
                          x: e.clientX - (box?.left ?? 0),
                          y: e.clientY - (box?.top ?? 0),
                        }
                      : h,
                  );
                }}
                onMouseLeave={() => setHover(null)}
              />
            );
          })}
        </g>

        {outline && (
          <path
            d={path(outline) ?? undefined}
            fill="none"
            stroke={INK_SOFT}
            strokeWidth={0.7}
            strokeLinejoin="round"
            pointerEvents="none"
          />
        )}
      </svg>

      <Legend
        spec={spec}
        missingCount={spec.hasMissing ? meta.counties_missing_ownership : 0}
      />

      {bands && (
        <TableView label="the counties behind this map">
          <DataTable
            caption={`${spec.caption}, grouped into the bands the map is shaded by.`}
            columns={[
              { header: "Band" },
              { header: "Counties" },
              { header: "Population" },
              { header: "Share of population" },
            ]}
            rows={[
              ...bands.rows.map((b, i) => ({
                key: b.label,
                cells: [
                  { value: b.label, swatch: RAMP[i] },
                  { value: b.n.toLocaleString() },
                  { value: b.pop.toLocaleString() },
                  { value: `${((b.pop / bands.totalPop) * 100).toFixed(1)}%` },
                ],
              })),
              ...(spec.hasMissing && bands.unresolved.n
                ? [
                    {
                      key: "unresolved",
                      cells: [
                        { value: "Not resolvable" },
                        { value: bands.unresolved.n.toLocaleString() },
                        { value: bands.unresolved.pop.toLocaleString() },
                        {
                          value: `${(
                            (bands.unresolved.pop / bands.totalPop) *
                            100
                          ).toFixed(1)}%`,
                        },
                      ],
                    },
                  ]
                : []),
            ]}
            footnote={
              spec.hasMissing
                ? "Not resolvable means no ownership match was found, which is different from a county with no cooperatives. It is drawn as a hatch on the map and never as a value on the ramp."
                : `Panel ${meta.panel_start} to ${meta.panel_end}, ${meta.panel_months} months.`
            }
          />
        </TableView>
      )}

      {hover && <Tooltip hover={hover} metric={metric} />}

      <p className="mt-5 max-w-3xl text-xs leading-relaxed" style={{ color: INK_SOFT }}>
        {meta.never_observed} counties never appear across {meta.panel_months}{" "}
        months. {meta.under_75pct.toLocaleString()} counties, home to{" "}
        {(meta.population_under_75pct / 1e6).toFixed(1)} million people, appear in
        under three quarters of the panel.{" "}
        <span style={{ color: HATCH_INK }}>
          Coverage is graded by utility ownership, not by income.
        </span>
        <br />
        Sources: {meta.sources}. Panel {meta.panel_start} to {meta.panel_end}.
      </p>
    </div>
  );
}

function Legend({
  spec,
  missingCount,
}: {
  spec: (typeof METRICS)[Metric];
  missingCount: number;
}) {
  return (
    <div className="mt-3 flex flex-wrap items-center gap-x-8 gap-y-3 text-xs">
      <div>
        <div className="mb-1 uppercase tracking-wide" style={{ color: HATCH_INK, fontSize: 10 }}>
          {spec.legend}
        </div>
        <div className="flex items-stretch">
          {RAMP.map((c, i) => (
            <div key={c} className="flex flex-col">
              <div
                className="h-3 w-16"
                style={{
                  background: c,
                  // A 2px surface gap between fills, per the mark spec.
                  marginRight: i < RAMP.length - 1 ? 2 : 0,
                }}
              />
              <span className="mt-1 pr-2 text-[10px]" style={{ color: INK_SOFT }}>
                {spec.bandLabels[i]}
              </span>
            </div>
          ))}
        </div>
      </div>

      {missingCount > 0 && (
        <div className="flex items-center gap-2 self-start pt-4">
          <svg width={18} height={18} aria-hidden>
            <rect
              width={18}
              height={18}
              fill="url(#nodata)"
              stroke={HATCH_INK}
              strokeWidth={1}
            />
          </svg>
          <span style={{ color: INK_SOFT }}>
            not resolvable ({missingCount} counties) &mdash; not the same as zero
          </span>
        </div>
      )}
    </div>
  );
}

function Tooltip({ hover, metric }: { hover: Hover; metric: Metric }) {
  const { county: c, x, y } = hover;
  const spec = METRICS[metric];
  const raw = metric === "share" ? c.share : c.noniou;

  return (
    // Opaque, not bg-white/97: a translucent white box painted the theme's ink
    // on top of it, which in dark mode is light-on-light and unreadable. The
    // surface and the border both come from the theme now. A tooltip is the one
    // place this system allows a shadow -- it floats over a dense choropleth and
    // a rule alone does not lift it off 3,144 adjacent fills.
    <div
      className="pointer-events-none absolute z-10 w-60 rounded-md border px-3 py-2.5 text-[13px]"
      style={{
        left: x + 14,
        top: y + 14,
        background: SURFACE_RAISED,
        borderColor: RULE_STRONG,
        boxShadow: "0 8px 24px rgb(0 0 0 / 0.28)",
      }}
      role="tooltip"
    >
      <div className="text-sm font-semibold" style={{ color: INK }}>
        {c.name ?? c.fips}
        {c.st ? `, ${c.st}` : ""}
      </div>

      <dl
        className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1"
        style={{ color: INK_MUTED }}
      >
        <dt>{metric === "share" ? "Coverage" : "Non-IOU share"}</dt>
        <dd className="text-right font-semibold" style={{ color: INK }}>
          {raw === null ? (
            <span style={{ color: HATCH_INK }}>not resolvable</span>
          ) : (
            spec.format(raw)
          )}
        </dd>

        {metric === "share" && c.months !== null && (
          <>
            <dt>Months seen</dt>
            <dd className="text-right font-semibold" style={{ color: INK }}>
              {c.months} of 134
            </dd>
          </>
        )}

        {c.income !== null && (
          <>
            <dt>Median income</dt>
            <dd className="text-right font-semibold" style={{ color: INK }}>
              ${c.income.toLocaleString()}
            </dd>
          </>
        )}

        {c.pop !== null && (
          <>
            <dt>Population</dt>
            <dd className="text-right font-semibold" style={{ color: INK }}>
              {c.pop.toLocaleString()}
            </dd>
          </>
        )}
      </dl>

      {raw === null && (
        <p
          className="mt-1.5 border-t pt-1.5 text-[11px] leading-snug"
          style={{ borderColor: RULE_FAINT, color: HATCH_INK }}
        >
          Ownership could not be matched to this county. That is different from
          zero cooperatives.
        </p>
      )}
    </div>
  );
}
