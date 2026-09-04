import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Methodology",
  description:
    "Four amendments to a pre-registered study: a rule that could not be " +
    "measured, a physics paradox that inverted its own hypothesis, a bias " +
    "that evaporated under more replications, and a confidence interval that " +
    "was quietly too narrow.",
};

const INK = "#111418";
const INK_SOFT = "#52514e";
const MUTED = "#6f6d68";
const RULE = "#e4e1db";
const ACCENT = "#2a78d6";

export default function Methodology() {
  return (
    <main className="mx-auto max-w-3xl px-6 py-14">
      <Link
        href="/"
        className="text-xs font-medium uppercase tracking-widest hover:underline"
        style={{ color: MUTED }}
      >
        ← Blackstart
      </Link>

      <h1
        className="mt-6 text-4xl font-bold tracking-tight"
        style={{ color: INK }}
      >
        Four times the plan was wrong
      </h1>

      <p className="mt-4 text-lg leading-relaxed" style={{ color: INK_SOFT }}>
        This study was pre-registered: the question, the models, and the
        thresholds for calling a result were written down before any restoration
        time was computed. The point of doing that is not to be right the first
        time. It is to make being wrong <em>visible</em>.
      </p>

      <p className="mt-4 leading-relaxed" style={{ color: INK_SOFT }}>
        Four amendments follow. Each was forced by something that turned out not
        to hold, and each is recorded with the reason rather than quietly
        reinterpreted. One of them is an amendment that was pre-authorised and
        then <strong>not made</strong>, because the evidence for it dissolved.
      </p>

      <Amendment
        n={1}
        title="A rule that could not be measured"
        stakes="The sample definition"
      >
        <p>
          The registration admitted outage events only where the county was
          “observed in EAGLE-I for the entire calendar month”. That sounds
          careful. It is unevaluable.
        </p>
        <p>
          EAGLE-I writes a row only when somebody is out. A county with power all
          month produces no rows — and is byte-for-byte identical to a county
          nobody was watching. “Observed for the entire month” is not a property
          the data can express.
        </p>
        <p>
          Reinterpreting a registered rule after seeing the data is the exact
          failure pre-registration exists to prevent, so it was amended on the
          record instead. Two rules replaced it, both measurable:{" "}
          <strong>bracketing</strong> (the county reported in the months either
          side) and <strong>corroboration</strong> (it reappears within 30 days
          after the event ends).
        </p>
        <Aside label="Why corroboration is the one that matters">
          A county that stops being scraped mid-outage produces an event that
          looks <em>restored</em> when it was merely <em>abandoned</em>.
          Collector-wide gaps were already flagged as censoring; nothing else in
          the pipeline would have caught the county-specific version.
        </Aside>
        <Stat items={[["Sample removed", "0.38%"]]} />
      </Amendment>

      <Amendment
        n={2}
        title="The outcome has a floor"
        stakes="How durations enter the model"
      >
        <p>
          Restoration times are read off a 15-minute grid.{" "}
          <strong>8.16%</strong> of eligible events restore within a single tick
          of their peak, and 22.17% within one tick or less.
        </p>
        <p>
          Those are not zero-duration events. They are events shorter than the
          instrument can measure, and they enter the model interval-censored in
          (0, 15] minutes rather than as zeros.
        </p>
        <p>
          The amendment also made a prediction in advance — that joining events
          to storms would thin that floor — so it could be reported as met or
          not. It was met: the floor fell to 7.86% and median restoration rose
          from 1.0 h to 1.5 h.
        </p>
      </Amendment>

      <Amendment
        n={3}
        title="A physics paradox, and a hypothesis that inverted"
        stakes="How storm severity is controlled for"
      >
        <p>
          The plan took storm severity from ERA5 reanalysis rather than from
          Storm Events’ own reported magnitudes, on the grounds that a report is
          not a measurement. Sound reasoning — and not a licence to use ERA5
          unchecked.
        </p>
        <p>
          A probe over Iowa on 10 August 2020, the day of the Midwest derecho,
          returned a peak gust of <strong>53 km/h</strong> against measured gusts
          above 200. So ERA5 was validated against Storm Events’ measured
          anemometer readings, kept strictly separate from the 176,658 reports
          that are somebody’s eyeball estimate.
        </p>

        <Table
          caption="ERA5 against measured gusts, binned by what was reported"
          head={["Reported", "n", "ERA5 mean", "Ratio"]}
          rows={[
            ["under 40 kt", "130", "20.0 m/s", "1.03"],
            ["50–60 kt", "1,467", "18.2", "0.65"],
            ["70 kt and above", "175", "17.5", "0.41"],
          ]}
        />

        <p>
          Reported intensity rises <strong>122%</strong> across those bands.
          ERA5 <strong>falls 13%</strong>. The relationship is not weak, it is
          inverted.
        </p>
        <p>
          Two explanations were ruled out before blaming the data. Switching from
          an area-weighted county mean to the county’s maximum grid cell — a
          fairer comparison to a point report — moved the correlation only from
          −0.054 to +0.035, so the aggregation was not the problem. And the
          stated hypothesis, that ERA5 would handle broad synoptic High Wind well
          and narrow convective Thunderstorm Wind badly, was{" "}
          <strong>wrong</strong>: High Wind was the worse of the two.
        </p>
        <Aside label="The physical reading">
          A reported magnitude is a <em>point</em> extreme, and the more extreme
          it is the smaller the structure producing it. A 28 km grid cell
          averages away most of exactly the events that report highest.
        </Aside>

        <p>
          But the registration never asked severity to <em>rank</em> storms. It
          asked it to control for whether the weather was bad. Measured against
          every county-day, storm and calm alike, ERA5 does that very well — and
          best where it matters most.
        </p>

        <Table
          caption="Separating damaging-wind days from ordinary ones"
          head={["Period", "County-days", "AUC", "Cohen’s d"]}
          rows={[
            ["January 2020", "96,627", "0.949", "2.43"],
            ["February 2020", "90,393", "0.926", "2.14"],
            ["June 2020", "93,510", "0.686", "0.74"],
          ]}
        />

        <p>
          A 28 km cell resolves a 500 km winter system and cannot resolve a 5 km
          thunderstorm outflow. The seasons where ERA5 is strongest are the ice
          and wind events that produce multi-day restorations — the outcomes this
          project is about.
        </p>
        <p>
          Severity therefore enters as an <strong>ordinal percentile of the
          county’s own distribution</strong>, interacted with storm class. Fifteen
          metres per second is routine in Wyoming and remarkable in Alabama; the
          percentile form keeps almost all the discrimination while removing that
          confound. No claim is made that convective severity is fully controlled.
        </p>
        <Aside label="What checking early bought">
          Running this validation on three months rather than after the full
          fetch saved roughly nineteen hours of queue time to reach the same
          conclusion.
        </Aside>
      </Amendment>

      <Amendment
        n={4}
        title="A bias that evaporated, and an interval that did not"
        stakes="How the result gets a confidence interval"
      >
        <p>
          At 40 replications on synthetic data with a planted hazard ratio of
          0.85, the estimator appeared to exaggerate the effect by{" "}
          <strong>3.00%</strong>. Since the study declares a positive result at
          HR ≤ 0.90, that would justify tightening the rule — and an amendment to
          do so was pre-authorised.
        </p>
        <p>
          At 200 replications the bias is <strong>−1.00%, 1.42 standard errors
          from zero</strong>. It was Monte Carlo noise. Tightening the threshold
          would have made the study needlessly conservative against something
          that is not there, so <strong>the authorised amendment was not
          made</strong>.
        </p>
        <Aside label="Two things the 200 replications did settle">
          The 15-minute grid does not bias the estimate — exact times −1.77%,
          gridded −1.00%, with the gridded estimator closer to truth. And
          stratification is load-bearing: dropping it returns a hazard ratio{" "}
          <strong>45% wrong</strong>, while carrying the <em>smallest</em>{" "}
          standard error of any estimator tried. The wrong model is the
          confident one.
        </Aside>

        <p>
          What the larger run did establish was a different problem. The
          confidence intervals covered the true value{" "}
          <strong>91.5% of the time</strong> against a nominal 95% — a real
          false-positive rate near 9%, because utility-level frailty is in the
          data and not in the model.
        </p>
        <p>
          So the interval now comes from a <strong>cluster bootstrap over
          utilities</strong>, resampling at the level the unmodelled dependence
          lives at. And it is a gate, not an improvement: it had to reach ≥94%
          coverage on synthetic data before touching anything real.
        </p>

        <Table
          caption="Interval coverage, 100 replications × 1,000 resamples"
          head={["Method", "Coverage", "95% CI", "Mean width"]}
          rows={[
            ["Model-based", "0.890", "[0.829, 0.951]", "0.291"],
            ["Cluster bootstrap", "0.970", "[0.937, 1.003]", "0.447"],
          ]}
          highlight={1}
        />

        <p>
          It passed at <strong>97.0%</strong>. Worth naming rather than
          celebrating: that is slightly <em>above</em> nominal, so the interval
          is mildly conservative — wider than strictly necessary, costing a
          little power to buy fewer false positives. On a claim like this one,
          that is the right direction to err.
        </p>
      </Amendment>

      <section className="mt-16 rounded-lg border border-dashed p-6" style={{ borderColor: "#c9c5bc" }}>
        <h2 className="text-lg font-semibold" style={{ color: INK }}>
          What has deliberately not been done
        </h2>
        <p className="mt-3 leading-relaxed" style={{ color: INK_SOFT }}>
          No restoration time has been regressed on income. The estimators have
          only ever seen synthetic data with a planted effect. The negative
          control — whether income predicts blue-sky outage duration, where it
          should not — is <strong>not computed</strong>, and its cells are shipped
          as nulls rather than hidden.
        </p>
        <p className="mt-3 leading-relaxed" style={{ color: INK_SOFT }}>
          Computing it now would mean knowing part of the answer while deciding
          how to present the rest. Unlocking it is a single deliberate command,
          and the output records that it was used.
        </p>
        <p className="mt-4 text-sm" style={{ color: MUTED }}>
          Any eventual finding applies to <strong>investor-owned utilities during
          geographically widespread storms</strong> — the counties this archive
          can see, and the storms that produce a within-episode contrast. That
          restriction belongs in the headline, not the appendix.
        </p>
      </section>

      <p className="mt-10 text-xs" style={{ color: MUTED }}>
        Every figure on this page regenerates from the scripts in the repository.
        The full pre-registration, with all four amendments in their original
        wording, is committed in{" "}
        <code style={{ color: INK_SOFT }}>PREREGISTRATION.md</code>.
      </p>
    </main>
  );
}

