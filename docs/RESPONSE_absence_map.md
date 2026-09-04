**It's rendering on `localhost:3002`.** Committed as `ac7f049`.

```bash
cd C:\projects\Blackstart\web && npm run dev
```

## All four requirements verified in the browser, not assumed

| Requirement | Evidence |
|---|---|
| **Data loading** | 3,144 counties + 1 outline path rendered |
| **null ≠ 0** | **exactly 22 hatched**, matching `counties_missing_ownership` |
| **Connecticut** | 9 regions in geometry, 9 in data, **1:1, zero orphans either direction** |
| **Tooltip** | *"Cheyenne County, NE — Coverage 0.0% — Months seen 0 of 134"* |

The null tooltip reads: *"Naugatuck Valley Planning Region, CT — Non-IOU share: **not resolvable** … Ownership could not be matched to this county. That is different from zero cooperatives."*

## Three departures from your spec, all deliberate

**Dropped `react-simple-maps`.** It peers on React 16–18 and won't install against React 19. I could have forced it with `--legacy-peer-deps`, but that installs an unmaintained wrapper whose context and `Children` patterns may break subtly on 19 — a bad bet for a portfolio piece. `d3-geo` + `topojson-client` directly is ~40 lines more and removes the dependency.

**`noniou` isn't the absence variable.** You asked to map `noniou`; the absence story is `share`. I built both as a toggle — and the payoff is that the two maps look alike, which *is* the finding.

**Encoding absence, not coverage.** My first render was a solid dark block: median coverage is 97%, so a light→dark ramp on coverage paints the whole country at the dark end. Encoding `1 − share` puts "seen throughout" at the pale end where it recedes and lets the gaps come forward.

## Two things the browser caught that I'd have shipped wrong

**Equal-width bands were a map of nothing.** My first breaks put **2,097 of 3,122** counties in the top two bands. Both metrics now use quantile-informed breaks — absence is p50=3%, p75=19%, p90=32%; non-IOU quartiles are 0.33/0.50/0.67/0.80.

**The palest step sank into the page.** At ramp step 100 the country lost its silhouette. Stepped to 150 and added a national outline from a `topojson.mesh` so the shape holds regardless of fill.

One channel, one meaning throughout: **the ramp carries measured values including a measured zero; texture means only "we could not resolve this."**

`web/public/data/` is gitignored — `analysis/export_site_data.py` regenerates it, so the repo stays lean.
