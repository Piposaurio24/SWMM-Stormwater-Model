# Criteria: what the West Highland model is checked against

**December 23, 2026.** Limits come from Denver's [Storm Drainage Design and Technical Criteria](https://www.denvergov.org/files/assets/public/v/3/doti/documents/standards/pwes-005.1-storm_drainage_design_and_technical_criteria.pdf) (April 2024); the page is given for each. Rows marked **project choice** are ours, not Denver's.

These are rules for *new* drains. An old pipe that misses one is not in violation; the result only shows where the network falls short of today's standard.

## Storms

| Storm | 1-hour depth (in) | Role | Source |
|---|---|---|---|
| Water quality event | 0.6 | Sizing green infrastructure | p. 5-1 |
| 2-year | 0.83 | Minor storm: residential, open space | Tables 3-1, 5-1 |
| 5-year | 1.09 | Minor storm: commercial, industrial, and any sump | Tables 3-1, 5-1 |
| 10-year | 1.33 | For comparison only; no limit applies to it (**project choice**) | Table 5-1 |
| 100-year | 2.31 | Major storm, all land uses | Tables 3-1, 5-1 |

A sump is a low point where water can leave only through the inlet.

## Pipe checks

| # | Check | Limit | Storm | How the model tests it | Page |
|---|---|---|---|---|---|
| 1 | Peak flow | ≤ 80% of full-pipe capacity | Minor | Peak flow ÷ full flow from Manning's equation | 9-1 |
| 2 | Water level (HGL) | Not above the pipe's crown | Minor | Highest HGL at each end against the crown there | 9-2 |
| 3 | Water level (HGL) | ≥ 1.0 ft below inlets and manhole lids, or below ground where there are no inlets | Major, only for pipes *designed* to carry it | Highest HGL at each manhole against the lowest of these | 9-1, 9-2 |
| 4 | Energy line (EGL) | At or below the ground | Design storm | HGL + V²/2g against the ground | 9-2 |
| 5 | Highest velocity | ≤ 18 ft/s | All | Peak velocity in each pipe | 9-2 |
| 6 | Lowest velocity | ≥ 3 ft/s when half full | None: depends on slope and size | Manning's equation | 9-2 |
| 7 | Size | Main trunk ≥ 18 in; lateral from an inlet ≥ 15 in | None | Equivalent diameter | 9-2 |
| 8 | Manhole spacing | ≤ 500 ft | None | Pipe length | 9-3 |
| 9 | Vertical drop | Over 8 ft needs a special design and review | None | Pipe in minus pipe out at each manhole | 9-3 |

- **Check 1 is usually stricter than check 2.** A round pipe carrying 80% of its full flow is only about 68% full, so it can fail check 1 with its water level still below the crown.
- **Check 3 needs care.** We don't know which old pipes were designed for the 100-year storm. It will be reported for every manhole as information, and not counted as a failure (**project choice**).
- **Check 9 matters here.** The drop of about 26 ft we infer at manhole 16775 is over three times the 8 ft threshold. A real one should have been specially designed, so there should be drawings of it.

## Street checks

| Check | Minor storm | Major storm | Page |
|---|---|---|---|
| Depth | No curb overtopping, on any street | ≤ 12 in at the gutter; on arterials also no higher than the crown | 7-1, 7-2 |
| Spread, local street | May reach the crown | — | 7-1 |
| Spread, collector | One lane kept clear | — | 7-1 |
| Spread, arterial | One 10 ft lane kept clear each way | — | 7-1 |
| Flow in the gutter | ≤ 10 cfs, or the street's capacity if less | Street capacity | 7-1, 7-4 |
| Buildings | — | Ground line or lowest opening ≥ 12 in above the water | 7-2 |

For a standard street (6 in curb, 2% cross slope), Table 7-5 limits the major storm to the crown on every street type, which gives 0.45–0.85 ft at the gutter.

**The pipe model can't test these.** It reports where water leaves the manholes, how much and for how long. That marks places to look at; it doesn't give a depth on the street.

## Rules for the runoff

| Rule | What it means here | Page |
|---|---|---|
| CUHP for 160–3,000 acres; the Rational Method only up to 90 | At about 636 acres the whole area needs CUHP. The Rational Method can only cross-check sub-catchments of 90 acres or less | 6-1, 6-2 |
| i = 28.5 P₁ / (10 + Tc)^0.786 | For that cross-check: P₁ in inches, Tc in minutes, i in in/hr | 5-2 |
| Time of concentration ≤ 10 min to the first design point | Applies to on-site analysis in urban areas | 6-3 |
| No credit for private or on-site detention, or for water held behind embankments | Supports leaving out the private storage tanks | 3-7, 3-8, 6-3 |
| Very large sub-catchments can hide peaks; very small ones can exaggerate them | Test the sub-catchment size in step 9, once there is runoff | 6-2 |

## Energy losses

Denver requires friction, expansion, contraction, bend and junction losses (p. 9-2). SWMM works out friction, but the others are zero unless we enter a coefficient for each pipe. Leaving them out would make water levels look better than they are.

**Bends are in the model.** Each pipe gets a loss at the manhole it runs into, by the angle the water turns through: 0.05 straight, 0.13 at 22.5°, 0.38 at 45°, 0.63 at 60° and 1.32 at 90° or more. These are the values for a manhole with no shaped floor, the cautious choice, from table 7-11 of the [Mile High Flood District's manual](https://www.pueblo.us/DocumentCenter/View/34043) (January 2016 edition; a newer one may exist).

**Side pipes, expansions and contractions are not.** The district's formula for a side pipe joining compares two velocities, which SWMM's single coefficient can't do. Water levels at busy junctions may therefore be a little low.

## Choices made

1. **Which minor storm applies to a pipe that serves mixed land uses?** Denver's table goes by land use and doesn't say. We show the 2-year and 5-year results for every pipe, and judge it by the 5-year when more than half of the area it drains is commercial or industrial, or when it serves a sump.
2. **Which storm is the "design storm" for the energy line?** The same minor storm as checks 1 and 2.

**Settled for step 7.** Infiltration, depression storage and the time step come from the district's runoff chapter. The values and reasons are in [cuhp/README.md](../cuhp/README.md).

## Not settled by Denver's manual

Denver refers to the Mile High Flood District's manual for these. They still have to be read there, before the step that uses them. (Pipe roughness is settled: the district's chapter on storm drains gives no value for each material, so the model keeps the SWMM manual's, listed in [data_gaps.md](data_gaps.md).)

| Needed | For |
|---|---|
| Water quality capture volume | Step 12, green infrastructure |
