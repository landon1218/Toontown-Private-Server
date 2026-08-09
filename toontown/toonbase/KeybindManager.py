from direct.showbase.InputStateGlobal import inputState
from otp.otpbase import OTPGlobals
from toontown.toonbase import ToontownGlobals


SETTING_NAME = 'keybinds'
INPUT_SOURCE_PREFIX = 'keybind-'

DEFAULT_KEYBINDS = (
    ('forward', 'arrow_up'),
    ('reverse', 'arrow_down'),
    ('turnLeft', 'arrow_left'),
    ('turnRight', 'arrow_right'),
    ('jump', 'control'),
    ('slide', 'shift'),
    ('inventory', 'home'),
    ('quests', 'end'),
    ('map', 'alt'),
    ('viewpoint', 'tab'),
    ('pieThrowLeft', 'insert'),
    ('pieThrowRight', 'delete'),
    ('stickerBook', 'f8'),
    ('options', 'escape'),
    ('friends', 'f7'),
    ('screenshot', 'f9'),
    ('synchronize', 'shift-f6'),
    ('bookPrev', 'arrow_left'),
    ('bookNext', 'arrow_right'),
)

DEFAULT_KEYBIND_MAP = dict(DEFAULT_KEYBINDS)
LAST_APPLIED_KEYBINDS = DEFAULT_KEYBIND_MAP.copy()
KEYBIND_ORDER = [name for name, key in DEFAULT_KEYBINDS]
MOVEMENT_ACTIONS = ('forward', 'reverse', 'turnLeft', 'turnRight', 'jump', 'slide')
REBINDABLE_ACTIONS = (
    'forward',
    'reverse',
    'turnLeft',
    'turnRight',
    'inventory',
    'quests',
    'slide',
    'jump',
    'map',
    'viewpoint',
)
MODIFIER_KEYS = set(('shift', 'lshift', 'rshift', 'control', 'lcontrol', 'rcontrol', 'alt', 'lalt', 'ralt'))
MODIFIER_PATTERNS = ('%s', 'control-%s', 'shift-control-%s', 'alt-%s', 'control-alt-%s', 'shift-%s', 'shift-alt-%s')


def _getBuiltIn(name, default=None):
    builtins = __builtins__
    if isinstance(builtins, dict):
        return builtins.get(name, default)
    return getattr(builtins, name, default)


def normalizeKey(key):
    if key == None:
        return ''
    key = str(key).strip().lower()
    key = key.replace(' ', '_')
    aliases = {
        'ctrl': 'control',
        'esc': 'escape',
        'pgup': 'page_up',
        'pgdn': 'page_down',
        'pageup': 'page_up',
        'pagedown': 'page_down',
        'up': 'arrow_up',
        'down': 'arrow_down',
        'left': 'arrow_left',
        'right': 'arrow_right',
    }
    return aliases.get(key, key)


def parseKeybindString(value):
    keybinds = DEFAULT_KEYBIND_MAP.copy()
    if isinstance(value, dict):
        for action, key in value.items():
            keybinds[str(action)] = normalizeKey(key)
        return keybinds
    if not value:
        return keybinds
    for pair in str(value).split(';'):
        if not pair or '=' not in pair:
            continue
        action, key = pair.split('=', 1)
        action = action.strip()
        key = normalizeKey(key)
        if action and key:
            keybinds[action] = key
    return keybinds


def serializeKeybinds(keybinds):
    pieces = []
    seen = set()
    for action in KEYBIND_ORDER:
        key = normalizeKey(keybinds.get(action, DEFAULT_KEYBIND_MAP.get(action, '')))
        if key:
            pieces.append('%s=%s' % (action, key))
            seen.add(action)
    for action in sorted(keybinds.keys()):
        if action in seen:
            continue
        key = normalizeKey(keybinds.get(action, ''))
        if key:
            pieces.append('%s=%s' % (action, key))
    return ';'.join(pieces)


