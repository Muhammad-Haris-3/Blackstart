"use client";

/**
 * The text equivalent of a chart.
 *
 * Every graphic on this site encodes numbers the SVG itself cannot say out
 * loud: `role="img"` with an aria-label gives a screen reader one sentence of
 * summary and then silence, and the hover tooltips that carry the real values
 * are mouse-only. So each chart ships a table beside it holding exactly the
 * numbers the marks are drawn from.
 *
 * The table is a disclosure rather than always-visible because it is a second
 * rendering of the same data, not extra data -- but it is real DOM either way,
 * so it is findable by browser search and copyable into a spreadsheet.
 *
 * Null is a first-class value here. A cell with no number renders an em dash
 * for sighted readers and a spoken sentence saying *why* it is empty for
 * everyone else. That distinction is the whole project: a missing cell that
 * reads as a zero is the failure mode this site exists to point at.
 */

import { useId, useState, type ReactNode } from "react";

const INK = "#111418";
const INK_SOFT = "#52514e";
const MUTED = "#6f6d68";
const RULE = "#e4e1db";
const SURFACE = "#faf9f7";

export interface TableCell {
  /** `null` means "no value exists", and renders the pending treatment. */
  value: string | null;
  /** Optional identity swatch, drawn before the text in a row-header cell. */
  swatch?: string;
}

export interface TableRow {
  key: string;
  cells: TableCell[];
}

export interface TableColumn {
  header: string;
  align?: "left" | "right";
}

export function DataTable({
  caption,
  columns,
  rows,
  pendingNote,
  footnote,
}: {
  caption: string;
  columns: TableColumn[];
  rows: TableRow[];
  /** Spoken after "not yet computed" in every null cell. */
  pendingNote?: string;
  footnote?: ReactNode;
}) {
  const hasPending = rows.some((r) => r.cells.some((c) => c.value === null));

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[520px] border-collapse text-xs">
        <caption className="pb-3 text-left text-xs" style={{ color: INK_SOFT }}>
          {caption}
        </caption>
        <thead>
          <tr style={{ color: MUTED }}>
            {columns.map((c, i) => (
              <th
                key={c.header}
                scope="col"
                className={`py-2 font-medium ${
                  (c.align ?? (i === 0 ? "left" : "right")) === "right"
                    ? "text-right"
                    : "text-left"
                }`}
              >
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key} className="border-t" style={{ borderColor: RULE }}>
              {row.cells.map((cell, i) => {
                const align =
                  (columns[i]?.align ?? (i === 0 ? "left" : "right")) === "right"
                    ? "text-right"
                    : "text-left";

                // The first column names the row, so it is a header cell. That
                // is what lets a screen reader announce "Blue-sky, 12 to 24
                // hours, 3.1%" instead of reading a bare number with no anchor.
                const Tag = i === 0 ? "th" : "td";
                return (
                  <Tag
                    key={i}
                    {...(i === 0 ? { scope: "row" as const } : {})}
                    className={`py-2.5 ${align} ${
                      i === 0 ? "font-medium" : "tabular-nums"
                    }`}
                    style={{ color: i === 0 ? INK_SOFT : INK }}
                  >
                    {cell.value === null ? (
                      <>
                        <span aria-hidden style={{ color: MUTED }}>
                          &mdash;
                        </span>
                        <span className="sr-only">
                          Not yet computed.{pendingNote ? ` ${pendingNote}` : ""}
                        </span>
                      </>
                    ) : cell.swatch ? (
                      <span className="flex items-center gap-1.5">
                        <span
                          aria-hidden
                          className="inline-block h-2.5 w-2.5 shrink-0 rounded-sm"
                          style={{ background: cell.swatch }}
                        />
                        {cell.value}
                      </span>
                    ) : (
                      cell.value
                    )}
                  </Tag>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>

      {(footnote || hasPending) && (
        <p
          className="mt-3 border-t pt-3 text-[11px] leading-relaxed"
          style={{ borderColor: RULE, color: MUTED }}
        >
          {hasPending && (
            <>
              <span aria-hidden>&mdash;</span> marks a value that has not been
              computed.{pendingNote ? ` ${pendingNote}` : ""}{" "}
            </>
          )}
          {footnote}
        </p>
      )}
    </div>
  );
}

/**
 * Disclosure wrapper: a toggle that reveals the table beneath its chart.
 *
 * `aria-expanded` and `aria-controls` are what make this a button a screen
 * reader can act on rather than a div that happens to be clickable. The panel
 * is unmounted when closed so its contents cannot be reached by tab order or
 * by find-in-page while invisible.
 */
export default function TableView({
  label = "data table",
  children,
}: {
  label?: string;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();

  return (
    <div className="mt-3">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-controls={id}
        className="inline-flex items-center gap-1.5 rounded border px-2.5 py-1.5 text-xs font-medium transition-colors hover:bg-white"
        style={{ borderColor: RULE, color: INK_SOFT, background: SURFACE }}
      >
        <span
          aria-hidden
          className="inline-block transition-transform"
          style={{ transform: open ? "rotate(90deg)" : "none" }}
        >
          &rsaquo;
        </span>
        {open ? `Hide ${label}` : `Show ${label}`}
      </button>

      {open && (
        <div
          id={id}
          className="mt-3 rounded-lg border p-4"
          style={{ borderColor: RULE, background: SURFACE }}
        >
          {children}
        </div>
      )}
    </div>
  );
}
