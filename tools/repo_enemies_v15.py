#!/usr/bin/env python3
"""The last 15 enemies, ported from the decompiled scripts (v15).

  EnemyBang + EnemyBangDirector -> BangerSM     EnemyBirthdayBoy -> BirthdaySM
  EnemyUpscream -> UpscreamSM                   EnemyBowtie -> BowtieSM
  EnemyVirus -> VirusSM                         EnemyTumbler -> TumblerSM (Chef)
  EnemyFloater -> MentalistSM                   EnemyHeadGrabber -> HeadGrabberSM
  EnemyHidden -> HiddenSM                       EnemyShadow -> LoomSM
  EnemySpinny -> GambitSM                       EnemyHeartHugger -> HeartHuggerSM
  EnemyTricycle -> BellaSM                      EnemyElsa -> ElsaSM
  EnemyOogly -> OoglySM

State names, timers, ranges and speeds are script literals. Senses, walking speeds,
damage and hit forces are prefab values (docs/PREFAB_VALUES.md). Anything the files
do not say is marked APPROX. Enemies act on the player through ctx:
  knock(sec, fx, fz, impact)  thrown down for sec; impact = damage on landing or on a wall
  drag(x, z, speed, dt)       pulled along; hold(x, z)  carried to a point
A negative return value heals. Pushes that do not knock the player over are left out.
"""
from __future__ import annotations
import math

from repo_enemies_extra import VisionModel, _BaseSM


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


class _SM(_BaseSM):
    """One method per state (s_<State>); walking, waiting and sight are shared."""
    VISION = {}              # EnemyVision defaults: 10 m, dots .4/.6/.9, 4/10/20 sightings
    SPEED = 1.0              # NavMeshAgent speed
    CALM = ("Idle", "Roam", "Investigate", "Leave")   # states OnVision reacts in
    ALERT = AIM = ()
    IDLE = (2.0, 5.0)
    AFTER_STUN = "Idle"
    NOTICE, WANDER = "Notice", "Roam"
    heavy = False            # Enemy.OverrideType(Heavy): a tumble does not stun it
    yaw = None               # set while the script turns it slower than usual

    def __init__(self, rng=None):
        super().__init__(rng)
        self.vision = VisionModel(**self.VISION) if self.VISION is not None else None
        self.goal = None
        self.pos = (0.0, 0.0)
        self.blind = 0.0     # Vision.DisableVision
        self.attacks = 0
        self.hit_cd = 0.0
        self.unseen = 0.0

    def enter(self, state):
        super().enter(state)
        if state == "Leave":  # SemiFunc.EnemyLeaveStart: blind for 5 s
            self.blind = 5.0
            if self.vision: self.vision.reset()

    # --- helpers ---
    def first(self, sec=0.0):
        """stateImpulse: True on the first tick of a state, and starts its timer."""
        if not self.impulse: return False
        self.impulse = False; self.timer = sec
        return True

    def wait(self, dt, sec, then):
        self.first(sec)
        self.timer -= dt
        if self.timer <= 0: self.enter(then)
        return self.state == then

    def walk(self, ctx, dt, speed, reach=1.0, then="Idle", pick=None):
        """Go to self.goal. The 5 s timer only runs while stuck (notMovingTimer > 2)."""
        if self.first(5.0) and pick: self.goal = pick()
        if self.goal is None: self.enter(then); return
        ctx["move_to"](self.goal[0], self.goal[1], speed, dt)
        if self.moving_timer > 2.0: self.timer -= dt
        if self.timer <= 0 or ctx["dist_to"](self.goal) < reach: self.enter(then)

    def chase(self, ctx, dt, speed, stop=0.0):
        if ctx["dist"] > stop: ctx["move_to"](ctx["px"], ctx["pz"], speed, dt)

    def away(self, ctx, force):
        d = max(ctx["dist"], 1e-6)
        return (ctx["px"] - self.pos[0]) / d * force, (ctx["pz"] - self.pos[1]) / d * force

    def hit(self, ctx, reach, dmg, cd, sec=0.0, force=0.0, impact=0.0):
        """HurtCollider touching the player. reach is APPROX (collider plus body)."""
        if self.hit_cd > 0 or ctx["dist"] > reach or not ctx["player_visible"]: return 0.0
        self.hit_cd = cd
        if sec: ctx["knock"](sec, *self.away(ctx, force), impact)
        return dmg

    def hear_noise(self, x, z):
        if self.state in self.CALM and self.state != "Leave":
            self.goal = (x, z); self.enter("Investigate")

    def on_vision(self, ctx):
        if self.state in self.CALM: self.enter(self.NOTICE)

    def on_hurt(self): pass
    def after_stun(self): self.enter(self.AFTER_STUN)

    # --- shared states ---
    def s_Spawn(self, dt, ctx): self.wait(dt, 2.0, "Idle")
    def s_Idle(self, dt, ctx): self.wait(dt, self.rng.uniform(*self.IDLE), self.WANDER)
    def s_Roam(self, dt, ctx): self.walk(ctx, dt, self.SPEED, pick=lambda: ctx["goal"](10, 25))
    def s_Investigate(self, dt, ctx): self.walk(ctx, dt, self.SPEED, 2.0)

    def leave(self, ctx, dt, speed):
        self.walk(ctx, dt, speed, pick=ctx["leave_goal"])

    def update(self, dt, ctx):
        self.pos = ctx["pos"]
        self.tick_timers(ctx, dt)
        self.hit_cd = max(0.0, self.hit_cd - dt); self.blind = max(0.0, self.blind - dt)
        self.unseen = 0.0 if ctx["player_visible"] else self.unseen + dt
        if self.vision is not None and self.blind <= 0 and self.vision.update(
                dt, ctx["player_visible"], ctx["dist"], ctx["player_crouch"], ctx["carrying"], facing=ctx["facing"]):
            self.on_vision(ctx)
        self.yaw = None
        dmg = getattr(self, "s_" + self.state)(dt, ctx) or 0.0
        s = self.state
        self.alerted = s in self.ALERT; self.aiming = s in self.AIM; self.investigating = s == "Investigate"
        return dmg