def getKeybinds(settings=None):
    if settings == None:
        base = _getBuiltIn('base')
        settings = getattr(base, 'settings', None)
    value = None
    if settings != None:
        value = settings.getSetting(SETTING_NAME, None)
    return parseKeybindString(value)


def saveKeybinds(settings, keybinds):
    settings.updateSetting(SETTING_NAME, serializeKeybinds(keybinds))


def loadFromSettings(settings):
    keybinds = getKeybinds(settings)
    applyToGlobals(keybinds)
    return keybinds


def setKeybind(settings, action, key, swapActions=()):
    keybinds = getKeybinds(settings)
    oldKey = keybinds.get(action, DEFAULT_KEYBIND_MAP.get(action, ''))
    newKey = normalizeKey(key)
    if not newKey:
        return keybinds
    for otherAction in swapActions:
        if otherAction != action and keybinds.get(otherAction) == newKey:
            keybinds[otherAction] = oldKey
            break
    keybinds[action] = newKey
    saveKeybinds(settings, keybinds)
    applyToGlobals(keybinds)
    return keybinds


def _setModuleAttr(module, name, value):
    if module != None:
        setattr(module, name, value)


def _setHotkey(name, value):
    _setModuleAttr(OTPGlobals, name, value)
    _setModuleAttr(ToontownGlobals, name, value)


def applyToGlobals(keybinds=None):
    global LAST_APPLIED_KEYBINDS
    if keybinds == None:
        keybinds = getKeybinds()
    LAST_APPLIED_KEYBINDS = keybinds.copy()
    inventory = normalizeKey(keybinds.get('inventory', DEFAULT_KEYBIND_MAP['inventory']))
    quests = normalizeKey(keybinds.get('quests', DEFAULT_KEYBIND_MAP['quests']))
    streetMap = normalizeKey(keybinds.get('map', DEFAULT_KEYBIND_MAP['map']))
    stickerBook = normalizeKey(keybinds.get('stickerBook', DEFAULT_KEYBIND_MAP['stickerBook']))
    options = normalizeKey(keybinds.get('options', DEFAULT_KEYBIND_MAP['options']))
    friends = normalizeKey(keybinds.get('friends', DEFAULT_KEYBIND_MAP['friends']))
    screenshot = normalizeKey(keybinds.get('screenshot', DEFAULT_KEYBIND_MAP['screenshot']))
    synchronize = normalizeKey(keybinds.get('synchronize', DEFAULT_KEYBIND_MAP['synchronize']))
    viewpoint = normalizeKey(keybinds.get('viewpoint', DEFAULT_KEYBIND_MAP['viewpoint']))

    _setHotkey('InventoryHotkeyOn', inventory)
    _setHotkey('InventoryHotkeyOff', getKeyUpEvent(inventory))
    _setHotkey('QuestsHotkeyOn', quests)
    _setHotkey('QuestsHotkeyOff', getKeyUpEvent(quests))
    _setHotkey('StickerBookHotkey', stickerBook)
    _setHotkey('OptionsPageHotkey', options)
    _setHotkey('FriendsListHotkey', friends)
    _setHotkey('ScreenshotHotkey', screenshot)
    _setHotkey('SynchronizeHotkey', synchronize)

    ToontownGlobals.MapHotkey = streetMap
    ToontownGlobals.MapHotkeyOn = streetMap
    ToontownGlobals.MapHotkeyOff = getKeyUpEvent(streetMap)
    ToontownGlobals.ChangeViewpointHotkey = viewpoint
    ToontownGlobals.ChangeViewpointBackHotkey = addModifier(viewpoint, 'shift')


def getBinding(action, keybinds=None):
    if keybinds == None:
        keybinds = getKeybinds()
    return normalizeKey(keybinds.get(action, DEFAULT_KEYBIND_MAP.get(action, '')))


def getKeyUpEvent(key):
    key = normalizeKey(key)
    if not key:
        return ''
    return '%s-up' % key


