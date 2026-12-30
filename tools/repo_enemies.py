#!/usr/bin/env python3
"""Ported enemy/extraction state machines from decompiled R.E.P.O. code.

Sources (read /tmp/repodecomp_all):
  - EnemySlowWalker.cs  -> TrudgeSM (exact State enum, timers, transitions)
  - EnemyGnome.cs       -> GnomeSM  (Spawn/Idle/NoticeDelay/Notice/AttackMove/Attack/AttackDone)
  - ExtractionPoint.cs  -> ExtractionPointSM (Warning 3 s -> Extracting 5 s,
                           tube slam timing, hurt collider windows)

Damage hitboxes/animator events are not in the state scripts, so damage amounts
are marked APPROX and taken from docs/ENEMIES.md (can be calibrated later).
Pure Python, no game dependency; used by tools/sim_repo.py.
"""
from __future__ import annotations
import random

from repo_enemies_extra import VisionModel


class ExtractionPointSM:
    """ExtractionPoint.State subset ported from ExtractionPoint.cs.

    Idle -> (activate) -> Warning 3.0 s -> Extracting 5.0 s -> Complete.
    In Extracting: tubeSlamDownEval += 2*dt; at >0.8 tube hits (0.4 s).
    hurtColliders active while 0 < eval < 0.8 (first 0.4 s).
    hurtColliderMainTimer = 1 s counted only after tube hit (code), so main
    hurt collider activates ~1.4 s after Extracting starts and stays until end.
    """
    def __init__(self):
        self.state = "Idle"
        self.timer = 0.0
        self.tube_eval = 0.0
        self.tube_hit = False
        self.hurt_main_timer = 0.0
        self.hurt_colliders = False
        self.hurt_main = False
        self.completed = False
        self.hit_slam_done = False
        self.hit_main_done = False

    def activate(self):
        if self.state == "Idle":
            self.state = "Warning"
            self.timer = 3.0

    def update(self, dt, player_in_zone):
        dmg = 0.0
        self.hurt_colliders = False
        if self.state == "Warning":
            self.timer = max(0.0, self.timer - dt)
            if self.timer <= 0.0:
                self.state = "Extracting"
                self.timer = 5.0
                self.tube_eval = 0.0
                self.tube_hit = False
                self.hurt_main_timer = 1.0
                self.hurt_main = False
                self.hit_slam_done = False
                self.hit_main_done = False
        elif self.state == "Extracting":
            self.timer = max(0.0, self.timer - dt)
            if self.tube_eval < 1.0:
                self.tube_eval = min(1.0, self.tube_eval + 2.0 * dt)
            self.hurt_colliders = (0.0 < self.tube_eval < 0.8)
            if self.tube_eval > 0.8 and not self.tube_hit:
                self.tube_hit = True
            if self.tube_hit:
                if self.hurt_main_timer > 0.0:
                    self.hurt_main_timer = max(0.0, self.hurt_main_timer - dt)
                    if self.hurt_main_timer <= 0.0:
                        self.hurt_main = True
                if player_in_zone and (self.hurt_colliders or self.hurt_main):
                    # APPROX: tube slam / hurt collider damage (docs: up to ~99).
                    if self.hurt_colliders and not self.hit_slam_done:
                        dmg += 99.0; self.hit_slam_done = True
                    elif self.hurt_main and not self.hit_main_done:
                        dmg += 99.0; self.hit_main_done = True
            if self.timer <= 0.0:
                self.state = "Complete"
                self.completed = True
                self.hurt_main = False
                self.hurt_colliders = False
        return dmg


