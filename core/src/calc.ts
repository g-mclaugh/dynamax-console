import type { DexData, Mon, Move, Stages, StageKey, Stats, TypeName } from './types';

/** Rentals have random IVs and natures, so every stat is worked out with an average IV and a neutral nature. */
export const AVG_IV = 15;
/** Dynamax HP multiplier (Dynamax Level 0 is x1.5; used as the conservative figure). */
export const DYNAMAX_HP = 1.5;
/**
 * The foes in a Dynamax Adventure are Dynamaxed raid Pokémon with far more HP than their HP stat: measured from 40 of your own
 * logged hits (Dec 2026 runs: the foe's HP bar before and after), the bar drops about a quarter of what `hit()` gives
 * (median ratio ~4 for regular foes and for the legendary). Damage shown as "% of its HP" divides by this.
 */
export const FOE_HP = 4;

export const statAt = (base: number, level: number, hp = false) => {
  const core = Math.floor(((2 * base + AVG_IV) * level) / 100);
  return hp ? core + level + 10 : core + 5;
};
const MOD_KEYS = [null, 'atk', 'def', 'spa', 'spd', 'spe'] as const;
export const statsAt = (m: Mon): Stats => m.stats.map((b, i) => {
  const v = statAt(b, m.level, i === 0);
  const k = MOD_KEYS[i];
  return k && m.mods?.[k] ? Math.floor(v * m.mods[k]!) : v;
}) as Stats;

/** Multiplier of a stat stage (-6 to +6). */
export const stageMult = (s: number) => (s >= 0 ? (2 + s) / 2 : 2 / (2 - s));
/** The Pokémon with stat stages applied on top of any held-item changes. */
export function withStages(m: Mon, st: Stages | null | undefined): Mon {
  if (!st) return m;
  const mods = { ...m.mods };
  let any = false;
  for (const k of Object.keys(st) as StageKey[]) {
    const v = st[k] ?? 0;
    if (!v) continue;
    mods[k] = (mods[k] ?? 1) * stageMult(Math.max(-6, Math.min(6, v)));
    any = true;
  }
  return any ? { ...m, mods } : m;
}

/** The moves' own PP (rentals use base PP; Max Moves use up the PP of the move they come from). */
export const basePP = (m: Mon, moves: Record<string, Move>) => m.moves.map((n) => moves[n]?.pp ?? 10);

export const displayName = (m: Mon) => `${m.form ? m.form + ' ' : ''}${m.name}${m.gmax ? ' (G-Max)' : ''}`;

/** Max Move base power from the base power of the move it replaces. */
export function maxPower(bp: number, type: TypeName): number {
  if (bp <= 0) return 0;
  const fp = type === 'fighting' || type === 'poison';
  const rows: [number, number, number][] = [[40, 90, 70], [50, 100, 75], [60, 110, 80], [70, 120, 85], [110, 130, 90], [140, 140, 95], [Infinity, 150, 100]];
  const r = rows.find(([m]) => bp <= m)!;
  return fp ? r[2] : r[1];
}

