#!/usr/bin/env python3
"""Additional enemy state machines ported from decompiled R.E.P.O. code.

Sources (read-only `/private/tmp/repodecomp_all`):
  EnemyAnimal.cs            -> AnimalSM
  EnemyRunner.cs            -> RunnerSM (Reaper)
  EnemyValuableThrower.cs   -> ValuableThrowerSM (Rugrat)
  EnemySlowMouth.cs         -> SlowMouthSM (Spewer)
  EnemyDuck.cs              -> DuckSM (Apex Predator)
  EnemyTick.cs              -> TickSM
  EnemyThinMan.cs           -> ThinManSM (Shadow Child)
  EnemyCeilingEye.cs        -> CeilingEyeSM (Peeper)
  EnemyElsa.cs              -> ElsaSM (big/aggressive form approximation)
  EnemyOogly.cs             -> OoglySM (simplified teleport/dive)

State names, timers, transition order and attack ranges that are code literals
are ported 1:1. Prefab-serialized numbers (speeds, damage hit frames, vision
distances per prefab) are NOT in the scripts; values marked APPROX come from
docs/ENEMIES.md, telemetry calibration (docs/enemy_calibration.md) or the
live-bot enemy profiles. Damage callbacks are driven through ctx so the lab can
model launcher/loot consequences (drop, steal/throw loot, explosion damage).
"""
from __future__ import annotations
import math
import random

from repo_enemies_extra import VisionModel, _BaseSM, _dist


# ---------------------------------------------------------------------------
# Animal (EnemyAnimal.cs)
# ---------------------------------------------------------------------------
class AnimalSM(_BaseSM):
    SPEED_INVESTIGATE = 4.0   # OverrideAgent(4f, 12f, 0.25f)
    SPEED_GOTO = 5.0          # OverrideAgent(5f, 10f, 0.25f)
    SPEED_HAVOC = 5.0         # OverrideAgent(5f, 10f, 0.25f)
    SPEED_LEAVE = 6.0         # OverrideAgent(6f, 12f, 0.25f)
    NOTICE_TIME = 0.5         # StatePlayerNotice stateTimer = 0.5f
    GOTO_TIMEOUT = 10.0       # StateGoToPlayer stateTimer = 10f
    HAVOC_TIME = 20.0         # StateWreakHavoc stateTimer = 20f
    HAVOC_STEP = 2.0          # havocTimer = 2f
    LEAVE_TIME = 10.0         # StateLeave stateTimer = 10f
    ATTACK_RANGE = 2.2        # APPROX melee contact (telemetry damage=2)
    ATTACK_DAMAGE = 2.0       # prefab + telemetry (damage=2)
    ATTACK_COOLDOWN = 1.0     # prefab playerDamageCooldown

    def __init__(self, rng=None):
        super().__init__(rng)
        self.vision = VisionModel(10.0, 3.5, 2.0, 4, 5, dot_crouch=0.5, dot_crawl=0.7, triggers_crawl=8)  # prefab
        self.agent_destination = None
        self.havoc_timer = 0.0
        self.attack_cd = 0.0
        self.target_pos = None

    def hear_noise(self, x, z):
        if self.state in ("Idle", "Roam", "Investigate"):
            self.target_pos = (x, z)
            self.enter("Investigate")

    def _on_vision(self, ctx):
        if self.state in ("Idle", "Roam", "Investigate", "Leave"):
            self.target_pos = (ctx["px"], ctx["pz"])
            self.enter("PlayerNotice")

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        if self.attack_cd > 0:
            self.attack_cd = max(0.0, self.attack_cd - dt)
        seen = self.vision.update(dt, ctx["player_visible"], dist, ctx["player_crouch"],
                                  ctx.get("carrying", False), facing=ctx.get("facing", 1.0))
        if seen:
            self._on_vision(ctx)
        s = self.state
        self.alerted = s in ("PlayerNotice", "GoToPlayer", "WreakHavoc")
        self.investigating = s == "Investigate"
        self.aiming = s == "PlayerNotice"

        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = 1.0
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(2.0, 6.0)
            self.timer -= dt
            if self.timer <= 0: self.enter("Roam")
        elif s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.target_pos = ctx["random_goal"]()
            if self.target_pos is None:
                self.enter("Idle")
            else:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], 2.0, dt)  # APPROX roam speed
                if self.moving_timer > 2.0:
                    self.timer -= dt
                if self.timer <= 0 or ctx["dist_to"](self.target_pos) < 1.0:
                    self.enter("Idle")
        elif s == "Investigate":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED_INVESTIGATE, dt)
                if self.moving_timer > 2.0:
                    self.timer -= dt
                if self.timer <= 0 or ctx["dist_to"](self.target_pos) < 2.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "PlayerNotice":
            if self.impulse:
                self.impulse = False; self.timer = self.NOTICE_TIME
            self.timer -= dt
            if self.timer <= 0:
                self.target_pos = (px, pz)
                self.enter("GoToPlayer")
        elif s == "GoToPlayer":
            if self.impulse:
                self.impulse = False; self.timer = self.GOTO_TIMEOUT
            self.target_pos = (px, pz)
            ctx["move_to"](px, pz, self.SPEED_GOTO, dt)
            self.timer -= dt
            if dist < 3.0:
                self.enter("WreakHavoc")
            elif self.timer <= 0:
                self.enter("Leave")
        elif s == "WreakHavoc":
            if self.impulse:
                self.impulse = False; self.havoc_timer = 0.0
                self.timer = self.HAVOC_TIME
                self.target_pos = ctx["random_goal_near_player"]()
            self.havoc_timer -= dt
            if self.havoc_timer <= 0.0 or (
                    self.target_pos is not None and ctx["dist_to"](self.target_pos) < 1.0):
                self.havoc_timer = self.HAVOC_STEP
                self.target_pos = ctx["random_goal_near_player"]()
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED_HAVOC, dt)
            if dist <= self.ATTACK_RANGE and self.attack_cd <= 0:
                dmg += self.ATTACK_DAMAGE
                self.attack_cd = self.ATTACK_COOLDOWN
                if ctx.get("loot_near") and ctx["loot_near"](3.0):
                    ctx["damage_loot"](0.02)
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Leave")
        elif s == "Leave":
            if self.impulse:
                self.impulse = False; self.timer = self.LEAVE_TIME
                self.target_pos = ctx["far_goal"]()
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], self.SPEED_LEAVE, dt)
                if self.moving_timer > 2.0:
                    self.timer -= dt
                if self.timer <= 0 or ctx["dist_to"](self.target_pos) < 1.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        return dmg


