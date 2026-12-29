import { basePP, canSleep, displayName, hit, isSpread, maxMoveFor, maxPower, prioBlocked, prioNow, statsAt, typeMult, withStages, DYNAMAX_HP, FOE_HP, multLabel } from './calc';
import { withItem, ITEM_BY_NAME, POOL_NAMES } from './items';
import { HP_FRAC, LIVES, isFilled, type RouteEvent, type RouteOption, type RouteStage, type DexData, type HpState, type Member, type Mon, type Move, type NextInfo, type Stages, type Status, type TypeName } from './types';

/** What the rest of the run looks like from where you stand. */
export interface Plan {
  boss: Mon;
  /** the boss is not known, only these candidates: judge against all of them (boss is just the first) */
  bossAlt?: Mon[];
  /** the next regular opponent, if anything is known about it */
  next?: NextInfo;
  /** true when the next fight is the final boss itself */
  legendNext?: boolean;
  /** teammates besides you, and how many of them are people rather than the CPU */
  allies: number;
  humans: number;
  /** hearts left for the whole run (4 at the start; every faint costs one, and they never come back) */
  hearts?: number;
  /** berries (+50% HP for everyone) come right before the next fight */
  healNext?: boolean;
  /** regular fights still to come after the one in view (the next one included when looking from the After tab); the run is planned as if every fight is won */
  fightsLeft?: number;
}

/** Turns of a typical fight, used to judge whether PP will last. */
export const FIGHT_TURNS = 5;
/** Turns a boss fight can take (the run ends at turn 10): the PP to keep back for it. */
export const BOSS_TURNS = 8;
/** How likely the shockwave is to wipe YOUR side's stat changes before a setup move pays off (estimates: the legendary does it more). It never clears the foe's own stat changes. */
export const WIPE_KEEP = { regular: 0.85, boss: 0.6 };
/** How much of a 0 to 1 HP shortfall counts against a Pokémon, by hearts left: fainting revives at full HP but costs a heart. */
export const hpWeight = (hearts?: number) => (hearts == null ? 0.6 : hearts <= 1 ? 0.9 : hearts === 2 ? 0.75 : hearts === 3 ? 0.6 : 0.5);
/** How much a status condition holds a Pokémon back over the rest of the run (until berries cure it). */
export const STATUS_FACTOR: Record<Status, number> = { brn: 0.85, par: 0.85, psn: 0.9, slp: 0.75, frz: 0.75 };
export const statusFactor = (st?: Status | null) => (st ? STATUS_FACTOR[st] : 1);
/** Moves aimed at a Pressure Pokémon cost 2 PP instead of 1 (moves on yourself or your side are unaffected). */
const SELF_TARGETS = ['user', 'users-field', 'user-and-allies', 'ally', 'user-or-ally', 'entire-field'];
export const ppCostVs = (foe: Mon | null | undefined, mv: Move) => (foe?.ability === 'Pressure' && (!SELF_TARGETS.includes(mv.target) || mv.name === 'Imprison' || mv.name === 'Snatch') ? 2 : 1);
export const hpFactor = (hp: number, hearts?: number) => (hp <= 0 ? 0.1 : 1 - hpWeight(hearts) * (1 - hp));

/** Who a matchup is judged for. `cpu` = a computer teammate: it never Dynamaxes and does not plan support moves. */
export type Ctx = { allies: number; humans: number; cpu?: boolean };

export interface SupportOption { move: string; label: string; k: number; why: string }

/** Moves that take two turns: charge first (Solar Beam, Dive…), or recharge after (Hyper Beam). */
/** Moves that hit first and then make you rest a turn (the rest costs no PP and no move). */
/** Moves that fail unless something is true. In a normal turn they are worth nothing until it is (their Max Move works anyway). */
export function failsNow(n: string, c: { terrain?: string | null; foeStatus?: Status | null; turn?: number; myTypes?: string[]; foeTypes?: string[] }): string | null {
  switch (n) {
    case 'Steel Roller': return c.terrain ? null : 'fails: no terrain on the field';
    case 'Dream Eater': return c.foeStatus === 'slp' ? null : 'fails: the foe is not asleep';
    case 'Belch': return 'fails: you have not eaten a Berry';
    case 'Last Resort': return 'fails until you have used every other move';
    case 'Poltergeist': return 'fails: the foe holds no item';
    case 'Spit Up': case 'Swallow': return 'fails: nothing stockpiled';
    case 'Natural Gift': case 'Fling': return 'fails: no held item';
    case 'Fake Out': case 'First Impression': return (c.turn ?? 1) <= 1 ? null : 'only works on your first turn out';
    case 'Synchronoise': return c.myTypes && c.foeTypes && c.myTypes.some((t) => c.foeTypes!.includes(t)) ? null : 'fails: the foe shares no type with you';
  }
  return null;
}
/** A move used earlier this fight: by you (`mine`) or by a teammate (field effects such as Reflect cover the whole team). */
export interface UsedMove { move: string; turn: number; mine?: boolean }
/** Team-side effects and how many turns they last (the turn they are used counts as the first). */
const SIDE_TURNS: Record<string, number> = { Reflect: 5, 'Light Screen': 5, 'Aurora Veil': 5, Safeguard: 5, Mist: 5, 'Lucky Chant': 5, Tailwind: 4 };
/** Your own moves that do nothing more once they have worked (until you leave the fight). */
const ONCE = new Set(['Focus Energy', 'Ingrain', 'Aqua Ring', 'Leech Seed', 'Perish Song', 'Mean Look', 'Block', 'Spider Web', 'Stealth Rock', 'Spikes', 'Toxic Spikes', 'Sticky Web', 'Imprison', 'Laser Focus']);
const WEATHER_OF: Record<string, string> = { 'Sunny Day': 'sun', 'Rain Dance': 'rain', Sandstorm: 'sand', Hail: 'hail' };
const TERRAIN_OF: Record<string, string> = { 'Electric Terrain': 'electric', 'Grassy Terrain': 'grassy', 'Misty Terrain': 'misty', 'Psychic Terrain': 'psychic' };
/**
 * Why using `n` again this turn does nothing (or fails), given what was used earlier this fight, else null.
 * (Garrett, Dec 16: Future Sight and Reflect were advised turn after turn although only the first use did anything.)
 */
export function noEffectNow(n: string, c: { used?: UsedMove[] | null; turn: number; weather?: string | null; terrain?: string | null }): string | null {
  const used = c.used ?? [];
  const last = (mine: boolean | null) => used.filter((u) => u.move === n && (mine === null || !!u.mine === mine)).reduce((a, u) => Math.max(a, u.turn), -99);
  if (SIDE_TURNS[n]) {
    const t = last(null), left = t + SIDE_TURNS[n] - c.turn;
    if (left > 0) return `already up: ${left} more turn${left === 1 ? '' : 's'}`;
  }
  if (n === 'Future Sight' || n === 'Doom Desire') {
    const t = last(true);
    if (c.turn - t <= 2) return `fails: your ${n} lands at the end of turn ${t + 2}`;
  }
  if (n === 'Trick Room' && c.turn - last(null) < 5) return 'already up: using it again ends it';
  if (n === 'Yawn' && c.turn - last(true) <= 1) return 'fails: the foe is already drowsy';
  if (ONCE.has(n) && last(true) > -99) return 'already used this fight: it does nothing more';
  if (WEATHER_OF[n] && c.weather === WEATHER_OF[n]) return `fails: it is already ${n === 'Sunny Day' ? 'sunny' : n === 'Rain Dance' ? 'raining' : n === 'Hail' ? 'hailing' : 'a sandstorm'}`;
  if (TERRAIN_OF[n] && c.terrain === TERRAIN_OF[n]) return 'fails: that terrain is already up';
  return null;
}
/** What the battle log said about one hit, for the damage log's prediction: stat stages, a crit, a burn, Helping Hand, the foe's screens. */
export interface HitConditions { weather?: string | null; terrain?: string | null; atkStages?: Stages | null; foeStages?: Stages | null; crit?: boolean; burned?: boolean; helped?: boolean; screens?: string[] }
/** Measured-vs-projected damage factors (from the console's damage log): normal attacks and Max Moves. 1 = the calc is right. */
export interface DamageCal { normal?: number; max?: number }
export const RECHARGE = new Set(['Hyper Beam', 'Giga Impact']);
export const TWO_TURN = new Set(['Solar Beam', 'Skull Bash', 'Sky Attack', 'Meteor Beam', 'Hyper Beam', 'Giga Impact', 'Dive', 'Dig', 'Fly', 'Bounce', 'Solar Blade', 'Phantom Force', 'Shadow Force', 'Razor Wind', 'Sky Drop']);
/** Two-turn moves that hide the user on the first turn, so the foe's attack that turn misses. */
/** A Dynamax Adventure fight ends after turn 10: a foe still up blows the whole team out of the den. */
const TURN_LIMIT = 10;
const SEMI_INVULNERABLE = new Set(['Dive', 'Dig', 'Fly', 'Bounce', 'Phantom Force', 'Shadow Force']);
const twoTurnLabel = (n: string) => (['Hyper Beam', 'Giga Impact'].includes(n) ? 'two-turn move: you lose the next turn recharging' : SEMI_INVULNERABLE.has(n) ? 'two-turn move: you hide this turn and hit next turn' : 'two-turn move: charges this turn, hits next turn');
const sigmoid = (x: number) => 100 / (1 + Math.exp(-x));
const mean = (a: number[]) => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : 0);

const hpStat = (m: Mon) => statsAt(m)[0];
/** in sun these fire at once, no charging turn */
const SUN_ONE_TURN = new Set(['Solar Beam', 'Solar Blade']);

export class Advisor {
  private mc = new Map<string, number>();
  private gc = new Map<string, number>();
  private moveMap: Map<string, Move>;
  private byId: Map<string, Mon>;
  readonly pool: Mon[];

  constructor(readonly d: DexData) {
    this.moveMap = new Map(Object.entries(d.moves));
    this.byId = new Map([...d.rentals, ...d.bosses].map((m) => [m.id, m]));
    this.pool = d.rentals;
  }
  /** Ditto copies the foe it faces (types, moves, stats other than HP, ability), so judge it as that. */
  tf(me: Mon, foe: Mon): Mon {
    if (me.ability !== 'Imposter') return me;
    return { ...foe, id: me.id, name: me.name, form: me.form, gmax: false, level: me.level, boss: false, stats: [me.stats[0], ...foe.stats.slice(1)] as Mon['stats'] };
  }
  mon = (id: string | null | undefined) => (id ? this.byId.get(id) : undefined);
  move = (n: string) => this.moveMap.get(n)!;
  damaging(m: Mon) { return m.moves.map(this.move).filter((x) => x && x.cat !== 'status'); }

