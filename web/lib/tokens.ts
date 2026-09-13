/**
 * The palette, as references rather than values.
 *
 * Every colour is authored once in `app/globals.css`, twice over — the dark
 * theme on `:root` and the light theme on `:root[data-theme="light"]` — and
 * these are `var()` references into that. Nothing here is a literal, because a
 * literal cannot change when the reader flips the toggle.
 *
 * The constraint that follows: these must be used in a CSS context. React's
 * `style={{ }}` is real CSS and resolves them; SVG presentation attributes
 * (`fill="…"`, `stroke="…"`) are not CSS and will render the string verbatim.
 * The map therefore paints its counties through `style`, not through `fill` —
 * see the comment on RAMP in lib/coverage.ts.
 */

/** The ground the page is printed on. */
export const GROUND = "var(--ground)";
/** A panel separated from the ground by a half-step, never by a shadow. */
export const SURFACE = "var(--surface)";
export const SURFACE_RAISED = "var(--surface-raised)";
/** Chips and inset labels. */
export const SURFACE_SUNK = "var(--surface-sunk)";

export const INK = "var(--ink)";
export const INK_SOFT = "var(--ink-soft)";
export const INK_MUTED = "var(--ink-muted)";

export const RULE = "var(--rule)";
export const RULE_STRONG = "var(--rule-strong)";
export const RULE_FAINT = "var(--rule-faint)";

/**
 * The hatch for "not resolvable" — 22 counties with no ownership match.
 * Deliberately outside the sequential ramp in both themes: a county that could
 * not be resolved must never read as a low value.
 */
export const HATCH = "var(--hatch)";
export const HATCH_BG = "var(--hatch-bg)";
export const HATCH_FG = "var(--hatch-fg)";

/** Hairline between adjacent counties, drawn in the ground colour. */
export const MAP_EDGE = "var(--map-edge)";

/** Tints the one panel carrying a comparison. The palest step that still reads
 *  as deliberate on its ground. */
export const DATA_WASH = "var(--data-wash)";