export type MaxKind = 'team-buff' | 'foe-debuff' | 'field';
export interface MaxInfo { name: string; kind: MaxKind; text: string; stat?: string }
export const MAX_MOVES: Record<TypeName, MaxInfo> = {
  normal: { name: 'Max Strike', kind: 'foe-debuff', text: 'lowers the foe’s Speed', stat: 'spe' },
  fire: { name: 'Max Flare', kind: 'field', text: 'sun for 5 turns' },
  water: { name: 'Max Geyser', kind: 'field', text: 'rain for 5 turns' },
  electric: { name: 'Max Lightning', kind: 'field', text: 'Electric Terrain for 5 turns' },
  grass: { name: 'Max Overgrowth', kind: 'field', text: 'Grassy Terrain for 5 turns' },
  ice: { name: 'Max Hailstorm', kind: 'field', text: 'hail for 5 turns' },
  fighting: { name: 'Max Knuckle', kind: 'team-buff', text: 'raises your team’s Attack', stat: 'atk' },
  poison: { name: 'Max Ooze', kind: 'team-buff', text: 'raises your team’s Sp. Atk', stat: 'spa' },
  ground: { name: 'Max Quake', kind: 'team-buff', text: 'raises your team’s Sp. Def', stat: 'spd' },
  flying: { name: 'Max Airstream', kind: 'team-buff', text: 'raises your team’s Speed', stat: 'spe' },
  psychic: { name: 'Max Mindstorm', kind: 'field', text: 'Psychic Terrain for 5 turns' },
  bug: { name: 'Max Flutterby', kind: 'foe-debuff', text: 'lowers the foe’s Sp. Atk', stat: 'spa' },
  rock: { name: 'Max Rockfall', kind: 'field', text: 'sandstorm for 5 turns' },
  ghost: { name: 'Max Phantasm', kind: 'foe-debuff', text: 'lowers the foe’s Defense', stat: 'def' },
  dragon: { name: 'Max Wyrmwind', kind: 'foe-debuff', text: 'lowers the foe’s Attack', stat: 'atk' },
  dark: { name: 'Max Darkness', kind: 'foe-debuff', text: 'lowers the foe’s Sp. Def', stat: 'spd' },
  steel: { name: 'Max Steelspike', kind: 'team-buff', text: 'raises your team’s Defense', stat: 'def' },
  fairy: { name: 'Max Starfall', kind: 'field', text: 'Misty Terrain for 5 turns' }
};
/** Signature G-Max moves of the Gigantamax rentals (they replace the Max Move of one type). */
export const GMAX_MOVES: Record<string, { type: TypeName; name: string; text: string }> = {
  Butterfree: { type: 'bug', name: 'G-Max Befuddle', text: 'poisons, paralyzes or sleeps the foe' },
  Kingler: { type: 'water', name: 'G-Max Foam Burst', text: 'sharply lowers the foe’s Speed' },
  Garbodor: { type: 'poison', name: 'G-Max Malodor', text: 'poisons the foe' },
  Orbeetle: { type: 'psychic', name: 'G-Max Gravitas', text: 'sets Gravity' },
  Coalossal: { type: 'rock', name: 'G-Max Volcalith', text: 'chips the foe for 4 turns' },
  Sandaconda: { type: 'ground', name: 'G-Max Sandblast', text: 'traps the foe in a sandstorm' },
  Toxtricity: { type: 'electric', name: 'G-Max Stun Shock', text: 'poisons or paralyzes the foe' },
  Centiskorch: { type: 'fire', name: 'G-Max Centiferno', text: 'traps and burns the foe over time' },
  Hatterene: { type: 'fairy', name: 'G-Max Smite', text: 'confuses the foe' },
  Grimmsnarl: { type: 'dark', name: 'G-Max Snooze', text: 'can put the foe to sleep' },
  Alcremie: { type: 'fairy', name: 'G-Max Finale', text: 'heals your team a little' },
  Duraludon: { type: 'dragon', name: 'G-Max Depletion', text: 'drains PP from the foe’s last move' }
};

export function maxMoveFor(m: Mon, mv: Move): { name: string; text: string; kind: MaxKind | 'gmax'; stat?: string } {
  const g = m.gmax ? GMAX_MOVES[m.name] : undefined;
  if (g && g.type === mv.type) return { name: g.name, text: g.text, kind: 'gmax' };
  const i = MAX_MOVES[mv.type];
  return { name: i.name, text: i.text, kind: i.kind, stat: i.stat };
}

// ---------------------------------------------------------------- types and abilities
export function typeMult(d: DexData, atk: TypeName, def: TypeName[]): number {
  return def.reduce((p, t) => p * (d.chart[atk]?.[t] ?? 1), 1);
}