class BangerSM(_SM):
    """Three share one director. Seeing the player lights a 15 s fuse; at zero it explodes."""
    SPEED = 3.0
    FUSE = 15.0              # fuseLerp += dt / 15
    RADIUS, DAMAGE = 1.5, 30.0   # explosion size 1; damage to player
    ALERT = ("FuseDelay", "Fuse", "Move", "MoveUnder")
    AIM = ("Fuse", "Move", "MoveUnder")
    CALM = ("Idle", "Roam")
    # ponytail: the small 15-damage blast of a Banger killed by hand is left out

    def __init__(self, rng=None):
        super().__init__(rng)
        self.fuse = None; self.director = None; self.back = None

    def lead(self, ctx):
        if self.director is None:
            self.director = next((p.director for p in ctx["peers"]() if p.director), None) \
                or {"state": "Idle", "timer": self.rng.uniform(20, 30), "goal": ctx["pos"], "boss": self}
        d = self.director
        if d["boss"].done: d["boss"] = self
        return d

    def update(self, dt, ctx):
        d = self.lead(ctx)
        if d["boss"] is self:
            d["timer"] -= dt
            if d["state"] == "Attack" and d["timer"] > 0.5: d["goal"] = (ctx["px"], ctx["pz"])
            if d["timer"] <= 0:
                if d["state"] == "Idle": d["goal"] = ctx["goal"](10, 25) or d["goal"]
                d["state"], d["timer"] = "Idle", self.rng.uniform(20, 30)
        dmg = super().update(dt, ctx)
        if self.fuse is not None:
            self.fuse += dt / self.FUSE
            if self.fuse >= 1.0:
                self.done = True
                ctx["explosion"](*self.pos)
                for p in ctx["peers"]():     # OnExplodeHitEnemy: neighbours go off next
                    if p is not self and math.dist(p.pos, self.pos) <= self.RADIUS + 0.5:
                        p.fuse = max(p.fuse or 0.0, self.rng.uniform(0.96, 0.98))
                if ctx["dist"] <= self.RADIUS + 0.3 and ctx["player_visible"]: dmg += self.DAMAGE
        return dmg

    def hear_noise(self, x, z):
        if self.director and self.director["state"] == "Idle":
            self.director.update(goal=(x, z), timer=self.rng.uniform(20, 30))

    def on_vision(self, ctx, chain=True):
        d = self.lead(ctx)
        if d["state"] != "Attack": d.update(state="Attack", timer=3.0, goal=(ctx["px"], ctx["pz"]))
        else: d["timer"] = max(d["timer"], 2.0)
        if self.state in self.CALM:
            self.enter("FuseDelay" if self.fuse is None else "Move")
            for p in ctx["peers"]() if chain else ():
                if p is not self and math.dist(p.pos, self.pos) < 2.0: p.on_vision(ctx, False)

    def s_Idle(self, dt, ctx):
        if ctx["dist_to"](self.director["goal"]) > 2.0: self.enter("Roam")

    def s_Roam(self, dt, ctx):
        self.first(2.0); g = self.director["goal"]; d = ctx["dist_to"](g)
        ctx["move_to"](g[0], g[1], self.SPEED, dt)
        if d <= 2.0: self.timer -= dt
        if d <= 0.5 or self.timer <= 0: self.enter("Idle")

    def s_FuseDelay(self, dt, ctx): self.wait(dt, self.rng.uniform(0.1, 1.0), "Fuse")

    def s_Fuse(self, dt, ctx):
        if self.impulse: self.fuse = self.fuse or 0.0
        self.wait(dt, 1.5, "Move")

    def s_Move(self, dt, ctx):
        g = self.director["goal"]
        if self.director["state"] != "Attack": self.enter("Idle"); return
        self.back = self.pos
        if ctx["dist_to"](g) > 1.5: ctx["move_to"](g[0], g[1], self.SPEED, dt)
        elif ctx["player_crawl"]: self.enter("MoveUnder")

    def s_MoveUnder(self, dt, ctx):
        self.first(2.0)
        if self.unseen > 0: self.timer -= dt
        else: self.timer = 2.0; self.director["timer"] = max(self.director["timer"], 1.0)
        if self.timer <= 0 or self.director["state"] != "Attack" or not ctx["player_crawl"]: self.enter("MoveBack")
        elif ctx["dist"] > 1.0: ctx["crawl_to"](ctx["px"], ctx["pz"], self.SPEED, dt)

    def s_MoveBack(self, dt, ctx):
        ctx["crawl_to"](self.back[0], self.back[1], self.SPEED, dt)
        if ctx["dist_to"](self.back) <= 0.2: self.enter("Move" if self.fuse is not None else "Idle")


class UpscreamSM(_SM):
    """Runs up, screams, and the scream throws you across the room."""
    NOTICE = "PlayerNotice"
    VISION = dict(dot_crouch=0.5, dot_crawl=0.7, triggers_crouch=5, triggers_crawl=8)
    SPEED = 2.5
    IDLE = (3.0, 8.0)        # IdleBreak (2 s of noise every 45-90 s) changes nothing and is left out
    ALERT = ("PlayerNotice", "GoToPlayer", "Attack"); AIM = ("Attack",)

    def on_vision(self, ctx):
        if self.state == "GoToPlayer": self.timer = 2.0
        super().on_vision(ctx)

    def s_PlayerNotice(self, dt, ctx): self.wait(dt, 0.5, "GoToPlayer")

    def s_GoToPlayer(self, dt, ctx):
        self.first(2.0); self.timer -= dt
        self.chase(ctx, dt, 5.0)
        if ctx["dist"] < 1.5: self.enter("Attack")
        elif self.timer <= 0: self.enter("Leave")

    def s_Attack(self, dt, ctx):
        dmg = 0.0
        if self.first(1.5): self.attacks += 1; ctx["drop_item"]()   # physGrabber.ReleaseObject
        before = self.timer; self.timer -= dt
        if before > 1.0 >= self.timer:   # APPROX: moment of the animation event
            # EnemyUpscreamAnim.AttackImpulse: 45 along lerp(to player, up, 0.6), no range check
            dmg = self.hit(ctx, 2.0, 2.0, 1.0)
            ctx["knock"](1.5, *self.away(ctx, 45 * 0.4), 10.0)
        if self.timer <= 0:
            self.enter("Leave" if self.attacks >= 3 or self.rng.random() <= 0.5 else "Idle")
        return dmg

    def s_Leave(self, dt, ctx):
        self.attacks = 0
        self.leave(ctx, dt, self.SPEED + 2.5)