  // ---------------------------------------------------------------- single moves
  /** How much a damaging move is worth in a normal turn, as a fraction of the foe's HP (accuracy and drawbacks included). */
  attackValue(me: Mon, mv: Move, foe: Mon, asMax = false, now?: { terrain?: string | null; foeStatus?: Status | null; turn?: number; weather?: string | null; beforeFoe?: boolean | null }) {
    const h = hit(this.d, me, mv, foe, { asMax, weather: now?.weather, terrain: now?.terrain });
    let v = h.frac * (asMax ? 1 : Math.min(1, ((mv.acc ?? 100) / 100) * (me.accMult ?? 1)));
    if (!asMax && TWO_TURN.has(mv.name) && !(now?.weather === 'sun' && SUN_ONE_TURN.has(mv.name))) v *= SEMI_INVULNERABLE.has(mv.name) ? 0.65 : 0.55;
    if (!asMax && failsNow(mv.name, { turn: 2, ...now, myTypes: me.types, foeTypes: foe.types })) v = 0;
    if (!asMax && prioBlocked(mv, me, foe, now?.terrain)) v = 0;
    if (!asMax && mv.name === 'Sucker Punch') v *= 0.8;
    // Payback doubles when the foe has moved first, i.e. when you are slower; Revenge/Avalanche only if it hit you (it may target someone else)
    let doubled = false;
    if (!asMax && ['Payback', 'Revenge', 'Avalanche'].includes(mv.name) && !(now?.beforeFoe ?? statsAt(me)[5] >= statsAt(foe)[5])) {
      v *= mv.name === 'Payback' ? 2 : 1.35; doubled = mv.name === 'Payback';
    }
    // hurting yourself: recoil (Double-Edge, Brave Bird: a share of the damage dealt, in HP points) and Life Orb (10% a hit).
    // Max Moves have no recoil. `self` = share of your own max HP lost; each 10% of it costs about 6% of the move's worth.
    let self = 0;
    if (!asMax && h.frac > 0) {
      if ((mv.drain ?? 0) < 0) self += (h.frac * hpStat(foe)) / statsAt(me)[0] * (-(mv.drain as number) / 100);
      if (me.selfHit) self += me.selfHit;
      if (self > 0) v *= 1 - Math.min(0.5, 0.6 * self);
    }
    return { v, h, self, doubled };
  }
  /**
   * What the calc expects one landed hit to take off the foe's HP bar (0 to 1), for the damage log: `moveText` is the move as the
   * battle text names it ("Crunch", "Max Darkness"). A Max Move is matched to the move it came from; null when that is ambiguous.
   */
  predictHit(attId: string, moveText: string, foeId: string, o: HitConditions = {}): { frac: number; move: string; asMax: boolean } | null {
    const a0 = this.mon(attId), f0 = this.mon(foeId);
    if (!a0 || !f0) return null;
    // a critical hit ignores the attacker's drops and the defender's boosts (and the defender's screens)
    const keep = (st: Stages | null | undefined, sign: number) => (st ? Object.fromEntries(Object.entries(st).filter(([, v]) => !o.crit || (v ?? 0) * sign > 0)) as Stages : null);
    const att = withStages(this.tf(a0, f0), keep(o.atkStages, 1)), foe = withStages(f0, keep(o.foeStages, -1));
    const extra = (mv: Move) => {
      let k = o.crit ? 1.5 : 1;
      if (o.burned && mv.cat === 'physical' && att.ability !== 'Guts') k *= 0.5;
      if (o.helped) k *= 1.5;
      const scr = o.screens ?? [];
      if (!o.crit && (scr.includes('veil') || (mv.cat === 'physical' ? scr.includes('reflect') : scr.includes('light')))) k *= 2732 / 4096;   // screens with several foes
      return k;
    };
    const key = moveText.toLowerCase().replace(/[^a-z]/g, '');
    const direct = att.moves.map(this.move).find((mv) => mv && mv.cat !== 'status' && mv.name.toLowerCase().replace(/[^a-z]/g, '') === key);
    if (direct) return { frac: hit(this.d, att, direct, foe, { weather: o.weather, terrain: o.terrain }).frac * extra(direct) / FOE_HP, move: direct.name, asMax: false };
    if (!/^(g-?)?max/.test(moveText.trim().toLowerCase())) return null;
    const outs = this.damaging(att).filter((mv) => maxMoveFor(att, mv).name.toLowerCase().replace(/[^a-z]/g, '') === key)
      .map((mv) => ({ mv, frac: hit(this.d, att, mv, foe, { asMax: true, weather: o.weather, terrain: o.terrain }).frac * extra(mv) / FOE_HP }));
    if (!outs.length || outs.some((x) => Math.abs(x.frac - outs[0].frac) > 0.005)) return null;
    return { frac: outs[0].frac, move: outs[0].mv.name, asMax: true };
  }
  /** Spread moves from the foe that would hit your whole team. */
  foeSpread(foe: Mon) { return this.damaging(foe).filter(isSpread); }

  // ---------------------------------------------------------------- support moves
  supportOptions(me: Mon, foe: Mon | null, c: { allies: number; humans: number; turn?: number; myHp?: number; lowestAllyHp?: number; stages?: Stages; foeStages?: Stages; foeStatus?: Status | null; turnsLeft?: number }): SupportOption[] {
    const out: SupportOption[] = [];
    if (me.noStatus) return out; // Assault Vest
    const turn = c.turn ?? 1, myHp = c.myHp ?? 1, ally = c.lowestAllyHp ?? 1;
    // The foe's shockwave wipes your side's stat changes (not the foe's own, so the drops you put on it stay), so setup is worth less (most of all against the legendary).
    const keep = foe?.boss ? WIPE_KEEP.boss : WIPE_KEEP.regular;
    const wipeNote = foe?.boss ? ' (the boss can wipe stat changes)' : '';
    const up = Math.max(c.stages?.atk ?? 0, c.stages?.spa ?? 0), bulk = Math.max(c.stages?.def ?? 0, c.stages?.spd ?? 0);
    const foeDown = Math.min(c.foeStages?.def ?? 0, c.foeStages?.spd ?? 0);
    const spread = foe ? this.foeSpread(foe).length > 0 : false;
    const physFoe = foe ? this.damaging(foe).filter((m) => m.cat === 'physical').length : 0;
    const specFoe = foe ? this.damaging(foe).filter((m) => m.cat === 'special').length : 0;
    for (const n of me.moves) {
      const m = this.move(n);
      if (!m || m.cat !== 'status') continue;
      const acc = (m.acc ?? 100) / 100;
      const add = (k: number, label: string, why: string) => k > 0.02 && out.push({ move: n, label, k: Math.min(1, k), why });
      const stat = m.stat ?? [];
      const drops = (s: string[]) => stat.some(([x, c]) => s.includes(x) && c < 0);
      const rises = (s: string[]) => stat.some(([x, c]) => s.includes(x) && c > 0);
      switch (n) {
        case 'Wide Guard': add(spread ? 0.5 + 0.15 * c.allies : 0, 'Wide Guard', spread ? 'blocks the foe’s spread attacks for the whole team' : ''); continue;
        case 'Helping Hand': add(c.allies ? 0.3 + 0.1 * c.humans : 0, 'Helping Hand', 'boosts an ally’s next attack by 50%'); continue;
        case 'Follow Me': case 'Rage Powder': add(c.allies ? 0.25 : 0, 'Redirect', 'pulls single-target attacks onto you'); continue;
        case 'Light Screen': add(0.2 + 0.1 * c.allies + (specFoe >= 2 ? 0.15 : 0), 'Light Screen', 'halves special damage to your team'); continue;
        case 'Reflect': add(0.2 + 0.1 * c.allies + (physFoe >= 2 ? 0.15 : 0), 'Reflect', 'halves physical damage to your team'); continue;
        case 'Aurora Veil': add(0.1, 'Aurora Veil', 'needs hail to work'); continue;
        case 'Tailwind': add(0.2 + 0.1 * c.allies, 'Tailwind', 'doubles your team’s Speed'); continue;
        case 'Heal Pulse': case 'Floral Healing': add(c.allies ? 0.6 * (1 - ally) : 0, 'Heal an ally', 'restores half of an ally’s HP'); continue;
        case 'Life Dew': add(0.45 * (1 - Math.min(myHp, ally)), 'Heal the team', 'heals you and your allies a little'); continue;
        case 'Aromatherapy': add(0.1, 'Cure status', 'cures the team’s status conditions'); continue;
        case 'Haze': add(0.1, 'Haze', 'wipes all stat changes'); continue;
        case 'Coaching': add(c.allies ? (0.25 + 0.1 * c.humans) * keep : 0, 'Coaching', 'raises your team’s Attack and Defense' + wipeNote); continue;
        case 'Howl': add((0.2 + 0.1 * c.allies) * keep, 'Howl', 'raises your team’s Attack' + wipeNote); continue;
        case 'Instruct': add(c.humans ? 0.25 : 0, 'Instruct', 'lets an ally attack twice'); continue;
        case 'Taunt': case 'Disable': case 'Torment': case 'Encore': case 'Gastro Acid': add(0, '', ''); continue;
        case 'Endure': case 'Substitute': case 'Magic Coat': add(0.1, 'Defensive', 'a defensive stall'); continue;
        case 'Yawn': if (foe && canSleep(foe)) add(0.5, 'Sleep', 'puts the foe to sleep a turn later'); continue;
        default:
      }
      // a foe that already has a status condition can't get another
      if (c.foeStatus && ['sleep', 'paralysis', 'burn', 'poison'].includes(m.ail ?? '')) continue;
      if (m.ail === 'sleep') { if (foe && !canSleep(foe)) continue; add(0.75 * acc, 'Sleep', `puts the foe to sleep (${Math.round(acc * 100)}% accurate)`); continue; }
      if (m.ail === 'paralysis') { add(0.45 * acc, 'Paralysis', 'paralyzes the foe so it loses turns and speed'); continue; }
      if (m.ail === 'burn') { add(physFoe >= 2 ? 0.45 * acc : 0.25 * acc, 'Burn', 'burns the foe, cutting its physical attacks'); continue; }
      if (m.ail === 'poison') { add(0.3 * acc, 'Poison', 'poisons the foe'); continue; }
      if (m.ail === 'confusion') { add(0.2 * acc, 'Confuse', 'confuses the foe'); continue; }
      if (m.heal && m.target === 'user') { add(0.5 * (1 - myHp) + 0.05, 'Recover', 'heals you'); continue; }
      if (['Recover', 'Milk Drink', 'Synthesis', 'Shore Up', 'Strength Sap', 'Roost', 'Slack Off', 'Soft-Boiled', 'Moonlight', 'Morning Sun', 'Wish'].includes(n)) { add(myHp < 0.5 ? 0.9 * (1 - myHp) + 0.2 : 0.5 * (1 - myHp) + 0.05, 'Recover', 'heals you (a faint costs a heart)'); continue; }
      if (['Aqua Ring', 'Ingrain'].includes(n)) { add(0.2 * (1 - myHp) + 0.05, 'Recover', 'heals a little every turn'); continue; }
      if (m.target === 'selected-pokemon' || m.target === 'all-opponents') {
        if (drops(['defense', 'special-defense', 'def'])) { add(0.45 * acc * (foeDown <= -2 ? 0.3 : 1), 'Lower defense', 'makes the foe take more damage'); continue; }
        if (drops(['attack', 'special-attack'])) { add(0.35 * acc, 'Lower offense', 'makes the foe hit softer'); continue; }
        if (drops(['speed'])) { add(0.1 * acc, 'Lower speed', 'slows the foe'); continue; }
      }
      if (m.target === 'user') {
        const off = rises(['attack', 'special-attack']);
        if (off) {
          // worth it when the fight lasts: a boost of g (x2 for +2) pays (g-1) of an attack on each later turn, and costs this turn's attack.
          // Swords Dance on turn 1 of a 5-turn fight: (2-1) x 4 x 0.85 = 3.4 attacks' worth for the 1 given up.
          const gain = Math.max(0, ...stat.filter(([x, c2]) => ['attack', 'special-attack'].includes(x) && c2 > 0).map(([, c2]) => c2));
          const sm = (st: number) => (st >= 0 ? (2 + st) / 2 : 2 / (2 - st));
          const g = sm(Math.min(6, up + gain)) / sm(up);
          const later = Math.max(0, (c.turnsLeft ?? (turn <= 4 ? 3 : 1)) - 1);
          const k = (g - 1) * later * keep * 0.7;   // x0.7: the team may finish it sooner
          add(Math.min(1.4, k), 'Attack boost', (up >= 2 ? `already +${up}; ` : '') + `raises your offense ×${g.toFixed(1)} for the ~${later} turn${later === 1 ? '' : 's'} left` + wipeNote);
          continue;
        }
        if (rises(['defense', 'special-defense'])) { add(0.3 * keep * (bulk >= 2 ? 0.4 : 1), 'Defense boost', 'raises your Defense' + wipeNote); continue; }
        if (rises(['speed'])) { add(0.15 * keep, 'Speed boost', 'raises your Speed'); continue; }
      }
      if (['Sunny Day', 'Rain Dance', 'Sandstorm', 'Electric Terrain', 'Grassy Terrain', 'Gravity', 'Trick Room', 'Magic Room', 'Wonder Room'].includes(n)) { add(0.1, 'Field', 'changes the field'); continue; }
      add(0.05, 'Utility', m.effect.slice(0, 70));
    }
    return out.sort((a, b) => b.k - a.k);
  }

