"""Nameplate -> xTool: drop a DWG/DXF, keep the layers you want, open it in xTool Creative Space."""
from __future__ import annotations

import os
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from . import convert, render, settings, xcs

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
except Exception:  # drag-and-drop onto the window is optional
    TkinterDnD = None

APP = "Nameplate → xTool"
KEEP, DROP, GUIDE = "#111111", "#d0d0d0", "#e03030"


class App:
    def __init__(self, root: tk.Tk, initial: str | None):
        self.root = root
        self.cfg = settings.load()
        render.use_font_folder(self.cfg.fonts_dir)
        self.drawing: render.Drawing | None = None
        self.layer_vars: dict[str, tk.BooleanVar] = {}

        root.title(APP)
        root.geometry("1000x680")
        root.minsize(820, 560)
        self._build()
        self._refresh_profiles()
        if initial:
            root.after(100, lambda: self.open_file(initial))

    # ---------- UI ----------
    def _build(self):
        top = ttk.Frame(self.root, padding=(10, 8))
        top.pack(fill="x")
        ttk.Button(top, text="Open drawing…", command=self._browse).pack(side="left")
        self.file_lbl = ttk.Label(top, text="Drop a .dwg or .dxf file here (or onto the exe)", foreground="#555")
        self.file_lbl.pack(side="left", padx=10)
        ttk.Button(top, text="Settings…", command=self._settings).pack(side="right")

        body = ttk.Frame(self.root, padding=(10, 0))
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body, width=300)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)

        pf = ttk.LabelFrame(left, text="Profile", padding=8)
        pf.pack(fill="x")
        self.profile_var = tk.StringVar()
        self.profile_box = ttk.Combobox(pf, textvariable=self.profile_var, state="readonly")
        self.profile_box.pack(fill="x")
        self.profile_box.bind("<<ComboboxSelected>>", lambda e: self._apply_profile(self.profile_var.get()))
        row = ttk.Frame(pf)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="Save", command=self._save_profile).pack(side="left")
        ttk.Button(row, text="Save as new…", command=lambda: self._save_profile(new=True)).pack(side="left", padx=4)
        ttk.Button(row, text="Delete", command=self._delete_profile).pack(side="left")
        ttk.Label(pf, text="Auto-pick when file name contains:").pack(anchor="w", pady=(8, 0))
        self.match_var = tk.StringVar()
        ttk.Entry(pf, textvariable=self.match_var).pack(fill="x")

        lf = ttk.LabelFrame(left, text="Layers to etch", padding=8)
        lf.pack(fill="both", expand=True, pady=8)
        self.layer_frame = ttk.Frame(lf)
        self.layer_frame.pack(fill="both", expand=True)
        ttk.Label(self.layer_frame, text="(open a drawing)", foreground="#888").pack(anchor="w")

        of = ttk.LabelFrame(left, text="Options", padding=8)
        of.pack(fill="x")
        r = ttk.Frame(of)
        r.pack(fill="x")
        ttk.Label(r, text="Drawing units:").pack(side="left")
        self.units_var = tk.StringVar(value="in")
        ub = ttk.Combobox(r, textvariable=self.units_var, values=list(render.UNIT_MM), width=6, state="readonly")
        ub.pack(side="left", padx=6)
        ub.bind("<<ComboboxSelected>>", lambda e: self._redraw())
        r2 = ttk.Frame(of)
        r2.pack(fill="x", pady=(6, 0))
        ttk.Label(r2, text="Nudge etch  X").pack(side="left")
        self.nx_var, self.ny_var = tk.StringVar(value="0"), tk.StringVar(value="0")
        for lbl, var in (("", self.nx_var), ("Y", self.ny_var)):
            if lbl:
                ttk.Label(r2, text=lbl).pack(side="left", padx=(6, 0))
            e = ttk.Spinbox(r2, textvariable=var, from_=-20, to=20, increment=0.1, width=6, command=self._redraw)
            e.pack(side="left", padx=3)
            e.bind("<KeyRelease>", lambda ev: self._redraw())
        ttk.Label(r2, text="mm (+ = right / down)").pack(side="left")
        self.guide_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(of, text="Add plate outline as red alignment guide", variable=self.guide_var,
                        command=self._redraw).pack(anchor="w", pady=(6, 0))

        right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self.canvas = tk.Canvas(right, background="white", highlightthickness=1, highlightbackground="#bbb")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self._redraw())
        self.size_lbl = ttk.Label(right, text="", foreground="#333")
        self.size_lbl.pack(anchor="w", pady=(4, 0))

        bot = ttk.Frame(self.root, padding=10)
        bot.pack(fill="x")
        self.status = ttk.Label(bot, text="", foreground="#a05000", wraplength=620, justify="left")
        self.status.pack(side="left", fill="x", expand=True)
        ttk.Button(bot, text="Save SVG…", command=self._save_svg).pack(side="right", padx=(6, 0))
        self.send_btn = ttk.Button(bot, text="Send to xTool  ▶", command=self._send)
        self.send_btn.pack(side="right")

        if TkinterDnD is not None:
            self.root.drop_target_register(DND_FILES)
            self.root.dnd_bind("<<Drop>>", self._on_drop)

    def _on_drop(self, event):
        files = self.root.tk.splitlist(event.data)
        if files:
            self.open_file(files[0])

    def _browse(self):
        f = filedialog.askopenfilename(filetypes=[("Drawings", "*.dwg *.dxf"), ("All files", "*.*")])
        if f:
            self.open_file(f)

    # ---------- loading ----------
    def open_file(self, name: str):
        path = Path(name)
        if path.suffix.lower() not in (".dwg", ".dxf") or not path.is_file():
            messagebox.showerror(APP, f"Not a .dwg or .dxf file:\n{name}")
            return
        self.file_lbl.config(text=f"Loading {path.name}…", foreground="#555")
        self.status.config(text="")
        self.send_btn.state(["disabled"])

        def work():
            try:
                dxf = None
                if path.suffix.lower() == ".dwg":
                    oda = convert.find_oda(self.cfg.oda_path)
                    if not oda:
                        raise convert.ConvertError(
                            "ODA File Converter not found. Put the ODAFileConverter folder next to this exe, "
                            "install it from opendesign.com, or set its path in Settings.")
                    dxf = convert.dwg_to_dxf(path, oda)
                try:
                    d = render.load(path, dxf_path=dxf)
                finally:
                    if dxf:  # remove the temp conversion folder
                        import shutil
                        shutil.rmtree(dxf.parent.parent, ignore_errors=True)
                self.root.after(0, lambda: self._loaded(d))
            except Exception as exc:  # show any failure to the user
                msg = str(exc)
                self.root.after(0, lambda: self._load_failed(path, msg))

        threading.Thread(target=work, daemon=True).start()

    def _load_failed(self, path: Path, msg: str):
        self.file_lbl.config(text=path.name, foreground="#a00")
        messagebox.showerror(APP, f"Could not read {path.name}:\n\n{msg}")

    def _loaded(self, d: render.Drawing):
        self.drawing = d
        self.file_lbl.config(text=str(d.path), foreground="#000")
        for w in self.layer_frame.winfo_children():
            w.destroy()
        self.layer_vars = {}
        for name in d.layers:
            v = tk.BooleanVar(value=False)
            self.layer_vars[name] = v
            ttk.Checkbutton(self.layer_frame, text=f"{name}   ({d.layer_counts.get(name, 0)} items)",
                            variable=v, command=self._redraw).pack(anchor="w")
        prof = self.cfg.match_profile(d.path.name) or self.cfg.profile(self.profile_var.get())
        if prof:
            self.profile_var.set(prof.name)
            self._apply_profile(prof.name)
        if d.units:
            self.units_var.set(d.units)
        warn = []
        if d.missing_fonts:
            warn.append("CAD font(s) not found: " + ", ".join(d.missing_fonts) +
                        " — text uses a substitute font. Set a fonts folder with these files in Settings "
                        "for an exact match.")
        if not d.units:
            warn.append("Drawing has no units set; using the profile's units "
                        f"({self.units_var.get()}). Check the plate size below.")
        self.status.config(text="  ".join(warn))
        self.send_btn.state(["!disabled"])
        self._redraw()

    # ---------- profiles ----------
    def _refresh_profiles(self):
        self.profile_box["values"] = [p.name for p in self.cfg.profiles]
        if self.cfg.last_profile and self.cfg.profile(self.cfg.last_profile):
            self.profile_var.set(self.cfg.last_profile)
            self._apply_profile(self.cfg.last_profile)

    def _apply_profile(self, name: str):
        p = self.cfg.profile(name)
        if not p:
            return
        for layer, v in self.layer_vars.items():
            v.set(layer in p.layers)
        if not (self.drawing and self.drawing.units):
            self.units_var.set(p.units)
        self.guide_var.set(p.guide)
        self.match_var.set(p.match)
        self.nx_var.set(f"{p.nudge_x:g}")
        self.ny_var.set(f"{p.nudge_y:g}")
        self.cfg.last_profile = name
        settings.save(self.cfg)
        self._redraw()

    def _current_profile(self, name: str) -> settings.Profile:
        old = self.cfg.profile(name)
        layers = [l for l, v in self.layer_vars.items() if v.get()]
        if old and not self.layer_vars:
            layers = old.layers
        nx, ny = self._nudge()
        return settings.Profile(name=name, layers=layers, units=self.units_var.get(),
                                guide=self.guide_var.get(), match=self.match_var.get().strip(),
                                nudge_x=nx, nudge_y=ny)

    def _nudge(self) -> tuple[float, float]:
        def num(v):
            try:
                return float(v.get())
            except ValueError:
                return 0.0
        return num(self.nx_var), num(self.ny_var)

    def _save_profile(self, new: bool = False):
        name = self.profile_var.get()
        if new or not name:
            name = simpledialog.askstring(APP, "Profile name (e.g. ABC-100 nameplate):", parent=self.root)
            if not name:
                return
            name = name.strip()
        self.cfg.upsert(self._current_profile(name))
        self.cfg.last_profile = name
        settings.save(self.cfg)
        self._refresh_profiles()
        self.profile_var.set(name)
        self.status.config(text=f"Profile “{name}” saved.", foreground="#207020")
        self.root.after(3000, lambda: self.status.config(foreground="#a05000"))

    def _delete_profile(self):
        name = self.profile_var.get()
        if name and messagebox.askyesno(APP, f"Delete profile “{name}”?"):
            self.cfg.delete(name)
            self.cfg.last_profile = ""
            settings.save(self.cfg)
            self.profile_var.set("")
            self._refresh_profiles()

    # ---------- preview ----------
    def _kept(self) -> set[str]:
        return {l for l, v in self.layer_vars.items() if v.get()}

    def _redraw(self):
        c = self.canvas
        c.delete("all")
        d = self.drawing
        if not d:
            c.create_text(c.winfo_width() / 2, c.winfo_height() / 2, fill="#999",
                          text="Drop a nameplate drawing here", font=("Segoe UI", 14))
            return
        units = self.units_var.get()
        kept = self._kept()
        all_shapes, (pw, ph) = d.to_mm(units, set(d.layers))
        cw, ch = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        k = min((cw - 30) / pw, (ch - 30) / ph)
        ox, oy = (cw - pw * k) / 2, (ch - ph * k) / 2
        nx, ny = self._nudge()
        for keep_pass in (False, True):
            for layer, filled, polys in all_shapes:
                if (layer in kept) != keep_pass:
                    continue
                col = KEEP if keep_pass else DROP
                sx, sy = (nx, ny) if keep_pass else (0.0, 0.0)
                for p in polys:
                    pts = [v for x, y in p for v in (ox + (x + sx) * k, oy + (y + sy) * k)]
                    if len(pts) < 4:
                        continue
                    if filled and len(p) > 2:
                        # outline only: tk can't punch holes (0, 6, 8 …) into filled polygons
                        c.create_polygon(pts, fill="", outline=col)
                    else:
                        c.create_line(pts, fill=col)
        if self.guide_var.get():
            c.create_rectangle(ox, oy, ox + pw * k, oy + ph * k, outline=GUIDE, dash=(4, 3))
        n = sum(1 for s in d.shapes if s.layer in kept)
        self.size_lbl.config(text=f"Plate {pw:.2f} × {ph:.2f} mm  ({pw / 25.4:.3f} × {ph / 25.4:.3f} in)   •   "
                                  f"{n} objects kept   •   black = etched, grey = left off")

    # ---------- output ----------
    def _output(self, suffix: str) -> Path:
        d = self.drawing
        folder = Path(self.cfg.output_dir) if self.cfg.output_dir else d.path.parent
        return folder / f"{d.path.stem} - xTool{suffix}"

    def _shapes(self):
        kept = self._kept()
        if not kept:
            messagebox.showwarning(APP, "No layers ticked — nothing to etch.")
            return None
        return self.drawing.to_mm(self.units_var.get(), kept)

    def _send(self):
        if not self.drawing:
            return
        res = self._shapes()
        if not res:
            return
        shapes, plate = res
        out = self._output(".xcs")
        try:
            xcs.write_xcs(out, shapes, plate, guide=self.guide_var.get(), title=self.drawing.path.stem,
                          template=xcs.read_template(self.cfg.template_xcs), nudge=self._nudge())
        except OSError as exc:
            messagebox.showerror(APP, f"Could not write {out}:\n{exc}")
            return
        self.status.config(text=f"Saved {out}", foreground="#207020")
        if self.cfg.open_in_xtool:
            try:
                os.startfile(out)  # .xcs opens in xTool Creative Space
            except OSError as exc:
                messagebox.showerror(APP, f"Saved, but could not open xTool:\n{exc}")

    def _save_svg(self):
        if not self.drawing:
            return
        res = self._shapes()
        if not res:
            return
        f = filedialog.asksaveasfilename(defaultextension=".svg", initialfile=self._output(".svg").name,
                                         initialdir=str(self._output(".svg").parent),
                                         filetypes=[("SVG (mm)", "*.svg")])
        if f:
            xcs.write_svg(Path(f), *res, guide=self.guide_var.get(), nudge=self._nudge())
            self.status.config(text=f"Saved {f}", foreground="#207020")

    def _settings(self):
        SettingsDialog(self.root, self.cfg, on_save=self._settings_saved)

    def _settings_saved(self):
        settings.save(self.cfg)
        render.use_font_folder(self.cfg.fonts_dir)
        if self.drawing:
            self.open_file(str(self.drawing.path))