class VirusSM(_SM):
    """Creeps up while you look away. Its attack does nothing in code; it only puts
    pop-up windows on the screen (EnemyVirus), which the sim has no use for."""
    SPEED = 1.2
    IDLE = (1.0, 1.0)
    STRIKE = "Attack"
    SNEAK, APPROACH, LEAVE = 1.5, 2.0, 1.5
    ALERT = ("Notice", "GoToPlayer", "Attack"); AIM = ("Attack",)

    def on_vision(self, ctx):
        if self.state in ("GoToPlayer", "Sneak"): self.timer = 2.0
        elif self.state in self.CALM: self.enter("Notice" if ctx["on_screen"] else "Sneak")

    def on_hurt(self): self.enter("Idle")

    def s_Sneak(self, dt, ctx):
        self.first(2.0); self.timer -= dt
        self.chase(ctx, dt, self.SNEAK)
        if ctx["dist"] < 2.0 or ctx["on_screen"]: self.enter("Notice")
        elif self.timer <= 0: self.enter("Idle")

    def s_Notice(self, dt, ctx):
        self.wait(dt, 1.0, self.STRIKE if ctx["dist"] < 2.5 else "GoToPlayer")

    def s_GoToPlayer(self, dt, ctx):
        self.first(2.0); self.timer -= dt
        self.chase(ctx, dt, self.APPROACH)
        if ctx["dist"] < 2.0 and self.timer > 1.5: self.enter(self.STRIKE)
        elif self.timer <= 0: self.enter("Idle")

    def s_Attack(self, dt, ctx): self.wait(dt, 2.0, "Leave")
    def s_Leave(self, dt, ctx): self.leave(ctx, dt, self.LEAVE)


class MentalistSM(VirusSM):
    """EnemyFloater + FloaterAttackLogic: lifts everyone within 4 m, walls or not, then slams them."""
    RANGE, KEEP, SMASH = 4.0, 4.8, 50.0
    STRIKE = "ChargeAttack"
    ALERT = ("Notice", "GoToPlayer", "ChargeAttack", "DelayAttack", "Attack"); AIM = ALERT[2:]
    caught = False

    def s_ChargeAttack(self, dt, ctx):
        if self.impulse: self.attacks += 1; self.caught = False
        self.caught = self.caught or ctx["dist"] <= self.RANGE   # rechecked all through the charge
        if self.caught: ctx["knock"](2.0)
        self.wait(dt, 7.0, "DelayAttack")

    def s_DelayAttack(self, dt, ctx):
        self.caught = self.caught and ctx["dist"] <= self.KEEP
        if self.caught: ctx["knock"](2.0)
        self.wait(dt, 3.0, "Attack")

    def s_Attack(self, dt, ctx):     # the slam
        dmg = 0.0
        if self.impulse:
            if self.caught: dmg = self.SMASH
            if ctx["loot_near"](self.RANGE): ctx["damage_loot"](0.3)   # APPROX: loot is slammed too
        self.wait(dt, 2.0, "Leave" if self.attacks >= 3 or self.rng.random() <= 0.3 else "Idle")
        return dmg

    def s_Leave(self, dt, ctx):
        self.attacks = 0
        super().s_Leave(dt, ctx)


class HiddenSM(_SM):
    """Invisible. Picks you up, runs off with you and drops you far away. No damage."""
    NOTICE = "PlayerNotice"
    SPEED = 1.5
    ALERT = ("PlayerNotice", "PlayerGoTo", "PlayerPickup", "PlayerMove", "PlayerRelease"); AIM = ("PlayerPickup", "PlayerMove")
    AFTER_STUN = "Leave"
    stay = 1.0               # SpawnedTimerSet(1): gone a second after it starts to leave

    def on_vision(self, ctx):
        if self.state == "PlayerGoTo": self.timer = 2.0
        super().on_vision(ctx)

    def s_PlayerNotice(self, dt, ctx): self.wait(dt, 2.0, "PlayerGoTo")

    def s_PlayerGoTo(self, dt, ctx):
        self.first(2.0); self.timer -= dt
        self.chase(ctx, dt, 5.0)
        if ctx["dist"] < 1.5: self.enter("PlayerPickup")
        elif self.timer <= 0: self.enter("Leave")

    def s_PlayerPickup(self, dt, ctx):
        ctx["knock"](1.0); self.wait(dt, 1.0, "PlayerMove")

    def s_PlayerMove(self, dt, ctx):
        if self.first(10.0): self.goal = ctx["leave_goal"]()
        self.timer -= dt
        if self.goal is None or self.timer <= 0 or ctx["dist"] > 5.0 or ctx["dist_to"](self.goal) < 1.0:
            self.enter("PlayerRelease"); return
        ctx["move_to"](self.goal[0], self.goal[1], 5.0, dt)
        ctx["hold"](*ctx["here"]())

    def s_PlayerRelease(self, dt, ctx):
        ctx["knock"](1.0); self.wait(dt, 2.0, "PlayerReleaseWait")

    def s_PlayerReleaseWait(self, dt, ctx): self.wait(dt, 2.0, "Leave")

    def s_Leave(self, dt, ctx):
        self.leave(ctx, dt, 5.0)
        self.stay -= dt
        if self.stay <= 0: self.done = True


