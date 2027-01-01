"""What the player's hands can do to enemies (v16). Numbers are prefab values read from
the installed game (docs/PREFAB_VALUES.md) unless marked APPROX; rules cite the C#.
"""
import json
from pathlib import Path

VERY_LIGHT, LIGHT, MEDIUM, HEAVY, VERY_HEAVY = range(5)  # EnemyType

# Enemy.Type, EnemyHealth.health, impactHeavyDamage (one slam), objectHurtMultiplier
# (0 = objectHurt off), objectHurtStun, GrabForce needed to lift it while awake.
# Alone without strength upgrades a player pulls with 4 (PhysGrabber.forceMax x
# grabStrength), so only Gnome and Banger can be lifted awake.
BODY = {
    "trudge": (4, 500, 25, 1, True, 21), "robe": (3, 250, 25, 1, True, 21), "headman": (3, 250, 25, 0.5, True, 21),
    "huntsman": (3, 250, 25, 1, True, 16), "snatcher": (3, 400, 25, 1, True, 16), "gnome": (0, 20, 20, 10, True, 0.1),
    "cleanup": (3, 350, 25, 1, True, 21), "clown": (4, 250, 25, 1, True, 21), "bella": (2, 200, 25, 1, True, 16),
    "animal": (2, 150, 25, 1, True, 10), "reaper": (3, 250, 25, 1, True, 16), "rugrat": (1, 150, 25, 1, True, 10),
    "spewer": (2, 65, 25, 1, True, 10), "duck": (1, 150, 25, 1, False, 999999), "tick": (1, 10, 15, 0, False, 999999),
    "shadow": (2, 150, 10, 1, True, 16), "peeper": (2, 30, 25, 0, True, 999999), "elsa": (1, 600, 25, 1, False, 999999),
    "oogly": (3, 200, 25, 1, True, 16), "gambit": (3, 150, 25, 1, True, 16), "heart": (3, 300, 25, 1, True, 16),
    "mentalist": (3, 150, 25, 1, True, 10), "banger": (0, 50, 20, 1, True, 0.1), "birthday": (1, 150, 25, 1, True, 10),
    "bowtie": (3, 200, 25, 1, True, 14), "hidden": (2, 100, 25, 1, True, 10), "upscream": (1, 50, 10, 1, True, 10),
    "virus": (3, 150, 25, 1, True, 10), "tumbler": (2, 150, 25, 1, True, 16), "headgrab": (1, 150, 25, 1, True, 10),
    "loom": (3, 500, 25, 1, True, 21),
}
UNKNOWN = (3, 250, 25, 1, True, 21)

# HurtCollider of each item: enemyDamage, enemyStunTime, enemyStunType (heaviest type it
# stuns), launch speed (enemyHitForce / 3 kg), reach m, cooldown s, uses on a full
# battery (100 / durabilityDrainOnEnemies, or batteryBars), noise radius m, pellets.
# Melee reach is APPROX (hold distance 1-2.5 m plus the weapon).
WEAPONS = {
    "Baseball Bat":  (20, 5.0, 4, 16.7, 2.2, 0.5, 10, 0, 1),
    "Frying Pan":    (18, 6.0, 2, 1.7, 2.0, 1.0, 40, 0, 1),
    "Sword":         (50, 5.0, 1, 3.3, 2.2, 0.5, 40, 0, 1),
    "Stun Baton":    (8, 3.0, 4, 1.3, 2.0, 0.5, 20, 0, 1),
    "Sledge Hammer": (150, 5.0, 3, 6.7, 2.4, 0.5, 10, 0, 1),
    "Handgun":       (80, 2.5, 2, 5.0, 25.0, 0.6, 15, 20, 1),
    "Shotgun":       (50, 3.0, 4, 5.0, 15.0, 1.5, 5, 34, 6),
    "Tranq Gun":     (0, 18.0, 4, 0.0, 25.0, 0.4, 8, 20, 1),
}
WEAPON_CHANCE = 0.5     # APPROX: half the episodes start with one random weapon in the inventory
EQUIP_TIME = 0.4        # ItemEquippable.animationDuration
SWING_TIME = 0.2        # ItemMelee.ActivateHitbox hitBoxTimer
GRAB_RANGE = 4.0        # PhysGrabber.grabRange
HOLD_DIST = 1.5         # APPROX, between minDistanceFromPlayer 1 and maxDistanceFromPlayer 2.5
SLAM_TIME = 1.0         # telemetry: about 1 s between two 25s on one stunned enemy (code allows 0.5 s)
THROW_TIME, THROW_REACH = 0.4, 4.0  # APPROX; the fastest 5% of logged releases leave the hand above 4.2 m/s
THROW_SPEED = 6.0       # APPROX
# Off since v18: aim and speed above are guesses. Simulated throws hit 92% of the time and made half of
# all kills, while none of 117 logged enemy injuries (87 min, 22-23 Dec) came from loot. On again once measured.
THROWING = False
THROW_STUN = 2.0        # PhysGrabObjectImpactDetector: StateStunned.Set(2f)
STUN_MASS = (0.5, 1.0, 2.0, 3.5, 5.0)  # mass that stuns each EnemyType, -1.5 before the first moon

