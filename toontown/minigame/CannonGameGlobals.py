TowerYRange = 200
# Shared geometry used by both the visible client and headless participants.
# BARREL_NODE_Z is the authored transform of **/cannon in toon_cannon.bam;
# the launch head is placed HEAD_LAUNCH_OFFSET units along that node.
CANNON_X_SPACING = 12.0
CANNON_Y = -int(TowerYRange / 2.0 * 1.3)
CANNON_Z = 20.0
BARREL_NODE_Z = 1.89703
HEAD_LAUNCH_OFFSET = 6.0
INITIAL_VELOCITY = 94.0
TOWER_HEIGHT = 43.85
TOWER_RADIUS = 10.5
BUCKET_HEIGHT = 36.0
GameTime = 90
MAX_SCORE = 23
MIN_SCORE = 5
FUSE_TIME = 0.0
CANNON_ROTATION_MIN = -20
CANNON_ROTATION_MAX = 20
CANNON_ROTATION_VEL = 15.0
CANNON_ANGLE_MIN = 10
CANNON_ANGLE_MAX = 85
CANNON_ANGLE_VEL = 15.0

def calcScore(t):
    range = MAX_SCORE - MIN_SCORE
    score = MAX_SCORE - range * (float(t) / GameTime)
    return int(score + 0.5)
