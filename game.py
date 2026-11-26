#!/usr/bin/env python3
"""
SHADOW STRIKE  -  2D top-down shooter, 3 levels, built with Pygame (2.x).

RUN
    pip install pygame
    python game.py

ADD YOUR OWN NPC PHOTOS
    Put as many pictures as you like in the  npcs  folder (it is created next to
    this file the first time you run the game).  png / jpg / jpeg / webp all work,
    any file name.  Each enemy picks one of them at random and keeps the photo's
    original shape and pose (no circle crop).  PNG photos with a transparent
    background (cut-out people) look best.
    A picture named  boss.png  inside  npcs  is used only for the boss.
    Optional: player.png  (next to this file) for your own character.

CUSTOM SOUNDS (optional)
    Make a folder called  sounds  next to this file and drop in files named
    shoot.wav, hit.wav, kill.wav, hurt.wav, clear.wav, over.wav, win.wav ...
    They replace the built-in generated sounds.

CONTROLS
    WASD / Arrows  move          Mouse  aim
    Left click / SPACE  shoot    P / ESC  pause
    M  mute                      F11  fullscreen
"""
import array
import json
import math
import os
import random
import sys
import shutil

import pygame

# --------------------------------------------------------------------------- #
#  Settings
# --------------------------------------------------------------------------- #
TITLE = "SHADOW STRIKE"
W, H = 1000, 640
FPS = 60
MAX_HP = 5
INTRO_TIME = 2.4
BASE = os.path.dirname(os.path.abspath(__file__))
SAVE_PATH = os.path.join(BASE, "savegame.json")
ARENA = pygame.Rect(14, 14, W - 28, H - 28)
NPC_DIR = os.path.join(BASE, "npcs")
IMG_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
# Longest side (in pixels) of each enemy picture. Change these to make NPCs bigger/smaller.
NPC_SIZE = {"normal": 110, "tough": 125, "boss": 260}

LEVELS = [
    dict(name="WARM UP", kills=15, spawn=1.15, speed=(75, 105), max_alive=6,
         tough=0.0, boss=False, bg=(204, 200, 190),
         brief="Eliminate 15 targets"),
    dict(name="HEATING UP", kills=30, spawn=0.80, speed=(95, 135), max_alive=9,
         tough=0.25, boss=False, bg=(186, 197, 208),
         brief="Eliminate 30 targets - orange rings take 3 hits"),
    dict(name="FINAL STAND", kills=40, spawn=0.60, speed=(105, 150), max_alive=11,
         tough=0.35, boss=True, bg=(210, 188, 186),
         brief="Eliminate 40 targets, then defeat the boss"),
]


# --------------------------------------------------------------------------- #
#  Small helpers
# --------------------------------------------------------------------------- #
def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def lerp(a, b, t):
    return a + (b - a) * t


def lerp_color(a, b, t):
    return tuple(int(lerp(a[i], b[i], t)) for i in range(3))


_font_cache = {}


def font(size, bold=True):
    key = (size, bold)
    if key not in _font_cache:
        _font_cache[key] = pygame.font.SysFont(
            "segoeui,arial,helvetica,dejavusans,liberationsans", size, bold=bold)
    return _font_cache[key]


def text(surf, s, size, color, pos, anchor="center", shadow=True, bold=True, alpha=255):
    f = font(size, bold)
    img = f.render(s, True, color)
    if alpha < 255:
        img.set_alpha(alpha)
    rect = img.get_rect(**{anchor: pos})
    if shadow:
        sh = f.render(s, True, (0, 0, 0))
        sh.set_alpha(min(alpha, 140))
        surf.blit(sh, rect.move(2, 3))
    surf.blit(img, rect)
    return rect


def draw_heart(surf, cx, cy, s, color):
    r = s * 0.28
    pygame.draw.circle(surf, color, (int(cx - r), int(cy - r * 0.4)), int(r) + 1)
    pygame.draw.circle(surf, color, (int(cx + r), int(cy - r * 0.4)), int(r) + 1)
    pygame.draw.polygon(surf, color, [(cx - 2 * r + 1, cy - r * 0.1),
                                      (cx + 2 * r - 1, cy - r * 0.1),
                                      (cx, cy + s * 0.55)])


def load_save():
    try:
        with open(SAVE_PATH, "r", encoding="utf-8") as f:
            d = json.load(f)
        return {"high": int(d.get("high", 0)), "sound": bool(d.get("sound", True)), "npc_size_scale": float(d.get("npc_size_scale", 1.0))}
    except Exception:
        return {"high": 0, "sound": True, "npc_size_scale": 1.0}


