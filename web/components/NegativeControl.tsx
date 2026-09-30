"use client";

/**
 * Blue-sky versus storm: the falsification test, and the shape of its data.
 *
 * The registered negative control says income should predict restoration time
 * during storms and *not* during ordinary blue-sky outages -- squirrels,
 * vehicles, failed transformers, planned work. If income predicts blue-sky
 * duration too, the storm result is not about storm response and the design
 * has a problem.
 *
 * That comparison is not computed yet, deliberately. It is an
 * income-against-duration association, and running it before the primary model
 * exists would mean knowing part of the answer while choosing how to present
 * the rest. So this component renders the real schema with null cells and says
 * why, rather than hiding the panel until the numbers arrive.
 *
 * Charted with plain SVG and d3-scale. Recharts v2 peers on React 16-18 and
 * Chart.js paints to canvas, which costs the DOM, the accessibility tree, and
 * anything testable. For a grouped bar chart and four stat tiles a library is
 * more code than doing it directly.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { scaleLinear } from "d3-scale";
import TableView, { DataTable } from "@/components/TableView";
import {
  SERIES,
  SERIES_ORDER,
  fmtCount,
  fmtHours,
  type NegativeControlPayload,
  type Series,
} from "@/lib/negativeControl";

import {
  INK,
  INK_SOFT,
  INK_MUTED as MUTED,
  RULE,
  RULE_STRONG,
  SURFACE,
  SURFACE_RAISED as PAPER_RAISED,
  SURFACE_SUNK as PAPER_SUNK,
  DATA_WASH,
  HATCH_BG,
  HATCH_FG,
} from "@/lib/tokens";

const CHART_W = 720;
const ROW_H = 34;
const BAR_H = 11;
const GAP = 2; // the 2px surface gap between adjacent fills
const LABEL_W = 92;
const VALUE_W = 58;

export default function NegativeControl({
  dataUrl = "/data/negative_control.json",
}: {
  dataUrl?: string;
}) {
  const [data, setData] = useState<NegativeControlPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hover, setHover] = useState<{
    bucket: string;
    series: Series;
    pct: number;
    n: number;
    x: number;
    y: number;
  } | null>(null);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    fetch(dataUrl)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((d: NegativeControlPayload) => {
        if (!cancelled) setData(d);
      })
      .catch((e) => {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e));
      });
    return () => {
      cancelled = true;
    };
  }, [dataUrl]);

  const buckets = data?.duration_histogram.storm.map((b) => b.bucket) ?? [];

  const x = useMemo(() => {
    if (!data) return null;
    const max = Math.max(
      ...data.duration_histogram.storm.map((b) => b.pct),
      ...data.duration_histogram.blue_sky.map((b) => b.pct),
    );
    return scaleLinear()
      .domain([0, Math.ceil(max / 5) * 5])
      .range([0, CHART_W - LABEL_W - VALUE_W]);
  }, [data]);

  if (error) {
    return (
      <div className="rounded border border-red-300 bg-red-50 p-4 text-sm text-red-800">
        Could not load {dataUrl}: {error}
      </div>
    );
  }
  if (!data || !x) {
    return (
      <div className="flex h-64 items-center justify-center text-sm" style={{ color: MUTED }}>
        Loading…
      </div>
    );
  }

  const { storm, blue_sky: blue } = data.populations;
  const totalCH = storm.total_customer_hours + blue.total_customer_hours;
  const totalEvents = storm.events + blue.events;
  const chartH = buckets.length * ROW_H + 28;

  return (
    <div ref={wrapRef} className="relative w-full">
      <header className="mb-6">
        <h2 className="text-xl font-semibold tracking-tight" style={{ color: INK }}>
          Blue-sky versus storm
        </h2>
        <p className="mt-1 max-w-2xl text-sm" style={{ color: INK_SOFT }}>
          Every eligible outage, split by whether a NOAA storm episode was
          running when it peaked. The blue-sky population is the registered
          negative control: whatever the storm analysis finds, it should{" "}
          <em>not</em> find it here.
        </p>
      </header>

      {/* Tier 1: the numbers that are a number, not a chart. */}
      <div className="mb-10 grid grid-cols-2 gap-px overflow-hidden rounded-lg md:grid-cols-4"
           style={{ background: RULE }}>
        <Tile
          value={`${((storm.events / totalEvents) * 100).toFixed(0)}%`}
          label="of outages are storm-linked"
          detail={`${fmtCount(storm.events)} of ${fmtCount(totalEvents)}`}
        />
        <Tile
          value={`${((storm.total_customer_hours / totalCH) * 100).toFixed(0)}%`}
          label="of customer-hours lost"
          detail={`${fmtCount(storm.total_customer_hours)} of ${fmtCount(totalCH)} hours`}
          emphasis
        />
        <Tile
          value={`${(storm.median_restore_h / blue.median_restore_h).toFixed(1)}×`}
          label="longer median restoration"
          detail={`${fmtHours(storm.median_restore_h)} against ${fmtHours(blue.median_restore_h)}`}
        />
        <Tile
          value={`${(storm.p99_restore_h / blue.p99_restore_h).toFixed(1)}×`}
          label="longer at the 99th percentile"
          detail={`${fmtHours(storm.p99_restore_h)} against ${fmtHours(blue.p99_restore_h)}`}
        />
      </div>

      {/* Tier 2: the distribution. */}
      <section className="mb-12">
        <div className="mb-1 flex flex-wrap items-baseline justify-between gap-3">
          <h3 className="text-sm font-semibold" style={{ color: INK }}>
            How long restoration takes
          </h3>
          <Legend />
        </div>
        <p className="mb-3 text-xs" style={{ color: MUTED }}>
          Share of each population, so the two are comparable despite blue-sky
          outages being nearly four times as numerous.
        </p>

        <svg
          viewBox={`0 0 ${CHART_W} ${chartH}`}
          className="h-auto w-full"
          role="img"
          aria-label="Restoration duration distribution, storm-linked versus blue-sky outages"
        >
          {/* Recessive gridlines behind the marks. */}
          {x.ticks(5).map((t) => (
            <g key={t}>
              <line
                x1={LABEL_W + x(t)}
                x2={LABEL_W + x(t)}
                y1={0}
                y2={buckets.length * ROW_H}
                stroke={RULE}
                strokeWidth={1}
              />
              <text
                x={LABEL_W + x(t)}
                y={buckets.length * ROW_H + 16}
                textAnchor="middle"
                fontSize={10}
                fill={MUTED}
              >
                {t}%
              </text>
            </g>
          ))}

          {buckets.map((bucket, i) => {
            const y0 = i * ROW_H;
            return (
              <g key={bucket}>
                <text
                  x={LABEL_W - 10}
                  y={y0 + ROW_H / 2 + 4}
                  textAnchor="end"
                  fontSize={11}
                  fill={INK_SOFT}
                >
                  {bucket}
                </text>

                {/* The pair label sits past the LONGER bar. Anchoring it to
                    the storm bar alone put it on top of the blue-sky bar in
                    every row where blue-sky leads, which is the top half. */}
                {(() => {
                  const wide = Math.max(
                    x(data.duration_histogram.storm[i].pct),
                    x(data.duration_histogram.blue_sky[i].pct),
                  );
                  return (
                    <text
                      x={LABEL_W + wide + 8}
                      y={y0 + ROW_H / 2 + 4}
                      fontSize={10}
                      fill={MUTED}
                    >
                      {data.duration_histogram.storm[i].pct.toFixed(1)}% /{" "}
                      {data.duration_histogram.blue_sky[i].pct.toFixed(1)}%
                    </text>
                  );
                })()}

                {SERIES_ORDER.map((s, si) => {
                  const bin = data.duration_histogram[s][i];
                  const w = Math.max(x(bin.pct), 1);
                  const y = y0 + ROW_H / 2 - BAR_H - GAP / 2 + si * (BAR_H + GAP);
                  return (
                    <g key={s}>
                      <rect
                        x={LABEL_W}
                        y={y}
                        width={w}
                        height={BAR_H}
                        rx={3}
                        fill={SERIES[s].color}
                        onMouseOver={(e) => {
                          const box = wrapRef.current?.getBoundingClientRect();
                          setHover({
                            bucket,
                            series: s,
                            pct: bin.pct,
                            n: bin.n,
                            x: e.clientX - (box?.left ?? 0),
                            y: e.clientY - (box?.top ?? 0),
                          });
                        }}
                        onMouseOut={() => setHover(null)}
                      />
                    </g>
                  );
                })}
              </g>
            );
          })}
        </svg>

        <p className="mt-3 max-w-2xl text-xs leading-relaxed" style={{ color: MUTED }}>
          Outages lasting more than three days are{" "}
          <strong style={{ color: INK }}>
            {(
              data.duration_histogram.storm[6].pct /
              data.duration_histogram.blue_sky[6].pct
            ).toFixed(0)}
            ×
          </strong>{" "}
          more likely in the storm population. That separation is what makes
          blue-sky outages a usable control rather than just a smaller sample.
        </p>

        <TableView label="the numbers behind this chart">
          <DataTable
            caption="Restoration duration by population. Percentages are the share of each population; counts are outages."
            columns={[
              { header: "Duration" },
              { header: "Storm-linked" },
              { header: "Storm outages" },
              { header: "Blue-sky" },
              { header: "Blue-sky outages" },
            ]}
            rows={buckets.map((bucket, i) => ({
              key: bucket,
              cells: [
                { value: bucket },
                { value: `${data.duration_histogram.storm[i].pct.toFixed(2)}%` },
                { value: data.duration_histogram.storm[i].n.toLocaleString() },
                { value: `${data.duration_histogram.blue_sky[i].pct.toFixed(2)}%` },
                { value: data.duration_histogram.blue_sky[i].n.toLocaleString() },
              ],
            }))}
            footnote={`${data.meta.outcome}. Panel ${data.meta.panel}.`}
          />
        </TableView>
      </section>

      {/* Tier 3: the control itself, deliberately empty. */}
      <PendingPanel data={data} />

      {hover && (
        <div
          className="pointer-events-none absolute z-10 rounded-md border px-3 py-2.5 text-[13px]"
          style={{
            background: PAPER_RAISED,
            boxShadow: "0 8px 24px rgb(0 0 0 / 0.28)", left: hover.x + 14, top: hover.y + 14, borderColor: RULE }}
          role="tooltip"
        >
          <div className="flex items-center gap-2 font-semibold" style={{ color: INK }}>
            <span
              className="inline-block h-2.5 w-2.5 rounded-sm"
              style={{ background: SERIES[hover.series].color }}
            />
            {SERIES[hover.series].label}
          </div>
          <div className="mt-1" style={{ color: INK_SOFT }}>
            {hover.bucket} &middot;{" "}
            <span style={{ color: INK }}>{hover.pct.toFixed(2)}%</span> of the
            population
          </div>
          <div style={{ color: MUTED }}>{hover.n.toLocaleString()} outages</div>
        </div>
      )}

      <p className="mt-8 text-xs" style={{ color: MUTED }}>
        {data.meta.outcome}. Panel {data.meta.panel}. Scope: {data.meta.scope}.
      </p>
    </div>
  );
}

