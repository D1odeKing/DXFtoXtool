"""DXFtoXtool: drop a nameplate DWG/DXF, keep the layers you etch, open it in xTool Creative Space."""
from __future__ import annotations

import os
import shutil
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from . import convert, render, settings, xcs

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
except Exception:  # drag-and-drop onto the window is optional
    TkinterDnD = None

APP = "DXFtoXtool"

# Palette: machined steel around a black anodized plate; etching shows bright bare aluminium.
STEEL = "#E3E7EA"      # window
PANEL = "#F4F6F7"      # side panel / cards
LINE = "#CBD2D8"       # hairlines, borders
INK = "#1F262C"        # graphite text
MUTED = "#6B7680"      # secondary text
ANODIZE = "#2C6CB0"    # accent: anodized blue
ANODIZE_DK = "#22568F"
PLATE = "#1B1F23"      # anodized black plate
PRINT = "#4C565E"      # artwork already printed on the plate (not etched)
ETCH = "#EEF2F5"       # etched = bare aluminium
NOTE_BG, NOTE_FG = "#F6EBD6", "#7A4B00"

F_BRAND = ("Bahnschrift SemiBold", 20)
F_HEAD = ("Bahnschrift SemiBold", 14)
F_MEASURE = ("Bahnschrift", 22)
F_BODY = ("Segoe UI Variable Text", 13)
F_SMALL = ("Segoe UI Variable Text", 12)

ctk.set_appearance_mode("light")


def _btn(master, text, cmd, primary=False, **kw):
    if primary:
        return ctk.CTkButton(master, text=text, command=cmd, font=("Segoe UI Variable Text", 14, "bold"),
                             fg_color=ANODIZE, hover_color=ANODIZE_DK, text_color="white",
                             corner_radius=8, height=40, **kw)
    return ctk.CTkButton(master, text=text, command=cmd, font=F_BODY, fg_color="transparent",
                         hover_color="#E6EAED", text_color=INK, border_width=1, border_color=LINE,
                         corner_radius=8, height=32, **kw)


def _section(master, title):
    ctk.CTkLabel(master, text=title, font=F_HEAD, text_color=INK, anchor="w").pack(
        fill="x", padx=18, pady=(18, 6))


