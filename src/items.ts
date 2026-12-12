import type { Mon, TypeName } from './types';

export interface Item { name: string; text: string; apply: (m: Mon) => Mon; note?: string; /** in the Backpacker's published pool */ pool?: boolean }

const typeBoost = (name: string, type: TypeName): Item => ({
  name, text: `boosts ${type}-type moves by 20%`, apply: (m) => ({ ...m, boostType: type })
});

const taken = (m: Mon, k: number) => (m.takenMult ?? 1) * k;
const out = (m: Mon, k: number) => (m.outMult ?? 1) * k;
/** A Seed raises Defense or Sp. Def by one stage on its terrain: certain with a matching Surge ability, possible if the holder can set it with its own Max Move. */
const seed = (name: string, terrain: string, type: TypeName, stat: 'def' | 'spd'): Item => ({
  name, pool: true, text: `+1 ${stat === 'def' ? 'Defense' : 'Sp. Def'} once on ${terrain} Terrain`,
  apply: (m) => {
    const k = m.ability === `${terrain} Surge` ? 1.5 : m.moves.length && m.types.includes(type) ? 1.1 : 1;
    return k > 1 ? { ...m, mods: { ...m.mods, [stat]: k } } : m;
  },
  note: `Only matters if ${terrain} Terrain is up (your ${terrain === 'Grassy' ? 'Max Overgrowth' : terrain === 'Misty' ? 'Max Starfall' : terrain === 'Electric' ? 'Max Lightning' : 'Max Mindstorm'}, a Surge ability, or a boss that sets it).`
});

/**
 * The Backpacker's item pool in Dynamax Adventures: 23 items. A Backpacker shows five of them and each Pokémon may take one.
 * Source: Angnix's Dynamax Adventure Guide v3.0 on GameFAQs (the only published list found; it matches items seen in play, such as Misty Seed and Normal Gem).
 */
export const BACKPACKER: Item[] = [
  { name: 'Leftovers', pool: true, text: 'restores a little HP every turn', apply: (m) => ({ ...m, takenMult: taken(m, 0.88) }) },
  { name: 'Shell Bell', pool: true, text: 'restores HP equal to part of the damage you deal', apply: (m) => ({ ...m, takenMult: taken(m, 0.92) }) },
  { name: 'Sitrus Berry', pool: true, text: 'restores 25% HP once when you drop below half', apply: (m) => ({ ...m, takenMult: taken(m, 0.92) }) },
  { name: 'Lum Berry', pool: true, text: 'cures one status condition', apply: (m) => ({ ...m, takenMult: taken(m, 0.97) }) },
  { name: 'Leppa Berry', pool: true, text: 'restores 10 PP once a move runs out', apply: (m) => ({ ...m, leppa: true }) },
  { name: 'Life Orb', pool: true, text: 'attacks hit 30% harder, but you lose 10% HP each time', apply: (m) => ({ ...m, outMult: out(m, 1.3), takenMult: taken(m, 1.08) }) },
  { name: 'Expert Belt', pool: true, text: 'super effective moves hit 20% harder', apply: (m) => ({ ...m, seMult: 1.2 }) },
  { name: 'Muscle Band', pool: true, text: 'physical moves hit 10% harder', apply: (m) => ({ ...m, mods: { ...m.mods, atk: 1.1 } }) },
  { name: 'Wise Glasses', pool: true, text: 'special moves hit 10% harder', apply: (m) => ({ ...m, mods: { ...m.mods, spa: 1.1 } }) },
  { name: 'Wide Lens', pool: true, text: 'moves are 10% more accurate', apply: (m) => ({ ...m, accMult: 1.1 }) },
  { name: 'Normal Gem', pool: true, text: 'your first Normal-type move hits 30% harder, then it is used up', apply: (m) => ({ ...m, gemType: 'normal' }) },
  { name: 'Weakness Policy', pool: true, text: 'sharply raises Attack and Sp. Atk when hit super effectively (once)', apply: (m) => ({ ...m, outMult: out(m, 1.06) }) },
  { name: 'Blunder Policy', pool: true, text: 'sharply raises Speed after you miss (once)', apply: (m) => m },
  { name: 'Quick Claw', pool: true, text: 'sometimes lets you move first', apply: (m) => ({ ...m, outMult: out(m, 1.02) }) },
  { name: 'Focus Sash', pool: true, text: 'survives one hit that would knock you out from full HP', apply: (m) => ({ ...m, sash: true }) },
  { name: 'Focus Band', pool: true, text: '10% chance to survive a hit that would knock you out', apply: (m) => ({ ...m, takenMult: taken(m, 0.96) }) },
  { name: 'Bright Powder', pool: true, text: 'foes’ moves miss slightly more', apply: (m) => ({ ...m, takenMult: taken(m, 0.93) }) },
  { name: 'Eviolite', pool: true, text: 'raises Defense and Sp. Def by 50% on Pokémon that can still evolve', apply: (m) => (m.nfe ? { ...m, mods: { ...m.mods, def: 1.5, spd: 1.5 } } : m) },
  { name: 'White Herb', pool: true, text: 'undoes your stat drops once', apply: (m) => ({ ...m, takenMult: taken(m, 0.99) }) },
  seed('Electric Seed', 'Electric', 'electric', 'def'),
  seed('Grassy Seed', 'Grassy', 'grass', 'def'),
  seed('Misty Seed', 'Misty', 'fairy', 'spd'),
  seed('Psychic Seed', 'Psychic', 'psychic', 'spd')
];