class GambitSM(_SM):
    """Sucks you in and spins a wheel. Share of each colour from the border angles in EnemySpinny."""
    NOTICE = "PlayerNotice"
    VISION = dict(dot_crouch=0.5, dot_crawl=0.7, triggers_crouch=5, triggers_crawl=8)
    SPEED = 1.3
    IDLE = (2.0, 4.0)
    WHEEL = (("red", 180), ("green", 90), ("yellow", 45), ("white", 23), ("black", 22))
    ALERT = ("PlayerNotice", "GoToPlayer", "WaitForRoulette", "Roulette", "RouletteEffect"); AIM = ALERT[2:]
    total = locked = 0.0

    def on_vision(self, ctx):
        if self.state == "GoToPlayer": self.timer = max(self.timer, 4.0)
        super().on_vision(ctx)

    def s_Investigate(self, dt, ctx): self.walk(ctx, dt, 2.5, 2.0)
    def s_PlayerNotice(self, dt, ctx): self.wait(dt, 1.0, "GoToPlayer")

    def s_GoToPlayer(self, dt, ctx):
        if self.first(4.0): self.total = 0.0
        self.timer -= dt; self.total += dt
        self.chase(ctx, dt, 4.0)
        if ctx["dist"] < 1.5 and ctx["player_visible"]: self.enter("WaitForRoulette")
        elif self.timer <= 0 or self.total > 7.0: self.enter("Leave")

    def grip(self, ctx, dt):
        ctx["knock"](0.5)
        if ctx["dist"] > 1.0: ctx["drag"](*self.pos, 2.0, dt)   # APPROX pull speed

    def s_WaitForRoulette(self, dt, ctx):
        if self.first(5.0): self.locked = 0.0
        self.timer -= dt; self.grip(ctx, dt)
        self.locked = self.locked + dt if ctx["player_visible"] else 0.0
        if self.locked >= 2.5: self.enter("Roulette")            # locked 2-3 s
        elif self.timer <= 0: self.enter("CloseMouth")

    def s_Roulette(self, dt, ctx):   # spin 3.8 s, pause 1.5 s, end 0.5 s
        self.grip(ctx, dt); self.wait(dt, 5.8, "RouletteEffect")

    def s_RouletteEffect(self, dt, ctx):
        dmg = 0.0; self.grip(ctx, dt)
        if self.impulse:
            colour = self.rng.choices([c for c, _ in self.WHEEL], [w for _, w in self.WHEEL])[0]
            # ponytail: yellow drops a $5000 money bag; the sim carries one item, so it is skipped
            dmg = {"red": 50.0, "green": -25.0, "white": -100.0, "black": ctx["hp"] - 1.0}.get(colour, 0.0)
        self.wait(dt, 1.0, "CloseMouth")
        return dmg

    def s_CloseMouth(self, dt, ctx): self.wait(dt, 1.5, "Leave")
    def s_Leave(self, dt, ctx): self.leave(ctx, dt, 6.0)


class HeadGrabberSM(_SM):
    """Runs in, two swipes and a dropkick in random order. Without dead teammates it
    has no heads to collect, so that half of the script is left out."""
    SPEED = 1.25
    IDLE = (2.0, 8.0)
    ALERT = ("Notice", "GotoPlayer", "Attack"); AIM = ("Attack",)
    kind = None; fast = False; rest = 0.0

    def on_vision(self, ctx):
        if self.state == "GotoPlayer": self.timer = max(self.timer, 2.0)
        super().on_vision(ctx)

    def hear_noise(self, x, z):
        self.fast = math.dist(self.pos, (x, z)) > 10.0
        super().hear_noise(x, z)

    def s_Roam(self, dt, ctx):
        if self.impulse: self.fast = self.rng.random() < 0.2     # RoamFast
        self.walk(ctx, dt, 6.0 if self.fast else self.SPEED, pick=lambda: ctx["goal"](10, 25))

    def s_Investigate(self, dt, ctx): self.walk(ctx, dt, 6.0 if self.fast else self.SPEED, 2.0)
    def s_Notice(self, dt, ctx): self.wait(dt, 2.0, "GotoPlayer")

    def s_GotoPlayer(self, dt, ctx):
        self.first(5.0); self.timer -= dt; self.rest -= dt
        self.chase(ctx, dt, 6.0, 0.8)
        if ctx["dist"] < 2.0 and self.rest <= 0: self.enter("Attack")
        elif self.timer <= 0: self.enter("Leave")

    def s_Attack(self, dt, ctx):
        dmg = 0.0
        if self.impulse:
            self.kind = self.rng.choice([k for k in range(3) if k != self.kind])   # 2 = dropkick
            self.rest = 2.0 if self.kind == 2 else 1.0
            self.first(2.0 if self.kind == 2 else 0.5); self.hit_cd = 0.0
        self.timer -= dt
        if self.timer <= (1.5 if self.kind == 2 else 0.3):       # APPROX: when the blow lands
            dmg = self.hit(ctx, 2.0, 5.0, 999.0, *((1.5, 10.0, 10.0) if self.kind == 2 else ()))
        if self.timer <= 0: self.enter("GotoPlayer")
        return dmg

    def s_Leave(self, dt, ctx): self.leave(ctx, dt, 6.0)


class TumblerSM(_SM):
    """Chef: hops along slowly, then hurls itself at you from up to 7 m."""
    SPEED = 0.8              # one 1 m hop per 1.25 s
    IDLE = (1.0, 1.0)
    HOP_CHASE = 1.6          # 2 m hops in MoveToPlayer
    # Impulse 40 along lerp(to player, up, 0.6) on a 3 kg body
    JUMP_H, JUMP_V, GRAVITY = 40 * 0.4 / 3, 40 * 0.6 / 3, 9.81
    ALERT = ("Notice", "MoveToPlayer", "Tell", "Tumble"); AIM = ("Tell", "Tumble")
    dir = (0.0, 0.0)

    def on_vision(self, ctx):
        if self.state == "MoveToPlayer": self.timer = 2.0
        super().on_vision(ctx)

    def s_Notice(self, dt, ctx): self.wait(dt, 1.0, "MoveToPlayer")

    def s_MoveToPlayer(self, dt, ctx):
        self.first(2.0); self.timer -= dt
        self.chase(ctx, dt, self.HOP_CHASE)
        if ctx["dist"] <= 7.0 and ctx["player_visible"]: self.enter("Tell")
        elif self.timer <= 0: self.enter("Idle")

    def s_Tell(self, dt, ctx): self.wait(dt, 2.0, "Tumble")

    def s_Tumble(self, dt, ctx):
        if self.first(0.0): self.dir = self.away(ctx, 1.0)
        self.timer += dt; t = self.timer
        air = 2 * self.JUMP_V / self.GRAVITY
        # after landing it rolls out over about a second (APPROX), then lies still for 1 s
        speed = self.JUMP_H * min(1.0, max(0.0, 1.0 - (t - air)))
        if speed > 0: ctx["glide"](self.dir[0] * speed, self.dir[1] * speed, dt)
        height = max(0.0, self.JUMP_V * t - self.GRAVITY * t * t / 2)
        if t > air + 2.0: self.enter("TumbleEnd")
        # It flies over a player it passes in mid-air (standing height 1.7 m).
        if speed > 1.0 and height < (0.6 if ctx["player_crouch"] else 1.7):
            return self.hit(ctx, 1.2, 10.0, 0.25, 1.0, 15.0)

    def s_TumbleEnd(self, dt, ctx): self.wait(dt, 1.0, "Idle")


