#!/usr/bin/env python3
"""
Xdose-style organ / effective dose calculator (Tkinter GUI)
Data: NRPB SR262 / Xdose tables (VIEWn.ESD, VIEWn.DAP) - stylised MIRD-type phantom, adult.

Run:   python xdose_gui.py          (needs xdose_data.json or X_dose.zip next to it)
Exe:   pyinstaller --onefile --windowed --add-data "xdose_data.json;." xdose_gui.py
       (on Linux/macOS use ':' instead of ';' in --add-data)
"""
import csv
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import xdose_core as core

NOTE = (
    "Data source: NRPB SR262 / Xdose tables (adult stylised phantom).\n\n"
    "Projection names follow the Xdose files: 'POSTERIOR VIEW' = AP beam (enters anterior), "
    "'ANTERIOR VIEW' = PA beam, 'RIGHT LATERAL VIEW' = beam enters from the left. Oblique names are left as in the files.\n\n"
    "Normalisation:\n"
    " - ESD: entrance surface dose in air (as defined in the tables) in mGy -> organ dose in mGy.\n"
    " - DAP: dose-area product in air; tables are mGy per Gy.cm2.\n\n"
    "Interpolation: bilinear between tabulated tube potentials and filtrations; "
    "no extrapolation outside 50-120 kV / 2.0-5.0 mm Al.\n\n"
    "Effective dose = value tabulated in the files (as in the original Xdose); "
    "effective dose equivalent is the older ICRP 26 quantity.\n\n"
    "Filtration grid used: " + ", ".join(f"{f:g}" for f in core.FILTRATION_MM) + " mm Al "
    "(ASSUMED - verify against the SR262 table headings; edit 'axes' in xdose_data.json to change).\n\n"
    "Validate results against known Xdose output before clinical or reporting use."
)


