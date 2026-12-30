#!/usr/bin/env python3
"""Additional enemy state machines ported from decompiled R.E.P.O. code.

Sources (read /private/tmp/repodecomp_all):
  EnemyRobe.cs            -> RobeSM
  EnemyHunter.cs          -> HunterSM (Huntsman)
  EnemyBombThrower.cs + EnemyBombThrowerHead.cs -> BombThrowerSM (Cleanup Crew)
  EnemyBeamer.cs          -> BeamerSM (Clown/Beamer)
  Enemy.cs + EnemyStateChaseBegin/Chase/ChaseSlow/LookUnder/Sneak + EnemyHeadController.cs
                          -> HeadmanSM (shared Enemy state machine)
  EnemySnatcher.cs        -> SnatcherSM (core state subset + front punch/back kick/tongue timings)
  EnemyVision.cs          -> VisionModel (sight ticks, crouch thresholds, close triggers)

Values marked "prefab" were read from the installed game's serialized prefabs
(resources.assets, build of 2026-11-28; see docs/PREFAB_VALUES.md). Values still
marked APPROX come from docs/ENEMIES.md or the live-bot enemy profiles. State names, timers, transition order and attack
tell/recover timings that ARE code literals are ported 1:1.
"""
from __future__ import annotations
import math
import random


# ---------------------------------------------------------------------------
# EnemyVision port
# ---------------------------------------------------------------------------
class VisionModel:
    """EnemyVision sighting accumulator (EnemyVision.cs).

    Polls every 0.25 s; standing needs VisionsToTrigger=4 sightings, crouch 10,
    crawl 20. Close range (3.5 m standing / 2.0 m crouched) triggers instantly.
    `crouch` is 0 standing, 1 crouched or tumbling (EnemyVision.cs:236-240),
    2 crawling, i.e. crouched where standing up is blocked (under furniture).
    LOS is supplied by the caller (ctx['player_visible']); held loot can be
    sensed up to 10 m (PhysObjectVision) like the game. `facing` is the dot of
    the enemy's forward and the direction to the player (ctx['facing']).
    """
    DOT_PHYS_OBJECT = 0.4  # PhysObjectVisionDot

    def __init__(self, distance=10.0, close=3.5, close_crouch=2.0,
                 triggers=4, triggers_crouch=10, check_time=0.25,
                 phys_object_radius=10.0, dot=0.4, dot_crouch=0.6,
                 dot_crawl=0.9, triggers_crawl=20):
        self.dots = (dot, dot_crouch, dot_crawl)  # VisionDotStanding / Crouch / Crawl
        self.distance = distance
        self.close = close
        self.close_crouch = close_crouch
        self.needs = (max(1, triggers), max(1, triggers_crouch), max(1, triggers_crawl))
        self.check_time = check_time
        self.phys_object_radius = phys_object_radius
        self.acc = 0.0
        self.count = 0
        self.triggered = False

    def reset(self):
        self.acc = 0.0
        self.count = 0
        self.triggered = False

    def update(self, dt, visible, dist, crouch, carrying=False, force=False, facing=1.0):
        if force:
            self.count = self.needs[int(crouch)]
            self.triggered = True
            return True
        self.acc += dt
        if self.acc < self.check_time:
            return self.triggered
        self.acc -= self.check_time
        if not visible:
            self.count = 0
            self.triggered = False
            return False
        in_cone = facing >= self.dots[int(crouch)]
        holds_seen = carrying and dist <= self.phys_object_radius and facing >= self.DOT_PHYS_OBJECT
        can_sense = (dist <= self.distance and in_cone) or holds_seen
        close = dist <= (self.close_crouch if crouch else self.close)
        if not (can_sense or close):
            self.count = 0
            self.triggered = False
            return False
        need = self.needs[int(crouch)]
        if close:
            self.count = need
            self.triggered = True
        else:
            self.count += 1
            self.triggered = self.count >= need
        return self.triggered


def _dist(ax, az, bx, bz):
    return math.hypot(ax - bx, az - bz)


class _BaseSM:
    """Shared timing/movement bookkeeping for the ported SMs."""
    HEAR_MULT = 1.0  # EnemyStateInvestigate.rangeMultiplier (prefab)

    def __init__(self, rng=None):
        self.rng = rng or random.Random(1)
        self.state = "Spawn"
        self.impulse = True
        self.timer = 0.0
        self.timer_max = 0.0
        self.alerted = False
        self.aiming = False
        self.investigating = False
        self.done = False
        self.last_pos = None
        self.moving_timer = 0.0
        self.target_pos = None

    def enter(self, state):
        self.state = state
        self.impulse = True
        self.timer = 0.0
        self.timer_max = 0.0
        self.moving_timer = 0.0  # Rigidbody.notMovingTimer = 0 when a state starts to walk

    def tick_timers(self, ctx, dt, count_when_static_gt=None):
        pos = ctx["pos"]
        if self.last_pos is None:
            self.last_pos = pos
        moved = _dist(pos[0], pos[1], self.last_pos[0], self.last_pos[1])
        self.moving_timer = 0.0 if moved > 0.02 * dt else self.moving_timer + dt
        self.last_pos = pos
        return moved

    def tick_simple(self, ctx, dt, seconds, slow_when_not_moving=False):
        """stateTimer mechanics: --dt; optionally only counts when not moving
        (used by Roam/Investigate in several decompiled states)."""
        if slow_when_not_moving and self.moving_timer <= 1.0:
            return
        self.timer -= dt