class BowtieSM(_SM):
    """Plants itself and yells: a 2.7 x 8 m wind that keeps throwing you while it slowly turns."""
    NOTICE = "PlayerNotice"
    VISION = dict(distance=8.0, close=2.0, close_crouch=1.0, dot=0.2, dot_crouch=0.4)
    SPEED = 0.75
    IDLE = (2.0, 6.0)
    LENGTH, HALF_WIDTH = 8.0, 1.37
    ALERT = ("PlayerNotice", "Yell"); AIM = ("Yell",)
    turn = 0.0

    def on_hurt(self):
        if self.state == "Yell": self.enter("YellEnd")

    def s_PlayerNotice(self, dt, ctx): self.wait(dt, 1.0, "Yell")

    def s_Yell(self, dt, ctx):
        want = math.atan2(ctx["px"] - self.pos[0], ctx["pz"] - self.pos[1])
        if self.impulse: self.turn = want; self.attacks += 1
        self.turn = _wrap(self.turn + _wrap(want - self.turn) * min(1.0, dt))   # Slerp 1/s
        self.yaw = self.turn
        a = _wrap(want - self.turn); d = ctx["dist"]
        if ctx["player_visible"] and 0 <= d * math.cos(a) <= self.LENGTH and abs(d * math.sin(a)) <= self.HALF_WIDTH:
            ctx["knock"](3.0, math.sin(self.turn) * 10.0, math.cos(self.turn) * 10.0, 5.0)
        self.wait(dt, 5.0, "YellEnd")

    def s_YellEnd(self, dt, ctx):
        self.wait(dt, 1.0, "Leave" if self.attacks >= 3 or self.rng.random() <= 0.3 else "Idle")

    def s_Leave(self, dt, ctx):      # runs, bowling over whoever is in the way
        self.attacks = 0
        self.hit(ctx, 1.0, 0.0, 1.0, 3.0, 10.0, 5.0)
        self.leave(ctx, dt, 5.0)


class LoomSM(_SM):
    """No eyes or ears: it always knows where you are and walks after you."""
    VISION = None
    SPEED = 1.2
    REACH = 3.0
    ALERT = ("Follow", "Slap"); AIM = ("Slap",)
    post_stun = 0.0; reach = None; blow = (0.0, 0.0)

    def hear_noise(self, x, z): pass

    def after_stun(self):
        self.post_stun = 2.0; self.enter("ChooseTarget")

    def s_Spawn(self, dt, ctx): self.wait(dt, 2.0, "ChooseTarget")
    def s_ChooseTarget(self, dt, ctx): self.wait(dt, 1.0, "Follow")

    def s_Follow(self, dt, ctx):
        self.post_stun = max(0.0, self.post_stun - dt)
        if ctx["dist"] >= self.REACH or self.unseen >= 1.0 or self.post_stun > 0: self.reach = None
        elif self.reach is None: self.reach = max(0.36, ctx["dist"] / 3.5)   # the hands travel to you
        else:
            self.reach -= dt
            if self.reach <= 0:
                self.reach = None; self.blow = (ctx["px"], ctx["pz"]); self.enter("Slap"); return
        if ctx["dist"] >= 1.0: self.chase(ctx, dt, self.SPEED)
        elif self.reach is None: ctx["move_away"](self.SPEED, dt)

    def s_Slap(self, dt, ctx):
        dmg = 0.0
        self.first(0.3); before = self.timer; self.timer -= dt
        if before > 0.15 >= self.timer:   # APPROX: hands meet halfway through slapDuration
            miss = math.dist(self.blow, (ctx["px"], ctx["pz"]))
            if miss <= 0.7: dmg = 100.0   # 0.86 m box plus the body
            elif miss <= 2.0: ctx["knock"](2.0, *self.away(ctx, 10.0), 25.0)   # shock wave, APPROX reach
        if self.timer <= 0: self.enter("CoolDown")
        return dmg

    def s_CoolDown(self, dt, ctx): self.wait(dt, 2.0, "ChooseTarget")


