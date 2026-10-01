import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Methodology",
  description:
    "Eleven amendments to a pre-registered study: a rule that could not be " +
    "measured, a physics paradox that inverted its own hypothesis, a bias " +
    "that evaporated under more replications, a confidence interval that was " +
    "quietly too narrow, a negative control that found confounding instead of " +
    "falsification, statistical software that could not fit two thirds of " +
    "the robustness checks, a control that needed a stratum it did not have, " +
    "and the input that had been stalling the fits all along.",
};

import { INK, INK_SOFT, INK_MUTED as MUTED, RULE } from "@/lib/tokens";

// The one place the data ramp is borrowed for chrome. Amendment numbers and the
// aside rules are navigational, not measurements, but keeping them on the ramp
// means they invert with the theme instead of sitting bright on a dark ground.
const ACCENT = "var(--data-3)";
const ACCENT_WASH = "var(--data-wash)";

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
        Eleven times the plan was wrong
      </h1>

      <p className="mt-4 text-lg leading-relaxed" style={{ color: INK_SOFT }}>
        This study was pre-registered: the question, the models, and the
        thresholds for calling a result were written down before any restoration
        time was computed. The point of doing that is not to be right the first
        time. It is to make being wrong <em>visible</em>.
      </p>

      <p className="mt-4 leading-relaxed" style={{ color: INK_SOFT }}>
        Eleven amendments follow. Each was forced by something that turned out not
        to hold, and each is recorded with the reason rather than quietly
        reinterpreted. One is an amendment that was pre-authorised and then{" "}
        <strong>not made</strong>, because the evidence for it dissolved. Three
        were written <em>after</em> the results existed, which is the
        dangerous kind — so each argues its own case rather than asserting it.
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

      <Amendment
        n={5}
        title="The control found confounding, not falsification"
        stakes="Whether the negative control condemns the design"
      >
        <p>
          The registered expectation was that income would separate the
          storm-linked outages and <em>not</em> the blue-sky ones. Unlocked after
          the primary model, it separates both — and more steeply in the control:{" "}
          <strong>1.67×</strong> between the poorest and richest quartile on
          blue-sky days against <strong>1.20×</strong> during storms. Read
          literally, that is the failure condition.
        </p>
        <p>
          It is not, and the reason is that those cells are raw medians holding
          nothing fixed. Blue-sky outages are equipment failures, animals and
          vehicles on calm days, so a gradient there cannot be storm-response
          inequity. It is rurality, circuit length and crew coverage showing up
          in every outage those counties have. The control did exactly its job:
          it showed that the comparison anyone would run first finds an income
          effect that adjustment does not support.
        </p>
        <Aside label="What the amendment refuses to do">
          Reinterpreting an inconvenient control is the move a pre-registration
          exists to prevent. So Amendment 5 states that the registered
          falsification test was <strong>never actually run</strong> — the only
          version that bears weight is the primary model fitted to the blue-sky
          population — specifies it, and fixes its decision rule in advance,
          including the outcome that would condemn the design.
        </Aside>
      </Amendment>

      <Amendment
        n={6}
        title="Thirty-three robustness checks, and the software that could not fit twenty-three"
        stakes="Whether the null survives the analyst's judgement calls"
      >
        <p>
          The study admits a verdict only if it survives 27 ways of defining an
          outage, 3 storm-matching windows and both readings of the clock. The
          modelling library fits <strong>10 of those 33</strong>. Every failure
          reports &ldquo;high collinearity&rdquo;, and that message is wrong: the
          design matrix is full rank, with correlation no worse than samples that
          fit, and one variant fails on 43,795 rows while a near-identical one
          succeeds on 43,862.
        </p>
        <p>
          What those samples have is ties — <strong>43,795 rows across 653
          distinct durations</strong>, which is the 15-minute grid of Amendment 2
          arriving somewhere new. A second implementation fits all 33 in about
          fifty seconds each. The barrier was the software, not the data.
        </p>
        <p>
          <strong>None of the 33 produces the finding.</strong> The estimate
          ranges from 0.9128 to 0.9803 against a threshold of 0.90, and the
          pattern inside that range is orderly: restricting to large outages
          pushes it to its most extreme value, admitting every small one pushes
          it back toward no effect. Whatever faint signal exists is stronger in
          big outages — which is where crew allocation, rather than proximity,
          decides who is restored first.
        </p>
        <Aside label="Whether this is a bar being lowered">
          It has to be asked, because the substitute is not the registered
          estimator — it cannot apply the coverage weights, and its intervals are
          the kind Amendment 4 rejected for being too narrow. But too-narrow
          intervals make a false positive <em>easier</em>, and the grid includes
          the specifications where a disparity should be simplest to find. The
          substitute could have overturned the null more readily than the
          registered fit, and did not. The condition is recorded as satisfied in
          substance and not in letter, and left open rather than marked done.
        </Aside>
      </Amendment>

      <Amendment
        n={7}
        title="A control that needed a stratum it did not have"
        stakes="Whether the storm null survives its own falsification test"
      >
        <p>
          Amendment 5 specified the control as the primary model fitted to
          blue-sky outages, with the same stratification. It cannot be the
          same: the primary compares counties <em>within a storm</em>, and a
          blue-sky outage is defined by having no storm. So before any blue-sky
          model was fitted, the substitute was fixed and committed:{" "}
          <strong>state × calendar day</strong> — the counties of one state on
          one date.
        </p>
        <p>
          Fitted to <strong>277,169</strong> calm-day outages with the registered
          1,000-resample cluster bootstrap, the control returns a hazard ratio of{" "}
          <strong>0.95</strong> with an interval of{" "}
          <strong>[0.898, 1.011]</strong>. The interval includes 1.0, so under
          the rule fixed in advance <strong>the control passes</strong>, and the
          storm null stands.
        </p>
        <Aside label="Why this pass is narrow, and said so">
          The upper end clears 1.0 by about one percent. And the substitute
          stratum is coarser than a storm: refitting the storm outages on it
          moves their estimate from 0.96 to 0.89. A coarser comparison lets
          more of the difference between places leak in, so this is a weaker
          test than a storm-level one would be. It passed; it did not pass by
          much.
        </Aside>
      </Amendment>

      <Amendment
        n={11}
        title="The input the model could never see"
        stakes="Whether the robustness clause can be met in letter"
      >
        <p>
          Amendments 8 to 10 refitted the 33 robustness checks with the
          registered weighted model. One variant came back at{" "}
          <strong>0.8973</strong> — under the line — and then refused to
          reproduce: rebuilt, the same rows gave <strong>0.9647</strong>.
          Chasing that found a real but minor defect (a storm&rsquo;s type was
          picked at random on ties) and then the actual cause.
        </p>
        <p>
          A storm&rsquo;s type is the same for every county it hits. The model
          compares counties <em>within</em> a storm, so that input never varies
          where the model looks — in <strong>0 of 4,232</strong> storms. Its
          effect cannot be estimated, and the fitting routine could wander
          along that blind direction and stop somewhere wrong. That is what
          produced the 0.8973, and almost certainly why the original software
          reported &ldquo;collinearity&rdquo; and failed on 23 of 33.
        </p>
        <p>
          Dropped from the fit, the headline does not move (<strong>0.9600</strong>).
          All <strong>33 of 33</strong> checks converge, from{" "}
          <strong>0.912</strong> to <strong>0.984</strong>. None reaches 0.90,
          so the robustness clause is met in letter, not only in substance.
        </p>
      </Amendment>

      <section className="mt-16 rounded-lg border border-dashed p-6" style={{ borderColor: RULE }}>
        <h2 className="text-lg font-semibold" style={{ color: INK }}>
          What the blinding protected, and what it produced
        </h2>
        <p className="mt-3 leading-relaxed" style={{ color: INK_SOFT }}>
          Restoration time was never compared against income until the primary
          model ran — not once, not exploratively. The scripts enforced it rather
          than trusting discipline: the model refused to run on an incomplete
          weather panel, and the income-stratified table shipped with every cell
          empty behind a flag that was used exactly once, after the answer
          existed.
        </p>
        <p className="mt-3 leading-relaxed" style={{ color: INK_SOFT }}>
          The result is a <strong>null</strong>. Among counties hit by the same
          storm, with comparable measured severity and ownership, the poorest
          quartile shows no detectable difference from the richest: a hazard
          ratio of <strong>0.96</strong> with a bootstrap interval of{" "}
          <strong>[0.88, 1.04]</strong>. It is a real null rather than a shrug —
          the design had the power to detect a gap as small as{" "}
          <strong>2.7%</strong> and found none.
        </p>
        <p className="mt-4 text-sm" style={{ color: MUTED }}>
          The finding applies to <strong>investor-owned utilities during
          geographically widespread storms</strong> — the counties this archive
          can see, and the storms that produce a within-episode contrast. That
          restriction belongs in the headline, not the appendix. The adjusted
          negative control of Amendment 5 has now run and passed, narrowly
          (Amendment 7). The robustness clause of Amendment 6 has been met in letter
          (Amendment 11). Three pre-registered checks have <strong>not</strong>
          been run: a placebo window before each storm, land area substituted
          for income, and worst-case bounds for the unobserved counties.
        </p>
      </section>

      <p className="mt-10 text-xs" style={{ color: MUTED }}>
        Every figure on this page regenerates from the scripts in the repository.
        The full pre-registration, with all eleven amendments in their original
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
      style={{ borderColor: ACCENT, background: ACCENT_WASH }}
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
                background: ri === highlight ? ACCENT_WASH : undefined,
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
