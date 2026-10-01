import Link from "next/link";
import AbsenceMap from "@/components/AbsenceMap";
import NegativeControl from "@/components/NegativeControl";

/**
 * The page is set as a report: an eyebrow, a title, a standfirst, then numbered
 * sections separated by ruled headings. No cards, no panels floating on
 * shadows — the rules do the dividing, which is what the printed form of this
 * document would do.
 *
 * Colours come from globals.css through the theme tokens. Nothing here names a
 * Tailwind palette class: `text-slate-600` is a third source of truth that
 * ignores the theme and does not invert, which is how the page ended up bright
 * in both themes the first time.
 */
export default function Home() {
  return (
    <>
      <main className="measure">
        <header className="mb-12">
          <p className="eyebrow">Blackstart &middot; M0–M3</p>
          <h1 className="mt-3 text-5xl font-bold">The absence, made visible</h1>
          <p className="standfirst mt-5">
            America&rsquo;s only national outage archive is assembled by
            scraping utilities&rsquo; public outage maps. A utility that
            publishes nothing produces no outages &mdash; so a county with no
            rows either had power, or had nobody watching. These two maps show
            which counties are seen, and who owns their wires.
          </p>
        </header>

        <h2 className="section-rule">01 &nbsp;Coverage</h2>
        <AbsenceMap />

        <h2 className="section-rule">02 &nbsp;The control</h2>
        <NegativeControl />
      </main>

      <footer className="site-footer">
        <div style={{ maxWidth: "var(--measure)", margin: "0 auto" }}>
          <Link href="/methodology">Eleven times the plan was wrong &rarr;</Link>
          <p
            className="mt-2 text-xs"
            style={{ color: "var(--ink-muted)", maxWidth: "42rem" }}
          >
            The eleven pre-registration amendments: a rule that could not be
            measured, a physics paradox, a bias that evaporated, an interval
            that was too narrow, a control that found confounding, software that
            could not fit, a control that needed a new stratum, and the input that
            had been stalling the fits.
          </p>
        </div>
      </footer>
    </>
  );
}