# ---------------------------------------------------------------------------
# Robe (EnemyRobe.cs)
# ---------------------------------------------------------------------------
class RobeSM(_BaseSM):
    SPEED_ROAM = 1.2          # prefab NavMeshAgent speed (telemetry Roaming median 1.2)
    SPEED_STARED = 25.0       # MoveTowardPlayer: Lerp(DefaultSpeed, 25, lerp)
    STARE_TIME = 4.0          # overrideAgentLerp += dt / 4 while the player looks at it
    SPEED_LOOKSTART = 3.0     # EnemyRobe.StateLookUnderStart OverrideAgent(3f, 10f)
    SPEED_SEEK = 3.0          # EnemyRobe.StateSeekPlayer OverrideAgent(3f, 3f)
    ATTACK_RANGE = 2.0        # StateTargetPlayer: dist < 2f -> StateAttack
    ATTACK_TIME = 2.0         # StateAttack stateTimer = 2f
    ATTACK_DAMAGE = 100.0     # prefab HurtCollider.playerDamage
    LOOK_START_RANGE = 4.0    # APPROX (EnemyLookUnderCondition trigger)
    LOOK_UNDER_RANGE = 2.5    # StateLookUnder: dist < 2.5f -> LookUnderAttack
    LOOK_DAMAGE = 50.0        # animation "Robe Look Under Attack" sets playerDamage 50
    LOOK_FORCE, LOOK_TUMBLE = 10.0, 2.0  # same animation: playerTumbleForce, playerTumbleTime
    ATTACK_RADIUS = 2.3       # APPROX hit box
    IDLE_BREAK = (45.0, 90.0)

    def __init__(self, rng=None):
        super().__init__(rng)
        self.vision = VisionModel(10.0, 2.0, 0.5, 4, 10, phys_object_radius=0.0, dot=0.15, dot_crouch=0.3, dot_crawl=0.4)  # prefab
        self.stare = 0.0
        self.idle_break_timer = self.rng.uniform(*self.IDLE_BREAK)
        self.chase_time = 0.0
        self.look_pos = None
        self.attack_hit = False
        self.seek_dest = None
        self.noise_pos = None

    def hear_noise(self, x, z):
        # OnInvestigate (SemiFunc.EnemyInvestigate -> EnemyRobe.OnInvestigate)
        if self.state in ("Idle", "Roam", "Investigate"):
            self.noise_pos = (x, z)
            if self.state != "Investigate":
                self.enter("Investigate")
            else:
                self.target_pos = (x, z); self.timer = 5.0
        elif self.state == "SeekPlayer":
            self.seek_dest = (x, z)

    def _on_vision(self, ctx):
        if self.state in ("Idle", "Roam", "Investigate", "SeekPlayer", "Leave"):
            self.enter("TargetPlayer")
        elif self.state == "TargetPlayer":
            self.timer = max(self.timer, 1.0)

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        self.idle_break_timer -= dt
        if self.idle_break_timer <= 0:
            self.idle_break_timer = self.rng.uniform(*self.IDLE_BREAK)
        seen = self.vision.update(dt, ctx["player_visible"], dist, ctx["player_crouch"],
                                  ctx.get("carrying", False), facing=ctx.get("facing", 1.0))
        if seen:
            self._on_vision(ctx)
        s = self.state
        self.alerted = s in ("Investigate", "TargetPlayer", "LookUnderStart", "LookUnder",
                             "LookUnderAttack", "LookUnderStop", "SeekPlayer", "Attack")
        self.investigating = s == "Investigate"
        self.aiming = s in ("Attack", "LookUnderAttack")

        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = 3.0
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(2.0, 5.0)
                self.chase_time = 0.0
            self.timer -= dt
            if self.timer <= 0 or seen:
                self.enter("Roam" if not seen else "TargetPlayer")
        elif s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.target_pos = ctx["random_goal"]()
            if self.target_pos is None:
                self.enter("Idle")
            else:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED_ROAM, dt)
                if self.moving_timer > 2.0: self.timer -= dt
                if self.timer <= 0 or ctx["dist_to"](self.target_pos) < 1.0 or seen:
                    self.enter("TargetPlayer" if seen else "Idle")
        elif s == "Investigate":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.target_pos = self.noise_pos if self.noise_pos is not None else ctx["random_goal"]()
                self.noise_pos = None
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED_ROAM, dt)
                if self.moving_timer > 2.0 or ctx["dist_to"](self.target_pos) < 2.0:
                    self.timer -= dt
                if ctx["dist_to"](self.target_pos) < 2.0 or self.timer <= 0 or seen:
                    self.enter("TargetPlayer" if seen else "Idle")
        elif s == "TargetPlayer":
            if self.impulse:
                self.impulse = False; self.timer = 2.0; self.chase_time = 0.0
            self.chase_time += dt
            self.stare = min(1.0, self.stare + dt / self.STARE_TIME) if ctx.get("on_screen") else 0.0
            ctx["move_to"](px, pz, self.SPEED_ROAM + (self.SPEED_STARED - self.SPEED_ROAM) * self.stare, dt)
            if dist < self.ATTACK_RANGE:
                self.enter("Attack"); return dmg
            self.timer -= dt
            if self.timer <= 0:
                self.seek_dest = (px, pz); self.enter("SeekPlayer"); return dmg
            if self.chase_time >= 10.0 and self.timer <= 1.0:
                self.enter("Leave"); return dmg
            if self.moving_timer > 3.0:
                self.seek_dest = (px, pz); self.enter("SeekPlayer"); return dmg
            if ctx.get("player_crawl", False) and dist <= self.LOOK_START_RANGE and ctx["player_visible"]:
                self.look_pos = (px, pz); self.enter("LookUnderStart")
        elif s == "Attack":
            if self.impulse:
                self.impulse = False; self.timer = self.ATTACK_TIME; self.attack_hit = False
            self.timer -= dt
            if not self.attack_hit and self.timer <= self.ATTACK_TIME * 0.5:
                self.attack_hit = True
                if dist <= self.ATTACK_RADIUS:
                    dmg += self.ATTACK_DAMAGE
            if self.timer <= 0:
                self.seek_dest = (px, pz); self.enter("SeekPlayer")
        elif s == "LookUnderStart":
            if self.impulse:
                self.impulse = False; self.timer = 2.0
                self.look_pos = (px, pz)
            lx, lz = self.look_pos or (px, pz)
            ctx["move_to"](lx, lz, self.SPEED_LOOKSTART, dt)
            if ctx["dist_to"]((lx, lz)) < 1.0:
                self.timer -= dt
                if self.timer <= 0:
                    self.enter("LookUnder")
            elif self.moving_timer > 3.0:
                self.seek_dest = (px, pz); self.enter("SeekPlayer")
        elif s == "LookUnder":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
            self.timer -= dt
            if not ctx.get("player_crawl", False):
                self.enter("LookUnderStop"); return dmg
            if dist < self.LOOK_UNDER_RANGE:
                self.enter("LookUnderAttack")
            elif self.timer <= 0:
                self.enter("LookUnderStop")
        elif s == "LookUnderAttack":
            if self.impulse:
                self.impulse = False; self.timer = 2.0; self.attack_hit = False
            self.timer -= dt
            if not self.attack_hit and self.timer <= 1.7:
                self.attack_hit = True
                if dist <= 2.8 and ctx.get("player_crawl", False):
                    dmg += self.LOOK_DAMAGE
                    if "knock" in ctx:
                        k = self.LOOK_FORCE / max(dist, 0.05)
                        ctx["knock"](self.LOOK_TUMBLE, (px - ctx["pos"][0]) * k, (pz - ctx["pos"][1]) * k)
            if self.timer <= 0:
                self.enter("LookUnder" if ctx.get("player_crawl", False) else "LookUnderStop")
        elif s == "LookUnderStop":
            if self.impulse:
                self.impulse = False; self.timer = 2.0
            self.timer -= dt
            if self.timer <= 0:
                self.seek_dest = (px, pz); self.enter("SeekPlayer")
        elif s == "SeekPlayer":
            if self.impulse:
                self.impulse = False; self.timer = 20.0
                if self.seek_dest is None or ctx["dist_to"](self.seek_dest) < 2.0:
                    self.seek_dest = ctx["random_goal_near_player"]()
            if self.seek_dest is not None:
                ctx["move_to"](self.seek_dest[0], self.seek_dest[1], self.SPEED_SEEK, dt)
                if ctx["dist_to"](self.seek_dest) < 1.0:
                    self.seek_dest = ctx["random_goal_near_player"]()
            self.timer -= dt
            if self.moving_timer > 3.0 or self.timer <= 0:
                self.enter("Roam")
        elif s == "Leave":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.target_pos = ctx["far_goal"]()
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], 2.5, dt)
                if self.moving_timer > 2.0: self.timer -= dt
                if ctx["dist_to"](self.target_pos) < 1.0 or self.timer <= 0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        return dmg