def addModifier(key, modifier):
    key = normalizeKey(key)
    modifier = normalizeKey(modifier)
    parts = key.split('-')
    if modifier in parts:
        return key
    return '%s-%s' % (modifier, key)


def getModifierVariants(key):
    key = normalizeKey(key)
    if not key:
        return []
    if key in MODIFIER_KEYS or '-' in key:
        return [key]
    return [pattern % key for pattern in MODIFIER_PATTERNS]


def getKeyDownEvents(action, keybinds=None, includeModifiers=False):
    key = getBinding(action, keybinds)
    events = getModifierVariants(key) if includeModifiers else [key]
    if key == 'shift':
        events.extend(('lshift', 'rshift'))
    elif key == 'control':
        events.extend(('lcontrol', 'rcontrol'))
    elif key == 'alt':
        events.extend(('lalt', 'ralt'))
    return tuple(dict.fromkeys([event for event in events if event]))


def formatKey(key):
    key = normalizeKey(key)
    labels = {
        'arrow_up': 'Up',
        'arrow_down': 'Down',
        'arrow_left': 'Left',
        'arrow_right': 'Right',
        'page_up': 'Page Up',
        'page_down': 'Page Down',
        'space': 'Space',
        'shift': 'Shift',
        'lshift': 'Left Shift',
        'rshift': 'Right Shift',
        'control': 'Ctrl',
        'lcontrol': 'Left Ctrl',
        'rcontrol': 'Right Ctrl',
        'alt': 'Alt',
        'lalt': 'Left Alt',
        'ralt': 'Right Alt',
        'escape': 'Esc',
        'tab': 'Tab',
        'home': 'Home',
        'end': 'End',
        'insert': 'Insert',
        'delete': 'Delete',
    }
    return ' + '.join([labels.get(part, part.upper() if len(part) == 1 or part.startswith('f') and part[1:].isdigit() else part.replace('_', ' ').title()) for part in key.split('-')])



def getBoundTextStarterKeys(keybinds=None):
    """Return single-character gameplay keys that should not open hidden chat.

    DirectEntry with backgroundFocus sees printable keys even while its frame is
    hidden.  If one of those printable keys is also a gameplay bind (for
    example W = forward), it should continue acting as gameplay input and should
    not be used as the first character that opens the chat box.
    """
    if keybinds == None:
        keybinds = getKeybinds()
        # Use the most recently applied bindings too.  This covers the live
        # control manager even if base.settings has not flushed or reloaded yet.
        if LAST_APPLIED_KEYBINDS:
            mergedKeybinds = keybinds.copy()
            mergedKeybinds.update(LAST_APPLIED_KEYBINDS)
            keybinds = mergedKeybinds
        base = _getBuiltIn('base')
        localAvatar = getattr(base, 'localAvatar', None)
        controlManager = getattr(localAvatar, 'controlManager', None)
        activeKeybinds = getattr(controlManager, '_keybindManagerKeybinds', None)
        if activeKeybinds:
            mergedKeybinds = keybinds.copy()
            mergedKeybinds.update(activeKeybinds)
            keybinds = mergedKeybinds
    blocked = set()
    for key in keybinds.values():
        key = normalizeKey(key)
        if not key:
            continue
        # A modified bind like shift-j should not block plain j from starting
        # chat.  Plain one-character binds should block both lower and upper
        # case starter text.
        if key == 'space':
            blocked.add(' ')
        elif '-' not in key and len(key) == 1:
            blocked.add(key.lower())
    return blocked


def isBoundTextStarter(text, keybinds=None):
    if text == None:
        return False
    text = str(text)
    if len(text) != 1:
        return False
    key = ' ' if text == ' ' else text.lower()
    return key in getBoundTextStarterKeys(keybinds)


def _clearGameplayInputStates():
    for stateName in MOVEMENT_ACTIONS + ('slideLeft', 'slideRight', 'run'):
        _clearInputState(stateName)


