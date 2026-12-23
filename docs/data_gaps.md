# Data gaps in West Highland, and how each would be filled

The city's record of the 224 modelled pipes, checked on December 23, 2026 with `python src/network_checks.py`. Nothing in the recorded data has been changed. The fixes are proposals in [data/proposed_fixes.csv](../data/proposed_fixes.csv), one row per value, to be applied in step 4.

| Problem | As recorded | With the fixes |
|---|---|---|
| Pipes missing an invert or a size | 14 | 0 |
| Pipes running uphill | 4 | 0 |
| Pipes above the ground | 1 | 0 |
| Manholes where the way out is higher than the way in | 14 | 14, still open |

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

## Still open for step 4

- **14 manholes** where water arrives lower than it leaves. Most differ by less than 1 ft; the largest are 14357 (3.0 ft), 1677266 (2.1 ft), 1684103 and 2007978 (1.8 ft each). SWMM will run with them, but water stands in those pipes, so each needs a look.
- **Three pipes lead out of the system.** One matters: 18 in, leaving manhole 13994 at the same level as the 21 in pipe that stays. It would be modelled as a second way out.
- **Private storage tanks** are left out, along with the small pipes that drain them. Their runoff would enter where they connect.
- **Pavement.** The city's impervious surface layer refused every search by location on December 23, 2026. It is needed in step 6. The sub-basins carry a percentage each, and NLCD is the fallback.

## Checked and fine

**Vertical datum.** The median difference between the city's manhole ground elevations and the USGS lidar is 0.2 ft. The seven surveyed (as-built) manholes also have a median within 0.3 ft. There is no sign of an old datum, which would show up as an offset of several feet.