function Tile({
  value,
  label,
  detail,
  emphasis = false,
}: {
  value: string;
  label: string;
  detail: string;
  emphasis?: boolean;
}) {
  return (
    <div className="px-4 py-4" style={{ background: emphasis ? DATA_WASH : SURFACE }}>
      <div
        className="text-3xl font-semibold tabular-nums tracking-tight"
        style={{ color: emphasis ? SERIES.storm.color : INK }}
      >
        {value}
      </div>
      <div className="mt-0.5 text-xs font-medium" style={{ color: INK_SOFT }}>
        {label}
      </div>
      <div className="mt-1 text-[11px]" style={{ color: MUTED }}>
        {detail}
      </div>
    </div>
  );
}

function Legend() {
  return (
    <div className="flex items-center gap-4 text-xs">
      {SERIES_ORDER.map((s) => (
        <span key={s} className="flex items-center gap-1.5" style={{ color: INK_SOFT }}>
          <span
            className="inline-block h-2.5 w-2.5 rounded-sm"
            style={{ background: SERIES[s].color }}
          />
          {SERIES[s].label}
        </span>
      ))}
    </div>
  );
}

/**
 * The negative control, not yet computed.
 *
 * Rendered as the real grid rather than hidden, because the emptiness is the
 * point: it shows exactly what will be filled in, and that it was deliberately
 * left alone until the primary model runs.
 */