# ---------------------------------------------------------------------------
# Reaper (EnemyRunner.cs)
# ---------------------------------------------------------------------------
class RunnerSM(_BaseSM):
    SPEED = 3.0                # agentSpeed = 3f
    NOTICE_TIME = 0.9          # StateNotice stateTimer = 0.9f
    ROAM_TIME = 5.0            # StateRoam stateTimer = 5f
    INVESTIGATE_TIME = 5.0     # StateInvestigate stateTimer = 5f
    SEEK_TIME = 20.0           # StateSeekPlayer stateTimer = 20f
    SNEAK_TIME = 2.0           # StateSneak stateTimer = 2f
    ATTACK_TIME = 2.0          # StateAttackPlayer stateTimer = 2f
    LOOKUNDER_START = 1.0      # StateLookUnderStart stateTimer = 1f
    LOOKUNDER_TIME = 5.0       # StateLookUnder stateTimer = 5f
    LOOKUNDER_STOP = 0.9       # StateLookUnderStop stateTimer = 0.9f
    ATTACK_RANGE = 1.8         # APPROX melee range
    ATTACK_DAMAGE = 10.0       # telemetry events: Reaper player_damaged damage=10
    ATTACK_COOLDOWN = 1.0      # APPROX
    LOOK_DAMAGE = 10.0         # prefab: Reaper has one HurtCollider (10)
    LOOK_RANGE = 2.8           # APPROX look-under reach

    def __init__(self, rng=None):
        super().__init__(rng)
        self.vision = VisionModel(10.0, 2.0, 1.0, 3, 10, dot=0.3)  # prefab
        self.agent_destination = None
        self.attack_cd = 0.0
        self.lookunder_hit_done = False

    def hear_noise(self, x, z):
        if self.state == "Investigate":
            self.agent_destination = (x, z); self.timer = self.INVESTIGATE_TIME
        elif self.state in ("Idle", "Roam"):
            self.agent_destination = (x, z); self.enter("Investigate")
        elif self.state == "SeekPlayer":
            self.target_pos = (x, z)

    def _on_vision(self, ctx):
        if self.state in ("Idle", "Roam", "Investigate", "SeekPlayer", "Sneak", "AttackPlayer"):
            if ctx.get("on_screen", True):
                if self.state != "AttackPlayer":
                    self.enter("Notice")
            elif self.state in ("Idle", "Roam", "Investigate"):
                self.enter("Sneak")

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        if self.attack_cd > 0:
            self.attack_cd = max(0.0, self.attack_cd - dt)
        seen = self.vision.update(dt, ctx["player_visible"], dist, ctx["player_crouch"],
                                  ctx.get("carrying", False), facing=ctx.get("facing", 1.0))
        if seen:
            self._on_vision(ctx)
        s = self.state
        self.alerted = s in ("Notice", "Sneak", "AttackPlayer", "AttackPlayerOver",
                             "AttackPlayerBackToNavMesh", "LookUnderStart", "LookUnder",
                             "LookUnderStop", "StuckAttackNotice", "StuckAttack")
        self.investigating = s == "Investigate"
        self.aiming = s in ("Notice", "LookUnderStart", "LookUnder")

        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = 1.0
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(2.0, 6.0)
            self.timer -= dt
            if self.timer <= 0: self.enter("Roam")
        elif s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = self.ROAM_TIME
                self.target_pos = ctx["random_goal"]()
            if self.target_pos is not None:
                # telemetry Roaming median 0.50 / p90 0.97 m/s
                ctx["move_to"](self.target_pos[0], self.target_pos[1], 1.0, dt)
                if self.moving_timer > 2.0:
                    self.timer -= dt
                if self.timer <= 0 or ctx["dist_to"](self.target_pos) < 1.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Investigate":
            if self.impulse:
                self.impulse = False; self.timer = self.INVESTIGATE_TIME
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1],
                               1.0, dt)
                if self.moving_timer > 2.0:
                    self.timer -= dt
                if self.timer <= 0 or ctx["dist_to"](self.agent_destination) < 2.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Sneak":
            if self.impulse:
                self.impulse = False; self.timer = self.SNEAK_TIME
            ctx["move_to"](px, pz, 1.0, dt)  # OverrideAgent(1f, ...)
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Idle")
            elif self.moving_timer > 3.0 and dist > 2.0:
                self.enter("Idle")
            elif self.moving_timer > 3.0 or ctx.get("on_screen", False):
                self.enter("Notice")
        elif s == "Notice":
            if self.impulse:
                self.impulse = False; self.timer = self.NOTICE_TIME
            self.timer -= dt
            if self.timer <= 0: self.enter("AttackPlayer")
        elif s == "AttackPlayer":
            if self.impulse:
                self.impulse = False; self.timer = self.ATTACK_TIME
            ctx["move_to"](px, pz, self.SPEED, dt)
            if dist <= self.ATTACK_RANGE and self.attack_cd <= 0:
                dmg += self.ATTACK_DAMAGE
                self.attack_cd = self.ATTACK_COOLDOWN
            self.timer -= dt
            # EnemyLookUnderCondition: crouched/hidden target close -> look under.
            if ctx.get("player_crawl", False) and dist <= 4.0 and self.timer <= 1.5:
                self.enter("LookUnderStart")
            elif self.timer <= 0:
                self.enter("SeekPlayer")
        elif s == "LookUnderStart":
            if self.impulse:
                self.impulse = False; self.timer = self.LOOKUNDER_START
            ctx["move_to"](px, pz, 3.0, dt)  # OverrideAgent(3f, 10f, 0.2f)
            if dist < 0.5:
                self.timer -= dt
                if self.timer <= 0:
                    self.enter("LookUnder")
            elif self.moving_timer > 3.0:
                self.enter("SeekPlayer")
        elif s == "LookUnder":
            if self.impulse:
                self.impulse = False; self.timer = self.LOOKUNDER_TIME; self.lookunder_hit_done = False
            self.timer -= dt
            if ctx.get("player_crawl", False) and dist <= self.LOOK_RANGE and not self.lookunder_hit_done:
                self.lookunder_hit_done = True
                dmg += self.LOOK_DAMAGE
            if not ctx.get("player_crawl", False):
                self.enter("LookUnderStop")
            elif self.timer <= 0:
                self.enter("LookUnderStop")
        elif s == "LookUnderStop":
            if self.impulse:
                self.impulse = False; self.timer = self.LOOKUNDER_STOP
            self.timer -= dt
            if self.timer <= 0:
                self.enter("SeekPlayer")
        elif s == "SeekPlayer":
            if self.impulse:
                self.impulse = False; self.timer = self.SEEK_TIME
                self.target_pos = ctx["random_goal_near_player"]()
            if self.target_pos is not None:
                ctx["move_to"](self.target_pos[0], self.target_pos[1], 1.0, dt)
                if ctx["dist_to"](self.target_pos) < 2.0:
                    self.target_pos = ctx["random_goal_near_player"]()
            self.timer -= dt
            if self.timer <= 0 or self.moving_timer > 3.0:
                self.enter("Roam")
        return dmg


