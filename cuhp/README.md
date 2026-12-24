# Running CUHP

CUHP is the Mile High Flood District's Excel workbook that turns a design storm into a hydrograph for each sub-catchment. It has to be run by hand, in desktop Excel on Windows. This folder holds everything that goes in.

| File | What it is |
|---|---|
| `subcatchments.csv` | One row per sub-catchment, in the workbook's units (miles). Written by `python src/cuhp_inputs.py` |
| `rainfall.csv` | The design rainfall and its source. Written by the same script |
| `fill_workbook.ps1` | Downloads the blank workbook (version 2.0.2) and copies both tables into it, with macros switched off |

The filled workbook and its results stay out of Git: Excel writes its user's name into them, and the scripts can rebuild what matters.

## Steps

1. **Fill the workbook**, from the project folder:
   ```
   powershell -ExecutionPolicy Bypass -File cuhp\fill_workbook.ps1
   ```
2. **Open `cuhp\west_highland_cuhp.xlsm`** and click *Enable Content* (*Habilitar contenido*).
3. **Create the raingage.** The manual says this must be done with the workbook's own button.
   - On the *Raingages* sheet, choose "Raingage is a design storm by temporal distribution of one-hour rain depth **with area correction factors**" and click *Add*.
   - Name it exactly `Denver`.
   - On the new sheet, enter 1Hr Depth `0.83`, 6Hr Depth `1.26`, Correction Area `0`, Return Period `2`. The rain should appear below, starting at 0.0166. The next step replaces these values for each storm.
4. **Check the inputs.** On the *Subcatchments* sheet, click *Check Subcatchment Inputs*. Yellow cells are expected (see below). There should be no red ones.
5. **Run the four storms.** On the *Multiple Runs* sheet, click *Run Multiple CUHP Scenarios*. The rainfall and the four storms are already filled in; leave the other buttons alone. Wait for "CUHP has Run Successfully for 4 Scenarios" and don't use Excel meanwhile.
6. **Collect the results:**
   ```
   python src/hydrographs.py
   ```
   It checks the four result files and writes `data/processed/hydrographs.csv`.

## Choices behind the inputs

| Input | Value | Why |
|---|---|---|
| Time step | 1 minute | The district asks for it below 90 acres |
| Rainfall | Denver's table 5-1 | Denver requires it. The 25- and 500-year rows come from NOAA only because the workbook wants them filled in; they aren't run |
| Area correction | None | It starts above 2 square miles; this area is 1 |
| Infiltration | 3.0 falling to 0.5 in/hr | Soil group C, 80% of the soil that isn't paved. Group D has the same values. The 17% in group B would soak up a little more |
| Depression storage | 0.35 in on lawns, 0.1 in on pavement and roofs | The district's recommended values. Sloped roofs would be 0.05, giving slightly more runoff |
| Impervious area connected to the drains | CUHP's standard practice (level 0) | An older neighborhood with no special measures |

**Yellow cells.** 56 sub-catchments are longer and narrower than the district likes, because they follow the pipes. The district warns that this can make peaks too low. In 10 the centroid is close to the outlet, and one is very flat. All of them are allowed, and step 9 checks the peaks by hand.