# ---------------------------------------------------------------------------
# Huntsman (EnemyHunter.cs)
# ---------------------------------------------------------------------------
class HunterSM(_BaseSM):
    """Blind: the Hunter prefab has no EnemyVision component. It reacts only to
    noise (OnInvestigate) and to being touched (OnTouchPlayer)."""
    HEAR_MULT = 5.0             # prefab: sprint steps heard at 25 m, walking at 5 m
    TOUCH_RANGE = 1.0           # APPROX body contact
    TRACK_RADIUS = 1.5          # InvestigateTransformGet OverlapSphere(point, 1.5f)
    SPEED = 1.2                 # prefab NavMeshAgent speed (telemetry Roaming p90 1.2)
    MAX_SHOTS = 4               # shotsFiredMax = 4
    SHOT_RANGE = 50.0           # SphereCastAll(..., 50f)
    SHOT_DAMAGE = 100.0         # telemetry player_damaged event: Huntsman damage=100
    SHOT_RADIUS = 1.0
    SHOT_RADIUS_FAST = 1.5
    AIM_FAST = 0.5              # StateAim: shootFast -> 0.5f
    AIM_MIN, AIM_MAX = 0.25, 1.0
    THINK_RANGE = 12.0          # StateInvestigate: direction.magnitude < 12f

    def __init__(self, rng=None):
        super().__init__(rng)
        self.shoot_fast = False
        self.investigate_point = None
        self.shots_fired = 0
        self.shoot_hit_done = False
        self.hit_radius = 1.0
        self.tracking = False
        self.leave_noises = 0
        self.leave_noise_t = 0.0

    def hear_noise(self, x, z):
        # EnemyHunter.OnInvestigate
        d = _dist(x, z, *self.last_pos) if self.last_pos else 99.0
        if (self.state in ("Idle", "Roam", "InvestigateWalk")
                or (self.state == "ShootEnd" and self.shots_fired < self.MAX_SHOTS)
                or (self.state == "Leave" and self.leave_noises >= 3)):
            self.investigate_point = (x, z)
            self.shoot_fast = d < 4.0
            self.enter("Investigate")
        elif self.state == "Leave" and d < 5.0:
            self.leave_noises += 1
            self.leave_noise_t = 3.0

    def _shot_hits(self, ctx):
        """Sphere cast from the gun through the aimed point, up to 50 m."""
        if not ctx["player_visible"] or ctx["dist"] > self.SHOT_RANGE:
            return False
        ex, ez = ctx["pos"]; ax, az = self.investigate_point
        n = _dist(ax, az, ex, ez)
        if n < 1e-6 or ctx["dist"] <= self.hit_radius:
            return True
        ux, uz = (ax - ex) / n, (az - ez) / n
        rx, rz = ctx["px"] - ex, ctx["pz"] - ez
        return rx * ux + rz * uz > 0 and abs(rx * uz - rz * ux) <= self.hit_radius

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        if dist < self.TOUCH_RANGE and self.state in (
                "Idle", "Roam", "InvestigateWalk", "ShootEnd", "LeaveStart", "Leave"):
            self.shoot_fast = True; self.tracking = True
            self.investigate_point = (px, pz)
            self.enter("Aim")
        self.leave_noise_t -= dt
        if self.leave_noise_t <= 0: self.leave_noises = 0
        s = self.state
        self.alerted = s in ("Investigate", "InvestigateWalk", "Aim", "Shoot", "ShootEnd",
                             "LeaveStart", "Leave")
        self.aiming = s in ("Aim", "Shoot")
        self.investigating = s in ("Investigate", "InvestigateWalk")
        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = 1.0
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(2.0, 8.0)
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Roam")
        elif s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.target_pos = ctx["random_goal"]()
            if self.target_pos is None:
                self.enter("Idle")
            else:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED, dt)
                if self.moving_timer > 1.0: self.timer -= dt
                if self.timer <= 0 or ctx["dist_to"](self.target_pos) < 1.0:
                    self.enter("Idle")
        elif s == "Investigate":
            # StateInvestigate: if point within 12m and LOS clear -> Aim, else walk.
            if self.impulse:
                self.impulse = False
                ip = self.investigate_point or (px, pz)
                self.tracking = _dist(ip[0], ip[1], px, pz) <= self.TRACK_RADIUS
                in_range = ctx["dist_to"](ip) < self.THINK_RANGE
                clear = ctx["line_clear"](ctx["pos"][0], ctx["pos"][1], ip[0], ip[1])
                if in_range and clear:
                    self.enter("Aim")
                else:
                    self.enter("InvestigateWalk")
        elif s == "InvestigateWalk":
            if self.impulse:
                self.impulse = False; self.timer = 1.0
            ip = self.investigate_point or (px, pz)
            ctx["move_to"](ip[0], ip[1], self.SPEED, dt)
            if self.moving_timer > 1.0: self.timer -= dt
            if self.timer <= 0 or ctx["dist_to"](ip) < 1.0:
                self.enter("Idle")
        elif s == "Aim":
            if self.impulse:
                self.impulse = False
                self.timer = self.AIM_FAST if self.shoot_fast else self.rng.uniform(self.AIM_MIN, self.AIM_MAX)
            if self.tracking and ctx["player_visible"]:
                self.investigate_point = (px, pz)
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Shoot")
        elif s == "Shoot":
            if self.impulse:
                self.impulse = False
                self.timer = 2.0
                self.shoot_hit_done = False
                self.hit_radius = (self.SHOT_RADIUS_FAST if self.shoot_fast
                                   else (0.5 if ctx["dist_to"](self.investigate_point or (px, pz)) > 10 else 1.0))
            if not self.shoot_hit_done:
                self.shoot_hit_done = True
                if self._shot_hits(ctx):
                    dmg += self.SHOT_DAMAGE
            self.timer -= dt
            if self.timer <= 0:
                self.enter("ShootEnd")
        elif s == "ShootEnd":
            if self.impulse:
                self.impulse = False; self.timer = 2.0
                self.shots_fired += 1
            self.timer -= dt
            if self.timer <= 0:
                if self.shots_fired >= self.MAX_SHOTS:
                    self.enter("LeaveStart")
                else:
                    self.enter("Idle")
        elif s == "LeaveStart":
            if self.impulse:
                self.impulse = False; self.timer = 3.0
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Leave")
        elif s == "Leave":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.shots_fired = 0
                self.target_pos = ctx["far_goal"]()
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], 2.0, dt)
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Idle")  # EnemyHunter.StateLeave ends in Idle
        return dmg