class App:
    def __init__(self, root: ctk.CTk, initial: str | None):
        self.root = root
        self.cfg = settings.load()
        render.use_font_folder(self.cfg.fonts_dir)
        self.drawing: render.Drawing | None = None
        self.layer_vars: dict[str, tk.BooleanVar] = {}

        root.title(APP)
        root.geometry("1180x800")
        root.minsize(960, 700)
        root.configure(fg_color=STEEL)
        self._build()
        self._refresh_profiles()
        if initial:
            root.after(150, lambda: self.open_file(initial))

    # ---------- layout ----------
    def _build(self):
        head = ctk.CTkFrame(self.root, fg_color="transparent", height=64)
        head.pack(fill="x", padx=20, pady=(14, 8))
        ctk.CTkLabel(head, text="DXF", font=F_BRAND, text_color=INK).pack(side="left")
        ctk.CTkLabel(head, text="to", font=("Bahnschrift Light", 20), text_color=MUTED).pack(side="left", padx=3)
        ctk.CTkLabel(head, text="xTool", font=F_BRAND, text_color=ANODIZE).pack(side="left")
        _btn(head, "Settings", self._settings, width=96).pack(side="right")
        _btn(head, "Open drawing", self._browse, width=130).pack(side="right", padx=8)
        self.file_lbl = ctk.CTkLabel(head, text="No drawing open", font=F_BODY, text_color=MUTED, anchor="w")
        self.file_lbl.pack(side="left", padx=(28, 0), fill="x", expand=True)

        body = ctk.CTkFrame(self.root, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=20, pady=(0, 18))

        side = ctk.CTkFrame(body, fg_color=PANEL, corner_radius=12, width=310,
                            border_width=1, border_color=LINE)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        self._build_side(side)

        main = ctk.CTkFrame(body, fg_color="transparent")
        main.pack(side="left", fill="both", expand=True, padx=(16, 0))
        self.canvas = tk.Canvas(main, background=STEEL, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self._redraw())
        self.canvas.bind("<Button-1>", lambda e: None if self.drawing else self._browse())

        self.note = ctk.CTkLabel(main, text="", font=F_SMALL, text_color=NOTE_FG, fg_color=NOTE_BG,
                                 corner_radius=8, anchor="w", justify="left", wraplength=640)
        foot = ctk.CTkFrame(main, fg_color="transparent")
        foot.pack(fill="x", pady=(10, 0))
        self.foot = foot
        info = ctk.CTkFrame(foot, fg_color="transparent")
        info.pack(side="left")
        self.size_lbl = ctk.CTkLabel(info, text="", font=F_MEASURE, text_color=INK, anchor="w")
        self.size_lbl.pack(anchor="w")
        self.detail_lbl = ctk.CTkLabel(info, text="", font=F_SMALL, text_color=MUTED, anchor="w")
        self.detail_lbl.pack(anchor="w")
        self.send_btn = _btn(foot, "Send to xTool", self._send, primary=True, width=170)
        self.send_btn.pack(side="right")
        self.send_btn.configure(state="disabled")
        _btn(foot, "Save SVG", self._save_svg, width=100).pack(side="right", padx=10)

        if TkinterDnD is not None:
            self.root.drop_target_register(DND_FILES)
            self.root.dnd_bind("<<Drop>>", self._on_drop)

    def _build_side(self, side):
        _section(side, "Profile")
        self.profile_var = tk.StringVar()
        self.profile_box = ctk.CTkOptionMenu(
            side, variable=self.profile_var, values=["—"], command=self._apply_profile, font=F_BODY,
            dropdown_font=F_BODY, fg_color="white", button_color="white", button_hover_color="#EEF1F3",
            text_color=INK, dropdown_fg_color="white", dropdown_text_color=INK,
            dropdown_hover_color="#E8EEF5", corner_radius=8, height=34)
        self.profile_box.pack(fill="x", padx=18)
        row = ctk.CTkFrame(side, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(8, 0))
        _btn(row, "Save", self._save_profile, width=70).pack(side="left")
        _btn(row, "Save as new", lambda: self._save_profile(new=True), width=110).pack(side="left", padx=6)
        _btn(row, "Delete", self._delete_profile, width=70).pack(side="left")
        ctk.CTkLabel(side, text="Pick this profile automatically when the file name contains",
                     font=F_SMALL, text_color=MUTED, anchor="w", justify="left", wraplength=270).pack(
            fill="x", padx=18, pady=(12, 4))
        self.match_var = tk.StringVar()
        ctk.CTkEntry(side, textvariable=self.match_var, font=F_BODY, placeholder_text="e.g. ABC-100",
                     fg_color="white", border_color=LINE, corner_radius=8, height=32).pack(fill="x", padx=18)

        _section(side, "Etch these layers")
        self.layer_frame = ctk.CTkScrollableFrame(side, fg_color="transparent", height=84)
        self.layer_frame.pack(fill="x", padx=8)
        ctk.CTkLabel(self.layer_frame, text="Open a drawing to see its layers.", font=F_SMALL,
                     text_color=MUTED, anchor="w").pack(fill="x", padx=10)

        _section(side, "Placement")
        r = ctk.CTkFrame(side, fg_color="transparent")
        r.pack(fill="x", padx=18)
        ctk.CTkLabel(r, text="Drawing units", font=F_BODY, text_color=INK).pack(side="left")
        self.units_var = tk.StringVar(value="in")
        ctk.CTkSegmentedButton(r, values=["in", "mm"], variable=self.units_var, command=lambda v: self._redraw(),
                               font=F_SMALL, selected_color=ANODIZE, selected_hover_color=ANODIZE_DK,
                               unselected_color="white", unselected_hover_color="#EEF1F3",
                               text_color=INK, corner_radius=8, height=28).pack(side="right")
        r2 = ctk.CTkFrame(side, fg_color="transparent")
        r2.pack(fill="x", padx=18, pady=(10, 0))
        ctk.CTkLabel(r2, text="Nudge etch (mm)", font=F_BODY, text_color=INK).pack(side="left")
        self.nx_var, self.ny_var = tk.StringVar(value="0"), tk.StringVar(value="0")
        for lbl, var in (("Y", self.ny_var), ("X", self.nx_var)):
            e = ctk.CTkEntry(r2, textvariable=var, width=52, font=F_BODY, justify="right",
                             fg_color="white", border_color=LINE, corner_radius=8, height=28)
            e.pack(side="right")
            e.bind("<KeyRelease>", lambda ev: self._redraw())
            ctk.CTkLabel(r2, text=lbl, font=F_SMALL, text_color=MUTED).pack(side="right", padx=(8, 4))
        ctk.CTkLabel(side, text="Positive moves the etch right and down.", font=F_SMALL,
                     text_color=MUTED, anchor="w").pack(fill="x", padx=18)
        self.guide_var = tk.BooleanVar(value=True)
        ctk.CTkSwitch(side, text="Alignment guide (never burned)", variable=self.guide_var,
                      command=self._redraw, font=F_SMALL, text_color=INK, progress_color=ANODIZE,
                      switch_width=36, switch_height=18).pack(fill="x", padx=18, pady=(12, 18))

    # ---------- files ----------
    def _on_drop(self, event):
        files = self.root.tk.splitlist(event.data)
        if files:
            self.open_file(files[0])

    def _browse(self):
        f = filedialog.askopenfilename(filetypes=[("Drawings", "*.dwg *.dxf"), ("All files", "*.*")])
        if f:
            self.open_file(f)

    def open_file(self, name: str):
        path = Path(name)
        if path.suffix.lower() not in (".dwg", ".dxf") or not path.is_file():
            messagebox.showerror(APP, f"{path.name} is not a .dwg or .dxf file. Open a nameplate drawing.")
            return
        self.file_lbl.configure(text=f"Reading {path.name}…", text_color=MUTED)
        self._set_note("")
        self.send_btn.configure(state="disabled")

        def work():
            try:
                dxf = None
                if path.suffix.lower() == ".dwg":
                    reader = convert.find_converter(self.cfg.converter_path)
                    if not reader:
                        raise convert.ConvertError(
                            "The DWG reader (LibreDWG dwg2dxf.exe) is missing. Set its location in Settings. "
                            "DXF files open without it.")
                    dxf = convert.dwg_to_dxf(path, reader)
                try:
                    d = render.load(path, dxf_path=dxf)
                finally:
                    if dxf:  # remove the temp conversion folder
                        shutil.rmtree(dxf.parent.parent, ignore_errors=True)
                self.root.after(0, lambda: self._loaded(d))
            except Exception as exc:  # show any failure to the user
                msg = str(exc)
                self.root.after(0, lambda: self._load_failed(path, msg))

        threading.Thread(target=work, daemon=True).start()

    def _load_failed(self, path: Path, msg: str):
        self.file_lbl.configure(text=f"Couldn't open {path.name}", text_color="#A3271F")
        messagebox.showerror(APP, f"Couldn't open {path.name}.\n\n{msg}")

    def _loaded(self, d: render.Drawing):
        self.drawing = d
        self.file_lbl.configure(text=d.path.name, text_color=INK)
        for w in self.layer_frame.winfo_children():
            w.destroy()
        self.layer_vars = {}
        for name in d.layers:
            v = tk.BooleanVar(value=False)
            self.layer_vars[name] = v
            row = ctk.CTkFrame(self.layer_frame, fg_color="transparent")
            row.pack(fill="x", pady=3)
            ctk.CTkSwitch(row, text=name, variable=v, command=self._redraw, font=F_BODY, text_color=INK,
                          progress_color=ANODIZE, switch_width=36, switch_height=18).pack(side="left", padx=10)
            n = d.layer_counts.get(name, 0)
            ctk.CTkLabel(row, text=f"{n} item{'s' if n != 1 else ''}", font=F_SMALL,
                         text_color=MUTED).pack(side="right", padx=10)
        prof = self.cfg.match_profile(d.path.name) or self.cfg.profile(self.profile_var.get())
        if prof:
            self.profile_var.set(prof.name)
            self._apply_profile(prof.name)
        if d.units:
            self.units_var.set(d.units if d.units in ("in", "mm") else "mm")
        warn = []
        if d.missing_fonts:
            names = " and ".join(d.missing_fonts) if len(d.missing_fonts) < 3 else ", ".join(d.missing_fonts)
            many = len(d.missing_fonts) > 1
            warn.append(f"The CAD font{'s' if many else ''} {names} {'aren' if many else 'isn'}'t on this PC, so a "
                        "close substitute is used. Sizes and positions are exact. Add the font folder in Settings "
                        "for an exact match.")
        if not d.units:
            warn.append(f"The drawing has no units set, so it's read as {self.units_var.get()}. "
                        "Check the plate size below.")
        self._set_note("\n".join(warn))
        self.send_btn.configure(state="normal")
        self._redraw()

    def _set_note(self, text: str, ok: bool = False):
        if not text:
            self.note.pack_forget()
            return
        self.note.configure(text=text, text_color="#1E5E2E" if ok else NOTE_FG,
                            fg_color="#DCEFE0" if ok else NOTE_BG)
        self.note.pack(fill="x", pady=(10, 0), ipadx=10, ipady=6, before=self.foot)

    # ---------- profiles ----------
    def _refresh_profiles(self):
        names = [p.name for p in self.cfg.profiles] or ["—"]
        self.profile_box.configure(values=names)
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
            self.units_var.set(p.units if p.units in ("in", "mm") else "in")
        self.guide_var.set(p.guide)
        self.match_var.set(p.match)
        self.nx_var.set(f"{p.nudge_x:g}")
        self.ny_var.set(f"{p.nudge_y:g}")
        self.cfg.last_profile = name
        settings.save(self.cfg)
        self._redraw()

    def _nudge(self) -> tuple[float, float]:
        def num(v):
            try:
                return float(v.get())
            except ValueError:
                return 0.0
        return num(self.nx_var), num(self.ny_var)

    def _current_profile(self, name: str) -> settings.Profile:
        old = self.cfg.profile(name)
        layers = [l for l, v in self.layer_vars.items() if v.get()]
        if old and not self.layer_vars:
            layers = old.layers
        nx, ny = self._nudge()
        return settings.Profile(name=name, layers=layers, units=self.units_var.get(),
                                guide=self.guide_var.get(), match=self.match_var.get().strip(),
                                nudge_x=nx, nudge_y=ny)

    def _save_profile(self, new: bool = False):
        name = self.profile_var.get()
        if new or not name or name == "—":
            dlg = ctk.CTkInputDialog(title="Save profile", text="Name this profile (e.g. ABC-100 nameplate)")
            name = (dlg.get_input() or "").strip()
            if not name:
                return
        self.cfg.upsert(self._current_profile(name))
        self.cfg.last_profile = name
        settings.save(self.cfg)
        self._refresh_profiles()
        self.profile_var.set(name)
        self._set_note(f"Saved profile “{name}”.", ok=True)
        self.root.after(2500, lambda: self._set_note(""))

    def _delete_profile(self):
        name = self.profile_var.get()
        if name and name != "—" and messagebox.askyesno(APP, f"Delete the profile “{name}”?"):
            self.cfg.delete(name)
            self.cfg.last_profile = ""
            settings.save(self.cfg)
            self.profile_var.set("—")
            self._refresh_profiles()

    # ---------- preview: the plate ----------
    def _kept(self) -> set[str]:
        return {l for l, v in self.layer_vars.items() if v.get()}

    def _redraw(self):
        c = self.canvas
        c.delete("all")
        cw, ch = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        d = self.drawing
        if not d:
            s = min(cw, ch) * 0.62
            x0, y0 = (cw - s) / 2, (ch - s) / 2 - 10
            c.create_rectangle(x0, y0, x0 + s, y0 + s, outline="#9AA5AE", dash=(6, 5), width=2)
            c.create_text(cw / 2, y0 + s / 2 - 12, text="Drop a nameplate drawing here",
                          font=("Bahnschrift SemiBold", 16), fill=INK)
            c.create_text(cw / 2, y0 + s / 2 + 16, text=".dwg or .dxf, or click to browse",
                          font=F_SMALL, fill=MUTED)
            self.size_lbl.configure(text="")
            self.detail_lbl.configure(text="")
            return
        units = self.units_var.get()
        kept = self._kept()
        shapes, (pw, ph) = d.to_mm(units, set(d.layers))
        k = min((cw - 40) / pw, (ch - 40) / ph)
        ox, oy = (cw - pw * k) / 2, (ch - ph * k) / 2
        # plate with a soft shadow
        for i, col in enumerate(("#D3D8DC", "#C7CDD2", "#B9C0C6")):
            c.create_rectangle(ox + 2 + i, oy + 4 + i, ox + pw * k + 2 + i, oy + ph * k + 4 + i,
                               fill=col, outline="")
        c.create_rectangle(ox, oy, ox + pw * k, oy + ph * k, fill=PLATE, outline="#0E1113")
        nx, ny = self._nudge()
        for keep_pass in (False, True):
            col = ETCH if keep_pass else PRINT
            sx, sy = (nx, ny) if keep_pass else (0.0, 0.0)
            for layer, filled, polys in shapes:
                if (layer in kept) != keep_pass:
                    continue
                for p in polys:
                    pts = [v for x, y in p for v in (ox + (x + sx) * k, oy + (y + sy) * k)]
                    if len(pts) < 4:
                        continue
                    if filled and len(p) > 2:
                        # outline only: tk can't punch holes (0, 6, 8 …) into filled polygons
                        c.create_polygon(pts, fill="", outline=col, width=1.4 if keep_pass else 1)
                    else:
                        c.create_line(pts, fill=col, width=1.4 if keep_pass else 1)
        if self.guide_var.get():
            c.create_rectangle(ox - 5, oy - 5, ox + pw * k + 5, oy + ph * k + 5, outline=ANODIZE, dash=(5, 4))
        n = sum(1 for s in d.shapes if s.layer in kept)
        self.size_lbl.configure(text=f"{pw:.2f} × {ph:.2f} mm")
        self.detail_lbl.configure(text=f"{pw / 25.4:.3f} × {ph / 25.4:.3f} in.   "
                                       f"{n} part{'s' if n != 1 else ''} to etch, shown bright.")

    # ---------- output ----------
    def _output(self, suffix: str) -> Path:
        d = self.drawing
        folder = Path(self.cfg.output_dir) if self.cfg.output_dir else d.path.parent
        return folder / f"{d.path.stem} - xTool{suffix}"

    def _shapes(self):
        kept = self._kept()
        if not kept:
            messagebox.showwarning(APP, "Nothing to etch. Switch on at least one layer.")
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
            messagebox.showerror(APP, f"Couldn't save {out.name}: {exc}")
            return
        self._set_note(f"Sent to xTool. Saved as {out.name}.", ok=True)
        if self.cfg.open_in_xtool:
            try:
                os.startfile(out)  # .xcs opens in xTool Creative Space
            except OSError as exc:
                messagebox.showerror(APP, f"Saved {out.name}, but xTool Creative Space didn't open: {exc}")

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
            self._set_note(f"Saved {Path(f).name}.", ok=True)

    def _settings(self):
        SettingsDialog(self.root, self.cfg, on_save=self._settings_saved)

    def _settings_saved(self):
        settings.save(self.cfg)
        render.use_font_folder(self.cfg.fonts_dir)
        if self.drawing:
            self.open_file(str(self.drawing.path))


