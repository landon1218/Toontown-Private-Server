from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from texture_tools import load_config


def configure_panda(resource_root: str):
    from panda3d.core import Filename, getModelPath, loadPrcFileData
    loadPrcFileData('', 'window-title Toontown BAM Texture Preview - Ctrl+S in Paint.NET to reload')
    loadPrcFileData('', 'textures-power-2 none')
    loadPrcFileData('', 'sync-video false')
    loadPrcFileData('', 'show-frame-rate-meter true')
    loadPrcFileData('', 'audio-library-name null')
    mp = getModelPath()
    root = Path(resource_root)
    for p in (root, root / 'phase_5', root / 'phase_4', root / 'phase_3.5', root / 'phase_3'):
        mp.appendDirectory(Filename.fromOsSpecific(str(p)))


class BamPreviewApp:
    def __init__(self, bam_path: str, texture_path: str, resource_root: str, reload_seconds: float):
        configure_panda(resource_root)
        from direct.showbase.ShowBase import ShowBase
        from panda3d.core import AmbientLight, DirectionalLight, Filename, TexturePool, TransparencyAttrib, Vec3, Vec4

        self.ShowBase = ShowBase
        self.Filename = Filename
        self.TexturePool = TexturePool
        self.TransparencyAttrib = TransparencyAttrib
        self.Vec3 = Vec3
        self.Vec4 = Vec4

        self.base = ShowBase()
        # ShowBase enables a trackball mouse camera by default, which overrides any
        # camera.setPos we do -> the model ends up off-screen. Disable it so our
        # framing sticks; we provide our own spin + wheel-zoom instead.
        self.base.disableMouse()
        self.bam_path = bam_path
        self.texture_path = texture_path
        self.reload_seconds = reload_seconds
        self.last_mtime = 0.0
        self.current_texture = None
        self.spin_enabled = True

        self.model = self.base.loader.loadModel(Filename.fromOsSpecific(bam_path))
        if self.model is None or self.model.isEmpty():
            raise RuntimeError(
                f'Panda3D loaded no geometry from the BAM (empty node): {bam_path}'
            )
        # Spin around the model's geometric center by parenting it under a pivot
        # at the origin; setH on the model itself would orbit, not rotate in place.
        self.pivot = self.base.render.attachNewNode('uvp_pivot')
        self.model.reparentTo(self.pivot)
        self.model.setTransparency(TransparencyAttrib.MAlpha)
        self.model.setTwoSided(True)

        # Simple neutral lighting so props don't preview black.
        alight = AmbientLight('uvp_ambient')
        alight.setColor(Vec4(0.65, 0.65, 0.65, 1))
        alnp = self.base.render.attachNewNode(alight)
        self.base.render.setLight(alnp)

        dlight = DirectionalLight('uvp_key')
        dlight.setColor(Vec4(0.9, 0.9, 0.9, 1))
        dlnp = self.base.render.attachNewNode(dlight)
        dlnp.setHpr(35, -55, 0)
        self.base.render.setLight(dlnp)

        self.center_and_camera()
        self.apply_texture(force=True)

        self.base.accept('r', self.apply_texture, [True])
        self.base.accept('escape', sys.exit, [0])
        self.base.accept('space', self.toggle_spin)
        self.base.accept('wheel_up', self.zoom, [0.9])
        self.base.accept('wheel_down', self.zoom, [1.1])
        self.base.taskMgr.add(self.watch_texture_task, 'watch-texture-file')
        self.base.taskMgr.add(self.spin_task, 'slow-spin-model')
        print('[UV Preview] Ready. Space = toggle spin, mouse wheel = zoom, R = reload, Esc = quit.')

    def center_and_camera(self):
        bounds = self.model.getTightBounds()
        if not bounds or bounds[0] is None or bounds[1] is None:
            print('[UV Preview] Warning: model has no tight bounds; using default framing.')
            self.model.setPos(0, 0, 0)
            self.base.camera.setPos(0, -8, 4)
            self.base.camera.lookAt(0, 0, 0)
            self.base.camLens.setNearFar(0.1, 5000.0)
            return

        mn, mx = bounds
        center = (mn + mx) * 0.5
        size_vec = mx - mn
        radius = max(size_vec.getX(), size_vec.getY(), size_vec.getZ(), 1.0)
        # Model is under self.pivot; offset it so its center sits on the pivot origin.
        self.model.setPos(-center)
        self.base.camera.setPos(0, -radius * 3.0, radius * 1.0)
        self.base.camera.lookAt(0, 0, 0)
        # Toontown props vary wildly in scale; widen the clip planes so large
        # models are not culled by the default far plane (and appear missing).
        self.base.camLens.setNearFar(max(0.01, radius * 0.01), radius * 100.0)
        print(f'[UV Preview] Model radius ~{radius:.2f}; camera framed.')

    def apply_texture(self, force=False):
        try:
            mtime = os.path.getmtime(self.texture_path)
        except OSError:
            return
        if not force and mtime <= self.last_mtime:
            return
        self.last_mtime = mtime

        try:
            # Release cached copy so Paint.NET saves show up immediately.
            if self.current_texture is not None:
                try:
                    self.TexturePool.releaseTexture(self.current_texture)
                except Exception:
                    pass
            tex = self.base.loader.loadTexture(self.Filename.fromOsSpecific(self.texture_path))
            if tex is not None:
                self.current_texture = tex
                self.model.setTexture(tex, 1)
                print(f'[UV Preview] Reloaded texture: {self.texture_path}')
        except Exception as e:
            print(f'[UV Preview] Could not reload texture: {e}')

    def watch_texture_task(self, task):
        self.apply_texture(force=False)
        return task.again if hasattr(task, 'again') else task.cont

    def toggle_spin(self):
        self.spin_enabled = not self.spin_enabled

    def zoom(self, factor: float):
        # Model is centered on the origin, so scaling the camera position about the
        # origin cleanly moves it nearer/farther.
        self.base.camera.setPos(self.base.camera.getPos() * factor)
        self.base.camera.lookAt(0, 0, 0)

    def spin_task(self, task):
        # Slow spin makes it easy to verify painted edges without touching the mouse.
        if self.spin_enabled:
            try:
                self.pivot.setH((time.time() * 12.0) % 360.0)
            except Exception:
                pass
        return task.cont

    def run(self):
        # Newer Panda task supports delayTime for again; this is harmless if ignored.
        try:
            task = self.base.taskMgr.getTasksNamed('watch-texture-file')[0]
            task.delayTime = self.reload_seconds
        except Exception:
            pass
        self.base.run()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='Live Panda3D BAM preview with texture hot reload.')
    ap.add_argument('--bam', required=True)
    ap.add_argument('--texture', required=True)
    ap.add_argument('--resource-root', required=True)
    ap.add_argument('--config', default=str(HERE / 'config.json'))
    args = ap.parse_args(argv)

    cfg = load_config(args.config) if os.path.exists(args.config) else {}
    reload_seconds = float(cfg.get('preview_hot_reload_seconds', 0.35))
    try:
        app = BamPreviewApp(args.bam, args.texture, args.resource_root, reload_seconds)
        app.run()
    except SystemExit:
        raise
    except BaseException:
        import traceback
        tb = traceback.format_exc()
        # This goes to stderr, which the launcher redirects to preview_console.log.
        sys.stderr.write('\n[UV Preview] CRASHED:\n' + tb + '\n')
        sys.stderr.flush()
        try:
            (HERE / 'preview_error.log').write_text(tb, encoding='utf-8')
        except Exception:
            pass
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
