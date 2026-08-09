from panda3d.core import CardMaker, Filename, NodePath, PNMImage, Texture, TransparencyAttrib, getModelPath
from toontown.toonbase import ToontownBattleGlobals

_ICON_TEXTURES = {}
_ICON_CARDS = {}
_CUSTOM_ICON_FILES = {
    'inventory_bananacreampie': 'phase_3.5/maps/inventory_bananacreampie.png',
    'inventory_birthday_slice': 'phase_3.5/maps/birthday_slice_inventory.png',
    'inventory_gag_shop_sign_drop': 'phase_3.5/maps/gag_shop_sign_drop.png',
    'inventory_pufferfish': 'phase_3.5/maps/inventory_pufferfish.png',
    'inventory_sprinkler': 'phase_3.5/maps/sprinkler_gag_inventory.png',
    'inventory_shipping_container': 'phase_3.5/maps/shipping_container_inventory.png',
    'inventory_electric_megaphone': 'phase_3.5/maps/electric_megaphone_inventory.png',
    'inventory_piano_tuna': 'phase_3.5/maps/piano_tuna_inventory.png',
    'inventory_beartrap': 'phase_3.5/maps/beartrap_inventory.png',
    'inventory_teleport_hole': 'phase_3.5/maps/teleport_hole_inventory.png',
    'inventory_fakepromotionletter': 'phase_3.5/maps/fakepromotionletter_invenotry.png',
    'inventory_laughing_gas': 'phase_3.5/maps/laughing_gas_inventory.png',
    'inventory_rainbow_toonup': 'phase_3.5/maps/rainbow_inventory.png',
    'inventory_cheesehammer': 'phase_3.5/maps/cheesehammer_inventory.png',
    'inventory_oblivion': 'phase_3.5/maps/oblivion_inventory.png',
    'inventory_starhammer': 'phase_3.5/maps/starhammer_inventory.png',
    'inventory_christmas_cracker': 'phase_3.5/maps/christmas_cracker_inventory.png',
    'inventory_flunky_lure': 'phase_3.5/maps/flunky_lure.png',
    'inventory_boom_classic_bomb': 'phase_3.5/maps/bomb_inventory.png',
    'inventory_guided_rocket': 'phase_3.5/maps/rocket_inventory.png',
    'inventory_wizard_hat': 'phase_3.5/maps/wizard_hat_inventory.png',
    'inventory_magic_lv3': 'phase_3.5/maps/scroll_inventory.png',
    'inventory_witches_cauldron': 'phase_3.5/maps/cauldron_inventory.png',
    'inventory_magic_lamp': 'phase_3.5/maps/magic_lamp_inventory.png',
    'inventory_shrink_ray': 'phase_3.5/maps/shrink_ray_inventory.png',
    'inventory_magical_seal': 'phase_3.5/maps/magical_seal_inventory.png',
    'inventory_boom_crate': 'phase_3.5/maps/new_boom_crate_inventory.png',
}

# Inserted Hammer gags do not line up with getSourceGagLevel(), so explicitly
# select their intended cell from the seven-icon Hammer sheet.  Values are
# zero-based: the Sledge Hammer uses the third icon in hammer_gags.png.
_HAMMER_SHEET_ICON_OVERRIDES = {
    'inventory_sledgehammer': 2,
}

_MAGIC_TRACK = getattr(ToontownBattleGlobals, 'MAGIC_TRACK', None)
_BOOM_TRACK = getattr(ToontownBattleGlobals, 'BOOM_TRACK', None)
_HAMMER_TRACK = getattr(ToontownBattleGlobals, 'HAMMER_TRACK', 7)

_ICON_SHEET_SPECS = {}
if _MAGIC_TRACK is not None:
    _ICON_SHEET_SPECS[_MAGIC_TRACK] = ('phase_3.5/maps/magic_gags.png', 55, 55, 7, 'inventory_magic_lv%d')
if _BOOM_TRACK is not None:
    _ICON_SHEET_SPECS[_BOOM_TRACK] = ('phase_3.5/maps/boom_gags.png', 55, 55, 7, 'inventory_boom_lv%d')
if _HAMMER_TRACK is not None:
    _ICON_SHEET_SPECS[_HAMMER_TRACK] = ('phase_3.5/maps/hammer_gags.png', 55, 55, 7, 'inventory_hammer_lv%d')


def isHammerGag(track):
    return track == _HAMMER_TRACK


def usesCustomSheetIcon(track):
    return track in _ICON_SHEET_SPECS


def usesSquirtPlaceholderIcon(track):
    return False



def _loadPnmImage(texturePath):
    image = PNMImage()
    textureFile = getModelPath().findFile(Filename(texturePath))
    if not textureFile.empty() and image.read(textureFile):
        return image
    return None