# ---------------------------------------------------------------------------
# Cleanup Crew (EnemyBombThrower.cs + EnemyBombThrowerHead.cs)
# ---------------------------------------------------------------------------
class BombThrowerSM(_BaseSM):
    SPEED = 1.0                 # telemetry Roaming median/p90 ~1.0 m/s
    SPEED_FAST = 2.0            # EnemyBombThrower.AgentMoveFast OverrideAgent(2f, 15f, 0.1f)
    NOTICE_TIME = 2.0           # StateNotice stateTimer = 2f
    GOTO_TIMEOUT = 5.0          # StateGotoPlayer stateTimer = 5f (ticks when vision blocked)
    BACKAWAY_TIME = 1.0         # StateBackAwayPlayer stateTimer = 1f
    BACKAWAY_HEAD_TIME = 3.0    # StateBackAwayHead stateTimer = 3f
    ATTACK_TIME = 2.0           # StateAttack stateTimer = 2f
    MELEE_TIME = 2.0            # StateMelee stateTimer = 2f
    LEAVE_TIME = 5.0
    ATTACK_RANGE_MIN, ATTACK_RANGE_MAX = 4.0, 6.0
    MELEE_RANGE = 2.5
    MELEE_CHARGE = 1.0
    MELEE_COOLDOWN = 2.0
    MELEE_DAMAGE = 20.0         # prefab HurtCollider.playerDamage
    HEAD_SPAWN_TIME = 2.0       # EnemyBombThrowerHead.StateSpawn stateTimer = 2f
    HEAD_ACTIVE_TIME = 5.0      # StateActive stateTimer = 5f
    HEAD_EXPLODE_TIME = 1.0     # StateExplode stateTimer = 1f
    # Launch: impulse 20, mass 1, Lerp(forward, up, 0.3) => 14 m/s forward, 6 m/s up;
    # gravity 9.81 + 15 (CustomGravity), ~1.5 m start height => lands ~9 m ahead.
    HEAD_LAUNCH = 9.0           # APPROX: stops at walls, no bounce or roll
    # Hop: impulse 15 at Lerp(dir, up, 0.8) => 3 m/s forward for ~1 s, once per second,
    # only while the target is more than 2 m away (EnemyBombThrowerHead.StateActive).
    HEAD_HOP = 2.9
    HEAD_HOP_RANGE = 2.0
    EXPLOSION_RADIUS = 3.0      # prefab hurt sphere 1.5 m x explosion size 2; 75 damage in the first 0.2 s only
    EXPLOSION_DAMAGE = 75.0     # EnemyBombThrowerHead.cs:410 Spawn(pos, 2f, 75, 30, 4f)
    HEAD_COOLDOWN = 0.5         # headAttackCooldown = 0.5f

    def __init__(self, rng=None):
        super().__init__(rng)
        self.vision = VisionModel(10.0, 3.5, 2.0, 4, 10, dot=-1.0, dot_crouch=-1.0, dot_crawl=-1.0)  # prefab: sees all round
        self.melee_timer = 0.0
        self.melee_cooldown = 0.0
        self.melee_hit_done = False
        self.head_cooldown = 0.0
        self.head = None       # dict(pos, state, timer, active)
        self.throw_done = False
        self.noise_pos = None

    def hear_noise(self, x, z):
        # OnInvestigate (SemiFunc.EnemyInvestigate -> EnemyBombThrower.OnInvestigate)
        if self.state in ("Idle", "Roam", "Investigate"):
            self.noise_pos = (x, z)
            if self.state != "Investigate":
                self.enter("Investigate")
            else:
                self.target_pos = (x, z); self.timer = 5.0

    def _spawn_head(self, ctx):
        x, z = ctx["pos"]
        dx, dz = ctx["px"] - x, ctx["pz"] - z
        d = math.hypot(dx, dz) or 1.0
        clear = ctx.get("line_clear", lambda *a: True)
        far = self.HEAD_LAUNCH  # flies past the player unless something is in the way
        while far > 0.5 and not clear(x, z, x + dx / d * far, z + dz / d * far):
            far -= 0.5
        self.head = {"x": x + dx / d * far, "z": z + dz / d * far, "state": "Spawn",
                     "timer": self.HEAD_SPAWN_TIME, "impulse": True}

    def _update_head(self, ctx, dt, dmg):
        h = self.head
        if h is None:
            return dmg
        px, pz = ctx["px"], ctx["pz"]
        if h["state"] == "Spawn":
            if h["impulse"]:
                h["impulse"] = False; h["timer"] = self.HEAD_SPAWN_TIME
            h["timer"] -= dt
            if h["timer"] <= 0:
                h["state"] = "Active"; h["impulse"] = True
        elif h["state"] == "Active":
            if h["impulse"]:
                h["impulse"] = False; h["timer"] = self.HEAD_ACTIVE_TIME
                h["hop_cd"] = 0.5; h["v"] = (0.0, 0.0)
            h["timer"] -= dt; h["hop_cd"] -= dt
            if h["hop_cd"] <= 0:
                dx, dz = px - h["x"], pz - h["z"]
                dd = math.hypot(dx, dz)
                hop = self.HEAD_HOP if dd > self.HEAD_HOP_RANGE else 0.0
                clear = ctx.get("line_clear", lambda *a: True)
                while hop > 0.5 and not clear(h["x"], h["z"], h["x"] + dx / dd * hop, h["z"] + dz / dd * hop):
                    hop -= 0.5
                h["v"] = (dx / dd * hop, dz / dd * hop) if dd > 0 else (0.0, 0.0)
                h["hop_cd"] = 1.0
            h["x"] += h["v"][0] * dt; h["z"] += h["v"][1] * dt
            # No proximity trigger in the game: it only explodes when the timer ends.
            if h["timer"] <= 0:
                h["state"] = "Explode"; h["impulse"] = True
        elif h["state"] == "Explode":
            if h["impulse"]:
                h["impulse"] = False; h["timer"] = self.HEAD_EXPLODE_TIME
                if ctx.get("explosion"):
                    ctx["explosion"](h["x"], h["z"])
                # HurtCollider.cs:349: level geometry in between blocks the damage.
                if _dist(h["x"], h["z"], px, pz) <= self.EXPLOSION_RADIUS and \
                        ctx.get("line_clear", lambda *a: True)(h["x"], h["z"], px, pz):
                    dmg += self.EXPLOSION_DAMAGE
            h["timer"] -= dt
            if h["timer"] <= 0:
                self.head = None
                self.head_cooldown = 1.5  # 1 s regrow + 0.5 s attack cooldown
        return dmg

    def _try_melee_or_attack(self, ctx, dt):
        """AttackSetLogic + MeleeSetLogic from EnemyBombThrower.cs."""
        px, pz = ctx["px"], ctx["pz"]; dist = ctx["dist"]
        if self.head_cooldown <= 0 and self.head is None and ctx["player_visible"] and (
                self.moving_timer > 3.0 or (self.ATTACK_RANGE_MIN <= dist <= self.ATTACK_RANGE_MAX)):
            self.enter("Attack"); return True
        if self.melee_cooldown <= 0 and ctx["player_visible"] and dist <= self.MELEE_RANGE:
            self.melee_timer += dt
            if self.melee_timer >= self.MELEE_CHARGE:
                self.melee_timer = 0.0
                self.melee_cooldown = self.MELEE_COOLDOWN
                self.enter("Melee"); return True
        else:
            self.melee_timer = 0.0
        return False

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        if self.melee_cooldown > 0: self.melee_cooldown = max(0.0, self.melee_cooldown - dt)
        if self.head_cooldown > 0: self.head_cooldown = max(0.0, self.head_cooldown - dt)
        dmg = self._update_head(ctx, dt, dmg)
        seen = self.vision.update(dt, ctx["player_visible"], dist, ctx["player_crouch"],
                                  ctx.get("carrying", False), facing=ctx.get("facing", 1.0))
        s = self.state
        if seen and s in ("Idle", "Roam", "Investigate"):
            self.enter("Notice")
        s = self.state
        self.alerted = s in ("Notice", "GotoPlayer", "BackAwayPlayer", "BackAwayHead",
                             "Attack", "Melee")
        self.aiming = s in ("Notice", "Attack")
        self.investigating = s == "Investigate"
        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = 2.0
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(2.0, 8.0)
            self.timer -= dt
            if self.timer <= 0: self.enter("Roam")
        elif s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.target_pos = ctx["random_goal"]()
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED, dt)
                if ctx["dist_to"](self.target_pos) < 1.0 or self.timer <= 0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Investigate":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.target_pos = self.noise_pos if self.noise_pos is not None else ctx["random_goal"]()
                self.noise_pos = None
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED, dt)
                if ctx["dist_to"](self.target_pos) < 1.0 or self.timer <= 0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Notice":
            if self.impulse:
                self.impulse = False; self.timer = self.NOTICE_TIME
            self.timer -= dt
            if self.timer <= 0: self.enter("GotoPlayer")
        elif s == "GotoPlayer":
            if self.impulse:
                self.impulse = False; self.timer = self.GOTO_TIMEOUT
            if not ctx["player_visible"]:
                self.timer -= dt
            if self.timer <= 0:
                self.enter("Idle"); return dmg
            if self._try_melee_or_attack(ctx, dt):
                return dmg
            if not ctx["player_visible"] or dist > self.ATTACK_RANGE_MAX:
                ctx["move_to"](px, pz, self.SPEED_FAST, dt)
            elif ctx["player_visible"] and dist < 4.0:
                self.enter("BackAwayPlayer")
        elif s == "BackAwayPlayer":
            if self.impulse:
                self.impulse = False; self.timer = self.BACKAWAY_TIME
            if not ctx["player_visible"]:
                self.timer -= dt
                if self.timer <= 0:
                    self.enter("GotoPlayer"); return dmg
            if ctx["player_visible"] and dist >= 5.0:
                self.enter("GotoPlayer"); return dmg
            if self._try_melee_or_attack(ctx, dt):
                return dmg
            ctx["move_away"](self.SPEED, dt)
        elif s == "Attack":
            if self.impulse:
                self.impulse = False; self.timer = self.ATTACK_TIME; self.throw_done = False
                self.head_cooldown = 0.5
            self.timer -= dt
            if not self.throw_done and self.timer <= self.ATTACK_TIME * 0.5:
                self.throw_done = True
                self._spawn_head(ctx)
            if self.timer <= 0:
                self.enter("BackAwayHead")
        elif s == "Melee":
            if self.impulse:
                self.impulse = False; self.timer = self.MELEE_TIME; self.melee_hit_done = False
            self.timer -= dt
            if not self.melee_hit_done and self.timer <= self.MELEE_TIME * 0.5:
                self.melee_hit_done = True
                if dist <= self.MELEE_RANGE + 0.2:
                    dmg += self.MELEE_DAMAGE
            if self.timer <= 0:
                self.enter("BackAwayHead")
        elif s == "BackAwayHead":
            if self.impulse:
                self.impulse = False; self.timer = self.BACKAWAY_HEAD_TIME
            self.timer -= dt
            ctx["move_away"](self.SPEED, dt)
            if self.timer <= 0 or self.head is None:
                self.enter("GotoPlayer")
        elif s == "Leave":
            if self.impulse:
                self.impulse = False; self.timer = self.LEAVE_TIME
                self.target_pos = ctx["far_goal"]()
            self.timer -= dt
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED_FAST, dt)
            if self.timer <= 0:
                self.done = True
        return dmg


