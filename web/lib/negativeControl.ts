/**
 * Types and loaders for the blue-sky vs storm export.
 *
 * The file ships in two halves on purpose. Everything that is not an
 * income-against-duration association is real; every income-stratified cell is
 * null and flagged `pending_m3`. Computing the negative control before the
 * primary model is fitted would mean knowing part of the answer while deciding
 * how to present the rest, so the schema is final and the values are not there
 * yet. The UI is built against the final schema and says so.
 */

export interface Population {
  events: number;
  counties: number;
  median_restore_h: number;
  p90_restore_h: number;
  p99_restore_h: number;
  mean_restore_h: number;
  pct_right_censored: number;
  pct_at_grid_floor: number;
  total_customer_hours: number;
}

export interface HistogramBin {
  bucket: string;
  n: number;
  pct: number;
}

export interface IncomeCell {
  income_quartile: number;
  events: number | null;
  median_restore_h: number | null;
  p90_restore_h: number | null;
  mean_restore_h: number | null;
}

export interface NegativeControlPayload {
  meta: {
    generated: string;
    panel: string;
    outcome: string;
    grid_minutes: number;
    definition: { storm: string; blue_sky: string };
    scope: string;
  };
  populations: { storm: Population; blue_sky: Population };
  duration_histogram: { storm: HistogramBin[]; blue_sky: HistogramBin[] };
  by_income_quartile: {
    status: "pending_m3" | "computed";
    why?: string;
    unlocked_at?: string;
    income_quartile_cuts: number[] | null;
    storm: IncomeCell[];
    blue_sky: IncomeCell[];
  };
}

export type Series = "storm" | "blue_sky";

/**
 * Categorical slots 1 and 2 of the validated palette. Checked with the
 * validator rather than by eye: worst adjacent CVD Delta E 24.7 (protan),
 * normal-vision 33.6, both clear of the floors, and both clear 3:1 on the
 * light surface.
 */
export const SERIES: Record<
  Series,
  { label: string; color: string; short: string }
> = {
  storm: { label: "Storm-linked", color: "#2a78d6", short: "storm" },
  blue_sky: { label: "Blue-sky", color: "#eb6834", short: "blue-sky" },
};

export const SERIES_ORDER: Series[] = ["storm", "blue_sky"];

export function fmtCount(n: number): string {
  if (n >= 1e9) return `${(n / 1e9).toFixed(2)}bn`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(0)}k`;
  return String(n);
}

export function fmtHours(h: number): string {
  if (h >= 24) return `${(h / 24).toFixed(1)}d`;
  return `${h}h`;
}