# EnemyParent.difficulty (prefab) decides who a level may pick (EnemyDirector.PickEnemies) and
# the orb a kill leaves behind (EnemyParent.Despawn), priced by the orb's Value preset.
TIERS = {
    1: ("spewer", "peeper", "shadow", "birthday", "tick", "duck", "gnome", "bella", "elsa"),
    2: ("rugrat", "bowtie", "gambit", "animal", "upscream", "hidden", "headgrab", "banger", "tumbler", "oogly",
        "heart", "virus", "mentalist"),
    3: ("snatcher", "huntsman", "clown", "cleanup", "reaper", "headman", "robe", "trudge", "loom"),
}
ORB = {1: (2000, 3000), 2: (3500, 4500), 3: (5500, 7500)}
NO_ORB = {"tick", "gnome", "banger"}  # EnemyHealth.spawnValuable off
GROUP = {"gnome": 4, "banger": 3}     # one spawn is a whole group


def level_roster(rng, level=5):
    """EnemyDirector.AmountSetup: how many of each tier a level starts with (levels 1-10)."""
    d = min(1.0, (level - 1) / 9)
    curves = {3: ((0, 1), (0.5, 2), (1, 3)), 2: ((0, 0), (0.2, 1), (0.5, 2), (0.8, 3), (1, 3)), 1: ((0, 1), (0.5, 2), (1, 2))}
    out = []
    for tier, keys in curves.items():
        n = next(int(a[1] + (b[1] - a[1]) * (d - a[0]) / (b[0] - a[0]) + 1e-9) for a, b in zip(keys, keys[1:]) if d <= b[0])
        for kind in rng.sample(TIERS[tier], n):
            out += [kind] * GROUP.get(kind, 1)
    return out


def orb(kind, rng):
    """Dollar value of the orb this enemy drops, or 0."""
    tier = next((t for t, kinds in TIERS.items() if kind in kinds), None)
    return 0 if tier is None or kind in NO_ORB else round(rng.uniform(*ORB[tier]) / 100) * 100


_LOOT = json.loads((Path(__file__).resolve().parent.parent / "data" / "valuables.json").read_text())


def loot_body(name):
    """(mass, fragility, durability) of a valuable."""
    return _LOOT.get(name) or (1.0, 50.0, 100.0)


def orb_name(worth):
    """EnemyParent.Despawn drops one of three orb prefabs, by the enemy's tier."""
    return "Small enemy orb" if worth <= 3000 else "Medium enemy orb" if worth <= 4500 else "Big enemy orb"


def break_loss(durability, base=0.1):
    """Share of its value a valuable loses in a hard knock (PhysGrabObjectImpactDetector.BreakHeavy:797):
    10% at durability 100, everything at 0. `base` is what a durable one would lose. BreakRPC:997
    destroys what is left below 15%. Orbs and diamonds have durability 0."""
    lost = base * (1 + 9 * (100 - durability) / 100)
    return 1.0 if lost > 0.85 else lost


def throw_damage(mass, fragility, multiplier):
    """PhysGrabObjectImpactDetector.cs:584-627, 1378-1394, 1637: harder and more fragile
    means a higher break level (1-3); damage = 10 x level x mass / 2 x multiplier."""
    force = fragility * 8 * THROW_SPEED
    level = 3 if force > 500 else 2 if force > 400 else 1 if force > 300 else 0
    return round(round(10 * level * mass * 0.5) * multiplier)


def throw_stuns(mass, enemy_type):
    return mass >= STUN_MASS[enemy_type] - 1.5


def throw_loss(mass):
    """Share of its value the loot loses on a hit: 20% tiny/small, 1/7 medium, 10% bigger.
    ponytail: size is guessed from weight, read volumeType if this ever matters."""
    return 0.2 if mass <= 1 else 1 / 7 if mass <= 3 else 0.1
