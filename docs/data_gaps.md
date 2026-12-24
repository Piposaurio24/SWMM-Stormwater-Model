# Data gaps in West Highland, and how each was filled

The city's record of the 224 modelled pipes, checked on December 23, 2026 with `python src/network_checks.py`. The city's file is kept as recorded. The 41 fixes are in [data/proposed_fixes.csv](../data/proposed_fixes.csv), one row per value: 28 approved before step 4 and 13 found during it (the `status` column says which). `python src/clean_network.py` applies them and writes the clean network and [a log of every value that isn't the city's own](../data/processed/fix_log.csv).

| Problem | As recorded | With the fixes |
|---|---|---|
| Pipes missing an invert or a size | 14 | 0 |
| Pipes running uphill | 4 | 0 |
| Pipes above the ground | 1 | 0 |
| Manholes where the way out is higher than the way in | 14 | 7, kept as recorded |

## The rules, most trusted first

1. **Manhole record.** Use an invert the manhole layer lists for that pipe.
2. **Recorded slope.** Most pipes have a slope on record. Where it can be tested, on 211 modelled pipes, it reproduces the lower end within 0.5 ft 95% of the time.
3. **Wrong end, or slope sign.** Some values belong to the pipe's other end, or were worked out with the fall added instead of subtracted. The neighbouring pipes show which.
4. **Straight line** between the nearest known inverts.
5. **Match the next pipe, or the pipe above**, for an invert at a shared manhole or a missing size.
6. **Minimum slope** (3 ft/s flowing full) where nothing is recorded. Used once.

## The one that matters most: the drop above the outlet

The big trunk line (72 × 48 in) reaches manhole 16775 at 5,221.3 ft. About 490 ft further on it leaves manhole 17252 at 5,190.6 ft. Between them, the city has no inverts for one pipe and gives the next as perfectly flat.

- The city's ground elevation there (5,220.1 ft) would put the pipe above the ground. The 2020 lidar gives 5,236.4 ft.
- Just past the manhole the ground falls 23 ft, so an evenly sloping pipe would come out of the hillside.
- A 36 in pipe also enters that manhole. Its recorded slope brings it in at about 5,194.8 ft.

So the proposal is a **drop shaft of about 26 ft** at manhole 16775, then an even grade to 17252. This is an inference with low confidence. A drop that tall separates the pipes above from water levels below, so an error here should mostly affect the last 1,000 ft. **Denver Wastewater's as-built drawings would settle it.**

## The 14 manholes where the way out was higher than the way in

**Seven were errors, now fixed.** Most sit where the city split an old pipe in two at a new manhole. The old pipe's elevations stayed on one half or both, while the manhole's own record lists the right ones. The worst, 14357 (3.0 ft), was two arriving ends recorded below every pipe downstream.

**Seven are kept as recorded**, because the pipes and the manhole record agree. Water will stand in the lower pipe:

| Manhole | Way out above the lowest way in |
|---|---|
| 13994 | 1.06 ft |
| 14526 | 0.93 ft |
| 14669 | 0.80 ft |
| 13910 | 0.72 ft |
| 16596 | 0.47 ft |
| 12906 | 0.44 ft |
| 1677256 | 0.17 ft |

## Other choices in the clean network

- **One way out, not two.** An 18 in pipe leaving manhole 13994 looked like a second outlet. It is an 11.5 ft stub: the pipe it feeds has the status code we read as abandoned. It is left out.
- **Ground:** 24 inlets, fittings and the outfall had no ground elevation; they take the 2020 lidar's.
- **Roughness (Manning's n):** 0.013 for concrete, clay and plastic, 0.015 for the 40 brick pipes. Each is the middle of the range in table A.7 of the [SWMM 5.2 user's manual](https://www.epa.gov/system/files/documents/2022-04/swmm-users-manual-version-5.2.pdf). Two pipes of unknown material get 0.013, and one of unknown shape is taken as round.
- **Private storage tanks** are left out, along with the small pipes that drain them. Their runoff enters where they connect.

## Still uncertain

- **The last pipe before the river.** The records give it (24202STGM, 0.5% slope) about a third of the capacity of the pipe above it (24247STGM, 2.7%). But manhole 17695, between them, lists 5,187.31 ft where both pipes say 5,181.51. The pipe values are kept because their recorded slopes agree. If the manhole is right, the last pipe is much steeper and carries far more. **The drawings should be requested as far as the outfall**, not only to manhole 17252.
- **Pipes that shrink.** 22 pipes are smaller than the one above them, and 12 of those also carry less when full. They may be real bottlenecks or wrong sizes, so check them before trusting any flooding just upstream. The sharpest: 21174STGM (21 to 15 in), 23587STGM (36 to 24 in) and 21214STGM (30 to 20 in).
- **Manhole 748306:** the city's ground is 4.7 ft below the lidar. Kept as recorded.
- **Manhole 12037.** 87 acres reach it through small pipes that aren't modelled, and the pipe leaving it is 15 in. The model puts all that water in at one manhole, so flooding there may really be spread over the streets above. Modelling the small pipes would settle it, but their records are poor.

## The ground and the pavement (step 6)

- **Pavement layer.** The city's server won't return this layer by location, so the script reads all million records by number and keeps those nearby. It also sends the holes in large street polygons as solid pieces, which paves whole blocks: a first run gave 81% impervious. The script restores the holes and checks each shape's area against the direction its outlines are drawn in. The layer's own area field is no use as a check, because on 8 shapes it leaves the holes in.
- **Percent impervious.** We measure 61%. The city's planning figures average 53%, and ours is higher in 14 of its 15 sub-basins. Ours is kept because it is measured, but it gives more runoff, so it belongs in the sensitivity tests.
- **Side pipes that join partway along a pipe.** Many inlets connect where the map has no manhole. Their water enters at the upper end of the pipe they join.
- **Inlets that lead nowhere.** 43 inlets in the area drain back to the ground or to a dead end on the map. Their water is taken to run on to the next inlet.
- **Edges.** 32 acres of the city's sub-basins drain elsewhere by our reckoning, and 18 acres outside them drain in.
- **Every inlet is assumed to take all the water that reaches it.** In a large storm some would run past, along the street.

## Checked and fine

**Vertical datum.** The median difference between the city's manhole ground elevations and the USGS lidar is 0.2 ft. The seven surveyed (as-built) manholes also have a median within 0.3 ft. There is no sign of an old datum, which would show up as an offset of several feet.
