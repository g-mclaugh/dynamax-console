export type TypeName = string;
export type Stats = [number, number, number, number, number, number]; // hp atk def spa spd spe

export interface Mon {
  id: string;        // Serebii sprite id, e.g. "026-a" (Alolan Raichu) or "012-gi" (Gigantamax Butterfree)
  slug: string;
  dex: number;
  name: string;
  form: string;      // "", "Alolan", "Galarian", ...
  gmax: boolean;
  types: TypeName[];
  ability: string;
  level: number;
  moves: string[];
  stats: Stats;      // base stats
  weight: number;
  boss: boolean;
  /** can still evolve (so Eviolite works) */
  nfe?: boolean;
  /** set by withItem(): the held item and the changes it makes */
  item?: string;
  mods?: Partial<Record<'atk' | 'def' | 'spa' | 'spd' | 'spe', number>>;
  outMult?: number;
  seMult?: number;
  boostType?: TypeName;
  takenMult?: number;
  /** Life Orb: share of your max HP lost with each attack */
  selfHit?: number;
  resistType?: TypeName;
  noGround?: boolean;
  sash?: boolean;
  lock?: boolean;
  noStatus?: boolean;
  /** Wide Lens: accuracy multiplier */
  accMult?: number;
  /** a one-use Gem: the first move of this type hits harder */
  gemType?: TypeName;
  /** Leppa Berry: 10 PP come back the first time a move runs out */
  leppa?: boolean;
}

export interface Move {
  name: string;
  type: TypeName;
  cat: 'physical' | 'special' | 'status';
  power: number;
  acc: number | null;
  pp: number;
  prio: number;
  target: string;
  effect: string;
  ail?: string;
  ailChance?: number;
  stat?: [string, number][];
  statChance?: number;
  hits?: [number, number];
  drain?: number;
  heal?: number;
  flinch?: number;
  crit?: number;
}

export interface DexData {
  types: TypeName[];
  chart: Record<TypeName, Record<TypeName, number>>;
  rentals: Mon[];
  bosses: Mon[];
  moves: Record<string, Move>;
}

/** How healthy a team member's Pokémon looks on the HP bar. */
export type HpState = 'full' | 'green' | 'yellow' | 'red' | 'fainted';
export const HP_STATES: HpState[] = ['full', 'green', 'yellow', 'red', 'fainted'];
export const HP_FRAC: Record<HpState, number> = { full: 1, green: 0.7, yellow: 0.35, red: 0.12, fainted: 0 };

export interface Member {
  id: string;
  kind: 'me' | 'human' | 'cpu';
  mon: string | null; // Mon.id
  hp: HpState;
  item?: string | null;
  /** PP left for each of the Pokémon's moves, in move order. Missing means full. PP never comes back between fights. */
  pp?: number[] | null;
  /** turns fought with the current Pokémon, used to guess how much PP a teammate has spent */
  turns?: number;
  /** a non-volatile status condition, if any */
  status?: Status | null;
}

/** Non-volatile status conditions. Berries cure them; the boss's shockwave cures its own. */
export type Status = 'brn' | 'par' | 'psn' | 'slp' | 'frz';
export const STATUSES: [Status, string, string][] = [['brn', 'BRN', '#f97316'], ['par', 'PAR', '#eab308'], ['psn', 'PSN', '#a855f7'], ['slp', 'SLP', '#94a3b8'], ['frz', 'FRZ', '#38bdf8']];

/** PokeAPI ids for the regional and other forms among the rentals, so their sprites (normal and shiny) show the right form. */
export const FORM_SPRITE: Record<string, string> = {
  '026-a': '10100', '028-a': '10102', '051-a': '10106', '053-a': '10108', '105-a': '10115', '110-g': '10167', '122-g': '10168',
  '264-g': '10175', '618-g': '10180', '745-m': '10126', '550-b': '10016', '423-e': '423-east'
};
/** The sprite file for a rental or boss (Gigantamax rentals look like the normal form once caught). */
export const spriteFile = (m: { id: string; dex: number }) => `${FORM_SPRITE[m.id] ?? m.dex}.png`;