def _forceLocalAvatarChatIdle(localAvatar):
    """Stop movement/fall animations immediately when typed chat takes over.

    Clearing inputState stops new movement, but the local toon can still be
    left visually looping run/walk/jump until the next animation tracker update.
    Force the same neutral stand state the speed tracker would choose at zero
    speed so chat never opens while the toon appears to keep running.
    """
    if localAvatar == None:
        return
    try:
        localAvatar.setSprintActive(0)
    except Exception:
        pass
    try:
        localAvatar.sprintKeyDown = 0
    except Exception:
        pass
    try:
        localAvatar.stopJumpLandTask()
    except Exception:
        pass
    try:
        localAvatar.movingFlag = 0
    except Exception:
        pass
    try:
        localAvatar.swimmingFlag = 0
    except Exception:
        pass
    try:
        localAvatar.lastAction = None
    except Exception:
        pass
    try:
        localAvatar.stopSound()
    except Exception:
        pass

    if getattr(localAvatar, 'sleepFlag', 0):
        state = 'Sleep'
    elif getattr(localAvatar, 'hp', 1) > 0:
        state = 'Happy'
    else:
        state = 'Sad'

    try:
        localAvatar.lastState = state
    except Exception:
        pass
    try:
        localAvatar.b_setAnimState(state, getattr(localAvatar, 'animMultiplier', 1.0))
    except Exception:
        pass
    try:
        localAvatar.setSpeed(0.0, 0.0)
    except Exception:
        pass


def suspendGameplayForChat():
    base = _getBuiltIn('base')
    localAvatar = getattr(base, 'localAvatar', None)
    if localAvatar == None:
        return False
    count = getattr(localAvatar, '_keybindChatSuspendCount', 0)
    if count <= 0:
        localAvatar._keybindChatHadAvatarControls = getattr(localAvatar, 'avatarControlsEnabled', 0)
        try:
            localAvatar._keybindChatHadTrackAnimToSpeed = localAvatar.hasTrackAnimToSpeed()
        except Exception:
            localAvatar._keybindChatHadTrackAnimToSpeed = 0
        _clearGameplayInputStates()
        if getattr(localAvatar, '_keybindChatHadTrackAnimToSpeed', 0):
            try:
                localAvatar.stopTrackAnimToSpeed()
            except Exception:
                pass
        _forceLocalAvatarChatIdle(localAvatar)
        if getattr(localAvatar, 'avatarControlsEnabled', 0):
            localAvatar.disableAvatarControls()
        else:
            # Controls may already be disabled by a cutscene/menu; still make
            # sure no held movement state leaks into the next enabled state.
            _clearGameplayInputStates()
            _forceLocalAvatarChatIdle(localAvatar)
    localAvatar._keybindChatSuspendCount = count + 1
    return True


def resumeGameplayAfterChat():
    base = _getBuiltIn('base')
    localAvatar = getattr(base, 'localAvatar', None)
    if localAvatar == None:
        return False
    count = getattr(localAvatar, '_keybindChatSuspendCount', 0)
    if count <= 1:
        localAvatar._keybindChatSuspendCount = 0
        _clearGameplayInputStates()
        _forceLocalAvatarChatIdle(localAvatar)
        hadControls = getattr(localAvatar, '_keybindChatHadAvatarControls', 0)
        hadTrackAnimToSpeed = getattr(localAvatar, '_keybindChatHadTrackAnimToSpeed', 0)
        localAvatar._keybindChatHadAvatarControls = 0
        localAvatar._keybindChatHadTrackAnimToSpeed = 0
        if hadControls and not getattr(localAvatar, 'avatarControlsEnabled', 0):
            localAvatar.enableAvatarControls()
        if hadTrackAnimToSpeed and getattr(localAvatar, 'avatarControlsEnabled', 0):
            try:
                if not localAvatar.hasTrackAnimToSpeed():
                    localAvatar.startTrackAnimToSpeed()
            except Exception:
                pass
        _clearGameplayInputStates()
        _forceLocalAvatarChatIdle(localAvatar)
    else:
        localAvatar._keybindChatSuspendCount = count - 1
    return True