class TrudgeSM:
    """EnemySlowWalker state machine (Trudge). Timers/transitions ported 1:1.

    Ported states: Spawn, Idle, Roam, Notice, GoToPlayer, Sneak, Attack,
    LookUnderStart, LookUnderIntro, LookUnder, LookUnderAttack, LookUnderStop.
    Approximations: NavMesh points, attack
    hurtbox timing/damage, stuck-attack/look-under condition helper.
    """
    SPEED = 0.8          # GoToPlayer/Sneak OverrideAgent(0.8, 30, 0.2)
    SPEED_ROAM = 0.38    # prefab NavMeshAgent speed (Roam/Investigate)
    NOTICE_TIME = 1.0
    GOTO_TIMEOUT = 10.0
    ATTACK_WINDUP = 5.0  # StateAttack stateTimer = 5f
    LOOKUNDER_RANGE = 9.0
    ATTACK_RANGE = 5.2   # docs/ENEMIES.md (5 s mace slam)
    ATTACK_DAMAGE = 100.0  # APPROX (one-shot slam)
    BITE_DAMAGE = 35.0     # prefab Hurt Collider - LookUnderAttack
    BITE_COOLDOWN = 0.6    # StateLookUnderAttack stateTimer = 0.6f

    def __init__(self, rng=None):
        self.rng = rng or random.Random(1)
        self.state = "Spawn"
        self.timer = 0.0
        self.impulse = True
        self.attack_count = 0
        self.lookunder_attacks = 0
        self.destination = None
        self.lookunder_pos = None
        self.attack_hit_done = False
        self.bite_cd = 0.0
        self.moving_timer = 0.0
        self.last_pos = None
        self.alerted = False
        self.investigating = False
        self.vision = VisionModel(10.0, 2.0, 0.5, 4, 10, phys_object_radius=0.0, dot=0.15, dot_crouch=0.3, dot_crawl=0.4)  # prefab

    def enter(self, state):
        self.state = state
        self.impulse = True
        self.timer = 0.0
        self.investigating = state == "Investigate"

    def hear_noise(self, x, z):
        # EnemySlowWalker.OnInvestigate
        if self.state in ("Idle", "Roam", "Investigate"):
            self.destination = (x, z)
            self.enter("Investigate")

    def update(self, dt, ctx):
        """ctx: px,pz,player_crouch,player_visible,dist,facing,on_screen,
        move_to(x,z,speed,dt), random_goal(), damage(amount)."""
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        # track whether the enemy actually moved (Rigidbody.notMovingTimer analogue)
        if self.last_pos is None: self.last_pos = ctx["pos"]
        moved = ((ctx["pos"][0] - self.last_pos[0]) ** 2 + (ctx["pos"][1] - self.last_pos[1]) ** 2) ** 0.5
        self.moving_timer = 0.0 if moved > 0.02 * dt else self.moving_timer + dt
        self.last_pos = ctx["pos"]
        if self.bite_cd > 0: self.bite_cd = max(0.0, self.bite_cd - dt)

        seen = self.vision.update(dt, ctx["player_visible"], dist, ctx["player_crouch"],
                                  ctx.get("carrying", False), facing=ctx.get("facing", 1.0))
        if seen and self.state in ("Idle", "Roam", "Investigate"):  # OnVision
            self.alerted = True
            self.enter("Notice" if ctx.get("on_screen", True) else "Sneak")
        s = self.state
        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = 1.0
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse: self.impulse = False; self.timer = 1.0
            self.timer -= dt
            if self.timer <= 0: self.enter("Roam")
        elif s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.destination = ctx["random_goal"]()
                if self.destination is None:
                    self.timer = 1.0
                    return dmg
            else:
                if self.destination is None:
                    self.enter("Idle"); return dmg
                ctx["move_to"](self.destination[0], self.destination[1], self.SPEED_ROAM, dt)
                if self.moving_timer > 3.0: self.timer -= dt
                if self.timer <= 0:
                    self.enter("Idle"); return dmg
                if dist < 1.0:
                    pass
                dgoal = ((ctx["pos"][0] - self.destination[0]) ** 2 + (ctx["pos"][1] - self.destination[1]) ** 2) ** 0.5
                if dgoal < 1.0: self.enter("Idle")
            if self.destination is not None and ctx["dist_to"](self.destination) < 1.0:
                self.enter("Idle")
        elif s == "Investigate":
            if self.impulse: self.impulse = False; self.timer = 5.0
            ctx["move_to"](self.destination[0], self.destination[1], self.SPEED_ROAM, dt)
            if self.moving_timer > 2.0: self.timer -= dt
            if self.timer <= 0 or ctx["dist_to"](self.destination) < 1.0:
                self.enter("Idle")
        elif s == "Notice":
            if self.impulse: self.impulse = False; self.timer = 1.0
            self.timer -= dt
            if self.timer <= 0: self.enter("GoToPlayer")
        elif s == "Sneak":
            if self.impulse: self.impulse = False; self.timer = 2.0
            ctx["move_to"](px, pz, self.SPEED, dt)
            self.timer = 10.0 if seen else self.timer - dt
            if self.timer <= 0: self.alerted = False; self.enter("Idle")
            elif dist < 5.0: self.enter("GoToPlayer")
            elif ctx.get("on_screen", True): self.enter("Notice")
        elif s == "GoToPlayer":
            self.alerted = True
            if self.impulse:
                self.impulse = False; self.timer = self.GOTO_TIMEOUT
            ctx["move_to"](px, pz, self.SPEED, dt)
            self.timer -= dt
            if seen:
                self.timer = max(self.timer, self.GOTO_TIMEOUT)  # OnVision refresh
            if self.timer <= 0:
                self.alerted = False; self.enter("Idle")
            elif dist < 8.0 and self.timer > 1.5:
                self.enter("Attack")
            elif ctx.get("player_crawl", False) and dist < self.LOOKUNDER_RANGE and ctx["player_visible"]:
                self.lookunder_pos = (px, pz)
                self.enter("LookUnderStart")
            elif self.moving_timer > 3.0:
                self.alerted = False; self.enter("Idle")
        elif s == "Attack":
            # 5 s mace windup; stateTimer = 5f, attackCount++
            if self.impulse:
                self.impulse = False; self.timer = self.ATTACK_WINDUP
                self.attack_count += 1; self.attack_hit_done = False
            self.timer -= dt
            # APPROX: mace slam lands when state ends / at windup completion
            if self.timer <= self.ATTACK_WINDUP - 4.5 and not self.attack_hit_done:
                self.attack_hit_done = True
                if dist <= self.ATTACK_RANGE:
                    dmg += self.ATTACK_DAMAGE
            if self.timer <= 0:
                self.alerted = False; self.enter("Idle")
        elif s == "LookUnderStart":
            if self.impulse:
                self.impulse = False; self.timer = 1.0
                self.lookunder_pos = (px, pz)
            if not ctx.get("player_crawl", False):
                self.enter("GoToPlayer")
            else:
                lx, lz = self.lookunder_pos or (px, pz)
                ctx["move_to"](lx, lz, self.SPEED, dt)
                dl = ((ctx["pos"][0] - lx) ** 2 + (ctx["pos"][1] - lz) ** 2) ** 0.5
                if dl < 0.5:
                    self.timer -= dt
                    if self.timer <= 0: self.enter("LookUnderIntro")
                elif self.moving_timer > 3.0:
                    self.enter("Idle")
        elif s == "LookUnderIntro":
            if self.impulse:
                self.impulse = False; self.timer = 1.0; self.lookunder_attacks = 0
            self.timer -= dt
            if self.timer <= 0: self.enter("LookUnder")
        elif s == "LookUnder":
            if self.impulse:
                self.impulse = False; self.timer = 3.0
                return dmg
            self.timer -= dt
            if not ctx.get("player_crawl", False):
                self.enter("LookUnderStop")
            elif (self.timer < 2.75 and self.lookunder_attacks < 10 and dist < 3.0):
                self.enter("LookUnderAttack")
            elif self.timer <= 0 or self.lookunder_attacks >= 10:
                self.enter("LookUnderStop")
        elif s == "LookUnderAttack":
            if self.impulse:
                self.impulse = False
                self.lookunder_attacks += 1
                self.timer = self.BITE_COOLDOWN
                self.bite_hit_done = False
            self.timer -= dt
            if not self.bite_hit_done and self.timer <= self.BITE_COOLDOWN * 0.5:
                self.bite_hit_done = True
                if dist < 3.0: dmg += self.BITE_DAMAGE
            if self.timer <= 0:
                if ctx.get("player_crawl", False): self.enter("LookUnder")
                else: self.enter("LookUnderStop")
        elif s == "LookUnderStop":
            if self.impulse:
                self.impulse = False; self.timer = 1.0
            self.timer -= dt
            if self.timer <= 0:
                self.alerted = False; self.enter("Idle")
        return dmg


