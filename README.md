# GOGOBLAST

[日本語](README_ja.md)

A puzzle game where you pull tangled arrows out one at a time. Built with Python and pygame.

Every cell on the board is covered by an arrow's line. You can only pull out an arrow whose head has nothing in front of it. Pull them out in the right order until the board is empty to clear the level.

## How to play

- Click an arrow to pull it out. Clicking any cell of the arrow, head or body, works the same.
  - If the path from the head straight to the edge of the board is clear, the arrow slides out along its own line.
  - If another arrow is in the way, it won't move. The same goes for an arrow whose own body is in its path.
- Clear the level by pulling out every arrow.
- Pulling the outer arrows first opens up paths for the inner ones. Working out which arrow to pull next is the puzzle.

### Hearts

- Each level starts with 5 hearts (top right).
- **Clicking an arrow that can't move yet costs one heart.**
  - Clicking an arrow that can move, or outside the board, doesn't cost anything.
- At 0 hearts it's **GAME OVER**, and you replay the same level on a new board.
  - Your score goes back to what it was when you started that level.
- Pressing `R` to regenerate the board doesn't refill your hearts.

### Levels and winning

- Boards are square. They start at 5×5 on level 1 and grow by one cell per level, up to 44×44 on level 40.
- Higher levels have more arrows and need you to plan the pulling order further ahead.
- **Clear level 40 to win.** From the win screen you can start a new game from level 1.
- You can jump to any level at any time: press `L` or click **Select Level (L)** at the top, then click a level number. The chosen level starts with full hearts, and your score carries over.

### Score

| Action | Points |
|---|---|
| Pull out an arrow | +100 |
| Clear a level | +500 |

## Controls

| Input | Action |
|---|---|
| Left click (on an arrow) | Pull the arrow out |
| Left click / `SPACE` (after clearing a level) | Next level |
| Left click / `SPACE` (after GAME OVER) | Replay the same level |
| Left click / `SPACE` (after winning) | New game from level 1 |
| `R` | Regenerate the current board (hearts unchanged) |
| `L` / click **Select Level (L)** | Open the level select screen (click a level to play it; `L` / `Esc` to go back) |
| `Esc` | Quit |

## Requirements

- Python 3
- pygame 2.5 or later

## Install and run

```sh
pip install -r requirements.txt
python3 gogoblast.py
```

## How boards are generated

Every board is generated at random. Before a board is used, it is checked to meet all of the following:

- Every cell is covered by an arrow, and no two arrows overlap
- Every arrow has at least one cell of line, pointing the same way as its head, right behind the head
- No arrow points into its own body
- Pulling arrows out in the right order always clears the whole board

The steps are:

1. **Tile the board in rings**
   Split the board into concentric rings, from the outer edge inward. Cut each ring into arrows of varying length, with heads pointing along the ring. In every ring, one arrow is cut to end exactly on a corner.
   - An arrow's path only runs further along its own ring or through outer rings, so pulling from the outside in always clears the board.
2. **Divide sections again and again with long straight arrows and frames**
   Lay straight arrows across the board one at a time, splitting it into smaller and smaller rectangles. Each line runs wall to wall across the rectangle it splits, across its longer side, and the arrows it crosses are cut into the pieces left on either side. Usually (80% of the time) the next line goes into one of the two rectangles the last line just made, so the rectangles nest inside one another many levels deep; once those are narrower than 10 cells, or otherwise, the biggest rectangle is split next. The number of lines grows with the level: 1 + level ÷ 2 (rounded down), so 11 at level 20 and 21 at level 40.
   - Some of them (40% of the time, in sections at least 6 cells each way) are **frames** instead of straight lines: a big arrow that runs round the inside edge of the section, all the way round three sides and most of the fourth, stopping 2–4 cells short of where it began. It curls three quarters of the way round, and the section inside it becomes the next section to divide, so frames end up wrapped round smaller sections, sometimes several deep. The gap always includes the corner just before the frame's tail, so the head's path runs out through the gap rather than into its own tail.
   - A line is kept only if the board can still be fully cleared, reversing stuck arrows if needed; otherwise another position is tried.
   - The later steps never join, cut or shorten these lines and frames, so the board stays divided.
3. **Grow wrapping arrows**
   For arrows that already curve into a U shape or more, join the neighbouring arrow onto the tail when that makes it wrap further. This produces long spirals.
4. **Join arrows**
   Join neighbouring arrows into long, winding ones (more joins on bigger boards). Then L-shaped arrows are grown on their tails into U shapes, and U shapes into spirals, and arrows are curled further as in step 7.
5. **Cut short arrows**
   Snip 2–4 cells off the tail of arrows that don't curl into a U shape, making short arrows. U shapes and spirals are left whole.
6. **Keep some long straight arrows**
   While long straight arrows (dividing lines included) number less than half the long wrapping arrows (U shape or more), cut a straight stretch out of another arrow as a long straight arrow. "Long" means at least a third of the board side (4 cells minimum). Arrows that don't wrap are cut first, so spirals are kept where possible.
7. **Curl more arrows around**
   Arrows that aren't long and straight are bent into U shapes and further: an arrow takes over the end cell of a neighbour lying next to its tail when that makes it curl further (and the two arrows curl more in total), or swallows a whole neighbour that doesn't curl when that turns it into a U shape. Two arrows lying side by side can become a hairpin this way.
8. **Set the share of arrows that can move at the start**
   Arrows that sit on the edge pointing straight out can be pulled right away. Their share is brought to about 25% of all arrows.
   - To add more: flip an arrow whose tail is on the edge, grow an arrow one cell into the edge, or cut a short piece where a line runs from the edge straight inward.
   - To remove some: join it to a neighbour, flip it, or hand its head cell to a neighbour.

In steps 3–8, every change is checked to make sure the board can still be fully cleared. Changes that would make it unsolvable are undone.

Finally, several candidate boards built with the same settings are compared. "Dependency depth" is how many layers of arrows have to be pulled before a given arrow can move. The candidate whose depth is closest to the target for the level is picked, so difficulty rises smoothly from level to level.

## Configuration

Adjust the constants at the top of `gogoblast.py`.

| Constant | Default | Meaning |
|---|---|---|
| `CELL_PX` | 12 | On-screen size of one cell (pixels) |
| `MAX_SIDE` | 44 | Largest board side (cells) |
| `MAX_HEARTS` | 5 | Mistakes allowed per level |
| `FINAL_LEVEL` | 40 | Clearing this level wins the game |
| `FREE_RATIO` | 0.25 | Share of arrows that can be pulled at the start |
| `REMOVE_DURATION` | 0.35 | Seconds for the pull-out animation |
| `COLOR_ARROW` | black | Arrow color |
| `COLOR_SPOT` | green | Color of the dot at each cell center |
| `COLOR_HEART` | red | Heart color |

## Files

| File | Contents |
|---|---|
| `gogoblast.py` | The game (board generation, drawing, input) |
| `requirements.txt` | Dependencies |
| `README_ja.md` | This README in Japanese |