function Amendment({
  n,
  title,
  stakes,
  children,
}: {
  n: number;
  title: string;
  stakes: string;
  children: React.ReactNode;
}) {
  return (
    <section className="mt-14 border-t pt-8" style={{ borderColor: RULE }}>
      <div className="flex items-baseline gap-3">
        <span
          className="text-xs font-semibold uppercase tracking-widest"
          style={{ color: ACCENT }}
        >
          Amendment {n}
        </span>
        <span className="text-xs" style={{ color: MUTED }}>
          {stakes}
        </span>
      </div>
      <h2 className="mt-2 text-2xl font-semibold tracking-tight" style={{ color: INK }}>
        {title}
      </h2>
      <div
        className="mt-4 space-y-4 leading-relaxed [&>p]:leading-relaxed"
        style={{ color: INK_SOFT }}
      >
        {children}
      </div>
    </section>
  );
}

function Aside({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <aside
      className="rounded-md border-l-2 py-2 pl-4"
      style={{ borderColor: ACCENT, background: "#f6f9fd" }}
    >
      <div
        className="text-[11px] font-semibold uppercase tracking-wide"
        style={{ color: ACCENT }}
      >
        {label}
      </div>
      <div className="mt-1 text-sm" style={{ color: INK_SOFT }}>
        {children}
      </div>
    </aside>
  );
}