  // ---------------------------------------------------------------- matchups
  /** How well `me` does against `foe` over a fight, 0 to 100 (50 is even). Offense is a mix of normal and Max Moves; danger is the foe's Max Moves landing on you. */
  matchup(me: Mon, foe: Mon, c: Ctx = { allies: 0, humans: 0 }, pp?: number[] | null): number {
    me = this.tf(me, foe);
    const ppKey = pp ? pp.join(',') : '';
    const key = `${me.id}|${me.item ?? ''}|${foe.id}|${c.allies}|${c.humans}|${c.cpu ? 1 : 0}|${ppKey}`;
    const got = this.mc.get(key);
    if (got !== undefined) return got;
    const off = this.offense(me, foe, pp, !!c.cpu) * (me.lock ? 0.88 : 1);
    const dh = this.damaging(foe).map((mv) => hit(this.d, foe, mv, me, { asMax: true }));
    const dm = dh.map((h) => h.frac);
    let danger = dm.length ? 0.5 * mean(dm) + 0.5 * Math.max(...dm) : 0.3;
    if (me.sash && dm.length && Math.max(...dm) >= 1) danger *= 0.75;
    // Survivability, on top of the damage race: a Pokémon that the foe's best Max Move takes down in two or three hits (or that is
    // hit super effectively by the foe's own type) costs a heart long before it has done its share, whatever its attacks do.
    let surv = 0;
    if (dm.length && !(this.mon(me.id)?.name === 'Ditto')) { // a Ditto copies the foe, so it trades evenly with it
      const worst = Math.max(...dm), tko = 1 / Math.max(worst, 0.05);
      surv = 0.35 * Math.max(0, FIGHT_TURNS - tko);
      if (dh.some((h) => h.mult >= 2 && h.stab)) surv += 0.3;
      if (worst >= 0.4 && statsAt(foe)[5] >= statsAt(me)[5]) surv += 0.15;
      // hitting back as hard as it hits (a mirror match, an even trade) leaves the damage race to decide; the penalty is for being outgunned
      if (off >= 0.8 * worst) surv *= 0.3;
    }
    // a CPU teammate picks its own moves and never Dynamaxes, so it earns no credit for planned support moves
    const sup = c.cpu ? [] : this.supportOptions(me, foe, c);
    const bonus = 0.4 * (sup[0]?.k ?? 0) + 0.15 * (sup[1]?.k ?? 0);
    const faster = statsAt(me)[5] > statsAt(foe)[5] ? 0.1 : 0;
    const score = sigmoid(Math.log2((off + 0.05) / (danger + 0.05)) * 1.1 + faster + bonus - surv);
    this.mc.set(key, score);
    return score;
  }
  /**
   * Damage output over a fight, as a fraction of the foe's HP per turn: a mix of normal moves and Max Moves.
   * With `pp`, turns are spent on the best moves only while they have PP left (Max Moves use the same PP), then on weaker ones, then Struggle.
   */
  offense(me: Mon, foe: Mon, pp?: number[] | null, noMax = false) {
    // Max Moves only count for someone who can Dynamax (CPUs never do)
    const wm = noMax ? 0 : 0.35, wn = 1 - wm;
    const rows = me.moves.map((n, i) => ({ mv: this.move(n), i })).filter((x) => x.mv && x.mv.cat !== 'status').map(({ mv, i }) => {
      const vn = this.attackValue(me, mv, foe).v, vm = this.attackValue(me, mv, foe, true).v;
      // against Pressure each use costs 2 PP, so the same PP buys half as many turns
      return { vn, vm, v: wn * vn + wm * vm, left: pp ? Math.ceil(Math.max(0, pp[i] ?? mv.pp) / ppCostVs(foe, mv)) : Infinity };
    });
    if (!rows.length) return 0;
    if (!pp) return wn * Math.max(...rows.map((r) => r.vn)) + wm * Math.max(...rows.map((r) => r.vm));
    rows.sort((a, b) => b.v - a.v);
    if (me.leppa) { const dry = rows.find((r) => r.left < FIGHT_TURNS); if (dry) dry.left += 10; }
    let turns = FIGHT_TURNS, sum = 0;
    for (const r of rows) { const t = Math.min(turns, r.left); sum += t * r.v; turns -= t; if (!turns) break; }
    sum += turns * 0.02; // Struggle
    // the ideal (every turn on the best move) is the same blend the full-PP path uses
    const ideal = wn * Math.max(...rows.map((r) => r.vn)) + wm * Math.max(...rows.map((r) => r.vm));
    return Math.min(ideal, sum / FIGHT_TURNS);
  }
  /** PP left for each move: the stored list, or full PP. */
  ppOf(m: Mon, pp?: number[] | null) { const b = basePP(m, this.d.moves); return pp ? b.map((x, i) => Math.min(x, Math.max(0, pp[i] ?? x))) : b; }
  /** A rough PP list for a teammate whose moves you can't see: one PP per turn, spread over its attacks. */
  guessPP(m: Mon, turns: number) {
    const b = basePP(m, this.d.moves);
    const atk = m.moves.map((n, i) => (this.move(n)?.cat !== 'status' ? i : -1)).filter((i) => i >= 0);
    if (!turns || !atk.length) return b;
    // people lean on whichever attack is usually best: spend the turns in proportion to that, spilling over once a move runs dry
    const sh = this.bestShare(m);
    const w = atk.map((i) => 0.1 + (sh.get(m.moves[i]) ?? 0));
    const tot = w.reduce((a, x) => a + x, 0);
    const out = b.slice();
    let rest = turns;
    for (let round = 0; round < 3 && rest > 0.5; round++) {
      let spent = 0;
      atk.forEach((i, j) => { const u = Math.min(out[i], (rest * w[j]) / tot); out[i] -= u; spent += u; });
      rest -= spent;
    }
    return out.map((x) => Math.max(0, Math.round(x)));
  }
  /** PP used up by one fight: FIGHT_TURNS turns on the hardest-hitting attacks, best first. */
  spendFight(m: Mon, pp: number[]) {
    const out = pp.slice();
    const order = m.moves.map((n, i) => ({ i, mv: this.move(n) })).filter((x) => x.mv && x.mv.cat !== 'status')
      .map((x) => ({ i: x.i, p: (x.mv.power || 60) * (m.types.includes(x.mv.type) ? 1.5 : 1) * ((x.mv.acc ?? 100) / 100) }))
      .sort((a, b) => b.p - a.p);
    let t = FIGHT_TURNS;
    for (const o of order) { const u = Math.min(t, out[o.i]); out[o.i] -= u; t -= u; if (!t) break; }
    return out;
  }
  private bs = new Map<string, Map<string, number>>();
  /** Which of its attacks is the best one against what a regular fight may bring: the share of possible opponents each move is best against. */
  bestShare(me: Mon): Map<string, number> {
    const key = `${me.id}|${me.item ?? ''}`;
    let got = this.bs.get(key);
    if (got) return got;
    const cnt = new Map<string, number>();
    const mvs = this.damaging(me);
    let tot = 0;
    for (const f of this.pool) {
      if (f.id === me.id) continue;
      let best: string | null = null, bv = 0;
      for (const mv of mvs) { const v = this.attackValue(me, mv, f).v; if (v > bv) { bv = v; best = mv.name; } }
      if (best) { cnt.set(best, (cnt.get(best) ?? 0) + 1); tot++; }
    }
    got = new Map([...cnt].map(([n, c]) => [n, c / Math.max(1, tot)]));
    this.bs.set(key, got);
    return got;
  }
  typePool(t: TypeName) { return this.pool.filter((m) => m.types.includes(t)); }
  matchVsType(me: Mon, t: TypeName, c: Ctx, pp?: number[] | null) {
    const p = this.typePool(t);
    return p.length ? mean(p.map((f) => this.matchup(me, f, c, pp))) : 50;
  }
  private bp = new Map<string, number[]>();
  /**
   * How it does against the legendary, as a percentile of every rental (0-100). Against a boss the plain matchup is close to 0 for
   * almost everyone (the boss has far more HP), so its small differences were swamped by the regular-fight score; ranking against the
   * other rentals keeps a real advantage (Dark vs Ghost) visible.
   */
  bossScore(me: Mon, boss: Mon, c: Ctx, pp?: number[] | null): number {
    const key = `${boss.id}|${c.allies}|${c.humans}|${c.cpu ? 1 : 0}`;
    let pool = this.bp.get(key);
    if (!pool) {
      pool = this.pool.filter((m) => m.id !== boss.id).map((m) => this.matchup(m, boss, c)).sort((a, b) => a - b);
      this.bp.set(key, pool);
    }
    const v = this.matchup(me, boss, c, pp);
    let lo = 0;
    while (lo < pool.length && pool[lo] < v) lo++;
    let hi = lo;
    while (hi < pool.length && pool[hi] <= v) hi++;
    return (100 * (lo + hi) / 2) / Math.max(1, pool.length);
  }
  /** The average over everything it might meet in the three regular fights. */
  generic(me: Mon, c: Ctx = { allies: 0, humans: 0 }): number {
    const key = `${me.id}|${me.item ?? ''}|${c.allies}|${c.humans}|${c.cpu ? 1 : 0}`;
    const got = this.gc.get(key);
    if (got !== undefined) return got;
    const v = mean(this.pool.filter((f) => f.id !== me.id).map((f) => this.matchup(me, f, c)));
    this.gc.set(key, v);
    return v;
  }
  /** Share of possible opponents it is ahead against. */
  ahead(me: Mon, c: Ctx = { allies: 0, humans: 0 }) {
    const p = this.pool.filter((f) => f.id !== me.id);
    return p.filter((f) => this.matchup(me, f, c) >= 55).length / p.length;
  }

  // ---------------------------------------------------------------- planning
  weights(plan: Plan) {
    if (plan.legendNext) return { boss: 1, next: 0, gen: 0 }; // only the legendary is left: nothing else counts
    if (plan.next?.mon) return { boss: 0.35, next: 0.4, gen: 0.25 };
    if (plan.next?.type) return { boss: 0.35, next: 0.25, gen: 0.4 };
    return { boss: 0.4, next: 0, gen: 0.6 };
  }
  /** Overall worth of a Pokémon for what is still to come, scaled by how healthy it is. */
  value(me: Mon, hp: number, plan: Plan, pp?: number[] | null) {
    const c = { allies: plan.allies, humans: plan.humans };
    const w = this.weights(plan);
    let next = 0;
    if (w.next) {
      const nm = this.mon(plan.next?.mon);
      next = nm ? this.matchup(me, nm, c, pp) : plan.next?.type ? this.matchVsType(me, plan.next.type, c) : 0;
    }
    // PP for the boss: what is left after the regular fights still to come
    let bossPP = pp ?? null;
    if (pp && !plan.legendNext) for (let k = 0; k < Math.max(1, plan.fightsLeft ?? 1); k++) bossPP = this.spendFight(me, bossPP!);
    const bl = plan.bossAlt && plan.bossAlt.length > 1 ? plan.bossAlt : [plan.boss];
    const raw = w.boss * mean(bl.map((b) => this.bossScore(me, b, c, bossPP))) + w.next * next + w.gen * this.generic(me, c);
    return raw * hpFactor(hp, plan.hearts);
  }

  /** Rank the Pokémon on offer at the start of the run. */
  rankPicks(ids: string[], plan: Plan) {
    const c = { allies: plan.allies, humans: plan.humans };
    const rows = ids.map((id) => {
      const m = this.mon(id)!;
      return { id, mon: m, value: this.value(m, 1, plan), reasons: this.explain(m, plan), ahead: this.ahead(m, c) };
    });
    return rows.sort((a, b) => b.value - a.value);
  }

