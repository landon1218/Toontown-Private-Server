from enum import IntEnum

from panda3d.core import ConfigVariableInt


DefaultDbName = 'tt_code_redemption'


class RedeemErrors(IntEnum):
    Success = 0
    CodeDoesntExist = 1
    CodeIsInactive = 2
    CodeAlreadyRedeemed = 3
    AwardCouldntBeGiven = 4
    TooManyAttempts = 5
    SystemUnavailable = 6


RedeemErrorStrings = {RedeemErrors.Success: 'Success',
 RedeemErrors.CodeDoesntExist: 'Invalid code',
 RedeemErrors.CodeIsInactive: 'Code is inactive',
 RedeemErrors.CodeAlreadyRedeemed: 'Code has already been redeemed',
 RedeemErrors.AwardCouldntBeGiven: 'Award could not be given',
 RedeemErrors.TooManyAttempts: 'Too many attempts, code ignored',
 RedeemErrors.SystemUnavailable: 'Code redemption is currently unavailable'}
MaxCustomCodeLen = ConfigVariableInt('tt-max-custom-code-len', 16).getValue()

# Results sent from a district's live toon object back to the UberDOG manager.
# Values 0-16 remain compatible with the legacy AwardManager result numbers.
AwardSuccess = 0
AwardUnknownError = 1
AwardClosetFull = 3
AwardAlreadyInCloset = 8
AwardAlreadyBeingWorn = 9
AwardAlreadyRedeemed = 100
AwardJellybeanBankFull = 101
AwardCriteriaNotMet = 102