def _makeIconCardFromTexture(tex, name):
    cm = CardMaker(name)
    cm.setFrame(-0.0666667, 0.0666667, -0.0666667, 0.0666667)
    card = NodePath(cm.generate())
    card.setTexture(tex, 1)
    card.setTransparency(TransparencyAttrib.MAlpha)
    return card


def _makeIconCard(texturePath, name):
    tex = _ICON_TEXTURES.get(texturePath)
    if tex is None:
        image = _loadPnmImage(texturePath)
        if image is not None:
            tex = Texture(name)
            tex.load(image)
        else:
            tex = loader.loadTexture(texturePath)
        _ICON_TEXTURES[texturePath] = tex
    return _makeIconCardFromTexture(tex, name)



def _getSheetIconTexture(track, level):
    key = ('sheet_texture', track, level)
    tex = _ICON_TEXTURES.get(key)
    if tex is not None:
        return tex

    sheetPath, iconWidth, iconHeight, iconCount, textureName = _ICON_SHEET_SPECS[track]
    if level < 0 or level >= iconCount:
        return None

    sheetImage = _loadPnmImage(sheetPath)
    if sheetImage is None:
        return None

    iconImage = PNMImage(iconWidth, iconHeight, 4)
    iconImage.fill(0.0, 0.0, 0.0)
    iconImage.alphaFill(0.0)
    iconImage.copySubImage(sheetImage, 0, 0, level * iconWidth, 0, iconWidth, iconHeight)

    tex = Texture(textureName % (level + 1))
    tex.load(iconImage)
    _ICON_TEXTURES[key] = tex
    return tex


def getCustomSheetIcon(track, level):
    level = int(level)
    key = ('sheet_card', track, level)
    card = _ICON_CARDS.get(key)
    if card is None or card.isEmpty():
        tex = _getSheetIconTexture(track, level)
        if tex is None:
            return getSquirtPlaceholderIcon(level)
        textureName = _ICON_SHEET_SPECS[track][4] % (level + 1)
        card = _makeIconCardFromTexture(tex, textureName)
        _ICON_CARDS[key] = card
    return card.copyTo(hidden)


def getSquirtPlaceholderIcon(level, invModel=None):
    iconName = ToontownBattleGlobals.AvPropsNew[ToontownBattleGlobals.SQUIRT_TRACK][level]
    if invModel is None:
        invModel = loader.loadModel('phase_3.5/models/gui/inventory_icons')
        icon = invModel.find('**/' + iconName).copyTo(hidden)
        invModel.removeNode()
        return icon
    return invModel.find('**/' + iconName)


def getThrowPlaceholderIcon(invModel=None):
    iconName = ToontownBattleGlobals.AvPropsNew[ToontownBattleGlobals.THROW_TRACK][ToontownBattleGlobals.PLACEHOLDER_GAG_LEVEL]
    if invModel is None:
        invModel = loader.loadModel('phase_3.5/models/gui/inventory_icons')
        icon = invModel.find('**/' + iconName).copyTo(hidden)
        invModel.removeNode()
        return icon
    return invModel.find('**/' + iconName)



def getDirectTextureIcon(iconName):
    texturePath = _CUSTOM_ICON_FILES.get(iconName)
    if not texturePath:
        return None
    key = ('direct_icon', iconName)
    card = _ICON_CARDS.get(key)
    if card is None or card.isEmpty():
        card = _makeIconCard(texturePath, iconName)
        _ICON_CARDS[key] = card
    return card.copyTo(hidden)

def getGagIcon(track, level, invModel=None):
    if ToontownBattleGlobals.isPlaceholderGag(track, level):
        return getThrowPlaceholderIcon(invModel)
    iconName = ToontownBattleGlobals.AvPropsNew[track][level]
    if track == _HAMMER_TRACK and iconName in _HAMMER_SHEET_ICON_OVERRIDES:
        return getCustomSheetIcon(track, _HAMMER_SHEET_ICON_OVERRIDES[iconName])
    directIcon = getDirectTextureIcon(iconName)
    if directIcon is not None:
        return directIcon
    if usesCustomSheetIcon(track):
        return getCustomSheetIcon(track, ToontownBattleGlobals.getSourceGagLevel(level))
    if usesSquirtPlaceholderIcon(track):
        return getSquirtPlaceholderIcon(level, invModel)
    if invModel is None:
        invModel = loader.loadModel('phase_3.5/models/gui/inventory_icons')
        icon = invModel.find('**/' + iconName).copyTo(hidden)
        invModel.removeNode()
        return icon
    return invModel.find('**/' + iconName)