# ---------------------------------------------------------------------------
# Rugrat / Valuable Thrower (EnemyValuableThrower.cs)
# ---------------------------------------------------------------------------
class ValuableThrowerSM(_BaseSM):
    SPEED_ROAM = 2.0           # APPROX (telemetry Roaming p90 ~1.98)
    SPEED_TARGET = 3.0         # prefab NavMeshAgent speed
    NOTICE_TIME = 0.5          # StatePlayerNotice stateTimer = 0.5f
    GET_TIME = 0.2             # StateGetValuable stateTimer = 0.2f
    GOTO_TIME = 5.0            # StateGoToTarget stateTimer = 5f
    TARGET_TIME = 10.0         # StateTargetPlayer stateTimer = 10f
    THROW_TIME = 3.0           # StateThrow stateTimer = 3f
    LEAVE_TIME = 10.0          # StateLeave stateTimer = 10f
    VALUABLE_RADIUS = 10.0     # OverlapSphere(player, 10f)
    PICKUP_RANGE = 1.25        # Distance < 1.25 -> PickUpTarget
    THROW_MIN, THROW_MAX = 3.0, 5.0  # StateTargetPlayer distance logic
    THROW_DAMAGE = 15.0        # APPROX (valuable impact, PlayerHurtMultiplier 5x)
    THROW_RANGE = 8.0          # APPROX hit range when LOS
    MELEE_RANGE = 2.0          # APPROX
    MELEE_DAMAGE = 8.0         # APPROX
    MELEE_COOLDOWN = 1.5       # APPROX
    MAX_ATTACKS = 3            # attacks >= 3 -> Leave

    def __init__(self, rng=None):
        super().__init__(rng)
        self.vision = VisionModel(10.0, 2.0, 1.0, 4, 10)  # prefab
        self.agent_destination = None
        self.has_target = False
        self.held_value = 0.0
        self.attacks = 0
        self.melee_cd = 0.0
        self.throw_done = False

    def hear_noise(self, x, z):
        if self.state in ("Idle", "Roam", "Investigate"):
            self.agent_destination = (x, z)
            self.enter("Investigate")

    def _on_vision(self, ctx):
        if self.state in ("Idle", "Roam", "Investigate", "Leave"):
            self.enter("PlayerNotice")

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        if self.melee_cd > 0:
            self.melee_cd = max(0.0, self.melee_cd - dt)
        seen = self.vision.update(dt, ctx["player_visible"], dist, ctx["player_crouch"],
                                  ctx.get("carrying", False), facing=ctx.get("facing", 1.0))
        if seen:
            self._on_vision(ctx)
        s = self.state
        self.alerted = s in ("PlayerNotice", "GetValuable", "GoToTarget", "PickUpTarget",
                             "TargetPlayer", "Throw")
        self.investigating = s == "Investigate"
        self.aiming = s in ("PlayerNotice", "TargetPlayer", "Throw")

        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = 1.0
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(2.0, 6.0)
            self.timer -= dt
            if self.timer <= 0: self.enter("Roam")
        elif s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.agent_destination = ctx["random_goal"]()
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1],
                               self.SPEED_ROAM, dt)
                if self.moving_timer > 2.0:
                    self.timer -= dt
                if self.timer <= 0 or ctx["dist_to"](self.agent_destination) < 1.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Investigate":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1],
                               self.SPEED_ROAM, dt)
                if self.moving_timer > 2.0:
                    self.timer -= dt
                if self.timer <= 0 or ctx["dist_to"](self.agent_destination) < 2.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "PlayerNotice":
            if self.impulse:
                self.impulse = False; self.timer = self.NOTICE_TIME
            self.timer -= dt
            if self.timer <= 0:
                self.enter("GetValuable")
        elif s == "GetValuable":
            if self.impulse:
                self.impulse = False; self.timer = self.GET_TIME
            self.timer -= dt
            if self.timer <= 0:
                # Valuable within 10 m of the player (carried item or dropped loot).
                self.has_target = bool(ctx.get("loot_available") and ctx["loot_available"]())
                if not self.has_target:
                    self.enter("Leave")
                else:
                    self.enter("GoToTarget")
        elif s == "GoToTarget":
            if self.impulse:
                self.impulse = False; self.timer = self.GOTO_TIME
            target = ctx.get("loot_pos")() if ctx.get("loot_pos") else None
            if target is None:
                self.enter("Leave")
            else:
                ctx["move_to"](target[0], target[1], self.SPEED_TARGET, dt)
                if math.hypot(target[0] - ctx["pos"][0], target[1] - ctx["pos"][1]) < self.PICKUP_RANGE:
                    self.enter("PickUpTarget")
                elif self.moving_timer > 2.0:
                    self.timer -= dt
                    if self.timer <= 0:
                        self.enter("Leave")
        elif s == "PickUpTarget":
            if self.impulse:
                self.impulse = False
                self.held_value = float(ctx["pickup_loot"]()) if ctx.get("pickup_loot") else 0.0
            self.enter("TargetPlayer")
        elif s == "TargetPlayer":
            if self.impulse:
                self.impulse = False; self.timer = self.TARGET_TIME
            ctx["move_to"](px, pz, self.SPEED_TARGET, dt)
            if dist <= self.MELEE_RANGE and self.melee_cd <= 0:
                dmg += self.MELEE_DAMAGE
                self.melee_cd = self.MELEE_COOLDOWN
            if self.THROW_MIN <= dist <= self.THROW_MAX and ctx["player_visible"]:
                self.enter("Throw")
            elif dist > self.THROW_MAX:
                pass  # keep approaching
            else:
                ctx["move_away"](self.SPEED_TARGET, dt)
                if self.timer <= self.TARGET_TIME - 2.0:
                    self.enter("Throw")
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Throw")
        elif s == "Throw":
            if self.impulse:
                self.impulse = False; self.timer = self.THROW_TIME
                self.attacks += 1
                hit = bool(ctx["player_visible"] and dist <= self.THROW_RANGE)
                if hit:
                    dmg += self.THROW_DAMAGE
                if ctx.get("throw_loot"):
                    ctx["throw_loot"](self.held_value, hit)
                self.held_value = 0.0
            self.timer -= dt
            if self.timer <= 0:
                if self.attacks >= self.MAX_ATTACKS or self.rng.random() <= 0.3:
                    self.enter("Leave")
                else:
                    self.enter("GetValuable")
        elif s == "Leave":
            if self.impulse:
                self.impulse = False; self.timer = self.LEAVE_TIME
                self.agent_destination = ctx["far_goal"]()
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1], 2.5, dt)
                if self.moving_timer > 2.0:
                    self.timer -= dt
                if self.timer <= 0 or ctx["dist_to"](self.agent_destination) < 1.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        return dmg


