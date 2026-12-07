# Gen Cards

Pokémon-style **ancestor cards** made straight from your FamilySearch tree.
9 cards to a page, with fronts and backs lined up so you can print them on both sides of the paper and cut them apart.

**Use it now:** https://gen-cards.space.fast/

Each card has:

- **Front:** name, age at death, a portrait photo from FamilySearch (or a line drawing), a short fact under *Information*, the places they lived, number of children, and birth and death years.
- **Back:** their parents, spouse, and the child in your direct line, laid out like a small family tree.

Inspired by the [Ancestor Card Tutorial](https://www.hollybraun.com/2020/08/01/ancestor-card-tutorial.html).

## How it works

1. **Add the bookmark.** Open the Gen Cards page and drag the green **Gen Cards** button to your bookmarks bar.
2. **Use it on FamilySearch.** Sign in at familysearch.org, click the bookmark, type your ancestors' IDs and press **Make cards**. A `…-gen-cards.json` file downloads. The bookmark runs in your own browser with your own sign-in. Nothing is sent anywhere else.
3. **Drop the file onto the Gen Cards page.** Check and edit each card, then download:
   - a **PDF** that alternates fronts and backs (print two-sided, flip on long edge, at 100%)
   - a **zip** with PNG pages and Figma-ready SVGs
   - your **edits** as a `.json` file to keep working later

Every file gets a unique, time-stamped name.

### Where the Information fact comes from

The cards use fixed rules, not AI. Each card takes the first of these it can find:

1. An interesting sentence from the person's FamilySearch **life sketch**
2. **Military service** or **immigration** records
3. **Occupation**
4. A well-known historical event from the year they were **born, married or died**
5. Their **lifetime world population increase**

The page also lists other facts it found, so you can choose a different one. Please double-check facts against FamilySearch before printing.

## What's in this repository

| Folder | What it is |
|---|---|
| `docs/` | The web app: one HTML page plus the bookmark code and two drawings. No build step and no server code. |
| `docs/bookmarklet-source.js` | Readable source of the bookmark. The page serves `bookmarklet.txt`, and inserts its own address when you drag the button. |
| `python/` | A Terminal version that makes the same cards with Python. See [`python/README.md`](python/README.md). |

### Host your own copy with GitHub Pages

In this repository's **Settings → Pages**, choose **Deploy from a branch**, branch `main`, folder **`/docs`**.
The site appears at `https://<your-username>.github.io/<repo-name>/`, and its bookmark points back to that address automatically.

## Notes

- Gen Cards reads FamilySearch through your own signed-in browser session. It is not an official FamilySearch app.
- The no-photo drawings come from public-domain illustrations.
- The Roboto font in `python/assets` is under the SIL Open Font License (`Roboto-OFL.txt`). The web page loads Roboto from Google Fonts.