def write_save(data):
    try:
        with open(SAVE_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except OSError:
        pass


# --------------------------------------------------------------------------- #
#  Sound  (all effects are generated in code, no files needed)
# --------------------------------------------------------------------------- #
class Sfx:
    def __init__(self):
        self.enabled = True
        self.ok = False
        self.sounds = {}
        self.sr = 44100
        self.ch = 2
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(44100, -16, 2, 512)
            info = pygame.mixer.get_init()
            if info and info[1] == -16:
                self.sr, _, self.ch = info
                pygame.mixer.set_num_channels(24)
                self.ok = True
        except pygame.error:
            self.ok = False
        if self.ok:
            try:
                self._build()
                self._load_custom()
            except Exception:
                self.ok = False

    # --- synthesis --------------------------------------------------------- #
    def _tone(self, f0, f1, dur, wave="sine", vol=1.0, decay=2.0, attack=0.004):
        n = max(1, int(self.sr * dur))
        out = []
        phase = 0.0
        att = max(1, int(self.sr * attack))
        for i in range(n):
            p = i / n
            f = f0 + (f1 - f0) * p
            phase += 2 * math.pi * f / self.sr
            if wave == "sine":
                s = math.sin(phase)
            elif wave == "square":
                s = 1.0 if math.sin(phase) > 0 else -1.0
            elif wave == "saw":
                s = ((phase / (2 * math.pi)) % 1.0) * 2 - 1
            else:
                s = random.uniform(-1, 1)
            env = min(1.0, i / att) * (1 - p) ** decay
            out.append(s * env * vol)
        return out

    @staticmethod
    def _mix(*tracks):
        n = max(len(t) for t in tracks)
        out = [0.0] * n
        for t in tracks:
            for i, v in enumerate(t):
                out[i] += v
        return out

    def _mk(self, samples, vol=0.6):
        buf = array.array("h")
        for s in samples:
            v = int(clamp(s, -1, 1) * 32767 * vol)
            for _ in range(self.ch):
                buf.append(v)
        return pygame.mixer.Sound(buffer=buf.tobytes())

    def _melody(self, notes, dur, wave="square", vol=0.35, decay=1.2):
        out = []
        for f in notes:
            out += self._tone(f, f, dur, wave, vol, decay)
        return out

    def _build(self):
        T = self._tone
        mix = self._mix
        s = self.sounds
        s["shoot"] = self._mk(mix(T(1500, 180, 0.13, "square", 0.30, 2.0),
                                  T(0, 0, 0.09, "noise", 0.55, 3.0)), 0.55)
        s["hit"] = self._mk(mix(T(380, 160, 0.08, "square", 0.45, 1.5),
                                T(0, 0, 0.06, "noise", 0.4, 2.0)), 0.5)
        s["kill"] = self._mk(mix(T(520, 50, 0.30, "sine", 0.9, 1.5),
                                 T(0, 0, 0.18, "noise", 0.5, 2.5)), 0.65)
        s["hurt"] = self._mk(mix(T(230, 60, 0.35, "saw", 0.7, 1.2),
                                 T(0, 0, 0.2, "noise", 0.4, 2.0)), 0.65)
        s["boss_shot"] = self._mk(T(320, 90, 0.2, "saw", 0.5, 1.5), 0.5)
        s["boss_alert"] = self._mk(mix(T(120, 70, 0.7, "saw", 0.7, 0.8),
                                       T(240, 140, 0.7, "square", 0.25, 0.8)), 0.6)
        s["click"] = self._mk(T(900, 900, 0.04, "sine", 0.6, 1.0), 0.5)
        s["move"] = self._mk(T(620, 620, 0.03, "sine", 0.4, 1.0), 0.4)
        s["start"] = self._mk(self._melody([392, 523, 659, 784], 0.07, "square", 0.35), 0.5)
        s["clear"] = self._mk(self._melody([523, 659, 784, 1047], 0.11), 0.55)
        s["over"] = self._mk(self._melody([392, 330, 262, 196], 0.22, "saw", 0.4, 0.8), 0.55)
        s["win"] = self._mk(self._melody([523, 659, 784, 1047, 784, 1047, 1319], 0.13)
                            + T(1319, 1319, 0.5, "square", 0.35, 1.0), 0.55)

    def _load_custom(self):
        for name in list(self.sounds):
            for ext in (".wav", ".ogg", ".mp3"):
                p = os.path.join(BASE, "sounds", name + ext)
                if os.path.isfile(p):
                    try:
                        self.sounds[name] = pygame.mixer.Sound(p)
                    except pygame.error:
                        pass
                    break

    def play(self, name):
        if self.ok and self.enabled and name in self.sounds:
            self.sounds[name].play()


# --------------------------------------------------------------------------- #
#  Sprites / photo loading
# --------------------------------------------------------------------------- #
def circle_crop(img, d):
    """Scale an image to cover a d x d square and cut it into a circle with a ring."""
    w, h = img.get_size()
    s = max(d / w, d / h)
    scaled = pygame.transform.smoothscale(img, (max(1, int(w * s)), max(1, int(h * s))))
    out = pygame.Surface((d, d), pygame.SRCALPHA)
    out.blit(scaled, scaled.get_rect(center=(d // 2, d // 2)))
    mask = pygame.Surface((d, d), pygame.SRCALPHA)
    pygame.draw.circle(mask, (255, 255, 255, 255), (d // 2, d // 2), d // 2)
    out.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    pygame.draw.circle(out, (20, 20, 24), (d // 2, d // 2), d // 2, 3)
    return out


PLACEHOLDER_COLORS = [(205, 80, 80), (80, 150, 205), (120, 180, 90)]


def placeholder_figure(maxdim, body):
    """A simple cartoon person, shown until you add your own NPC photos."""
    h = maxdim
    w = int(maxdim * 0.58)
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    cx = w // 2
    dark = (40, 40, 60)
    pygame.draw.rect(s, dark, (int(w * 0.24), int(h * 0.62), int(w * 0.22), int(h * 0.36)), border_radius=5)
    pygame.draw.rect(s, dark, (int(w * 0.54), int(h * 0.62), int(w * 0.22), int(h * 0.36)), border_radius=5)
    pygame.draw.rect(s, body, (int(w * 0.10), int(h * 0.32), int(w * 0.80), int(h * 0.38)), border_radius=12)
    pygame.draw.rect(s, body, (0, int(h * 0.34), int(w * 0.14), int(h * 0.30)), border_radius=6)
    pygame.draw.rect(s, body, (int(w * 0.86), int(h * 0.34), int(w * 0.14), int(h * 0.30)), border_radius=6)
    head = int(w * 0.27)
    hy = int(h * 0.19)
    pygame.draw.circle(s, (235, 200, 170), (cx, hy), head)
    pygame.draw.circle(s, (30, 20, 20), (cx, hy), head, 3)
    for sx in (-1, 1):
        ex = int(cx + sx * head * 0.4)
        pygame.draw.circle(s, (255, 255, 255), (ex, hy - 2), max(3, head // 4))
        pygame.draw.circle(s, (20, 20, 20), (ex, hy - 1), max(2, head // 8))
        pygame.draw.line(s, (30, 10, 10), (ex - sx * (head // 3), hy - head // 2),
                         (ex + sx * (head // 6), hy - head // 3), 3)
    pygame.draw.arc(s, (30, 10, 10), pygame.Rect(cx - head // 2, hy + head // 5, head, head // 2),
                    0.3, 2.84, 3)
    return s


def fit_image(img, maxdim):
    """Scale a photo so its longest side is maxdim, keeping its original shape."""
    w, h = img.get_size()
    k = maxdim / float(max(w, h))
    size = (max(2, int(w * k)), max(2, int(h * k)))
    out = pygame.transform.smoothscale(img, size)
    mask = pygame.mask.from_surface(out, 20)
    cutout = mask.count() < 0.94 * size[0] * size[1]
    if not cutout:  # normal rectangular photo -> add a dark frame
        pygame.draw.rect(out, (20, 20, 24), out.get_rect(), 3, border_radius=6)
    return out


def load_image(path):
    try:
        return pygame.image.load(path).convert_alpha()
    except (pygame.error, FileNotFoundError, OSError):
        return None


def load_raw(names):
    for n in names:
        p = os.path.join(BASE, n)
        if os.path.isfile(p):
            img = load_image(p)
            if img is not None:
                return img
    return None


class Assets:
    def __init__(self):
        self.npc_imgs = []
        self.boss_img = None
        try:
            os.makedirs(NPC_DIR, exist_ok=True)
        except OSError:
            pass
        files = []
        if os.path.isdir(NPC_DIR):
            for fn in sorted(os.listdir(NPC_DIR)):
                if fn.lower().endswith(IMG_EXTS):
                    files.append(os.path.join(NPC_DIR, fn))
        for e in IMG_EXTS:  # old style: npc.png next to game.py still works
            p = os.path.join(BASE, "npc" + e)
            if os.path.isfile(p):
                files.append(p)
        for p in files:
            img = load_image(p)
            if img is None:
                continue
            if os.path.splitext(os.path.basename(p))[0].lower() == "boss":
                self.boss_img = img
            else:
                self.npc_imgs.append(img)
        self.raw_player = load_raw(["player" + e for e in IMG_EXTS])
        self.cache = {}

    @property
    def count(self):
        return len(self.npc_imgs)

    @property
    def has_npc(self):
        return bool(self.npc_imgs)

    def choose(self, kind="normal"):
        """Pick which picture an enemy uses (-1 means the special boss picture)."""
        if kind == "boss" and self.boss_img is not None:
            return -1
        if self.npc_imgs:
            return random.randrange(len(self.npc_imgs))
        return random.randrange(len(PLACEHOLDER_COLORS))

    def npc(self, idx, maxdim):
        key = ("npc", idx, maxdim)
        if key not in self.cache:
            if idx == -1 and self.boss_img is not None:
                self.cache[key] = fit_image(self.boss_img, maxdim)
            elif self.npc_imgs:
                self.cache[key] = fit_image(self.npc_imgs[idx % len(self.npc_imgs)], maxdim)
            else:
                self.cache[key] = placeholder_figure(
                    maxdim, PLACEHOLDER_COLORS[idx % len(PLACEHOLDER_COLORS)])
        return self.cache[key]

    def npc_flash(self, idx, maxdim):
        key = ("npcf", idx, maxdim)
        if key not in self.cache:
            f = self.npc(idx, maxdim).copy()
            f.fill((150, 150, 150, 0), special_flags=pygame.BLEND_RGB_ADD)
            self.cache[key] = f
        return self.cache[key]

    def player(self, d):
        key = ("pl", d)
        if key not in self.cache:
            self.cache[key] = circle_crop(self.raw_player, d) if self.raw_player else None
        return self.cache[key]

    def shadow(self, r):
        key = ("sh", r)
        if key not in self.cache:
            s = pygame.Surface((int(r * 2.4), int(r * 1.2)), pygame.SRCALPHA)
            pygame.draw.ellipse(s, (0, 0, 0, 70), s.get_rect())
            self.cache[key] = s
        return self.cache[key]


# --------------------------------------------------------------------------- #
#  Backgrounds
# --------------------------------------------------------------------------- #
def make_vignette():
    small = pygame.Surface((50, 32))
    for y in range(32):
        for x in range(50):
            d = math.hypot((x - 24.5) / 25.0, (y - 15.5) / 16.0)
            v = int(255 * (1 - clamp(d - 0.5, 0, 1) * 0.5))
            small.set_at((x, y), (v, v, v))
    return pygame.transform.smoothscale(small, (W, H))


def make_arena_bg(color, seed, vignette):
    rnd = random.Random(seed)
    bg = pygame.Surface((W, H))
    bg.fill(color)
    for _ in range(900):
        x, y = rnd.randrange(W), rnd.randrange(H)
        k = rnd.randint(-10, 10)
        c = tuple(clamp(v + k, 0, 255) for v in color)
        bg.fill(c, (x, y, rnd.randint(2, 6), rnd.randint(2, 6)))
    line = tuple(clamp(v - 22, 0, 255) for v in color)
    for x in range(ARENA.left, ARENA.right, 80):
        pygame.draw.line(bg, line, (x, ARENA.top), (x, ARENA.bottom), 1)
    for y in range(ARENA.top, ARENA.bottom, 80):
        pygame.draw.line(bg, line, (ARENA.left, y), (ARENA.right, y), 1)
    bg.blit(vignette, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    pygame.draw.rect(bg, (38, 40, 50), pygame.Rect(0, 0, W, H), 14)
    pygame.draw.rect(bg, (95, 98, 112), ARENA, 2)
    return bg


def make_menu_bg():
    bg = pygame.Surface((W, H))
    top, bot = (12, 14, 30), (34, 12, 36)
    for y in range(H):
        pygame.draw.line(bg, lerp_color(top, bot, y / H), (0, y), (W, y))
    return bg


def make_grid():
    g = pygame.Surface((W + 60, H + 60), pygame.SRCALPHA)
    for x in range(0, W + 61, 60):
        pygame.draw.line(g, (255, 255, 255, 14), (x, 0), (x, H + 60))
    for y in range(0, H + 61, 60):
        pygame.draw.line(g, (255, 255, 255, 14), (0, y), (W + 60, y))
    return g


# --------------------------------------------------------------------------- #
#  Game objects
# --------------------------------------------------------------------------- #
class Player:
    r = 20
    speed = 285

    def __init__(self, hp):
        self.x, self.y = W / 2, H / 2
        self.hp = hp
        self.angle = 0.0
        self.cool = 0.0
        self.inv = 0.0
        self.muzzle = 0.0
        self.alive = True


class Enemy:
    def __init__(self, x, y, kind, cfg):
        self.x, self.y = x, y
        self.kind = kind
        sp = random.uniform(*cfg["speed"])
        if kind == "boss":
            self.r, self.hp, self.speed, self.value = 70, 45, 62, 500
        elif kind == "tough":
            self.r, self.hp, self.speed, self.value = 30, 3, sp * 0.85, 25
        else:
            self.r, self.hp, self.speed, self.value = 26, 1, sp, 10
        self.max_hp = self.hp
        self.idx = 0
        self.w = self.h = self.r * 2
        self.hw = self.hh = self.r
        self.t = random.uniform(0, 10)
        self.phase = random.uniform(0, 6.28)
        self.flash = 0.0
        self.shoot_t = 2.0
        self.orbit = random.choice((-1, 1))
        self.entered = False

    def set_sprite(self, idx, spr):
        """Size the enemy (and its hitbox) from its picture."""
        self.idx = idx
        self.w, self.h = spr.get_size()
        self.hw = max(10.0, self.w * 0.40)
        self.hh = max(10.0, self.h * 0.46)
        self.r = (self.hw + self.hh) / 2 * 0.9

    def update(self, dt, px, py):
        self.t += dt
        self.flash = max(0.0, self.flash - dt)
        dx, dy = px - self.x, py - self.y
        d = math.hypot(dx, dy) or 1.0
        nx, ny = dx / d, dy / d
        s = self.speed
        if self.kind == "boss":
            if d > 260:
                vx, vy = nx * s, ny * s
            else:
                vx, vy = -ny * s * self.orbit * 1.2, nx * s * self.orbit * 1.2
        else:
            wob = math.sin(self.t * 3 + self.phase) * 0.35
            vx = (nx - ny * wob) * s
            vy = (ny + nx * wob) * s
        self.x += vx * dt
        self.y += vy * dt
        if self.kind == "boss":
            inner = ARENA.inflate(-2 * self.r, -2 * self.r)
            if inner.collidepoint(self.x, self.y):
                self.entered = True
            if self.entered:
                self.x = clamp(self.x, inner.left, inner.right)
                self.y = clamp(self.y, inner.top, inner.bottom)


class Bullet:
    def __init__(self, x, y, vx, vy, friendly=True):
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.friendly = friendly
        self.r = 5 if friendly else 7
        self.dead = False

    def update(self, dt):
        """Returns True if it hit a wall this frame."""
        self.x += self.vx * dt
        self.y += self.vy * dt
        if not ARENA.inflate(self.r * 2, self.r * 2).collidepoint(self.x, self.y):
            self.dead = True
            return True
        return False


class Particle:
    def __init__(self, x, y, vx, vy, life, color, size):
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.life = self.max = life
        self.color, self.size = color, size

    def update(self, dt):
        self.life -= dt
        drag = 0.9 ** (dt * 60)
        self.vx *= drag
        self.vy *= drag
        self.x += self.vx * dt
        self.y += self.vy * dt


# --------------------------------------------------------------------------- #
#  The game
# --------------------------------------------------------------------------- #
class Game:
    def __init__(self, screen):
        self.screen = screen
        self.world = pygame.Surface((W, H))
        self.clock = pygame.time.Clock()
        self.save = load_save()
        self.sfx = Sfx()
        self.sfx.enabled = self.save["sound"]
        self.assets = Assets()
        self.vignette = make_vignette()
        self.bg_cache = {}
        self.menu_bg = make_menu_bg()
        self.grid = make_grid()
        self.t = 0.0
        self.running = True
        self.menu_sel = 0
        self.btn_anim = [0.0] * 5
        self.touch_points = {}
        self.touch_move = (0.0, 0.0)
        self.touch_fire = False
        self.npc_size_scale = clamp(float(self.save.get("npc_size_scale", 1.0)), 0.65, 1.6)
        self.state = "menu"
        self.score = 0
        self.score_start = 0
        self.hp_carry = MAX_HP
        self.level = 0
        self.last_bonus = 0
        self.floating_menu = []
        for i in range(7):
            size = random.choice((80, 95, 110))
            spr = self.assets.npc(self.assets.choose("normal"), size).copy()
            spr.set_alpha(105)
            self.floating_menu.append(dict(
                x=random.uniform(110, W - 110), y=random.uniform(110, H - 110),
                vx=random.uniform(-45, 45), vy=random.uniform(-35, 35), d=max(spr.get_size()),
                spr=spr, ph=random.uniform(0, 6)))
        self.reset_level_vars()
        self.set_state("menu")

    # ---- state ---------------------------------------------------------- #
    def set_state(self, s):
        self.state = s
        pygame.mouse.set_visible(s != "play")

    def reset_level_vars(self):
        self.player = Player(MAX_HP)
        self.enemies, self.bullets, self.particles = [], [], []
        self.rings, self.floaters = [], []
        self.kills = self.spawned = 0
        self.spawn_t = 0.4
        self.boss = None
        self.boss_spawned = False
        self.alert_t = 0.0
        self.intro_t = 0.0
        self.end_kind = None
        self.end_timer = 0.0
        self.combo = 0
        self.combo_t = 0.0
        self.shake = 0.0

    def new_run(self):
        self.score = 0
        self.hp_carry = MAX_HP
        self.start_level(0)

    def start_level(self, idx):
        self.level = idx
        self.score_start = self.score
        self.reset_level_vars()
        self.player = Player(self.hp_carry)
        self.intro_t = INTRO_TIME
        self.sfx.play("start")
        self.set_state("play")

    def check_high(self):
        if self.score > self.save["high"]:
            self.save["high"] = self.score
            write_save(self.save)

    def toggle_sound(self):
        self.sfx.enabled = not self.sfx.enabled
        self.save["sound"] = self.sfx.enabled
        write_save(self.save)
        self.sfx.play("click")

    # ---- effects --------------------------------------------------------- #
    def burst(self, x, y, n, colors, speed=(80, 360), size=(2, 6), life=(0.3, 0.8)):
        for _ in range(n):
            a = random.uniform(0, math.tau)
            sp = random.uniform(*speed)
            self.particles.append(Particle(x, y, math.cos(a) * sp, math.sin(a) * sp,
                                           random.uniform(*life), random.choice(colors),
                                           random.uniform(*size)))

    def get_bg(self, level):
        if level not in self.bg_cache:
            self.bg_cache[level] = make_arena_bg(LEVELS[level]["bg"], level + 7, self.vignette)
        return self.bg_cache[level]

    # ---- gameplay actions ------------------------------------------------ #
    def spawn_enemy(self, kind=None):
        cfg = LEVELS[self.level]
        if kind is None:
            kind = "tough" if random.random() < cfg["tough"] else "normal"
        e = Enemy(0, 0, kind, cfg)
        idx = self.assets.choose(kind)
        size = int(NPC_SIZE[kind] * (self.npc_size_scale if kind != "boss" else 1.0))
        e.set_sprite(idx, self.assets.npc(idx, size))
        m = max(e.w, e.h) / 2 + 20
        side = random.randint(0, 3)
        if side == 0:
            x, y = random.uniform(0, W), -m
        elif side == 1:
            x, y = W + m, random.uniform(0, H)
        elif side == 2:
            x, y = random.uniform(0, W), H + m
        else:
            x, y = -m, random.uniform(0, H)
        if kind == "boss":
            x, y = W / 2, -e.h
        e.x, e.y = x, y
        self.enemies.append(e)
        return e

    def fire(self):
        p = self.player
        a = p.angle + random.uniform(-0.015, 0.015)
        ca, sa = math.cos(a), math.sin(a)
        self.bullets.append(Bullet(p.x + ca * 34, p.y + sa * 34, ca * 950, sa * 950, True))
        p.cool = 0.15
        p.muzzle = 0.05
        self.sfx.play("shoot")

    def hurt_player(self):
        p = self.player
        if p.inv > 0 or not p.alive:
            return
        p.hp -= 1
        p.inv = 1.2
        self.shake = max(self.shake, 12)
        self.sfx.play("hurt")
        self.burst(p.x, p.y, 14, [(255, 255, 255), (90, 160, 255)])
        if p.hp <= 0:
            p.alive = False
            self.burst(p.x, p.y, 60, [(255, 255, 255), (90, 160, 255), (255, 200, 80)],
                       speed=(100, 450), size=(3, 8), life=(0.4, 1.0))
            self.shake = 22
            self.end_kind = "over"
            self.end_timer = 1.2

    def kill_enemy(self, e, award=True):
        e.hp = 0
        big = e.kind == "boss"
        cols = [(255, 255, 255), (255, 210, 80), (255, 90, 60), (40, 40, 44)]
        self.burst(e.x, e.y, 130 if big else 26, cols,
                   speed=(80, 520 if big else 360), size=(2, 8 if big else 6),
                   life=(0.3, 1.1 if big else 0.8))
        self.rings.append(dict(x=e.x, y=e.y, r=e.r, maxr=e.r * (3.2 if big else 2.2), life=0.35))
        self.shake = max(self.shake, 26 if big else 6)
        self.sfx.play("kill")
        if not award:
            return
        self.combo += 1
        self.combo_t = 2.0
        mult = min(1 + self.combo // 4, 5)
        pts = e.value * mult
        self.score += pts
        self.floaters.append(dict(x=e.x, y=e.y - e.h / 2, txt="+%d" % pts, life=0.9,
                                  color=(255, 240, 120) if mult > 1 else (255, 255, 255)))
        if e.kind != "boss":
            self.kills += 1

    def boss_logic(self, e, dt):
        p = self.player
        e.shoot_t -= dt
        if e.shoot_t > 0 or not ARENA.collidepoint(e.x, e.y):
            return
        enraged = e.hp <= e.max_hp * 0.5
        e.shoot_t = 1.1 if enraged else 1.7
        n = 14 if enraged else 10
        base = random.uniform(0, math.tau)
        for i in range(n):
            a = base + i * math.tau / n
            self.bullets.append(Bullet(e.x, e.y, math.cos(a) * 210, math.sin(a) * 210, False))
        aim = math.atan2(p.y - e.y, p.x - e.x)
        for off in ((-0.16, 0, 0.16) if enraged else (0,)):
            self.bullets.append(Bullet(e.x, e.y, math.cos(aim + off) * 320,
                                       math.sin(aim + off) * 320, False))
        self.sfx.play("boss_shot")

    # ---- update ---------------------------------------------------------- #
    def update_play(self, dt):
        cfg = LEVELS[self.level]
        p = self.player
        keys = pygame.key.get_pressed()

        # timers
        self.shake = max(0.0, self.shake - 60 * dt)
        self.alert_t = max(0.0, self.alert_t - dt)
        if self.combo_t > 0:
            self.combo_t -= dt
            if self.combo_t <= 0:
                self.combo = 0
        p.cool = max(0.0, p.cool - dt)
        p.inv = max(0.0, p.inv - dt)
        p.muzzle = max(0.0, p.muzzle - dt)

        # player input
        if p.alive:
            ax = int(keys[pygame.K_d] or keys[pygame.K_RIGHT]) - int(keys[pygame.K_a] or keys[pygame.K_LEFT])
            ay = int(keys[pygame.K_s] or keys[pygame.K_DOWN]) - int(keys[pygame.K_w] or keys[pygame.K_UP])
            if ax or ay:
                n = math.hypot(ax, ay)
                p.x += ax / n * p.speed * dt
                p.y += ay / n * p.speed * dt
            p.x = clamp(p.x, ARENA.left + p.r, ARENA.right - p.r)
            p.y = clamp(p.y, ARENA.top + p.r, ARENA.bottom - p.r)
            mx, my = pygame.mouse.get_pos()
            p.angle = math.atan2(my - p.y, mx - p.x)
            if (pygame.mouse.get_pressed()[0] or keys[pygame.K_SPACE]) and p.cool <= 0:
                self.fire()

        # spawning
        if self.intro_t > 0:
            self.intro_t -= dt
        elif self.end_kind is None:
            normals = [e for e in self.enemies if e.kind != "boss"]
            if cfg["boss"] and self.kills >= cfg["kills"] and not self.boss_spawned:
                self.boss = self.spawn_enemy("boss")
                self.boss_spawned = True
                self.alert_t = 2.4
                self.sfx.play("boss_alert")
            self.spawn_t -= dt
            if self.spawn_t <= 0:
                if self.spawned < cfg["kills"] and len(normals) < cfg["max_alive"]:
                    self.spawn_enemy()
                    self.spawned += 1
                    self.spawn_t = cfg["spawn"] * random.uniform(0.8, 1.2)
                elif self.boss_spawned and self.boss and self.boss.hp > 0 and len(normals) < 4:
                    self.spawn_enemy("normal")
                    self.spawn_t = 2.5
                else:
                    self.spawn_t = 0.2

        # enemies
        for e in self.enemies:
            if e.hp <= 0:
                continue
            e.update(dt, p.x, p.y)
            if e.kind == "boss":
                self.boss_logic(e, dt)
        live = [e for e in self.enemies if e.hp > 0]
        for i in range(len(live)):
            a = live[i]
            for j in range(i + 1, len(live)):
                b = live[j]
                dx, dy = b.x - a.x, b.y - a.y
                d = math.hypot(dx, dy) or 0.01
                over = a.r + b.r - d
                if over > 0:
                    push = over / 2
                    a.x -= dx / d * push
                    a.y -= dy / d * push
                    b.x += dx / d * push
                    b.y += dy / d * push

        # bullets
        for b in self.bullets:
            if b.update(dt):
                wx = clamp(b.x, ARENA.left, ARENA.right)
                wy = clamp(b.y, ARENA.top, ARENA.bottom)
                self.burst(wx, wy, 3, [(70, 70, 76), (140, 140, 150)],
                           speed=(30, 120), size=(1.5, 3), life=(0.15, 0.3))
        for b in self.bullets:
            if b.dead:
                continue
            if b.friendly:
                for e in self.enemies:
                    if e.hp <= 0:
                        continue
                    if ((b.x - e.x) / (e.hw + b.r)) ** 2 + ((b.y - e.y) / (e.hh + b.r)) ** 2 < 1:
                        e.hp -= 1
                        e.flash = 0.09
                        b.dead = True
                        self.burst(b.x, b.y, 4, [(255, 255, 255), (255, 200, 80)],
                                   speed=(60, 200), size=(1.5, 3.5), life=(0.15, 0.3))
                        if e.hp <= 0:
                            self.kill_enemy(e)
                        else:
                            self.sfx.play("hit")
                        break
            elif p.alive and math.hypot(b.x - p.x, b.y - p.y) < b.r + p.r * 0.8:
                b.dead = True
                self.hurt_player()
        self.bullets = [b for b in self.bullets if not b.dead]

        # enemy touches player
        if p.alive:
            for e in self.enemies:
                if e.hp <= 0:
                    continue
                dx, dy = p.x - e.x, p.y - e.y
                d = math.hypot(dx, dy) or 1.0
                if d < e.r + p.r - 6 and p.inv <= 0:
                    self.hurt_player()
                    if e.kind != "boss":
                        e.x -= dx / d * 45
                        e.y -= dy / d * 45
        self.enemies = [e for e in self.enemies if e.hp > 0]

        # level end conditions
        if self.end_kind is None and p.alive:
            if cfg["boss"]:
                if self.boss_spawned and self.boss and self.boss.hp <= 0:
                    for e in self.enemies:
                        self.kill_enemy(e, award=False)
                    self.enemies = []
                    self.finish_level()
            elif self.kills >= cfg["kills"]:
                self.finish_level()
        if self.end_kind:
            self.end_timer -= dt
            if self.end_timer <= 0:
                self.score = max(self.score, 0)
                self.check_high()
                self.sfx.play({"over": "over", "clear": "clear", "win": "win"}[self.end_kind])
                self.set_state(self.end_kind)

        # cosmetic updates
        for q in self.particles:
            q.update(dt)
        self.particles = [q for q in self.particles if q.life > 0]
        for r in self.rings:
            r["life"] -= dt
        self.rings = [r for r in self.rings if r["life"] > 0]
        for f in self.floaters:
            f["life"] -= dt
            f["y"] -= 45 * dt
        self.floaters = [f for f in self.floaters if f["life"] > 0]

    def finish_level(self):
        p = self.player
        self.last_bonus = p.hp * 100
        self.score += self.last_bonus
        self.hp_carry = min(MAX_HP, p.hp + 2)
        self.end_kind = "win" if self.level == len(LEVELS) - 1 else "clear"
        self.end_timer = 1.2

    # ---- drawing: gameplay ------------------------------------------------ #
    def draw_player(self, w):
        p = self.player
        if not p.alive:
            return
        sh = self.assets.shadow(p.r)
        w.blit(sh, sh.get_rect(center=(p.x, p.y + p.r * 0.6)))
        ca, sa = math.cos(p.angle), math.sin(p.angle)
        start = (p.x + ca * 8, p.y + sa * 8)
        end = (p.x + ca * 34, p.y + sa * 34)
        pygame.draw.line(w, (22, 22, 28), start, end, 10)
        pygame.draw.line(w, (74, 76, 88), start, end, 6)
        if p.muzzle > 0:
            mx, my = p.x + ca * 42, p.y + sa * 42
            pygame.draw.circle(w, (255, 215, 90), (int(mx), int(my)), 10)
            pygame.draw.circle(w, (255, 255, 255), (int(mx), int(my)), 5)
        if p.inv > 0 and int(p.inv * 20) % 2 == 0:
            return
        spr = self.assets.player(p.r * 2 + 4)
        if spr:
            w.blit(spr, spr.get_rect(center=(p.x, p.y)))
        else:
            c = (int(p.x), int(p.y))
            pygame.draw.circle(w, (14, 28, 66), c, p.r + 2)
            pygame.draw.circle(w, (50, 120, 230), c, p.r)
            pygame.draw.circle(w, (90, 160, 255), c, p.r - 6)
            pygame.draw.circle(w, (235, 215, 190), (int(p.x + ca * 4), int(p.y + sa * 4)), 8)

    def draw_enemy(self, w, e):
        size = NPC_SIZE[e.kind]
        sh = self.assets.shadow(max(10, int(e.w * 0.45)))
        w.blit(sh, sh.get_rect(center=(e.x, e.y + e.h * 0.46)))
        bob = math.sin(e.t * 6 + e.phase) * 2
        spr = self.assets.npc_flash(e.idx, size) if e.flash > 0 else self.assets.npc(e.idx, size)
        rect = spr.get_rect(center=(e.x, e.y + bob))
        w.blit(spr, rect)
        if e.kind == "tough":
            pygame.draw.rect(w, (255, 160, 30), rect.inflate(8, 8), 3, border_radius=8)
        elif e.kind == "boss":
            pygame.draw.rect(w, (230, 40, 50), rect.inflate(10, 10), 5, border_radius=10)
        if e.kind == "tough" and e.hp < e.max_hp:
            bw = 40
            x0, y0 = e.x - bw / 2, rect.top - 14
            pygame.draw.rect(w, (30, 30, 34), (x0 - 1, y0 - 1, bw + 2, 7))
            pygame.draw.rect(w, (255, 160, 30), (x0, y0, bw * e.hp / e.max_hp, 5))

    def draw_bullet(self, w, b):
        sp = math.hypot(b.vx, b.vy) or 1
        ux, uy = b.vx / sp, b.vy / sp
        if b.friendly:
            for k in range(1, 4):
                c = 70 + k * 35
                pygame.draw.circle(w, (c, c, c),
                                   (int(b.x - ux * k * 9), int(b.y - uy * k * 9)),
                                   max(1, b.r - k))
            pygame.draw.circle(w, (130, 130, 140), (int(b.x), int(b.y)), b.r + 1)
            pygame.draw.circle(w, (0, 0, 0), (int(b.x), int(b.y)), b.r)
        else:
            pygame.draw.circle(w, (60, 10, 10), (int(b.x), int(b.y)), b.r + 2)
            pygame.draw.circle(w, (255, 80, 60), (int(b.x), int(b.y)), b.r)
            pygame.draw.circle(w, (255, 220, 160), (int(b.x), int(b.y)), b.r - 3)

    def draw_world(self):
        w = self.world
        w.blit(self.get_bg(self.level), (0, 0))
        for r in self.rings:
            k = 1 - r["life"] / 0.35
            rad = int(lerp(r["r"], r["maxr"], k))
            pygame.draw.circle(w, (255, 255, 255), (int(r["x"]), int(r["y"])), rad,
                               max(1, int(5 * (1 - k))))
        for e in sorted(self.enemies, key=lambda e: e.y):
            self.draw_enemy(w, e)
        self.draw_player(w)
        for b in self.bullets:
            self.draw_bullet(w, b)
        for q in self.particles:
            rad = max(1, int(q.size * q.life / q.max))
            pygame.draw.circle(w, q.color, (int(q.x), int(q.y)), rad)
        for f in self.floaters:
            text(w, f["txt"], 26, f["color"], (f["x"], f["y"]),
                 alpha=int(255 * clamp(f["life"] / 0.5, 0, 1)))

    def draw_hud(self, s):
        cfg = LEVELS[self.level]
        p = self.player
        bar = pygame.Surface((W, 78), pygame.SRCALPHA)
        bar.fill((0, 0, 0, 105))
        s.blit(bar, (0, 0))
        for i in range(MAX_HP):
            col = (235, 50, 70) if i < p.hp else (70, 40, 48)
            draw_heart(s, 38 + i * 36, 30, 30, col)
        text(s, "LEVEL %d  -  %s" % (self.level + 1, cfg["name"]), 24, (255, 255, 255),
             (W // 2, 20))
        # progress / boss bar
        bw, bh = 360, 14
        bx, by = W // 2 - bw // 2, 42
        pygame.draw.rect(s, (20, 22, 30), (bx - 2, by - 2, bw + 4, bh + 4), border_radius=8)
        if self.boss and self.boss.hp > 0:
            frac = self.boss.hp / self.boss.max_hp
            pygame.draw.rect(s, (230, 40, 50), (bx, by, bw * frac, bh), border_radius=6)
            text(s, "BOSS", 14, (255, 255, 255), (W // 2, by + bh // 2), shadow=False)
        else:
            frac = min(1.0, self.kills / cfg["kills"])
            if frac > 0:
                pygame.draw.rect(s, (80, 200, 120), (bx, by, bw * frac, bh), border_radius=6)
            text(s, "KILLS %d / %d" % (self.kills, cfg["kills"]), 14, (255, 255, 255),
                 (W // 2, by + bh // 2), shadow=False)
        text(s, "SCORE %s" % format(self.score, ","), 28, (255, 255, 255), (W - 24, 18),
             anchor="topright")
        text(s, "BEST %s" % format(max(self.save["high"], self.score), ","), 16, (190, 195, 215),
             (W - 24, 50), anchor="topright", shadow=False)
        if self.combo >= 4:
            mult = min(1 + self.combo // 4, 5)
            text(s, "COMBO x%d" % mult, 26, (255, 225, 90), (W // 2, 96))

    def draw_banner(self, s):
        cfg = LEVELS[self.level]
        prog = INTRO_TIME - self.intro_t
        a = clamp(min(prog / 0.4, self.intro_t / 0.5), 0, 1)
        bar = pygame.Surface((W, 170), pygame.SRCALPHA)
        bar.fill((0, 0, 0, int(175 * a)))
        s.blit(bar, (0, H // 2 - 85))
        text(s, "LEVEL %d" % (self.level + 1), 72, (255, 255, 255), (W // 2, H // 2 - 28),
             alpha=int(255 * a))
        text(s, cfg["name"], 32, (255, 90, 90), (W // 2, H // 2 + 25), alpha=int(255 * a))
        text(s, cfg["brief"], 20, (210, 215, 230), (W // 2, H // 2 + 58), alpha=int(255 * a),
             shadow=False)

    def draw_crosshair(self, s):
        mx, my = pygame.mouse.get_pos()
        c = (230, 40, 50)
        pygame.draw.circle(s, (0, 0, 0), (mx, my), 15, 4)
        pygame.draw.circle(s, c, (mx, my), 15, 2)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            a = (mx + dx * 9, my + dy * 9)
            b = (mx + dx * 23, my + dy * 23)
            pygame.draw.line(s, (0, 0, 0), a, b, 4)
            pygame.draw.line(s, c, a, b, 2)
        pygame.draw.circle(s, c, (mx, my), 2)

    def draw_touch_controls(self):
        # On-screen twin-stick controls for phones and tablets.
        cx, cy = 105, H - 105
        pygame.draw.circle(self.screen, (15,20,35), (cx,cy), 68)
        pygame.draw.circle(self.screen, (130,145,175), (cx,cy), 68, 3)
        dx, dy = self.touch_move
        pygame.draw.circle(self.screen, (90,110,150), (int(cx+dx*34),int(cy+dy*34)), 27)
        fx, fy = W-105, H-105
        pygame.draw.circle(self.screen, (80,25,40) if self.touch_fire else (25,30,48), (fx,fy), 58)
        pygame.draw.circle(self.screen, (255,90,110), (fx,fy), 58, 3)
        text(self.screen, "FIRE", 21, (255,255,255), (fx,fy), shadow=False)
        pygame.draw.rect(self.screen, (18,24,40), (W-92, 88, 76, 42), border_radius=10)
        pygame.draw.rect(self.screen, (170,185,210), (W-92, 88, 76, 42), 2, border_radius=10)
        text(self.screen, "PAUSE", 15, (255,255,255), (W-54,109), shadow=False)

    def draw_play(self):
        self.draw_world()
        s = self.screen
        s.fill((0, 0, 0))
        ox = oy = 0
        if self.shake > 0:
            ox = int(random.uniform(-self.shake, self.shake) * 0.6)
            oy = int(random.uniform(-self.shake, self.shake) * 0.6)
        s.blit(self.world, (ox, oy))
        self.draw_hud(s)
        if self.intro_t > 0:
            self.draw_banner(s)
        if self.alert_t > 0 and int(self.alert_t * 6) % 2 == 0:
            text(s, "WARNING  -  BOSS INCOMING", 40, (255, 70, 70), (W // 2, 150))
        if self.state == "play":
            self.draw_crosshair(s)
            self.draw_touch_controls()

    def overlay(self, title, lines, hint, color):
        s = self.screen
        dim = pygame.Surface((W, H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 150))
        s.blit(dim, (0, 0))
        rect = pygame.Rect(0, 0, 580, 360)
        rect.center = (W // 2, H // 2)
        pan = pygame.Surface(rect.size, pygame.SRCALPHA)
        pygame.draw.rect(pan, (12, 14, 26, 238), pan.get_rect(), border_radius=22)
        pygame.draw.rect(pan, color + (255,), pan.get_rect(), 3, border_radius=22)
        s.blit(pan, rect)
        text(s, title, 60, color, (W // 2, rect.y + 68))
        y = rect.y + 140
        for ln in lines:
            text(s, ln, 27, (235, 235, 245), (W // 2, y))
            y += 40
        pulse = 150 + int(100 * (0.5 + 0.5 * math.sin(self.t * 4)))
        text(s, hint, 22, (190, 195, 215), (W // 2, rect.bottom - 38), shadow=False, alpha=pulse)

    # ---- menu ------------------------------------------------------------ #
    def menu_items(self):
        return ["PLAY", "CONTROLS", "SOUND: " + ("ON" if self.sfx.enabled else "OFF"),
                "NPC EDITOR", "QUIT"]

    def menu_rects(self):
        bw, bh, gap = 360, 48, 10
        return [pygame.Rect(W // 2 - bw // 2, 225 + i * (bh + gap), bw, bh)
                for i in range(len(self.menu_items()))]

    def menu_activate(self, i):
        self.sfx.play("click")
        if i == 0:
            self.new_run()
        elif i == 1:
            self.set_state("controls")
        elif i == 2:
            self.toggle_sound()
        elif i == 3:
            self.set_state("npc_editor")
        else:
            self.running = False

    def update_menu(self, dt):
        for f in self.floating_menu:
            f["x"] += f["vx"] * dt
            f["y"] += f["vy"] * dt
            r = f["d"] / 2
            if f["x"] < r or f["x"] > W - r:
                f["vx"] *= -1
            if f["y"] < r or f["y"] > H - r:
                f["vy"] *= -1
        for i in range(len(self.menu_items())):
            target = 1.0 if i == self.menu_sel else 0.0
            self.btn_anim[i] += (target - self.btn_anim[i]) * min(1.0, dt * 14)

    def draw_menu_bg(self, s):
        s.blit(self.menu_bg, (0, 0))
        s.blit(self.grid, (-(self.t * 22 % 60), -(self.t * 14 % 60)))
        for f in self.floating_menu:
            bob = math.sin(self.t * 1.5 + f["ph"]) * 6
            s.blit(f["spr"], f["spr"].get_rect(center=(f["x"], f["y"] + bob)))
        s.blit(self.vignette, (0, 0), special_flags=pygame.BLEND_RGB_MULT)

    def draw_menu(self):
        s = self.screen
        self.draw_menu_bg(s)
        pulse = 0.5 + 0.5 * math.sin(self.t * 2.2)
        # title with glow
        for ox, oy in ((-4, 0), (4, 0), (0, -4), (0, 4)):
            text(s, TITLE, 94, (255, 40, 70), (W // 2 + ox, 112 + oy), shadow=False,
                 alpha=int(50 + 40 * pulse))
        text(s, TITLE, 94, (255, 255, 255), (W // 2, 112))
        text(s, "3 LEVELS   -   SURVIVE   -   SHOOT", 22, (255, 120, 130), (W // 2, 178),
             shadow=False)
        lw = int(180 + 60 * pulse)
        pygame.draw.line(s, (255, 60, 80), (W // 2 - lw, 202), (W // 2 + lw, 202), 3)
        # buttons
        for i, (rect, label) in enumerate(zip(self.menu_rects(), self.menu_items())):
            a = self.btn_anim[i]
            r = rect.inflate(int(26 * a), int(6 * a))
            pygame.draw.rect(s, lerp_color((26, 30, 52), (200, 36, 56), a), r, border_radius=14)
            pygame.draw.rect(s, lerp_color((72, 78, 112), (255, 130, 140), a), r, 2,
                             border_radius=14)
            text(s, label, 30, (255, 255, 255), r.center)
        # footer
        text(s, "HIGH SCORE  %s" % format(self.save["high"], ","), 22, (255, 225, 110),
             (24, H - 30), anchor="midleft", shadow=False)
        n = self.assets.count
        if n:
            msg = "NPC PHOTOS LOADED: %d%s" % (n, "  +  BOSS" if self.assets.boss_img is not None else "")
        else:
            msg = "NO NPC PHOTOS YET  (put them in the npcs folder)"
        col = (120, 230, 150) if n else (200, 200, 215)
        text(s, msg, 16, col, (W - 24, H - 12), anchor="bottomright", shadow=False)

    def draw_npc_editor(self):
        s = self.screen
        self.draw_menu_bg(s)
        panel = pygame.Rect(70, 45, W - 140, H - 90)
        pygame.draw.rect(s, (12, 14, 26), panel, border_radius=22)
        pygame.draw.rect(s, (255, 80, 100), panel, 3, border_radius=22)
        text(s, "NPC DESIGN STUDIO", 46, (255,255,255), (W//2, 95))
        text(s, "Add your own photos and use them as in-game characters",
             20, (185,195,220), (W//2, 140), shadow=False)
        count = self.assets.count
        boss = "YES" if self.assets.boss_img is not None else "NO"
        text(s, "NPC PHOTOS: %d     BOSS PHOTO: %s" % (count, boss),
             27, (120,230,160), (W//2, 205))
        text(s, "NORMAL / TOUGH SIZE: %d%%" % int(self.npc_size_scale*100),
             22, (230,230,245), (W//2, 250), shadow=False)
        labels = ["ADD NPC PHOTO", "SET BOSS PHOTO", "REMOVE LAST NPC",
                  "NPC SIZE -", "NPC SIZE +", "BACK TO MENU"]
        rects = self.editor_rects()
        for rect, label in zip(rects, labels):
            pygame.draw.rect(s, (34,40,62), rect, border_radius=12)
            pygame.draw.rect(s, (255,85,105), rect, 2, border_radius=12)
            text(s, label, 20, (255,255,255), rect.center, shadow=False)
        text(s, "Choose an image from your phone. PNG / JPG / WEBP supported.",
             17, (170,180,205), (W//2, H-62), shadow=False)

    def editor_rects(self):
        labels = range(6)
        bw, bh, gap = 250, 48, 14
        start_x, start_y = W//2 - 2*bw - 15, 300
        return [pygame.Rect(start_x + (i%3)*(bw+15), start_y + (i//3)*(bh+gap),
                            bw, bh) for i in labels]

    def editor_action(self, index):
        if index in (0, 1):
            try:
                from plyer import filechooser
                paths = filechooser.open_file(title="Choose NPC image",
                    filters=["*.png", "*.jpg", "*.jpeg", "*.webp", "*.bmp"])
                if paths:
                    source = paths[0]
                    os.makedirs(NPC_DIR, exist_ok=True)
                    name = "boss" if index == 1 else "npc_%03d" % (len(self.assets.npc_imgs)+1)
                    ext = os.path.splitext(source)[1].lower() or ".png"
                    if index == 1:
                        for old in os.listdir(NPC_DIR):
                            if os.path.splitext(old)[0].lower() == "boss":
                                try:
                                    os.remove(os.path.join(NPC_DIR, old))
                                except OSError:
                                    pass
                    target = os.path.join(NPC_DIR, name + ext)
                    shutil.copy2(source, target)
                    self.assets = Assets()
                    self.assets.cache.clear()
                    self.floating_menu = []
                    self.sfx.play("click")
            except Exception:
                pass
        elif index == 2 and self.assets.npc_imgs:
            files = sorted([f for f in os.listdir(NPC_DIR)
                            if f.lower().endswith(IMG_EXTS) and
                            os.path.splitext(f)[0].lower() != "boss"])
            if files:
                try:
                    os.remove(os.path.join(NPC_DIR, files[-1]))
                    self.assets = Assets()
                except OSError:
                    pass
        elif index == 3:
            self.npc_size_scale = max(0.65, self.npc_size_scale - 0.1)
            self.save["npc_size_scale"] = self.npc_size_scale
            write_save(self.save)
        elif index == 4:
            self.npc_size_scale = min(1.6, self.npc_size_scale + 0.1)
            self.save["npc_size_scale"] = self.npc_size_scale
            write_save(self.save)
        elif index == 5:
            self.set_state("menu")

    def draw_controls(self):
        s = self.screen
        self.draw_menu_bg(s)
        rect = pygame.Rect(0, 0, 720, 470)
        rect.center = (W // 2, H // 2)
        pan = pygame.Surface(rect.size, pygame.SRCALPHA)
        pygame.draw.rect(pan, (12, 14, 26, 235), pan.get_rect(), border_radius=22)
        pygame.draw.rect(pan, (255, 80, 100, 255), pan.get_rect(), 3, border_radius=22)
        s.blit(pan, rect)
        text(s, "CONTROLS", 52, (255, 255, 255), (W // 2, rect.y + 52))
        rows = [("WASD / ARROWS", "Move"), ("MOUSE", "Aim"),
                ("LEFT CLICK / SPACE", "Shoot (hold to keep firing)"),
                ("P / ESC", "Pause"), ("M", "Mute sound"), ("F11", "Fullscreen")]
        y = rect.y + 115
        for k, v in rows:
            text(s, k, 24, (255, 150, 160), (rect.x + 50, y), anchor="midleft", shadow=False)
            text(s, v, 24, (230, 232, 245), (rect.x + 330, y), anchor="midleft", shadow=False)
            y += 44
        text(s, "Black bullets, 3 levels, boss at the end. Kill streaks raise your multiplier.",
             18, (170, 176, 200), (W // 2, rect.bottom - 62), shadow=False)
        text(s, "Press any key to go back", 20, (190, 195, 215), (W // 2, rect.bottom - 30),
             shadow=False)

    # ---- events ---------------------------------------------------------- #
    def handle_event(self, ev):
        if ev.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
            pos = (int(ev.x * W), int(ev.y * H))
            if ev.type == pygame.FINGERUP:
                self.touch_points.pop(ev.finger_id, None)
            else:
                self.touch_points[ev.finger_id] = pos
            left = [pt for pt in self.touch_points.values() if pt[0] < W*0.48]
            right = [pt for pt in self.touch_points.values() if pt[0] >= W*0.48]
            if left:
                dx, dy = left[-1][0]-105, left[-1][1]-(H-105)
                mag = max(68, math.hypot(dx,dy))
                self.touch_move = (clamp(dx/mag,-1,1), clamp(dy/mag,-1,1))
            else:
                self.touch_move = (0.0, 0.0)
            self.touch_fire = bool(right)
            if ev.type == pygame.FINGERDOWN and self.state != "play":
                pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN,
                    {"pos":pos,"button":1}))
            return
        if ev.type == pygame.QUIT:
            self.running = False
            return
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_F11:
                pygame.display.toggle_fullscreen()
                return
            if ev.key == pygame.K_m and self.state != "menu":
                self.toggle_sound()
        st = self.state
        if st == "menu":
            if ev.type == pygame.KEYDOWN:
                if ev.key in (pygame.K_UP, pygame.K_w):
                    self.menu_sel = (self.menu_sel - 1) % len(self.menu_items())
                    self.sfx.play("move")
                elif ev.key in (pygame.K_DOWN, pygame.K_s):
                    self.menu_sel = (self.menu_sel + 1) % len(self.menu_items())
                    self.sfx.play("move")
                elif ev.key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER):
                    self.menu_activate(self.menu_sel)
                elif ev.key == pygame.K_ESCAPE:
                    self.running = False
            elif ev.type == pygame.MOUSEMOTION:
                for i, r in enumerate(self.menu_rects()):
                    if r.collidepoint(ev.pos) and self.menu_sel != i:
                        self.menu_sel = i
                        self.sfx.play("move")
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                for i, r in enumerate(self.menu_rects()):
                    if r.collidepoint(ev.pos):
                        self.menu_sel = i
                        self.menu_activate(i)
        elif st == "npc_editor":
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                for i, rect in enumerate(self.editor_rects()):
                    if rect.collidepoint(ev.pos):
                        self.editor_action(i)
                        break
            elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
                self.set_state("menu")
        elif st == "controls":
            if ev.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
                self.sfx.play("click")
                self.set_state("menu")
        elif st == "play":
            if ev.type == pygame.KEYDOWN and ev.key in (pygame.K_ESCAPE, pygame.K_p):
                self.set_state("pause")
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                if pygame.Rect(W-92, 88, 76, 42).collidepoint(ev.pos):
                    self.set_state("pause")
        elif st == "pause":
            if ev.type == pygame.KEYDOWN:
                if ev.key in (pygame.K_ESCAPE, pygame.K_p, pygame.K_RETURN):
                    self.set_state("play")
                elif ev.key == pygame.K_q:
                    self.set_state("menu")
            elif ev.type == pygame.MOUSEBUTTONDOWN:
                if pygame.Rect(W//2-120, H//2+35, 240, 54).collidepoint(ev.pos):
                    self.set_state("menu")
                else:
                    self.set_state("play")
        elif st == "clear":
            if (ev.type == pygame.KEYDOWN and ev.key in (pygame.K_RETURN, pygame.K_SPACE)) or ev.type == pygame.MOUSEBUTTONDOWN:
                self.start_level(self.level + 1)
        elif st == "over":
            if ev.type == pygame.KEYDOWN:
                if ev.key in (pygame.K_RETURN, pygame.K_SPACE):
                    self.score = self.score_start
                    self.start_level(self.level)
                elif ev.key == pygame.K_ESCAPE:
                    self.set_state("menu")
            elif ev.type == pygame.MOUSEBUTTONDOWN:
                self.score = self.score_start
                self.start_level(self.level)
        elif st == "win":
            if (ev.type == pygame.KEYDOWN and ev.key in (pygame.K_RETURN, pygame.K_SPACE,
                                                        pygame.K_ESCAPE)) or ev.type == pygame.MOUSEBUTTONDOWN:
                self.set_state("menu")

    # ---- main loop ------------------------------------------------------- #
    def run(self):
        while self.running:
            dt = min(self.clock.tick(FPS) / 1000.0, 0.05)
            self.t += dt
            for ev in pygame.event.get():
                self.handle_event(ev)

            st = self.state
            if st in ("menu", "controls", "npc_editor"):
                self.update_menu(dt)
                if st == "menu":
                    self.draw_menu()
                elif st == "npc_editor":
                    self.draw_npc_editor()
                else:
                    self.draw_controls()
            else:
                if st == "play":
                    self.update_play(dt)
                self.draw_play()
                st = self.state
                if st == "pause":
                    self.overlay("PAUSED", ["Tap anywhere to resume", "",
                                            "Tap MENU below to return"], "", (255, 200, 80))
                    menu_r = pygame.Rect(W//2-120, H//2+35, 240, 54)
                    pygame.draw.rect(self.screen, (130,35,55), menu_r, border_radius=12)
                    pygame.draw.rect(self.screen, (255,120,140), menu_r, 2, border_radius=12)
                    text(self.screen, "MENU", 22, (255,255,255), menu_r.center)
                elif st == "clear":
                    self.overlay("LEVEL %d CLEARED" % (self.level + 1),
                                 ["Health bonus: +%d" % self.last_bonus,
                                  "Score: %s" % format(self.score, ","),
                                  "+2 health restored for the next level"],
                                 "PRESS ENTER FOR LEVEL %d" % (self.level + 2), (90, 220, 130))
                elif st == "over":
                    self.overlay("GAME OVER",
                                 ["Score: %s" % format(self.score, ","),
                                  "Best: %s" % format(self.save["high"], ",")],
                                 "ENTER - retry level      ESC - menu", (240, 70, 80))
                elif st == "win":
                    self.overlay("YOU WIN!",
                                 ["All 3 levels complete",
                                  "Final score: %s" % format(self.score, ","),
                                  "Best: %s" % format(self.save["high"], ",")],
                                 "PRESS ENTER FOR MENU", (255, 215, 90))
            pygame.display.flip()
        self.check_high()
        pygame.quit()


# --------------------------------------------------------------------------- #
def main():
    pygame.mixer.pre_init(44100, -16, 2, 512)
    pygame.init()
    try:
        screen = pygame.display.set_mode((W, H), pygame.SCALED)
    except pygame.error:
        screen = pygame.display.set_mode((W, H))
    pygame.display.set_caption(TITLE)
    icon = pygame.Surface((32, 32), pygame.SRCALPHA)
    pygame.draw.circle(icon, (20, 20, 30), (16, 16), 16)
    pygame.draw.circle(icon, (230, 40, 60), (16, 16), 11, 3)
    pygame.draw.circle(icon, (230, 40, 60), (16, 16), 3)
    pygame.display.set_icon(icon)
    Game(screen).run()
    sys.exit(0)


if __name__ == "__main__":
    main()
