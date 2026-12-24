# SWMM Stormwater Model

[![tests](https://github.com/Piposaurio24/SWMM-Stormwater-Model/actions/workflows/tests.yml/badge.svg)](https://github.com/Piposaurio24/SWMM-Stormwater-Model/actions/workflows/tests.yml)

**Can the storm drains of Denver's West Highland carry the 2-, 5-, 10- and 100-year storms, and how much would green infrastructure help?** An EPA SWMM model with CUHP hydrographs, built and run from Python.

![The study area: 224 modelled pipes draining to one outfall on the South Platte River](docs/figures/study_area.png)

> **Status: in progress.** The study area is chosen and its pipe network cleaned. The SWMM model of the pipes runs and passes a steady-flow test. The ground is divided into sub-catchments and the inputs for the design storms are ready. No storm has been run yet, so there are no results. This is an academic study, not for design.

## The study area

About 636 acres of West Highland, Highland and Jefferson Park, draining to the South Platte River through one outfall. It was chosen from the 16 Denver outfalls that serve 0.5–1 square mile, for its pipe records, its size and a flooding spot the city already lists.

Of the 659 pipes in the network, 224 are modelled (8.1 miles): city pipes of 18 inches and larger, and the smaller ones between them and the outfall. 14 of them lacked an invert or a size, and others held values that can't be right. [data/proposed_fixes.csv](data/proposed_fixes.csv) lists every change with its rule, reason and confidence; [docs/data_gaps.md](docs/data_gaps.md) explains them.

The ground is divided into 81 sub-catchments of 5 to 15.5 acres, by following each square metre of the terrain to an inlet and each inlet through the pipes. They are 61% impervious, measured from the city's map of roofs and pavement.

![The 81 sub-catchments, shaded by percent impervious](docs/figures/subcatchments.png)

## Rebuild it

Python 3.13 or newer:

```bash
git clone https://github.com/Piposaurio24/SWMM-Stormwater-Model.git
cd SWMM-Stormwater-Model
python -m venv .venv              # Windows, if python is not found: py -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python src/download_city.py       # Denver's storm layers, about a minute
python src/shortlist.py           # rank the possible study areas
python src/study_area.py          # cut out West Highland
python src/download_terrain.py    # USGS 1 m terrain for the area
python src/network_checks.py      # what is missing or wrong, before and after the fixes
python src/clean_network.py       # apply the fixes, check the network, write it and a log
python src/build_model.py         # write the SWMM model and test it with a steady flow
python src/download_surface.py    # pavement, land use and inlets, about 2 minutes
python src/subcatchments.py       # divide the ground, measure it, link it to the pipes
python src/soils.py               # soil groups, from the USDA survey
python src/cuhp_inputs.py         # inputs for the design storms
# Then run the CUHP workbook in Excel, by hand: see cuhp/README.md
python src/hydrographs.py         # check and save its results
python src/study_map.py           # the first map above
pytest
```

Denver updates its layers, so a later download can differ from the one used here (December 23, 2026). A fix written for a value that has since changed stops with an error instead of being applied.

## What is where

| Path | Contents |
|---|---|
| `src/` | The pipeline |
| `data/raw/` | Downloads, not in Git; the scripts fetch them again |
| `data/processed/` | The study area's network as the city records it, the clean network, the log of fixes, the sub-catchments and which nodes receive their flow (`loads.csv`), and the ranking of outfalls |
| `data/proposed_fixes.csv` | Every change to the city's pipes and manholes, with its reason |
| `cuhp/` | The inputs for CUHP, the Excel workbook that turns rain into runoff, and [how to run it](cuhp/README.md) |
| `model/` | The SWMM input files, written by `src/build_model.py`; not edited by hand |
| `docs/` | The [project guide (PDF)](docs/SWMM_Stormwater_Model_project_guide.pdf), which explains the terms, the plan and progress; the [criteria](docs/criteria.md) the model is checked against; and the [data gaps](docs/data_gaps.md) |
| `tests/` | pytest; run on every push with ruff |

## Sources

Pipes, manholes, inlets, sub-basins, flooding locations, impervious surfaces and land use: City and County of Denver, Department of Transportation and Infrastructure. Terrain: USGS 3D Elevation Program. Soils: USDA NRCS Soil Survey. Runoff method: Mile High Flood District's CUHP 2.0.2. Criteria: Denver's [Storm Drainage Design and Technical Criteria](https://www.denvergov.org/files/assets/public/v/3/doti/documents/standards/pwes-005.1-storm_drainage_design_and_technical_criteria.pdf) (April 2024).

## License

MIT, for the code. See [LICENSE](LICENSE). The data belongs to its publishers.
