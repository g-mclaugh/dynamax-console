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
  play. **Send silhouettes & views** shares what it learnt (see below).
- **Room**: share your reads with your party on pokeutilities.com. Each player picks their own player number; a number another
  console is already sharing is refused. Friends without a console can join the room on the site as their player number and still get
  their move, swap, scientist and item advice, the route, the team and the shiny check at the end. **Leave room** frees your number.
- **Damage check** (under the team): what each hit took off the foe's HP bar against what the calc expected, over all your runs
  (`diag/damage_obs.jsonl`). The projection applies what the battle log says about each hit: stat stages on both sides, crits, burns,
  Helping Hand, the foe's screens and the weather (a faint or a cure clears a player's burn and stages). Once 5 hits are measured, the
  fight advice scales its damage by the measured factor. Misses and finishing blows are left out.

## Silhouette progress

The console learns what each Pokémon looks like on the map. These are the ones it has (the console's **Silhouettes progress** panel shows the same, including what your own PC has learnt):

<!-- silhouette-progress:start -->
**192 of 226 Pokémon have at least one silhouette (85%)**, 662 pictures in all. Without one the console can only guess that Pokémon from its type.

| Pictures | Pokémon | |
|---|---|---|
| none | 34 | needed most |
| 1-2 | 78 | one more would help |
| 3-5 | 83 | fine |
| 6+ | 31 | plenty |

**By type** (the lair only names a predicted Pokémon once every Pokémon of that type has a silhouette):

| Type | With silhouette | Still missing |
|---|---|---|
| Dragon | 8 / 8 ✅ | - |
| Ground | 25 / 25 ✅ | - |
| Ice | 14 / 14 ✅ | - |
| Steel | 19 / 19 ✅ | - |
| Dark | 16 / 17  | Galarian Linoone |
| Rock | 15 / 16  | Boldore |
| Bug | 16 / 18  | Butterfree, Orbeetle |
| Fighting | 13 / 15  | Grapploct, Passimian |
| Poison | 16 / 18  | Vileplume, Weezing |
| Electric | 18 / 21  | Lanturn, Luxray, Manectric |
| Fire | 11 / 14  | Charmeleon, Heatmor, Talonflame |
| Ghost | 14 / 17  | Gourgeist, Jellicent, Polteageist |
| Psychic | 19 / 22  | Kadabra, Orbeetle, Swoobat |
| Flying | 15 / 19  | Butterfree, Noctowl, Swoobat, Talonflame |
| Fairy | 13 / 18  | Alcremie, Clefairy, Comfey, Whimsicott, Wigglytuff |
| Grass | 17 / 22  | Bellossom, Cherrim, Gourgeist, Vileplume, Whimsicott |
| Water | 34 / 39  | Jellicent, Lanturn, Pyukumuku, Seaking, Vaporeon |
| Normal | 23 / 30  | Cinccino, Galarian Linoone, Linoone, Noctowl, Persian, Porygon, Wigglytuff |

<details><summary>Missing (34)</summary>

Alcremie, Bellossom, Boldore, Butterfree, Charmeleon, Cherrim, Cinccino, Clefairy, Comfey, Galarian Linoone, Gourgeist, Grapploct, Heatmor, Jellicent, Kadabra, Lanturn, Linoone, Luxray, Manectric, Noctowl, Orbeetle, Passimian, Persian, Polteageist, Porygon, Pyukumuku, Seaking, Swoobat, Talonflame, Vaporeon, Vileplume, Weezing, Whimsicott, Wigglytuff

</details>

<details><summary>Only 1-2 pictures (78)</summary>

Alolan Persian (1), Alolan Raichu (1), Alolan Sandslash (1), Audino (1), Azumarill (1), Boltund (1), Bouffalant (1), Bronzong (1), Ditto (1), Dragonair (1), Drednaw (1), Dugtrio (1), Duraludon (1), Durant (1), Fraxure (1), Frosmoth (1), Haunter (1), Hitmonchan (1), Hitmontop (1), Lairon (1), Lampent (1), Lickitung (1), Lilligant (1), Lopunny (1), Mantine (1), Marowak (1), Miltank (1), Mr. Mime (1), Munchlax (1), Ninjask (1), Octillery (1), Palossand (1), Quagsire (1), Relicanth (1), Ribombee (1), Salazzle (1), Seismitoad (1), Tentacruel (1), Trevenant (1), Wartortle (1), Alolan Marowak (2), Altaria (2), Aurorus (2), Barraskewda (2), Beheeyem (2), Claydol (2), Combusken (2), Cradily (2), Crawdaunt (2), Doublade (2), Dunsparce (2), Eldegoss (2), Exeggutor (2), Exploud (2), Falinks (2), Flygon (2), Garbodor (2), Heliolisk (2), Hitmonlee (2), Jolteon (2), Jynx (2), Klang (2), Lycanroc (2), Magneton (2), Musharna (2), Obstagoon (2), Perrserker (2), Piloswine (2), Pincurchin (2), Politoed (2), Qwilfish (2), Rotom (2), Sandaconda (2), Skarmory (2), Skuntank (2), Tauros (2), Torkoal (2), Tsareena (2)

</details>

<!-- silhouette-progress:end -->

## Sharing your silhouettes

Every console learns silhouettes on its own, and sharing them makes everyone's map guesses better. When you are done playing (or
whenever you like), press **Send silhouettes & views** on the control page: it sends everything your console learnt since the last
send to a review queue on pokeutilities.com. Nothing is sent until you press it. They only join the library after the maintainer has
looked at them, and arrive in the next update.