  /** Short reasons for a Pokémon's standing against the plan. */
  explain(me: Mon, plan: Plan): string[] {
    const c = { allies: plan.allies, humans: plan.humans };
    if (plan.bossAlt && plan.bossAlt.length > 1) {
      const pct = Math.round(this.ahead(me, c) * 100);
      const n = plan.bossAlt.length;
      const good = plan.bossAlt.filter((b) => this.bossScore(me, b, c) >= 50).length;
      return [`above average against ${good} of the ${n} possible bosses`, pct >= 55 ? `good against about ${pct}% of the den's other foes` : `good against only about ${pct}% of the den's other foes`];
    }
    me = this.tf(me, plan.boss);
    const r: string[] = [];
    const boss = plan.boss;
    let best: { n: string; h: ReturnType<typeof hit> } | null = null;
    for (const mv of this.damaging(me)) {
      const h = hit(this.d, me, mv, boss);
      if (!best || h.frac * ((mv.acc ?? 100) / 100) > best.h.frac * ((this.move(best.n).acc ?? 100) / 100)) best = { n: mv.name, h };
    }
    if (best) {
      if (best.h.immune) r.push(`${best.n} does nothing to ${boss.name} (${best.h.immune})`);
      else if (best.h.mult >= 2) r.push(`${best.n} hits ${boss.name} ${multLabel(best.h.mult)}${best.h.stab ? ' with STAB' : ''}`);
      else if (best.h.mult < 1) r.push(`its best attack on ${boss.name} is resisted`);
      else r.push(`${best.n} is its best answer to ${boss.name}`);
    }
    const bm = this.damaging(boss);
    const weak = bm.filter((mv) => hit(this.d, boss, mv, me, { asMax: true }).mult >= 2);
    const res = bm.filter((mv) => hit(this.d, boss, mv, me, { asMax: true }).mult < 1);
    if (weak.length) r.push(`${weak.map((m) => m.name).join(' and ')} hit${weak.length > 1 ? '' : 's'} it super effectively`);
    else if (res.length) r.push(`it resists ${res.map((m) => m.name).join(' and ')}`);
    const sup = this.supportOptions(me, boss, c);
    if (sup[0] && sup[0].k >= 0.4) r.push(`${sup[0].move}: ${sup[0].why}`);
    const sp = statsAt(me)[5], bs = statsAt(boss)[5];
    if (sp > bs) r.push(`outspeeds ${boss.name}`);
    const pct = Math.round(this.ahead(me, c) * 100);
    r.push(pct >= 55 ? `good against about ${pct}% of the den's other foes` : `good against only about ${pct}% of the den's other foes`);
    return r.slice(0, 4);
  }

  // ---------------------------------------------------------------- swaps: claiming a defeated Pokémon, scientist trades
  /**
   * Compares, for each person on the team, keeping their Pokémon against taking `cand` instead (the caught Pokémon arrives with full HP).
   * `claim` lets one person take the defeated Pokémon; a `scientist` offer is judged for each person on their own.
   */
  adviseSwap(candId: string, team: Member[], plan: Plan, source: 'claim' | 'scientist') {
    const cand = this.mon(candId)!;
    const vc = this.value(cand, 1, plan, this.ppOf(cand));
        const rows = team.filter((m) => m.mon).map((m) => {
      const cur = withItem(this.mon(m.mon)!, m.item);
      const pp = this.memberPP(m);
      const hpNow = m.hp === 'fainted' ? HP_FRAC[m.hp] : plan.healNext ? Math.min(1, HP_FRAC[m.hp] + 0.5) : HP_FRAC[m.hp];   // berries are eaten before the next fight
      const cv = this.value(cur, hpNow, plan, pp) * statusFactor(m.status);
      const why = this.swapWhy(cur, m.hp, cand, plan, pp);
      if (m.status) why.unshift(`their Pokémon has a status condition (${m.status.toUpperCase()})`);
      // at full health and full HP-bar the swap is worth this much: a swap whose gain is only the fresh HP (this is below zero)
      // is not an upgrade, it just heals (Garrett, Dec 16: "Swap to Lickitung, slight upgrade" while it graded weaker than his Weezing)
      const even = vc - this.value(cur, 1, plan, pp) * statusFactor(m.status);
      const hurt = !plan.healNext && (m.hp === 'red' || m.hp === 'fainted' || (m.hp === 'yellow' && (plan.hearts ?? 4) <= 2));
      const gain = vc - cv;
      // The verdict comes from the very numbers the card prints: each one's "this run" percentile (PP-less, full health, whole rental pool).
      // Only a hurt Pokémon, a status condition or nearly empty PP override that, and then the card says so (a line in `why`).
      const pg = this.runPercent(cand, plan) - this.runPercent(this.mon(m.mon)!, plan);
      const lowPP = !!this.ppWarning(cur, pp, plan.boss) && !(plan.bossAlt && plan.bossAlt.length > 1);
      const override = hurt || !!m.status || lowPP;
      const fresh = !override && gain >= 3 && pg < 2;
      if (fresh) why.push(`${displayName(cur)} is ahead at full health: this swap only buys fresh HP`);
      if (override && source === 'claim') why.unshift(hurt ? 'the verdict counts their Pokémon\u2019s low HP, not just the grades' : m.status ? 'the verdict counts their Pokémon\u2019s status condition, not just the grades' : 'the verdict counts their Pokémon\u2019s low PP, not just the grades');
      // the card also shows an "in general" grade: if it points the other way from this run's, say why the verdict follows this run
      if (source === 'claim' && !override) {
        const gd = this.generalPercent(cand, plan) - this.generalPercent(this.mon(m.mon)!, plan);
        if (pg >= 2 && gd <= -5) why.unshift(`${displayName(cand)} is weaker in general but fits this run's boss and route better`);
        else if (pg < 2 && gd >= 5) why.unshift(`${displayName(cand)} is stronger in general, but this run's boss and route favor ${displayName(cur)}`);
      }
      // close call: say what it comes down to, with the card's own numbers
      if (source === 'claim' && !override && pg >= 0 && pg < 3) {
        const gd0 = this.generalPercent(cand, plan) - this.generalPercent(this.mon(m.mon)!, plan);
        why.unshift(`close call: ${displayName(cand)} is ${pg >= 0 ? '+' : ''}${pg} on this run's grade and ${gd0 >= 0 ? '+' : ''}${gd0} in general, so it comes down to whether you trust the known ${displayName(cur)} or the new pick${m.hp === 'green' ? '' : ' (and the fresh HP and PP)'}`);
      }
      // not worth a swap: don't list "matches up better" as if it were a reason to take it
      if (source === 'claim' ? (override ? gain < 3 : pg < 3) : gain < 3) {
        for (let k = 0; k < why.length; k++) {
          if (/ matches up better against /.test(why[k])) why[k] = why[k].replace(' matches up better against ', ' is a little better against ') + ', though not by enough to clearly justify a swap';
        }
      }
      // which foes it does better / worse against (8+ matchup points either way): each possible boss, and the next foe
      const bl2 = plan.bossAlt && plan.bossAlt.length > 1 ? plan.bossAlt : [plan.boss];
      const foes: Mon[] = [...bl2]; const nxt = this.mon(plan.next?.mon); if (nxt && !plan.legendNext) foes.push(nxt);
      const bv: { l: string; d: number }[] = [], wv: { l: string; d: number }[] = [];
      for (const f of foes) {
        const d = this.matchup(cand, f) - this.matchup(this.mon(m.mon)!, f);
        const label = displayName(f) + (f === nxt && !bl2.includes(f) ? ' (next fight)' : '');
        if (d >= 8) bv.push({ l: label, d }); else if (d <= -8) wv.push({ l: label, d });
      }
      // biggest differences first, so a short card still shows what matters
      const betterVs = bv.sort((a, b) => b.d - a.d).map((x) => x.l), worseVs = wv.sort((a, b) => a.d - b.d).map((x) => x.l);
      // one scale for verdict and words: percentile points gained on the card (5+ clear, 2-4 slight, 0-1 even); overrides map the HP/PP gain onto it
      const score = override ? (gain >= 8 ? 5 : gain >= 3 ? 3 : gain > -3 ? 1 : gain > -8 ? -2 : -5) + gain / 1000 : pg;
      // the lists and the ruling can point different ways (the ruling also weighs the den's regular foes and the next fight): say so
      const lineNote = (score >= 3 && worseVs.length > betterVs.length) || (score < 0 && betterVs.length > worseVs.length)
        ? 'The ruling also weighs the den\u2019s regular foes and the next fight, not only these bosses.' : '';
      return { member: m, cur, curValue: cv, newValue: vc, gain, even, fresh, hurt, pg, score, why, betterVs, worseVs, lineNote };
    });
    // Only people can choose; the CPU decides at random
    const key = (r: { gain: number; score: number }) => (source === 'claim' ? r.score : r.gain);
    const eligible = rows.filter((r) => r.member.kind !== 'cpu').sort((a, b) => key(b) - key(a));
    const top = eligible[0];
    // claim: percentile points gained at full health (5+ clear, 2+ slight); scientist: the HP-based gain (8/6 and 3)
    let verdict = !top ? 'none' : source === 'claim' ? (top.score >= 5 ? 'take' : top.score >= 3 ? 'maybe' : top.score >= 0 ? 'close' : 'pass') : top.gain >= 6 ? 'take' : top.gain >= 3 ? 'maybe' : 'pass';
    // The run is planned as if every fight is won, so a bar that is only low because of this fight's damage is not a reason to swap
    // (berries and the next fights' healing cover it): a swap must also be better at full health.
    // ...unless it is badly hurt with few hearts left: then the fresh Pokemon's full HP is what keeps the run alive (Garrett, Dec 13)
    return { cand, rows: rows.sort((a, b) => key(b) - key(a)), eligible, verdict: verdict as 'take' | 'maybe' | 'close' | 'pass' | 'none', top };
  }
  /** the "this run" percentile shown on the card: whole rental pool, full HP, no PP, rounded to a whole number */
  runPercent(mon: Mon, plan: Plan) {
    const all = this.fullHealthPool(plan), v = this.value(mon, 1, plan);
    return Math.round(100 * all.filter((x) => x < v).length / Math.max(1, all.length));
  }
  private gp = new Map<number, number[]>();
  /** the "in general" percentile shown on the card (the den's regular foes, whole rental pool), whole number */
  generalPercent(mon: Mon, plan: Plan) {
    const c = { allies: 3, humans: plan.humans };
    let all = this.gp.get(plan.humans);
    if (!all) { all = this.pool.map((m) => this.generic(m, c)); this.gp.set(plan.humans, all); }
    const v = this.generic(mon, c);
    return Math.round(100 * all.filter((x) => x < v).length / Math.max(1, all.length));
  }
  private fhp = new Map<string, number[]>();
  /** every rental's worth at full health under this exact plan (hearts included): what the card's percentile grades are measured against */
  private fullHealthPool(plan: Plan) {
    const key = `${(plan.bossAlt && plan.bossAlt.length > 1 ? plan.bossAlt : [plan.boss]).map((b) => b.id).join('+')}|${plan.next?.mon ?? ''}|${plan.next?.type ?? ''}|${plan.legendNext ? 1 : 0}|${plan.allies}|${plan.humans}|${plan.hearts ?? ''}|${plan.fightsLeft ?? ''}`;
    let got = this.fhp.get(key);
    if (!got) { got = this.pool.map((m) => this.value(m, 1, plan)); this.fhp.set(key, got); }
    return got;
  }
  private pv = new Map<string, { id: string; v: number }[]>();
  /** Every rental's worth (full HP and PP) for what is still to come, best first. Cached per plan. */
  poolValues(plan: Plan) {
    const key = `${(plan.bossAlt && plan.bossAlt.length > 1 ? plan.bossAlt : [plan.boss]).map((b) => b.id).join('+')}|${plan.next?.mon ?? ''}|${plan.next?.type ?? ''}|${plan.legendNext ? 1 : 0}|${plan.allies}|${plan.humans}`;
    let got = this.pv.get(key);
    if (!got) {
      got = this.pool.map((m) => ({ id: m.id, v: this.value(m, 1, { ...plan, hearts: undefined }) })).sort((a, b) => b.v - a.v);
      this.pv.set(key, got);
    }
    return got;
  }
  /**
   * The scientist trades one Pokémon for a random rental you only see after agreeing, and only one person can trade each time.
   * For each person: how likely a random rental beats what they have now (HP and PP included), and the expected gain.
   */
  adviseScientist(team: Member[], plan: Plan) {
    const pool = this.poolValues(plan);
    const ev = mean(pool.map((p) => p.v));
    const rows = team.filter((m) => m.mon).map((m) => {
      const cur = withItem(this.mon(m.mon)!, m.item);
      const pp = this.memberPP(m);
      const cv = this.value(cur, HP_FRAC[m.hp], plan, pp) * statusFactor(m.status);
      // a random rental arrives with full HP and PP; compare like with like
      const better = pool.filter((p) => p.v > cv).length / pool.length;
      const why: string[] = [];
      if (m.hp === 'red' || m.hp === 'yellow' || m.hp === 'fainted') why.push('their Pokémon is hurt and a trade comes at full HP');
      const ppw = plan.bossAlt && plan.bossAlt.length > 1 ? null : this.ppWarning(cur, pp, plan.boss);
      if (ppw) why.push(ppw);
      if (better < 0.35) why.push(`${displayName(cur)} is already better than most rentals`);
      return { member: m, cur, curValue: cv, better, gain: ev - cv, why };
    });
    const eligible = rows.filter((r) => r.member.kind !== 'cpu').sort((a, b) => b.better - a.better);
    const top = eligible[0];
    const verdict: 'take' | 'maybe' | 'pass' | 'none' = !top ? 'none' : top.better >= 0.6 ? 'take' : top.better >= 0.45 ? 'maybe' : 'pass';
    return { rows: rows.sort((a, b) => b.better - a.better), eligible, top, verdict, ev };
  }
  /** The best rentals for this run, for a glance before the start pick. */
  topRentals(plan: Plan, n = 12) { return this.poolValues(plan).slice(0, n).map((p) => ({ mon: this.mon(p.id)!, v: p.v })); }

