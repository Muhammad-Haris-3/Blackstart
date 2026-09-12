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
amendment with its reason recorded** — there are four, and the original text
stays in version history.

**No result has been looked at.** Until the model run that is in progress as
this memo is written, restoration time had **never** been compared against
income — not once, not exploratively. The scripts enforce it: the model refuses
to run on an incomplete weather panel, and the income-stratified table ships
with every cell empty and requires an explicit unlock flag.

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

## Where it stands

The weather panel is complete — all three fields, 12,524,106 county-days each,
verified as a complete rectangle with no gaps and no missing counties. Storm
severity is attached to 99.5% of the 263,118 matched events.

**The primary model is running now.** Its result, and the negative control, are
the only things still missing from this memo. They will be added here with the
same prominence whichever way they come out.

---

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
