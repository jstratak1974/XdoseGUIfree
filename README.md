# Xdose-style organ and effective dose calculator

A small Python / Tkinter application that calculates **organ doses and effective dose for
radiographic projections** from the NRPB look-up tables (NRPB-SR262, as used in the DOS program
*Xdose*). It reproduces the results of the original program for the projections, tube potentials
and filtrations covered by the tables.

> **Important: the data are NOT included in this repository.**
> The NRPB / Xdose tables are copyrighted material. This repository contains **no table data and
> no `xdose_data.json`**. To use the program you must have **legitimately obtained (purchased or
> licensed) the original data files yourself**. See [Providing the data](#providing-the-data) below
> for how to build the JSON file from your own copy.

## Features

- 68 projections (head, spine, chest, abdomen, pelvis, barium studies, cardiac catheterisation, ...)
- Normalisation to **entrance surface dose in air (ESD)** or **dose-area product (DAP)**
- Tube potential 50-120 kV and total filtration 2.0-5.0 mm Al, with **bilinear interpolation**
  between tabulated values (no extrapolation outside the tabulated range)
- Several projections can be added to one examination; organ doses and effective dose are summed
- Organ dose table plus effective dose and effective dose equivalent
- Export to CSV (optional Greek-Excel format: `;` separator and decimal comma)
- Runs on any machine with Python and Tkinter; can be packaged as a stand-alone `.exe`

## Repository layout

```
xdose_gui.py     Tkinter user interface
xdose_core.py    data loading, JSON builder, interpolation and dose calculation
xdose_data.json  NOT INCLUDED - you generate it from your own copy of the data
```

## Requirements

- Python 3.9 or newer
- Tkinter (bundled with the Windows and macOS installers; on Debian/Ubuntu: `sudo apt install python3-tk`)
- No third-party packages

## Providing the data

The program needs a file named `xdose_data.json` next to the scripts. There are two ways to get it.

### Option A - build it from the original Xdose files (recommended)

Place your original data next to the scripts, either as the zip archive `X_dose.zip` or as a
folder `X_dose/` containing the files `VIEW1.ESD`, `VIEW1.DAP`, `VIEW2.ESD`, ... The JSON is
created automatically the first time the program starts. To create it explicitly:

```bash
python -c "import json, xdose_core as c; json.dump(c.build_dataset('X_dose.zip'), open('xdose_data.json', 'w'))"
```

#### Raw file format (for reference)

Each projection `n` has two text files, `VIEWn.ESD` and `VIEWn.DAP`:

```
<form feed>      ORGAN DOSES RELATIVE TO ENTRANCE SURFACE DOSE IN AIR     <- line 1: table title
     HEAD POSTERIOR VIEW                                                  <- line 2: projection name
 1 Fraction incident absorbed                                             <- quantity header
8.18E-01 7.75E-01 ... (8 values)                                          <- 5 lines x 8 values
...
 2 Adrenals(1)                                                            <- next quantity, and so on
```

- Every quantity is a block of **5 lines x 8 values** in `E` notation.
- **Rows = total filtration** (5 values), **columns = tube potential** (8 values).
- `.ESD` files: values are organ dose per unit entrance surface dose in air (dimensionless;
  effective dose in mSv per mGy). 33 quantities, the last being the back-scattered fraction.
- `.DAP` files: values are mGy per Gy.cm2 (effective dose in mSv per Gy.cm2). 32 quantities
  (no back-scatter block).
- Quantity names end with `(1)` (ESD) or `(2)` (DAP); the program strips this suffix.
- Line endings are CRLF and files end with a `Ctrl-Z` (0x1A) character; both are handled.

### Option B - construct the JSON yourself

Any tool that produces the following structure works.

```jsonc
{
  "axes": {
    "kV": [50, 60, 70, 80, 90, 100, 110, 120],            // 8 columns, ascending
    "filtration_mm_Al": [2.0, 2.5, 3.0, 4.0, 5.0],        // 5 rows, ascending
    "note": "free text, optional"
  },
  "views": [
    {
      "id": 1,                                             // number in the file name VIEWn.*
      "name": "HEAD POSTERIOR VIEW",                       // second line of the file
      "esd": {                                             // from VIEWn.ESD
        "Fraction incident absorbed": [[...8 numbers...], ... 5 rows ...],
        "Adrenals":                   [[...8 numbers...], ... 5 rows ...],
        "...": "...",
        "Effective dose":             [[...], ...],
        "Effective dose equivalent":  [[...], ...],
        "Back scattered fraction":    [[...], ...]
      },
      "dap": {                                             // from VIEWn.DAP (same names, no back-scatter)
        "Fraction incident absorbed": [[...], ...],
        "Adrenals":                   [[...], ...],
        "...": "...",
        "Effective dose":             [[...], ...],
        "Effective dose equivalent":  [[...], ...]
      }
    }
    // ... one object per projection
  ]
}
```

Rules the program relies on:

| Item | Requirement |
|---|---|
| Grid shape | every quantity is a list of **5 rows**, each a list of **8 numbers** (`grid[row = filtration][column = kV]`) |
| Axes | `axes.kV` has 8 ascending values, `axes.filtration_mm_Al` has 5 ascending values; they define the allowed input range |
| Names | quantity names exactly as below, **without** the `(1)` / `(2)` suffix |
| Special names | `Fraction incident absorbed` and `Back scattered fraction` are not doses and are not listed in the result table; `Effective dose` and `Effective dose equivalent` must be present |
| Order | the order of keys in `esd` sets the order of the organ table |
| Units | ESD tables: per mGy of ESD in air. DAP tables: mGy per Gy.cm2 |

Quantity names used in the original files:

```
Fraction incident absorbed, Adrenals, Brain, Breasts, Eye lenses, Gall bladder, Stomach,
Small intestine, Upper large intestine, Lower large intestine, Heart, Kidneys, Liver, Lungs,
Ovaries, Pancreas, Skin(excl.Eye lenses), Spleen, Testicles, Thymus, Thyroid, Urinary bladder,
Uterus, Oesophagus, Residual tissues(excl.Heart,G.Bladder), Head region, Trunk region,
Leg region, Skeleton, Active(red) marrow, Effective dose, Effective dose equivalent,
Back scattered fraction (ESD files only)
```

Quick structural check of a hand-built file:

```python
import json
d = json.load(open("xdose_data.json", encoding="utf-8"))
assert len(d["axes"]["kV"]) == 8 and len(d["axes"]["filtration_mm_Al"]) == 5
for v in d["views"]:
    for kind in ("esd", "dap"):
        for q, g in v[kind].items():
            assert len(g) == 5 and all(len(r) == 8 for r in g), (v["name"], kind, q)
        assert "Effective dose" in v[kind] and "Effective dose equivalent" in v[kind]
print(len(d["views"]), "views OK")
```

## Usage

```bash
python xdose_gui.py
```

1. Choose a projection (type in the filter box to narrow the list).
2. Enter tube potential (kV) and total filtration (mm Al).
3. Choose **DAP** or **ESD**, enter the value and its unit.
4. Click **Add to examination**. Repeat for further projections; results are summed.
5. Optionally **Export CSV**.

Organ doses are shown in mGy and effective dose in mSv.

### Projection names

The names are those of the original files, which name a view after the body surface facing the
image receptor. The program appends the beam direction where it is unambiguous:

| File name | Beam |
|---|---|
| `... POSTERIOR VIEW` | AP (enters anterior surface) |
| `... ANTERIOR VIEW` | PA (enters posterior surface) |
| `... RIGHT LATERAL VIEW` | enters from the left side |
| `... LEFT LATERAL VIEW` | enters from the right side |
| `... OBLIQUE VIEW` | name kept as in the original files |

### Units

| DAP input unit | Factor to Gy.cm2 |
|---|---|
| Gy.cm2 | 1 |
| cGy.cm2 | 0.01 |
| mGy.cm2 | 0.001 |
| uGy.m2 | 0.01 |

ESD inputs may be given in mGy, uGy or Gy. The ESD in the tables is the entrance surface dose
**in air** as defined in the original publication; if your measurement includes backscatter,
convert it first (the tabulated back-scattered fraction is shown for ESD entries).

## Building a stand-alone executable

```bash
pip install pyinstaller
pyinstaller --onefile --windowed --add-data "xdose_data.json;." xdose_gui.py
```

(On Linux/macOS use `:` instead of `;` in `--add-data`.) Remember that the resulting executable
contains the data; do not distribute it publicly unless your licence for the data allows it.

## Verification

The tool was compared with output from the original Xdose program for ESD and DAP cases covering
all five filtrations (2.0, 2.5, 3.0, 4.0, 5.0 mm Al), tube potentials of 50, 70 and 120 kV, an
interpolated point (77 kV, 3.2 mm Al), AP/PA abdomen, chest and a lumbar spine oblique view.
Organ doses and effective dose agreed. This is not a complete validation: **you should repeat a
few comparisons with your own copy of Xdose before relying on the program.**

## Limitations

- The data derive from a **stylised (MIRD-type) adult phantom** and from an old effective-dose
  definition. There are no paediatric or size-adjusted phantoms and no ICRP 103 recalculation.
- No extrapolation outside 50-120 kV and 2.0-5.0 mm Al.
- Results are only as good as the tables; they carry the uncertainties of the original method.

## Disclaimer

This software is provided "as is", without warranty of any kind. It is not a medical device and
must not be used for clinical decisions without independent validation. The project is not
affiliated with or endorsed by the authors or owners of the NRPB-SR262 data or of Xdose
(NRPB, later HPA, PHE and UKHSA).

## References

- Hart D, Jones DG, Wall BF. *Normalised organ doses for medical X-ray examinations calculated
  using Monte Carlo techniques.* NRPB-SR262, 1994.
- *Xdose* - NRPB software distributing the corresponding data files (`VIEWn.ESD`, `VIEWn.DAP`).

## Licence

Code licence: *choose one (for example MIT) and add a `LICENSE` file.*
The licence of this repository covers the code only; it does **not** cover the NRPB / Xdose data.