# ---------------------------------------------------------------------------
# Clown / Beamer (EnemyBeamer.cs)
# ---------------------------------------------------------------------------
class BeamerSM(_BaseSM):
    SPEED = 1.5                 # prefab NavMeshAgent speed (telemetry Roaming p90 1.51)
    LASER_RANGE = 10.0          # laserRange = 10f
    LASER_COOLDOWN = 3.0        # LaserLogic: laserCooldown = 3f while Attack
    ATTACK_START = 1.5          # StateAttackStart stateTimer = 1.5f
    ATTACK_HOLD = 0.5           # StateAttack stateTimer = 0.5f after sweep
    ATTACK_SWEEP = 1.0          # APPROX aimHorizontalSpeed
    ATTACK_END = 2.0            # StateAttackEnd stateTimer = 2f
    MELEE_START = 0.5           # StateMeleeStart stateTimer = 0.5f
    MELEE_TIME = 3.0            # StateMelee stateTimer = 3f
    SEEK_TIME = 20.0            # StateSeek stateTimer = 20f
    LASER_DAMAGE = 30.0         # prefab HurtCollider.playerDamage
    MELEE_RANGE = 2.5           # OnVision distance < 2.5f -> MeleeStart
    MELEE_DAMAGE = 10.0         # prefab HurtCollider - Melee
    LEAVE_TIME = 5.0

    def __init__(self, rng=None):
        super().__init__(rng)
        self.vision = VisionModel(10.0, 3.5, 2.0, 4, 10)
        self.laser_cd = 0.0
        self.seek_dest = (0.0, 0.0)
        self.laser_hit_done = False
        self.melee_hit_done = False
        self.move_fast = False
        self.noise_pos = None

    def hear_noise(self, x, z):
        # OnInvestigate (SemiFunc.EnemyInvestigate -> EnemyBeamer.OnInvestigate)
        if self.state in ("Idle", "Roam", "Investigate"):
            self.noise_pos = (x, z)
            if self.state != "Investigate":
                self.enter("Investigate")
            else:
                self.target_pos = (x, z); self.timer = 5.0

    def _on_vision(self, ctx):
        px, pz = ctx["px"], ctx["pz"]
        if self.state in ("Roam", "Idle", "Seek", "Leave", "Investigate"):
            if ctx["dist"] < self.MELEE_RANGE:
                self.enter("MeleeStart")
            elif self.laser_cd <= 0:
                self.enter("AttackStart")
            else:
                self.seek_dest = (px, pz); self.enter("Seek")
        elif self.state in ("AttackStart", "Attack", "AttackEnd"):
            self.seek_dest = (px, pz)

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        if self.state not in ("Attack", "AttackStart", "AttackEnd"):
            self.laser_cd -= dt
        seen = self.vision.update(dt, ctx["player_visible"], dist, ctx["player_crouch"],
                                  ctx.get("carrying", False), facing=ctx.get("facing", 1.0))
        if seen:
            self._on_vision(ctx)
        s = self.state
        self.alerted = s in ("AttackStart", "Attack", "AttackEnd", "MeleeStart", "Melee",
                             "Seek", "Investigate", "Leave")
        self.aiming = s in ("AttackStart", "Attack")
        self.investigating = s == "Investigate"
        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = 2.0
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(4.0, 8.0)
            self.timer -= dt
            if self.timer <= 0: self.enter("Roam")
        elif s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.target_pos = ctx["random_goal"]()
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED, dt)
                if self.moving_timer > 3.0 or ctx["dist_to"](self.target_pos) < 1.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Investigate":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.target_pos = self.noise_pos if self.noise_pos is not None else ctx["random_goal"]()
                self.noise_pos = None
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED, dt)
                if ctx["dist_to"](self.target_pos) < 1.0 or self.timer <= 0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "AttackStart":
            if self.impulse:
                self.impulse = False; self.timer = self.ATTACK_START
                self.seek_dest = (px, pz)
            if ctx["player_visible"]:
                self.seek_dest = (px, pz)
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Attack")
        elif s == "Attack":
            if self.impulse:
                self.impulse = False; self.laser_cd = self.LASER_COOLDOWN
                self.timer = self.ATTACK_SWEEP + self.ATTACK_HOLD
                self.laser_hit_done = False
            self.timer -= dt
            if not self.laser_hit_done and self.timer <= self.ATTACK_HOLD:
                self.laser_hit_done = True
                # Laser raycast blocked by Default walls (player_visible == LOS)
                if ctx["player_visible"] and dist <= self.LASER_RANGE:
                    dmg += self.LASER_DAMAGE
            if self.timer <= 0:
                self.enter("AttackEnd")
        elif s == "AttackEnd":
            if self.impulse:
                self.impulse = False; self.timer = self.ATTACK_END
                self.laser_cd = self.LASER_COOLDOWN
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Seek")
        elif s == "MeleeStart":
            if self.impulse:
                self.impulse = False; self.timer = self.MELEE_START
                self.seek_dest = (px, pz)
            if ctx["player_visible"]:
                self.seek_dest = (px, pz)
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Melee")
        elif s == "Melee":
            if self.impulse:
                self.impulse = False; self.timer = self.MELEE_TIME; self.melee_hit_done = False
            self.timer -= dt
            if not self.melee_hit_done and self.timer <= self.MELEE_TIME * 0.5:
                self.melee_hit_done = True
                if dist <= self.MELEE_RANGE + 0.2:
                    dmg += self.MELEE_DAMAGE
            if self.timer <= 0:
                self.enter("Seek")
        elif s == "Seek":
            if self.impulse:
                self.impulse = False; self.timer = self.SEEK_TIME
                self.move_fast = ctx["dist_to"](self.seek_dest) >= 3.0
            sp = self.SPEED * (2.0 if self.move_fast else 1.0)
            sx, sz = self.seek_dest
            ctx["move_to"](sx, sz, sp, dt)
            if ctx["dist_to"](self.seek_dest) < 1.0:
                # level point ahead -> move toward player
                self.seek_dest = (px, pz)
                self.move_fast = False
            self.timer -= dt
            if self.moving_timer > 3.0 or self.timer <= 0:
                self.enter("Idle")
        elif s == "Leave":
            if self.impulse:
                self.impulse = False; self.timer = self.LEAVE_TIME
                self.target_pos = ctx["far_goal"]()
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED, dt)
            self.timer -= dt
            if self.timer <= 0:
                self.done = True
        return dmg