  /** PP left for a team member: tracked for you, guessed from turns fought for teammates. */
  memberPP(m: Member) {
    const mon = this.mon(m.mon);
    if (!mon) return [];
    return m.pp ? this.ppOf(mon, m.pp) : m.kind === 'me' ? this.ppOf(mon) : this.guessPP(mon, m.turns ?? 0);
  }
  /** Short note on a Pokémon's PP if its best attack against the boss is running low. */
  ppWarning(mon: Mon, pp: number[], boss: Mon): string | null {
    const best = mon.moves.map((n, i) => ({ n, i, mv: this.move(n) })).filter((x) => x.mv && x.mv.cat !== 'status')
      .map((x) => ({ ...x, v: this.attackValue(mon, x.mv, boss).v })).sort((a, b) => b.v - a.v)[0];
    if (!best) return null;
    const left = pp[best.i];
    return left <= 3 ? `${best.n} has only ${left} PP left for ${boss.name}` : null;
  }
  private swapWhy(cur: Mon, hp: HpState, cand: Mon, plan: Plan, pp?: number[]): string[] {
    const w: string[] = [];
    if (hp === 'fainted') w.push('their Pokémon has fainted');
    else if (plan.healNext) w.push('berries right after this fight restore 50% HP, so HP is not a reason to swap');
    else if (hp === 'red') w.push('their Pokémon is nearly out of HP');
    else if (hp === 'yellow') w.push('their Pokémon is hurt');
    const ppw = pp && pp.length && !(plan.bossAlt && plan.bossAlt.length > 1) ? this.ppWarning(cur, pp, plan.boss) : null;
    if (ppw) w.push(ppw + ' (a new Pokémon comes with full PP)');
    const bl = plan.bossAlt && plan.bossAlt.length > 1 ? plan.bossAlt : [plan.boss];
    const a = mean(bl.map((x) => this.matchup(cand, x))), b = mean(bl.map((x) => this.matchup(cur, x)));
    const bn = bl.length > 1 ? 'the possible bosses overall' : plan.boss.name;
    if (a - b >= 8) w.push(`${displayName(cand)} matches up better against ${bn}`);
    else if (b - a >= 8) w.push(`${displayName(cur)} is the stronger pick against ${bn}${plan.healNext ? '' : ' at full health, so this swap is only for the fresh HP'}`);
    const nm = this.mon(plan.next?.mon);
    if (nm && !plan.legendNext) {
      const x = this.matchup(cand, nm), y = this.matchup(cur, nm);
      if (x - y >= 8) w.push(`it does better against the next foe (${displayName(nm)})`);
      else if (y - x >= 8) w.push(`it does worse against the next foe (${displayName(nm)})`);
    }
    return w;
  }

