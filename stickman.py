"""Stickman character logic (pure Python): position, physics, actions.
The Receiver draws it; the Sender controls it with small commands."""
import math

ACTIONS = ("idle", "walk", "jump", "wave", "dance", "sit")
COLORS = ("#FFFFFF", "#FFD54F", "#50FA7B", "#FF79C6", "#8BE9FD", "#FF5555")

class Stickman:
    def __init__(self):
        self.x = 0.5          # fraction of screen width
        self.y = 0.12         # feet height, fraction of screen height
        self.vx = 0.0
        self.vy = 0.0
        self.facing = 1
        self.action = "idle"
        self.phase = 0.0
        self.size = 1.0
        self.color = COLORS[0]
        self.speech = ""
        self.speech_until = 0.0
        self.visible = False
        self._action_until = 0.0

    def command(self, d, now):
        act = str(d.get("action", ""))
        if act == "show":
            self.visible = True
        elif act == "hide":
            self.visible = False
        elif act == "left":
            self.visible = True; self.vx = -0.25; self.facing = -1; self.action = "walk"
            self._action_until = now + 0.8
        elif act == "right":
            self.visible = True; self.vx = 0.25; self.facing = 1; self.action = "walk"
            self._action_until = now + 0.8
        elif act == "jump":
            self.visible = True
            if self.y <= 0.121:
                self.vy = 1.15
            self.action = "jump"; self._action_until = now + 0.9
        elif act in ("wave", "dance", "sit", "idle"):
            self.visible = True; self.action = act; self.vx = 0.0
            self._action_until = now + (3.0 if act in ("wave", "dance") else 9999.0)
        elif act == "say":
            self.visible = True
            self.speech = str(d.get("text", ""))[:80]
            self.speech_until = now + 4.0
            self.action = "wave"; self._action_until = now + 2.0
        elif act == "color":
            i = COLORS.index(self.color) if self.color in COLORS else 0
            self.color = COLORS[(i + 1) % len(COLORS)]
        elif act == "bigger":
            self.size = min(2.0, self.size + 0.2)
        elif act == "smaller":
            self.size = max(0.5, self.size - 0.2)
        return self.visible

    def step(self, dt, now):
        self.phase += dt * (10.0 if self.action in ("walk", "dance") else 4.0)
        if now > self._action_until and self.action in ("walk", "wave", "dance", "jump"):
            self.action = "idle"; self.vx = 0.0
        self.x = max(0.06, min(0.94, self.x + self.vx * dt))
        if self.vy or self.y > 0.12:
            self.y += self.vy * dt
            self.vy -= 2.6 * dt
            if self.y <= 0.12:
                self.y = 0.12; self.vy = 0.0
                if self.action == "jump":
                    self.action = "idle"
        if now > self.speech_until:
            self.speech = ""

    def joints(self):
        """Joint offsets in character units (height about 2.2), facing applied."""
        swing = math.sin(self.phase)
        bounce = abs(math.sin(self.phase)) * 0.08 if self.action == "dance" else 0.0
        sit = 0.45 if self.action == "sit" else 0.0
        hip = (0.0, 1.0 - sit + bounce)
        neck = (0.0, 1.75 - sit + bounce)
        head = (0.0, 2.05 - sit + bounce)
        if self.action == "walk":
            foot_l = (0.45 * swing, max(0.0, 0.25 * math.cos(self.phase)))
            foot_r = (-0.45 * swing, max(0.0, -0.25 * math.cos(self.phase)))
            hand_l = (-0.4 * swing, 1.05)
            hand_r = (0.4 * swing, 1.05)
        elif self.action == "wave":
            foot_l, foot_r = (-0.3, 0.0), (0.3, 0.0)
            hand_l = (-0.45, 1.05)
            hand_r = (0.55 + 0.25 * swing, 2.05)
        elif self.action == "dance":
            foot_l = (-0.45, max(0.0, 0.3 * swing))
            foot_r = (0.45, max(0.0, -0.3 * swing))
            hand_l = (-0.6, 1.9 + 0.25 * swing)
            hand_r = (0.6, 1.9 - 0.25 * swing)
        elif self.action == "jump":
            foot_l, foot_r = (-0.4, 0.25), (0.4, 0.25)
            hand_l, hand_r = (-0.6, 2.0), (0.6, 2.0)
        elif self.action == "sit":
            foot_l, foot_r = (-0.55, 0.0), (0.55, 0.0)
            hand_l, hand_r = (-0.5, 0.55), (0.5, 0.55)
        else:
            foot_l, foot_r = (-0.3, 0.0), (0.3, 0.0)
            hand_l, hand_r = (-0.45, 1.05), (0.45, 1.05)
        elbow_l = ((hand_l[0] - 0.12) / 1.4, (neck[1] + hand_l[1]) / 2)
        elbow_r = ((hand_r[0] + 0.12) / 1.4, (neck[1] + hand_r[1]) / 2)
        knee_l = ((hip[0] + foot_l[0]) / 2 - 0.08, (hip[1] + foot_l[1]) / 2)
        knee_r = ((hip[0] + foot_r[0]) / 2 + 0.08, (hip[1] + foot_r[1]) / 2)
        return {"head": head, "neck": neck, "hip": hip,
                "elbow_l": elbow_l, "hand_l": hand_l,
                "elbow_r": elbow_r, "hand_r": hand_r,
                "knee_l": knee_l, "foot_l": foot_l,
                "knee_r": knee_r, "foot_r": foot_r}

class Car:
    """A little car the Sender drives across the Receiver screen."""
    def __init__(self):
        self.x = 0.5
        self.y = 0.12
        self.speed = 0.0
        self.facing = 1
        self.wheel = 0.0
        self.size = 1.0
        self.color = "#FF5555"
        self.speech = ""
        self.speech_until = 0.0
        self.visible = False
        self.bounce = 0.0

    def command(self, d, now):
        act = str(d.get("action", ""))
        if act == "show":
            self.visible = True
        elif act == "hide":
            self.visible = False; self.speed = 0.0
        elif act == "left":
            self.visible = True; self.facing = -1; self.speed = -0.35
        elif act == "right":
            self.visible = True; self.facing = 1; self.speed = 0.35
        elif act == "jump":            # horn for the car
            self.visible = True
            self.speech = "بيب بيب!"; self.speech_until = now + 2.0
            self.bounce = 0.06
        elif act == "idle":
            self.speed = 0.0
        elif act == "say":
            self.visible = True
            self.speech = str(d.get("text", ""))[:80]
            self.speech_until = now + 4.0
        elif act == "color":
            i = COLORS.index(self.color) if self.color in COLORS else 0
            self.color = COLORS[(i + 1) % len(COLORS)]
        elif act == "bigger":
            self.size = min(2.0, self.size + 0.2)
        elif act == "smaller":
            self.size = max(0.5, self.size - 0.2)
        return self.visible

    def step(self, dt, now):
        self.x += self.speed * dt
        if self.x < 0.14:
            self.x = 0.14; self.speed = abs(self.speed); self.facing = 1
        if self.x > 0.86:
            self.x = 0.86; self.speed = -abs(self.speed); self.facing = -1
        self.wheel += self.speed * dt * 18.0
        self.bounce = max(0.0, self.bounce - dt * 0.12)
        if now > self.speech_until:
            self.speech = ""