class SettingsDialog(ctk.CTkToplevel):
    def __init__(self, master, cfg: settings.Settings, on_save):
        super().__init__(master)
        self.title("Settings")
        self.configure(fg_color=PANEL)
        self.cfg, self.on_save = cfg, on_save
        self.transient(master)
        self.geometry("680x400")
        self.resizable(True, False)
        frm = ctk.CTkFrame(self, fg_color="transparent")
        frm.pack(fill="both", expand=True, padx=20, pady=16)
        self.vars = {}
        rows = [
            ("converter_path", "DWG reader (dwg2dxf.exe)", "Leave blank to use the built-in LibreDWG.", "file"),
            ("fonts_dir", "CAD fonts folder", "Folder with the drawing's .shx fonts, e.g. DBOLD.shx.", "dir"),
            ("output_dir", "Save xTool files in", "Leave blank to save next to the drawing.", "dir"),
            ("template_xcs", "Laser model from an .xcs file", "Leave blank for the F1 Ultra.", "file"),
        ]
        for i, (key, label, hint, kind) in enumerate(rows):
            ctk.CTkLabel(frm, text=label, font=F_BODY, text_color=INK, anchor="w").grid(
                row=2 * i, column=0, columnspan=2, sticky="w", pady=(10 if i else 0, 2))
            v = tk.StringVar(value=getattr(cfg, key))
            self.vars[key] = v
            ctk.CTkEntry(frm, textvariable=v, font=F_SMALL, placeholder_text=hint, fg_color="white",
                         border_color=LINE, corner_radius=8, height=30).grid(row=2 * i + 1, column=0, sticky="we")
            _btn(frm, "Browse", lambda v=v, k=kind: self._pick(v, k), width=80).grid(
                row=2 * i + 1, column=1, padx=(8, 0))
        self.open_var = tk.BooleanVar(value=cfg.open_in_xtool)
        ctk.CTkSwitch(frm, text="Open in xTool Creative Space after saving", variable=self.open_var,
                      font=F_BODY, text_color=INK, progress_color=ANODIZE).grid(
            row=len(rows) * 2, column=0, columnspan=2, sticky="w", pady=(16, 0))
        b = ctk.CTkFrame(frm, fg_color="transparent")
        b.grid(row=len(rows) * 2 + 1, column=0, columnspan=2, sticky="e", pady=(16, 0))
        _btn(b, "Save settings", self._save, primary=True, width=130).pack(side="right")
        _btn(b, "Cancel", self.destroy, width=90).pack(side="right", padx=8)
        frm.columnconfigure(0, weight=1)
        self.after(50, self.grab_set)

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


if TkinterDnD is not None:
    class Root(ctk.CTk, TkinterDnD.DnDWrapper):
        def __init__(self):
            super().__init__()
            self.TkdndVersion = TkinterDnD._require(self)
else:
    Root = ctk.CTk


def main():
    initial = next((a for a in sys.argv[1:] if not a.startswith("-")), None)
    root = Root()
    App(root, initial)
    root.mainloop()


if __name__ == "__main__":
    main()