  // ---------------------------------------------------------------- one battle
  adviseBattle(i: {
    me: Mon; hp: HpState; foe: Mon; turn: number;
    dyn: 'available' | 'active' | 'unavailable'; dynTurn?: number;
    allies: number; humans: number; lowestAllyHp?: number;
    /** PP left per move (missing = full) */
    pp?: number[] | null;
    /** hearts left for the run */
    hearts?: number;
    stages?: Stages; foeStages?: Stages;
    /** turns until you get the Dynamax energy (1 = next turn); missing = not soon */
    dmaxIn?: number | null;
    /** you already Dynamaxed this fight, so the energy will not come back to you until the next one */
    dmaxUsed?: boolean;
    /** who holds the Dynamax energy now, when it isn't you */
    holder?: string;
    /** the final boss still to come, so PP can be saved for it */
    boss?: Mon | null;
    /** regular fights still to come after this one (the run is planned as if all are won): PP is kept for them too */
    fightsLeft?: number;
    /** status conditions on you and on the foe */
    status?: Status | null; foeStatus?: Status | null; foeHp?: number | null;
    /** terrain on the field (Max Lightning, Overgrowth, Starfall, Mindstorm set one): Steel Roller needs it */
    terrain?: string | null;
    /** weather on the field: sun or rain change fire and water damage (Torkoal's Drought, Max Flare/Geyser) */
    weather?: string | null;
    /** the foe acts twice this turn */
    twice?: boolean;
    /** turns the foe should still take to go down at the pace seen so far this fight (foe HP bar per turn), when known */
    paceTurns?: number | null;
    /** a two-turn move in progress (index into your moves) */
    pending?: { k: number; kind: 'finish' | 'recharge' } | null;
    /** moves used earlier this fight (yours and the team's), so a screen that is still up or a Future Sight on its way is not advised again */
    used?: UsedMove[] | null;
    /** how far the calc's damage is off, measured on earlier hits (the console's damage log) */
    cal?: DamageCal | null;
    /** you move before the foe this turn: the console's turn order (stages, paralysis, Tailwind, Trick Room, Speed abilities);
     *  missing = plain Speed */
    beforeFoe?: boolean | null;
  }) {
    const foe = withStages(i.foe, i.foeStages);
    const me = withStages(this.tf(i.me, i.foe), i.stages);
    const hpF = Math.max(HP_FRAC[i.hp], 0.05);
    const maxed = i.dyn === 'active';
    const hpNow = hpF;
    const hearts = i.hearts ?? LIVES;
    const pp = this.ppOf(i.me, i.pp);
    const ppMax = basePP(i.me, this.d.moves);
    // about how many more turns the fight lasts: the foe's HP over the team's damage a turn. Calibrated on the logged runs:
    // regular fights last ~3 turns, the boss 4-7 (the team does about 1.4x your best hit a turn, misses and weak CPUs included)
    // the damage log's measured factors (normal hits and Max Moves): scale what the calc predicts
    const calN = Math.min(1.6, Math.max(0.6, i.cal?.normal ?? 1)), calM = Math.min(1.6, Math.max(0.6, i.cal?.max ?? 1));
    const myBest = Math.max(0.02, ...this.damaging(me).map((mv) => this.attackValue(me, mv, foe, false, { weather: i.weather, terrain: i.terrain }).v * calN));
    const turnsLeft = Math.max(1, Math.min(10, Math.ceil((i.foeHp ?? 1) / (myBest * 1.4))));
    // The 10-turn limit: a foe still up after turn 10 blows the whole team out, whatever hearts are left (Garrett, Dec 12: Tapu
    // Fini outlasted 10 turns). When the pace seen so far (else the estimate) needs more turns than remain, it is a damage race.
    const remaining = Math.max(1, TURN_LIMIT + 1 - Math.max(1, i.turn));
    const needTurns = i.paceTurns != null ? i.paceTurns : i.foeHp != null ? turnsLeft : null;
    const race = i.turn >= 3 && needTurns != null && needTurns > remaining;   // the first turns' pace says little
    const close = !race && needTurns != null && needTurns > remaining - 2 && i.turn >= 4;
    const sup = this.supportOptions(me, foe, { allies: i.allies, humans: i.humans, turn: i.turn, myHp: hpF, lowestAllyHp: i.lowestAllyHp, stages: i.stages, foeStages: i.foeStages, foeStatus: i.foeStatus, turnsLeft });
    const supBy = new Map(sup.map((s) => [s.move, s]));
    const idx = new Map(me.moves.map((n, k) => [n, k]));
    const left = (n: string) => (i.me.ability === 'Imposter' ? 5 : pp[idx.get(n) ?? -1] ?? 0);
    const pressure = foe.ability === 'Pressure';
    // your own status: paralysis loses a quarter of your turns, a burn halves physical damage
    const mySt = (cat: string) => (i.status === 'par' ? 0.75 : i.status === 'brn' && cat === 'physical' ? 0.5 : 1);
    const attacks = this.damaging(me).map((mv) => {
      const n0 = this.attackValue(me, mv, foe, false, { terrain: i.terrain, foeStatus: i.foeStatus, turn: i.turn, weather: i.weather, beforeFoe: i.beforeFoe });
      const mx0 = this.attackValue(me, mv, foe, true, { weather: i.weather, terrain: i.terrain });
      const n = { ...n0, v: n0.v * calN }, mx = { ...mx0, v: mx0.v * calM };
      // a move that would do nothing now (Future Sight already on its way) is not a usable attack this turn
      const gone = !maxed && noEffectNow(mv.name, { used: i.used, turn: i.turn, weather: i.weather, terrain: i.terrain });
      if (gone) n.v = 0;
      return { mv, n, mx };
    });
    const usable = attacks.filter((a) => left(a.mv.name) > 0);
    const bestN = Math.max(0.0001, ...usable.map((a) => a.n.v));
    const bestM = Math.max(0.0001, ...usable.map((a) => a.mx.v));
    // the foe's own status: a burn halves its physical hits, paralysis costs it turns, sleep or freeze stops it until it wakes or the shockwave cures it
    const foeSt = (cat: string) => (i.foeStatus === 'brn' && cat === 'physical' ? 0.5 : i.foeStatus === 'par' ? 0.75 : i.foeStatus === 'slp' || i.foeStatus === 'frz' ? 0.3 : 1);
    const threats = this.damaging(i.foe).map((mv) => {
      const h = hit(this.d, foe, mv, me, { asMax: true, defHpMult: maxed ? DYNAMAX_HP : 1, weather: i.weather, terrain: i.terrain });
      const f = h.frac * foeSt(mv.cat);
      return { move: mv.name, type: mv.type, spread: isSpread(mv), mult: h.mult, ofCurrent: f / hpNow, ko: f >= hpNow, immune: h.immune, note: h.note };
    }).sort((a, b) => b.ofCurrent - a.ofCurrent);
    // acting twice, the worst case is its two strongest attacks in one turn
    const worst = i.twice ? (threats[0]?.ofCurrent ?? 0) + (threats[1]?.ofCurrent ?? threats[0]?.ofCurrent ?? 0) : threats[0]?.ofCurrent ?? 0;
    // A faint revives at full HP next turn but costs one of the run's hearts; with few left, staying up matters much more.
    // Max Guard protects only the Pokémon that uses it: a spread move hits you either way, but a single-target move only comes at
    // you some of the time (it picks among your team), so the chance the worst hit is aimed at you scales what the guard saves.
    const nTeam = 1 + Math.max(0, i.allies);
    const aimed = (t: { spread: boolean }) => (t.spread ? 1 : 1 / nTeam);
    const koAim = Math.max(0, ...threats.filter((t) => t.ko).map(aimed));
    const guardScale = worst >= 1 ? Math.max(koAim, 0.35) : Math.max(0.35, Math.max(0, ...threats.map(aimed)));
    const guardNeed = guardScale * (worst >= 1 ? (hearts <= 1 ? 1.3 : hearts === 2 ? 1 : 0.9) : worst >= 0.6 ? 0.4 : 0.1);

    // the attack that matters most against the boss, so its PP can be kept for that fight
    const bossBest = i.boss && !foe.boss ? this.damaging(i.me).map((mv) => ({ n: mv.name, v: this.attackValue(i.me, mv, i.boss!).v })).sort((a, b) => b.v - a.v)[0] : null;
    // PP wanted for that move in the boss fight: never more than the move can hold (max PP, e.g. 10 for Dazzling Gleam)
    // PP wanted for every move over the rest of the run: the boss fight, plus the regular fights still to come (each spends about FIGHT_TURNS on whichever move is usually best)
    const later = i.boss && !foe.boss ? Math.max(0, i.fightsLeft ?? 0) : 0;
    const share = later > 0 ? this.bestShare(i.me) : new Map<string, number>();
    const needOf = (n: string) => {
      const cap = ppMax[idx.get(n) ?? 0] ?? this.move(n).pp;
      const boss = bossBest && i.boss && bossBest.n === n ? BOSS_TURNS * ppCostVs(i.boss, this.move(n)) : 0;
      return Math.min(cap, boss + later * FIGHT_TURNS * (share.get(n) ?? 0));
    };
    const bossNeed = bossBest ? needOf(bossBest.n) : 0;

    type Row = {
      move: string; type: string; cat: string; power: number; label: string; kind?: string; maxName?: string; maxText?: string;
      score: number; mult?: number; tags: string[]; support?: string; pick?: boolean; pp: number; ppMax: number; out?: boolean;
      /** expected damage of one use as a share of the foe's HP bar (the foe is Dynamaxed: see FOE_HP) */
      dmg?: number;
      /** the move whose PP this row spends (a Max Move draws on the move it replaced) */
      ppFrom: string;
    };
    const rows: Row[] = me.moves.map((n) => {
      const mv = this.move(n);
      const tags: string[] = [];
      const k = idx.get(n) ?? 0;
      const base = { pp: left(n), ppMax: ppMax[k] ?? mv.pp, ppFrom: n };
      if (base.pp <= 0) return { move: n, type: mv.type, cat: mv.cat, power: mv.power, label: n, score: 0, tags: ['no PP left'], out: true, ...base };
      if (mv.cat === 'status') {
        if (maxed) {
          return { move: n, type: mv.type, cat: 'status', power: 0, label: 'Max Guard', score: guardNeed * bestM, tags: ['blocks attacks this turn'], support: worst >= 1 ? (hearts <= 1 ? 'blocks the hit that would knock you out, and you are on your last heart' : 'blocks the hit that would knock you out') : 'blocks attacks aimed at you this turn (your allies are not covered)', ...base };
        }
        const s = supBy.get(n);
        let sc = (s?.k ?? 0.03) * bestN;
        const done = noEffectNow(n, { used: i.used, turn: i.turn, weather: i.weather, terrain: i.terrain });
        if (done) return { move: n, type: mv.type, cat: 'status', power: 0, label: n, kind: s?.label ?? 'Status', score: 0, tags: [done], support: done, ...base };
        if (['Protect', 'Detect', 'Endure', 'King’s Shield', 'Spiky Shield', 'Baneful Bunker'].includes(n) && worst >= 1 && hearts <= 2) sc = Math.max(sc, (hearts <= 1 ? 0.9 : 0.5) * bestN);
        if (race && n !== 'Helping Hand') { sc *= 0.3; tags.unshift('no time: the 10-turn limit'); }
        // the row is named by the move itself (Iron Defense), the kind of help it gives (Bulk up) goes in its tag line
        if (s?.label) tags.push(s.label);
        return { move: n, type: mv.type, cat: 'status', power: 0, label: n, kind: s?.label ?? 'Status', score: sc, tags, support: s?.why || mv.effect.slice(0, 80), ...base };
      }
      const a = attacks.find((x) => x.mv.name === n)!;
      const src = maxed ? a.mx : a.n;
      const mm = maxMoveFor(me, mv);
      let score = src.v * mySt(mv.cat);
      if (pressure) tags.push('Pressure: 2 PP a use');
      if (src.h.immune) tags.push(`immune: ${src.h.immune}`);
      else if (src.h.mult === 0) tags.push('no effect');
      else if (src.h.mult >= 2) tags.push(`super effective ${multLabel(src.h.mult)}`);
      else if (src.h.mult < 1) tags.push(`resisted ${multLabel(src.h.mult)}`);
      if (src.h.stab) tags.push('STAB');
      if (!maxed && src.doubled) tags.push('power doubled: the foe moves first');
      if (!maxed && src.self >= 0.02) {
        const pct = Math.round(src.self * 100);
        if (src.self >= hpNow * 0.98) { score *= 0.5; tags.unshift(`recoil (~${pct}% of your HP) could knock you out`); }
        else tags.push(`you lose ~${pct}% HP`);
      }
      const fail = maxed ? null : failsNow(n, { terrain: i.terrain, foeStatus: i.foeStatus, turn: i.turn, myTypes: me.types, foeTypes: foe.types }) || noEffectNow(n, { used: i.used, turn: i.turn, weather: i.weather, terrain: i.terrain })
        || (!maxed && prioBlocked(mv, me, foe, i.terrain) ? 'fails: Psychic Terrain blocks priority moves' : null);
      if (fail) { score = 0; tags.unshift(fail); }
      if (mv.target === 'all-other-pokemon') tags.push('also hits your allies');
      else if (isSpread(mv)) tags.push('hits all foes');
      if (!maxed && i.weather && src.h.note.some((t) => /^(sun|rain):/.test(t))) tags.push(src.h.note.find((t) => /^(sun|rain):/.test(t))!);
      for (const t of src.h.note) if (/Terrain:/.test(t)) tags.push(t);
      // priority (Quick Attack, Sucker Punch, Aqua Jet...): it moves before the foe. Worth more when that hit finishes the foe,
      // or when the foe could knock you out first. Max Moves lose it.
      if (!maxed && prioNow(mv, me, i.terrain) > 0 && score > 0) {
        const myDmg = src.v / FOE_HP;
        if (i.foeHp != null && i.foeHp <= myDmg * 1.1) { score = Math.max(score * 1.3, bestN * 1.05); tags.unshift('priority: finishes it before it moves'); }   // any finishing hit will do: the one that lands first wins
        else if (worst >= 1 && !(i.beforeFoe ?? statsAt(me)[5] >= statsAt(foe)[5])) { score *= 1.15; tags.push('priority: hits before it can knock you out'); }
        else tags.push('priority');
      }
      if (TWO_TURN.has(n) && !maxed && !(i.weather === 'sun' && SUN_ONE_TURN.has(n))) {
        // one hit for two turns (charging, hiding under water/underground, or resting after): about half the damage a turn.
        // Hiding dodges the foe's attack that turn, which is worth a little back.
        score *= SEMI_INVULNERABLE.has(n) ? 0.6 : 0.5;
        // the energy arrives next turn: a two-turn move started now would block the Dynamax, so it is never the pick
        if (i.dmaxIn === 1) { score = 0; tags.unshift('don’t start it: you get Dynamax next turn'); }
        tags.push(twoTurnLabel(n));
      }
      if (mv.acc && mv.acc < 100 && !maxed) tags.push(`${Math.min(100, Math.round(mv.acc * (me.accMult ?? 1)))}% accurate`);
      const need = i.boss && !foe.boss && !race ? needOf(n) : 0;   // in a race, losing this fight ends the run: spend PP now
      if (need > 0 && base.pp <= need && !(bossBest && bossBest.n === n)) {
        // a move that is the usual best in the fights still to come: keep some for them if a nearly as good move is free
        const alt = usable.filter((x) => x.mv.name !== n).map((x) => (maxed ? x.mx.v : x.n.v));
        if (alt.length && Math.max(...alt) >= 0.8 * score) { score *= 0.85; tags.push(`save PP for the next fights (${base.pp} left)`); }
      }
      if (bossBest && bossBest.n === n && base.pp <= bossNeed && !race) {
        const alt = usable.filter((x) => x.mv.name !== n).map((x) => (maxed ? x.mx.v : x.n.v));
        if (alt.length && Math.max(...alt) >= 0.7 * score) { score *= 0.75; tags.push(`save PP for ${i.boss!.name} (${base.pp} left)`); }
      }
      return { move: n, type: mv.type, cat: mv.cat, power: mv.power, label: n, maxName: mm.name, maxText: mm.text, score, mult: src.h.mult, dmg: fail ? 0 : (src.v * mySt(mv.cat)) / FOE_HP, tags, ...base };
    });
    // a charge move started last turn finishes now, free of PP; after Hyper Beam you rest
    const pend = i.pending && !maxed ? i.pending : null;
    // Dynamaxed, two of your moves can turn into the same Max Move (every status move is Max Guard; two Grass moves are both Max
    // Overgrowth). Say why one is chosen over the other: the stronger base move makes the stronger Max Move; with the same power,
    // spend the PP you can spare (more left, and not the move kept for the boss).
    if (maxed) {
      const groups = new Map<string, Row[]>();
      for (const r of rows) if (!r.out) { const k = r.cat === 'status' ? 'Max Guard' : r.maxName ?? r.move; groups.set(k, [...(groups.get(k) ?? []), r]); }
      for (const [name, g] of groups) {
        if (g.length < 2) continue;
        const spare = (r: Row) => r.pp - (bossBest && r.move === bossBest.n ? bossNeed : 0);
        const same = (a: Row, b: Row) => Math.abs(a.score - b.score) <= 0.02 * Math.max(a.score, b.score, 1e-6);
        g.sort((a, b) => (same(a, b) ? spare(b) - spare(a) : b.score - a.score));
        const best = g[0];
        for (const r of g.slice(1)) {
          if (same(best, r)) r.score = Math.min(r.score, best.score * 0.995);    // equal Max Moves: the PP decides
          // short: the row already reads "Max Overgrowth (Energy Ball)", so the reason names only the other move
          const why = r.cat === 'status' || same(best, r)
            ? (spare(best) > spare(r) ? `${best.move}'s has more PP to spare (${spare(best)} vs ${spare(r)})` : `same as ${best.move}'s: either works`)
            : (best.dmg ?? 0) > (r.dmg ?? 0) * 1.02
              ? `${best.move}'s is stronger (${best.power} vs ${r.power} power)`
              : `${best.move}'s is better (${r.tags.find((t) => t.startsWith('save PP')) ?? 'its PP matters less'})`;
          r.tags.unshift(why);
        }
        best.tags.push(`${name} from ${best.move} rather than ${g.slice(1).map((r) => r.move).join(', ')}`);
      }
    }
    if (pend?.kind === 'finish' && rows[pend.k]) { rows[pend.k].tags.unshift('finishes now: no PP'); rows[pend.k].score = Math.max(...rows.map((r) => r.score), 0.0001) * 2; }
    if (pend?.kind === 'recharge' && rows[pend.k]) rows[pend.k].tags.unshift('you must rest this turn');
    const top = rows.filter((r) => !r.out).sort((a, b) => b.score - a.score)[0];
    if (top && pend?.kind !== 'recharge') top.pick = true;
    const scale = Math.max(...rows.map((r) => r.score), 0.0001);
    rows.forEach((r) => (r.score = r.score / scale));

    // Dynamax
    let dyn: { call: 'now' | 'first' | 'hold' | 'na' | 'using' | 'soon' | 'skip'; text: string };
    const maxBest = usable.slice().sort((a, b) => b.mx.v - a.mx.v)[0];
    const maxMv = maxBest && maxMoveFor(me, maxBest.mv);
    const ratio = bestM / bestN;
    const early = sup.find((s) => ['Sleep', 'Wide Guard'].includes(s.label) && s.k >= 0.5);
    if (i.dyn === 'unavailable') {
      if (i.dmaxIn === 1) dyn = { call: 'soon', text: `You get the Dynamax energy next turn.${me.moves.some((n) => TWO_TURN.has(n)) ? ` Don’t start ${me.moves.filter((n) => TWO_TURN.has(n)).join(' or ')} now.` : ''}` };
      else if (i.dmaxUsed) dyn = { call: 'na', text: 'You have had your Dynamax this fight. CPUs never Dynamax, so the energy only goes round the others until the next fight.' };
      else dyn = { call: 'na', text: `${i.holder ?? 'Another player'} has the Dynamax energy${i.holder?.startsWith('CPU') ? ' (CPUs never use it)' : ''}${i.dmaxIn ? `; yours in about ${i.dmaxIn} turns` : ''}.` };
    } else if (maxed) {
      const turnsLeft = 3 - (i.dynTurn ?? 1);
      dyn = { call: 'using', text: `Dynamaxed${turnsLeft >= 0 ? `, ${turnsLeft + 1} turn${turnsLeft ? 's' : ''} left` : ''}. ${worst >= 1 ? 'The foe can knock you out in one hit: Max Guard is the safe choice if allies can finish the job.' : `Use ${maxMv ? maxMv.name : 'your Max Move'}.`}` };
    } else if (early && i.turn <= 1 && i.allies > 0) {
      dyn = { call: 'first', text: `Use ${early.move} first (${early.why}), then Dynamax next turn. Dynamaxing now would turn it into Max Guard.` };
    } else {
      const reasons: string[] = [];
      if (maxBest) reasons.push(`${maxMv!.name} ${ratio >= 1.2 ? `is about ${ratio.toFixed(1)}× stronger than your best normal attack` : 'is at least as strong as your normal attacks'}`);
      if (maxMv && maxMv.kind === 'team-buff' && i.allies > 0) reasons.push(`it ${maxMv.text}${foe.boss ? ' (until the boss wipes it)' : ''}`);
      if (maxMv && maxMv.kind === 'foe-debuff') reasons.push(`it ${maxMv.text}${foe.boss ? ' (until the boss wipes it)' : ''}`);
      if (hpF <= 0.35) reasons.push('the extra Dynamax HP keeps you alive');
      if (i.turn >= 8) reasons.push('the 10-turn limit is close, so use it now or lose it');
      dyn = { call: 'now', text: `Dynamax now: the energy moves on if you don’t. ${reasons.length ? reasons.join('; ') + '.' : ''}` };
    }
    if (dyn.call === 'now' && maxBest && ratio < 0.9 && hpF > 0.6 && i.turn <= 2 && sup[0] && sup[0].k >= 0.5) {
      dyn = { call: 'first', text: `${sup[0].move} first (${sup[0].why}), then Dynamax. Dynamax would turn it into Max Guard.` };
    }
    // Fight 3: Dynamaxing passes the energy on, so the boss fight would start with the next player (often a CPU) holding it. When this
    // fight is comfortable without it, hold: your boss-fight Dynamax comes a few turns sooner. (Only one Dynamax per fight.)
    if (dyn.call === 'now' && !maxed && i.boss && !foe.boss && (i.fightsLeft ?? 1) === 0 && hpF >= 0.6 && worst < 0.5 && hearts >= 2
        && this.matchup(me, i.foe, { allies: i.allies, humans: i.humans }) >= 60) {
      dyn = { call: 'hold', text: `Hold the Dynamax: this fight is comfortable without it, and skipping it brings your Dynamax in the ${i.boss.name} fight a few turns sooner.` };
    }
    if (race && dyn.call === 'hold') dyn = { call: 'now', text: 'Dynamax now: at this pace the foe outlasts the 10-turn limit, so every bit of damage counts.' };
    // the foe is nearly down: the team should finish it this turn, and the Dynamax animation would only slow the turn
    // (Garrett, run 9: told to Dynamax on fight 2's last turn). The energy is then wasted for this fight, which costs nothing.
    if (['now', 'first', 'hold'].includes(dyn.call) && i.foeHp != null && i.foeHp <= (foe.boss ? 0.12 : 0.25) && i.allies > 0) {
      dyn = { call: 'skip', text: `Don’t Dynamax: the foe is nearly down (${Math.round(i.foeHp * 100)}% left) and should fall this turn; the Dynamax only slows it down.` };
    }
    const resting = pend?.kind === 'recharge';
    const struggle = !resting && (!top || (top.cat !== 'status' && top.score <= 0) || rows.every((r) => r.out));
    const headline = resting ? `Rest: you can’t move after ${rows[pend!.k]?.move ?? 'that move'}` : struggle ? 'Out of PP: you will Struggle'
      : maxed
        ? (top.cat === 'status' ? `Use Max Guard` : `Use ${top.maxName ?? top.move}`)
        : top.cat === 'status' ? `Use ${top.move} (${(top.kind || 'support').toLowerCase()})` : `Use ${top.move}`;
    // the pick is not super effective although a super-effective attack is there: say why (usually raw power or STAB)
    const whySE = () => {
      if (!top || top.cat === 'status' || (top.mult ?? 1) >= 2 || resting) return '';
      const se = rows.filter((r) => !r.out && r.cat !== 'status' && (r.mult ?? 1) >= 2).sort((a, b) => b.score - a.score)[0];
      if (!se || !top.dmg || !se.dmg) return '';
      const nm = (r: typeof top) => (maxed ? r.maxName ?? r.move : r.move);
      const pc = (x: number) => `${Math.round(x * 100)}%`;
      const pw = (r: typeof top) => { const mv = this.move(r.move); return maxed ? maxPower(mv.power || 70, mv.type) : mv.power; };
      const why = top.dmg > se.dmg ? `it still hits harder (~${pc(top.dmg)} of its HP vs ~${pc(se.dmg)}: power ${pw(top)}${top.tags.includes('STAB') ? ' with STAB' : ''} vs ${pw(se)})`
        : se.tags.find((t) => /save PP|knock you out|lose ~/.test(t)) || 'it scores better overall';
      return `${nm(top)} over super-effective ${nm(se)}: ${why}.`;
    };
    const notes = [
      race ? `Turn limit: ${i.foe.name} needs ~${Math.ceil(needTurns!)} more turns at this pace, only ${remaining} left (then everyone is blown out). Strongest attacks only.`
        : close ? `Turn ${i.turn}/${TURN_LIMIT}: ~${Math.ceil(needTurns!)} turns of damage still needed, ${remaining} left. Keep attacking.` : '',
      me.lock ? 'You hold a Choice item: you stay locked into the first move you use, so open with your best one. Dynamax unlocks you.' : '',
      me.noStatus ? 'Assault Vest: you cannot use status moves.' : '',
      hearts <= 1 ? 'Last heart: one more faint by anyone ends the run. Play safe.' : hearts === 2 && worst >= 1 ? 'Two hearts left and this foe can knock you out this turn.' : '',
      i.twice ? `${i.foe.name} is acting twice: up to ${worst >= 1 ? 'a knockout' : `${Math.round(worst * 100)}% of your HP`} this turn.` : '',
      pressure ? `${i.foe.name} has Pressure: each move aimed at it costs 2 PP.` : '',
      i.status === 'slp' || i.status === 'frz' ? `You are ${i.status === 'slp' ? 'asleep' : 'frozen'}: you will probably not move this turn.` : '',
      i.status === 'par' ? 'Paralysed: a 1 in 4 chance to lose the turn.' : '',
      i.status === 'brn' && rows.some((r) => r.pick && r.cat === 'physical') ? 'Burned: your physical attacks do half damage.' : '',
      whySE()
    ].filter(Boolean);
    return {
      headline, rows, threats, dyn, race, turnsNeeded: needTurns, turnsRemaining: remaining, support: sup.filter((s) => s.k >= 0.3).slice(0, 3), notes,
      turnWarning: i.turn >= 10 ? 'This is the last turn. The run ends if the foe is still up after turn 10.' : i.turn >= 8 ? `Turn ${i.turn} of 10: the run ends at turn 10, so go for damage.` : '',
      worst, spread: this.foeSpread(i.foe).map((m) => m.name),
      // what to keep for the boss while winning this fight: PP of the move that matters most there, and hearts
      reserve: bossBest && i.boss ? { move: bossBest.n, pp: left(bossBest.n), need: bossNeed, max: ppMax[idx.get(bossBest.n) ?? 0] ?? this.move(bossBest.n).pp, cost: ppCostVs(i.boss, this.move(bossBest.n)), boss: i.boss.name, hearts, ...this.dmaxDrain(i, maxed, top, bossBest.n, left(bossBest.n)) } : null
    };
  }

