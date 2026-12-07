# Gen Cards: Terminal version

Makes printable ancestor cards (in the same style as the hand-made Figma ones) from FamilySearch IDs.

- **Front page** (`…-1a.png`) and **back page** (`…-1b.png`) are separate files, 9 cards per page (3 × 3).
- Both are full Letter pages at 300 DPI with the cards **centered**, and the back is mirrored row by row
  (C B A / F E D / I H G), so when you print the back on the reverse side, each back lands behind its front.
- `…-duplex.pdf` holds the same pages in front/back order for printers that print on both sides automatically.
- More than 9 IDs → `…-2a.png` / `…-2b.png`, and so on.

## In the browser (no Terminal, no token)

Gen Cards also works entirely in the browser: https://gen-cards.space.fast/

1. On that page, drag the green **Gen Cards** button to your bookmarks bar (once).
2. Sign in at familysearch.org, click the bookmark, type the IDs, press **Make cards**. A `…-gen-cards.json` file downloads.
3. Drop that file onto the Gen Cards page. Edit any card there, then download the print PDF, or a zip with PNGs and Figma SVGs.

The browser version uses the same card design and fact rules as this program. Its `.json` files can also be opened on the page later to keep editing.

## 1. Install (once)

You need Python 3.9 or newer.

```
pip3 install pillow requests
```

Keep the `assets` folder next to `gen_cards.py` (fonts and the two placeholder drawings live there).

## 2. Get a FamilySearch token

The program reads FamilySearch as **you**, so it needs a sign-in token:

1. Sign in at <https://www.familysearch.org> in Chrome, Edge or Firefox.
2. Press **F12** to open Developer Tools.
3. Chrome/Edge: **Application** tab → **Cookies** → `https://www.familysearch.org`.
   Firefox: **Storage** tab → **Cookies**.
4. Find the cookie named **`fssessionid`** and copy its value.

Either paste it after `--token`, or set it once per terminal session:

```
# Mac / Linux
export FS_TOKEN=paste-it-here
# Windows PowerShell
$env:FS_TOKEN="paste-it-here"
```

The token expires when your FamilySearch session does (usually after an hour or two of inactivity) – just copy a fresh one.
Treat it like a password: don't share it.

## 3. Make cards

```
python3 gen_cards.py KWCB-HZV LZ5T-8MN KWJ1-2AB
```

Output goes to the `cards` folder (change with `--out`).

### File names

Every file gets a unique name, so a new run never replaces an old one. Each name starts with the date and time, then the first names on that page:

```
2026-12-06_182459-john-mary-charles-1a.png      fronts, page 1
2026-12-06_182459-john-mary-charles-1b.png      backs, page 1
2026-12-06_182459-john-mary-charles-duplex.pdf  both sides, for automatic duplex
2026-12-06_182459-john-mary-charles-cards.json  everything it found (editable)
figma/2026-12-06_182459-john-mary-charles-1a.svg
```

If a name is somehow already taken, `-2`, `-3`… is added. Downloaded portraits are kept in `cards/photos`, named by FamilySearch ID.

### Which child goes on the back?

The back shows the ancestor's parents, their spouse, and the child on *your* line. The program picks that child by, in order:

1. `ID:CHILD-ID` — e.g. `KWCB-HZV:KWJ1-2AB` says "on KWCB-HZV's card, show child KWJ1-2AB".
2. `--me YOUR-ID` — it walks your pedigree (8 generations) and picks the right child automatically. **Easiest.**
3. If the child is also in the same batch of IDs, it's used automatically.
4. If the person had only one child, that child.

Otherwise the child line is left blank and the program tells you. The spouse shown is the other parent of that child.

### Useful options

| Option | What it does |
|---|---|
| `--me YOUR-ID` | pick each card's child from your own direct line |
| `--photo ID=file.jpg` | use your own photo for a person (repeatable) |
| `--no-photos` | always use the drawn placeholder |
| `--color` | keep photos in color (default is black & white, like the originals) |
| `--singles` | also save every card front/back as its own image |
| `--paper a4` | A4 paper instead of Letter |
| `--ai` | let Claude write the Information fact (needs `ANTHROPIC_API_KEY`) |

## 4. Check and edit before printing

Everything is saved to the `…-cards.json` file. Each card has an `info` line and an `info_source` saying where it came from
(life sketch, occupation, immigration record, a historical event from their birth/marriage/death year, or world population change).
Open the file in any text editor, change whatever you like (`info`, `name`, `places`, `age`, `child`, `spouse`, `photo`…), then redraw without contacting FamilySearch (tip: type the start of the command, then drag the `.json` file into Terminal to fill in its name). The redraw gets a new time stamp, so your earlier version stays too:

```
python3 gen_cards.py --from-json cards/2026-12-06_182459-john-mary-charles-cards.json
```

To replace the whole place list with your own wording, add `"places_text": "Chester, England > Columbus, Ohio > Iowa"` to a card.

### How the Information line is chosen

Built-in rules, best first:

1. An interesting sentence from the person's **Life Sketch** on FamilySearch.
2. **Military service**, **immigration** / emigration / naturalization.
3. **Occupation(s)**.
4. A well-known historical event from the year they were **born, married or died**.
5. Two big events that happened during their lifetime.
6. **Lifetime world population increase** (always available).

If the best fact only fills one line, a second short fact is added. With `--ai`, Claude writes the fact from the same FamilySearch data instead, and the built-in rules are the fallback. Either way, give the `-cards.json` file a read — the tutorial's advice to have a friend double-check against FamilySearch still applies.

## 5. Edit in Figma (optional)

Each run also writes `…-1a.svg` (fronts) and `…-1b.svg` (backs) in `cards/figma`.
Figma's own `.fig` format can't be written by other programs, but Figma imports SVG as normal editable layers:

1. Open a Figma design file.
2. **Drag the `.svg` file onto the canvas** (or use the main menu → File → Place image).
3. Each card is a group named like *"Olive Ann Ramsey - front"*. Inside it, every piece is a named layer —
   *Name*, *Age*, *Information line 1*, *Locations line 1*, *Photo*, *Divider*, and so on — so you can double-click any text to retype it,
   resize text, or replace the *Photo* fill with another image.

The pages are 600 × 840 px, the same as your template (each card 200 × 280), with the backs already mirrored.
When exporting from Figma for printing, export as PNG at **4x** so it prints sharp, and print at 100%.
With `--singles`, each card also gets its own `.svg` in `single-cards/`.
If you don't want the SVG files, add `--no-svg`.

## 6. Print

- Always print at **100% / Actual size** (not "Fit to page").
- **Manual:** print the `…-1a.png` file, put the sheet back in the printer so the back side prints, print the matching `…-1b.png`.
- **Automatic duplex:** print the `…-duplex.pdf` double-sided, **flip on long edge**.
- Test with one plain sheet first: hold it up to a window to check that the fronts and backs line up.
