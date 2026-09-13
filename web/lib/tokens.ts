/**
 * The palette, once.
 *
 * These values are declared canonically as custom properties in
 * `app/globals.css`, which also carries the reasoning behind them. This module
 * mirrors them for TypeScript because SVG presentation attributes -- `fill`,
 * `stroke` -- are not CSS and do not resolve `var()`. The map is several
 * thousand such attributes, so it needs literals.
 *
 * Use `var(--token)` directly in `style={{ }}` objects, which are real CSS.
 * Import from here only where an SVG attribute or a computed string needs the
 * literal. If you change a value, change it in globals.css first.
 */

/** Ground the page is printed on. */
export const PAPER = "#faf9f7";
/** A panel lifted a half-step without a shadow. */
export const PAPER_RAISED = "#fdfdfc";
/** Chips and inset labels. */
export const PAPER_SUNK = "#f0efec";
/** The one true white, beneath figures that need maximum contrast. */
export const CARD = "#ffffff";

export const INK = "#111418";
export const INK_SOFT = "#52514e";
export const INK_MUTED = "#6f6d68";

export const RULE = "#e4e1db";
export const RULE_STRONG = "#d8d5cf";
export const RULE_FAINT = "#eeece7";

/**
 * The hatch for "not resolvable" -- 22 counties with no ownership match.
 * Deliberately outside the sequential ramp: a county that could not be
 * resolved must never read as a low value. Grey, not a tint of the data.
 */
export const HATCH = "#6f6d68";
export const HATCH_BG = "#f7f6f3";
export const HATCH_FG = "#eceae5";

/** The palest blue that still reads as deliberate; tints a comparison panel. */
export const DATA_WASH = "#f3f6fc";