def _releaseToken(token):
    try:
        token.release()
    except Exception:
        pass


def _clearInputState(name):
    state = getattr(inputState, '_state', {})
    for source in list(state.get(name, ())):
        inputState.set(name, False, inputSource=source)


def _watchState(tokens, stateName, key, inputSource=None, includeModifiers=True):
    key = normalizeKey(key)
    if not key:
        return
    if inputSource == None:
        inputSource = '%s%s' % (INPUT_SOURCE_PREFIX, stateName)
    if includeModifiers and key not in MODIFIER_KEYS and '-' not in key:
        tokens.append(inputState.watchWithModifiers(stateName, key, inputSource=inputSource))
    else:
        tokens.append(inputState.watch(stateName, key, getKeyUpEvent(key), inputSource=inputSource))


def applyToControlManager(controlManager, keybinds=None):
    global LAST_APPLIED_KEYBINDS
    if controlManager == None:
        return
    if keybinds == None:
        keybinds = getKeybinds()
    LAST_APPLIED_KEYBINDS = keybinds.copy()
    try:
        controlManager._keybindManagerKeybinds = keybinds.copy()
    except Exception:
        pass
    for token in list(getattr(controlManager, 'inputStateTokens', ())):
        _releaseToken(token)
    controlManager.inputStateTokens = []
    for token in list(getattr(controlManager, 'WASDTurnTokens', ())):
        _releaseToken(token)
    controlManager.WASDTurnTokens = []
    for stateName in MOVEMENT_ACTIONS + ('slideLeft', 'slideRight', 'run'):
        _clearInputState(stateName)

    tokens = controlManager.inputStateTokens
    tokens.append(inputState.watch('run', 'running-on', 'running-off'))
    _watchState(tokens, 'forward', getBinding('forward', keybinds))
    tokens.append(inputState.watch('forward', 'force-forward', 'force-forward-stop'))
    _watchState(tokens, 'reverse', getBinding('reverse', keybinds))
    tokens.append(inputState.watchWithModifiers('reverse', 'mouse4', inputSource=inputState.Mouse))
    _watchState(tokens, 'turnLeft', getBinding('turnLeft', keybinds))
    tokens.append(inputState.watch('turnLeft', 'mouse-look_left', 'mouse-look_left-done'))
    tokens.append(inputState.watch('turnLeft', 'force-turnLeft', 'force-turnLeft-stop'))
    _watchState(tokens, 'turnRight', getBinding('turnRight', keybinds))
    tokens.append(inputState.watch('turnRight', 'mouse-look_right', 'mouse-look_right-done'))
    tokens.append(inputState.watch('turnRight', 'force-turnRight', 'force-turnRight-stop'))
    _watchState(tokens, 'jump', getBinding('jump', keybinds))
    _watchState(tokens, 'slide', getBinding('slide', keybinds))


def refreshActiveKeybinds(keybinds=None):
    applyToGlobals(keybinds)
    base = _getBuiltIn('base')
    localAvatar = getattr(base, 'localAvatar', None)
    if localAvatar == None:
        return
    controlManager = getattr(localAvatar, 'controlManager', None)
    if controlManager != None and getattr(controlManager, 'isEnabled', 0):
        applyToControlManager(controlManager, keybinds)
    if getattr(localAvatar, 'avatarControlsEnabled', 0):
        localAvatar.disableSprintControls()
        localAvatar.enableSprintControls()
    if getattr(localAvatar, '_smartCamEnabled', 0):
        localAvatar.disableSmartCameraViews()
        localAvatar.enableSmartCameraViews()
    if hasattr(localAvatar, 'refreshOnscreenButtons'):
        localAvatar.refreshOnscreenButtons()