function Table({
  caption,
  head,
  rows,
  highlight,
}: {
  caption: string;
  head: string[];
  rows: string[][];
  highlight?: number;
}) {
  return (
    <figure className="my-2">
      <table className="w-full border-collapse text-sm">
        <caption
          className="pb-2 text-left text-xs"
          style={{ color: MUTED }}
        >
          {caption}
        </caption>
        <thead>
          <tr style={{ color: MUTED }}>
            {head.map((h, i) => (
              <th
                key={h}
                className={`border-b py-1.5 text-xs font-medium ${i === 0 ? "text-left" : "text-right"}`}
                style={{ borderColor: RULE }}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, ri) => (
            <tr
              key={r[0]}
              className="border-b"
              style={{
                borderColor: RULE,
                background: ri === highlight ? "#f6f9fd" : undefined,
              }}
            >
              {r.map((cell, ci) => (
                <td
                  key={ci}
                  className={`py-1.5 ${ci === 0 ? "text-left" : "text-right tabular-nums"}`}
                  style={{
                    color: ri === highlight && ci > 0 ? INK : INK_SOFT,
                    fontWeight: ri === highlight && ci > 0 ? 600 : 400,
                  }}
                >
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

function Stat({ items }: { items: [string, string][] }) {
  return (
    <div className="flex flex-wrap gap-6">
      {items.map(([label, value]) => (
        <div key={label}>
          <div className="text-2xl font-semibold tabular-nums" style={{ color: INK }}>
            {value}
          </div>
          <div className="text-xs" style={{ color: MUTED }}>
            {label}
          </div>
        </div>
      ))}
    </div>
  );
}