# ---------------------------------------------------------------------------
# Spewer / Slow Mouth (EnemySlowMouth.cs)
# ---------------------------------------------------------------------------
class SlowMouthSM(_BaseSM):
    SPEED_ROAM = 2.0           # prefab NavMeshAgent speed
    SPEED_GOTO = 8.0           # StateGoToPlayer OverrideAgent(8f, 8f, 0.1f) code literal
    NOTICE_TIME = 1.0          # StateNotice stateTimer = 1f
    GOTO_TIME = 5.0            # StateGoToPlayer stateTimer = 5f
    ATTACH_RANGE = 1.8         # AttachToPlayer: center distance < 1.8f
    ATTACHED_MIN, ATTACHED_MAX = 1.0, 15.0
    ATTACH_TOTAL_MIN, ATTACH_TOTAL_MAX = 20.0, 60.0
    PUKE_MIN, PUKE_MAX = 0.5, 3.0
    PUKE_DAMAGE = 10.0         # prefab HurtCollider.playerDamage
    PUKE_RANGE = 2.2           # APPROX
    DETACH_RANGE = 2.5         # APPROX
    LEAVE_TIME = 12.0
    SPAWN_TIME = 3.0           # StateSpawn stateTimer = 3f

    def __init__(self, rng=None):
        super().__init__(rng)
        self.vision = VisionModel(8.0, 3.5, 2.0, 4, 10)  # prefab
        self.agent_destination = None
        self.attached_timer = 0.0
        self.puke_done = False

    def hear_noise(self, x, z):
        if self.state in ("Idle", "Roam", "Investigate"):
            self.agent_destination = (x, z)
            self.enter("Investigate")

    def _on_vision(self, ctx):
        if self.state in ("Idle", "Roam", "Investigate"):
            self.enter("Notice")

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        seen = self.vision.update(dt, ctx["player_visible"], dist, ctx["player_crouch"],
                                  ctx.get("carrying", False), facing=ctx.get("facing", 1.0))
        if seen:
            self._on_vision(ctx)
        s = self.state
        self.alerted = s in ("Notice", "GoToPlayer", "GoToPlayerOver", "GoToPlayerUnder",
                             "Attack", "Attached", "Puke", "Detach")
        self.investigating = s == "Investigate"
        self.aiming = s in ("Notice", "GoToPlayer", "Attack", "Puke")

        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = self.SPAWN_TIME
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(5.0, 10.0)
            self.timer -= dt
            if self.timer <= 0: self.enter("Roam")
        elif s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(5.0, 10.0)
                self.agent_destination = ctx["random_goal"]()
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1],
                               self.SPEED_ROAM, dt)
                if self.timer <= 0 or ctx["dist_to"](self.agent_destination) < 1.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Investigate":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1],
                               self.SPEED_ROAM, dt)
                if self.timer <= 0 or ctx["dist_to"](self.agent_destination) < 1.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Notice":
            if self.impulse:
                self.impulse = False; self.timer = self.NOTICE_TIME
            self.timer -= dt
            if self.timer <= 0: self.enter("GoToPlayer")
        elif s == "GoToPlayer":
            if self.impulse:
                self.impulse = False; self.timer = self.GOTO_TIME
            ctx["move_to"](px, pz, self.SPEED_GOTO, dt)
            self.timer -= dt
            if dist < self.ATTACH_RANGE:
                self.enter("Attack")
            elif self.timer <= 0:
                self.enter("Idle")
        elif s == "Attack":
            if self.impulse:
                self.impulse = False
                self.attached_timer = self.rng.uniform(self.ATTACH_TOTAL_MIN, self.ATTACH_TOTAL_MAX)
            if dist < self.ATTACH_RANGE + 0.5:
                self.enter("Attached")
            else:
                self.enter("GoToPlayer")
        elif s == "Attached":
            if self.impulse:
                self.impulse = False
                self.timer = self.rng.uniform(self.ATTACHED_MIN, self.ATTACHED_MAX)
            # EnemySlowMouth is attached to the player's jaw; it stays on the player.
            if ctx.get("teleport"):
                ctx["teleport"](px, pz)
            self.attached_timer -= dt
            self.timer -= dt
            if self.attached_timer <= 0 or dist > self.DETACH_RANGE:
                self.enter("Detach")
            elif self.timer <= 0:
                self.enter("Puke")
        elif s == "Puke":
            if self.impulse:
                self.impulse = False
                self.timer = self.rng.uniform(self.PUKE_MIN, self.PUKE_MAX)
                self.puke_done = False
            if not self.puke_done and dist <= self.PUKE_RANGE:
                self.puke_done = True
                dmg += self.PUKE_DAMAGE
            self.timer -= dt
            self.attached_timer -= dt
            if self.timer <= 0:
                self.enter("Attached" if self.attached_timer > 0 else "Detach")
        elif s == "Detach":
            if self.impulse:
                self.impulse = False; self.timer = 0.5
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Leave")
        elif s == "Leave":
            if self.impulse:
                self.impulse = False; self.timer = self.LEAVE_TIME
                self.agent_destination = ctx["far_goal"]()
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1], 2.5, dt)
                if self.moving_timer > 2.0:
                    self.timer -= dt
                if self.timer <= 0 or ctx["dist_to"](self.agent_destination) < 1.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        return dmg


