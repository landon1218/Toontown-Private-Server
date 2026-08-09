MUSIC_VOLUME_SETTING = 'music-volume'
SFX_VOLUME_SETTING = 'sfx-volume'
DEFAULT_MUSIC_VOLUME_PERCENT = 25
DEFAULT_SFX_VOLUME_PERCENT = 75


def clampVolumePercent(value, default=100):
    try:
        value = int(round(float(value)))
    except (TypeError, ValueError):
        value = int(default)
    return max(0, min(100, value))


def percentToVolume(value):
    return clampVolumePercent(value) / 100.0


def _getSetting(settings, setting, default):
    if settings is None:
        return default
    try:
        return settings.getSetting(setting, default)
    except AttributeError:
        return default


def _updateSetting(settings, setting, value):
    if settings is None:
        return
    try:
        settings.updateSetting(setting, value)
    except AttributeError:
        pass


def getMusicVolumePercent(settings=None):
    return clampVolumePercent(_getSetting(settings, MUSIC_VOLUME_SETTING, DEFAULT_MUSIC_VOLUME_PERCENT), DEFAULT_MUSIC_VOLUME_PERCENT)


def getSfxVolumePercent(settings=None):
    return clampVolumePercent(_getSetting(settings, SFX_VOLUME_SETTING, DEFAULT_SFX_VOLUME_PERCENT), DEFAULT_SFX_VOLUME_PERCENT)


def getMusicVolume(settings=None):
    return percentToVolume(getMusicVolumePercent(settings))


def getSfxVolume(settings=None):
    return percentToVolume(getSfxVolumePercent(settings))


def _applyMusicManager(baseObj, volume):
    manager = getattr(baseObj, 'musicManager', None)
    if manager is None:
        return
    try:
        manager.setVolume(volume)
    except Exception:
        pass


def _applySfxManagers(baseObj, volume):
    managers = []
    for manager in getattr(baseObj, 'sfxManagerList', []) or []:
        if manager is not None and manager not in managers:
            managers.append(manager)
    manager = getattr(baseObj, 'sfxManager', None)
    if manager is not None and manager not in managers:
        managers.append(manager)
    for manager in managers:
        try:
            manager.setVolume(volume)
        except Exception:
            pass


def applyAudioSettings(settings=None, baseObj=None):
    if baseObj is None:
        try:
            baseObj = base
        except NameError:
            return
    musicPercent = getMusicVolumePercent(settings)
    sfxPercent = getSfxVolumePercent(settings)
    musicVolume = percentToVolume(musicPercent)
    sfxVolume = percentToVolume(sfxPercent)
    setattr(baseObj, 'audioMusicVolume', musicVolume)
    setattr(baseObj, 'audioSfxVolume', sfxVolume)
    setattr(baseObj, 'audioMusicVolumePercent', musicPercent)
    setattr(baseObj, 'audioSfxVolumePercent', sfxPercent)
    _applyMusicManager(baseObj, musicVolume)
    _applySfxManagers(baseObj, sfxVolume)


def setMusicVolumePercent(settings, value, baseObj=None):
    percent = clampVolumePercent(value, DEFAULT_MUSIC_VOLUME_PERCENT)
    _updateSetting(settings, MUSIC_VOLUME_SETTING, percent)
    if baseObj is None:
        try:
            baseObj = base
        except NameError:
            baseObj = None
    if baseObj is not None:
        volume = percentToVolume(percent)
        setattr(baseObj, 'audioMusicVolume', volume)
        setattr(baseObj, 'audioMusicVolumePercent', percent)
        _applyMusicManager(baseObj, volume)
    return percent


def setSfxVolumePercent(settings, value, baseObj=None):
    percent = clampVolumePercent(value, DEFAULT_SFX_VOLUME_PERCENT)
    _updateSetting(settings, SFX_VOLUME_SETTING, percent)
    if baseObj is None:
        try:
            baseObj = base
        except NameError:
            baseObj = None
    if baseObj is not None:
        volume = percentToVolume(percent)
        setattr(baseObj, 'audioSfxVolume', volume)
        setattr(baseObj, 'audioSfxVolumePercent', percent)
        _applySfxManagers(baseObj, volume)
    return percent
