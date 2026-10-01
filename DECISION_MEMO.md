# Decision memo — Blackstart

**For a reader who has not seen the code.** No statistics background assumed.
Every number here comes from a script named beside it and regenerates from the
repository.

---

## The question

**After the same storm, do poorer counties wait longer to get their power
back?**

Not "do poor areas have more outages." The comparison is deliberately narrower
and harder: when one storm hits a rich county and a poor county on the same
day, does the poor one stay dark longer?

---

## The finding that came first, and it was not the expected one

The project began with a hypothesis: *the poorest counties are missing from
America's outage data.* It is a good story. It is also false, and it was
checked before it was told.

America's national outage record, ORNL's EAGLE-I archive, is not measured. It
is **scraped from utilities' own public outage maps**. A utility that publishes
no map produces no outages — so a county with no rows either had power, or had
nobody watching. Those two look identical in the file and mean opposite things.

That absence is real and large:

| | |
|---|---|
| Counties that never appear at all | **49** |
| Counties present for under 75% of the panel | **465** |
| People living in them | **20.1 million** |

But the absence is **not** sorted by income. Median household income across
every coverage band sits between $60,324 and $62,950 — essentially flat. What
sorts it is **who owns the wires**. Counties that never appear have a median
non-investor-owned utility share of exactly **1.00**: served entirely by rural
cooperatives and municipal utilities, which are smaller, more rural, and under
no obligation to publish a live outage map.

Adjusting for size, rurality and ownership together, richer counties are very
slightly *less* likely to be observed, not more.

*Source: `analysis/coverage.py`, `analysis/coverage_results.json`.*

**Why this matters more than the headline it replaced.** Any analysis that reads
EAGLE-I's silence as "no outage here" is measuring utility disclosure policy and
calling it grid reliability. The gap is concentrated in exactly the places least
able to complain about it.

---

## What had to be built before the question could be asked

| Step | Result |
|---|---|
| Raw observations | 249,316,543 |
| Reconstructed outage events | 1,267,451 |
| Eligible after registered exclusions | 1,241,126 |
| Matched to a named NOAA storm episode | **263,118** (21.2%) |
| Weather severity for every county-day | 37.6 million measurements |

The last row is why this took four days of downloading. "After the *same*
storm" is the whole comparison, so every county-day needs its own wind,
temperature and rainfall — from ERA5, a global reanalysis — covering
2015 through 2025. Temperature and rainfall together are what separate an **ice
storm** from a **wind storm**, which matters because ice causes the long winter
outages this project is really about.

*Sources: `ingest/build_store.py`, `analysis/events.py`,
`analysis/eligibility.py`, `analysis/storm_join.py`,
`analysis/attach_severity.py`.*

---

## How this study is protected against fooling itself

These are the parts a sceptical reader should check first.

**The method was written down before any result existed.**
`PREREGISTRATION.md` fixes the question, the sample, the model and the decision
rule. It was written while the event table was still a parameter sweep with no
income data attached. Anything that changed afterwards is a **numbered
amendment with its reason recorded** — there are eleven, and the original text
stays in version history. Several were written after the results existed,
which is the dangerous kind, so each argues its own case rather than asserting
it: Amendment 5 states plainly that the test it discusses was never actually
run, and Amendment 6 explains why the substitute it authorises is *harder* on
the result, not easier. Amendment 7 fixed how that missing test would run, and
was committed before it ran.

**Nothing was looked at until the method was fixed.** Restoration time was
never compared against income — not once, not exploratively — until the primary
model ran, months of work after the rules were written down. The scripts
enforced it rather than trusting discipline: the model refuses to run on an
incomplete weather panel, and the income-stratified table shipped with every
cell empty and required an explicit unlock flag, used once, after the primary
model had produced its answer.

The reason is simple. If you look at the answer first and pick the method
afterwards, you will always find something, and no reader can tell the
difference. The only defence is to fix the method while you are still ignorant.

**There is a deliberate trap set for ourselves.** Alongside storm outages sit
**blue-sky outages** — ordinary failures on calm days. Income should show up in
the storm comparison and **not** in the blue-sky one. If it appears in both, the
method is broken rather than the world, and that is the conclusion that gets
published.

**Power is computed before fitting, not after.** On the sample the model
actually uses, after discarding storms that contain no income variation to
compare. Computing it on the full assembled data would overstate it by more
than double and would let an underpowered non-result be announced as a real
"no difference."

---

## What will be concluded — decided in advance

This table was fixed before any estimate existed. It is reproduced from
`PREREGISTRATION.md` §6 unchanged.

| If the result is | The conclusion is |
|---|---|
| Poorest quartile restored **≥10% slower**, interval excluding "no effect", and it survives all 27 event definitions, all 3 storm-matching windows and both clock readings | **Positive.** Poorer counties wait longer after the same storm. |
| Interval includes "no effect" **and** the study had ≥80% power to detect a 10% gap | **Null.** No detectable difference — published as prominently as a positive. |
| Interval includes "no effect" but power was below 80% | **Underpowered.** Reported as "we could not tell", *never* as "no difference". |
| Worst-case bounds allowing for the missing counties still span "no effect" | **Unanswerable.** The data cannot settle it, and saying so is the finding. |

Three of those four outcomes are not the exciting one. All four get published.

---

## The answer