const IMMUNE: Record<string, TypeName[]> = {
  Levitate: ['ground'], 'Volt Absorb': ['electric'], 'Lightning Rod': ['electric'], 'Motor Drive': ['electric'],
  'Water Absorb': ['water'], 'Storm Drain': ['water'], 'Dry Skin': ['water'], 'Flash Fire': ['fire'], 'Sap Sipper': ['grass']
};
const HALVED: Record<string, TypeName[]> = { 'Thick Fat': ['fire', 'ice'], 'Heatproof': ['fire'] };
/** Share of a boss fight an ability is expected to stay on before the shockwave suppresses it (estimate). */
export const ABILITY_HOLD = 0.65;
const SLEEP_IMMUNE = new Set(['Insomnia', 'Vital Spirit', 'Sweet Veil', 'Comatose']);

export interface Hit { frac: number; mult: number; stab: boolean; immune: string | null; note: string[] }

/**
 * Expected damage of one use of `mv` from `att` onto `def`, as a fraction of `def`'s own (undynamaxed) HP stat.
 * `asMax` turns it into the Max Move; `defHpMult` lets a Dynamaxed defender have more HP.
 */
/** On the ground, so terrain touches it: not Flying-type, no Levitate, no Air Balloon. */
export const grounded = (m: Mon) => !m.types.includes('flying') && m.ability !== 'Levitate' && !m.noGround;
const TERRAIN_TYPE: Record<string, TypeName> = { electric: 'electric', grassy: 'grass', psychic: 'psychic', misty: 'fairy' };
const TERRAIN_NAME: Record<string, string> = { electric: 'Electric Terrain', grassy: 'Grassy Terrain', psychic: 'Psychic Terrain', misty: 'Misty Terrain' };
/** A move's priority now: Grassy Glide gains +1 on Grassy Terrain. */
export const prioNow = (mv: Move, att: Mon, terrain?: string | null) => (mv.prio ?? 0) + (mv.name === 'Grassy Glide' && terrain === 'grassy' && grounded(att) ? 1 : 0);
/** Psychic Terrain shields a grounded target from priority moves. */
export const prioBlocked = (mv: Move, att: Mon, def: Mon, terrain?: string | null) => terrain === 'psychic' && prioNow(mv, att, terrain) > 0 && grounded(def);