# ---------------------------------------------------------------------------
# Headman (shared Enemy state machine: ChaseBegin / Chase / ChaseSlow / Sneak / LookUnder)
# ---------------------------------------------------------------------------
class HeadmanSM(_BaseSM):
    SPEED_ROAM = 1.0            # telemetry Roaming p90 1.08 m/s
    SPEED_CHASE = 4.2           # telemetry Chase median 3.89 / p90 4.29 m/s
    SPEED_CHASESLOW = 4.2       # telemetry ChaseSlow median 3.98 / p90 4.28 m/s
    SPEED_INVESTIGATE = 2.0     # prefab EnemyStateInvestigate.Speed
    SPEED_SNEAK = 2.0           # prefab EnemyStateSneak.Speed
    SPEED_LOOKUNDER = 4.2       # prefab agent speed 6, same as Chase: use Chase's measured speed
    CHASE_BEGIN_MIN, CHASE_BEGIN_MAX = 0.5, 0.5   # prefab StateTimeMin/Max
    CHASE_TIME_MIN, CHASE_TIME_MAX = 10.0, 10.0   # prefab StateTimeMin/Max
    CHASE_VISION_TIME = 1.0     # prefab VisionTime
    CHASESLOW_MIN, CHASESLOW_MAX = 5.0, 5.0       # prefab StateTimeMin/Max
    SNEAK_MIN, SNEAK_MAX = 3.0, 3.0               # prefab StateTimeMin/Max
    ATTACK_RANGE = 2.2          # ENEMIES rng 2.2
    # The animation "Chase Bite" sets playerDamage 50 and cooldown 5 on the Hurt Box; four
    # logged hits agree. The prefab's 10 is only used when he bites at loot ("Idle Bite").
    ATTACK_DAMAGE = 50.0
    ATTACK_COOLDOWN = 5.0
    LOOKUNDER_WAIT = 0.3        # prefab WaitTimerMin/Max 0.1-0.5 (midpoint)
    LOOKUNDER_TIME = 3.0        # prefab LookTimerMin/Max 2-4 (midpoint)
    LOOKUNDER_RANGE = 3.0       # APPROX
    LOOKUNDER_DAMAGE = 50.0     # same Chase Bite

    def __init__(self, rng=None):
        super().__init__(rng)
        self.vision = VisionModel(10.0, 3.5, 2.0, 4, 10)  # prefab
        self.chase_position = (0.0, 0.0)
        self.chase_timer = 0.0
        self.chase_vision_timer = 0.0
        self.chaseslow_timer = 0.0
        self.attack_cd = 0.0
        self.attack_hit_done = False
        self.look_wait_done = False
        self.look_timer = 0.0

    def hear_noise(self, x, z):
        # EnemyStateInvestigate.Set (prefab OnlyEvent = false)
        if self.state in ("Idle", "Roam", "Investigate"):
            self.target_pos = (x, z)
            self.enter("Investigate")
        elif self.state == "ChaseSlow":
            self.chase_position = (x, z)

    def _on_vision(self, ctx):
        px, pz = ctx["px"], ctx["pz"]
        if self.state in ("Chase", "ChaseSlow", "ChaseBegin", "LookUnder"):
            if self.state == "ChaseSlow":
                self.enter("Chase")
            return
        near = ctx["dist"] <= (self.vision.close_crouch if ctx["player_crouch"] else self.vision.close)
        # EnemyHeadController.VisionTriggered: unseen by the player -> 30% ChaseBegin,
        # 70% Sneak; far >= 7 -> Chase, else ChaseBegin
        if ctx.get("culled", False) and not near:
            if self.state != "Sneak":
                self.enter("ChaseBegin" if self.rng.random() <= 0.30 else "Sneak")
        elif ctx["dist"] >= 7.0:
            self.enter("Chase")
        else:
            self.enter("ChaseBegin")

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        if self.attack_cd > 0: self.attack_cd = max(0.0, self.attack_cd - dt)
        seen = self.vision.update(dt, ctx["player_visible"], dist, ctx["player_crouch"],
                                  ctx.get("carrying", False), facing=ctx.get("facing", 1.0))
        if seen:
            self._on_vision(ctx)
        s = self.state
        self.alerted = s in ("ChaseBegin", "Chase", "ChaseSlow", "Sneak", "LookUnder")
        self.investigating = s in ("Sneak", "Investigate")
        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = 2.0
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(2.0, 8.0)
            self.timer -= dt
            if self.timer <= 0: self.enter("Roam")
        elif s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.target_pos = ctx["random_goal"]()
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED_ROAM, dt)
                if ctx["dist_to"](self.target_pos) < 1.0 or self.timer <= 0 or self.moving_timer > 3.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Investigate":
            self.impulse = False
            ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED_INVESTIGATE, dt)
            if ctx["dist_to"](self.target_pos) < 1.0 or self.moving_timer > 3.0:
                self.enter("Idle")
        elif s == "ChaseBegin":
            if self.impulse:
                self.impulse = False
                self.timer = self.rng.uniform(self.CHASE_BEGIN_MIN, self.CHASE_BEGIN_MAX)
                self.chase_position = (px, pz)
            if ctx["player_visible"]:
                self.chase_position = (px, pz)
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Chase")
        elif s == "Sneak":
            if self.impulse:
                self.impulse = False
                self.timer = self.rng.uniform(self.SNEAK_MIN, self.SNEAK_MAX)
            ctx["move_to"](px, pz, self.SPEED_SNEAK, dt)
            if seen:
                self.timer = self.rng.uniform(self.SNEAK_MIN, self.SNEAK_MAX)
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Roam")
        elif s == "Chase":
            if self.impulse:
                self.impulse = False
                self.chase_timer = self.rng.uniform(self.CHASE_TIME_MIN, self.CHASE_TIME_MAX)
                self.chase_vision_timer = self.CHASE_VISION_TIME
                self.attack_hit_done = False
            if ctx["player_visible"]:
                self.chase_vision_timer = self.CHASE_VISION_TIME
                self.chase_position = (px, pz)
            else:
                self.chase_vision_timer -= dt
            if self.chase_vision_timer > 0:
                ctx["move_to"](px if ctx["player_visible"] else self.chase_position[0],
                               pz if ctx["player_visible"] else self.chase_position[1],
                               self.SPEED_CHASE, dt)
            else:
                ctx["move_to"](self.chase_position[0], self.chase_position[1],
                               self.SPEED_CHASE, dt)
            if dist <= self.ATTACK_RANGE and ctx["player_visible"] and self.attack_cd <= 0:
                dmg += self.ATTACK_DAMAGE
                self.attack_cd = self.ATTACK_COOLDOWN
                self.chase_timer = max(self.chase_timer, 1.0)
            # EnemyStateLookUnder trigger for crawling/crouched player that cannot be reached
            # (EnemyStateChase.cs:107: target crawling and out of reach)
            if ctx.get("player_crawl", False) and dist <= self.LOOKUNDER_RANGE:
                self.enter("LookUnder"); return dmg
            self.chase_timer -= dt
            if self.chase_timer <= 0 or self.chase_vision_timer <= -2.0:
                self.enter("ChaseSlow")
        elif s == "ChaseSlow":
            if self.impulse:
                self.impulse = False
                self.chaseslow_timer = self.rng.uniform(self.CHASESLOW_MIN, self.CHASESLOW_MAX)
            ctx["move_to"](self.chase_position[0], self.chase_position[1],
                           self.SPEED_CHASESLOW, dt)
            if ctx["dist_to"](self.chase_position) < 1.0:
                self.chase_position = ctx["random_goal_near_player"]()
            self.chaseslow_timer -= dt
            if self.chaseslow_timer <= 0:
                self.enter("Roam")
        elif s == "LookUnder":
            if self.impulse:
                self.impulse = False
                self.look_wait_done = False
                self.timer = self.LOOKUNDER_WAIT
                self.look_timer = self.LOOKUNDER_TIME
                self.target_pos = self.chase_position
            ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED_LOOKUNDER, dt)
            if not ctx.get("player_crawl", False) and ctx["player_visible"]:
                self.enter("Chase"); return dmg
            if ctx["dist_to"](self.target_pos) < 0.6:
                if not self.look_wait_done:
                    self.timer -= dt
                    if self.timer <= 0:
                        self.look_wait_done = True
                else:
                    self.look_timer -= dt
                    if self.look_timer <= 0:
                        self.enter("ChaseSlow")
                    elif dist <= self.LOOKUNDER_RANGE and ctx.get("player_crawl", False) and self.attack_cd <= 0:
                        dmg += self.LOOKUNDER_DAMAGE
                        self.attack_cd = self.ATTACK_COOLDOWN
            if seen and ctx["player_visible"] and not ctx.get("player_crawl", False):
                self.enter("Chase")
        return dmg