/** Stat stages (-6 to +6) from setup moves and Max Moves. The boss's shockwave can wipe them. */
export type StageKey = 'atk' | 'def' | 'spa' | 'spd' | 'spe';
export type Stages = Partial<Record<StageKey, number>>;

/**
 * The team's Dynamax meter. One player at a time holds the Dynamax energy, in team order.
 * The meter fills a third per turn; when full, the holder may Dynamax (CPU teammates never do, so it passes on).
 * A Dynamax lasts 3 turns, then the meter empties and the next player starts charging. It carries over between fights.
 */
/**
 * The Dynamax energy: who holds it, how full it is (thirds), and whether that player is Dynamaxed now.
 * `used` lists who has Dynamaxed in this fight: they are skipped until the next fight. CPUs never Dynamax,
 * so after your Dynamax ends the energy only cycles through the other three.
 */
export interface DynamaxMeter { holder: number; meter: number; active: boolean; left: number; used?: number[] }
export const freshMeter = (): DynamaxMeter => ({ holder: 0, meter: 3, active: false, left: 0, used: [] });
/** The next member to hold the energy after `from`, skipping anyone who already Dynamaxed this fight. */
export function passEnergy(from: number, n: number, used: number[] = []): number {
  for (let k = 1; k <= n; k++) { const i = (from + k) % n; if (!used.includes(i)) return i; }
  return (from + 1) % n;
}
export const LIVES = 4;

/** What the next regular opponent is known to be: nothing, just its type, or the exact species. */
export interface NextInfo { mon?: string | null; type?: TypeName | null }

/** What can be waiting on a path between two fights. */
export type RouteEvent = 'berries' | 'scientist' | 'backpacker';
/** One path on offer at a fork: what the next Pokémon is (type or species, if shown) and the encounter on the way, if any. */
export interface RouteOption extends NextInfo { event?: RouteEvent | null; /** fight 2 only: which of the two crossroads after it this path goes into (0 or 1). Every fight-2 path goes through one; `links` then holds that crossroads' fight-3 paths */ xr?: number; /** which paths of the next row this one can lead to (1 to 3); empty = not filled in yet, so any */ links?: number[]; /** `links` was guessed from the paths' positions rather than entered or read, so the page asks you to correct it */ linksGuess?: boolean; /** an encounter on the way to path j of the next row (keyed by j); the boss row counts as path 0 */ linkEvents?: Record<number, RouteEvent | null>; /** a crossroads follows this fight: you make another path choice there instead of going straight to a battle */ cross?: boolean; /** the encounter on the line from this fight to its crossroads (the lines from the crossroads on use `linkEvents`) */ post?: RouteEvent | null }
/** A fork in the route. `chosen` is the index you actually took. */
export interface RouteStage { options: RouteOption[]; chosen: number | null; /** an encounter planned (or met) right after the fight, before choosing a path */ pre?: RouteEvent | null }
/**
 * The four forks of a run: before fight 1 (usually a choice of two types), after fight 1, after fight 2,
 * and after fight 3 (which leads to the boss, so only the encounter on the way matters).
 */
export const FORKS = 4;
/** The lair is always laid out 2 - 4 - 4 - 1: two paths into fight 1, four into fight 2, four into fight 3, and the boss. Each path leads on to 1-3 paths of the next row. */
export const ROW_SIZES = [2, 4, 4, 1];
export const emptyRoute = (): RouteStage[] => Array.from({ length: FORKS }, () => ({ options: [], chosen: null, pre: null }));
/** The fork that leads into fight `battle` (1-4). */
export const forkBefore = (battle: number) => battle - 1;
export const isFilled = (o: RouteOption) => !!(o.mon || o.type || o.event);

/**
 * Pokémon among the rentals whose female looks different from the male (so a shiny is easier to tell apart).
 * Regional and special forms are left out: their sprite is already the form's own.
 */
export const FEMALE_DIFF = new Set([12, 26, 44, 45, 64, 112, 119, 123, 178, 185, 186, 195, 215, 221, 224, 315, 369, 405, 460, 521, 593]);
/** The sprite file for the female look of a rental or boss, or null when male and female look the same. */
export const femaleFile = (m: { id: string; dex: number }) => (!FORM_SPRITE[m.id] && FEMALE_DIFF.has(m.dex) ? `${m.dex}-f.png` : null);
