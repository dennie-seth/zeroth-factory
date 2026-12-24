"""Lantern. Run with Python 3 and Tk, or pass --probe for JSON lines."""
import json
import sys
from pathlib import Path

START = (1, 2)
EXIT = (7, 2)
MOVES = {"Left": (-1, 0), "Right": (1, 0), "Up": (0, -1), "Down": (0, 1)}


def require(ok):
    if not ok:
        raise ValueError("Invalid game data")


def unique(items):
    require(len(items) == len(dict(items)))
    return dict(items)


def parse(raw):
    require(len(raw) <= 4096)
    table = json.loads(raw, object_pairs_hook=unique)
    require(type(table) is dict and set(table) == {"initial", "rooms"})
    rooms = table["rooms"]
    require(type(rooms) is dict and 1 <= len(rooms) <= 6)
    require(all(len(k) == 1 and "a" <= k <= "z" for k in rooms))
    require(type(table["initial"]) is str and table["initial"] in rooms)
    for room in rooms.values():
        require(type(room) is dict and set(room) == {"walls", "markers", "events", "finished"})
        require(type(room["finished"]) is bool)
        for field in ("walls", "markers", "events"):
            require(type(room[field]) is list)
            seen = set()
            for cell in room[field]:
                require(type(cell) is list and len(cell) == (3 if field == "events" else 2))
                x, y = cell[:2]
                require(type(x) is int and type(y) is int and 0 <= x < 9 and 0 <= y < 5)
                require((x, y) not in seen)
                seen.add((x, y))
                if field == "events":
                    require(type(cell[2]) is str and cell[2] in rooms)
    return table


class Game:
    def __init__(self, table):
        self.data = table
        self.reset()

    def reset(self):
        self.pos = START
        self.state = self.data["initial"]

    @property
    def room(self):
        return self.data["rooms"][self.state]

    def step(self, action):
        if action == "r":
            self.reset()
        elif not self.room["finished"]:
            dx, dy = MOVES[action]
            x, y = self.pos[0] + dx, self.pos[1] + dy
            if 0 <= x < 9 and 0 <= y < 5 and [x, y] not in self.room["walls"]:
                self.pos = x, y
                for tx, ty, target in self.room["events"]:
                    if (tx, ty) == self.pos:
                        self.state = target
                        break

    def view(self):
        return [list(self.pos), self.room["markers"], self.room["walls"], self.room["finished"]]


def gui(game):
    import tkinter as tk
    root = tk.Tk()
    root.title("Lantern | The tide vault")
    root.resizable(False, False)
    board = tk.Canvas(root, width=748, height=530, bg="#101c2c", highlightthickness=0)
    board.pack()
    gold, mint, ink = "#ffd783", "#84e8ce", "#142436"

    def label(x, y, text, size=12, color=mint):
        board.create_text(x, y, text=text, fill=color, font=("Consolas", size, "bold"))

    def draw():
        board.delete("all")
        label(374, 33, "L A N T E R N", 23, gold)
        label(374, 66, "T H E   T I D E   V A U L T", 10)
        for y in range(5):
            for x in range(9):
                cx, cy = 86 + 72*x, 125 + 72*y

                def box(a, b, c, d, color):
                    board.create_rectangle(cx+a, cy+b, cx+c, cy+d, fill=color, outline="")

                box(-35, -34, 35, 36, "#172837")
                box(-35, -34, 35, 32, ("#243e50", "#284557")[(x+y) % 2])
                box(-31, -31, 30, -29, "#345368")
                box(-27+(x*17+y*7)%36, 19, -21+(x*17+y*7)%36, 21, "#395569")
                if (x, y) == EXIT:
                    locked = [x, y] in game.room["walls"]
                    box(-24, -27, 24, 29, gold if locked else mint)
                    box(-19, -22, 19, 29, ink)
                    if locked:
                        box(-7, -10, 7, 4, gold)
                        box(-4, -7, 4, 3, ink)
                        box(-11, 0, 11, 14, gold)
                        box(-2, 4, 2, 10, ink)
                    else:
                        label(cx, cy, ">>", 16)
                elif [x, y] in game.room["walls"]:
                    box(-26, -26, 26, 26, ink)
                if [x, y] in game.room["markers"]:
                    board.create_oval(cx-21, cy-10, cx-2, cy+9, outline=gold, width=5)
                    box(-3, -3, 21, 3, gold)
                    box(15, 1, 21, 11, gold)
                    box(5, 1, 10, 8, gold)
                if game.pos == (x, y):
                    box(-15, -8, 15, 18, "#ed846b")
                    box(-11, -17, 11, -7, "#ed846b")
                    box(-10, -7, 10, 4, ink)
                    for a in (-6, 4):
                        box(a, -4, a+3, 0, "#fff5cc")
                        box(a-2, 18, a+5, 23, ink)
                    box(-17, 7, 17, 11, gold)
        message = "VAULT CLEARED" if game.room["finished"] else (
            "Exit locked" if list(EXIT) in game.room["walls"] else "Exit open")
        label(374, 465, message, 16, gold)
        label(374, 501, "ARROW KEYS   Move       R   Restart       ESC   Close", 10)

    def press(event):
        action = event.keysym
        if action == "Escape":
            root.destroy()
        elif action in MOVES or action.lower() == "r":
            game.step("r" if action.lower() == "r" else action)
            draw()

    root.bind("<KeyPress>", press)
    draw()
    root.mainloop()


if __name__ == "__main__":
    base = Path(__file__).parent
    path = base / "rules.json"
    game = Game(parse((path if path.exists() else base / "starter.json").read_bytes()))
    if sys.argv[1:] == ["--probe"]:
        for line in sys.stdin:
            game.reset()
            for action in json.loads(line):
                game.step(action)
            print(json.dumps([game.state, game.view()]))
    else:
        gui(game)