class GnomeSM:
    """EnemyGnome state machine ported from EnemyGnome.cs.

    Spawn 1 s -> Idle -> NoticeDelay rand(0,1) -> Notice 0.5 s -> AttackMove
    -> Attack 3 s -> AttackDone 1 s -> attackCooldown 2 s -> AttackMove.
    Speed random 2.6..3 m/s (Start Random.Range(speedMin,speedMax), prefab values).
    Approximations: GnomeDirector multi-gnome attack positions, MoveUnder/
    MoveOver/MoveBack special traversal, exact animation hit frames.
    """
    NOTICE_DELAY = (0.0, 1.0)
    NOTICE_TIME = 0.5
    ATTACK_TIME = 3.0
    ATTACK_DONE_TIME = 1.0
    ATTACK_COOLDOWN = 2.0
    ATTACK_RANGE = 1.7
    DAMAGE_PER_HIT = 10.0   # prefab HurtCollider.playerDamage

    def __init__(self, rng=None):
        self.rng = rng or random.Random(2)
        self.speed = self.rng.uniform(2.6, 3.0)
        self.state = "Spawn"
        self.impulse = True
        self.timer = 0.0
        self.attack_cooldown = 0.0
        self.hit_done = False
        self.alerted = False
        self.investigating = False
        self.repath = 0.0
        self.dest = None
        self.idle_anchor = None
        self.vision = VisionModel()

    def enter(self, state):
        self.state = state; self.impulse = True; self.timer = 0.0

    def hear_noise(self, x, z):
        # EnemyGnomeDirector.Investigate moves the group's idle position to the noise
        if self.state in ("Idle", "Move") and not self.alerted:
            self.idle_anchor = (x, z); self.investigating = True
            self.enter("Move")

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        if self.attack_cooldown > 0: self.attack_cooldown = max(0.0, self.attack_cooldown - dt)
        seen = self.vision.update(dt, ctx["player_visible"], dist, ctx["player_crouch"],
                                  ctx.get("carrying", False), facing=ctx.get("facing", 1.0))
        s = self.state
        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = 1.0
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False
                if self.idle_anchor is None: self.idle_anchor = ctx["pos"]
            # EnemyGnome.OnVision -> director SetTarget
            if self.alerted or seen:
                self.alerted = True
                self.enter("NoticeDelay")
            else:
                d_anchor = ((ctx["pos"][0] - self.idle_anchor[0]) ** 2 + (ctx["pos"][1] - self.idle_anchor[1]) ** 2) ** 0.5
                if d_anchor > 2.0:
                    self.enter("Move")
        elif s == "Move":
            if self.impulse:
                self.impulse = False; self.dest = self.idle_anchor
            if self.dest is None:
                self.enter("Idle")
            else:
                ctx["move_to"](self.dest[0], self.dest[1], self.speed, dt)
                if self.alerted or seen:
                    self.alerted = True; self.enter("NoticeDelay")
                elif ctx["dist_to"](self.dest) <= 0.5:
                    self.investigating = False; self.enter("Idle")
        elif s == "NoticeDelay":
            if self.impulse:
                self.impulse = False
                self.timer = self.rng.uniform(*self.NOTICE_DELAY)
            self.timer -= dt
            if self.timer <= 0: self.enter("Notice")
        elif s == "Notice":
            if self.impulse:
                self.impulse = False; self.timer = self.NOTICE_TIME
            self.timer -= dt
            if self.timer <= 0: self.enter("AttackMove")
        elif s == "AttackMove":
            if self.impulse:
                self.impulse = False
                self.repath = 0.0; self.dest = None
            self.repath -= dt
            if self.repath <= 0 or self.dest is None:
                # AttackPositionLogic: ~0.7 m off target along an angle; use point 0.8 m from player
                ang = self.rng.uniform(0, 6.283)
                self.dest = (px + __import__("math").cos(ang) * 0.8, pz + __import__("math").sin(ang) * 0.8)
                self.repath = 0.4
            ctx["move_to"](self.dest[0], self.dest[1], self.speed, dt)
            if not self.alerted:
                self.enter("Move")
            elif self.attack_cooldown <= 0 and (dist <= self.ATTACK_RANGE or ctx["dist_to"](self.dest) <= 0.35):
                self.enter("Attack")
        elif s == "Attack":
            if self.impulse:
                self.impulse = False; self.timer = self.ATTACK_TIME; self.hit_done = False
            self.timer -= dt
            # One hit per swing: prefab playerDamageCooldown is 999 s and only
            # clears when the collider is disabled. APPROX: hit lands in range.
            if dist <= self.ATTACK_RANGE + 0.25 and not self.hit_done:
                dmg += self.DAMAGE_PER_HIT; self.hit_done = True
            if self.timer <= 0:
                self.enter("AttackDone")
        elif s == "AttackDone":
            if self.impulse:
                self.impulse = False; self.timer = self.ATTACK_DONE_TIME
            self.timer -= dt
            if self.timer <= 0:
                self.attack_cooldown = self.ATTACK_COOLDOWN
                self.enter("AttackMove")
        return dmg