class BirthdaySM(_SM):
    """Harmless until a balloon pops near you; then it hunts for half a minute."""
    NOTICE = "PlayerNotice"
    VISION = dict(dot=0.1, dot_crouch=0.1, dot_crawl=0.1, triggers=1, triggers_crouch=1, triggers_crawl=1)
    SPEED = 3.5
    IDLE = (4.0, 8.0)
    WANDER = "GoToBalloonPlacement"
    CALM = ("Idle", WANDER, "PlaceBalloon", "Investigate", "Leave")
    # popAggroRadius is 10 m. ponytail: only the player's own touch pops a balloon here,
    # so the player is always inside it; other enemies and thrown loot pop them in the game.
    BALLOON_TOUCH = 0.6      # APPROX balloon plus body
    ALERT = ("CreepyStare", "GoToPlayerAngry", "PlayerNotice", "Attack", "AttackUnder", "SeekPlayer", "LookAround")
    AIM = ("Attack", "AttackUnder")
    left = 0; stare_cd = watched = 0.0; seek = 20.0

    def __init__(self, rng=None):
        super().__init__(rng)
        self.balloons = []

    def on_vision(self, ctx):        # only when it is already angry
        if self.state in ("GoToPlayerAngry", "SeekPlayer", "LookAround"): self.enter("PlayerNotice")

    def hear_noise(self, x, z):
        if self.state == "SeekPlayer" or (self.state in self.CALM and math.dist(self.pos, (x, z)) > 15.0):
            self.goal = (x, z); self.enter("Investigate")

    def on_hurt(self): self.after_stun()

    def after_stun(self):
        self.seek = 20.0; self.enter("SeekPlayer")

    def update(self, dt, ctx):
        self.stare_cd = max(0.0, self.stare_cd - dt)
        self.watched = self.watched + dt if ctx["on_screen"] else 0.0
        if self.state in ("Idle", "GoToBalloonPlacement") and self.watched > 3.0 and ctx["dist"] <= 10.0 and self.stare_cd <= 0:
            self.stare_cd = 30.0; self.enter("CreepyStare")
        p = (ctx["px"], ctx["pz"])
        popped = [b for b in self.balloons if math.dist(b, p) < self.BALLOON_TOUCH]
        if popped:
            self.balloons = [b for b in self.balloons if b not in popped]
            if self.state not in self.AIM + ("PlayerNotice", "GoToPlayerAngry"): self.enter("GoToPlayerAngry")
        return super().update(dt, ctx)

    def s_CreepyStare(self, dt, ctx): self.wait(dt, 4.0, "Idle")

    def s_GoToBalloonPlacement(self, dt, ctx):
        if self.impulse: self.left = self.rng.randint(2, 5)
        self.walk(ctx, dt, self.SPEED, then="PlaceBalloon", pick=lambda: ctx["goal"](10, 25))

    def s_PlaceBalloon(self, dt, ctx):
        if self.first(3.0): self.goal = ctx["goal"](0, 4)
        self.timer -= dt
        if self.goal and self.timer <= 1.0 and all(math.dist(b, self.goal) >= 1.8 for b in self.balloons):
            self.balloons = (self.balloons + [self.goal])[-30:]
            self.goal = None
        if self.timer <= 0:
            self.left -= 1; self.enter("PlaceBalloon" if self.left > 0 else "Idle")

    def s_GoToPlayerAngry(self, dt, ctx):     # GoToPlayerAngry
        self.first(30.0); self.timer -= dt
        self.chase(ctx, dt, 4.0)
        if ctx["dist"] < 2.0: self.enter("Attack")
        elif self.timer <= 0: self.enter("Idle")

    def s_PlayerNotice(self, dt, ctx): self.wait(dt, 1.2, "Attack")

    def s_Attack(self, dt, ctx):
        self.first(20.0); self.timer -= dt
        if ctx["player_crawl"] and ctx["dist"] < 2.5: self.enter("AttackUnder"); return
        self.chase(ctx, dt, 4.0, 0.3)
        if self.unseen > 3.0: self.after_stun()
        elif self.timer <= 0: self.enter("Idle")
        return self.hit(ctx, 0.9, 10.0, 0.25)

    def s_AttackUnder(self, dt, ctx):    # crawls after you at half speed
        self.first(20.0); self.timer -= dt
        ctx["crawl_to"](ctx["px"], ctx["pz"], self.SPEED / 2, dt)
        if not ctx["player_crawl"] or self.timer <= 0: self.enter("Attack")
        return self.hit(ctx, 0.9, 10.0, 0.25)

    def s_SeekPlayer(self, dt, ctx):
        if self.first(0.0): self.goal = ctx["goal_near_player"](0, 10)
        self.seek -= dt
        if self.goal: ctx["move_to"](*self.goal, 3.0, dt)
        if self.seek <= 0: self.enter("Idle")
        elif not self.goal or ctx["dist_to"](self.goal) < 1.0: self.enter("LookAround")

    def s_LookAround(self, dt, ctx): self.wait(dt, 3.0, "SeekPlayer")


class HeartHuggerSM(_SM):
    """Never walks: sinks into the floor and grows elsewhere. Its gas pulls you into its mouth."""
    VISION = dict(distance=15.0, dot=0.15, dot_crouch=0.3, dot_crawl=0.4)
    IDLE = (5.0, 15.0)
    CALM = ("Idle", "Roam")
    GAS_SPEED = 6.25         # balls fly 2-8 m/s x 1-1.5 and live 1-2 s: middle values
    GAS_REACH = 9.4
    BITE = 30.0
    ALERT = ("AggroStart", "Aggro", "LureStart", "Lure", "LureStop", "ChompGasp", "Chomp")
    AIM = ("LureStart", "Lure", "ChompGasp", "Chomp")
    AFTER_STUN = "LureStop"
    caught = None; safe = pull_t = lured = 0.0; bites = 0; near = None

    def on_vision(self, ctx):
        if self.state in self.CALM: self.enter("AggroStart")

    def hear_noise(self, x, z):
        if self.state in self.CALM and math.dist(self.pos, (x, z)) > 10.0:
            self.near = (x, z); self.enter("Degrow")

    def s_Roam(self, dt, ctx): self.wait(dt, self.rng.uniform(5.0, 10.0), "Degrow")

    def regrow(self, dt, ctx, sec, pick, then):
        if self.wait(dt, sec, then):
            g = pick(); self.near = None
            if g: ctx["teleport"](*g)

    def s_Degrow(self, dt, ctx):
        self.regrow(dt, ctx, 3.0, lambda: self.near or ctx["goal"](10, 25), "Grow")

    def s_Grow(self, dt, ctx): self.wait(dt, 3.0, "Idle")

    def s_AggroDegrow(self, dt, ctx):    # comes up 1-10 m from the player, out of view (APPROX: any side)
        self.regrow(dt, ctx, 1.0, lambda: ctx["goal_near_player"](1.5, 10), "AggroGrow")

    def s_AggroGrow(self, dt, ctx): self.wait(dt, 1.0, "AggroStart")
    def s_AggroStart(self, dt, ctx): self.wait(dt, 1.0 + self.rng.uniform(0.2, 1.0), "LureStart")

    def s_LureStart(self, dt, ctx):
        self.caught = None; self.lured = 0.0
        self.wait(dt, 0.8, "Lure")

    def s_Lure(self, dt, ctx):
        self.first(5.0); self.timer -= dt; self.lured += dt; self.safe = max(0.0, self.safe - dt)
        d = ctx["dist"]
        if self.caught is None:
            # a ball must fly to you, and it must see you
            if ctx["player_visible"] and self.safe <= 0 and d <= self.GAS_REACH and self.lured >= d / self.GAS_SPEED:
                self.caught = max(0.0, d - 1.5); self.pull_t = 0.0
        else:
            # EnemyHeartHuggerGasGuider: whatever the distance, the pull takes 1 / 0.15 = 6.7 s
            ctx["knock"](2.0); self.pull_t += dt
            if d > 1.5: ctx["drag"](*self.pos, max(0.2, self.caught * 0.15), dt)
            if self.lured < 25.0: self.timer = max(self.timer, 0.5)
            if d <= 2.0: self.enter("Chomp"); return
            if self.pull_t > 8.0: self.caught = None; self.safe = 5.0   # stuck behind something
        if self.timer <= 0: self.enter("LureStop")

    def s_Chomp(self, dt, ctx):          # ChompGasp 1 s, then one bite each 0.5 s
        if self.first(1.0): self.bites = self.rng.randint(3, 5) + 1; self.attacks += 1
        self.timer -= dt
        if ctx["dist"] < 3.0: ctx["knock"](1.0)
        if self.timer <= 0:
            self.timer = 0.5; self.bites -= 1
            if self.bites <= 0: self.safe = 5.0; self.enter("LureStop")
            if ctx["dist"] < 3.0: return self.BITE

    def s_LureStop(self, dt, ctx):
        self.caught = None
        go = self.attacks > 3 or self.rng.random() < 0.5
        if self.wait(dt, 0.5, "Degrow" if go else "AggroDegrow") and go: self.attacks = 0


