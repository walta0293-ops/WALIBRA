"""User-created animated ideas (pure Python): an emoji/shape + text the
Sender designs, saves, shows and moves on the Receiver screen."""
import math

SYMBOLS = ("★", "♥", "●", "▲", "◆", "✿", "☀", "☾", "⚽", "🚀", "🎈", "👑")
MOTIONS = ("bounce", "spin", "float", "shake", "zoom", "still")
COLORS = ("#FFFFFF", "#FFD54F", "#50FA7B", "#FF79C6", "#8BE9FD", "#FF5555")

def clean_idea(d):
    d = d if isinstance(d, dict) else {}
    return {
        "name": str(d.get("name", "فكرة"))[:40] or "فكرة",
        "symbol": str(d.get("symbol", "★"))[:4] or "★",
        "text": str(d.get("text", ""))[:80],
        "color": d.get("color") if d.get("color") in COLORS else COLORS[1],
        "motion": d.get("motion") if d.get("motion") in MOTIONS else "bounce",
        "size": max(0.5, min(2.5, float(d.get("size", 1.0) or 1.0))),
        "speed": max(0.3, min(3.0, float(d.get("speed", 1.0) or 1.0))),
    }

class IdeaActor:
    def __init__(self):
        self.idea = clean_idea({})
        self.x = 0.5
        self.y = 0.45
        self.vx = 0.0
        self.vy = 0.0
        self.phase = 0.0
        self.visible = False
        self.speech = ""
        self.speech_until = 0.0

    def command(self, d, now):
        act = str(d.get("action", ""))
        if act == "show":
            self.idea = clean_idea(d.get("idea") or self.idea)
            self.visible = True
        elif act == "hide":
            self.visible = False; self.vx = self.vy = 0.0
        elif act == "left":
            self.visible = True; self.vx = -0.25; self.vy = 0.0
        elif act == "right":
            self.visible = True; self.vx = 0.25; self.vy = 0.0
        elif act == "up":
            self.visible = True; self.vy = 0.25; self.vx = 0.0
        elif act == "down":
            self.visible = True; self.vy = -0.25; self.vx = 0.0
        elif act == "idle":
            self.vx = self.vy = 0.0
        elif act == "say":
            self.visible = True
            self.speech = str(d.get("text", ""))[:80]
            self.speech_until = now + 4.0
        elif act == "color":
            i = COLORS.index(self.idea["color"]) if self.idea["color"] in COLORS else 0
            self.idea["color"] = COLORS[(i + 1) % len(COLORS)]
        elif act == "bigger":
            self.idea["size"] = min(2.5, self.idea["size"] + 0.2)
        elif act == "smaller":
            self.idea["size"] = max(0.5, self.idea["size"] - 0.2)
        return self.visible

    def step(self, dt, now):
        self.phase += dt * 5.0 * self.idea["speed"]
        self.x = max(0.08, min(0.92, self.x + self.vx * dt))
        self.y = max(0.1, min(0.9, self.y + self.vy * dt))
        if now > self.speech_until:
            self.speech = ""

    def transform(self):
        """(dx, dy, scale, angle_degrees) for the current motion."""
        p = self.phase
        motion = self.idea["motion"]
        if motion == "bounce":
            return 0.0, abs(math.sin(p)) * 0.08, 1.0, 0.0
        if motion == "spin":
            return 0.0, 0.0, 1.0, (p * 60.0) % 360.0
        if motion == "float":
            return math.sin(p * 0.7) * 0.03, math.sin(p) * 0.04, 1.0, math.sin(p) * 8.0
        if motion == "shake":
            return math.sin(p * 6.0) * 0.012, 0.0, 1.0, math.sin(p * 6.0) * 5.0
        if motion == "zoom":
            return 0.0, 0.0, 1.0 + math.sin(p) * 0.25, 0.0
        return 0.0, 0.0, 1.0, 0.0