What is sent: the silhouette pictures your console learnt and the Pokémon names, nothing else from your PC. That includes the spots
you did not fight: at the end of a run each one goes under the library's best guess (or *Unknown*), marked *not fought*, for the
maintainer to confirm or rename, so there is nothing for you to name by hand. Those are never used for matching on your PC.
Offline or server down: nothing is lost, press it again later.
**Export new silhouettes** makes a zip in `exports` instead (and opens a GitHub issue to attach it to) if you prefer to send them by hand.

To save space the console tidies up after itself: once the server has the extra views of a Pokémon it sent, it deletes its own
copies (the named silhouettes it guesses with stay), and it keeps the map screenshots of only your last 10 runs (`bridge\map_frames`).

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
- `web/`: the console page (`control.html`); `core/` is the advice logic shared with the site (`logic.js`, `data.json` the rental/boss data, `src/` the TypeScript advisor that builds `dist/advisor.js` with `npm install` then
  `npm run build`).

### Maintainer: adding shared silhouettes

**Double-click `review.bat`.** It opens a page that downloads the review queue (with the admin token from the `DYNAMAX_ADMIN_TOKEN` environment variable, or, without
one, it asks once for the token in `/opt/poke-utilities/silhouettes/admin-token` on the server and keeps it in `local\admin-token`), shows every new silhouette to
Keep, Reject (wrong or too blurry) or rename (cards marked *not fought* are a console's guess, not a foe that was met; an *Unknown* one needs a
name before it can be kept), and then **Finish review** imports what you kept, takes the reviewed zips off the server queue, refreshes the
progress table below and runs the library self-check. **Commit & push to main** ships it. Close the black window when you are done.

**To check the silhouettes already in the library, double-click `audit.bat`.** It matches every library picture against all the others,
the way the console matches a spot, and shows the suspicious ones first: a picture that looks more like another Pokémon's pictures
than its own species' others, the only picture of its species, or one that other Pokémon's pictures match best. Each card shows the
picture, the real Pokémon it is named as, the closest other Pokémon's picture and the commit that added it. **Remove** a wrong or
too blurry one, or pick the right name, then **Apply** and **Commit & push to main**. A removed picture's sha1 goes into `bridge/silhouettes/rejected.json`,
so a player's own copy of it is never matched with, imported or uploaded again. The first run takes about half a minute; the scores
are cached in `local\audit_cache.npz` after that. **Looks right** marks a picture you checked and found right: it is listed in
`bridge/silhouettes/reviewed.json` (shipped with the next Commit & push, so the mark holds on every PC and through a rename) and no
longer shows under "to check"; the "looks right" filter shows them again, and the bar counts how many suspicious pictures are reviewed.

**How well the matcher names the library:** `python tools/bench_silhouettes.py` takes each picture out in turn and names it with
the rest, the way the console does, and prints the right-first-guess rate of the current matcher next to the older one. The console
lines a spot up by its type label (a Pokémon stands at the same place above its label every time) and compares only the outlines
above it, so the fog around a small Pokémon no longer drowns it; a crop whose label cannot be found falls back to the older,
slide-anywhere matching. Run it after changing `bridge/spots.py`.

On both pages a new name is picked from a list, never typed freely: it holds only the 226 rental Pokémon and starts filtered to
the type printed on the picture (read with the console's OCR and cached in `local\label_cache.json`); type to narrow it, or switch
to "any type". A picture whose name does not have that type is flagged on both pages.

The same steps by hand, e.g. for a zip attached to a GitHub issue:

    .venv\Scripts\python tools\import_silhouettes.py C:\path\to\silhouettes_....zip     # add --dry-run to preview
    .venv\Scripts\python tools\import_silhouettes.py --check                           # how often the library names its own silhouettes right

To get a second look at the names before anything joins the library, review first, then import only what you confirmed:

    .venv\Scripts\python tools\review_silhouettes.py C:\path\to\silhouettes_....zip     # opens a page: Keep or Reject each card, type a name to fix it
    .venv\Scripts\python tools\import_silhouettes.py --decisions decisions.json C:\path\to\silhouettes_....zip

The page shows each silhouette beside a library picture of the Pokémon the player named it, and what the library itself guesses
(cards marked "library disagrees" come first). Every card starts undecided: press **Keep** or **Reject** on each. "Download decisions"
saves `decisions.json`; rejected and undecided pictures are left out.

The import skips pictures the library already has and names it does not know, merges the type labels and rewrites
`bridge/silhouettes/manifest.json` (the list of shipped silhouettes that exports leave out). Then refresh the progress table (`.venv\Scripts\python tools\silhouette_progress.py`) and commit `bridge/silhouettes` with `README.md`.