class BellaSM(_SM):
    """Rides toward you but only wants you out of the way: rings three times, then attacks."""
    VISION = None
    SPEED = 3.5
    IDLE = (4.0, 8.0)
    CALM = ("Idle", "Roam")
    CHARGE = 8.0             # APPROX: 300 N on a 2 kg body, no recorded attack to check against
    RAGE = ("AttackTell", "Attack", "AttackShort")
    ALERT = RAGE; AIM = ("BellRing", "BellRing2", "BellRing3") + RAGE
    way = (0.0, 1.0); bells = 0; bell_t = seen_t = cool = 0.0; again = False

    def update(self, dt, ctx):
        self.bell_t = max(0.0, self.bell_t - dt); self.cool = max(0.0, self.cool - dt); self.seen_t = max(0.0, self.seen_t - dt)
        if self.bell_t <= 0: self.bells = 0           # bellRingResetTimer
        dmg = super().update(dt, ctx)
        self.heavy = self.state in self.RAGE
        new = ctx["here"](); d = math.dist(self.pos, new)
        if d > 0.05: self.way = ((new[0] - self.pos[0]) / d, (new[1] - self.pos[1]) / d)
        return dmg

    def blocked(self, ctx):
        """Player inside a 0.5 m wide, 3 m long tube ahead (IsPlayerBlockingNavmeshPath)."""
        dx, dz = ctx["px"] - self.pos[0], ctx["pz"] - self.pos[1]
        f = dx * self.way[0] + dz * self.way[1]
        return ctx["player_visible"] and not ctx["player_crawl"] and 0 <= f <= 3.5 \
            and abs(dx * self.way[1] - dz * self.way[0]) <= 0.8   # tube plus body

    def ring(self):
        self.bells += 1; self.bell_t = 10.0
        self.enter(("BellRing", "BellRing2", "BellRing3")[min(3, self.bells) - 1])

    def on_hurt(self):                   # GotoBellState(_increaseFirst: true)
        if self.state not in self.AIM: self.bells = max(1, self.bells); self.ring()

    def after_stun(self): self.bells = max(1, self.bells); self.ring()

    def ride(self, ctx):
        if self.blocked(ctx) and self.cool <= 0: self.seen_t = 10.0; self.ring()

    def pick(self, ctx):
        if self.again and self.goal: return self.goal                    # shouldRetryDestination
        a, b = self.pos, (ctx["px"], ctx["pz"])
        for _ in range(8 if ctx["dist"] <= 25.0 else 0):                 # RoamAggro
            g = ctx["goal_near_player"](0, 15)
            if g and (g[0] - a[0]) * (b[0] - a[0]) + (g[1] - a[1]) * (b[1] - a[1]) \
                    > 0.3 * math.dist(g, a) * math.dist(a, b): return g
        return ctx["goal"](10, 25)

    def s_Roam(self, dt, ctx):
        self.walk(ctx, dt, self.SPEED, pick=lambda: self.pick(ctx)); self.again = False
        self.ride(ctx)

    def s_Investigate(self, dt, ctx):
        self.walk(ctx, dt, self.SPEED, 1.0, then="Roam"); self.ride(ctx)

    def bell(self, dt, ctx, sec):
        self.first(sec); self.timer -= dt
        if self.timer <= 0:
            if self.blocked(ctx): self.ring()
            else: self.again = True; self.enter("Roam")

    def s_BellRing(self, dt, ctx): self.bell(dt, ctx, 2.5)
    def s_BellRing2(self, dt, ctx): self.bell(dt, ctx, self.rng.uniform(0.8, 1.5) + 1.0)

    def s_BellRing3(self, dt, ctx):          # the third ring always ends in an attack
        self.wait(dt, self.rng.uniform(0.8, 1.5) + 1.6, "AttackTell")

    def s_AttackTell(self, dt, ctx):
        self.wait(dt, 0.5, "Attack" if ctx["player_visible"] or self.seen_t > 0 else "AttackShort")

    def rage(self, dt, ctx, sec):
        self.first(sec); self.timer -= dt
        self.chase(ctx, dt, self.CHARGE, 0.3)
        if self.timer <= 0: self.bells = 0; self.enter("AttackOutro")
        return self.hit(ctx, 1.1, 5.0, 0.25, 2.0, 25.0)

    def s_Attack(self, dt, ctx): return self.rage(dt, ctx, 5.0)
    def s_AttackShort(self, dt, ctx): return self.rage(dt, ctx, 3.0)

    def s_AttackOutro(self, dt, ctx):
        self.cool = 5.0; self.wait(dt, 1.0, "Idle")


