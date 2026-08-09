from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from texture_tools import find_texture_for_bam, image_size, load_config, save_json


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Toontown UV Painter Helper')
        self.geometry('820x440')
        self.minsize(760, 420)
        self.cfg_path = HERE / 'config.json'
        self.cfg = load_config(self.cfg_path)

        self.bam_var = tk.StringVar(value=self.cfg.get('default_bam', ''))
        self.tex_var = tk.StringVar(value=self.cfg.get('default_texture', ''))
        self.root_var = tk.StringVar(value=self.cfg.get('resource_root', ''))
        self.status_var = tk.StringVar(value='Pick a BAM, then click Auto Find Texture or Start UV Painter.')
        self.flip_v_var = tk.BooleanVar(value=bool(self.cfg.get('flip_v', True)))
        self.launch_pdn_var = tk.BooleanVar(value=bool(self.cfg.get('auto_launch_paintdotnet', True)))
        self.launch_preview_var = tk.BooleanVar(value=bool(self.cfg.get('auto_launch_preview', True)))
        self.open_mode_var = tk.StringVar(value=self.cfg.get('paintdotnet_open_mode', 'layered_psd'))
        # Keep a reference so the preview log file handle is not garbage collected.
        self._preview_log = None

        self._build_ui()

    def _build_ui(self):
        pad = {'padx': 10, 'pady': 6}

        frm = ttk.Frame(self)
        frm.pack(fill='both', expand=True, padx=10, pady=10)
        frm.columnconfigure(1, weight=1)

        ttk.Label(frm, text='Toontown resource root').grid(row=0, column=0, sticky='w', **pad)
        ttk.Entry(frm, textvariable=self.root_var).grid(row=0, column=1, sticky='ew', **pad)
        ttk.Button(frm, text='Browse...', command=self.pick_root).grid(row=0, column=2, sticky='ew', **pad)

        ttk.Label(frm, text='BAM model').grid(row=1, column=0, sticky='w', **pad)
        ttk.Entry(frm, textvariable=self.bam_var).grid(row=1, column=1, sticky='ew', **pad)
        ttk.Button(frm, text='Browse...', command=self.pick_bam).grid(row=1, column=2, sticky='ew', **pad)

        ttk.Label(frm, text='Texture PNG').grid(row=2, column=0, sticky='w', **pad)
        ttk.Entry(frm, textvariable=self.tex_var).grid(row=2, column=1, sticky='ew', **pad)
        tex_buttons = ttk.Frame(frm)
        tex_buttons.grid(row=2, column=2, sticky='ew', **pad)
        ttk.Button(tex_buttons, text='Auto Find', command=self.auto_find_texture).pack(side='left', expand=True, fill='x')
        ttk.Button(tex_buttons, text='Browse...', command=self.pick_texture).pack(side='left', expand=True, fill='x', padx=(6, 0))

        opts = ttk.LabelFrame(frm, text='Options')
        opts.grid(row=3, column=0, columnspan=3, sticky='ew', padx=10, pady=(14, 8))
        ttk.Checkbutton(opts, text='Flip V for Paint.NET-style overlay', variable=self.flip_v_var).pack(side='left', padx=10, pady=8)
        ttk.Checkbutton(opts, text='Open texture in Paint.NET', variable=self.launch_pdn_var).pack(side='left', padx=10, pady=8)
        ttk.Checkbutton(opts, text='Launch live Panda3D preview', variable=self.launch_preview_var).pack(side='left', padx=10, pady=8)
        ttk.Label(opts, text='Open as:').pack(side='left', padx=(10, 4), pady=8)
        ttk.Combobox(
            opts,
            textvariable=self.open_mode_var,
            state='readonly',
            width=13,
            values=['layered_psd', 'combined_png', 'two_tabs'],
        ).pack(side='left', padx=(0, 10), pady=8)

        actions = ttk.Frame(frm)
        actions.grid(row=4, column=0, columnspan=3, sticky='ew', padx=10, pady=10)
        ttk.Button(actions, text='Start UV Painter', command=self.start).pack(side='left', padx=(0, 8))
        ttk.Button(actions, text='Generate Overlay Only', command=lambda: self.start(open_pdn=False, preview=False)).pack(side='left', padx=8)
        ttk.Button(actions, text='Save These As Defaults', command=self.save_defaults).pack(side='left', padx=8)
        ttk.Button(actions, text='Quit', command=self.destroy).pack(side='right')

        help_box = tk.Text(frm, height=9, wrap='word')
        help_box.grid(row=5, column=0, columnspan=3, sticky='nsew', padx=10, pady=10)
        frm.rowconfigure(5, weight=1)
        help_box.insert('1.0',
            'Workflow:\n'
            '1. Pick a .bam model.\n'
            '2. Auto Find Texture tries embedded BAM paths first, then Toontown phase_*/maps name guesses.\n'
            '3. Start UV Painter generates a transparent *.uv_overlay.png next to your texture.\n'
            '4. Paint.NET opens the real texture. Use Layers -> Import From File... to add the UV overlay.\n'
            '5. Keep the Panda3D preview open, paint, then Ctrl+S in Paint.NET. The preview reloads automatically.\n\n'
            'Tip: hide/delete the UV overlay layer before saving your final in-game texture.\n'
        )
        help_box.configure(state='disabled')

        status = ttk.Label(self, textvariable=self.status_var, relief='sunken', anchor='w')
        status.pack(fill='x', side='bottom')

    def pick_root(self):
        path = filedialog.askdirectory(title='Select Toontown resources folder', initialdir=self.root_var.get() or 'B:/')
        if path:
            self.root_var.set(path)

    def pick_bam(self):
        initial = self.bam_var.get() or self.root_var.get() or 'B:/'
        path = filedialog.askopenfilename(
            title='Select BAM model',
            initialdir=str(Path(initial).parent if initial else Path('B:/')),
            filetypes=[('Panda3D BAM models', '*.bam'), ('All files', '*.*')]
        )
        if path:
            self.bam_var.set(path)
            self.auto_find_texture(silent=True)

    def pick_texture(self):
        initial = self.tex_var.get() or str(Path(self.root_var.get()) / 'phase_5' / 'maps')
        path = filedialog.askopenfilename(
            title='Select texture image',
            initialdir=str(Path(initial).parent if initial else Path('B:/')),
            filetypes=[('Texture images', '*.png;*.jpg;*.jpeg;*.rgb;*.tga;*.bmp'), ('All files', '*.*')]
        )
        if path:
            self.tex_var.set(path)

    def auto_find_texture(self, silent=False):
        bam = self.bam_var.get().strip()
        root = self.root_var.get().strip()
        if not bam or not Path(bam).exists():
            if not silent:
                messagebox.showerror('Missing BAM', 'Pick a valid .bam first.')
            return None
        if not root or not Path(root).exists():
            if not silent:
                messagebox.showerror('Missing resources root', 'Pick your Toontown resources folder first.')
            return None

        best, candidates = find_texture_for_bam(bam, root, self.cfg.get('default_maps_dirs', []), self.cfg.get('known_texture_aliases', {}))
        if best:
            self.tex_var.set(best)
            self.status_var.set(f'Found texture: {best}')
            if not silent and len(candidates) > 1:
                messagebox.showinfo('Texture found', 'Using first candidate:\n\n' + best + '\n\nOther candidates:\n' + '\n'.join(candidates[1:6]))
            return best
        else:
            self.status_var.set('No texture auto-detected. Pick the texture manually.')
            if not silent:
                messagebox.showwarning('No texture found', 'I could not auto-detect a texture for this BAM. Pick the texture PNG manually.')
            return None

    def save_defaults(self):
        self.cfg['resource_root'] = self.root_var.get().strip()
        self.cfg['default_bam'] = self.bam_var.get().strip()
        self.cfg['default_texture'] = self.tex_var.get().strip()
        self.cfg['flip_v'] = bool(self.flip_v_var.get())
        self.cfg['auto_launch_paintdotnet'] = bool(self.launch_pdn_var.get())
        self.cfg['auto_launch_preview'] = bool(self.launch_preview_var.get())
        self.cfg['paintdotnet_open_mode'] = self.open_mode_var.get()
        save_json(self.cfg_path, self.cfg)
        self.status_var.set('Defaults saved to Helper/config.json')

    def _validate(self) -> tuple[str, str, str] | None:
        bam = self.bam_var.get().strip()
        tex = self.tex_var.get().strip()
        root = self.root_var.get().strip()
        if not Path(root).exists():
            messagebox.showerror('Missing resources root', f'This resources root does not exist:\n{root}')
            return None
        if not Path(bam).exists():
            messagebox.showerror('Missing BAM', f'This BAM does not exist:\n{bam}')
            return None
        if not Path(tex).exists():
            messagebox.showerror('Missing texture', f'This texture does not exist:\n{tex}')
            return None
        try:
            image_size(tex)
        except Exception as e:
            messagebox.showerror('Texture problem', str(e))
            return None
        return bam, tex, root

    def start(self, open_pdn=None, preview=None):
        valid = self._validate()
        if valid is None:
            return
        bam, tex, root = valid
        tex_path = Path(tex)
        overlay = str(tex_path.with_name(tex_path.stem + '.uv_overlay.png'))
        combined = str(tex_path.with_name(tex_path.stem + '.uv_combined.png'))
        psd = str(tex_path.with_name(tex_path.stem + '.uv_painter.psd'))
        session_path = str(tex_path.with_name(tex_path.stem + '.uv_painter_session.json'))

        flip = 'true' if self.flip_v_var.get() else 'false'
        cmd = [
            sys.executable,
            str(HERE / 'uv_extract.py'),
            '--bam', bam,
            '--texture', tex,
            '--resource-root', root,
            '--out', overlay,
            '--config', str(self.cfg_path),
            '--flip-v', flip,
        ]
        self.status_var.set('Generating UV overlay...')
        self.update_idletasks()
        try:
            proc = subprocess.run(cmd, text=True, capture_output=True)
        except Exception as e:
            messagebox.showerror('UV extraction failed', f'Could not run uv_extract.py:\n{e}')
            return
        if proc.returncode != 0:
            messagebox.showerror('UV extraction failed', proc.stderr or proc.stdout or 'Unknown error')
            self.status_var.set('UV extraction failed.')
            return

        session = {
            'bam': bam,
            'texture': tex,
            'overlay': overlay,
            'resource_root': root,
            'paintdotnet_exe': self.cfg.get('paintdotnet_exe'),
            'panda_python': self.cfg.get('panda_python'),
        }
        save_json(session_path, session)
        self.status_var.set(f'Overlay written: {overlay}')

        should_open_pdn = self.launch_pdn_var.get() if open_pdn is None else open_pdn
        should_preview = self.launch_preview_var.get() if preview is None else preview

        mode = self.open_mode_var.get() or 'layered_psd'
        opened = None
        if should_open_pdn:
            opened = self.open_paintdotnet(tex, overlay, combined, psd, mode)

        if should_preview:
            self.open_preview(bam, tex, root)

        if opened == 'two_tabs':
            hint = (
                'Paint.NET opened TWO tabs (texture + overlay).\n'
                'Use Layers -> Import From File... to stack the *.uv_overlay.png on the texture.'
            )
        elif opened == 'combined_png':
            hint = 'Paint.NET opened the combined image (UV baked onto the texture) in one tab.'
        elif opened == 'layered_psd':
            hint = (
                'Paint.NET opened one tab with two layers:\n'
                '  - "Texture" (bottom) -- paint here\n'
                '  - "UV Overlay" (top) -- your guide; hide it before exporting the final texture.'
            )
        else:
            hint = 'Paint.NET did not open automatically. Open the texture or PSD manually.'

        messagebox.showinfo(
            'UV Painter ready',
            f'{hint}\n\n'
            'Paint the texture, press Ctrl+S, and the Panda3D preview reloads it live.\n\n'
            'If the preview window does not appear, check:\n'
            f'{HERE / "preview_console.log"}'
        )

    def open_paintdotnet(self, texture: str, overlay: str, combined: str, psd: str, mode: str) -> str:
        """Open the chosen single-document file in Paint.NET. Returns the mode actually used."""
        pdn = self.cfg.get('paintdotnet_exe') or 'C:/Program Files/Paint.NET/PaintDotNet.exe'

        # Resolve which file(s) to open, with graceful fallback if a file is missing.
        if mode == 'combined_png' and Path(combined).exists():
            targets, used = [combined], 'combined_png'
        elif mode == 'two_tabs':
            targets, used = [texture, overlay], 'two_tabs'
        elif mode == 'layered_psd' and Path(psd).exists():
            targets, used = [psd], 'layered_psd'
        elif Path(psd).exists():
            targets, used = [psd], 'layered_psd'
        elif Path(combined).exists():
            targets, used = [combined], 'combined_png'
        else:
            targets, used = [texture, overlay], 'two_tabs'

        try:
            if Path(pdn).exists():
                for t in targets:
                    subprocess.Popen([pdn, t])
            else:
                os.startfile(targets[0])  # type: ignore[attr-defined]
        except Exception as e:
            messagebox.showwarning('Paint.NET launch warning', f'Could not launch Paint.NET automatically:\n{e}')
        return used

    def open_preview(self, bam: str, texture: str, root: str):
        py = self.cfg.get('panda_python') or sys.executable
        # Normalize to an OS-native path; CreateProcess dislikes forward slashes in the exe.
        py = os.path.normpath(py)
        if not Path(py).exists():
            py = sys.executable
        cmd = [
            py,
            str(HERE / 'preview_live.py'),
            '--bam', bam,
            '--texture', texture,
            '--resource-root', root,
            '--config', str(self.cfg_path),
        ]
        # Capture the preview's stdout+stderr so a crash is diagnosable instead of
        # vanishing when its console window closes.
        try:
            self._preview_log = open(HERE / 'preview_console.log', 'w', encoding='utf-8')
            subprocess.Popen(cmd, stdout=self._preview_log, stderr=subprocess.STDOUT)
        except Exception as e:
            messagebox.showwarning('Preview launch warning', f'Could not launch Panda3D preview:\n{e}')


def main() -> int:
    app = App()
    app.mainloop()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
