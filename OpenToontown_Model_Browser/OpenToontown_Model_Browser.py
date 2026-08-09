#!/usr/bin/env python3
"""
OpenToontown Model Browser

A tiny Tkinter tool for browsing OpenToontown phase model files and opening them
in Panda3D's pview with the correct resources folder as the working directory.

No external Python packages required.
"""

import json
import os
import re
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

APP_NAME = "OpenToontown Model Browser"
CONFIG_FILE = "OpenToontown_Model_Browser.config.json"

DEFAULT_RESOURCES_DIR = r"B:\open-toontown-develop\resources"
DEFAULT_PVIEW_EXE = r"B:\Panda3D-1.11.0-x64\bin\pview.exe"

MODEL_EXTENSIONS = (".bam", ".egg", ".egg.pz")


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def config_path() -> Path:
    return app_dir() / CONFIG_FILE


def load_config() -> dict:
    defaults = {
        "resources_dir": DEFAULT_RESOURCES_DIR,
        "pview_exe": DEFAULT_PVIEW_EXE,
        "last_filter": "",
    }

    path = config_path()
    if not path.exists():
        return defaults

    try:
        with path.open("r", encoding="utf-8") as f:
            loaded = json.load(f)
        defaults.update({k: v for k, v in loaded.items() if isinstance(v, str)})
    except Exception:
        pass

    return defaults