class ElsaSM(_SM):
    """A small dog that follows you and does nothing. After 15 s of chasing it turns into a
    monster for 10 s. Petting would calm it, which needs hands (planned)."""
    VISION = dict(close=2.0, close_crouch=1.0, phys_object_radius=0.0, dot=0.15, dot_crouch=0.3, dot_crawl=0.3)
    ANGRY, CHASE, TARGET_MAX = 15.0, 10.0, 120.0
    BIG = ("TransformSmallToBig", "GoToPlayerBig", "LookUnderBig", "TransformBigToSmall")
    ALERT = ("Notice", "GoToPlayer") + BIG; AIM = BIG[:3]
    anger = target_t = chase_t = 0.0

    def on_vision(self, ctx):
        if self.state == "GoToPlayer": self.timer = max(self.timer, 2.0)
        super().on_vision(ctx)

    def update(self, dt, ctx):
        after = self.state == "GoToPlayer"
        self.anger = min(self.ANGRY, self.anger + dt) if after else max(0.0, self.anger - dt / 2)
        self.target_t = self.target_t + dt if after else max(0.0, self.target_t - 5 * dt)
        self.chase_t = self.chase_t + dt if self.state in ("GoToPlayerBig", "LookUnderBig") else 0.0
        self.heavy = self.state in self.BIG
        return super().update(dt, ctx)

    def after_stun(self):                # OnHurt: angryTimer = max
        self.anger = self.ANGRY + 5.0; self.enter("GoToPlayer")

    def s_Notice(self, dt, ctx): self.wait(dt, 1.0, "GoToPlayer")

    def s_GoToPlayer(self, dt, ctx):
        self.first(5.0); self.timer -= dt
        if ctx["player_crawl"] and ctx["dist"] < 2.0: ctx["crawl_to"](ctx["px"], ctx["pz"], 1.5, dt)
        else: self.chase(ctx, dt, 3.0, 1.0)
        if self.target_t >= self.TARGET_MAX: self.enter("Leave")
        # TryTransformSmall first looks for room to grow; APPROX: finds it at once
        elif self.anger >= self.ANGRY: self.enter("TransformSmallToBig")
        elif self.timer <= 0: self.enter("Idle")

    def s_TransformSmallToBig(self, dt, ctx): self.wait(dt, 4.1, "GoToPlayerBig")

    def s_GoToPlayerBig(self, dt, ctx):
        self.chase(ctx, dt, 4.0, 0.5)
        if self.chase_t >= self.CHASE: self.enter("TransformBigToSmall")
        elif ctx["player_crawl"] and ctx["dist"] < 3.0: self.enter("LookUnderBig")
        return self.hit(ctx, 1.4, 5.0, 0.5, 1.0, 30.0, 25.0)

    def s_LookUnderBig(self, dt, ctx):
        self.first(5.0); self.timer -= dt * (1.0 if self.unseen > 0 else 0.5)
        if not ctx["player_crawl"]: self.chase_t *= 0.5; self.enter("GoToPlayerBig")
        elif self.timer <= 0: self.enter("TransformBigToSmall")
        return self.hit(ctx, 1.8, 5.0, 0.5, 1.0, 15.0, 25.0)

    def s_TransformBigToSmall(self, dt, ctx):
        self.anger = 0.0; self.wait(dt, 0.3, "Leave")

    def s_Leave(self, dt, ctx): self.leave(ctx, dt, 3.0)


class OoglySM(_SM):
    """Glides under the ceiling with a spotlight, then dives and wrestles you."""
    VISION = dict(distance=19.0, close=2.0, close_crouch=2.0, dot=0.8, dot_crouch=0.8, dot_crawl=0.8,
                  triggers=2, triggers_crouch=2, triggers_crawl=2)
    HEAR_MULT = 0.5
    SPEED = 2.1              # logged median while roaming
    CALM = ("CeilingRoam",)
    # moveForce x 0.5 is an acceleration; about 40 m/s^2 follows from the logged roaming speed. APPROX
    DIVE_ACC, DIVE_MAX = 40.0, 20.0
    ALERT = ("PlayerSpotted", "Dive", "WrestlePlayer"); AIM = ALERT
    AFTER_STUN = "CeilingRoam"
    v = 0.0; left = 1; cool = 0.0; away_next = False; noise = None

    def decide(self): self.left = 3 if self.rng.randrange(5) == 0 else 1   # DecideAttackCount

    def hear_noise(self, x, z):
        if self.state == "CeilingRoam" and math.dist(self.pos, (x, z)) >= 20.0:
            self.noise = (x, z); self.enter("TeleportOut")

    def on_vision(self, ctx):
        if self.state in self.CALM and self.cool <= 0: self.enter("PlayerSpotted")

    def s_Spawn(self, dt, ctx): self.decide(); self.wait(dt, 2.0, "CeilingRoam")

    def s_TeleportOut(self, dt, ctx):
        if self.wait(dt, 1.0, "TeleportIn"):
            # FindCeiling: at a noise, far away after an attack, else by the player; never within 8 m
            g = self.noise or (ctx["leave_goal"]() if self.away_next else ctx["goal_near_player"](8, 16))
            self.noise = None; self.away_next = False
            if g: ctx["teleport"](*g)

    def s_TeleportIn(self, dt, ctx): self.wait(dt, 1.0, "CeilingRoam")

    def s_CeilingRoam(self, dt, ctx):
        if self.first(self.rng.uniform(60.0, 120.0)): self.goal = None
        self.cool = max(0.0, self.cool - dt)
        self.timer -= dt * (2.0 if ctx["dist"] > 20.0 else 1.0)
        if self.goal is None or ctx["dist_to"](self.goal) < 1.5: self.goal = ctx["goal"](2, 16)
        if self.goal: ctx["move_to"](*self.goal, self.SPEED, dt)
        if self.timer <= 0: self.enter("TeleportOut")

    def s_PlayerSpotted(self, dt, ctx): self.v = 0.0; self.wait(dt, 0.6, "Dive")

    def s_Dive(self, dt, ctx):
        self.first(5.0); self.timer -= dt
        self.v = min(self.DIVE_MAX, self.v + self.DIVE_ACC * dt)
        self.chase(ctx, dt, self.v, 0.5)
        if ctx["dist"] < 2.0: self.enter("WrestlePlayer")
        elif self.timer <= 0 or self.moving_timer > 2.0: self.enter("TeleportOut")

    def s_WrestlePlayer(self, dt, ctx):
        self.first(self.rng.uniform(4.0, 6.0)); self.timer -= dt
        ctx["knock"](1.5); self.chase(ctx, dt, 3.0, 0.5)
        if self.timer <= 0 or self.unseen > 1.5 or ctx["dist"] > 4.0:
            self.cool = self.rng.uniform(1.5, 4.0); self.left -= 1
            if self.left <= 0: self.away_next = True; self.blind = 5.0; self.decide()
            self.enter("TeleportOut")
        return self.hit(ctx, 2.0, 4.0, 0.5)


SMS = {"banger": BangerSM, "upscream": UpscreamSM, "virus": VirusSM, "mentalist": MentalistSM,
       "hidden": HiddenSM, "gambit": GambitSM, "headgrab": HeadGrabberSM, "tumbler": TumblerSM,
       "bowtie": BowtieSM, "loom": LoomSM, "birthday": BirthdaySM, "heart": HeartHuggerSM,
       "bella": BellaSM, "elsa": ElsaSM, "oogly": OoglySM}