# ---------------------------------------------------------------------------
# Apex Predator / Duck (EnemyDuck.cs)
# ---------------------------------------------------------------------------
class DuckSM(_BaseSM):
    SPEED_GOTO = 3.0           # prefab NavMeshAgent speed
    SPEED_CHASE_NAV = 10.0     # StateChaseNavmesh OverrideAgent(10f, 10f, 0.1f)
    SPEED_CHASE_TOWARD = 5.0   # StateChaseTowards MoveTowards(..., 5f * dt)
    ROAM_SPEED = 3.0           # prefab NavMeshAgent speed (telemetry Roaming p90 3.01)
    SPAWN_TIME = 2.0           # StateSpawn stateTimer = 2f
    NOTICE_TIME = 1.0          # StateNotice stateTimer = 1f
    GOTO_TIME = 5.0            # StateGoToPlayer stateTimer = 5f
    ATTACK_START = 0.5         # StateAttackStart stateTimer = 0.5f
    TRANSFORM_TIME = 1.4       # StateTransform stateTimer = 1.4f
    DETRANSFORM_TIME = 2.0     # StateDeTransform stateTimer = 2f
    CHASE_TIMEOUT = 2.0        # APPROX lose sight timeout before moving back
    ATTACK_RANGE = 1.8         # APPROX contact
    ATTACK_DAMAGE = 10.0       # prefab HurtCollider.playerDamage
    ATTACK_COOLDOWN = 1.0      # APPROX
    AVOID_HIDE = True

    def __init__(self, rng=None):
        super().__init__(rng)
        self.vision = VisionModel(10.0, 2.0, 1.0, 4, 10, dot=0.15, dot_crouch=0.3, dot_crawl=0.3)  # prefab
        self.agent_destination = None
        self.attack_cd = 0.0
        self.lost_t = 0.0

    def hear_noise(self, x, z):
        if self.state in ("Idle", "Roam", "Investigate"):
            self.agent_destination = (x, z)
            self.enter("Investigate")

    def _on_vision(self, ctx):
        if self.state in ("Idle", "Roam", "Investigate"):
            self.enter("Notice")

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        if self.attack_cd > 0:
            self.attack_cd = max(0.0, self.attack_cd - dt)
        seen = self.vision.update(dt, ctx["player_visible"], dist, ctx["player_crouch"],
                                  ctx.get("carrying", False), facing=ctx.get("facing", 1.0))
        if seen:
            self._on_vision(ctx)
        s = self.state
        self.alerted = s in ("Notice", "GoToPlayer", "AttackStart", "Transform",
                             "ChaseNavmesh", "ChaseTowards", "ChaseMoveBack", "DeTransform")
        self.investigating = s == "Investigate"
        self.aiming = s in ("Notice", "AttackStart", "Transform", "ChaseTowards")

        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = self.SPAWN_TIME
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(2.0, 5.0)
            self.timer -= dt
            if self.timer <= 0: self.enter("Roam")
        elif s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.agent_destination = ctx["random_goal"]()
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1],
                               self.ROAM_SPEED, dt)
                if self.moving_timer > 2.0:
                    self.timer -= dt
                if self.timer <= 0 or ctx["dist_to"](self.agent_destination) < 1.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Investigate":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1],
                               self.ROAM_SPEED, dt)
                if self.moving_timer > 2.0:
                    self.timer -= dt
                if self.timer <= 0 or ctx["dist_to"](self.agent_destination) < 1.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Notice":
            if self.impulse:
                self.impulse = False; self.timer = self.NOTICE_TIME
            self.timer -= dt
            if self.timer <= 0: self.enter("GoToPlayer")
        elif s == "GoToPlayer":
            if self.impulse:
                self.impulse = False; self.timer = self.GOTO_TIME
            ctx["move_to"](px, pz, self.SPEED_GOTO, dt)
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Idle")
            elif dist < 2.2:
                self.enter("AttackStart")
        elif s == "AttackStart":
            if self.impulse:
                self.impulse = False; self.timer = self.ATTACK_START
            self.timer -= dt
            if self.timer <= 0: self.enter("Transform")
        elif s == "Transform":
            if self.impulse:
                self.impulse = False; self.timer = self.TRANSFORM_TIME
            self.timer -= dt
            if self.timer <= 0:
                self.lost_t = 0.0
                self.enter("ChaseNavmesh")
        elif s == "ChaseNavmesh":
            ctx["move_to"](px, pz, self.SPEED_CHASE_NAV, dt)
            if ctx["player_visible"]:
                self.enter("ChaseTowards")
        elif s == "ChaseTowards":
            if self.impulse:
                self.impulse = False; self.lost_t = 0.0
            ctx["move_to"](px, pz, self.SPEED_CHASE_TOWARD, dt)
            if dist <= self.ATTACK_RANGE and self.attack_cd <= 0:
                dmg += self.ATTACK_DAMAGE
                self.attack_cd = self.ATTACK_COOLDOWN
            if not ctx["player_visible"]:
                self.lost_t += dt
                if self.lost_t >= self.CHASE_TIMEOUT:
                    self.enter("ChaseNavmesh")
            else:
                self.lost_t = 0.0
        elif s == "ChaseMoveBack":
            if self.impulse:
                self.impulse = False; self.timer = 10.0
            ctx["move_to"](px, pz, 2.0, dt)  # APPROX falling back to navmesh
            self.timer -= dt
            if self.timer <= 0:
                self.enter("DeTransform")
        elif s == "DeTransform":
            if self.impulse:
                self.impulse = False; self.timer = self.DETRANSFORM_TIME
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Idle")
        return dmg