export function hit(d: DexData, att: Mon, mv: Move, def: Mon, o: { asMax?: boolean; defHpMult?: number; weather?: string | null; terrain?: string | null } = {}): Hit {
  const note: string[] = [];
  if (mv.cat === 'status') return { frac: 0, mult: 1, stab: false, immune: null, note };
  let type = mv.type;
  if (att.ability === 'Refrigerate' && type === 'normal') type = 'ice';
  const ter = o.terrain || null, attG = grounded(att), defG = grounded(def);
  // moves that change with the terrain (not as Max Moves: those take the base move's type and power)
  let terBp = 1;
  if (ter && !o.asMax) {
    if (mv.name === 'Terrain Pulse' && attG && TERRAIN_TYPE[ter]) { type = TERRAIN_TYPE[ter]; terBp = 2; note.push(`${TERRAIN_NAME[ter]}: Terrain Pulse turns ${type}, 2×`); }
    if (mv.name === 'Rising Voltage' && ter === 'electric' && defG) { terBp = 2; note.push('Electric Terrain: Rising Voltage 2×'); }
    if (mv.name === 'Expanding Force' && ter === 'psychic' && attG) { terBp = 1.5; note.push('Psychic Terrain: Expanding Force 1.5×'); }
  }
  let bp = mv.power * terBp;
  if (!bp) bp = o.asMax ? 70 : 0; // Counter, Flail, Electro Ball, Gyro Ball: no fixed power, treated as a modest move when unknown
  if (!bp) bp = 60;
  const maxed = o.asMax ? maxPower(bp, type) : 0;
  let power = o.asMax ? maxed : bp;
  if (!o.asMax && mv.hits) power *= (mv.hits[0] + mv.hits[1]) / 2 > 2.5 ? 3.1 : (mv.hits[0] + mv.hits[1]) / 2;
  if (!o.asMax && att.ability === 'Technician' && bp <= 60) power *= 1.5;
  const A = statsAt(att), D = statsAt(def);
  const physical = mv.cat === 'physical';
  let atkStat = mv.name === 'Body Press' ? A[2] : physical ? A[1] : A[3];
  if (physical && att.ability === 'Huge Power') atkStat *= 2;
  const defStat = physical ? D[2] : D[4];
  let mult = typeMult(d, type, def.types);
  let immune: string | null = null;
  // A boss's shockwave can switch off abilities like these partway through a fight, so against a boss they only count part of the time.
  const shaky = !!att.boss;
  if (IMMUNE[def.ability]?.includes(type)) {
    if (shaky) { mult *= 1 - ABILITY_HOLD; note.push(`the boss’s shockwave can switch off ${def.ability}`); } else { immune = def.ability; mult = 0; }
  }
  if (HALVED[def.ability]?.includes(type)) mult *= shaky ? 1 - 0.5 * ABILITY_HOLD : 0.5;
  if (mult > 1 && (def.ability === 'Filter' || def.ability === 'Prism Armor')) mult *= 0.75;
  const stab = att.types.includes(type);
  if (def.noGround && type === 'ground') { immune = 'Air Balloon'; mult = 0; }
  let mod = mult * (stab ? (att.ability === 'Adaptability' ? 2 : 1.5) : 1) * 0.925;
  // weather: sun 1.5x fire and 0.5x water, rain the other way round (Max Moves too)
  if (o.weather === 'sun') { if (type === 'fire') { mod *= 1.5; note.push('sun: fire 1.5×'); } else if (type === 'water') { mod *= 0.5; note.push('sun: water ½'); } }
  if (o.weather === 'rain') { if (type === 'water') { mod *= 1.5; note.push('rain: water 1.5×'); } else if (type === 'fire') { mod *= 0.5; note.push('rain: fire ½'); } }
  // terrain: Electric, Grassy and Psychic power up their type for a grounded attacker (Max Moves too); Misty halves Dragon moves on
  // a grounded target, and Grassy halves Earthquake and Bulldoze on one
  if (ter) {
    if (ter !== 'misty' && TERRAIN_TYPE[ter] === type && attG) { mod *= 1.3; note.push(`${TERRAIN_NAME[ter]}: ${type} 1.3×`); }
    if (ter === 'misty' && type === 'dragon' && defG) { mod *= 0.5; note.push('Misty Terrain: dragon ½'); }
    if (ter === 'grassy' && !o.asMax && ['Earthquake', 'Bulldoze', 'Magnitude'].includes(mv.name) && defG) { mod *= 0.5; note.push(`Grassy Terrain: ${mv.name} ½`); }
  }
  // held items
  if (att.outMult && !o.asMax) mod *= att.outMult;
  if (att.seMult && mult >= 2) mod *= att.seMult;
  if (att.boostType === type) mod *= 1.2;
  if (att.gemType === type) mod *= 1.1; // a Gem is used up after one hit, so it only adds a little over a fight
  if (def.takenMult) mod *= def.takenMult;
  if (def.resistType === type && mult >= 2) mod *= 0.75; // a resist berry halves one super effective hit
  if (physical && def.ability === 'Fur Coat') mod *= 0.5;
  if (!physical && def.ability === 'Ice Scales') mod *= 0.5;
  if (def.ability === 'Shadow Shield') { mod *= 0.5; note.push('Shadow Shield halves the first hit'); }
  const base = Math.floor(Math.floor((2 * att.level) / 5 + 2) * power * atkStat / defStat / 50) + 2;
  const frac = (base * mod) / (D[0] * (o.defHpMult ?? 1));
  return { frac, mult, stab, immune, note };
}

export const isSpread = (mv: Move) => mv.cat !== 'status' && (mv.target === 'all-other-pokemon' || mv.target === 'all-opponents');
export const canSleep = (foe: Mon) => !SLEEP_IMMUNE.has(foe.ability);
export const multLabel = (m: number) => (m === 0 ? 'no effect' : m >= 4 ? '×4' : m >= 2 ? '×2' : m <= 0.25 ? '×¼' : m <= 0.5 ? '×½' : '×1');
