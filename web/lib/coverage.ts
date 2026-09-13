/**
 * Types and loaders for the M0 coverage export.
 *
 * coverage.json is column-oriented: one shared `fields` header and an array of
 * values per county, rather than 3,144 repetitions of eight key names. That is
 * about 80 KB of the 187 KB saved, and it means the reader has to zip the
 * header against each row rather than destructuring an object.
 */

export type Metric = "share" | "noniou";

export interface CoverageMeta {
  panel_months: number;
  panel_start: string;
  panel_end: string;
  counties: number;
  never_observed: number;
  under_75pct: number;
  population_under_75pct: number;
  median_share: number;
  income_quartile_cuts: number[];
  counties_missing_ownership: number;
  observed_counties: number;
  note: string;
  sources: string;
  generated: string;
}

export interface County {
  fips: string;
  /** Fraction of the 134-month panel the county appears in. Never null. */
  share: number | null;
  months: number | null;
  income: number | null;
  /**
   * Share of utilities serving the county that are not investor-owned.
   * Null for 22 counties whose ownership could not be resolved -- distinct
   * from 0, which means "resolved, and none of them are cooperatives".
   */
  noniou: number | null;
  pop: number | null;
  rucc: number | null;
  st: string | null;
  name: string | null;
}

export interface CoveragePayload {
  meta: CoverageMeta;
  fields: string[];
  counties: Record<string, (number | string | null)[]>;
}

/** Zip the shared header against each row into something addressable. */
export function parseCoverage(payload: CoveragePayload): Map<string, County> {
  const idx = Object.fromEntries(payload.fields.map((f, i) => [f, i]));
  const out = new Map<string, County>();

  for (const [fips, row] of Object.entries(payload.counties)) {
    const num = (k: string): number | null => {
      const v = row[idx[k]];
      return typeof v === "number" ? v : null;
    };
    const str = (k: string): string | null => {
      const v = row[idx[k]];
      return typeof v === "string" ? v : null;
    };
    out.set(fips, {
      fips,
      share: num("share"),
      months: num("months"),
      income: num("income"),
      noniou: num("noniou"),
      pop: num("pop"),
      rucc: num("rucc"),
      st: str("st"),
      name: str("name"),
    });
  }
  return out;
}

/**
 * The validated sequential blue ramp, steps 100 -> 700.
 *
 * Used as a threshold scale rather than a continuous one. Coverage is severely
 * skewed -- the median county appears in 97% of the panel -- so a linear ramp
 * paints the whole country at the dark end and shows nothing. The breaks below
 * are the same bands the M0 analysis reports, so the map and the table say the
 * same thing.
 */
// Steps 150/250/400/550/700 of the validated blue ramp. The lightest is 150
// rather than 100: at 100 the palest band sits so close to the page surface
// that the country loses its silhouette, and a choropleth whose landmass you
// cannot find is not recessive, it is broken.
/**
 * The sequential ramp, as custom properties rather than literals.
 *
 * Each theme authors its own five steps in globals.css, in the direction its
 * ground requires: pale -> deep on light, dim -> bright on dark. A sequential
 * ramp cannot simply be inverted, so these resolve per theme at paint time.
 * Consumers must use them in a CSS context -- `style={{ fill }}`, not the SVG
 * `fill` attribute, which is not CSS and does not resolve var().
 */
export const RAMP = [
  "var(--data-1)",
  "var(--data-2)",
  "var(--data-3)",
  "var(--data-4)",
  "var(--data-5)",
];

export interface MetricSpec {
  label: string;
  caption: string;
  legend: string;
  /** Map the county's stored value onto the encoded quantity. */
  encode: (c: County) => number | null;
  /** Upper bounds of the first four bands; the fifth is the remainder. */
  breaks: number[];
  bandLabels: string[];
  format: (v: number) => string;
  /** True where a null is possible and must be shown as absent, not as zero. */
  hasMissing: boolean;
}

export const METRICS: Record<Metric, MetricSpec> = {
  share: {
    label: "Coverage gaps",
    caption:
      "Share of the 134-month outage panel in which the county never appears",
    legend: "share of the panel missing",
    // Encoded as absence, not coverage. Light means "seen throughout" and
    // recedes; dark means "missing" and comes forward. Encoding coverage
    // directly would make the 97% of the map that is fine the loudest thing
    // on it.
    encode: (c) => (c.share === null ? null : 1 - c.share),
    // Breaks set from the observed distribution, not from round numbers.
    // Absence is p50 = 3%, p75 = 19%, p90 = 32%, so equal-width bands would
    // put four fifths of the country in one colour. The top band is reserved
    // for a categorically different state: never seen at all.
    breaks: [0.01, 0.1, 0.33, 0.999],
    bandLabels: ["<1%", "1-10%", "10-33%", "33-99%", "never seen"],
    format: (v) => `${(v * 100).toFixed(1)}%`,
    hasMissing: false,
  },
  noniou: {
    label: "Non-IOU utilities",
    caption:
      "Share of utilities serving the county that are cooperatives or municipals",
    legend: "share of utilities that are co-op or municipal",
    encode: (c) => c.noniou,
    // The observed quartiles: 0.33, 0.50, 0.67, 0.80. Equal-width bands put
    // 2,097 of 3,122 counties in the top two, which is a map of nothing.
    breaks: [0.34, 0.51, 0.67, 0.81],
    bandLabels: ["≤ a third", "a third", "half", "two thirds", "80-100%"],
    format: (v) => `${(v * 100).toFixed(0)}%`,
    hasMissing: true,
  },
};

/** Index into RAMP for a value, given a metric's breaks. */
export function bandIndex(value: number, breaks: number[]): number {
  for (let i = 0; i < breaks.length; i += 1) {
    if (value < breaks[i]) return i;
  }
  return breaks.length;
}