def fnum(x):
    return "0" if x == 0 else f"{x:.3g}"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Xdose-style organ dose calculator (NRPB SR262 data)")
        self.geometry("1100x700")
        self.data = core.load_dataset()
        self.axes = self.data["axes"]
        self.views = self.data["views"]
        self.entries = []           # list of dict
        self._build_ui()

    # ------------------------------------------------------------ UI
    def _build_ui(self):
        left = ttk.LabelFrame(self, text="Exposure", padding=8)
        left.pack(side="left", fill="y", padx=8, pady=8)

        ttk.Label(left, text="Filter projections:").grid(row=0, column=0, sticky="w")
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add("write", lambda *_: self._refilter())
        ttk.Entry(left, textvariable=self.filter_var, width=40).grid(row=1, column=0, columnspan=2, sticky="we")

        ttk.Label(left, text="Projection:").grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.view_var = tk.StringVar()
        self.view_cb = ttk.Combobox(left, textvariable=self.view_var, state="readonly", width=48)
        self.view_cb.grid(row=3, column=0, columnspan=2, sticky="we")
        self._refilter()

        kv_lo, kv_hi = self.axes["kV"][0], self.axes["kV"][-1]
        f_lo, f_hi = self.axes["filtration_mm_Al"][0], self.axes["filtration_mm_Al"][-1]
        self.kv_var, self.f_var = tk.StringVar(value="70"), tk.StringVar(value="3.0")
        ttk.Label(left, text=f"Tube potential, kV ({kv_lo}-{kv_hi}):").grid(row=4, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(left, textvariable=self.kv_var, width=10).grid(row=4, column=1, sticky="w", pady=(8, 0))
        ttk.Label(left, text=f"Total filtration, mm Al ({f_lo:g}-{f_hi:g}):").grid(row=5, column=0, sticky="w")
        ttk.Entry(left, textvariable=self.f_var, width=10).grid(row=5, column=1, sticky="w")

        self.mode_var = tk.StringVar(value="DAP")
        ttk.Label(left, text="Normalise to:").grid(row=6, column=0, sticky="w", pady=(8, 0))
        mf = ttk.Frame(left); mf.grid(row=6, column=1, sticky="w", pady=(8, 0))
        for t in ("DAP", "ESD"):
            ttk.Radiobutton(mf, text=t, value=t, variable=self.mode_var, command=self._mode_changed).pack(side="left")
        self.val_var = tk.StringVar(value="1.0")
        ttk.Label(left, text="Value:").grid(row=7, column=0, sticky="w")
        vf = ttk.Frame(left); vf.grid(row=7, column=1, sticky="w")
        ttk.Entry(vf, textvariable=self.val_var, width=10).pack(side="left")
        self.unit_var = tk.StringVar()
        self.unit_cb = ttk.Combobox(vf, textvariable=self.unit_var, state="readonly", width=9)
        self.unit_cb.pack(side="left", padx=4)
        self._mode_changed()

        ttk.Button(left, text="Add to examination", command=self.add_entry).grid(row=8, column=0, columnspan=2, sticky="we", pady=(12, 2))
        ttk.Button(left, text="Remove selected", command=self.remove_entry).grid(row=9, column=0, columnspan=2, sticky="we")
        ttk.Button(left, text="Clear all", command=self.clear_all).grid(row=10, column=0, columnspan=2, sticky="we", pady=2)
        ttk.Button(left, text="Export CSV...", command=self.export_csv).grid(row=11, column=0, columnspan=2, sticky="we", pady=(12, 2))
        self.comma_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(left, text="CSV for Greek Excel (';' separator,\ndecimal comma)", variable=self.comma_var).grid(row=12, column=0, columnspan=2, sticky="w")
        ttk.Button(left, text="Data notes / about", command=lambda: messagebox.showinfo("Data notes", NOTE)).grid(row=13, column=0, columnspan=2, sticky="we", pady=(12, 0))

        right = ttk.Frame(self); right.pack(side="left", fill="both", expand=True, padx=(0, 8), pady=8)
        top = ttk.LabelFrame(right, text="Examination (projections are summed)", padding=4)
        top.pack(fill="x")
        cols = ("n", "view", "kv", "filt", "input", "bsf", "E")
        self.tree_e = ttk.Treeview(top, columns=cols, show="headings", height=6)
        for c, t, w in (("n", "#", 30), ("view", "Projection", 330), ("kv", "kV", 50), ("filt", "mm Al", 55),
                        ("input", "Input", 110), ("bsf", "BSF", 55), ("E", "Eff. dose (mSv)", 110)):
            self.tree_e.heading(c, text=t); self.tree_e.column(c, width=w, anchor="w" if c == "view" else "center")
        self.tree_e.pack(fill="x")

        bot = ttk.LabelFrame(right, text="Organ doses (total)", padding=4)
        bot.pack(fill="both", expand=True, pady=(8, 0))
        self.tree_o = ttk.Treeview(bot, columns=("organ", "dose"), show="headings")
        self.tree_o.heading("organ", text="Organ / tissue"); self.tree_o.heading("dose", text="Dose (mGy)")
        self.tree_o.column("organ", width=320); self.tree_o.column("dose", width=120, anchor="e")
        sb = ttk.Scrollbar(bot, orient="vertical", command=self.tree_o.yview)
        self.tree_o.configure(yscrollcommand=sb.set)
        self.tree_o.pack(side="left", fill="both", expand=True); sb.pack(side="left", fill="y")

        self.sum_var = tk.StringVar(value="Effective dose: -")
        ttk.Label(right, textvariable=self.sum_var, font=("TkDefaultFont", 12, "bold")).pack(anchor="w", pady=(6, 0))

    # ------------------------------------------------------------ helpers
    def _refilter(self):
        words = self.filter_var.get().upper().split()
        self.name_to_idx = {core.display_name(v["name"]): i for i, v in enumerate(self.views)}
        names = [n for n in self.name_to_idx if all(w in n for w in words)]
        self.view_cb["values"] = names
        if self.view_var.get() not in names:
            self.view_var.set(names[0] if names else "")

    def _mode_changed(self):
        units = list(core.DAP_UNITS) if self.mode_var.get() == "DAP" else list(core.ESD_UNITS)
        self.unit_cb["values"] = units
        self.unit_var.set(units[0])

    @staticmethod
    def _num(s, label):
        try:
            return float(s.strip().replace(",", "."))
        except ValueError:
            raise ValueError(f"{label}: '{s}' is not a number")

    # ------------------------------------------------------------ actions
    def add_entry(self):
        try:
            idx = self.name_to_idx[self.view_var.get()]
            kv = self._num(self.kv_var.get(), "kV")
            filt = self._num(self.f_var.get(), "Filtration")
            val = self._num(self.val_var.get(), "Value")
            if val < 0:
                raise ValueError("Value must not be negative")
            mode, unit = self.mode_var.get(), self.unit_var.get()
            factor = (core.DAP_UNITS if mode == "DAP" else core.ESD_UNITS)[unit]
            res, bsf = core.calculate(self.data, idx, mode, val * factor, kv, filt)
        except KeyError:
            messagebox.showerror("Input error", "Select a projection."); return
        except ValueError as e:
            messagebox.showerror("Input error", str(e)); return
        self.entries.append({"view": core.display_name(self.views[idx]["name"]), "kv": kv, "filt": filt, "mode": mode,
                             "value": val, "unit": unit, "res": res, "bsf": bsf})
        self.refresh()

    def remove_entry(self):
        sel = self.tree_e.selection()
        if sel:
            del self.entries[self.tree_e.index(sel[0])]
            self.refresh()

    def clear_all(self):
        self.entries.clear(); self.refresh()

    def totals(self):
        tot = {}
        for e in self.entries:
            for q, v in e["res"].items():
                tot[q] = tot.get(q, 0.0) + v
        return tot

    def refresh(self):
        self.tree_e.delete(*self.tree_e.get_children())
        for n, e in enumerate(self.entries, 1):
            self.tree_e.insert("", "end", values=(
                n, e["view"], f"{e['kv']:g}", f"{e['filt']:g}", f"{e['value']:g} {e['unit']} ({e['mode']})",
                "-" if e["bsf"] is None else f"{e['bsf']:.2f}", fnum(e["res"][core.EFFECTIVE])))
        self.tree_o.delete(*self.tree_o.get_children())
        tot = self.totals()
        for q, v in tot.items():
            if q not in (core.EFFECTIVE, core.EFFECTIVE_EQ):
                self.tree_o.insert("", "end", values=(q, fnum(v)))
        if tot:
            self.sum_var.set(f"Effective dose: {fnum(tot[core.EFFECTIVE])} mSv     |     "
                             f"Effective dose equivalent (ICRP 26): {fnum(tot[core.EFFECTIVE_EQ])} mSv")
        else:
            self.sum_var.set("Effective dose: -")

    def export_csv(self):
        if not self.entries:
            messagebox.showinfo("Export", "Add at least one projection first."); return
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        comma = self.comma_var.get()
        fmt = (lambda x: f"{x:.6g}".replace(".", ",")) if comma else (lambda x: f"{x:.6g}")
        tot = self.totals()
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";" if comma else ",")
            w.writerow(["Xdose-style calculation - NRPB SR262 tables (adult stylised phantom)"])
            w.writerow(["Filtration grid assumed (mm Al)", " ".join(f"{f:g}" for f in self.axes["filtration_mm_Al"])])
            w.writerow([])
            w.writerow(["#", "Projection", "kV", "Filtration (mm Al)", "Normalisation", "Value", "Unit"])
            for n, e in enumerate(self.entries, 1):
                w.writerow([n, e["view"], fmt(e["kv"]), fmt(e["filt"]), e["mode"], fmt(e["value"]), e["unit"]])
            w.writerow([])
            w.writerow(["Organ / quantity", "Unit"] + [f"#{n}" for n in range(1, len(self.entries) + 1)] + ["Total"])
            for q, v in tot.items():
                unit = "mSv" if q in (core.EFFECTIVE, core.EFFECTIVE_EQ) else "mGy"
                w.writerow([q, unit] + [fmt(e["res"][q]) for e in self.entries] + [fmt(v)])
        messagebox.showinfo("Export", f"Saved:\n{path}")


if __name__ == "__main__":
    try:
        App().mainloop()
    except FileNotFoundError as err:
        r = tk.Tk(); r.withdraw(); messagebox.showerror("Data file missing", str(err))
