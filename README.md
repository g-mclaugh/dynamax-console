# Dynamax Adventures Console

A live advisor for **Dynamax Adventures** (Pokémon Sword & Shield, *The Crown Tundra*). It watches your game through a
capture card and shows, on a page in your browser (or your phone):

- **the draft**: which rental Pokémon to take, graded against the boss you chose
- **the map**: the whole lair read from the opening scroll (types, lines, crossroads, berries, scientists, backpackers),
  the best route to the boss, and a guess at each Pokémon from its silhouette
- **each fight**: the best move every turn, when to Dynamax (or let a teammate do it), PP, HP and hearts left
- **after a fight**: whether to swap for the Pokémon you just caught, the Backpacker's best item, and whether to take the scientist's trade

It reads the screen only. It never presses buttons or touches your Switch.

> Fan project, not affiliated with Nintendo, Game Freak or The Pokémon Company. Pokémon names and images belong to their owners.

---

## What you need

- A **Nintendo Switch** with Pokémon Sword or Shield and *The Crown Tundra*, **set to English** (the console reads English text).
- A **capture card** (any HDMI capture card that OBS can use) between the Switch dock and your TV/monitor.
- A **Windows 10 or 11 PC** (the steps below are for Windows).
- About 1 GB of free disk space.

## Setup (once)

### 1. Install Python (3.11 to 3.14)

The console is written in Python. Any version from **3.11 to 3.14** works. If you already have one of those, skip this step.
Don't use 3.15 yet: the text reader's engine (onnxruntime) has no 3.15 build so far.

1. Go to <https://www.python.org/downloads/windows/> and download the latest **Python 3.14** "Windows installer (64-bit)".
2. Run it. On the first screen tick **"Add python.exe to PATH"** (and keep "Use admin privileges when installing py.exe" ticked),
   then click **Install Now**.

(Or, in a Command Prompt: `winget install -e --id Python.Python.3.14`.)

If you have several versions installed, `setup.bat` picks the newest of 3.14, 3.13, 3.12 and 3.11 by itself.

### 2. Install OBS Studio and show your Switch in it

1. Download and install OBS Studio from <https://obsproject.com/>.
2. In OBS: **Settings > Video**: set *Base (Canvas) Resolution* and *Output (Scaled) Resolution* to **1920x1080**.
3. In **Sources**, click **+ > Video Capture Device**, pick your capture card, and make sure the game fills the whole canvas
   (right-click the source > **Transform > Fit to screen**). No borders, no webcam or overlays on top of the game.
4. Click **Start Virtual Camera** (bottom right, under *Controls*). The console watches this virtual camera.

If your capture card's own software is already showing the game, you can keep using it for viewing: OBS only needs to be open with the
Virtual Camera started.

### 3. Download the console

On this page click the green **Code** button > **Download ZIP**, and unzip it somewhere easy, for example `Documents\dynamax-console`.
(If you use git: `git clone` it instead, then `git pull` to update later.)

### 4. Run setup.bat

Open the unzipped folder and double-click **`setup.bat`**. It makes a private Python environment in a `.venv` folder and installs
what the console needs (a few minutes, about 300 MB). When it says *Setup done*, press a key to close it.

## Every time you play

1. Open OBS and click **Start Virtual Camera**.
2. Double-click **`start.bat`**. A black window opens (leave it open: that is the console running) and your browser opens
   **<http://localhost:8766/>**.
3. Play. The page follows the game by itself: the boss list, the draft, the map, every fight.

**On your phone**: open `http://<your PC's address>:8766/` on the same Wi-Fi (find the address with `ipconfig` in a Command Prompt,
"IPv4 Address"). If Windows asks whether Python may use the network, allow it on **private** networks.

To stop, close the black window (or press Ctrl+C in it).

## Using the console

- **Final boss**: hover a legendary on the boss list and the advice plans against it. **Anything is fine** (or joining a friend's
  lobby) leaves it unknown ("?"): once the map shows the boss's type, the advice plans against every legendary of that type.
  The **? Unknown** button and the boss list on the page let you set it yourself.
- **Lair map**: the route lights up in green. Tap a fight on the map to plan the route through it instead (tap again to undo).
  If two paths had the same type and the console could not tell which one you took, it asks.
- **Players**: names come from the draft. Tap a name to mark a real person or a CPU (the advice is different for each: CPUs never
  Dynamax and take caught Pokémon at random).
- **Silhouettes**: each fight teaches the console what the Pokémon at that spot looks like on the map, so its guesses improve as you
  play. **Name the silhouettes** opens a page to name the ones it could not work out.

## Share your silhouettes (please!)

Every console learns silhouettes on its own. Sharing them makes everyone's map guesses better:

1. On the console, click **Export new silhouettes**. It saves a zip in the `exports` folder (the folder opens by itself) and opens
   a new GitHub issue.