**No detectable difference.** Among counties hit by the same storm, with
comparable measured severity and comparable utility ownership, the poorest
quarter of counties did not take measurably longer to get their power back than
the richest quarter.

The estimate is a 4% difference, which sounds like something until you see the
range of uncertainty around it — that range comfortably includes "no difference
at all", so 4% is not distinguishable from zero.

**This is a real null, not a shrug.** The distinction matters and the
pre-registration insists on it. A study that finds nothing because it was too
small to find anything has learned nothing. This one could have detected a gap
as small as **2.7%** and did not find one. It looked hard enough.

### It was checked 33 different ways

There is no single right way to decide where one outage ends and the next
begins, or how close in time a storm has to be to count as the cause. Those are
judgement calls, and a result that depends on making them a particular way is
not a result.

So every reasonable combination was tried — 27 ways of defining an outage, 3
ways of matching storms to it, both readings of the clock. **All 33 were
computed. None of them produced the finding.** The estimate moved between 0.91
and 0.98; the threshold for declaring a real effect was 0.90, and nothing
reached it.

These 33 checks were first run with substitute software, because the
original could not compute 23 of them. They have since been **re-run with the
exact method the headline uses**, after finding why it failed: one input, the
storm's type, is the same for every county in a storm, so a within-storm
comparison cannot estimate it and the fitting could stall. With that fixed,
all 33 complete, ranging from 0.91 to 0.98, and none reaches 0.90. Full detail
is in Amendments 8 to 11.

### The pattern inside the nulls

The 33 results are not identical, and they vary in a way that makes sense.
Restricting the analysis to **large outages only** pushes the estimate to its
most extreme value, 0.91. Admitting every small outage pushes it to 0.98.

In plain terms: whatever faint income signal exists is **stronger in big
outages and disappears in small ones**. There is a plausible reason. A blown
fuse is fixed by whoever is closest. A storm that knocks out forty counties is
fixed according to a decision about where to send crews first — and a decision
is where unfairness could live, if it lives anywhere.

That is a hypothesis this data is consistent with. It is not a finding, and it
is not what was tested.

### The control did not come back clean

The blue-sky outages — the deliberate trap described above — were supposed to
show no income pattern. They showed a **stronger** one than the storm outages.

That sounds damning and is not. Those figures are raw averages that hold
nothing else constant. Blue-sky outages are equipment failures on calm days, so
a gap there cannot be about storm response; it is about poorer counties being
more rural, with longer power lines and fewer crews nearby — which affects
every outage they have, in any weather.

So the control did its job precisely: it showed that **the obvious comparison
anyone would run first produces an income effect that disappears once you
control for the things that actually differ**.

That was the raw version. The proper version — the same model, run on the
calm-day outages — has now been run (Amendment 7), with its pass/fail rule
written down first.

**It passed, narrowly.** On calm days the poorest counties come out about 5%
slower, with a range of 0.898 to 1.011. That range includes "no difference",
so by the rule fixed in advance the control passes and the storm result
stands. Two honest caveats:

- It cleared the line by about one percent.
- Calm days have no storm to compare within, so counties were compared within
  the same state on the same day instead. That is a looser comparison — run
  the same looser way, the storm result itself moves from 4% to about 11% — so
  this is a weaker test than a storm-by-storm one would be.

## The limits, stated plainly

**Most storms cannot contribute to the comparison.** Of 263,118 matched events,
only those in storms that hit counties in *different* income brackets can say
anything — one storm hitting four equally poor counties carries no information
about income. That leaves **20,170 storm episodes and 196,916 events**, about
76% of the matched total. This was measured and disclosed before fitting.

**Comparing within storms throws away most of the income differences.** Holding
the storm fixed is what makes the comparison fair, but it also removes the
variation between regions. About **39%** of the income spread survives; the rest
is between storms, not within them.

**Some outages are shorter than the data can see.** Restoration time is recorded
in 15-minute ticks, so 8.16% of events register as effectively zero. They are
not instant — they are below the resolution of the instrument. Disclosed as
Amendment 2.

**The ice measure is a proxy, and is named as one.** ERA5 does not record
precipitation *type*, so "freezing precipitation" means rain falling on a day
whose minimum temperature was at or below freezing. It is not measured ice
accretion. Disclosed as Amendment 3.

**Utilities are allowed to exclude their worst days.** Under industry reporting
rules, "major event days" are filed separately — in 2014 that hid about **51%**
of all customer-interruption minutes. This does not affect EAGLE-I directly, but
it is why the official reliability statistics and this analysis disagree, and
the difference is not an error in either.

**22 counties have unresolvable utility ownership.** They are rendered as blank,
never as zero. Drawing them as zero would say "no cooperatives here" — the exact
failure this project exists to expose.

---

## What would change the answer

- **More utilities publishing outage maps.** The 465 under-covered counties are
  a disclosure gap, not a measurement gap. It is fixable by policy, not by
  statistics.
- **Measured ice accretion** instead of the freezing-rain proxy.
- **Restoration data at finer than 15-minute resolution**, which would recover
  the 8% currently at the floor.
- **Outage records that distinguish "nobody out" from "nobody watching".** A
  single extra field would remove the ambiguity this whole project is built
  around.

---

## The one-sentence version

Before asking whether poor counties wait longer, this project established that
America's outage record is blind in 465 counties — and that the blindness tracks
**utility ownership, not income** — which means the honest answer to the
headline question depends entirely on whether the data can see the places it
would need to see.