if __name__ == "__main__":
    # Tiny transition self-test / documentation trace.
    ex = ExtractionPointSM(); ex.activate(); print("Extraction start", ex.state, ex.timer)
    log = []
    t = 0.0; prev = (ex.state, ex.hurt_colliders, ex.hurt_main, ex.completed)
    while ex.state != "Complete" and t < 10:
        d = ex.update(0.05, True); t += 0.05
        cur = (ex.state, ex.hurt_colliders, ex.hurt_main, ex.completed)
        if cur != prev: log.append((round(t, 2), cur, d)); prev = cur
    print("Extraction transitions:", log)

    calls = {"move": 0}
    def mkctx(x, z, px, pz, crouch=False, vis=True, rng=random.Random(3)):
        return {"px": px, "pz": pz, "pos": (x, z), "player_crouch": crouch,
                "player_visible": vis, "dist": ((x - px) ** 2 + (z - pz) ** 2) ** 0.5,
                "on_screen": True,
                "move_to": lambda tx, tz, sp, dt: calls.__setitem__("move", calls["move"] + 1),
                "random_goal": lambda: (px + 5, pz + 2),
                "random_goal_near_player": lambda: (px + 2, pz),
                "dist_to": lambda p: ((x - p[0]) ** 2 + (z - p[1]) ** 2) ** 0.5,
                "damage": lambda a: None}

    sm = TrudgeSM(); log = []; prev = sm.state; t = 0.0
    for _ in range(500):
        ctx = mkctx(8.0, 0.0, 0.0, 0.0, crouch=False, vis=True)
        sm.update(0.05, ctx); t += 0.05
        if sm.state != prev: log.append((round(t, 2), sm.state)); prev = sm.state
        if sm.state == "Attack": break
    print("Trudge transitions:", log[:12])

    gn = GnomeSM(random.Random(4)); log = []; prev = gn.state; t = 0.0
    for _ in range(500):
        ctx = mkctx(2.0, 0.0, 0.0, 0.0, vis=True)
        gn.update(0.05, ctx); t += 0.05
        if gn.state != prev: log.append((round(t, 2), gn.state)); prev = gn.state
    print("Gnome transitions:", log[:14])