2. Drag the zip into the issue and submit. (A free GitHub account is needed.)

The zip holds only the silhouette pictures your console learnt and their names: nothing else from your PC. The button only sends
what you have not sent before. New silhouettes are checked and added to the library in the next update.

## Something went wrong?

Click **Save diagnostics** (beside *Export new silhouettes*). It saves `exports\diagnostics_<time>.zip`, under 10 MB so it fits
on Discord: the console's log and the pictures of the last map it read. Send that zip with a note of what went wrong.

## Updating

Everything your console learns while you play (silhouettes and their type labels) is kept in the **`local`** folder, which updates never
touch. The library that comes with the console lives in `bridge\silhouettes` and is only ever replaced by updates.

- **Downloaded the ZIP:** download the new ZIP, unzip it into a *new* folder, copy your old **`local`** and **`exports`** folders into it,
  then run `setup.bat` there. (Unzipping over the old folder also works now: `local` is not in the ZIP.)
- **Used `git clone`:** double-click **`update.bat`**. It pulls the new version, keeps your `local` folder, and re-runs the install
  step if needed. If it says something went wrong, send a screenshot of the window.

### If an update ever fails with "would be overwritten" (older versions only)

Older versions saved learnt silhouettes inside `bridge\silhouettes`, where git could clash with them. Once, in a Command Prompt in the
console's folder:

```
xcopy /E /I bridge\silhouettes silhouettes_backup
git stash -u
git pull
xcopy /E /Y silhouettes_backup bridge\silhouettes
```

Start the console once: it moves your learnt silhouettes into `local` by itself. Afterwards delete `silhouettes_backup` and use `update.bat`.

## Something wrong?

| Problem | Fix |
|---|---|
| `setup.bat` says Python was not found | Install Python 3.14 (step 1), ticking "Add python.exe to PATH", then run it again. |
| `setup.bat` says no supported Python | You only have 3.15 (or older than 3.11): install 3.14 next to it (step 1). |
| The page says "last frame ... ago" / nothing updates | OBS must be open with **Start Virtual Camera** clicked *before* `start.bat`. |
| "No OBS camera found" | Click **Start Virtual Camera** in OBS (Controls, bottom right) and close other apps using it (Discord, Zoom, a browser tab). The line "Cameras tried:" above it says what each camera gave: "not the OBS camera (a webcam?)" means OBS was not seen, "black" means OBS shows no picture. If OBS was installed while the console was open, restart the PC once. Still stuck: `start.bat --cam 1` (try 0-4). |
| It watches the wrong camera (your webcam) | Start it with the camera number: open a Command Prompt in the folder and run `start.bat --cam 1` (try 0, 1, 2...). |
| Text is misread | The game must be in English, and the OBS canvas 1920x1080 with the game filling it. |
| The map is not read | It is read from the scroll at the start of a run: keep the console running from the boss list on. |

To report a problem, run `start.bat --record` for a run: it saves frames to `recordings\<time>`. Zip that folder (or the part where it
went wrong) and attach it to an issue, together with `diag\reader2_log.jsonl`.

---

## For developers

- `run2.py`: the console (screen classifier, text reading, run state, web server). `python run2.py --help` lists the options;
  `--replay <folder> --fps 5` plays a recording instead of the camera.
- `v2/`: screen detection (`screens.py`), the map's "group chose this path" glow (`glow.py`), silhouette export (`exporter.py`).
- `bridge/`: the map reader (`lairmap.py` stitches the opening scroll and reads the lines and encounters), the silhouette library
  (`spots.py`, `silhouettes/`).
- `web/`: the console page (`control.html`, `logic.js`) and the advisor (`advisor.js`, built from `src/` with `npm install` then
  `npm run build`). `web/data.json` is the rental/boss data.

### Maintainer: adding shared silhouettes

    .venv\Scripts\python tools\import_silhouettes.py C:\path\to\silhouettes_....zip     # add --dry-run to preview
    .venv\Scripts\python tools\import_silhouettes.py --check                           # how often the library names its own silhouettes right

To get a second look at the names before anything joins the library, review first, then import only what you confirmed:

    .venv\Scripts\python tools\review_silhouettes.py C:\path\to\silhouettes_....zip     # opens a page: click a card to reject it, type a name to fix it
    .venv\Scripts\python tools\import_silhouettes.py --decisions decisions.json C:\path\to\silhouettes_....zip

The page shows each silhouette beside a library picture of the Pokémon the player named it, and what the library itself guesses
(orange cards disagree and come first). "Download decisions" saves `decisions.json`; pictures you did not confirm are left out.

The import skips pictures the library already has and names it does not know, merges the type labels and rewrites
`bridge/silhouettes/manifest.json` (the list of shipped silhouettes that exports leave out). Then commit `bridge/silhouettes`.
