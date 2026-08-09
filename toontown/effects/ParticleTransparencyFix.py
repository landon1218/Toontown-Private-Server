"""Shared particle-card transparency repair for old Toontown FX.

Many Toontown particle effects use SpriteParticleRenderer cards from older
sprite atlases.  When those atlases are converted to real PNG alpha, Panda still
needs the particle renderer / render state forced to respect that alpha.  This
module keeps the fix in one place instead of patching every Cog attack, gag, or
individual .ptf file.
"""

from panda3d.core import *
from panda3d.physics import *

TRANSPARENCY_PRIORITY = 100
_PARTICLE_FIX_INSTALLED = False
_ORIGINAL_LOAD_CONFIG = None
_ORIGINAL_START = None


def _safe_call(fn, *args):
    try:
        return fn(*args)
    except Exception:
        return None


def force_node_alpha(node_path, recursive=False):
    """Force a NodePath/card tree to draw as alpha-blended FX cards."""
    if not node_path:
        return node_path
    try:
        if hasattr(node_path, 'isEmpty') and node_path.isEmpty():
            return node_path
    except Exception:
        pass

    nodes = [node_path]
    if recursive:
        try:
            matches = node_path.findAllMatches('**')
            nodes = [matches.getPath(i) for i in range(matches.getNumPaths())]
        except Exception:
            nodes = [node_path]

    for np in nodes:
        _safe_call(np.setTransparency, TransparencyAttrib.MAlpha, TRANSPARENCY_PRIORITY)
        _safe_call(np.setDepthWrite, False, TRANSPARENCY_PRIORITY)
        try:
            np.setBin('transparent', 0, TRANSPARENCY_PRIORITY)
        except Exception:
            _safe_call(np.setBin, 'transparent', 0)
        _safe_call(np.setLightOff, TRANSPARENCY_PRIORITY)
    return node_path


def _get_particles(effect):
    particles = []
    if not effect:
        return particles

    for method_name in ('getParticlesList',):
        method = getattr(effect, method_name, None)
        if method:
            try:
                result = method()
                if result:
                    particles.extend(list(result))
            except Exception:
                pass

    particle_dict = getattr(effect, 'particlesDict', None)
    if particle_dict:
        try:
            particles.extend(list(particle_dict.values()))
        except Exception:
            pass

    # Keep order stable while removing duplicates.
    unique = []
    seen = set()
    for particle in particles:
        key = id(particle)
        if key not in seen:
            unique.append(particle)
            seen.add(key)
    return unique


def prepare_particle_system(particles, force_normal_alpha_blend=False):
    """Make one Panda Particles object preserve sprite PNG alpha."""
    if not particles:
        return particles
    try:
        renderer = particles.getRenderer()
    except Exception:
        renderer = getattr(particles, 'renderer', None)
    if not renderer:
        return particles

    # This is the important switch for old .ptf SpriteParticleRenderer configs:
    # alpha may exist in the PNG, but it will still draw as a black/white card
    # if the renderer has alpha disabled or lacks an alpha blend state.
    # Only SpriteParticleRenderer (and similar sprite-card renderers) expose these
    # alpha controls.  Other renderers -- e.g. SparkleParticleRenderer used by the
    # Paradigm Shift "ShiftSpray" effect -- lack them, so look the methods up
    # defensively.  Passing renderer.setAlphaDisable directly would raise
    # AttributeError during argument evaluation, before _safe_call could guard it.
    set_alpha_disable = getattr(renderer, 'setAlphaDisable', None)
    if set_alpha_disable is not None:
        _safe_call(set_alpha_disable, 0)
    set_alpha_blend_method = getattr(renderer, 'setAlphaBlendMethod', None)
    if set_alpha_blend_method is not None:
        _safe_call(set_alpha_blend_method, BaseParticleRenderer.PPBLENDLINEAR)

    if force_normal_alpha_blend:
        try:
            renderer.setColorBlendMode(
                ColorBlendAttrib.MAdd,
                ColorBlendAttrib.OIncomingAlpha,
                ColorBlendAttrib.OOneMinusIncomingAlpha)
        except Exception:
            pass
    return particles


def prepare_effect(effect, force_normal_alpha_blend=False):
    """Prepare a ParticleEffect and all of its sprite renderers for alpha FX."""
    if not effect:
        return effect
    force_node_alpha(effect, recursive=True)
    for particles in _get_particles(effect):
        prepare_particle_system(particles, force_normal_alpha_blend)
    return effect


def wrap_effect_start(effect, force_normal_alpha_blend=False):
    """Patch one already-created ParticleEffect instance.

    Some ParticleEffect render nodes are rebuilt when start() is called, so the
    alpha state is applied both before and after start().
    """
    if not effect:
        return effect
    attr_name = '_ttParticleAlphaStartWrapped'
    try:
        if getattr(effect, attr_name, False):
            return effect
        original_start = effect.start

        def fixed_start(*args, **kwargs):
            prepare_effect(effect, force_normal_alpha_blend)
            result = original_start(*args, **kwargs)
            prepare_effect(effect, force_normal_alpha_blend)
            return result

        effect.start = fixed_start
        setattr(effect, attr_name, True)
    except Exception:
        pass
    prepare_effect(effect, force_normal_alpha_blend)
    return effect


def release_texture_cache(texture_paths=(), model_paths=()):
    """Drop stale cached FX textures/models when movie preview reloads effects."""
    for tex_path in texture_paths or ():
        try:
            TexturePool.releaseTexture(Filename(tex_path))
        except Exception:
            pass
    for model_path in model_paths or ():
        try:
            ModelPool.releaseModel(Filename(model_path))
        except Exception:
            pass


def install():
    """Install a small global safety net for all SpriteParticleRenderer FX."""
    global _PARTICLE_FIX_INSTALLED, _ORIGINAL_LOAD_CONFIG, _ORIGINAL_START
    if _PARTICLE_FIX_INSTALLED:
        return

    try:
        from direct.particles import ParticleEffect
        effect_class = ParticleEffect.ParticleEffect
    except Exception:
        return

    _ORIGINAL_LOAD_CONFIG = effect_class.loadConfig
    _ORIGINAL_START = effect_class.start

    def fixed_load_config(self, *args, **kwargs):
        result = _ORIGINAL_LOAD_CONFIG(self, *args, **kwargs)
        prepare_effect(self, force_normal_alpha_blend=False)
        return result

    def fixed_start(self, *args, **kwargs):
        prepare_effect(self, force_normal_alpha_blend=False)
        result = _ORIGINAL_START(self, *args, **kwargs)
        prepare_effect(self, force_normal_alpha_blend=False)
        return result

    try:
        effect_class.loadConfig = fixed_load_config
        effect_class.start = fixed_start
        _PARTICLE_FIX_INSTALLED = True
    except Exception:
        pass