/** Other held items, kept only as a fallback in case a Backpacker offers something outside the published pool. */
const OTHER: Item[] = [
  { name: 'Choice Band', text: 'raises Attack by 50% but locks you into one move (Dynamax unlocks it)', apply: (m) => ({ ...m, mods: { ...m.mods, atk: 1.5 }, lock: true }) },
  { name: 'Choice Specs', text: 'raises Sp. Atk by 50% but locks you into one move (Dynamax unlocks it)', apply: (m) => ({ ...m, mods: { ...m.mods, spa: 1.5 }, lock: true }) },
  { name: 'Choice Scarf', text: 'raises Speed by 50% but locks you into one move (Dynamax unlocks it)', apply: (m) => ({ ...m, mods: { ...m.mods, spe: 1.5 }, lock: true }) },
  { name: 'Assault Vest', text: 'raises Sp. Def by 50% but you can’t use status moves', apply: (m) => ({ ...m, mods: { ...m.mods, spd: 1.5 }, noStatus: true }) },
  { name: 'Scope Lens', text: 'raises critical hit chance', apply: (m) => ({ ...m, outMult: out(m, 1.05) }) },
  { name: 'Rocky Helmet', text: 'hurts foes that hit you with contact moves', apply: (m) => ({ ...m, takenMult: taken(m, 0.98) }) },
  { name: 'Air Balloon', text: 'immune to Ground-type moves until hit by another attack', apply: (m) => ({ ...m, noGround: true }) },
  { name: 'Black Sludge', text: 'restores HP each turn for Poison types, hurts others', apply: (m) => ({ ...m, takenMult: taken(m, m.types.includes('poison') ? 0.9 : 1.06) }) },
  typeBoost('Charcoal', 'fire'), typeBoost('Mystic Water', 'water'), typeBoost('Magnet', 'electric'), typeBoost('Miracle Seed', 'grass'),
  typeBoost('Never-Melt Ice', 'ice'), typeBoost('Black Belt', 'fighting'), typeBoost('Poison Barb', 'poison'), typeBoost('Soft Sand', 'ground'),
  typeBoost('Sharp Beak', 'flying'), typeBoost('Twisted Spoon', 'psychic'), typeBoost('Silver Powder', 'bug'), typeBoost('Hard Stone', 'rock'),
  typeBoost('Spell Tag', 'ghost'), typeBoost('Dragon Fang', 'dragon'), typeBoost('Black Glasses', 'dark'), typeBoost('Metal Coat', 'steel'),
  typeBoost('Fairy Feather', 'fairy'), typeBoost('Silk Scarf', 'normal')
];

export const ITEMS: Item[] = [...BACKPACKER, ...OTHER];
export const ITEM_BY_NAME = new Map(ITEMS.map((i) => [i.name, i]));
export const itemNames = () => ITEMS.map((i) => i.name);
export const POOL_NAMES = BACKPACKER.map((i) => i.name);

/** The Pokémon as it plays while holding `name`. */
export function withItem(m: Mon, name: string | null | undefined): Mon {
  const it = name ? ITEM_BY_NAME.get(name) : undefined;
  return it ? { ...it.apply(m), item: name! } : m;
}