class SettingsDialog(tk.Toplevel):
    def __init__(self, master, cfg: settings.Settings, on_save):
        super().__init__(master)
        self.title("Settings")
        self.cfg, self.on_save = cfg, on_save
        self.transient(master)
        self.resizable(True, False)
        frm = ttk.Frame(self, padding=12)
        frm.pack(fill="both", expand=True)
        self.vars = {}
        rows = [
            ("oda_path", "ODA File Converter (exe or folder)", "file"),
            ("fonts_dir", "CAD fonts folder (.shx, e.g. DBOLD.shx)", "dir"),
            ("output_dir", "Save .xcs files in (blank = next to drawing)", "dir"),
            ("template_xcs", "Machine template .xcs (optional)", "file"),
        ]
        for i, (key, label, kind) in enumerate(rows):
            ttk.Label(frm, text=label).grid(row=i, column=0, sticky="w", pady=3)
            v = tk.StringVar(value=getattr(cfg, key))
            self.vars[key] = v
            ttk.Entry(frm, textvariable=v, width=55).grid(row=i, column=1, sticky="we", padx=6)
            ttk.Button(frm, text="…", width=3, command=lambda v=v, k=kind: self._pick(v, k)).grid(row=i, column=2)
        self.open_var = tk.BooleanVar(value=cfg.open_in_xtool)
        ttk.Checkbutton(frm, text="Open in xTool Creative Space after saving", variable=self.open_var).grid(
            row=len(rows), column=0, columnspan=3, sticky="w", pady=(8, 0))
        found = convert.find_oda(cfg.oda_path)
        ttk.Label(frm, text=f"ODA in use: {found or 'NOT FOUND'}", foreground="#555").grid(
            row=len(rows) + 1, column=0, columnspan=3, sticky="w", pady=(6, 0))
        b = ttk.Frame(frm)
        b.grid(row=len(rows) + 2, column=0, columnspan=3, sticky="e", pady=(10, 0))
        ttk.Button(b, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(b, text="Save", command=self._save).pack(side="right", padx=6)
        frm.columnconfigure(1, weight=1)

    def _pick(self, var, kind):
        f = filedialog.askdirectory(parent=self) if kind == "dir" else filedialog.askopenfilename(parent=self)
        if f:
            var.set(f)

    def _save(self):
        for k, v in self.vars.items():
            setattr(self.cfg, k, v.get().strip())
        self.cfg.open_in_xtool = self.open_var.get()
        self.destroy()
        self.on_save()


def main():
    initial = next((a for a in sys.argv[1:] if not a.startswith("-")), None)
    root = TkinterDnD.Tk() if TkinterDnD is not None else tk.Tk()
    try:
        ttk.Style(root).theme_use("vista")
    except tk.TclError:
        pass
    App(root, initial)
    root.mainloop()


if __name__ == "__main__":
    main()