  /**
   * Max Moves have no PP of their own: every use spends PP from the move they replaced. If this turn's pick is the move to keep for the boss,
   * the rest of the Dynamax (this turn included, 3 turns in all) keeps draining it. `drain` is that PP, `maxName` the Max Move it runs through.
   */
  private dmaxDrain(i: { foe: Mon; dynTurn?: number }, maxed: boolean, top: { move: string; maxName?: string; cat: string } | undefined, bossMove: string, pp: number) {
    if (!maxed || !top || top.cat === 'status' || top.move !== bossMove) return { drain: 0, maxName: undefined as string | undefined };
    const turns = Math.max(1, 4 - (i.dynTurn ?? 1));
    return { drain: Math.min(pp, turns * ppCostVs(i.foe, this.move(bossMove))), maxName: top.maxName };
  }
  /** Stat stage changes from using a move: your own setup, drops on the foe, and Max Move side effects (team buffs reach every ally). */
  stageEffects(me: Mon, moveName: string, asMax: boolean): { mine: Stages; foe: Stages } {
    const mv = this.move(moveName);
    const mine: Stages = {}, foe: Stages = {};
    if (!mv) return { mine, foe };
    const KEY: Record<string, keyof Stages> = { attack: 'atk', defense: 'def', 'special-attack': 'spa', 'special-defense': 'spd', speed: 'spe' };
    if (asMax) {
      if (mv.cat === 'status') return { mine, foe };
      const mm = maxMoveFor(me, mv);
      if (mm.kind === 'team-buff' && mm.stat) mine[mm.stat as keyof Stages] = 1;
      if (mm.kind === 'foe-debuff' && mm.stat) foe[mm.stat as keyof Stages] = -1;
      return { mine, foe };
    }
    if (mv.cat !== 'status' || !mv.stat) return { mine, foe };
    for (const [st, c] of mv.stat) {
      const k = KEY[st];
      if (!k) continue;
      if (mv.target === 'user' || mv.target === 'users-field' || mv.target === 'user-and-allies') mine[k] = (mine[k] ?? 0) + c;
      else if (c < 0) foe[k] = (foe[k] ?? 0) + c;
    }
    return { mine, foe };
  }

  // ---------------------------------------------------------------- which path
  /** Rank the path types on offer by how you fare against that type's usual opponents. */
  rankPaths(me: Mon, hp: number, types: TypeName[], c: { allies: number; humans: number }) {
    return types.map((t) => ({ type: t, score: this.matchVsType(me, t, c) * (0.4 + 0.6 * hp), count: this.typePool(t).length })).sort((a, b) => b.score - a.score);
  }
  // ---------------------------------------------------------------- held items from the Backpacker
  /** Rank offered held items for one Pokémon by how much each raises its worth for what is still to come. */
  adviseItems(monId: string, hp: number, offered: string[], plan: Plan, held?: string | null, pp?: number[] | null, status?: Status | null) {
    const base = this.mon(monId)!;
    const p = this.ppOf(base, pp);
    const now = this.value(withItem(base, held), hp, plan, p);
    const rows = offered.filter((n) => ITEM_BY_NAME.has(n)).map((name) => {
      const m = withItem(base, name);
      let gain = this.value(m, hp, plan, p) - now;
      // berries that work at once: Sitrus heals a hurt Pokémon, Leppa refills a move that is nearly out
      if (name === 'Sitrus Berry' && hp <= 0.5) gain += 2;
      if (name === 'Lum Berry' && status) gain += 4; // cures the status it already has
      return { item: name, text: ITEM_BY_NAME.get(name)!.text, gain, mon: m };
    }).sort((a, b) => b.gain - a.gain);
    return { current: held ?? null, rows, best: rows[0] && rows[0].gain >= 1 ? rows[0] : null };
  }
  /** Every item in the Backpacker's pool, ranked for one Pokémon: read it off without entering anything. */
  rankPool(monId: string, hp: number, plan: Plan, held?: string | null, pp?: number[] | null, status?: Status | null) {
    return this.adviseItems(monId, hp, POOL_NAMES, plan, held, pp, status);
  }
  /** Expected gain from a Backpacker: the best of 5 random items from the pool (or nothing, if all 5 are worse than what you hold). */
  expectedItemGain(gains: number[], shown = 5) {
    const g = gains.map((x) => Math.max(0, x)).sort((a, b) => b - a);
    const n = g.length;
    if (!n) return 0;
    const k = Math.min(shown, n);
    let e = 0;
    // P(the i-th best is the best of k drawn) = C(n-1-i, k-1) / C(n, k)
    const C = (a: number, b: number) => { if (b < 0 || b > a) return 0; let r = 1; for (let j = 1; j <= b; j++) r = (r * (a - b + j)) / j; return r; };
    const tot = C(n, k);
    for (let i = 0; i < n; i++) e += g[i] * (C(n - 1 - i, k - 1) / tot);
    return e;
  }

