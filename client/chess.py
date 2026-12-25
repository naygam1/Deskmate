"""Chess for the character's hands (client/hands.py): where the board is, what moved on it, and what she answers.

A page shows its board only as a picture, and every bot may have pieces of its own. So she finds the squares by their grid, learns
from the starting position how these pieces look, and follows the game move by move: of all the moves the rules allow, it is the one
that explains what she sees. Her own moves come from Stockfish, a chess engine that runs on this PC.
"""

from __future__ import annotations

import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from server.character import me

START = "rnbqkbnr" "pppppppp" + "." * 32 + "PPPPPPPP" "RNBQKBNR"  # from a8 to h1, as white sees it
THINKS = 400       # ms for one move of hers
ANSWERS = 15.0     # seconds the engine gets for an answer. It is a big file, so its start may take some
PATIENCE = 120.0   # seconds she waits for the other side, or for a board that is out of sight or that she can't get at
LOST = "the board shows a game I haven't followed from its first move, so I can't play it"
HIDDEN = "something lies over the board, or a part of it is out of sight"
OVER = "something lies over the board, maybe how the game ended"
QUIET = "nothing moves on the board any more"
SILENT = "my chess engine doesn't answer"
LINE = 14          # so much brightness changes at the edge of a square, at least


def _at(square: str) -> int:
    return (8 - int(square[1])) * 8 + "abcdefgh".index(square[0])