def save_config(config: dict) -> None:
    try:
        with config_path().open("w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
    except Exception as exc:
        messagebox.showwarning("Config warning", f"Could not save config:\n{exc}")


def phase_sort_key(phase_name: str):
    match = re.match(r"phase_(\d+(?:\.\d+)?)$", phase_name.lower())
    if match:
        return (0, float(match.group(1)), phase_name.lower())
    return (1, 9999.0, phase_name.lower())


def natural_key(text: str):
    parts = re.split(r"(\d+)", text.lower())
    return [int(p) if p.isdigit() else p for p in parts]


def is_model_file(path: Path) -> bool:
    name = path.name.lower()
    return any(name.endswith(ext) for ext in MODEL_EXTENSIONS)


class ModelBrowser(tk.Tk):
    def __init__(self):
        super().__init__()

        self.title(APP_NAME)
        self.geometry("1120x720")
        self.minsize(860, 520)

        self.config_data = load_config()
        self.all_models = []
        self.filtered_models = []

        self.resources_var = tk.StringVar(value=self.config_data["resources_dir"])
        self.pview_var = tk.StringVar(value=self.config_data["pview_exe"])
        self.search_var = tk.StringVar(value=self.config_data.get("last_filter", ""))
        self.status_var = tk.StringVar(value="Ready.")
        self.open_selected_var = tk.StringVar(value="Double-click a model, or select one and press Open.")

        self._build_ui()
        self._bind_events()

        self.after(100, self.scan_models)

    def _build_ui(self):
        root = ttk.Frame(self, padding=10)
        root.pack(fill=tk.BOTH, expand=True)

        path_box = ttk.LabelFrame(root, text="Paths", padding=8)
        path_box.pack(fill=tk.X)

        ttk.Label(path_box, text="Resources folder:").grid(row=0, column=0, sticky=tk.W, padx=(0, 8), pady=3)
        resources_entry = ttk.Entry(path_box, textvariable=self.resources_var)
        resources_entry.grid(row=0, column=1, sticky=tk.EW, pady=3)
        ttk.Button(path_box, text="Browse...", command=self.choose_resources).grid(row=0, column=2, padx=(8, 0), pady=3)

        ttk.Label(path_box, text="pview.exe:").grid(row=1, column=0, sticky=tk.W, padx=(0, 8), pady=3)
        pview_entry = ttk.Entry(path_box, textvariable=self.pview_var)
        pview_entry.grid(row=1, column=1, sticky=tk.EW, pady=3)
        ttk.Button(path_box, text="Browse...", command=self.choose_pview).grid(row=1, column=2, padx=(8, 0), pady=3)

        path_box.columnconfigure(1, weight=1)

        toolbar = ttk.Frame(root)
        toolbar.pack(fill=tk.X, pady=(10, 6))

        ttk.Button(toolbar, text="Scan / Refresh", command=self.scan_models).pack(side=tk.LEFT)
        ttk.Button(toolbar, text="Open Selected", command=self.open_selected).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(toolbar, text="Open Folder", command=self.open_selected_folder).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(toolbar, text="Save Paths", command=self.save_paths).pack(side=tk.LEFT, padx=(8, 0))

        ttk.Label(toolbar, text="Search:").pack(side=tk.LEFT, padx=(24, 6))
        search_entry = ttk.Entry(toolbar, textvariable=self.search_var, width=36)
        search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)

        body = ttk.PanedWindow(root, orient=tk.HORIZONTAL)
        body.pack(fill=tk.BOTH, expand=True)

        left = ttk.LabelFrame(body, text="Phases / folders", padding=6)
        right = ttk.LabelFrame(body, text="Models", padding=6)
        body.add(left, weight=1)
        body.add(right, weight=4)

        self.folder_tree = ttk.Treeview(left, columns=("count",), show="tree headings", selectmode="browse")
        self.folder_tree.heading("#0", text="Folder")
        self.folder_tree.heading("count", text="Models")
        self.folder_tree.column("#0", width=260, stretch=True)
        self.folder_tree.column("count", width=70, anchor=tk.CENTER, stretch=False)

        folder_scroll = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self.folder_tree.yview)
        self.folder_tree.configure(yscrollcommand=folder_scroll.set)
        self.folder_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        folder_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        columns = ("phase", "folder", "file", "type", "relative")
        self.model_tree = ttk.Treeview(right, columns=columns, show="headings", selectmode="extended")
        self.model_tree.heading("phase", text="Phase", command=lambda: self.sort_models("phase"))
        self.model_tree.heading("folder", text="Folder", command=lambda: self.sort_models("folder"))
        self.model_tree.heading("file", text="File", command=lambda: self.sort_models("file"))
        self.model_tree.heading("type", text="Type", command=lambda: self.sort_models("type"))
        self.model_tree.heading("relative", text="Relative path", command=lambda: self.sort_models("relative"))

        self.model_tree.column("phase", width=90, anchor=tk.W, stretch=False)
        self.model_tree.column("folder", width=220, anchor=tk.W)
        self.model_tree.column("file", width=260, anchor=tk.W)
        self.model_tree.column("type", width=70, anchor=tk.CENTER, stretch=False)
        self.model_tree.column("relative", width=420, anchor=tk.W)

        model_scroll_y = ttk.Scrollbar(right, orient=tk.VERTICAL, command=self.model_tree.yview)
        model_scroll_x = ttk.Scrollbar(right, orient=tk.HORIZONTAL, command=self.model_tree.xview)
        self.model_tree.configure(yscrollcommand=model_scroll_y.set, xscrollcommand=model_scroll_x.set)

        self.model_tree.grid(row=0, column=0, sticky="nsew")
        model_scroll_y.grid(row=0, column=1, sticky="ns")
        model_scroll_x.grid(row=1, column=0, sticky="ew")
        right.rowconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)

        info = ttk.Frame(root)
        info.pack(fill=tk.X, pady=(8, 0))
        ttk.Label(info, textvariable=self.open_selected_var).pack(side=tk.LEFT)
        ttk.Label(info, textvariable=self.status_var).pack(side=tk.RIGHT)

    def _bind_events(self):
        self.search_var.trace_add("write", lambda *_: self.apply_filter())
        self.model_tree.bind("<Double-1>", lambda _event: self.open_selected())
        self.model_tree.bind("<Return>", lambda _event: self.open_selected())
        self.folder_tree.bind("<<TreeviewSelect>>", lambda _event: self.apply_filter())
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def choose_resources(self):
        start = self.resources_var.get() or DEFAULT_RESOURCES_DIR
        folder = filedialog.askdirectory(title="Choose OpenToontown resources folder", initialdir=start if os.path.isdir(start) else None)
        if folder:
            self.resources_var.set(folder)
            self.scan_models()

    def choose_pview(self):
        start = self.pview_var.get() or DEFAULT_PVIEW_EXE
        file_path = filedialog.askopenfilename(
            title="Choose pview.exe",
            initialdir=str(Path(start).parent) if Path(start).parent.exists() else None,
            filetypes=[("pview.exe", "pview.exe"), ("Executables", "*.exe"), ("All files", "*.*")]
        )
        if file_path:
            self.pview_var.set(file_path)

    def save_paths(self):
        self.config_data["resources_dir"] = self.resources_var.get().strip()
        self.config_data["pview_exe"] = self.pview_var.get().strip()
        self.config_data["last_filter"] = self.search_var.get()
        save_config(self.config_data)
        self.status_var.set("Saved paths.")

    def scan_models(self):
        resources = Path(self.resources_var.get().strip())
        if not resources.exists():
            self.all_models = []
            self.filtered_models = []
            self.populate_models()
            self.populate_folders()
            self.status_var.set("Resources folder not found.")
            messagebox.showerror(
                "Resources folder not found",
                f"Could not find:\n{resources}\n\nSet this to the folder that contains phase_3, phase_3.5, phase_4, etc."
            )
            return

        phase_dirs = [p for p in resources.iterdir() if p.is_dir() and p.name.lower().startswith("phase_")]
        phase_dirs.sort(key=lambda p: phase_sort_key(p.name))

        models = []
        for phase_dir in phase_dirs:
            models_root = phase_dir / "models"
            if not models_root.exists():
                continue

            for path in models_root.rglob("*"):
                if not path.is_file() or not is_model_file(path):
                    continue

                rel = path.relative_to(resources)
                folder_rel = path.parent.relative_to(models_root)
                folder_text = "" if str(folder_rel) == "." else str(folder_rel).replace("\\", "/")
                ext = ".egg.pz" if path.name.lower().endswith(".egg.pz") else path.suffix.lower()

                models.append({
                    "phase": phase_dir.name,
                    "folder": folder_text,
                    "file": path.name,
                    "type": ext,
                    "relative": str(rel).replace("\\", "/"),
                    "absolute": str(path),
                })

        models.sort(key=lambda m: (phase_sort_key(m["phase"]), natural_key(m["folder"]), natural_key(m["file"])))
        self.all_models = models

        self.populate_folders()
        self.apply_filter()
        self.status_var.set(f"Scanned {len(self.all_models)} model files.")

    def populate_folders(self):
        self.folder_tree.delete(*self.folder_tree.get_children())

        counts = {}
        for m in self.all_models:
            phase = m["phase"]
            folder = m["folder"] or "(root)"
            counts.setdefault(phase, {"__count__": 0, "folders": {}})
            counts[phase]["__count__"] += 1
            counts[phase]["folders"][folder] = counts[phase]["folders"].get(folder, 0) + 1

        all_count = len(self.all_models)
        self.folder_tree.insert("", tk.END, iid="ALL", text="All phases", values=(all_count,), open=True)

        for phase in sorted(counts.keys(), key=phase_sort_key):
            phase_iid = f"PHASE::{phase}"
            self.folder_tree.insert("ALL", tk.END, iid=phase_iid, text=phase, values=(counts[phase]["__count__"],), open=False)
            for folder, count in sorted(counts[phase]["folders"].items(), key=lambda kv: natural_key(kv[0])):
                safe_folder = folder.replace("\\", "/")
                self.folder_tree.insert(phase_iid, tk.END, iid=f"FOLDER::{phase}::{safe_folder}", text=safe_folder, values=(count,))

        self.folder_tree.selection_set("ALL")

    def selected_folder_filter(self):
        selection = self.folder_tree.selection()
        if not selection:
            return None, None

        iid = selection[0]
        if iid == "ALL":
            return None, None

        if iid.startswith("PHASE::"):
            return iid.split("::", 1)[1], None

        if iid.startswith("FOLDER::"):
            _, phase, folder = iid.split("::", 2)
            if folder == "(root)":
                folder = ""
            return phase, folder

        return None, None

    def apply_filter(self):
        search = self.search_var.get().strip().lower()
        phase_filter, folder_filter = self.selected_folder_filter()

        filtered = []
        for m in self.all_models:
            if phase_filter and m["phase"] != phase_filter:
                continue
            if folder_filter is not None and m["folder"] != folder_filter:
                continue

            haystack = " ".join([m["phase"], m["folder"], m["file"], m["relative"]]).lower()
            if search and search not in haystack:
                continue

            filtered.append(m)

        self.filtered_models = filtered
        self.populate_models()
        self.status_var.set(f"Showing {len(filtered)} of {len(self.all_models)} models.")

    def populate_models(self):
        self.model_tree.delete(*self.model_tree.get_children())

        for index, m in enumerate(self.filtered_models):
            self.model_tree.insert(
                "",
                tk.END,
                iid=str(index),
                values=(m["phase"], m["folder"], m["file"], m["type"], m["relative"])
            )

    def sort_models(self, column):
        if column == "phase":
            self.filtered_models.sort(key=lambda m: (phase_sort_key(m["phase"]), natural_key(m["folder"]), natural_key(m["file"])))
        else:
            self.filtered_models.sort(key=lambda m: natural_key(m[column]))
        self.populate_models()

    def get_selected_model(self):
        selection = self.model_tree.selection()
        if not selection:
            return None
        try:
            index = int(selection[0])
            return self.filtered_models[index]
        except Exception:
            return None

    def build_pview_environment(self, pview: Path):
        # Keep Panda3D's normal Config.prc behavior intact.
        # Do NOT set PANDA_PRC_PATH here; setting it to the resources folder can hide Panda's
        # real Config.prc and cause: "No graphics pipe is available!"
        env = os.environ.copy()

        pview_bin = str(pview.parent)
        current_path = env.get("PATH", "")
        if pview_bin.lower() not in current_path.lower():
            env["PATH"] = pview_bin + os.pathsep + current_path

        return env

    def open_selected(self):
        model = self.get_selected_model()
        if not model:
            messagebox.showinfo("No model selected", "Select a model first.")
            return

        resources = Path(self.resources_var.get().strip())
        pview = Path(self.pview_var.get().strip())

        if not resources.exists():
            messagebox.showerror("Resources folder missing", f"Could not find:\n{resources}")
            return

        if not pview.exists():
            messagebox.showerror("pview.exe missing", f"Could not find:\n{pview}\n\nUse Browse to select your Panda3D pview.exe.")
            return

        # Important:
        # - cwd is the resources folder, which contains phase_3, phase_3.5, phase_4, etc.
        # - model_arg is relative to that resources folder.
        # This lets texture references such as phase_4/maps/example.png resolve cleanly.
        model_arg = model["relative"]

        try:
            subprocess.Popen(
                [str(pview), model_arg],
                cwd=str(resources),
                env=self.build_pview_environment(pview),
                shell=False
            )
            self.status_var.set(f"Opened {model['file']}")
        except Exception as exc:
            messagebox.showerror("Could not open model", f"Failed to open:\n{model_arg}\n\n{exc}")

    def open_selected_folder(self):
        model = self.get_selected_model()
        if not model:
            messagebox.showinfo("No model selected", "Select a model first.")
            return

        folder = Path(model["absolute"]).parent
        if folder.exists():
            os.startfile(str(folder))

    def on_close(self):
        self.config_data["resources_dir"] = self.resources_var.get().strip()
        self.config_data["pview_exe"] = self.pview_var.get().strip()
        self.config_data["last_filter"] = self.search_var.get()
        save_config(self.config_data)
        self.destroy()


if __name__ == "__main__":
    app = ModelBrowser()
    app.mainloop()