# ---------------------------------------------------------------------------
# Tick (EnemyTick.cs)
# ---------------------------------------------------------------------------
class TickSM(_BaseSM):
    SPEED_RUN = 4.0            # StateRunAway OverrideAgent(4f, 12f, 0.25f)
    SPAWN_TIME = 2.0           # StateSpawn stateTimer = 2f
    NOTICE_TIME = 1.0          # StateNotice stateTimer = 1f
    TUMBLE_TIME = 0.25         # StateTumble stateTimer = 0.25f
    BITE_TIME = 0.5            # StateBite initial stateTimer = 0.5f
    BITE_RANGE = 2.0           # StateTumble: distance < 2f -> Bite
    SUCK_DAMAGE = 10           # healthPerSuck = 10 (telemetry damage=10)
    SUCK_INTERVAL = 0.9        # 0.8 + syncedHealth * 0.01 (max health 10 -> 0.9)
    LATCH_BREAK_RANGE = 4.0    # StateBite: num > 4f -> TumbleEnd
    TUMBLE_END_TIME = 2.0      # StateTumbleEnd stateTimer = 2f
    RUN_AWAY_TIME = 5.0        # StateRunAway stateTimer = 5f
    LEAVE_TIME = 5.0
    MAX_STOLEN_HEALTH = 100    # EnemyTickAnim.maxHealth default 100 (violates cap when full)

    def __init__(self, rng=None):
        super().__init__(rng)
        self.vision = VisionModel(10.0, 3.5, 2.0, 4, 5, dot_crouch=0.5, dot_crawl=0.7, triggers_crawl=8)  # prefab
        self.suck_timer = 0.0
        self.agent_destination = None
        self.latched = False
        self.stolen = 0

    def hear_noise(self, x, z):
        if self.state in ("Idle", "Roam", "Investigate"):
            self.agent_destination = (x, z)
            self.enter("Investigate")

    def _on_vision(self, ctx):
        if self.state in ("Idle", "Roam", "Investigate"):
            self.enter("Notice")

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        seen = self.vision.update(dt, ctx["player_visible"], dist, ctx["player_crouch"],
                                  ctx.get("carrying", False), facing=ctx.get("facing", 1.0))
        if seen:
            self._on_vision(ctx)
        s = self.state
        self.alerted = s in ("Notice", "Tumble", "Bite", "TumbleEnd", "RunAway", "RunAwayIdle")
        self.latched = s == "Bite"
        self.investigating = s == "Investigate"
        self.aiming = s in ("Notice", "Tumble")

        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = self.SPAWN_TIME
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(2.0, 5.0)
            self.timer -= dt
            if self.timer <= 0: self.enter("Roam")
        elif s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.agent_destination = ctx["random_goal"]()
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1], 1.6, dt)
                if self.timer <= 0 or ctx["dist_to"](self.agent_destination) < 1.5:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Investigate":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1], 1.6, dt)
                if self.timer <= 0 or ctx["dist_to"](self.agent_destination) < 1.5:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Notice":
            if self.impulse:
                self.impulse = False; self.timer = self.NOTICE_TIME
            self.timer -= dt
            if self.timer <= 0:
                # EnemyTick bites the object held in the player's grab beam.
                if ctx.get("carrying") and dist < 12.0:
                    self.enter("Tumble")
                else:
                    self.enter("Idle")
        elif s == "Tumble":
            if self.impulse:
                self.impulse = False; self.timer = self.TUMBLE_TIME
            ctx["move_to"](px, pz, 5.0, dt)  # APPROX pounce speed
            self.timer -= dt
            if dist < self.BITE_RANGE:
                self.enter("Bite")
            elif self.timer <= 0:
                self.enter("TumbleEnd")
        elif s == "Bite":
            if self.impulse:
                self.impulse = False; self.timer = self.BITE_TIME; self.suck_timer = 0.0
            if self.suck_timer <= 0.0:
                dmg += self.SUCK_DAMAGE
                self.stolen += self.SUCK_DAMAGE
                self.suck_timer = self.SUCK_INTERVAL
            else:
                self.suck_timer -= dt
            # EnemyTick.StateBite ends if the player is no longer using the grab
            # beam (dropped loot) or the tick is shaken off (> 4 m).
            if not ctx.get("carrying") or self.stolen >= self.MAX_STOLEN_HEALTH:
                self.enter("TumbleEnd")
            elif ctx.get("teleport"):
                ctx["teleport"](px, pz)  # latched/riding the player
            elif dist > self.LATCH_BREAK_RANGE:
                self.enter("TumbleEnd")
        elif s == "TumbleEnd":
            if self.impulse:
                self.impulse = False; self.timer = self.TUMBLE_END_TIME
            self.timer -= dt
            if self.timer <= 0: self.enter("RunAway")
        elif s == "RunAway":
            if self.impulse:
                self.impulse = False; self.timer = self.RUN_AWAY_TIME
                self.agent_destination = ctx["far_goal"]()
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1],
                               self.SPEED_RUN, dt)
            self.timer -= dt
            if self.timer <= 0:
                self.done = True
        return dmg