# ---------------------------------------------------------------------------
# Snatcher / Pony (EnemySnatcher.cs core state subset)
# ---------------------------------------------------------------------------
class SnatcherSM(_BaseSM):
    SPEED_CHASE = 4.7           # APPROX docs/ENEMIES (chaseSpeed literal 15.6 is prefab-scaled)
    SPEED_SEARCH = 6.0          # prefab searchSpeed
    SPEED_ROAM = 3.5            # prefab NavMeshAgent speed (telemetry Roaming p90 3.28)
    NOTICE_TIME = 1.0           # StateNotice stateTimerMax = 1f
    CHASE_TIME = 10.0           # StateChase stateTimerMax = 10f
    VISION_MEMORY = 1.0         # chaseVisionMemoryTime = 1f
    SEARCH_TIME = 8.0           # searchTime = 8f
    LOOKUNDER_START_RANGE = 3.0 # lookUnderStartRange = 3f
    LOOKUNDER_TIME = 1.5        # APPROX (WaitTimer/LookTimer)
    LOOKUNDER_DAMAGE = 45.0     # APPROX
    FRONT_PUNCH_RANGE = 5.0     # frontPunchRange = 5f
    FRONT_PUNCH_TELL = 0.3      # frontPunchTellTime = 0.3f
    FRONT_PUNCH_TIME = 0.8      # frontPunchTime = 0.8f
    FRONT_PUNCH_RECOVER = 0.4   # frontPunchRecoverTime = 0.4f
    FRONT_PUNCH_COOLDOWN = 3.0  # frontPunchCooldown = 3f
    FRONT_PUNCH_DAMAGE = 15.0   # frontPunchDamage = 15
    FRONT_PUNCH_SPEED = 7.0     # frontPunchSpeed = 7f
    BACK_KICK_APPROACH = 1.6    # backKickApproachDistance = 1.6f
    BACK_KICK_CHARGE = 0.65     # backKickChargeTime = 0.65f
    BACK_KICK_TIME = 0.3        # backKickTime = 0.3f
    BACK_KICK_RECOVER = 0.6     # backKickRecoverTime = 0.6f
    BACK_KICK_COOLDOWN = 4.0    # backKickCooldown = 4f
    BACK_KICK_DAMAGE = 30.0     # backKickDamage = 30
    BACK_KICK_RANGE = 2.8       # APPROX
    TONGUE_RANGE = 5.0          # tongueAttackRange = 5f
    TONGUE_TELL = 1.0           # tongueAttackTellTime = 1f
    TONGUE_RECOVERY = 1.5       # tongueAttackRecoveryTime = 1.5f
    TONGUE_COOLDOWN = 12.0      # mainAttackCooldown = 12f
    TONGUE_DAMAGE = 55.0        # playerReleaseImpactDamage = 55
    ATTACK_PAUSE_MIN, ATTACK_PAUSE_MAX = 3.0, 6.0  # attackPauseTimeMin/Max
    LEAVE_TIME = 5.0

    def __init__(self, rng=None):
        super().__init__(rng)
        self.vision = VisionModel(10.0, 3.5, 2.0, 4, 10)  # prefab
        self.front_cd = 0.0
        self.back_cd = 0.0
        self.tongue_cd = 0.0
        self.attack_pause = 0.0
        self.attack_hit = False
        self.chase_last_seen = (0.0, 0.0)
        self.chase_vision_timer = 0.0
        self.search_timer = 0.0
        self.leave_timer = 0.0

    def hear_noise(self, x, z):
        # EnemySnatcher.OnInvestigate
        if self.state in ("Idle", "Roam", "Investigate"):
            self.target_pos = (x, z)
            self.enter("Investigate")

    def _on_vision(self, ctx):
        px, pz = ctx["px"], ctx["pz"]
        self.chase_last_seen = (px, pz)
        if self.state in ("Idle", "Roam", "Investigate", "Search", "LookUnder", "Frustrated", "Leave"):
            self.enter("Notice")
        elif self.state == "Notice":
            pass
        elif self.state == "Chase":
            self.chase_vision_timer = self.VISION_MEMORY

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        if self.front_cd > 0: self.front_cd = max(0.0, self.front_cd - dt)
        if self.back_cd > 0: self.back_cd = max(0.0, self.back_cd - dt)
        if self.tongue_cd > 0: self.tongue_cd = max(0.0, self.tongue_cd - dt)
        if self.attack_pause > 0: self.attack_pause = max(0.0, self.attack_pause - dt)
        seen = self.vision.update(dt, ctx["player_visible"], dist, ctx["player_crouch"],
                                  ctx.get("carrying", False), facing=ctx.get("facing", 1.0))
        if seen:
            self._on_vision(ctx)
        s = self.state
        self.alerted = s in ("Notice", "Chase", "LookUnder", "Search", "TongueAttackTell",
                             "TongueDud", "FrontPunchTell", "FrontPunch", "FrontPunchRecover",
                             "BackKickApproach", "BackKickTurn", "BackKickCharge", "BackKick",
                             "BackKickRecover", "Leave")
        self.aiming = s in ("TongueAttackTell", "FrontPunchTell", "FrontPunch", "BackKickCharge")
        self.investigating = s in ("Search", "LookUnder", "Investigate")
        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = 2.0
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(10.0, 45.0)
            self.timer -= dt
            if self.timer <= 0: self.enter("Roam")
        elif s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = 8.0
                self.target_pos = ctx["random_goal"]()
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED_ROAM, dt)
                if self.moving_timer > 2.0 or ctx["dist_to"](self.target_pos) < 1.0 or self.timer <= 0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Investigate":
            # investigateReachDistance 1 m; give up after 5 s without moving
            if self.impulse: self.impulse = False; self.timer = 5.0
            ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED_SEARCH, dt)
            if self.moving_timer > 2.0: self.timer -= dt
            if self.timer <= 0 or ctx["dist_to"](self.target_pos) < 1.0:
                self.enter("Idle")
        elif s == "Notice":
            if self.impulse:
                self.impulse = False; self.timer = self.NOTICE_TIME
            if ctx["player_visible"]:
                self.chase_last_seen = (px, pz)
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Chase")
        elif s == "Chase":
            if self.impulse:
                self.impulse = False
                self.chase_vision_timer = self.VISION_MEMORY
                self.timer = self.CHASE_TIME
                self.attack_hit = False
            if ctx["player_visible"]:
                self.chase_vision_timer = self.VISION_MEMORY
                self.chase_last_seen = (px, pz)
            else:
                self.chase_vision_timer -= dt
            if self.chase_vision_timer <= 0:
                self.enter("Search"); return dmg
            # player under furniture/crouched at close range -> LookUnder
            if ctx.get("player_crawl", False) and dist <= self.LOOKUNDER_START_RANGE and ctx["player_visible"]:
                self.enter("LookUnder"); return dmg
            if self.attack_pause > 0:
                if dist > 3.0:
                    ctx["move_to"](px, pz, self.SPEED_CHASE, dt)
                return dmg
            # Back kick sense (only certain states, behind player in game; simplified by proximity+chance)
            if (self.back_cd <= 0 and dist <= self.BACK_KICK_RANGE and ctx["player_visible"]
                    and self.rng.random() < 0.25):
                self.back_cd = self.BACK_KICK_COOLDOWN
                self.enter("BackKickApproach")
                return dmg
            # Tongue grab (main attack)
            if (self.tongue_cd <= 0 and dist <= self.TONGUE_RANGE and ctx["player_visible"]):
                self.tongue_cd = self.TONGUE_COOLDOWN
                self.enter("TongueAttackTell")
                return dmg
            # Front punch
            if (self.front_cd <= 0 and dist <= self.FRONT_PUNCH_RANGE and ctx["player_visible"]):
                self.front_cd = self.FRONT_PUNCH_COOLDOWN
                self.enter("FrontPunchTell")
                return dmg
            ctx["move_to"](px, pz, self.SPEED_CHASE, dt)
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Search")
        elif s == "Search":
            if self.impulse:
                self.impulse = False; self.timer = self.SEARCH_TIME
                self.target_pos = self.chase_last_seen
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED_SEARCH, dt)
                if ctx["dist_to"](self.target_pos) < 1.0:
                    self.target_pos = ctx["random_goal_near_player"]()
            self.timer -= dt
            if self.timer <= 0 or self.moving_timer > 3.0:
                self.enter("Roam")
        elif s == "LookUnder":
            if self.impulse:
                self.impulse = False; self.timer = self.LOOKUNDER_TIME; self.attack_hit = False
            self.target_pos = (px, pz)
            ctx["move_to"](px, pz, 1.5, dt)
            if not ctx.get("player_crawl", False) and ctx["player_visible"]:
                self.enter("Chase"); return dmg
            self.timer -= dt
            if not self.attack_hit and self.timer <= self.LOOKUNDER_TIME * 0.5:
                self.attack_hit = True
                if dist <= self.LOOKUNDER_START_RANGE + 0.5 and ctx.get("player_crawl", False):
                    dmg += self.LOOKUNDER_DAMAGE
            if self.timer <= 0:
                self.enter("Search")
        elif s == "TongueAttackTell":
            if self.impulse:
                self.impulse = False; self.timer = self.TONGUE_TELL
            self.timer -= dt
            if not ctx["player_visible"] or dist > self.TONGUE_RANGE + 1.0:
                self.enter("TongueDud"); return dmg
            if self.timer <= 0:
                self.attack_hit = True
                if ctx["player_visible"] and dist <= self.TONGUE_RANGE + 0.5:
                    dmg += self.TONGUE_DAMAGE
                    # grab/throw forces release of held item
                    if ctx.get("carrying", False):
                        ctx["drop_item"]()
                self.attack_pause = self.rng.uniform(self.ATTACK_PAUSE_MIN, self.ATTACK_PAUSE_MAX)
                self.enter("TongueRecover")
        elif s == "TongueDud":
            if self.impulse:
                self.impulse = False; self.timer = 0.5
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Chase")
        elif s == "TongueRecover":
            if self.impulse:
                self.impulse = False; self.timer = self.TONGUE_RECOVERY
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Chase")
        elif s == "FrontPunchTell":
            if self.impulse:
                self.impulse = False; self.timer = self.FRONT_PUNCH_TELL; self.attack_hit = False
            if ctx["player_visible"]:
                self.chase_last_seen = (px, pz)
            self.timer -= dt
            if self.timer <= 0:
                self.enter("FrontPunch")
        elif s == "FrontPunch":
            if self.impulse:
                self.impulse = False; self.timer = self.FRONT_PUNCH_TIME; self.attack_hit = False
            ctx["move_to"](px, pz, self.FRONT_PUNCH_SPEED, dt)
            self.timer -= dt
            if not self.attack_hit and dist <= 2.8:
                self.attack_hit = True
                dmg += self.FRONT_PUNCH_DAMAGE
            if self.timer <= 0:
                self.enter("FrontPunchRecover")
        elif s == "FrontPunchRecover":
            if self.impulse:
                self.impulse = False; self.timer = self.FRONT_PUNCH_RECOVER
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Chase")
        elif s == "BackKickApproach":
            if self.impulse:
                self.impulse = False; self.timer = 1.5
            # Enemy moves to a point backKickApproachDistance behind player; simplified:
            # approach until within ~2.2m then turn/charge.
            d_back = _dist(ctx["pos"][0], ctx["pos"][1], px, pz)
            if d_back > 2.2 and ctx["player_visible"]:
                ctx["move_to"](px, pz, self.SPEED_CHASE, dt)
            self.timer -= dt
            if d_back <= 2.4 or self.timer <= 0:
                self.enter("BackKickCharge")
        elif s == "BackKickCharge":
            if self.impulse:
                self.impulse = False; self.timer = self.BACK_KICK_CHARGE; self.attack_hit = False
            self.timer -= dt
            if self.timer <= 0:
                self.enter("BackKick")
        elif s == "BackKick":
            if self.impulse:
                self.impulse = False; self.timer = self.BACK_KICK_TIME; self.attack_hit = False
            self.timer -= dt
            if not self.attack_hit and dist <= self.BACK_KICK_RANGE:
                self.attack_hit = True
                dmg += self.BACK_KICK_DAMAGE
            if self.timer <= 0:
                self.enter("BackKickRecover")
        elif s == "BackKickRecover":
            if self.impulse:
                self.impulse = False; self.timer = self.BACK_KICK_RECOVER
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Chase")
        elif s == "Leave":
            if self.impulse:
                self.impulse = False; self.timer = self.LEAVE_TIME
                self.target_pos = ctx["far_goal"]()
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED_CHASE, dt)
            self.timer -= dt
            if self.timer <= 0:
                self.done = True
        return dmg


if __name__ == "__main__":
    for cls in (RobeSM, HunterSM, BombThrowerSM, BeamerSM, HeadmanSM, SnatcherSM):
        sm = cls()
        print(cls.__name__, "state", sm.state, "vision triggers", sm.vision.needs[0])
