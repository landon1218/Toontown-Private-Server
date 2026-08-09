from . import PlayingCardDeck
EasiestGameDuration = 120
HardestGameDuration = 90
EndlessGame = config.GetBool('endless-pairing-game', 0)
ToonSpeed = 11
CardSpacing = 4
CardsPerRow = 8
CardsPerCol = 5
StartingPositions = [
 (0, 0, 0, -45),
 ((CardsPerRow - 1) * CardSpacing,
  (CardsPerCol - 1) * CardSpacing,
  0,
  135),
 ((CardsPerRow - 1) * CardSpacing,
  0,
  0,
  45),
 (0,
  (CardsPerCol - 1) * CardSpacing,
  0,
  -135)]
MaxRankIndexUsed = [7,
 7,
 7,
 8,
 9]


def getBonusTraversal(cardCount):
    """Return the card order followed by the moving bonus glow."""
    traversal = []
    halfRow = CardsPerRow // 2
    if CardsPerRow % 2:
        halfRow += 1
    for half in range(halfRow):
        for side in range(2):
            column = half + side * halfRow
            for row in range(CardsPerCol):
                card = row * CardsPerRow + column
                if card < cardCount:
                    traversal.append(card)
    return traversal


def createDeck(deckSeed, numPlayers):
    deck = PlayingCardDeck.PlayingCardDeck()
    deck.shuffleWithSeed(deckSeed)
    deck.removeRanksAbove(MaxRankIndexUsed[numPlayers])
    return deck


def calcGameDuration(difficulty):
    difference = EasiestGameDuration - HardestGameDuration
    adjust = difference * difficulty
    retval = EasiestGameDuration - adjust
    return retval


def calcLowFlipModifier(matches, flips):
    idealFlips = round(matches * 2 * 1.6)
    if idealFlips < 2:
        idealFlips = 2
    maxFlipsForBonus = idealFlips * 2
    retval = 0
    if flips < idealFlips:
        retval = 1
    elif maxFlipsForBonus < flips:
        retval = 0
    else:
        divisor = maxFlipsForBonus - idealFlips
        difference = maxFlipsForBonus - flips
        retval = float(difference) / divisor
    return retval