# ---------------------------------------------------------------------------
# Shadow Child / ThinMan (EnemyThinMan.cs)
# ---------------------------------------------------------------------------
class ThinManSM(_BaseSM):
    ONSCREEN_HOLD = 0.5        # APPROX tentacleLerp growth while on screen
    ATTACK_TIME = 1.0          # StateAttack stateTimer = 1f
    TENTACLE_TIME = 0.1        # StateTentacleExtend stateTimer = 0.1f
    DAMAGE_TIME = 0.5          # StateDamage stateTimer = 0.5f
    DAMAGE = 50                # HurtOther(50, ...) literal
    TELEPORT_MIN, TELEPORT_MAX = 3.0, 30.0  # LevelPointGetWithinDistance(..., 3f, 30f)
    TELEPORT_PERIOD = 4.0      # APPROX roam teleport cadence

    def __init__(self, rng=None):
        super().__init__(rng)
        self.onscreen_t = 0.0
        self.tp_t = 0.0
        self.hit_done = False
        self.drop_done = False

    def _teleport(self, ctx):
        for _ in range(16):
            g = ctx["random_goal_near_player"]()
            if g is None:
                return
            d = math.hypot(g[0] - ctx["px"], g[1] - ctx["pz"])
            if self.TELEPORT_MIN <= d <= self.TELEPORT_MAX:
                ctx["teleport"](g[0], g[1])
                return
        g = ctx["random_goal_near_player"]()
        if g is not None:
            ctx["teleport"](g[0], g[1])

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        s = self.state
        self.alerted = s in ("OnScreen", "Notice", "Attack", "TentacleExtend", "Damage")
        self.aiming = s in ("Attack", "TentacleExtend")
        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = 1.0
            self.timer -= dt
            if self.timer <= 0: self.enter("Stand")
        elif s == "Stand":
            self.onscreen_t = 0.0
            if self.impulse:
                self.impulse = False; self.tp_t = self.rng.uniform(2.0, self.TELEPORT_PERIOD)
            if ctx.get("on_screen", False) and dist <= 20.0:
                self.enter("OnScreen")
            else:
                self.tp_t -= dt
                if self.tp_t <= 0:
                    self._teleport(ctx)
                    self.tp_t = self.rng.uniform(2.0, self.TELEPORT_PERIOD)
        elif s == "OnScreen":
            if self.impulse:
                self.impulse = False; self.onscreen_t = 0.0
            if ctx.get("on_screen", False) and ctx["player_visible"]:
                self.onscreen_t += dt
                if self.onscreen_t >= self.ONSCREEN_HOLD:
                    self.enter("Notice")
            else:
                self.onscreen_t = 0.0
                self.enter("Stand")
        elif s == "Notice":
            self.enter("Attack")
        elif s == "Attack":
            if self.impulse:
                self.impulse = False; self.timer = self.ATTACK_TIME
            self.timer -= dt
            if self.timer <= 0: self.enter("TentacleExtend")
        elif s == "TentacleExtend":
            if self.impulse:
                self.impulse = False; self.timer = self.TENTACLE_TIME
            self.timer -= dt
            if self.timer <= 0: self.enter("Damage")
        elif s == "Damage":
            if self.impulse:
                self.impulse = False; self.timer = self.DAMAGE_TIME
                self.hit_done = False; self.drop_done = False
            if not self.hit_done:
                self.hit_done = True
                dmg += self.DAMAGE
                if ctx.get("drop_item"):
                    ctx["drop_item"]()  # forces release of held objects
            self.timer -= dt
            if self.timer <= 0:
                self.done = True  # Despawn after hit
        return dmg


# ---------------------------------------------------------------------------
# Peeper / CeilingEye (EnemyCeilingEye.cs)
# ---------------------------------------------------------------------------
class CeilingEyeSM(_BaseSM):
    SPAWN_TIME = 5.0           # StateSpawn stateTimer = 5f
    IDLE_MIN, IDLE_MAX = 20.0, 60.0
    WAIT_TIME = 3.0            # eyeDamageWaitTimer = 3f
    DAMAGE = 2                 # HurtOther(2, ...) literal
    DAMAGE_INTERVAL = 1.0      # eyeDamageTimer = 1f
    VISION_RANGE = 20.0        # PlayerVisionCheck(..., 20f, ...)
    LOSE_TIME = 0.5            # stateTimer = 0.5f while visible
    TARGET_LOST_TIME = 3.0     # StateTargetLost stateTimer = 3f

    def __init__(self, rng=None):
        super().__init__(rng)
        self.wait_timer = 0.0
        self.dmg_timer = 0.0
        self.lost_t = 0.0
        self.visible_hold = 0.0

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        s = self.state
        self.alerted = s in ("HasTarget", "TargetLost")
        self.aiming = s == "HasTarget"
        visible = bool(ctx["player_visible"] and dist <= self.VISION_RANGE)
        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = self.SPAWN_TIME
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(self.IDLE_MIN, self.IDLE_MAX)
            self.timer -= dt
            # OnVisionTrigger: EnemyCeilingEye only acts when a player is in
            # vision (PlayerVisionCheck up to 20 m / LOS).
            if visible:
                self.enter("HasTarget")
            elif self.timer <= 0:
                self.enter("Idle")
        elif s == "HasTarget":
            if self.impulse:
                self.impulse = False
                self.wait_timer = self.WAIT_TIME
                self.dmg_timer = 0.0
                self.visible_hold = 0.0
            if not visible:
                self.visible_hold += dt
                if self.visible_hold > self.LOSE_TIME:
                    self.enter("TargetLost")
            else:
                self.visible_hold = 0.0
            if self.wait_timer > 0:
                self.wait_timer -= dt
            else:
                self.dmg_timer -= dt
                if self.dmg_timer <= 0:
                    dmg += self.DAMAGE
                    self.dmg_timer = self.DAMAGE_INTERVAL
        elif s == "TargetLost":
            if self.impulse:
                self.impulse = False; self.timer = self.TARGET_LOST_TIME
            if visible:
                self.enter("HasTarget")
            else:
                self.timer -= dt
                if self.timer <= 0:
                    self.done = True
        return dmg