  // ---------------------------------------------------------------- the route map
  /**
   * Walk every way through the forks still ahead and score each one. A path is judged by how well the whole team
   * copes with each fight in turn: HP and PP carry over, a faint revives at full HP but costs one of the run's hearts,
   * berries heal 50%, a scientist gives ONE person a random rental (if someone would gain), and a backpacker gives
   * everyone the best of five random items from the pool. `score` is relative (higher is better), not a real win chance;
   * `survive` is the rough chance of not running out of hearts on that route.
   */
  adviseMap(i: { stages: RouteStage[]; battle: number; fightDone: boolean; team: Member[]; plan: Plan; foe?: string | null; hearts?: number; preMet?: boolean }) {
    const c = { allies: i.plan.allies, humans: i.plan.humans };
    const boss = i.plan.boss;
    const hearts = i.hearts ?? i.plan.hearts ?? LIVES;
    const people = i.team.filter((m) => m.mon);
    if (!people.length) return null;
    const pool = this.poolValues({ ...i.plan, legendNext: true, next: undefined });
    const cpuC: Ctx = { ...c, cpu: true };
    const poolBoss = pool.map((p) => this.matchup(this.mon(p.id)!, boss, c));
    const likely = mean(poolBoss);
    const base = people.map((m) => {
      const mon = withItem(this.mon(m.mon!)!, m.item);
      const pp = this.memberPP(m);
      const gains = this.rankPool(mon.id, 1, { ...i.plan, legendNext: true }, m.item, pp).rows.map((r) => r.gain);
      return { m, mon, w: m.kind === 'cpu' ? 0.6 : 1, person: m.kind !== 'cpu', hp: HP_FRAC[m.hp] || 0, pp, fresh: false, boost: 0,
        // a CPU takes a random item; a person takes the best of the five shown
        itemGain: m.kind === 'cpu' ? mean(gains.map((g) => Math.max(0, g))) : this.expectedItemGain(gains) };
    });
    const vs = (mon: Mon, o: RouteOption | null, pp: number[] | null, cc: Ctx) => {
      const sp = o?.mon ? this.mon(o.mon) : undefined;
      if (sp) return this.matchup(mon, sp, cc, pp);
      if (o?.type) return this.matchVsType(mon, o.type, cc, pp);
      return this.generic(mon, cc);
    };
    const label = (o: RouteOption | null) => (o?.mon ? displayName(this.mon(o.mon)!) : o?.type ? `${o.type}-type` : 'an unknown Pokémon');
    const nStages = i.stages.length;
    // the first fork still to be walked: the one before the current fight if it hasn't started yet, else the next one
    const from = Math.min(nStages, i.fightDone ? i.battle : i.battle - 1);
    type Step = { title: string; foe: string; event: RouteEvent | null; strength: number; p: number; faints: number; swap?: string };
    // After every regular fight you catch the foe, and a person may swap to it. A catch that beats someone's Pokémon against the
    // boss is worth a lot (Garrett, Dec 12: a Dark-type from 3B against Psychic Uxie). The species, when known, else a typical
    // rental of the path's type (the median one against the boss).
    const typical = new Map<string, Mon | null>();
    const catchOf = (o: RouteOption | null): Mon | null => {
      if (o?.mon) return this.mon(o.mon) ?? null;
      if (!o?.type) return null;
      if (!typical.has(o.type)) {
        const p = this.typePool(o.type).map((m) => ({ m, v: this.matchup(m, boss, c) })).sort((a, b) => a.v - b.v);
        typical.set(o.type, p.length ? p[Math.floor(p.length / 2)].m : null);
      }
      return typical.get(o.type) ?? null;
    };
    const poisson = (lam: number, k: number) => { let t = Math.exp(-lam), s2 = t; for (let j = 1; j <= k; j++) { t *= lam / j; s2 += t; } return s2; };

    const run = (picks: (RouteOption | null)[], idx: number[]): { score: number; steps: Step[]; survive: number } => {
      const st = base.map((b) => ({ ...b, pp: b.pp.slice() }));
      const steps: Step[] = [];
      let lam = 0;
      const round = (title: string, foe: string, evs: (RouteEvent | null)[], o: RouteOption | null, isBoss: boolean) => {
        for (const ev of evs) {
        if (ev === 'berries') for (const s of st) s.hp = Math.min(1, s.hp + 0.5);
        if (ev === 'scientist') {
          // one person trades, for a random rental: worth it for whoever is worst off against the boss
          const cand = st.filter((s) => s.person).map((s) => ({ s, v: this.matchup(s.mon, boss, c, s.pp) * hpFactor(s.hp, hearts) })).sort((a, b) => a.v - b.v)[0];
          if (cand && cand.v < likely) { cand.s.fresh = true; cand.s.hp = 1; cand.s.pp = []; }
        }
        if (ev === 'backpacker') for (const s of st) s.boost += s.itemGain;
        }
        let num = 0, den = 0, faints = 0;
        for (const s of st) {
          const pp = s.fresh ? null : s.pp;
          let raw = s.fresh ? (isBoss ? likely : 50) : isBoss ? this.matchup(s.mon, boss, s.person ? c : cpuC, pp) : vs(s.mon, o, pp, s.person ? c : cpuC);
          raw = Math.min(100, raw + s.boost);
          const eff = Math.min(100, raw * hpFactor(s.hp, hearts));
          num += s.w * eff; den += s.w;
          // wear: a bad matchup costs more HP; past zero it is a faint (a heart), and the Pokémon comes back at full HP
          // bosses start acting twice a turn once their HP is low, so they wear a team down faster
          const wear = Math.min(1.2, Math.max(0.05, 0.12 + 0.6 * (1 - raw / 100)) * (isBoss ? 1.2 : 1));
          if (wear >= s.hp) { faints += 1; s.hp = Math.max(0.3, 1 - (wear - s.hp)); } else s.hp = Math.max(0.05, s.hp - wear);
          lam += 0.35 * Math.pow(1 - raw / 100, 2); // bad luck on top
          if (!s.fresh) s.pp = this.spendFight(s.mon, s.pp);
        }
        lam += faints;
        const strength = num / den;
        steps.push({ title, foe, event: evs.find((e) => e) ?? null, strength, p: 1 / (1 + Math.exp(-(strength - 38) / 9)), faints });
        // the catch: the person worst off against the boss takes it when it is clearly better there
        const cm = isBoss ? null : catchOf(o);
        if (cm) {
          const worst = st.filter((s) => s.person && !s.fresh).map((s) => ({ s, v: this.matchup(s.mon, boss, c, s.pp) })).sort((a, b) => a.v - b.v)[0];
          if (worst && this.matchup(cm, boss, c) > worst.v + 5) {
            Object.assign(worst.s, { mon: cm, hp: 1, pp: basePP(cm, this.d.moves), fresh: false });
            steps[steps.length - 1].swap = displayName(cm);
          }
        }
      };
      for (let f = from; f < nStages; f++) {
        const o = picks[f] ?? null;
        const current = !i.fightDone && f === i.battle - 1;
        const isBoss = f === nStages - 1;
        // the encounter on a path already walked has happened; the fight in progress uses the foe on screen
        // the encounter on the connection into this path: it hangs on the path itself for the first row, otherwise on the connection from the path before
        const src = f > 0 && idx[f - 1] >= 0 ? i.stages[f - 1].options[idx[f - 1]] : null;
        const edge = f === 0 ? o?.event : src?.linkEvents?.[isBoss ? 0 : idx[f]] ?? o?.event;
        const ev = current && i.stages[f]?.chosen != null ? null : edge ?? null;
        const opp: RouteOption | null = current && i.foe && !isBoss ? { mon: i.foe } : o;
        // an encounter planned right after the previous fight (before the path was chosen); not counted once it has been met or the path is taken
        // a crossroads after the previous fight: the line into it can hold an encounter too (same slot as the one met "right after the fight")
        const met = (current && i.stages[f]?.chosen != null) || (f === from && i.fightDone && i.preMet);
        const pre = met ? null : i.stages[f]?.pre ?? (f > 0 && src?.cross ? src.post ?? null : null);
        round(isBoss ? 'Final boss' : `Fight ${f + 1}`, isBoss ? boss.name : label(opp), [pre, ev], opp, isBoss);
      }
      const survive = poisson(lam, Math.max(0, hearts - 1));
      const ps = steps.map((s) => Math.max(0.01, s.p));
      const score = steps.length ? 100 * Math.exp(mean(ps.map(Math.log))) * Math.pow(survive, 1 / steps.length) : 100;
      return { score, steps, survive };
    };

    // every combination of the options still open
    const open = i.stages.map((s, f) => {
      if (s.chosen != null && s.options[s.chosen]) return [s.chosen];
      // a row already walked whose path is not known: any path that connects (it is only there to keep the route in one piece)
      const ids = s.options.map((o, k) => (isFilled(o) ? k : -1)).filter((k) => k >= 0);
      return ids.length ? ids : [-1];
    });
    const combos: { pick: number[]; score: number; steps: Step[]; survive: number }[] = [];
    // a path only leads on to the paths it is linked to (when its links are filled in)
    const ok = (f: number, pick: number[], k: number) => {
      const pk = f > 0 ? pick[f - 1] : -1;
      const l = pk >= 0 ? i.stages[f - 1].options[pk]?.links : undefined;
      return !l || !l.length || k < 0 || l.includes(k);
    };
    // paths that can still be finished: pins and choices made by hand must leave a connected route (else the route breaks in the middle)
    const linkTo = (f: number, k: number, k2: number) => { const l = k >= 0 ? i.stages[f].options[k]?.links : undefined; return !l || !l.length || k2 < 0 || l.includes(k2); };
    const feas: Set<number>[] = [];
    for (let f = nStages - 1; f >= 0; f--) feas[f] = new Set(open[f].filter((k) => f === nStages - 1 || open[f + 1].some((k2) => linkTo(f, k, k2) && feas[f + 1].has(k2))));
    const walk = (f: number, pick: number[], strict: boolean) => {
      if (f === nStages) { combos.push({ pick, ...run(pick.map((k, g) => (k >= 0 ? i.stages[g].options[k] : null)), pick) }); return; }
      let cand = open[f].filter((k) => ok(f, pick, k) && (!strict || feas[f].has(k)));
      if (!cand.length) cand = open[f];
      for (const k of cand) walk(f + 1, [...pick, k], strict);
    };
    walk(0, [], feas.every((x) => x.size > 0));
    if (!combos.length) walk(0, [], false);
    combos.sort((x, y) => y.score - x.score);
    const best = combos[0];
    // best score reachable from each option at the first fork that is still open
    const f0 = open.findIndex((o, f) => f >= from && o.length > 1);
    const byOption = new Map<number, number>();
    if (f0 >= 0) for (const k of combos) byOption.set(k.pick[f0], Math.max(byOption.get(k.pick[f0]) ?? 0, k.score));
    return { best, combos, fork: f0, byOption, from };
  }

  /**
   * For a final boss: the attacking types that hit it hardest, and the rentals that fare best against it.
   * A zero-input glance for when the run is nearly there.
   */
  bossCounters(boss: Mon, c: { allies: number; humans: number }, n = 6) {
    const types = this.d.types.map((t) => ({ type: t, mult: typeMult(this.d, t, boss.types) })).filter((x) => x.mult > 1).sort((a, b) => b.mult - a.mult);
    const best = this.pool.filter((m) => m.id !== boss.id).map((m) => ({ mon: m, score: this.matchup(m, boss, c) })).sort((a, b) => b.score - a.score).slice(0, n);
    return { types, best };
  }

  /** Every type ranked by how the whole team fares against its usual Pokémon: a zero-input glance for the next fork. */
  rankTypes(team: Member[], c: Ctx, types: TypeName[], hearts?: number) {
    const ms = team.filter((m) => m.mon).map((m) => ({ mon: withItem(this.mon(m.mon)!, m.item), w: m.kind === 'cpu' ? 0.6 : 1, hp: HP_FRAC[m.hp], cpu: m.kind === 'cpu', pp: this.memberPP(m) }));
    if (!ms.length) return [];
    return types.map((t) => {
      let n = 0, d2 = 0;
      for (const m of ms) { n += m.w * this.matchVsType(m.mon, t, m.cpu ? { ...c, cpu: true } : c, m.pp) * hpFactor(m.hp, hearts); d2 += m.w; }
      return { type: t, score: n / d2 };
    }).sort((a, b) => b.score - a.score);
  }
}