def moved(board: str, move: str) -> str:
    """The board after a move like "e2e4", "e1g1" or "a7a8q"."""
    a, b = _at(move[:2]), _at(move[2:4])
    now, piece = list(board), board[a]
    now[a], now[b] = ".", piece
    if move[4:]:
        now[b] = move[4].upper() if piece.isupper() else move[4]
    if piece in "Pp" and a % 8 != b % 8 and board[b] == ".":
        now[a // 8 * 8 + b % 8] = "."  # en passant
    if piece in "Kk" and abs(a - b) == 2:
        rook = a + 3 if b > a else a - 4
        now[(a + b) // 2], now[rook] = board[rook], "."
    return "".join(now)


def draw(played: list[str]) -> str:
    """Why a game with moves left is a draw by now, or "". Many sites end it there; on others someone has to ask for it."""
    boards, quiet = [START], 0
    for move in played:
        boards.append(moved(boards[-1], move))
        quiet = 0 if boards[-2][_at(move[:2])] in "Pp" or boards[-1].count(".") != boards[-2].count(".") else quiet + 1
    now = boards[-1]
    if boards[::-2].count(now) > 2:
        return "the same position for the third time"
    if quiet > 99:
        return "fifty moves without a capture or a pawn move"
    if set(now) <= set(".KkBbNn") and all(sum(p in minor for p in now) < 2 for minor in ("BN", "bn")):
        return "neither side has enough left for a mate"
    return ""


def sides(board: str) -> str:
    return "".join("." if p == "." else "w" if p.isupper() else "b" for p in board)


# -- the board in the picture ---------------------------------------------------------------------------------


@dataclass
class Grid:
    left: float
    top: float
    side: float  # of one square

    def middle(self, n: int) -> tuple[int, int]:
        """Of the n-th square of the picture, from the top left."""
        return round(self.left + (n % 8 + .5) * self.side), round(self.top + (n // 8 + .5) * self.side)


def _lines(np, edges, sides_) -> tuple[float, float, float] | None:
    """Nine lines at equal distances, by how much of an edge there is in each column: (first, distance, how sure)."""
    best = (0.0, 0.0, 0)
    wide = np.maximum(np.maximum(edges[:-2], edges[1:-1]), edges[2:])
    for side in sides_:
        steps = np.round(np.arange(9) * side).astype(int)
        room = len(wide) - steps[-1]
        if room < 1:
            continue
        weakest = np.min(np.stack([wide[s:s + room] for s in steps]), 0)
        first = int(weakest.argmax())
        best = max(best, (float(weakest[first]) / (8 * side), float(side), first + 1))
    sure, side, first = best
    if not side:
        return None
    near = [int(round(first + i * side)) for i in range(9)]
    exact = [max(range(max(0, n - 3), min(len(edges), n + 4)), key=lambda x: edges[x]) for n in near]
    side, first = np.polyfit(range(9), exact, 1)
    return float(first), float(side), sure


def _search(np, seen) -> Grid | None:
    """Where there are nine lines each way, at least four fifths of each to be seen."""
    high, wide = seen.shape[:2]
    if min(high, wide) < 200:
        return None
    across = np.abs(seen[:, 2:] - seen[:, :-2]).max(2) > LINE
    x = _lines(np, across.sum(0), np.arange(24, min(high, wide) / 8 + .01, .25))
    if not x or x[2] < .8:
        return None
    left, side, _ = x
    a, b = int(left) + 1, int(left + 8 * side)
    down = np.abs(seen[2:, a:b] - seen[:-2, a:b]).max(2) > LINE
    y = _lines(np, down.sum(1), np.arange(side - .5, side + .51, .125))
    return Grid(left + 1.5, y[0] + 1.5, (side + y[1]) / 2) if y and y[2] >= .8 else None


def find(picture, last: Grid | None = None) -> Grid | None:
    """The chess board in a picture (RGB, as an array), or None. About 0.05 s. `last`: it was there a moment ago, so a small box that hides
    some of its lines is no matter."""
    import numpy as np

    seen = np.asarray(picture)[..., :3].astype(np.int16)
    grid = _search(np, seen) or last
    if not grid or grid.left + 8 * grid.side > seen.shape[1] or grid.top + 8 * grid.side > seen.shape[0]:
        return None  # (the window got smaller since)
    # the corners of the squares are free of pieces: light and dark take turns there, but for the last move, which is tinted
    ground = _ground(np, seen, grid)
    parity = np.array([(n // 8 + n) % 2 for n in range(64)])
    means = [np.median(ground[parity == p], 0) for p in (0, 1)]
    nearer = np.abs(ground - means[1]).sum(1) < np.abs(ground - means[0]).sum(1)
    return grid if (nearer == parity).sum() >= 52 and np.abs(means[0] - means[1]).max() > 20 else None


def _part(np, seen, grid: Grid, top: float, bottom: float, left: float, right: float):
    """The same part of each square, given in shares of its side: (64, height, width, 3)."""
    def dots(edge: float, start: float, end: float, step):
        first = int(start * grid.side)
        return (edge + step * grid.side).astype(int)[:, None] + np.arange(first, max(first + 2, int(end * grid.side)))

    n = np.arange(64)
    return seen[dots(grid.top, top, bottom, n // 8)[:, :, None], dots(grid.left, left, right, n % 8)[:, None]]


def _ground(np, seen, grid: Grid):
    """The colour of each square itself, from its four corners."""
    ends = (.10, .22), (.78, .90)
    return np.median(np.concatenate([_part(np, seen, grid, *y, *x).reshape(64, -1, 3) for y in ends for x in ends], 1), 1)


class Look:
    """How the pieces of this board look, learned from a position she knows."""

    def __init__(self, picture, grid: Grid, known: str) -> None:
        """`known`: "." "w" or "b" for each square of the picture, right for all but a few."""
        import numpy as np

        self.np, self.known = np, np.array(list(known))
        self.marks = self._marks(picture, grid)
        self.parity = np.array([(n // 8 + n) % 2 for n in range(64)])
        full, empty = (np.sort(self.marks[some, 0]) for some in (self.known != ".", self.known == "."))
        self.least = max(1, (full[2] + empty[-3]) / 2)  # how much there is in a square with a piece, at least

    def _marks(self, picture, grid: Grid):
        """Of each square: how much of it differs from its own colour, first without its middle, where some sites draw a dot (a piece may go
        there) and then in all, how it differs on average, and the colour of what stands on it, which stays the same when the square is tinted."""
        np = self.np
        seen = np.asarray(picture)[..., :3].astype(np.float32)
        inside = _part(np, seen, grid, .16, .86, .2, .8) - _ground(np, seen, grid)[:, None, None]
        there = np.abs(inside).max(3) > 24
        down, across = (np.linspace(-half, half, size) for half, size in zip((.35, .3), there.shape[1:]))
        ring = down[:, None] ** 2 + across ** 2 > .22 ** 2
        body = _part(np, seen, grid, .45, .82, .34, .66).reshape(64, -1, 3)
        return np.column_stack([300 * there[:, ring].mean(1), 300 * there.mean((1, 2)), inside.mean((1, 2)) / 2, np.median(body, 1)])

    def read(self, picture, grid: Grid) -> tuple[str, list[float], object]:
        """ "." "w" or "b" for each square of the picture: what it is most like among the squares she knows. How sure she is of each, from 0 to
        1. And what she measured, which stays the same as long as nothing on the board moves."""
        np, now = self.np, self._marks(picture, grid)
        full = now[:, 0] / self.least - 1
        far = np.abs(now[:, None, 1:] - self.marks[:, 1:]).sum(2)
        far[(self.parity[:, None] != self.parity) | (self.known == ".")] = np.inf
        three = np.argsort(far, 1)[:, :3]  # one of the known may be wrong
        near = 1 / (np.take_along_axis(far, three, 1) + 9)
        white = (near * np.where(self.known[three] == "w", 1, -1)).sum(1) / near.sum(1)
        said = np.where(full < 0, ".", np.where(white > 0, "w", "b"))
        return "".join(said), np.minimum(1, np.minimum(np.abs(full), np.where(full < 0, 1, np.abs(white)))).tolist(), now


# -- the engine ------------------------------------------------------------------------------------------------


class Silent(Exception):
    """The engine isn't there, or a fresh start didn't help."""


class Engine:
    """Stockfish, as a program of its own. It starts with the first question, and once more should it end or hang over one."""

    def __init__(self, path: Path) -> None:
        self._path, self._process = path, None

    def _ask(self, *lines: str, until: str) -> list[str]:
        for _ in range(2):
            try:
                return self._answer(lines, until)
            except OSError:
                self.close()
        raise Silent

    def _answer(self, lines: tuple[str, ...], until: str) -> list[str]:
        if not self._process:
            self._process = subprocess.Popen([str(self._path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                             bufsize=1, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            lines = "setoption name Threads value 2", *lines
        late, said = threading.Timer(ANSWERS, self._process.kill), []  # reading can't be given up, but it ends when the engine does
        late.daemon = True
        late.start()
        try:
            self._process.stdin.write("\n".join(lines) + "\n")
            self._process.stdin.flush()
            while not (said and said[-1].startswith(until)):
                line = self._process.stdout.readline()
                if not line:
                    raise BrokenPipeError
                said.append(line.strip())
        finally:
            late.cancel()
        return said

    def moves(self, played: list[str]) -> list[str]:
        """All the moves the rules allow now."""
        said = self._ask(f"position startpos moves {' '.join(played)}", "go perft 1", until="Nodes searched")
        return [line.split(":")[0] for line in said if line[:1] in "abcdefgh" and ": " in line]

    def best(self, played: list[str]) -> str:
        return self._ask(f"position startpos moves {' '.join(played)}", f"go movetime {THINKS}", until="bestmove")[-1].split()[1]

    def in_check(self, played: list[str]) -> bool:
        return bool(self._ask(f"position startpos moves {' '.join(played)}", "d", until="Checkers")[-1].partition(":")[2].strip())

    def close(self) -> None:
        if self._process:
            self._process.kill()
            self._process = None


# -- a game ------------------------------------------------------------------------------------------------------


@dataclass
class Game:
    """As far as it has come; she can take it up again when she was interrupted."""
    white: bool = True        # she plays white: it is at the bottom of the board
    played: list[str] = field(default_factory=list)
    look: Look | None = None

    @property
    def board(self) -> str:
        board = START
        for move in self.played:
            board = moved(board, move)
        return board

    def shown(self, board: str) -> str:
        """How it looks in the picture: her own side is at the bottom."""
        return sides(board if self.white else board[::-1])


def begin(picture, grid: Grid) -> Game:
    """A game on this board. She takes it for the starting position, or one move from it; follow() finds out whether that is so."""
    import numpy as np

    seen = np.asarray(picture)[..., :3].astype(np.float32)
    above, below = (np.mean([seen[int(y - .1 * grid.side):int(y + .3 * grid.side), int(x - .15 * grid.side):int(x + .15 * grid.side)].mean()
                             for x, y in map(grid.middle, squares)]) for squares in (range(0, 16), range(48, 64)))
    white = bool(below > above)  # the brighter pieces are white's
    return Game(white, look=Look(picture, grid, sides(START if white else START[::-1])))


def fresh(picture, grid: Grid) -> bool:
    """Whether a game begins here: every piece stands in its place, but for one move. Only such a game can she take over."""
    game = begin(picture, grid)
    return sum(a != b for a, b in zip(game.look.read(picture, grid)[0], game.shown(START))) < 3


def follow(game: Game, engine: Engine, seen: str, sure: list[float], mine: str = "") -> int | None:
    """Take over what was moved: how many moves explain what she sees, or None when none do (yet). `mine`: the move she has just clicked."""
    def off(way: list[str]) -> float:
        board = now
        for move in way:
            board = moved(board, move)
        return sum(how for a, b, how in zip(game.shown(board), seen, sure) if a != b)

    # shortcut: a pawn that gets across is taken for a queen. With a bot that wants a knight, the board stops taking her moves one day,
    # and she says so; to tell them apart she would have to know each piece by its shape
    def ways(played: list[str]) -> list[str]:
        return [move for move in engine.moves(played) if move[4:] in ("", "q")]

    now, first, hers = game.board, ways(game.played), (len(game.played) % 2 == 0) == game.white
    some = [[], *([[mine], *([mine, move] for move in ways([*game.played, mine]))] if mine else () if hers else ([move] for move in first))]
    best = sorted((off(way), way) for way in some)
    # any two positions differ in two squares or more, so one that she misreads is no harm
    if best[0][0] <= 1 and (len(best) < 2 or best[1][0] > best[0][0] + .5):
        way = best[0][1]
    else:  # he moved for her, or the board was covered for a while: any one or two moves then, but nothing misread
        others = [[a] for a in first] + [[a, b] for a in first for b in ways([*game.played, a])]
        exact = {moved(moved(now, way[0]), way[1]) if way[1:] else moved(now, way[0]): way for way in others if off(way) < .5}
        if len(exact) != 1:
            return None
        way = exact.popitem()[1]
    game.played += way
    return len(way)


def play(game: Game, engine: Engine, see, click, check, pause=time.sleep, tell=lambda words: None) -> tuple[bool, str]:
    """Play on until it is over: (whether it is, what there is to say about it). What comes in between she waits out.

    `see()` is the window's picture and where its top left corner is on the screen. `click(x, y, sure)` takes the pointer there, clicks if
    `sure()`, and says whether it did. `check()` comes back when she may go on, and raises when she has to stop. `tell` says what she is at."""
    mine, last = "", None  # the move she has clicked, as long as the board doesn't show it, and where the board was
    picked = ""            # the piece she has picked up and couldn't put down yet
    tried = barred = 0     # how often she clicked it, and how often she couldn't

    def board(before: Grid | None = None) -> tuple:
        """The window's picture, where its corner is, and the board in it, if it is all there."""
        try:
            picture, *corner = see()
        except OSError:  # Windows gives none now and then
            return None, None, None
        return picture, corner, find(picture, before)

    def look(most: float, least: int, away: float = 1.5) -> str:
        """Wait until the board stands still and shows at least so many moves more than she knows of. "" then, else what is the matter: after
        `most` seconds with the board in sight, or `away` seconds without it."""
        nonlocal mine, tried, last
        before, waited, hidden, odd = None, 0.0, 0.0, 0.0
        while True:
            check()
            (picture, _, grid), made, rest = board(), None, .25
            if grid:
                last, rest = grid, .1
                seen, sure, now = game.look.read(picture, grid)
                known = game.board, moved(game.board, mine) if mine else ""
                if seen in map(game.shown, known) or before is not None and abs(now - before).max() < 4:  # nothing slides any more
                    made, rest = follow(game, engine, seen, sure, mine), .25
                    if made:
                        mine, tried = "", 0
                    if made is not None and made >= least:
                        return ""
                before, hidden = now, 0
                waited += rest + .1  # what a look takes
                odd = 0 if made is not None else odd + rest + .1
            else:
                hidden, odd = hidden + rest + .1, 0
            if hidden > away:
                return HIDDEN
            if odd > 20 or waited > most:
                return LOST if made is None else QUIET
            pause(rest)

    def ended(*more: str) -> bool:
        """Whether the game is over after these moves."""
        played = [*game.played, *more]
        return bool(draw(played)) or not engine.moves(played)

    def wait(most: float, least: int) -> str:
        """look(), but a board that is out of sight may take its time. Not when the last move may have ended the game: its result lies there then."""
        trouble = look(most, least, 4 if mine and ended(mine) else 12)
        if trouble == HIDDEN and game.played:  # before the first move it is rather something to press
            hers = [mine] if mine else []
            if ended(*hers) or (hers or least) and any(ended(*hers, move) for move in engine.moves([*game.played, *hers])):
                return OVER
            tell(f"{me()} waits for the board")
            trouble = look(most, least, PATIENCE)
        return trouble

    def press(square: str, piece: str = "") -> bool:
        """Click there. False when she didn't: something has come up over it, or what stood on `piece` has gone already. Without `piece` it is
        the queen she may choose, in a box that hides some of the board."""
        def where():
            picture, corner, grid = board(None if piece else last)
            spot, stands = (_at(s) if game.white else 63 - _at(s) for s in (square, piece or square))
            if grid:
                seen = game.look.read(picture, grid)[0]
                if seen[stands] != "." or seen == game.shown(game.board):  # (no queen yet: the click before got lost)
                    return [a + b for a, b in zip(grid.middle(spot), corner)]

        spot = where()
        return bool(spot) and click(*spot, lambda: (now := where()) and max(abs(a - b) for a, b in zip(now, spot)) < 4)

    try:
        trouble = look(6, 0, PATIENCE if game.played else 6)
        while not trouble and engine.moves(game.played):
            count, drawn = len(game.played), draw(game.played)
            if (count % 2 == 0) != game.white:
                tell(f"{me()} waits for the other side")
                trouble = wait(20 if drawn or not count else PATIENCE, 1)
                continue
            if drawn and not tried:
                look(3, 1)  # when the site ends it here, its result is not to come up under her click
            move = engine.best(game.played)
            move = move[:4] + "q" * bool(move[4:])
            trouble = look(3, 0, 4) if mine[4:] else wait(PATIENCE, 0)
            if trouble in (HIDDEN, OVER) and mine and ended(mine):
                game.played.append(mine)
                trouble = ""
            elif trouble and mine[4:] and tried < 5 and barred * 3 <= PATIENCE:  # the queen is still to be chosen
                done, trouble = press(mine[2:4]), ""
                tried, barred = tried + done, barred + (not done)
                continue
            if trouble or len(game.played) > count:
                continue
            if tried > (4 if count else 1):  # with moves on the board the game has started, so it is worth some more
                trouble = "the board does not take my moves. Maybe the game is not started yet, or it is over"
                continue
            if barred * 3 > PATIENCE:  # so many seconds each of them takes, about
                trouble = HIDDEN
                continue
            tell(f"{me()} plays {move[:2]} to {move[2:4]}")
            done = picked == move[:2] or press(move[:2], move[:2])  # a second click on it would let go of it again
            if done:
                picked = move[:2]
                pause(.12)
                done = press(move[2:4], move[:2])
            if not done:  # another window lies over that square, or he has the mouse
                barred += 1
                look(2, 1)
                continue
            mine, picked, tried, barred = move, "", tried + 1, 0
            if look(1.5, 1):  # a click may get lost, and a pawn that gets across wants another: the queen lies on that square
                press(move[2:4], "" if move[4:] else move[:2])
                look(1.5, 1)
        mate = not trouble and engine.in_check(game.played)
    except Silent:
        trouble = SILENT
    count = (len(game.played) + 1) // 2
    if trouble:
        why = draw(game.played)
        if why:
            return True, f"A draw after {count} moves: {why}."
        return False, f"I made {count} moves, but {trouble}." if count else f"{trouble[0].upper()}{trouble[1:]}."
    if not mate:
        return True, f"Stalemate after {count} moves. A draw, then."
    won = (len(game.played) % 2 == 1) == game.white
    return True, f"Checkmate. I won, in {count} moves." if won else f"Checkmate, and not mine. I lost after {count} moves."