# ---------------------------------------------------------------------------
# Elsa (EnemyElsa.cs) — big/aggressive form approximation
# ---------------------------------------------------------------------------
class ElsaSM(_BaseSM):
    """Big Elsa chaser (after provocation/transformation).

    The small passive dog + petting loop needs a PET/interact action that the
    5-option threat policy does not have, so the simulator scenario represents
    the provoked big form. Speeds/timers APPROX from docs/ENEMIES.md.
    """
    SPEED = 3.0                # EnemyElsa OverrideMoveSpeed(3f)
    NOTICE_TIME = 1.0
    GOTO_TIME = 10.0
    ATTACK_RANGE = 2.2
    ATTACK_DAMAGE = 5.0        # prefab HurtCollider.playerDamage
    ATTACK_COOLDOWN = 0.5      # prefab playerDamageCooldown

    def __init__(self, rng=None):
        super().__init__(rng)
        self.vision = VisionModel(10.0, 2.0, 1.0, 4, 10, phys_object_radius=0.0, dot=0.15, dot_crouch=0.3, dot_crawl=0.3)  # prefab
        self.attack_cd = 0.0
        self.agent_destination = None

    def hear_noise(self, x, z):
        if self.state in ("Idle", "Roam", "Investigate"):
            self.agent_destination = (x, z)
            self.enter("Investigate")

    def _on_vision(self, ctx):
        if self.state in ("Idle", "Roam", "Investigate"):
            self.enter("Notice")

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        if self.attack_cd > 0: self.attack_cd = max(0.0, self.attack_cd - dt)
        seen = self.vision.update(dt, ctx["player_visible"], dist, ctx["player_crouch"],
                                  ctx.get("carrying", False), facing=ctx.get("facing", 1.0))
        if seen: self._on_vision(ctx)
        s = self.state
        self.alerted = s in ("Notice", "GoToPlayer", "Attack")
        self.investigating = s == "Investigate"
        self.aiming = s == "Notice"
        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = 2.0
            self.timer -= dt
            if self.timer <= 0: self.enter("Idle")
        elif s == "Idle":
            if self.impulse:
                self.impulse = False; self.timer = self.rng.uniform(2.0, 5.0)
            self.timer -= dt
            if self.timer <= 0: self.enter("Roam")
        elif s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
                self.agent_destination = ctx["random_goal"]()
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1], 1.0, dt)
                if self.timer <= 0 or ctx["dist_to"](self.agent_destination) < 1.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Investigate":
            if self.impulse:
                self.impulse = False; self.timer = 5.0
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1], 1.5, dt)
                if self.timer <= 0 or ctx["dist_to"](self.agent_destination) < 2.0:
                    self.enter("Idle")
            else:
                self.enter("Idle")
        elif s == "Notice":
            if self.impulse:
                self.impulse = False; self.timer = self.NOTICE_TIME
            self.timer -= dt
            if self.timer <= 0: self.enter("GoToPlayer")
        elif s == "GoToPlayer":
            if self.impulse:
                self.impulse = False; self.timer = self.GOTO_TIME
            ctx["move_to"](px, pz, self.SPEED, dt)
            self.timer -= dt
            if dist <= self.ATTACK_RANGE and self.attack_cd <= 0:
                dmg += self.ATTACK_DAMAGE
                self.attack_cd = self.ATTACK_COOLDOWN
            if self.timer <= 0: self.enter("Idle")
        return dmg


# ---------------------------------------------------------------------------
# Oogly (EnemyOogly.cs) — simplified teleport/dive approximation
# ---------------------------------------------------------------------------
class OoglySM(_BaseSM):
    SPEED_ROAM = 2.3           # APPROX (telemetry Roaming p90 ~2.37)
    SPEED_DIVE = 5.0           # APPROX
    SPAWN_TIME = 1.0
    SPOT_RANGE = 19.0          # prefab VisionDistance
    DIVE_TIMEOUT = 4.0         # APPROX
    WRESTLE_TIME = 2.0         # APPROX
    STUN_TIME = 2.0            # APPROX (post-attack recovery)
    TELEPORT_TIME = 1.0        # StateTeleportOut/In timers drive animation; APPROX 1s each
    ATTACK_RANGE = 1.8         # APPROX
    ATTACK_DAMAGE = 4.0        # prefab HurtCollider.playerDamage
    ATTACK_COOLDOWN = 1.0      # APPROX

    def __init__(self, rng=None):
        super().__init__(rng)
        self.agent_destination = None
        self.attack_cd = 0.0
        self.wrestle_done = False

    def _teleport_near(self, ctx):
        g = ctx["random_goal_near_player"]()
        if g is not None and ctx.get("teleport"):
            ctx["teleport"](g[0], g[1])

    def _on_vision(self, ctx):
        if self.state in ("CeilingRoam", "Idle", "Roam"):
            self.enter("Dive")

    def update(self, dt, ctx):
        dmg = 0.0
        px, pz = ctx["px"], ctx["pz"]
        dist = ctx["dist"]
        self.tick_timers(ctx, dt)
        if self.attack_cd > 0: self.attack_cd = max(0.0, self.attack_cd - dt)
        s = self.state
        self.alerted = s in ("Dive", "WrestlePlayer", "TeleportOut", "TeleportIn")
        self.aiming = s in ("Dive", "WrestlePlayer")
        if s == "Spawn":
            if self.impulse: self.impulse = False; self.timer = self.SPAWN_TIME
            self.timer -= dt
            if self.timer <= 0: self.enter("CeilingRoam")
        elif s == "CeilingRoam" or s == "Idle" or s == "Roam":
            if self.impulse:
                self.impulse = False; self.timer = 6.0
                self.agent_destination = ctx["random_goal"]()
            if self.agent_destination is not None:
                ctx["move_to"](self.agent_destination[0], self.agent_destination[1],
                               self.SPEED_ROAM, dt)
            # Oogly finds players within 20 m via vision (docs / script).
            if dist <= self.SPOT_RANGE and ctx["player_visible"]:
                self.enter("Dive")
            elif self.timer <= 0:
                self.enter("TeleportOut")
            else:
                self.timer -= dt
        elif s == "Dive":
            if self.impulse:
                self.impulse = False; self.timer = self.DIVE_TIMEOUT
            ctx["move_to"](px, pz, self.SPEED_DIVE, dt)
            self.timer -= dt
            if dist <= self.ATTACK_RANGE:
                self.enter("WrestlePlayer")
            elif self.timer <= 0:
                self.enter("TeleportOut")
        elif s == "WrestlePlayer":
            if self.impulse:
                self.impulse = False; self.timer = self.WRESTLE_TIME
                self.wrestle_done = False
            if not self.wrestle_done and dist <= self.ATTACK_RANGE + 0.5:
                self.wrestle_done = True
                dmg += self.ATTACK_DAMAGE
                if ctx.get("drop_item"):
                    ctx["drop_item"]()
            self.timer -= dt
            if self.timer <= 0:
                self.enter("Stunned")
        elif s == "Stunned":
            if self.impulse:
                self.impulse = False; self.timer = self.STUN_TIME
            self.timer -= dt
            if self.timer <= 0:
                self.enter("TeleportOut")
        elif s == "TeleportOut":
            if self.impulse:
                self.impulse = False; self.timer = self.TELEPORT_TIME
            self.timer -= dt
            if self.timer <= 0:
                self._teleport_near(ctx)
                self.enter("TeleportIn")
        elif s == "TeleportIn":
            if self.impulse:
                self.impulse = False; self.timer = self.TELEPORT_TIME
            self.timer -= dt
            if self.timer <= 0:
                self.enter("CeilingRoam")
        return dmg
