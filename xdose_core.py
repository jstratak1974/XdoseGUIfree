"""
xdose_core.py - data loading and dose calculation for the Xdose-style tool.

Data source: original NRPB (SR262 / Xdose) tables, files VIEWn.ESD and VIEWn.DAP.
Each quantity is a 5 x 8 grid:  rows = filtration (mm Al), columns = tube potential (kV).

!! The axis values below are what the user supplied (50-120 kV, 2.0-5.0 mm Al).
!! The five filtration values are an ASSUMPTION - check them against the SR262 table headings
!! (or edit "axes" in xdose_data.json after the file is generated).
"""
import json
import os
import re
import sys
import zipfile

KV_VALUES = [50, 60, 70, 80, 90, 100, 110, 120]
FILTRATION_MM = [2.0, 2.5, 3.0, 4.0, 5.0]          # ASSUMPTION - verify

DATA_FILE = "xdose_data.json"
NON_DOSE = {"Fraction incident absorbed", "Back scattered fraction"}
EFFECTIVE = "Effective dose"
EFFECTIVE_EQ = "Effective dose equivalent"

# input unit -> factor to the table's base unit (ESD: mGy ; DAP: Gy.cm2)
ESD_UNITS = {"mGy": 1.0, "\u00b5Gy": 1e-3, "Gy": 1e3}
DAP_UNITS = {"Gy\u00b7cm\u00b2": 1.0, "cGy\u00b7cm\u00b2": 1e-2,
             "mGy\u00b7cm\u00b2": 1e-3, "\u00b5Gy\u00b7m\u00b2": 1e-2}


# ----------------------------------------------------------------- parsing
def _clean_name(name):
    return re.sub(r"\((?:1|2)\)$", "", name.strip()).strip()


def parse_table_text(raw):
    """Parse one VIEWn.ESD / VIEWn.DAP file -> (view_name, {quantity: 5x8 grid})."""
    text = raw.decode("latin1").replace("\x0c", "").replace("\x1a", "").replace("\r", "")
    lines = [l for l in text.split("\n") if l.strip()]
    view = lines[1].strip()
    quantities, current = {}, None
    for line in lines[2:]:
        if re.fullmatch(r"[\d.Ee+\- ]+", line.strip()):
            quantities[current].append([float(x) for x in line.split()])
        else:
            current = _clean_name(re.sub(r"^\s*\d+\s+", "", line))
            quantities[current] = []
    for q, grid in quantities.items():
        if len(grid) != len(FILTRATION_MM) or any(len(r) != len(KV_VALUES) for r in grid):
            raise ValueError(f"Unexpected table shape for '{q}' in view '{view}'")
    return view, quantities


def build_dataset(source):
    """Build the dataset from X_dose.zip or from a folder containing the VIEW*.ESD/DAP files."""
    files = {}
    if os.path.isdir(source):
        for fn in os.listdir(source):
            with open(os.path.join(source, fn), "rb") as fh:
                files[fn.upper()] = fh.read()
    else:
        with zipfile.ZipFile(source) as z:
            for info in z.infolist():
                files[os.path.basename(info.filename).upper()] = z.read(info)
    ids = sorted({int(m.group(1)) for k in files
                  for m in [re.fullmatch(r"VIEW(\d+)\.(?:ESD|DAP)", k)] if m})
    if not ids:
        raise FileNotFoundError("No VIEWn.ESD / VIEWn.DAP files found")
    views = []
    for n in ids:
        vname_e, esd = parse_table_text(files[f"VIEW{n}.ESD"])
        vname_d, dap = parse_table_text(files[f"VIEW{n}.DAP"])
        if vname_e != vname_d:
            raise ValueError(f"View {n}: ESD/DAP titles differ ({vname_e} / {vname_d})")
        views.append({"id": n, "name": vname_e, "esd": esd, "dap": dap})
    return {"axes": {"kV": KV_VALUES, "filtration_mm_Al": FILTRATION_MM,
                     "note": "filtration values assumed - verify against SR262"},
            "views": views}


def _app_dir():
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def load_dataset(path=None):
    """Load xdose_data.json (next to the script); if missing, build it from X_dose.zip."""
    path = path or os.path.join(_app_dir(), DATA_FILE)
    if not os.path.exists(path):
        for cand in (os.path.join(_app_dir(), "X_dose.zip"), os.path.join(_app_dir(), "X_dose")):
            if os.path.exists(cand):
                data = build_dataset(cand)
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(data, fh)
                return data
        raise FileNotFoundError(f"{DATA_FILE} not found. Put it (or X_dose.zip) next to the program.")
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def display_name(name):
    """Add the beam-entry direction. In the Xdose files a view is named after the body surface that
    faces the image receptor: 'POSTERIOR VIEW' = AP beam, 'ANTERIOR VIEW' = PA beam, and
    'RIGHT LATERAL VIEW' = beam enters from the left (checked against organ-dose patterns)."""
    for suffix, tag in (("RIGHT LATERAL VIEW", "beam enters from LEFT side"),
                        ("LEFT LATERAL VIEW", "beam enters from RIGHT side"),
                        ("POSTERIOR VIEW", "AP: beam enters anterior"),
                        ("ANTERIOR VIEW", "PA: beam enters posterior")):
        if name.endswith(suffix) and not name.endswith("OBLIQUE VIEW"):
            return f"{name}  [{tag}]"
    return name


# ----------------------------------------------------------- calculation
def _locate(axis, x, label):
    if x < axis[0] - 1e-9 or x > axis[-1] + 1e-9:
        raise ValueError(f"{label} = {x:g} is outside the tabulated range {axis[0]:g}-{axis[-1]:g}")
    for i in range(len(axis) - 1):
        if x <= axis[i + 1] + 1e-9:
            return i, min(max((x - axis[i]) / (axis[i + 1] - axis[i]), 0.0), 1.0)
    return len(axis) - 2, 1.0


def bilinear(grid, kv, filt, kv_axis, filt_axis):
    i, tk = _locate(kv_axis, kv, "Tube potential (kV)")
    j, tf = _locate(filt_axis, filt, "Filtration (mm Al)")
    lo = (1 - tk) * grid[j][i] + tk * grid[j][i + 1]
    hi = (1 - tk) * grid[j + 1][i] + tk * grid[j + 1][i + 1]
    return (1 - tf) * lo + tf * hi


def calculate(dataset, view_index, mode, value, kv, filt):
    """
    mode 'ESD': value in mGy (entrance surface dose in air)  -> doses in mGy, E in mSv
    mode 'DAP': value in Gy.cm2                              -> doses in mGy, E in mSv
    Returns {quantity: value} (excluding the two non-dose quantities) and the back-scatter fraction (ESD only).
    """
    v = dataset["views"][view_index]
    tables = v["esd"] if mode == "ESD" else v["dap"]
    kv_axis = dataset["axes"]["kV"]
    f_axis = dataset["axes"]["filtration_mm_Al"]
    out = {q: bilinear(g, kv, filt, kv_axis, f_axis) * value
           for q, g in tables.items() if q not in NON_DOSE}
    bsf = None
    if "Back scattered fraction" in v["esd"]:
        bsf = bilinear(v["esd"]["Back scattered fraction"], kv, filt, kv_axis, f_axis)
    return out, bsf