function PendingPanel({ data }: { data: NegativeControlPayload }) {
  const grid = data.by_income_quartile;
  const pending = grid.status === "pending_m3";

  return (
    <section
      className="rounded-lg border border-dashed p-5"
      style={{ borderColor: pending ? RULE_STRONG : RULE, background: pending ? PAPER_RAISED : SURFACE }}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold" style={{ color: INK }}>
            Restoration by income quartile
          </h3>
          <p className="mt-1 max-w-xl text-xs leading-relaxed" style={{ color: INK_SOFT }}>
            The falsification test: income should separate the storm rows and
            not the blue-sky ones.
          </p>
        </div>
        {pending && (
          <span
            className="rounded-full px-2.5 py-1 text-[11px] font-medium"
            style={{ background: PAPER_SUNK, color: MUTED }}
          >
            awaiting M3
          </span>
        )}
      </div>

      <div className="mt-4 overflow-x-auto">
        <table className="w-full min-w-[520px] border-collapse text-xs">
          <caption className="sr-only">
            Median restoration time by household-income quartile, split by
            storm-linked and blue-sky outages.
          </caption>
          <thead>
            <tr style={{ color: MUTED }}>
              <th scope="col" className="py-2 text-left font-medium">
                Population
              </th>
              {[1, 2, 3, 4].map((q) => (
                <th key={q} scope="col" className="py-2 text-right font-medium">
                  Q{q}
                  {grid.income_quartile_cuts && (
                    <span className="ml-1 font-normal">
                      {q === 1
                        ? `<$${(grid.income_quartile_cuts[0] / 1000).toFixed(0)}k`
                        : q === 4
                          ? `>$${(grid.income_quartile_cuts[2] / 1000).toFixed(0)}k`
                          : ""}
                    </span>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {SERIES_ORDER.map((s) => (
              <tr key={s} className="border-t" style={{ borderColor: RULE }}>
                <th scope="row" className="py-2.5 text-left font-medium">
                  <span className="flex items-center gap-1.5" style={{ color: INK_SOFT }}>
                    <span
                      className="inline-block h-2.5 w-2.5 rounded-sm"
                      style={{ background: SERIES[s].color }}
                    />
                    {SERIES[s].label}
                  </span>
                </th>
                {grid[s].map((cell) => (
                  <td key={cell.income_quartile} className="py-2.5 text-right">
                    {cell.median_restore_h === null ? (
                      <>
                        {/* The stripe deliberately echoes the map's hatch for
                            "not resolvable" -- same visual language for the
                            same idea. It carries no text, so the sentence
                            beside it is what a screen reader actually gets. */}
                        <span
                          aria-hidden
                          className="inline-block h-3 w-12 rounded"
                          style={{
                            background:
                              `repeating-linear-gradient(135deg,${HATCH_FG} 0 4px,${HATCH_BG} 4px 8px)`,
                          }}
                        />
                        <span className="sr-only">
                          Not yet computed, deliberately. This cell is filled in
                          only after the primary model runs.
                        </span>
                      </>
                    ) : (
                      <span className="tabular-nums" style={{ color: INK }}>
                        {fmtHours(cell.median_restore_h)}
                      </span>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {pending && grid.why && (
        <p
          className="mt-4 border-t pt-3 text-[11px] leading-relaxed"
          style={{ borderColor: RULE, color: MUTED }}
        >
          <strong style={{ color: INK_SOFT }}>Why this is empty. </strong>
          {grid.why}
        </p>
      )}

      {/* The control did not come back clean, and the page says so rather than
          leaving a reader to notice the contradiction unaided. Hazard ratio and
          interval are the registered primary result in analysis/m3_results.json
          (stratified Cox, cluster bootstrap over utilities, Amendment 4). */}
      {!pending && (
        <p
          className="mt-4 border-t pt-3 text-[11px] leading-relaxed"
          style={{ borderColor: RULE, color: MUTED }}
        >
          <strong style={{ color: INK_SOFT }}>What the control shows. </strong>
          Income separates the blue-sky rows more steeply than the storm rows —
          the opposite of a clean falsification. Blue-sky outages are equipment
          failures, animals and vehicles on calm days, so a gradient there
          cannot be storm-response inequity. It is structural: poorer counties
          are more rural, with longer circuits and thinner crew coverage, and
          that shows up in every outage they have, storm or not. This is exactly
          what the control exists to catch — an unadjusted comparison finds an
          income effect that adjustment does not support. The registered
          estimand holds storm, measured severity, ownership, population and
          rurality fixed, and returns a hazard ratio of{" "}
          <span className="tabular-nums" style={{ color: INK_SOFT }}>0.96</span>{" "}
          with a bootstrap interval of{" "}
          <span className="tabular-nums" style={{ color: INK_SOFT }}>
            [0.88, 1.04]
          </span>
          : no detectable difference. Fitted the same way to the blue-sky
          outages (Amendment 7), the control returns{" "}
          <span className="tabular-nums" style={{ color: INK_SOFT }}>0.95</span>{" "}
          with an interval of{" "}
          <span className="tabular-nums" style={{ color: INK_SOFT }}>
            [0.898, 1.011]
          </span>
          : it includes no difference, so the control passes — narrowly.
        </p>
      )}
    </section>
  );
}
