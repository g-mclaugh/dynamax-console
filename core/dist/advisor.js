var DMX = (() => {
  var __defProp = Object.defineProperty;
  var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
  var __getOwnPropNames = Object.getOwnPropertyNames;
  var __hasOwnProp = Object.prototype.hasOwnProperty;
  var __export = (target, all) => {
    for (var name in all)
      __defProp(target, name, { get: all[name], enumerable: true });
  };
  var __copyProps = (to, from, except, desc) => {
    if (from && typeof from === "object" || typeof from === "function") {
      for (let key of __getOwnPropNames(from))
        if (!__hasOwnProp.call(to, key) && key !== except)
          __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
    }
    return to;
  };
  var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);

  // core/src/entry.ts
  var entry_exports = {};
  __export(entry_exports, {
    Advisor: () => Advisor,
    FOE_HP: () => FOE_HP,
    HP_FRAC: () => HP_FRAC,
    ROW_SIZES: () => ROW_SIZES,
    layoutLair: () => layoutLair,
    statsAt: () => statsAt
  });

  // core/src/calc.ts
  var AVG_IV = 15;
  var DYNAMAX_HP = 1.5;
  var FOE_HP = 4;
  var statAt = (base, level, hp = false) => {
    const core = Math.floor((2 * base + AVG_IV) * level / 100);
    return hp ? core + level + 10 : core + 5;
  };
  var MOD_KEYS = [null, "atk", "def", "spa", "spd", "spe"];
  var statsAt = (m) => m.stats.map((b, i) => {
    const v = statAt(b, m.level, i === 0);
    const k = MOD_KEYS[i];
    return k && m.mods?.[k] ? Math.floor(v * m.mods[k]) : v;
  });
  var stageMult = (s) => s >= 0 ? (2 + s) / 2 : 2 / (2 - s);
  function withStages(m, st) {
    if (!st) return m;
    const mods = { ...m.mods };
    let any = false;
    for (const k of Object.keys(st)) {
      const v = st[k] ?? 0;
      if (!v) continue;
      mods[k] = (mods[k] ?? 1) * stageMult(Math.max(-6, Math.min(6, v)));
      any = true;
    }
    return any ? { ...m, mods } : m;
  }
  var basePP = (m, moves) => m.moves.map((n) => moves[n]?.pp ?? 10);
  var displayName = (m) => `${m.form ? m.form + " " : ""}${m.name}${m.gmax ? " (G-Max)" : ""}`;
  function maxPower(bp, type) {
    if (bp <= 0) return 0;
    const fp = type === "fighting" || type === "poison";
    const rows = [[40, 90, 70], [50, 100, 75], [60, 110, 80], [70, 120, 85], [110, 130, 90], [140, 140, 95], [Infinity, 150, 100]];
    const r = rows.find(([m]) => bp <= m);
    return fp ? r[2] : r[1];
  }
  var MAX_MOVES = {
    normal: { name: "Max Strike", kind: "foe-debuff", text: "lowers the foe\u2019s Speed", stat: "spe" },
    fire: { name: "Max Flare", kind: "field", text: "sun for 5 turns" },
    water: { name: "Max Geyser", kind: "field", text: "rain for 5 turns" },
    electric: { name: "Max Lightning", kind: "field", text: "Electric Terrain for 5 turns" },
    grass: { name: "Max Overgrowth", kind: "field", text: "Grassy Terrain for 5 turns" },
    ice: { name: "Max Hailstorm", kind: "field", text: "hail for 5 turns" },
    fighting: { name: "Max Knuckle", kind: "team-buff", text: "raises your team\u2019s Attack", stat: "atk" },
    poison: { name: "Max Ooze", kind: "team-buff", text: "raises your team\u2019s Sp. Atk", stat: "spa" },
    ground: { name: "Max Quake", kind: "team-buff", text: "raises your team\u2019s Sp. Def", stat: "spd" },
    flying: { name: "Max Airstream", kind: "team-buff", text: "raises your team\u2019s Speed", stat: "spe" },
    psychic: { name: "Max Mindstorm", kind: "field", text: "Psychic Terrain for 5 turns" },
    bug: { name: "Max Flutterby", kind: "foe-debuff", text: "lowers the foe\u2019s Sp. Atk", stat: "spa" },
    rock: { name: "Max Rockfall", kind: "field", text: "sandstorm for 5 turns" },
    ghost: { name: "Max Phantasm", kind: "foe-debuff", text: "lowers the foe\u2019s Defense", stat: "def" },
    dragon: { name: "Max Wyrmwind", kind: "foe-debuff", text: "lowers the foe\u2019s Attack", stat: "atk" },
    dark: { name: "Max Darkness", kind: "foe-debuff", text: "lowers the foe\u2019s Sp. Def", stat: "spd" },
    steel: { name: "Max Steelspike", kind: "team-buff", text: "raises your team\u2019s Defense", stat: "def" },
    fairy: { name: "Max Starfall", kind: "field", text: "Misty Terrain for 5 turns" }
  };
  var GMAX_MOVES = {
    Butterfree: { type: "bug", name: "G-Max Befuddle", text: "poisons, paralyzes or sleeps the foe" },
    Kingler: { type: "water", name: "G-Max Foam Burst", text: "sharply lowers the foe\u2019s Speed" },
    Garbodor: { type: "poison", name: "G-Max Malodor", text: "poisons the foe" },
    Orbeetle: { type: "psychic", name: "G-Max Gravitas", text: "sets Gravity" },
    Coalossal: { type: "rock", name: "G-Max Volcalith", text: "chips the foe for 4 turns" },
    Sandaconda: { type: "ground", name: "G-Max Sandblast", text: "traps the foe in a sandstorm" },
    Toxtricity: { type: "electric", name: "G-Max Stun Shock", text: "poisons or paralyzes the foe" },
    Centiskorch: { type: "fire", name: "G-Max Centiferno", text: "traps and burns the foe over time" },
    Hatterene: { type: "fairy", name: "G-Max Smite", text: "confuses the foe" },
    Grimmsnarl: { type: "dark", name: "G-Max Snooze", text: "can put the foe to sleep" },
    Alcremie: { type: "fairy", name: "G-Max Finale", text: "heals your team a little" },
    Duraludon: { type: "dragon", name: "G-Max Depletion", text: "drains PP from the foe\u2019s last move" }
  };
  function maxMoveFor(m, mv) {
    const g = m.gmax ? GMAX_MOVES[m.name] : void 0;
    if (g && g.type === mv.type) return { name: g.name, text: g.text, kind: "gmax" };
    const i = MAX_MOVES[mv.type];
    return { name: i.name, text: i.text, kind: i.kind, stat: i.stat };
  }
  function typeMult(d, atk, def) {
    return def.reduce((p, t) => p * (d.chart[atk]?.[t] ?? 1), 1);
  }
  var IMMUNE = {
    Levitate: ["ground"],
    "Volt Absorb": ["electric"],
    "Lightning Rod": ["electric"],
    "Motor Drive": ["electric"],
    "Water Absorb": ["water"],
    "Storm Drain": ["water"],
    "Dry Skin": ["water"],
    "Flash Fire": ["fire"],
    "Sap Sipper": ["grass"]
  };
  var HALVED = { "Thick Fat": ["fire", "ice"], "Heatproof": ["fire"] };
  var ABILITY_HOLD = 0.65;
  var SLEEP_IMMUNE = /* @__PURE__ */ new Set(["Insomnia", "Vital Spirit", "Sweet Veil", "Comatose"]);
  var grounded = (m) => !m.types.includes("flying") && m.ability !== "Levitate" && !m.noGround;
  var TERRAIN_TYPE = { electric: "electric", grassy: "grass", psychic: "psychic", misty: "fairy" };
  var TERRAIN_NAME = { electric: "Electric Terrain", grassy: "Grassy Terrain", psychic: "Psychic Terrain", misty: "Misty Terrain" };
  var prioNow = (mv, att, terrain) => (mv.prio ?? 0) + (mv.name === "Grassy Glide" && terrain === "grassy" && grounded(att) ? 1 : 0);
  var prioBlocked = (mv, att, def, terrain) => terrain === "psychic" && prioNow(mv, att, terrain) > 0 && grounded(def);
  function hit(d, att, mv, def, o = {}) {
    const note = [];
    if (mv.cat === "status") return { frac: 0, mult: 1, stab: false, immune: null, note };
    let type = mv.type;
    if (att.ability === "Refrigerate" && type === "normal") type = "ice";
    const ter = o.terrain || null, attG = grounded(att), defG = grounded(def);
    let terBp = 1;
    if (ter && !o.asMax) {
      if (mv.name === "Terrain Pulse" && attG && TERRAIN_TYPE[ter]) {
        type = TERRAIN_TYPE[ter];
        terBp = 2;
        note.push(`${TERRAIN_NAME[ter]}: Terrain Pulse turns ${type}, 2\xD7`);
      }
      if (mv.name === "Rising Voltage" && ter === "electric" && defG) {
        terBp = 2;
        note.push("Electric Terrain: Rising Voltage 2\xD7");
      }
      if (mv.name === "Expanding Force" && ter === "psychic" && attG) {
        terBp = 1.5;
        note.push("Psychic Terrain: Expanding Force 1.5\xD7");
      }
    }
    let bp = mv.power * terBp;
    if (!bp) bp = o.asMax ? 70 : 0;
    if (!bp) bp = 60;
    const maxed = o.asMax ? maxPower(bp, type) : 0;
    let power = o.asMax ? maxed : bp;
    if (!o.asMax && mv.hits) power *= (mv.hits[0] + mv.hits[1]) / 2 > 2.5 ? 3.1 : (mv.hits[0] + mv.hits[1]) / 2;
    if (!o.asMax && att.ability === "Technician" && bp <= 60) power *= 1.5;
    const A = statsAt(att), D = statsAt(def);
    const physical = mv.cat === "physical";
    let atkStat = mv.name === "Body Press" ? A[2] : physical ? A[1] : A[3];
    if (physical && att.ability === "Huge Power") atkStat *= 2;
    const defStat = physical ? D[2] : D[4];
    let mult = typeMult(d, type, def.types);
    let immune = null;
    const shaky = !!att.boss;
    if (IMMUNE[def.ability]?.includes(type)) {
      if (shaky) {
        mult *= 1 - ABILITY_HOLD;
        note.push(`the boss\u2019s shockwave can switch off ${def.ability}`);
      } else {
        immune = def.ability;
        mult = 0;
      }
    }
    if (HALVED[def.ability]?.includes(type)) mult *= shaky ? 1 - 0.5 * ABILITY_HOLD : 0.5;
    if (mult > 1 && (def.ability === "Filter" || def.ability === "Prism Armor")) mult *= 0.75;
    const stab = att.types.includes(type);
    if (def.noGround && type === "ground") {
      immune = "Air Balloon";
      mult = 0;
    }
    let mod = mult * (stab ? att.ability === "Adaptability" ? 2 : 1.5 : 1) * 0.925;
    if (o.weather === "sun") {
      if (type === "fire") {
        mod *= 1.5;
        note.push("sun: fire 1.5\xD7");
      } else if (type === "water") {
        mod *= 0.5;
        note.push("sun: water \xBD");
      }
    }
    if (o.weather === "rain") {
      if (type === "water") {
        mod *= 1.5;
        note.push("rain: water 1.5\xD7");
      } else if (type === "fire") {
        mod *= 0.5;
        note.push("rain: fire \xBD");
      }
    }
    if (ter) {
      if (ter !== "misty" && TERRAIN_TYPE[ter] === type && attG) {
        mod *= 1.3;
        note.push(`${TERRAIN_NAME[ter]}: ${type} 1.3\xD7`);
      }
      if (ter === "misty" && type === "dragon" && defG) {
        mod *= 0.5;
        note.push("Misty Terrain: dragon \xBD");
      }
      if (ter === "grassy" && !o.asMax && ["Earthquake", "Bulldoze", "Magnitude"].includes(mv.name) && defG) {
        mod *= 0.5;
        note.push(`Grassy Terrain: ${mv.name} \xBD`);
      }
    }
    if (att.outMult && !o.asMax) mod *= att.outMult;
    if (att.seMult && mult >= 2) mod *= att.seMult;
    if (att.boostType === type) mod *= 1.2;
    if (att.gemType === type) mod *= 1.1;
    if (def.takenMult) mod *= def.takenMult;
    if (def.resistType === type && mult >= 2) mod *= 0.75;
    if (physical && def.ability === "Fur Coat") mod *= 0.5;
    if (!physical && def.ability === "Ice Scales") mod *= 0.5;
    if (def.ability === "Shadow Shield") {
      mod *= 0.5;
      note.push("Shadow Shield halves the first hit");
    }
    const base = Math.floor(Math.floor(2 * att.level / 5 + 2) * power * atkStat / defStat / 50) + 2;
    const frac = base * mod / (D[0] * (o.defHpMult ?? 1));
    return { frac, mult, stab, immune, note };
  }
  var isSpread = (mv) => mv.cat !== "status" && (mv.target === "all-other-pokemon" || mv.target === "all-opponents");
  var canSleep = (foe) => !SLEEP_IMMUNE.has(foe.ability);
  var multLabel = (m) => m === 0 ? "no effect" : m >= 4 ? "\xD74" : m >= 2 ? "\xD72" : m <= 0.25 ? "\xD7\xBC" : m <= 0.5 ? "\xD7\xBD" : "\xD71";

  // core/src/items.ts
  var typeBoost = (name, type) => ({
    name,
    text: `boosts ${type}-type moves by 20%`,
    apply: (m) => ({ ...m, boostType: type })
  });
  var taken = (m, k) => (m.takenMult ?? 1) * k;
  var out = (m, k) => (m.outMult ?? 1) * k;
  var seed = (name, terrain, type, stat) => ({
    name,
    pool: true,
    text: `+1 ${stat === "def" ? "Defense" : "Sp. Def"} once on ${terrain} Terrain`,
    apply: (m) => {
      const k = m.ability === `${terrain} Surge` ? 1.5 : m.moves.length && m.types.includes(type) ? 1.1 : 1;
      return k > 1 ? { ...m, mods: { ...m.mods, [stat]: k } } : m;
    },
    note: `Only matters if ${terrain} Terrain is up (your ${terrain === "Grassy" ? "Max Overgrowth" : terrain === "Misty" ? "Max Starfall" : terrain === "Electric" ? "Max Lightning" : "Max Mindstorm"}, a Surge ability, or a boss that sets it).`
  });
  var BACKPACKER = [
    { name: "Leftovers", pool: true, text: "restores a little HP every turn", apply: (m) => ({ ...m, takenMult: taken(m, 0.88) }) },
    { name: "Shell Bell", pool: true, text: "restores HP equal to part of the damage you deal", apply: (m) => ({ ...m, takenMult: taken(m, 0.92) }) },
    { name: "Sitrus Berry", pool: true, text: "restores 25% HP once when you drop below half", apply: (m) => ({ ...m, takenMult: taken(m, 0.92) }) },
    { name: "Lum Berry", pool: true, text: "cures one status condition", apply: (m) => ({ ...m, takenMult: taken(m, 0.97) }) },
    { name: "Leppa Berry", pool: true, text: "restores 10 PP once a move runs out", apply: (m) => ({ ...m, leppa: true }) },
    { name: "Life Orb", pool: true, text: "attacks hit 30% harder, but you lose 10% HP each time", apply: (m) => ({ ...m, outMult: out(m, 1.3), selfHit: 0.1 }) },
    { name: "Expert Belt", pool: true, text: "super effective moves hit 20% harder", apply: (m) => ({ ...m, seMult: 1.2 }) },
    { name: "Muscle Band", pool: true, text: "physical moves hit 10% harder", apply: (m) => ({ ...m, mods: { ...m.mods, atk: 1.1 } }) },
    { name: "Wise Glasses", pool: true, text: "special moves hit 10% harder", apply: (m) => ({ ...m, mods: { ...m.mods, spa: 1.1 } }) },
    { name: "Wide Lens", pool: true, text: "moves are 10% more accurate", apply: (m) => ({ ...m, accMult: 1.1 }) },
    { name: "Normal Gem", pool: true, text: "your first Normal-type move hits 30% harder, then it is used up", apply: (m) => ({ ...m, gemType: "normal" }) },
    { name: "Weakness Policy", pool: true, text: "sharply raises Attack and Sp. Atk when hit super effectively (once)", apply: (m) => ({ ...m, outMult: out(m, 1.06) }) },
    { name: "Blunder Policy", pool: true, text: "sharply raises Speed after you miss (once)", apply: (m) => m },
    { name: "Quick Claw", pool: true, text: "sometimes lets you move first", apply: (m) => ({ ...m, outMult: out(m, 1.02) }) },
    { name: "Focus Sash", pool: true, text: "survives one hit that would knock you out from full HP", apply: (m) => ({ ...m, sash: true }) },
    { name: "Focus Band", pool: true, text: "10% chance to survive a hit that would knock you out", apply: (m) => ({ ...m, takenMult: taken(m, 0.96) }) },
    { name: "Bright Powder", pool: true, text: "foes\u2019 moves miss slightly more", apply: (m) => ({ ...m, takenMult: taken(m, 0.93) }) },
    { name: "Eviolite", pool: true, text: "raises Defense and Sp. Def by 50% on Pok\xE9mon that can still evolve", apply: (m) => m.nfe ? { ...m, mods: { ...m.mods, def: 1.5, spd: 1.5 } } : m },
    { name: "White Herb", pool: true, text: "undoes your stat drops once", apply: (m) => ({ ...m, takenMult: taken(m, 0.99) }) },
    seed("Electric Seed", "Electric", "electric", "def"),
    seed("Grassy Seed", "Grassy", "grass", "def"),
    seed("Misty Seed", "Misty", "fairy", "spd"),
    seed("Psychic Seed", "Psychic", "psychic", "spd")
  ];
  var OTHER = [
    { name: "Choice Band", text: "raises Attack by 50% but locks you into one move (Dynamax unlocks it)", apply: (m) => ({ ...m, mods: { ...m.mods, atk: 1.5 }, lock: true }) },
    { name: "Choice Specs", text: "raises Sp. Atk by 50% but locks you into one move (Dynamax unlocks it)", apply: (m) => ({ ...m, mods: { ...m.mods, spa: 1.5 }, lock: true }) },
    { name: "Choice Scarf", text: "raises Speed by 50% but locks you into one move (Dynamax unlocks it)", apply: (m) => ({ ...m, mods: { ...m.mods, spe: 1.5 }, lock: true }) },
    { name: "Assault Vest", text: "raises Sp. Def by 50% but you can\u2019t use status moves", apply: (m) => ({ ...m, mods: { ...m.mods, spd: 1.5 }, noStatus: true }) },
    { name: "Scope Lens", text: "raises critical hit chance", apply: (m) => ({ ...m, outMult: out(m, 1.05) }) },
    { name: "Rocky Helmet", text: "hurts foes that hit you with contact moves", apply: (m) => ({ ...m, takenMult: taken(m, 0.98) }) },
    { name: "Air Balloon", text: "immune to Ground-type moves until hit by another attack", apply: (m) => ({ ...m, noGround: true }) },
    { name: "Black Sludge", text: "restores HP each turn for Poison types, hurts others", apply: (m) => ({ ...m, takenMult: taken(m, m.types.includes("poison") ? 0.9 : 1.06) }) },
    typeBoost("Charcoal", "fire"),
    typeBoost("Mystic Water", "water"),
    typeBoost("Magnet", "electric"),
    typeBoost("Miracle Seed", "grass"),
    typeBoost("Never-Melt Ice", "ice"),
    typeBoost("Black Belt", "fighting"),
    typeBoost("Poison Barb", "poison"),
    typeBoost("Soft Sand", "ground"),
    typeBoost("Sharp Beak", "flying"),
    typeBoost("Twisted Spoon", "psychic"),
    typeBoost("Silver Powder", "bug"),
    typeBoost("Hard Stone", "rock"),
    typeBoost("Spell Tag", "ghost"),
    typeBoost("Dragon Fang", "dragon"),
    typeBoost("Black Glasses", "dark"),
    typeBoost("Metal Coat", "steel"),
    typeBoost("Fairy Feather", "fairy"),
    typeBoost("Silk Scarf", "normal")
  ];
  var ITEMS = [...BACKPACKER, ...OTHER];
  var ITEM_BY_NAME = new Map(ITEMS.map((i) => [i.name, i]));
  var POOL_NAMES = BACKPACKER.map((i) => i.name);
  function withItem(m, name) {
    const it = name ? ITEM_BY_NAME.get(name) : void 0;
    return it ? { ...it.apply(m), item: name } : m;
  }

  // core/src/types.ts
  var HP_FRAC = { full: 1, green: 0.7, yellow: 0.35, red: 0.12, fainted: 0 };
  var LIVES = 4;
  var ROW_SIZES = [2, 4, 4, 1];
  var isFilled = (o) => !!(o.mon || o.type || o.event);

  // core/src/advisor.ts
  var FIGHT_TURNS = 5;
  var BOSS_TURNS = 8;
  var WIPE_KEEP = { regular: 0.85, boss: 0.6 };
  var hpWeight = (hearts) => hearts == null ? 0.6 : hearts <= 1 ? 0.9 : hearts === 2 ? 0.75 : hearts === 3 ? 0.6 : 0.5;
  var STATUS_FACTOR = { brn: 0.85, par: 0.85, psn: 0.9, slp: 0.75, frz: 0.75 };
  var statusFactor = (st) => st ? STATUS_FACTOR[st] : 1;
  var SELF_TARGETS = ["user", "users-field", "user-and-allies", "ally", "user-or-ally", "entire-field"];
  var ppCostVs = (foe, mv) => foe?.ability === "Pressure" && (!SELF_TARGETS.includes(mv.target) || mv.name === "Imprison" || mv.name === "Snatch") ? 2 : 1;
  var hpFactor = (hp, hearts) => hp <= 0 ? 0.1 : 1 - hpWeight(hearts) * (1 - hp);
  function failsNow(n, c) {
    switch (n) {
      case "Steel Roller":
        return c.terrain ? null : "fails: no terrain on the field";
      case "Dream Eater":
        return c.foeStatus === "slp" ? null : "fails: the foe is not asleep";
      case "Belch":
        return "fails: you have not eaten a Berry";
      case "Last Resort":
        return "fails until you have used every other move";
      case "Poltergeist":
        return "fails: the foe holds no item";
      case "Spit Up":
      case "Swallow":
        return "fails: nothing stockpiled";
      case "Natural Gift":
      case "Fling":
        return "fails: no held item";
      case "Fake Out":
      case "First Impression":
        return (c.turn ?? 1) <= 1 ? null : "only works on your first turn out";
      case "Synchronoise":
        return c.myTypes && c.foeTypes && c.myTypes.some((t) => c.foeTypes.includes(t)) ? null : "fails: the foe shares no type with you";
    }
    return null;
  }
  var SIDE_TURNS = { Reflect: 5, "Light Screen": 5, "Aurora Veil": 5, Safeguard: 5, Mist: 5, "Lucky Chant": 5, Tailwind: 4 };
  var ONCE = /* @__PURE__ */ new Set(["Focus Energy", "Ingrain", "Aqua Ring", "Leech Seed", "Perish Song", "Mean Look", "Block", "Spider Web", "Stealth Rock", "Spikes", "Toxic Spikes", "Sticky Web", "Imprison", "Laser Focus"]);
  var WEATHER_OF = { "Sunny Day": "sun", "Rain Dance": "rain", Sandstorm: "sand", Hail: "hail" };
  var TERRAIN_OF = { "Electric Terrain": "electric", "Grassy Terrain": "grassy", "Misty Terrain": "misty", "Psychic Terrain": "psychic" };
  function noEffectNow(n, c) {
    const used = c.used ?? [];
    const last = (mine) => used.filter((u) => u.move === n && (mine === null || !!u.mine === mine)).reduce((a, u) => Math.max(a, u.turn), -99);
    if (SIDE_TURNS[n]) {
      const t = last(null), left = t + SIDE_TURNS[n] - c.turn;
      if (left > 0) return `already up: ${left} more turn${left === 1 ? "" : "s"}`;
    }
    if (n === "Future Sight" || n === "Doom Desire") {
      const t = last(true);
      if (c.turn - t <= 2) return `fails: your ${n} lands at the end of turn ${t + 2}`;
    }
    if (n === "Trick Room" && c.turn - last(null) < 5) return "already up: using it again ends it";
    if (n === "Yawn" && c.turn - last(true) <= 1) return "fails: the foe is already drowsy";
    if (ONCE.has(n) && last(true) > -99) return "already used this fight: it does nothing more";
    if (WEATHER_OF[n] && c.weather === WEATHER_OF[n]) return `fails: it is already ${n === "Sunny Day" ? "sunny" : n === "Rain Dance" ? "raining" : n === "Hail" ? "hailing" : "a sandstorm"}`;
    if (TERRAIN_OF[n] && c.terrain === TERRAIN_OF[n]) return "fails: that terrain is already up";
    return null;
  }
  var TWO_TURN = /* @__PURE__ */ new Set(["Solar Beam", "Skull Bash", "Sky Attack", "Meteor Beam", "Hyper Beam", "Giga Impact", "Dive", "Dig", "Fly", "Bounce", "Solar Blade", "Phantom Force", "Shadow Force", "Razor Wind", "Sky Drop"]);
  var TURN_LIMIT = 10;
  var SEMI_INVULNERABLE = /* @__PURE__ */ new Set(["Dive", "Dig", "Fly", "Bounce", "Phantom Force", "Shadow Force"]);
  var twoTurnLabel = (n) => ["Hyper Beam", "Giga Impact"].includes(n) ? "two-turn move: you lose the next turn recharging" : SEMI_INVULNERABLE.has(n) ? "two-turn move: you hide this turn and hit next turn" : "two-turn move: charges this turn, hits next turn";
  var sigmoid = (x) => 100 / (1 + Math.exp(-x));
  var mean = (a) => a.length ? a.reduce((s, x) => s + x, 0) / a.length : 0;
  var hpStat = (m) => statsAt(m)[0];
  var SUN_ONE_TURN = /* @__PURE__ */ new Set(["Solar Beam", "Solar Blade"]);
  var Advisor = class {
    constructor(d) {
      this.d = d;
      this.moveMap = new Map(Object.entries(d.moves));
      this.byId = new Map([...d.rentals, ...d.bosses].map((m) => [m.id, m]));
      this.pool = d.rentals;
    }
    mc = /* @__PURE__ */ new Map();
    gc = /* @__PURE__ */ new Map();
    moveMap;
    byId;
    pool;
    /** Ditto copies the foe it faces (types, moves, stats other than HP, ability), so judge it as that. */
    tf(me, foe) {
      if (me.ability !== "Imposter") return me;
      return { ...foe, id: me.id, name: me.name, form: me.form, gmax: false, level: me.level, boss: false, stats: [me.stats[0], ...foe.stats.slice(1)] };
    }
    mon = (id) => id ? this.byId.get(id) : void 0;
    move = (n) => this.moveMap.get(n);
    damaging(m) {
      return m.moves.map(this.move).filter((x) => x && x.cat !== "status");
    }
    // ---------------------------------------------------------------- single moves
    /** How much a damaging move is worth in a normal turn, as a fraction of the foe's HP (accuracy and drawbacks included). */
    attackValue(me, mv, foe, asMax = false, now) {
      const h = hit(this.d, me, mv, foe, { asMax, weather: now?.weather, terrain: now?.terrain });
      let v = h.frac * (asMax ? 1 : Math.min(1, (mv.acc ?? 100) / 100 * (me.accMult ?? 1)));
      if (!asMax && TWO_TURN.has(mv.name) && !(now?.weather === "sun" && SUN_ONE_TURN.has(mv.name))) v *= SEMI_INVULNERABLE.has(mv.name) ? 0.65 : 0.55;
      if (!asMax && failsNow(mv.name, { turn: 2, ...now, myTypes: me.types, foeTypes: foe.types })) v = 0;
      if (!asMax && prioBlocked(mv, me, foe, now?.terrain)) v = 0;
      if (!asMax && mv.name === "Sucker Punch") v *= 0.8;
      let doubled = false;
      if (!asMax && ["Payback", "Revenge", "Avalanche"].includes(mv.name) && !(now?.beforeFoe ?? statsAt(me)[5] >= statsAt(foe)[5])) {
        v *= mv.name === "Payback" ? 2 : 1.35;
        doubled = mv.name === "Payback";
      }
      let self = 0;
      if (!asMax && h.frac > 0) {
        if ((mv.drain ?? 0) < 0) self += h.frac * hpStat(foe) / statsAt(me)[0] * (-mv.drain / 100);
        if (me.selfHit) self += me.selfHit;
        if (self > 0) v *= 1 - Math.min(0.5, 0.6 * self);
      }
      return { v, h, self, doubled };
    }
    /**
     * What the calc expects one landed hit to take off the foe's HP bar (0 to 1), for the damage log: `moveText` is the move as the
     * battle text names it ("Crunch", "Max Darkness"). A Max Move is matched to the move it came from; null when that is ambiguous.
     */
    predictHit(attId, moveText, foeId, o = {}) {
      const a0 = this.mon(attId), f0 = this.mon(foeId);
      if (!a0 || !f0) return null;
      const keep = (st, sign) => st ? Object.fromEntries(Object.entries(st).filter(([, v]) => !o.crit || (v ?? 0) * sign > 0)) : null;
      const att = withStages(this.tf(a0, f0), keep(o.atkStages, 1)), foe = withStages(f0, keep(o.foeStages, -1));
      const extra = (mv) => {
        let k = o.crit ? 1.5 : 1;
        if (o.burned && mv.cat === "physical" && att.ability !== "Guts") k *= 0.5;
        if (o.helped) k *= 1.5;
        const scr = o.screens ?? [];
        if (!o.crit && (scr.includes("veil") || (mv.cat === "physical" ? scr.includes("reflect") : scr.includes("light")))) k *= 2732 / 4096;
        return k;
      };
      const key = moveText.toLowerCase().replace(/[^a-z]/g, "");
      const direct = att.moves.map(this.move).find((mv) => mv && mv.cat !== "status" && mv.name.toLowerCase().replace(/[^a-z]/g, "") === key);
      if (direct) return { frac: hit(this.d, att, direct, foe, { weather: o.weather, terrain: o.terrain }).frac * extra(direct) / FOE_HP, move: direct.name, asMax: false };
      if (!/^(g-?)?max/.test(moveText.trim().toLowerCase())) return null;
      const outs = this.damaging(att).filter((mv) => maxMoveFor(att, mv).name.toLowerCase().replace(/[^a-z]/g, "") === key).map((mv) => ({ mv, frac: hit(this.d, att, mv, foe, { asMax: true, weather: o.weather, terrain: o.terrain }).frac * extra(mv) / FOE_HP }));
      if (!outs.length || outs.some((x) => Math.abs(x.frac - outs[0].frac) > 5e-3)) return null;
      return { frac: outs[0].frac, move: outs[0].mv.name, asMax: true };
    }
    /** Spread moves from the foe that would hit your whole team. */
    foeSpread(foe) {
      return this.damaging(foe).filter(isSpread);
    }
    // ---------------------------------------------------------------- support moves
    supportOptions(me, foe, c) {
      const out2 = [];
      if (me.noStatus) return out2;
      const turn = c.turn ?? 1, myHp = c.myHp ?? 1, ally = c.lowestAllyHp ?? 1;
      const keep = foe?.boss ? WIPE_KEEP.boss : WIPE_KEEP.regular;
      const wipeNote = foe?.boss ? " (the boss can wipe stat changes)" : "";
      const up = Math.max(c.stages?.atk ?? 0, c.stages?.spa ?? 0), bulk = Math.max(c.stages?.def ?? 0, c.stages?.spd ?? 0);
      const foeDown = Math.min(c.foeStages?.def ?? 0, c.foeStages?.spd ?? 0);
      const spread = foe ? this.foeSpread(foe).length > 0 : false;
      const physFoe = foe ? this.damaging(foe).filter((m) => m.cat === "physical").length : 0;
      const specFoe = foe ? this.damaging(foe).filter((m) => m.cat === "special").length : 0;
      for (const n of me.moves) {
        const m = this.move(n);
        if (!m || m.cat !== "status") continue;
        const acc = (m.acc ?? 100) / 100;
        const add = (k, label, why) => k > 0.02 && out2.push({ move: n, label, k: Math.min(1, k), why });
        const stat = m.stat ?? [];
        const drops = (s) => stat.some(([x, c2]) => s.includes(x) && c2 < 0);
        const rises = (s) => stat.some(([x, c2]) => s.includes(x) && c2 > 0);
        switch (n) {
          case "Wide Guard":
            add(spread ? 0.5 + 0.15 * c.allies : 0, "Wide Guard", spread ? "blocks the foe\u2019s spread attacks for the whole team" : "");
            continue;
          case "Helping Hand":
            add(c.allies ? 0.3 + 0.1 * c.humans : 0, "Helping Hand", "boosts an ally\u2019s next attack by 50%");
            continue;
          case "Follow Me":
          case "Rage Powder":
            add(c.allies ? 0.25 : 0, "Redirect", "pulls single-target attacks onto you");
            continue;
          case "Light Screen":
            add(0.2 + 0.1 * c.allies + (specFoe >= 2 ? 0.15 : 0), "Light Screen", "halves special damage to your team");
            continue;
          case "Reflect":
            add(0.2 + 0.1 * c.allies + (physFoe >= 2 ? 0.15 : 0), "Reflect", "halves physical damage to your team");
            continue;
          case "Aurora Veil":
            add(0.1, "Aurora Veil", "needs hail to work");
            continue;
          case "Tailwind":
            add(0.2 + 0.1 * c.allies, "Tailwind", "doubles your team\u2019s Speed");
            continue;
          case "Heal Pulse":
          case "Floral Healing":
            add(c.allies ? 0.6 * (1 - ally) : 0, "Heal an ally", "restores half of an ally\u2019s HP");
            continue;
          case "Life Dew":
            add(0.45 * (1 - Math.min(myHp, ally)), "Heal the team", "heals you and your allies a little");
            continue;
          case "Aromatherapy":
            add(0.1, "Cure status", "cures the team\u2019s status conditions");
            continue;
          case "Haze":
            add(0.1, "Haze", "wipes all stat changes");
            continue;
          case "Coaching":
            add(c.allies ? (0.25 + 0.1 * c.humans) * keep : 0, "Coaching", "raises your team\u2019s Attack and Defense" + wipeNote);
            continue;
          case "Howl":
            add((0.2 + 0.1 * c.allies) * keep, "Howl", "raises your team\u2019s Attack" + wipeNote);
            continue;
          case "Instruct":
            add(c.humans ? 0.25 : 0, "Instruct", "lets an ally attack twice");
            continue;
          case "Taunt":
          case "Disable":
          case "Torment":
          case "Encore":
          case "Gastro Acid":
            add(0, "", "");
            continue;
          case "Endure":
          case "Substitute":
          case "Magic Coat":
            add(0.1, "Defensive", "a defensive stall");
            continue;
          case "Yawn":
            if (foe && canSleep(foe)) add(0.5, "Sleep", "puts the foe to sleep a turn later");
            continue;
          default:
        }
        if (c.foeStatus && ["sleep", "paralysis", "burn", "poison"].includes(m.ail ?? "")) continue;
        if (m.ail === "sleep") {
          if (foe && !canSleep(foe)) continue;
          add(0.75 * acc, "Sleep", `puts the foe to sleep (${Math.round(acc * 100)}% accurate)`);
          continue;
        }
        if (m.ail === "paralysis") {
          add(0.45 * acc, "Paralysis", "paralyzes the foe so it loses turns and speed");
          continue;
        }
        if (m.ail === "burn") {
          add(physFoe >= 2 ? 0.45 * acc : 0.25 * acc, "Burn", "burns the foe, cutting its physical attacks");
          continue;
        }
        if (m.ail === "poison") {
          add(0.3 * acc, "Poison", "poisons the foe");
          continue;
        }
        if (m.ail === "confusion") {
          add(0.2 * acc, "Confuse", "confuses the foe");
          continue;
        }
        if (m.heal && m.target === "user") {
          add(0.5 * (1 - myHp) + 0.05, "Recover", "heals you");
          continue;
        }
        if (["Recover", "Milk Drink", "Synthesis", "Shore Up", "Strength Sap", "Roost", "Slack Off", "Soft-Boiled", "Moonlight", "Morning Sun", "Wish"].includes(n)) {
          add(myHp < 0.5 ? 0.9 * (1 - myHp) + 0.2 : 0.5 * (1 - myHp) + 0.05, "Recover", "heals you (a faint costs a heart)");
          continue;
        }
        if (["Aqua Ring", "Ingrain"].includes(n)) {
          add(0.2 * (1 - myHp) + 0.05, "Recover", "heals a little every turn");
          continue;
        }
        if (m.target === "selected-pokemon" || m.target === "all-opponents") {
          if (drops(["defense", "special-defense", "def"])) {
            add(0.45 * acc * (foeDown <= -2 ? 0.3 : 1), "Lower defense", "makes the foe take more damage");
            continue;
          }
          if (drops(["attack", "special-attack"])) {
            add(0.35 * acc, "Lower offense", "makes the foe hit softer");
            continue;
          }
          if (drops(["speed"])) {
            add(0.1 * acc, "Lower speed", "slows the foe");
            continue;
          }
        }
        if (m.target === "user") {
          const off = rises(["attack", "special-attack"]);
          if (off) {
            const gain = Math.max(0, ...stat.filter(([x, c2]) => ["attack", "special-attack"].includes(x) && c2 > 0).map(([, c2]) => c2));
            const sm = (st) => st >= 0 ? (2 + st) / 2 : 2 / (2 - st);
            const g = sm(Math.min(6, up + gain)) / sm(up);
            const later = Math.max(0, (c.turnsLeft ?? (turn <= 4 ? 3 : 1)) - 1);
            const k = (g - 1) * later * keep * 0.7;
            add(Math.min(1.4, k), "Attack boost", (up >= 2 ? `already +${up}; ` : "") + `raises your offense \xD7${g.toFixed(1)} for the ~${later} turn${later === 1 ? "" : "s"} left` + wipeNote);
            continue;
          }
          if (rises(["defense", "special-defense"])) {
            add(0.3 * keep * (bulk >= 2 ? 0.4 : 1), "Defense boost", "raises your Defense" + wipeNote);
            continue;
          }
          if (rises(["speed"])) {
            add(0.15 * keep, "Speed boost", "raises your Speed");
            continue;
          }
        }
        if (["Sunny Day", "Rain Dance", "Sandstorm", "Electric Terrain", "Grassy Terrain", "Gravity", "Trick Room", "Magic Room", "Wonder Room"].includes(n)) {
          add(0.1, "Field", "changes the field");
          continue;
        }
        add(0.05, "Utility", m.effect.slice(0, 70));
      }
      return out2.sort((a, b) => b.k - a.k);
    }
    // ---------------------------------------------------------------- matchups
    /** How well `me` does against `foe` over a fight, 0 to 100 (50 is even). Offense is a mix of normal and Max Moves; danger is the foe's Max Moves landing on you. */
    matchup(me, foe, c = { allies: 0, humans: 0 }, pp) {
      me = this.tf(me, foe);
      const ppKey = pp ? pp.join(",") : "";
      const key = `${me.id}|${me.item ?? ""}|${foe.id}|${c.allies}|${c.humans}|${c.cpu ? 1 : 0}|${ppKey}`;
      const got = this.mc.get(key);
      if (got !== void 0) return got;
      const off = this.offense(me, foe, pp, !!c.cpu) * (me.lock ? 0.88 : 1);
      const dh = this.damaging(foe).map((mv) => hit(this.d, foe, mv, me, { asMax: true }));
      const dm = dh.map((h) => h.frac);
      let danger = dm.length ? 0.5 * mean(dm) + 0.5 * Math.max(...dm) : 0.3;
      if (me.sash && dm.length && Math.max(...dm) >= 1) danger *= 0.75;
      let surv = 0;
      if (dm.length && !(this.mon(me.id)?.name === "Ditto")) {
        const worst = Math.max(...dm), tko = 1 / Math.max(worst, 0.05);
        surv = 0.35 * Math.max(0, FIGHT_TURNS - tko);
        if (dh.some((h) => h.mult >= 2 && h.stab)) surv += 0.3;
        if (worst >= 0.4 && statsAt(foe)[5] >= statsAt(me)[5]) surv += 0.15;
        if (off >= 0.8 * worst) surv *= 0.3;
      }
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
    offense(me, foe, pp, noMax = false) {
      const wm = noMax ? 0 : 0.35, wn = 1 - wm;
      const rows = me.moves.map((n, i) => ({ mv: this.move(n), i })).filter((x) => x.mv && x.mv.cat !== "status").map(({ mv, i }) => {
        const vn = this.attackValue(me, mv, foe).v, vm = this.attackValue(me, mv, foe, true).v;
        return { vn, vm, v: wn * vn + wm * vm, left: pp ? Math.ceil(Math.max(0, pp[i] ?? mv.pp) / ppCostVs(foe, mv)) : Infinity };
      });
      if (!rows.length) return 0;
      if (!pp) return wn * Math.max(...rows.map((r) => r.vn)) + wm * Math.max(...rows.map((r) => r.vm));
      rows.sort((a, b) => b.v - a.v);
      if (me.leppa) {
        const dry = rows.find((r) => r.left < FIGHT_TURNS);
        if (dry) dry.left += 10;
      }
      let turns = FIGHT_TURNS, sum = 0;
      for (const r of rows) {
        const t = Math.min(turns, r.left);
        sum += t * r.v;
        turns -= t;
        if (!turns) break;
      }
      sum += turns * 0.02;
      const ideal = wn * Math.max(...rows.map((r) => r.vn)) + wm * Math.max(...rows.map((r) => r.vm));
      return Math.min(ideal, sum / FIGHT_TURNS);
    }
    /** PP left for each move: the stored list, or full PP. */
    ppOf(m, pp) {
      const b = basePP(m, this.d.moves);
      return pp ? b.map((x, i) => Math.min(x, Math.max(0, pp[i] ?? x))) : b;
    }
    /** A rough PP list for a teammate whose moves you can't see: one PP per turn, spread over its attacks. */
    guessPP(m, turns) {
      const b = basePP(m, this.d.moves);
      const atk = m.moves.map((n, i) => this.move(n)?.cat !== "status" ? i : -1).filter((i) => i >= 0);
      if (!turns || !atk.length) return b;
      const sh = this.bestShare(m);
      const w = atk.map((i) => 0.1 + (sh.get(m.moves[i]) ?? 0));
      const tot = w.reduce((a, x) => a + x, 0);
      const out2 = b.slice();
      let rest = turns;
      for (let round = 0; round < 3 && rest > 0.5; round++) {
        let spent = 0;
        atk.forEach((i, j) => {
          const u = Math.min(out2[i], rest * w[j] / tot);
          out2[i] -= u;
          spent += u;
        });
        rest -= spent;
      }
      return out2.map((x) => Math.max(0, Math.round(x)));
    }
    /** PP used up by one fight: FIGHT_TURNS turns on the hardest-hitting attacks, best first. */
    spendFight(m, pp) {
      const out2 = pp.slice();
      const order = m.moves.map((n, i) => ({ i, mv: this.move(n) })).filter((x) => x.mv && x.mv.cat !== "status").map((x) => ({ i: x.i, p: (x.mv.power || 60) * (m.types.includes(x.mv.type) ? 1.5 : 1) * ((x.mv.acc ?? 100) / 100) })).sort((a, b) => b.p - a.p);
      let t = FIGHT_TURNS;
      for (const o of order) {
        const u = Math.min(t, out2[o.i]);
        out2[o.i] -= u;
        t -= u;
        if (!t) break;
      }
      return out2;
    }
    bs = /* @__PURE__ */ new Map();
    /** Which of its attacks is the best one against what a regular fight may bring: the share of possible opponents each move is best against. */
    bestShare(me) {
      const key = `${me.id}|${me.item ?? ""}`;
      let got = this.bs.get(key);
      if (got) return got;
      const cnt = /* @__PURE__ */ new Map();
      const mvs = this.damaging(me);
      let tot = 0;
      for (const f of this.pool) {
        if (f.id === me.id) continue;
        let best = null, bv = 0;
        for (const mv of mvs) {
          const v = this.attackValue(me, mv, f).v;
          if (v > bv) {
            bv = v;
            best = mv.name;
          }
        }
        if (best) {
          cnt.set(best, (cnt.get(best) ?? 0) + 1);
          tot++;
        }
      }
      got = new Map([...cnt].map(([n, c]) => [n, c / Math.max(1, tot)]));
      this.bs.set(key, got);
      return got;
    }
    typePool(t) {
      return this.pool.filter((m) => m.types.includes(t));
    }
    matchVsType(me, t, c, pp) {
      const p = this.typePool(t);
      return p.length ? mean(p.map((f) => this.matchup(me, f, c, pp))) : 50;
    }
    bp = /* @__PURE__ */ new Map();
    /**
     * How it does against the legendary, as a percentile of every rental (0-100). Against a boss the plain matchup is close to 0 for
     * almost everyone (the boss has far more HP), so its small differences were swamped by the regular-fight score; ranking against the
     * other rentals keeps a real advantage (Dark vs Ghost) visible.
     */
    bossScore(me, boss, c, pp) {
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
      return 100 * (lo + hi) / 2 / Math.max(1, pool.length);
    }
    /** The average over everything it might meet in the three regular fights. */
    generic(me, c = { allies: 0, humans: 0 }) {
      const key = `${me.id}|${me.item ?? ""}|${c.allies}|${c.humans}|${c.cpu ? 1 : 0}`;
      const got = this.gc.get(key);
      if (got !== void 0) return got;
      const v = mean(this.pool.filter((f) => f.id !== me.id).map((f) => this.matchup(me, f, c)));
      this.gc.set(key, v);
      return v;
    }
    /** Share of possible opponents it is ahead against. */
    ahead(me, c = { allies: 0, humans: 0 }) {
      const p = this.pool.filter((f) => f.id !== me.id);
      return p.filter((f) => this.matchup(me, f, c) >= 55).length / p.length;
    }
    // ---------------------------------------------------------------- planning
    weights(plan) {
      if (plan.legendNext) return { boss: 1, next: 0, gen: 0 };
      if (plan.next?.mon) return { boss: 0.35, next: 0.4, gen: 0.25 };
      if (plan.next?.type) return { boss: 0.35, next: 0.25, gen: 0.4 };
      return { boss: 0.4, next: 0, gen: 0.6 };
    }
    /** Overall worth of a Pokémon for what is still to come, scaled by how healthy it is. */
    value(me, hp, plan, pp) {
      const c = { allies: plan.allies, humans: plan.humans };
      const w = this.weights(plan);
      let next = 0;
      if (w.next) {
        const nm = this.mon(plan.next?.mon);
        next = nm ? this.matchup(me, nm, c, pp) : plan.next?.type ? this.matchVsType(me, plan.next.type, c) : 0;
      }
      let bossPP = pp ?? null;
      if (pp && !plan.legendNext) for (let k = 0; k < Math.max(1, plan.fightsLeft ?? 1); k++) bossPP = this.spendFight(me, bossPP);
      const bl = plan.bossAlt && plan.bossAlt.length > 1 ? plan.bossAlt : [plan.boss];
      const raw = w.boss * mean(bl.map((b) => this.bossScore(me, b, c, bossPP))) + w.next * next + w.gen * this.generic(me, c);
      return raw * hpFactor(hp, plan.hearts);
    }
    /** Rank the Pokémon on offer at the start of the run. */
    rankPicks(ids, plan) {
      const c = { allies: plan.allies, humans: plan.humans };
      const rows = ids.map((id) => {
        const m = this.mon(id);
        return { id, mon: m, value: this.value(m, 1, plan), reasons: this.explain(m, plan), ahead: this.ahead(m, c) };
      });
      return rows.sort((a, b) => b.value - a.value);
    }
    /** Short reasons for a Pokémon's standing against the plan. */
    explain(me, plan) {
      const c = { allies: plan.allies, humans: plan.humans };
      if (plan.bossAlt && plan.bossAlt.length > 1) {
        const pct2 = Math.round(this.ahead(me, c) * 100);
        const n = plan.bossAlt.length;
        const good = plan.bossAlt.filter((b) => this.bossScore(me, b, c) >= 50).length;
        return [`above average against ${good} of the ${n} possible bosses`, pct2 >= 55 ? `good against about ${pct2}% of the den's other foes` : `good against only about ${pct2}% of the den's other foes`];
      }
      me = this.tf(me, plan.boss);
      const r = [];
      const boss = plan.boss;
      let best = null;
      for (const mv of this.damaging(me)) {
        const h = hit(this.d, me, mv, boss);
        if (!best || h.frac * ((mv.acc ?? 100) / 100) > best.h.frac * ((this.move(best.n).acc ?? 100) / 100)) best = { n: mv.name, h };
      }
      if (best) {
        if (best.h.immune) r.push(`${best.n} does nothing to ${boss.name} (${best.h.immune})`);
        else if (best.h.mult >= 2) r.push(`${best.n} hits ${boss.name} ${multLabel(best.h.mult)}${best.h.stab ? " with STAB" : ""}`);
        else if (best.h.mult < 1) r.push(`its best attack on ${boss.name} is resisted`);
        else r.push(`${best.n} is its best answer to ${boss.name}`);
      }
      const bm = this.damaging(boss);
      const weak = bm.filter((mv) => hit(this.d, boss, mv, me, { asMax: true }).mult >= 2);
      const res = bm.filter((mv) => hit(this.d, boss, mv, me, { asMax: true }).mult < 1);
      if (weak.length) r.push(`${weak.map((m) => m.name).join(" and ")} hit${weak.length > 1 ? "" : "s"} it super effectively`);
      else if (res.length) r.push(`it resists ${res.map((m) => m.name).join(" and ")}`);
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
    adviseSwap(candId, team, plan, source) {
      const cand = this.mon(candId);
      const vc = this.value(cand, 1, plan, this.ppOf(cand));
      const rows = team.filter((m) => m.mon).map((m) => {
        const cur = withItem(this.mon(m.mon), m.item);
        const pp = this.memberPP(m);
        const hpNow = m.hp === "fainted" ? HP_FRAC[m.hp] : plan.healNext ? Math.min(1, HP_FRAC[m.hp] + 0.5) : HP_FRAC[m.hp];
        const cv = this.value(cur, hpNow, plan, pp) * statusFactor(m.status);
        const why = this.swapWhy(cur, m.hp, cand, plan, pp);
        if (m.status) why.unshift(`their Pok\xE9mon has a status condition (${m.status.toUpperCase()})`);
        const even = vc - this.value(cur, 1, plan, pp) * statusFactor(m.status);
        const hurt = !plan.healNext && (m.hp === "red" || m.hp === "fainted" || m.hp === "yellow" && (plan.hearts ?? 4) <= 2);
        const gain = vc - cv;
        const pg = this.runPercent(cand, plan) - this.runPercent(this.mon(m.mon), plan);
        const lowPP = !!this.ppWarning(cur, pp, plan.boss) && !(plan.bossAlt && plan.bossAlt.length > 1);
        const override = hurt || !!m.status || lowPP;
        const fresh = !override && gain >= 3 && pg < 2;
        if (fresh) why.push(`${displayName(cur)} is ahead at full health: this swap only buys fresh HP`);
        if (override && source === "claim") why.unshift(hurt ? "the verdict counts their Pok\xE9mon\u2019s low HP, not just the grades" : m.status ? "the verdict counts their Pok\xE9mon\u2019s status condition, not just the grades" : "the verdict counts their Pok\xE9mon\u2019s low PP, not just the grades");
        if (source === "claim" && !override) {
          const gd = this.generalPercent(cand, plan) - this.generalPercent(this.mon(m.mon), plan);
          if (pg >= 2 && gd <= -5) why.unshift(`${displayName(cand)} is weaker in general but fits this run's boss and route better`);
          else if (pg < 2 && gd >= 5) why.unshift(`${displayName(cand)} is stronger in general, but this run's boss and route favor ${displayName(cur)}`);
        }
        if (source === "claim" && !override && pg >= 0 && pg < 3) {
          const gd0 = this.generalPercent(cand, plan) - this.generalPercent(this.mon(m.mon), plan);
          why.unshift(`close call: ${displayName(cand)} is ${pg >= 0 ? "+" : ""}${pg} on this run's grade and ${gd0 >= 0 ? "+" : ""}${gd0} in general, so it comes down to whether you trust the known ${displayName(cur)} or the new pick${m.hp === "green" ? "" : " (and the fresh HP and PP)"}`);
        }
        if (source === "claim" ? override ? gain < 3 : pg < 3 : gain < 3) {
          for (let k = 0; k < why.length; k++) {
            if (/ matches up better against /.test(why[k])) why[k] = why[k].replace(" matches up better against ", " is a little better against ") + ", though not by enough to clearly justify a swap";
          }
        }
        const bl2 = plan.bossAlt && plan.bossAlt.length > 1 ? plan.bossAlt : [plan.boss];
        const foes = [...bl2];
        const nxt = this.mon(plan.next?.mon);
        if (nxt && !plan.legendNext) foes.push(nxt);
        const bv = [], wv = [];
        for (const f of foes) {
          const d = this.matchup(cand, f) - this.matchup(this.mon(m.mon), f);
          const label = displayName(f) + (f === nxt && !bl2.includes(f) ? " (next fight)" : "");
          if (d >= 8) bv.push({ l: label, d });
          else if (d <= -8) wv.push({ l: label, d });
        }
        const betterVs = bv.sort((a, b) => b.d - a.d).map((x) => x.l), worseVs = wv.sort((a, b) => a.d - b.d).map((x) => x.l);
        const score = override ? (gain >= 8 ? 5 : gain >= 3 ? 3 : gain > -3 ? 1 : gain > -8 ? -2 : -5) + gain / 1e3 : pg;
        const lineNote = score >= 3 && worseVs.length > betterVs.length || score < 0 && betterVs.length > worseVs.length ? "The ruling also weighs the den\u2019s regular foes and the next fight, not only these bosses." : "";
        return { member: m, cur, curValue: cv, newValue: vc, gain, even, fresh, hurt, pg, score, why, betterVs, worseVs, lineNote };
      });
      const key = (r) => source === "claim" ? r.score : r.gain;
      const eligible = rows.filter((r) => r.member.kind !== "cpu").sort((a, b) => key(b) - key(a));
      const top = eligible[0];
      let verdict = !top ? "none" : source === "claim" ? top.score >= 5 ? "take" : top.score >= 3 ? "maybe" : top.score >= 0 ? "close" : "pass" : top.gain >= 6 ? "take" : top.gain >= 3 ? "maybe" : "pass";
      return { cand, rows: rows.sort((a, b) => key(b) - key(a)), eligible, verdict, top };
    }
    /** the "this run" percentile shown on the card: whole rental pool, full HP, no PP, rounded to a whole number */
    runPercent(mon, plan) {
      const all = this.fullHealthPool(plan), v = this.value(mon, 1, plan);
      return Math.round(100 * all.filter((x) => x < v).length / Math.max(1, all.length));
    }
    gp = /* @__PURE__ */ new Map();
    /** the "in general" percentile shown on the card (the den's regular foes, whole rental pool), whole number */
    generalPercent(mon, plan) {
      const c = { allies: 3, humans: plan.humans };
      let all = this.gp.get(plan.humans);
      if (!all) {
        all = this.pool.map((m) => this.generic(m, c));
        this.gp.set(plan.humans, all);
      }
      const v = this.generic(mon, c);
      return Math.round(100 * all.filter((x) => x < v).length / Math.max(1, all.length));
    }
    fhp = /* @__PURE__ */ new Map();
    /** every rental's worth at full health under this exact plan (hearts included): what the card's percentile grades are measured against */
    fullHealthPool(plan) {
      const key = `${(plan.bossAlt && plan.bossAlt.length > 1 ? plan.bossAlt : [plan.boss]).map((b) => b.id).join("+")}|${plan.next?.mon ?? ""}|${plan.next?.type ?? ""}|${plan.legendNext ? 1 : 0}|${plan.allies}|${plan.humans}|${plan.hearts ?? ""}|${plan.fightsLeft ?? ""}`;
      let got = this.fhp.get(key);
      if (!got) {
        got = this.pool.map((m) => this.value(m, 1, plan));
        this.fhp.set(key, got);
      }
      return got;
    }
    pv = /* @__PURE__ */ new Map();
    /** Every rental's worth (full HP and PP) for what is still to come, best first. Cached per plan. */
    poolValues(plan) {
      const key = `${(plan.bossAlt && plan.bossAlt.length > 1 ? plan.bossAlt : [plan.boss]).map((b) => b.id).join("+")}|${plan.next?.mon ?? ""}|${plan.next?.type ?? ""}|${plan.legendNext ? 1 : 0}|${plan.allies}|${plan.humans}`;
      let got = this.pv.get(key);
      if (!got) {
        got = this.pool.map((m) => ({ id: m.id, v: this.value(m, 1, { ...plan, hearts: void 0 }) })).sort((a, b) => b.v - a.v);
        this.pv.set(key, got);
      }
      return got;
    }
    /**
     * The scientist trades one Pokémon for a random rental you only see after agreeing, and only one person can trade each time.
     * For each person: how likely a random rental beats what they have now (HP and PP included), and the expected gain.
     */
    adviseScientist(team, plan) {
      const pool = this.poolValues(plan);
      const ev = mean(pool.map((p) => p.v));
      const rows = team.filter((m) => m.mon).map((m) => {
        const cur = withItem(this.mon(m.mon), m.item);
        const pp = this.memberPP(m);
        const cv = this.value(cur, HP_FRAC[m.hp], plan, pp) * statusFactor(m.status);
        const better = pool.filter((p) => p.v > cv).length / pool.length;
        const why = [];
        if (m.hp === "red" || m.hp === "yellow" || m.hp === "fainted") why.push("their Pok\xE9mon is hurt and a trade comes at full HP");
        const ppw = plan.bossAlt && plan.bossAlt.length > 1 ? null : this.ppWarning(cur, pp, plan.boss);
        if (ppw) why.push(ppw);
        if (better < 0.35) why.push(`${displayName(cur)} is already better than most rentals`);
        return { member: m, cur, curValue: cv, better, gain: ev - cv, why };
      });
      const eligible = rows.filter((r) => r.member.kind !== "cpu").sort((a, b) => b.better - a.better);
      const top = eligible[0];
      const verdict = !top ? "none" : top.better >= 0.6 ? "take" : top.better >= 0.45 ? "maybe" : "pass";
      return { rows: rows.sort((a, b) => b.better - a.better), eligible, top, verdict, ev };
    }
    /** The best rentals for this run, for a glance before the start pick. */
    topRentals(plan, n = 12) {
      return this.poolValues(plan).slice(0, n).map((p) => ({ mon: this.mon(p.id), v: p.v }));
    }
    /** PP left for a team member: tracked for you, guessed from turns fought for teammates. */
    memberPP(m) {
      const mon = this.mon(m.mon);
      if (!mon) return [];
      return m.pp ? this.ppOf(mon, m.pp) : m.kind === "me" ? this.ppOf(mon) : this.guessPP(mon, m.turns ?? 0);
    }
    /** Short note on a Pokémon's PP if its best attack against the boss is running low. */
    ppWarning(mon, pp, boss) {
      const best = mon.moves.map((n, i) => ({ n, i, mv: this.move(n) })).filter((x) => x.mv && x.mv.cat !== "status").map((x) => ({ ...x, v: this.attackValue(mon, x.mv, boss).v })).sort((a, b) => b.v - a.v)[0];
      if (!best) return null;
      const left = pp[best.i];
      return left <= 3 ? `${best.n} has only ${left} PP left for ${boss.name}` : null;
    }
    swapWhy(cur, hp, cand, plan, pp) {
      const w = [];
      if (hp === "fainted") w.push("their Pok\xE9mon has fainted");
      else if (plan.healNext) w.push("berries right after this fight restore 50% HP, so HP is not a reason to swap");
      else if (hp === "red") w.push("their Pok\xE9mon is nearly out of HP");
      else if (hp === "yellow") w.push("their Pok\xE9mon is hurt");
      const ppw = pp && pp.length && !(plan.bossAlt && plan.bossAlt.length > 1) ? this.ppWarning(cur, pp, plan.boss) : null;
      if (ppw) w.push(ppw + " (a new Pok\xE9mon comes with full PP)");
      const bl = plan.bossAlt && plan.bossAlt.length > 1 ? plan.bossAlt : [plan.boss];
      const a = mean(bl.map((x) => this.matchup(cand, x))), b = mean(bl.map((x) => this.matchup(cur, x)));
      const bn = bl.length > 1 ? "the possible bosses overall" : plan.boss.name;
      if (a - b >= 8) w.push(`${displayName(cand)} matches up better against ${bn}`);
      else if (b - a >= 8) w.push(`${displayName(cur)} is the stronger pick against ${bn}${plan.healNext ? "" : " at full health, so this swap is only for the fresh HP"}`);
      const nm = this.mon(plan.next?.mon);
      if (nm && !plan.legendNext) {
        const x = this.matchup(cand, nm), y = this.matchup(cur, nm);
        if (x - y >= 8) w.push(`it does better against the next foe (${displayName(nm)})`);
        else if (y - x >= 8) w.push(`it does worse against the next foe (${displayName(nm)})`);
      }
      return w;
    }
    // ---------------------------------------------------------------- one battle
    adviseBattle(i) {
      const foe = withStages(i.foe, i.foeStages);
      const me = withStages(this.tf(i.me, i.foe), i.stages);
      const hpF = Math.max(HP_FRAC[i.hp], 0.05);
      const maxed = i.dyn === "active";
      const hpNow = hpF;
      const hearts = i.hearts ?? LIVES;
      const pp = this.ppOf(i.me, i.pp);
      const ppMax = basePP(i.me, this.d.moves);
      const calN = Math.min(1.6, Math.max(0.6, i.cal?.normal ?? 1)), calM = Math.min(1.6, Math.max(0.6, i.cal?.max ?? 1));
      const myBest = Math.max(0.02, ...this.damaging(me).map((mv) => this.attackValue(me, mv, foe, false, { weather: i.weather, terrain: i.terrain }).v * calN));
      const turnsLeft = Math.max(1, Math.min(10, Math.ceil((i.foeHp ?? 1) / (myBest * 1.4))));
      const remaining = Math.max(1, TURN_LIMIT + 1 - Math.max(1, i.turn));
      const needTurns = i.paceTurns != null ? i.paceTurns : i.foeHp != null ? turnsLeft : null;
      const race = i.turn >= 3 && needTurns != null && needTurns > remaining;
      const close = !race && needTurns != null && needTurns > remaining - 2 && i.turn >= 4;
      const sup = this.supportOptions(me, foe, { allies: i.allies, humans: i.humans, turn: i.turn, myHp: hpF, lowestAllyHp: i.lowestAllyHp, stages: i.stages, foeStages: i.foeStages, foeStatus: i.foeStatus, turnsLeft });
      const supBy = new Map(sup.map((s) => [s.move, s]));
      const idx = new Map(me.moves.map((n, k) => [n, k]));
      const left = (n) => i.me.ability === "Imposter" ? 5 : pp[idx.get(n) ?? -1] ?? 0;
      const pressure = foe.ability === "Pressure";
      const mySt = (cat) => i.status === "par" ? 0.75 : i.status === "brn" && cat === "physical" ? 0.5 : 1;
      const attacks = this.damaging(me).map((mv) => {
        const n0 = this.attackValue(me, mv, foe, false, { terrain: i.terrain, foeStatus: i.foeStatus, turn: i.turn, weather: i.weather, beforeFoe: i.beforeFoe });
        const mx0 = this.attackValue(me, mv, foe, true, { weather: i.weather, terrain: i.terrain });
        const n = { ...n0, v: n0.v * calN }, mx = { ...mx0, v: mx0.v * calM };
        const gone = !maxed && noEffectNow(mv.name, { used: i.used, turn: i.turn, weather: i.weather, terrain: i.terrain });
        if (gone) n.v = 0;
        return { mv, n, mx };
      });
      const usable = attacks.filter((a) => left(a.mv.name) > 0);
      const bestN = Math.max(1e-4, ...usable.map((a) => a.n.v));
      const bestM = Math.max(1e-4, ...usable.map((a) => a.mx.v));
      const foeSt = (cat) => i.foeStatus === "brn" && cat === "physical" ? 0.5 : i.foeStatus === "par" ? 0.75 : i.foeStatus === "slp" || i.foeStatus === "frz" ? 0.3 : 1;
      const threats = this.damaging(i.foe).map((mv) => {
        const h = hit(this.d, foe, mv, me, { asMax: true, defHpMult: maxed ? DYNAMAX_HP : 1, weather: i.weather, terrain: i.terrain });
        const f = h.frac * foeSt(mv.cat);
        return { move: mv.name, type: mv.type, spread: isSpread(mv), mult: h.mult, ofCurrent: f / hpNow, ko: f >= hpNow, immune: h.immune, note: h.note };
      }).sort((a, b) => b.ofCurrent - a.ofCurrent);
      const worst = i.twice ? (threats[0]?.ofCurrent ?? 0) + (threats[1]?.ofCurrent ?? threats[0]?.ofCurrent ?? 0) : threats[0]?.ofCurrent ?? 0;
      const nTeam = 1 + Math.max(0, i.allies);
      const aimed = (t) => t.spread ? 1 : 1 / nTeam;
      const koAim = Math.max(0, ...threats.filter((t) => t.ko).map(aimed));
      const guardScale = worst >= 1 ? Math.max(koAim, 0.35) : Math.max(0.35, Math.max(0, ...threats.map(aimed)));
      const guardNeed = guardScale * (worst >= 1 ? hearts <= 1 ? 1.3 : hearts === 2 ? 1 : 0.9 : worst >= 0.6 ? 0.4 : 0.1);
      const bossBest = i.boss && !foe.boss ? this.damaging(i.me).map((mv) => ({ n: mv.name, v: this.attackValue(i.me, mv, i.boss).v })).sort((a, b) => b.v - a.v)[0] : null;
      const later = i.boss && !foe.boss ? Math.max(0, i.fightsLeft ?? 0) : 0;
      const share = later > 0 ? this.bestShare(i.me) : /* @__PURE__ */ new Map();
      const needOf = (n) => {
        const cap = ppMax[idx.get(n) ?? 0] ?? this.move(n).pp;
        const boss = bossBest && i.boss && bossBest.n === n ? BOSS_TURNS * ppCostVs(i.boss, this.move(n)) : 0;
        return Math.min(cap, boss + later * FIGHT_TURNS * (share.get(n) ?? 0));
      };
      const bossNeed = bossBest ? needOf(bossBest.n) : 0;
      const rows = me.moves.map((n) => {
        const mv = this.move(n);
        const tags = [];
        const k = idx.get(n) ?? 0;
        const base = { pp: left(n), ppMax: ppMax[k] ?? mv.pp, ppFrom: n };
        if (base.pp <= 0) return { move: n, type: mv.type, cat: mv.cat, power: mv.power, label: n, score: 0, tags: ["no PP left"], out: true, ...base };
        if (mv.cat === "status") {
          if (maxed) {
            return { move: n, type: mv.type, cat: "status", power: 0, label: "Max Guard", score: guardNeed * bestM, tags: ["blocks attacks this turn"], support: worst >= 1 ? hearts <= 1 ? "blocks the hit that would knock you out, and you are on your last heart" : "blocks the hit that would knock you out" : "blocks attacks aimed at you this turn (your allies are not covered)", ...base };
          }
          const s = supBy.get(n);
          let sc = (s?.k ?? 0.03) * bestN;
          const done = noEffectNow(n, { used: i.used, turn: i.turn, weather: i.weather, terrain: i.terrain });
          if (done) return { move: n, type: mv.type, cat: "status", power: 0, label: n, kind: s?.label ?? "Status", score: 0, tags: [done], support: done, ...base };
          if (["Protect", "Detect", "Endure", "King\u2019s Shield", "Spiky Shield", "Baneful Bunker"].includes(n) && worst >= 1 && hearts <= 2) sc = Math.max(sc, (hearts <= 1 ? 0.9 : 0.5) * bestN);
          if (race && n !== "Helping Hand") {
            sc *= 0.3;
            tags.unshift("no time: the 10-turn limit");
          }
          if (s?.label) tags.push(s.label);
          return { move: n, type: mv.type, cat: "status", power: 0, label: n, kind: s?.label ?? "Status", score: sc, tags, support: s?.why || mv.effect.slice(0, 80), ...base };
        }
        const a = attacks.find((x) => x.mv.name === n);
        const src = maxed ? a.mx : a.n;
        const mm = maxMoveFor(me, mv);
        let score = src.v * mySt(mv.cat);
        if (pressure) tags.push("Pressure: 2 PP a use");
        if (src.h.immune) tags.push(`immune: ${src.h.immune}`);
        else if (src.h.mult === 0) tags.push("no effect");
        else if (src.h.mult >= 2) tags.push(`super effective ${multLabel(src.h.mult)}`);
        else if (src.h.mult < 1) tags.push(`resisted ${multLabel(src.h.mult)}`);
        if (src.h.stab) tags.push("STAB");
        if (!maxed && src.doubled) tags.push("power doubled: the foe moves first");
        if (!maxed && src.self >= 0.02) {
          const pct = Math.round(src.self * 100);
          if (src.self >= hpNow * 0.98) {
            score *= 0.5;
            tags.unshift(`recoil (~${pct}% of your HP) could knock you out`);
          } else tags.push(`you lose ~${pct}% HP`);
        }
        const fail = maxed ? null : failsNow(n, { terrain: i.terrain, foeStatus: i.foeStatus, turn: i.turn, myTypes: me.types, foeTypes: foe.types }) || noEffectNow(n, { used: i.used, turn: i.turn, weather: i.weather, terrain: i.terrain }) || (!maxed && prioBlocked(mv, me, foe, i.terrain) ? "fails: Psychic Terrain blocks priority moves" : null);
        if (fail) {
          score = 0;
          tags.unshift(fail);
        }
        if (mv.target === "all-other-pokemon") tags.push("also hits your allies");
        else if (isSpread(mv)) tags.push("hits all foes");
        if (!maxed && i.weather && src.h.note.some((t) => /^(sun|rain):/.test(t))) tags.push(src.h.note.find((t) => /^(sun|rain):/.test(t)));
        for (const t of src.h.note) if (/Terrain:/.test(t)) tags.push(t);
        if (!maxed && prioNow(mv, me, i.terrain) > 0 && score > 0) {
          const myDmg = src.v / FOE_HP;
          if (i.foeHp != null && i.foeHp <= myDmg * 1.1) {
            score = Math.max(score * 1.3, bestN * 1.05);
            tags.unshift("priority: finishes it before it moves");
          } else if (worst >= 1 && !(i.beforeFoe ?? statsAt(me)[5] >= statsAt(foe)[5])) {
            score *= 1.15;
            tags.push("priority: hits before it can knock you out");
          } else tags.push("priority");
        }
        if (TWO_TURN.has(n) && !maxed && !(i.weather === "sun" && SUN_ONE_TURN.has(n))) {
          score *= SEMI_INVULNERABLE.has(n) ? 0.6 : 0.5;
          if (i.dmaxIn === 1) {
            score = 0;
            tags.unshift("don\u2019t start it: you get Dynamax next turn");
          }
          tags.push(twoTurnLabel(n));
        }
        if (mv.acc && mv.acc < 100 && !maxed) tags.push(`${Math.min(100, Math.round(mv.acc * (me.accMult ?? 1)))}% accurate`);
        const need = i.boss && !foe.boss && !race ? needOf(n) : 0;
        if (need > 0 && base.pp <= need && !(bossBest && bossBest.n === n)) {
          const alt = usable.filter((x) => x.mv.name !== n).map((x) => maxed ? x.mx.v : x.n.v);
          if (alt.length && Math.max(...alt) >= 0.8 * score) {
            score *= 0.85;
            tags.push(`save PP for the next fights (${base.pp} left)`);
          }
        }
        if (bossBest && bossBest.n === n && base.pp <= bossNeed && !race) {
          const alt = usable.filter((x) => x.mv.name !== n).map((x) => maxed ? x.mx.v : x.n.v);
          if (alt.length && Math.max(...alt) >= 0.7 * score) {
            score *= 0.75;
            tags.push(`save PP for ${i.boss.name} (${base.pp} left)`);
          }
        }
        return { move: n, type: mv.type, cat: mv.cat, power: mv.power, label: n, maxName: mm.name, maxText: mm.text, score, mult: src.h.mult, dmg: fail ? 0 : src.v * mySt(mv.cat) / FOE_HP, tags, ...base };
      });
      const pend = i.pending && !maxed ? i.pending : null;
      if (maxed) {
        const groups = /* @__PURE__ */ new Map();
        for (const r of rows) if (!r.out) {
          const k = r.cat === "status" ? "Max Guard" : r.maxName ?? r.move;
          groups.set(k, [...groups.get(k) ?? [], r]);
        }
        for (const [name, g] of groups) {
          if (g.length < 2) continue;
          const spare = (r) => r.pp - (bossBest && r.move === bossBest.n ? bossNeed : 0);
          const same = (a, b) => Math.abs(a.score - b.score) <= 0.02 * Math.max(a.score, b.score, 1e-6);
          g.sort((a, b) => same(a, b) ? spare(b) - spare(a) : b.score - a.score);
          const best = g[0];
          for (const r of g.slice(1)) {
            if (same(best, r)) r.score = Math.min(r.score, best.score * 0.995);
            const why = r.cat === "status" || same(best, r) ? spare(best) > spare(r) ? `${best.move}'s has more PP to spare (${spare(best)} vs ${spare(r)})` : `same as ${best.move}'s: either works` : (best.dmg ?? 0) > (r.dmg ?? 0) * 1.02 ? `${best.move}'s is stronger (${best.power} vs ${r.power} power)` : `${best.move}'s is better (${r.tags.find((t) => t.startsWith("save PP")) ?? "its PP matters less"})`;
            r.tags.unshift(why);
          }
          best.tags.push(`${name} from ${best.move} rather than ${g.slice(1).map((r) => r.move).join(", ")}`);
        }
      }
      if (pend?.kind === "finish" && rows[pend.k]) {
        rows[pend.k].tags.unshift("finishes now: no PP");
        rows[pend.k].score = Math.max(...rows.map((r) => r.score), 1e-4) * 2;
      }
      if (pend?.kind === "recharge" && rows[pend.k]) rows[pend.k].tags.unshift("you must rest this turn");
      const top = rows.filter((r) => !r.out).sort((a, b) => b.score - a.score)[0];
      if (top && pend?.kind !== "recharge") top.pick = true;
      const scale = Math.max(...rows.map((r) => r.score), 1e-4);
      rows.forEach((r) => r.score = r.score / scale);
      let dyn;
      const maxBest = usable.slice().sort((a, b) => b.mx.v - a.mx.v)[0];
      const maxMv = maxBest && maxMoveFor(me, maxBest.mv);
      const ratio = bestM / bestN;
      const early = sup.find((s) => ["Sleep", "Wide Guard"].includes(s.label) && s.k >= 0.5);
      if (i.dyn === "unavailable") {
        if (i.dmaxIn === 1) dyn = { call: "soon", text: `You get the Dynamax energy next turn.${me.moves.some((n) => TWO_TURN.has(n)) ? ` Don\u2019t start ${me.moves.filter((n) => TWO_TURN.has(n)).join(" or ")} now.` : ""}` };
        else if (i.dmaxUsed) dyn = { call: "na", text: "You have had your Dynamax this fight. CPUs never Dynamax, so the energy only goes round the others until the next fight." };
        else dyn = { call: "na", text: `${i.holder ?? "Another player"} has the Dynamax energy${i.holder?.startsWith("CPU") ? " (CPUs never use it)" : ""}${i.dmaxIn ? `; yours in about ${i.dmaxIn} turns` : ""}.` };
      } else if (maxed) {
        const turnsLeft2 = 3 - (i.dynTurn ?? 1);
        dyn = { call: "using", text: `Dynamaxed${turnsLeft2 >= 0 ? `, ${turnsLeft2 + 1} turn${turnsLeft2 ? "s" : ""} left` : ""}. ${worst >= 1 ? "The foe can knock you out in one hit: Max Guard is the safe choice if allies can finish the job." : `Use ${maxMv ? maxMv.name : "your Max Move"}.`}` };
      } else if (early && i.turn <= 1 && i.allies > 0) {
        dyn = { call: "first", text: `Use ${early.move} first (${early.why}), then Dynamax next turn. Dynamaxing now would turn it into Max Guard.` };
      } else {
        const reasons = [];
        if (maxBest) reasons.push(`${maxMv.name} ${ratio >= 1.2 ? `is about ${ratio.toFixed(1)}\xD7 stronger than your best normal attack` : "is at least as strong as your normal attacks"}`);
        if (maxMv && maxMv.kind === "team-buff" && i.allies > 0) reasons.push(`it ${maxMv.text}${foe.boss ? " (until the boss wipes it)" : ""}`);
        if (maxMv && maxMv.kind === "foe-debuff") reasons.push(`it ${maxMv.text}${foe.boss ? " (until the boss wipes it)" : ""}`);
        if (hpF <= 0.35) reasons.push("the extra Dynamax HP keeps you alive");
        if (i.turn >= 8) reasons.push("the 10-turn limit is close, so use it now or lose it");
        dyn = { call: "now", text: `Dynamax now: the energy moves on if you don\u2019t. ${reasons.length ? reasons.join("; ") + "." : ""}` };
      }
      if (dyn.call === "now" && maxBest && ratio < 0.9 && hpF > 0.6 && i.turn <= 2 && sup[0] && sup[0].k >= 0.5) {
        dyn = { call: "first", text: `${sup[0].move} first (${sup[0].why}), then Dynamax. Dynamax would turn it into Max Guard.` };
      }
      if (dyn.call === "now" && !maxed && i.boss && !foe.boss && (i.fightsLeft ?? 1) === 0 && hpF >= 0.6 && worst < 0.5 && hearts >= 2 && this.matchup(me, i.foe, { allies: i.allies, humans: i.humans }) >= 60) {
        dyn = { call: "hold", text: `Hold the Dynamax: this fight is comfortable without it, and skipping it brings your Dynamax in the ${i.boss.name} fight a few turns sooner.` };
      }
      if (race && dyn.call === "hold") dyn = { call: "now", text: "Dynamax now: at this pace the foe outlasts the 10-turn limit, so every bit of damage counts." };
      if (["now", "first", "hold"].includes(dyn.call) && i.foeHp != null && i.foeHp <= (foe.boss ? 0.12 : 0.25) && i.allies > 0) {
        dyn = { call: "skip", text: `Don\u2019t Dynamax: the foe is nearly down (${Math.round(i.foeHp * 100)}% left) and should fall this turn; the Dynamax only slows it down.` };
      }
      const resting = pend?.kind === "recharge";
      const struggle = !resting && (!top || top.cat !== "status" && top.score <= 0 || rows.every((r) => r.out));
      const headline = resting ? `Rest: you can\u2019t move after ${rows[pend.k]?.move ?? "that move"}` : struggle ? "Out of PP: you will Struggle" : maxed ? top.cat === "status" ? `Use Max Guard` : `Use ${top.maxName ?? top.move}` : top.cat === "status" ? `Use ${top.move} (${(top.kind || "support").toLowerCase()})` : `Use ${top.move}`;
      const whySE = () => {
        if (!top || top.cat === "status" || (top.mult ?? 1) >= 2 || resting) return "";
        const se = rows.filter((r) => !r.out && r.cat !== "status" && (r.mult ?? 1) >= 2).sort((a, b) => b.score - a.score)[0];
        if (!se || !top.dmg || !se.dmg) return "";
        const nm = (r) => maxed ? r.maxName ?? r.move : r.move;
        const pc = (x) => `${Math.round(x * 100)}%`;
        const pw = (r) => {
          const mv = this.move(r.move);
          return maxed ? maxPower(mv.power || 70, mv.type) : mv.power;
        };
        const why = top.dmg > se.dmg ? `it still hits harder (~${pc(top.dmg)} of its HP vs ~${pc(se.dmg)}: power ${pw(top)}${top.tags.includes("STAB") ? " with STAB" : ""} vs ${pw(se)})` : se.tags.find((t) => /save PP|knock you out|lose ~/.test(t)) || "it scores better overall";
        return `${nm(top)} over super-effective ${nm(se)}: ${why}.`;
      };
      const notes = [
        race ? `Turn limit: ${i.foe.name} needs ~${Math.ceil(needTurns)} more turns at this pace, only ${remaining} left (then everyone is blown out). Strongest attacks only.` : close ? `Turn ${i.turn}/${TURN_LIMIT}: ~${Math.ceil(needTurns)} turns of damage still needed, ${remaining} left. Keep attacking.` : "",
        me.lock ? "You hold a Choice item: you stay locked into the first move you use, so open with your best one. Dynamax unlocks you." : "",
        me.noStatus ? "Assault Vest: you cannot use status moves." : "",
        hearts <= 1 ? "Last heart: one more faint by anyone ends the run. Play safe." : hearts === 2 && worst >= 1 ? "Two hearts left and this foe can knock you out this turn." : "",
        i.twice ? `${i.foe.name} is acting twice: up to ${worst >= 1 ? "a knockout" : `${Math.round(worst * 100)}% of your HP`} this turn.` : "",
        pressure ? `${i.foe.name} has Pressure: each move aimed at it costs 2 PP.` : "",
        i.status === "slp" || i.status === "frz" ? `You are ${i.status === "slp" ? "asleep" : "frozen"}: you will probably not move this turn.` : "",
        i.status === "par" ? "Paralysed: a 1 in 4 chance to lose the turn." : "",
        i.status === "brn" && rows.some((r) => r.pick && r.cat === "physical") ? "Burned: your physical attacks do half damage." : "",
        whySE()
      ].filter(Boolean);
      return {
        headline,
        rows,
        threats,
        dyn,
        race,
        turnsNeeded: needTurns,
        turnsRemaining: remaining,
        support: sup.filter((s) => s.k >= 0.3).slice(0, 3),
        notes,
        turnWarning: i.turn >= 10 ? "This is the last turn. The run ends if the foe is still up after turn 10." : i.turn >= 8 ? `Turn ${i.turn} of 10: the run ends at turn 10, so go for damage.` : "",
        worst,
        spread: this.foeSpread(i.foe).map((m) => m.name),
        // what to keep for the boss while winning this fight: PP of the move that matters most there, and hearts
        reserve: bossBest && i.boss ? { move: bossBest.n, pp: left(bossBest.n), need: bossNeed, max: ppMax[idx.get(bossBest.n) ?? 0] ?? this.move(bossBest.n).pp, cost: ppCostVs(i.boss, this.move(bossBest.n)), boss: i.boss.name, hearts, ...this.dmaxDrain(i, maxed, top, bossBest.n, left(bossBest.n)) } : null
      };
    }
    /**
     * Max Moves have no PP of their own: every use spends PP from the move they replaced. If this turn's pick is the move to keep for the boss,
     * the rest of the Dynamax (this turn included, 3 turns in all) keeps draining it. `drain` is that PP, `maxName` the Max Move it runs through.
     */
    dmaxDrain(i, maxed, top, bossMove, pp) {
      if (!maxed || !top || top.cat === "status" || top.move !== bossMove) return { drain: 0, maxName: void 0 };
      const turns = Math.max(1, 4 - (i.dynTurn ?? 1));
      return { drain: Math.min(pp, turns * ppCostVs(i.foe, this.move(bossMove))), maxName: top.maxName };
    }
    /** Stat stage changes from using a move: your own setup, drops on the foe, and Max Move side effects (team buffs reach every ally). */
    stageEffects(me, moveName, asMax) {
      const mv = this.move(moveName);
      const mine = {}, foe = {};
      if (!mv) return { mine, foe };
      const KEY = { attack: "atk", defense: "def", "special-attack": "spa", "special-defense": "spd", speed: "spe" };
      if (asMax) {
        if (mv.cat === "status") return { mine, foe };
        const mm = maxMoveFor(me, mv);
        if (mm.kind === "team-buff" && mm.stat) mine[mm.stat] = 1;
        if (mm.kind === "foe-debuff" && mm.stat) foe[mm.stat] = -1;
        return { mine, foe };
      }
      if (mv.cat !== "status" || !mv.stat) return { mine, foe };
      for (const [st, c] of mv.stat) {
        const k = KEY[st];
        if (!k) continue;
        if (mv.target === "user" || mv.target === "users-field" || mv.target === "user-and-allies") mine[k] = (mine[k] ?? 0) + c;
        else if (c < 0) foe[k] = (foe[k] ?? 0) + c;
      }
      return { mine, foe };
    }
    // ---------------------------------------------------------------- which path
    /** Rank the path types on offer by how you fare against that type's usual opponents. */
    rankPaths(me, hp, types, c) {
      return types.map((t) => ({ type: t, score: this.matchVsType(me, t, c) * (0.4 + 0.6 * hp), count: this.typePool(t).length })).sort((a, b) => b.score - a.score);
    }
    // ---------------------------------------------------------------- held items from the Backpacker
    /** Rank offered held items for one Pokémon by how much each raises its worth for what is still to come. */
    adviseItems(monId, hp, offered, plan, held, pp, status) {
      const base = this.mon(monId);
      const p = this.ppOf(base, pp);
      const now = this.value(withItem(base, held), hp, plan, p);
      const rows = offered.filter((n) => ITEM_BY_NAME.has(n)).map((name) => {
        const m = withItem(base, name);
        let gain = this.value(m, hp, plan, p) - now;
        if (name === "Sitrus Berry" && hp <= 0.5) gain += 2;
        if (name === "Lum Berry" && status) gain += 4;
        return { item: name, text: ITEM_BY_NAME.get(name).text, gain, mon: m };
      }).sort((a, b) => b.gain - a.gain);
      return { current: held ?? null, rows, best: rows[0] && rows[0].gain >= 1 ? rows[0] : null };
    }
    /** Every item in the Backpacker's pool, ranked for one Pokémon: read it off without entering anything. */
    rankPool(monId, hp, plan, held, pp, status) {
      return this.adviseItems(monId, hp, POOL_NAMES, plan, held, pp, status);
    }
    /** Expected gain from a Backpacker: the best of 5 random items from the pool (or nothing, if all 5 are worse than what you hold). */
    expectedItemGain(gains, shown = 5) {
      const g = gains.map((x) => Math.max(0, x)).sort((a, b) => b - a);
      const n = g.length;
      if (!n) return 0;
      const k = Math.min(shown, n);
      let e = 0;
      const C = (a, b) => {
        if (b < 0 || b > a) return 0;
        let r = 1;
        for (let j = 1; j <= b; j++) r = r * (a - b + j) / j;
        return r;
      };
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
    adviseMap(i) {
      const c = { allies: i.plan.allies, humans: i.plan.humans };
      const boss = i.plan.boss;
      const hearts = i.hearts ?? i.plan.hearts ?? LIVES;
      const people = i.team.filter((m) => m.mon);
      if (!people.length) return null;
      const pool = this.poolValues({ ...i.plan, legendNext: true, next: void 0 });
      const cpuC = { ...c, cpu: true };
      const poolBoss = pool.map((p) => this.matchup(this.mon(p.id), boss, c));
      const likely = mean(poolBoss);
      const base = people.map((m) => {
        const mon = withItem(this.mon(m.mon), m.item);
        const pp = this.memberPP(m);
        const gains = this.rankPool(mon.id, 1, { ...i.plan, legendNext: true }, m.item, pp).rows.map((r) => r.gain);
        return {
          m,
          mon,
          w: m.kind === "cpu" ? 0.6 : 1,
          person: m.kind !== "cpu",
          hp: HP_FRAC[m.hp] || 0,
          pp,
          fresh: false,
          boost: 0,
          // a CPU takes a random item; a person takes the best of the five shown
          itemGain: m.kind === "cpu" ? mean(gains.map((g) => Math.max(0, g))) : this.expectedItemGain(gains)
        };
      });
      const vs = (mon, o, pp, cc) => {
        const sp = o?.mon ? this.mon(o.mon) : void 0;
        if (sp) return this.matchup(mon, sp, cc, pp);
        if (o?.type) return this.matchVsType(mon, o.type, cc, pp);
        return this.generic(mon, cc);
      };
      const label = (o) => o?.mon ? displayName(this.mon(o.mon)) : o?.type ? `${o.type}-type` : "an unknown Pok\xE9mon";
      const nStages = i.stages.length;
      const from = Math.min(nStages, i.fightDone ? i.battle : i.battle - 1);
      const typical = /* @__PURE__ */ new Map();
      const catchOf = (o) => {
        if (o?.mon) return this.mon(o.mon) ?? null;
        if (!o?.type) return null;
        if (!typical.has(o.type)) {
          const p = this.typePool(o.type).map((m) => ({ m, v: this.matchup(m, boss, c) })).sort((a, b) => a.v - b.v);
          typical.set(o.type, p.length ? p[Math.floor(p.length / 2)].m : null);
        }
        return typical.get(o.type) ?? null;
      };
      const poisson = (lam, k) => {
        let t = Math.exp(-lam), s2 = t;
        for (let j = 1; j <= k; j++) {
          t *= lam / j;
          s2 += t;
        }
        return s2;
      };
      const run = (picks, idx) => {
        const st = base.map((b) => ({ ...b, pp: b.pp.slice() }));
        const steps = [];
        let lam = 0;
        const round = (title, foe, evs, o, isBoss) => {
          for (const ev of evs) {
            if (ev === "berries") for (const s of st) s.hp = Math.min(1, s.hp + 0.5);
            if (ev === "scientist") {
              const cand = st.filter((s) => s.person).map((s) => ({ s, v: this.matchup(s.mon, boss, c, s.pp) * hpFactor(s.hp, hearts) })).sort((a, b) => a.v - b.v)[0];
              if (cand && cand.v < likely) {
                cand.s.fresh = true;
                cand.s.hp = 1;
                cand.s.pp = [];
              }
            }
            if (ev === "backpacker") for (const s of st) s.boost += s.itemGain;
          }
          let num = 0, den = 0, faints = 0;
          for (const s of st) {
            const pp = s.fresh ? null : s.pp;
            let raw = s.fresh ? isBoss ? likely : 50 : isBoss ? this.matchup(s.mon, boss, s.person ? c : cpuC, pp) : vs(s.mon, o, pp, s.person ? c : cpuC);
            raw = Math.min(100, raw + s.boost);
            const eff = Math.min(100, raw * hpFactor(s.hp, hearts));
            num += s.w * eff;
            den += s.w;
            const wear = Math.min(1.2, Math.max(0.05, 0.12 + 0.6 * (1 - raw / 100)) * (isBoss ? 1.2 : 1));
            if (wear >= s.hp) {
              faints += 1;
              s.hp = Math.max(0.3, 1 - (wear - s.hp));
            } else s.hp = Math.max(0.05, s.hp - wear);
            lam += 0.35 * Math.pow(1 - raw / 100, 2);
            if (!s.fresh) s.pp = this.spendFight(s.mon, s.pp);
          }
          lam += faints;
          const strength = num / den;
          steps.push({ title, foe, event: evs.find((e) => e) ?? null, strength, p: 1 / (1 + Math.exp(-(strength - 38) / 9)), faints });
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
          const src = f > 0 && idx[f - 1] >= 0 ? i.stages[f - 1].options[idx[f - 1]] : null;
          const edge = f === 0 ? o?.event : src?.linkEvents?.[isBoss ? 0 : idx[f]] ?? o?.event;
          const ev = current && i.stages[f]?.chosen != null ? null : edge ?? null;
          const opp = current && i.foe && !isBoss ? { mon: i.foe } : o;
          const met = current && i.stages[f]?.chosen != null || f === from && i.fightDone && i.preMet;
          const pre = met ? null : i.stages[f]?.pre ?? (f > 0 && src?.cross ? src.post ?? null : null);
          round(isBoss ? "Final boss" : `Fight ${f + 1}`, isBoss ? boss.name : label(opp), [pre, ev], opp, isBoss);
        }
        const survive = poisson(lam, Math.max(0, hearts - 1));
        const ps = steps.map((s) => Math.max(0.01, s.p));
        const score = steps.length ? 100 * Math.exp(mean(ps.map(Math.log))) * Math.pow(survive, 1 / steps.length) : 100;
        return { score, steps, survive };
      };
      const open = i.stages.map((s, f) => {
        if (s.chosen != null && s.options[s.chosen]) return [s.chosen];
        const ids = s.options.map((o, k) => isFilled(o) ? k : -1).filter((k) => k >= 0);
        return ids.length ? ids : [-1];
      });
      const combos = [];
      const ok = (f, pick, k) => {
        const pk = f > 0 ? pick[f - 1] : -1;
        const l = pk >= 0 ? i.stages[f - 1].options[pk]?.links : void 0;
        return !l || !l.length || k < 0 || l.includes(k);
      };
      const linkTo = (f, k, k2) => {
        const l = k >= 0 ? i.stages[f].options[k]?.links : void 0;
        return !l || !l.length || k2 < 0 || l.includes(k2);
      };
      const feas = [];
      for (let f = nStages - 1; f >= 0; f--) feas[f] = new Set(open[f].filter((k) => f === nStages - 1 || open[f + 1].some((k2) => linkTo(f, k, k2) && feas[f + 1].has(k2))));
      const walk = (f, pick, strict) => {
        if (f === nStages) {
          combos.push({ pick, ...run(pick.map((k, g) => k >= 0 ? i.stages[g].options[k] : null), pick) });
          return;
        }
        let cand = open[f].filter((k) => ok(f, pick, k) && (!strict || feas[f].has(k)));
        if (!cand.length) cand = open[f];
        for (const k of cand) walk(f + 1, [...pick, k], strict);
      };
      walk(0, [], feas.every((x) => x.size > 0));
      if (!combos.length) walk(0, [], false);
      combos.sort((x, y) => y.score - x.score);
      const best = combos[0];
      const f0 = open.findIndex((o, f) => f >= from && o.length > 1);
      const byOption = /* @__PURE__ */ new Map();
      if (f0 >= 0) for (const k of combos) byOption.set(k.pick[f0], Math.max(byOption.get(k.pick[f0]) ?? 0, k.score));
      return { best, combos, fork: f0, byOption, from };
    }
    /**
     * For a final boss: the attacking types that hit it hardest, and the rentals that fare best against it.
     * A zero-input glance for when the run is nearly there.
     */
    bossCounters(boss, c, n = 6) {
      const types = this.d.types.map((t) => ({ type: t, mult: typeMult(this.d, t, boss.types) })).filter((x) => x.mult > 1).sort((a, b) => b.mult - a.mult);
      const best = this.pool.filter((m) => m.id !== boss.id).map((m) => ({ mon: m, score: this.matchup(m, boss, c) })).sort((a, b) => b.score - a.score).slice(0, n);
      return { types, best };
    }
    /** Every type ranked by how the whole team fares against its usual Pokémon: a zero-input glance for the next fork. */
    rankTypes(team, c, types, hearts) {
      const ms = team.filter((m) => m.mon).map((m) => ({ mon: withItem(this.mon(m.mon), m.item), w: m.kind === "cpu" ? 0.6 : 1, hp: HP_FRAC[m.hp], cpu: m.kind === "cpu", pp: this.memberPP(m) }));
      if (!ms.length) return [];
      return types.map((t) => {
        let n = 0, d2 = 0;
        for (const m of ms) {
          n += m.w * this.matchVsType(m.mon, t, m.cpu ? { ...c, cpu: true } : c, m.pp) * hpFactor(m.hp, hearts);
          d2 += m.w;
        }
        return { type: t, score: n / d2 };
      }).sort((a, b) => b.score - a.score);
    }
  };

  // core/src/lair.ts
  var YS = [500, 350, 200, 55];
  function layoutLair(inp, o) {
    const W = o.W, H = o.H ?? 560, pad = o.pad ?? 96;
    const ys = YS.map((y) => y * H / 560);
    const sizes = ROW_SIZES;
    const pos = (f, k) => ({ x: pad + (W - pad - 10) * (k + 0.5) / sizes[f], y: ys[f] });
    const best = inp.best ?? null, chosen = inp.chosen ?? [], cur = inp.cur ?? 0;
    const links = inp.links ?? null;
    const X = (inp.cross ?? []).map((c) => {
      const f = c.sources[0][0], ks = c.sources.map((s) => s[1]);
      const to = [...new Set(ks.flatMap((k) => links?.[f]?.[k] ?? []))].sort((a, b) => a - b);
      const pts = ks.map((k) => pos(f, k).x).concat(to.map((t) => pos(f + 1, f === 2 ? 0 : t).x));
      return { f, ks, to, id: c.id ?? 0, p: { x: pts.reduce((a, b) => a + b, 0) / pts.length, y: (ys[f] + ys[f + 1]) / 2 } };
    });
    const crossOf = (f, k) => X.findIndex((c) => c.f === f && c.ks.includes(k));
    const seg = /* @__PURE__ */ new Map();
    const addSeg = (a, b, lit, walked) => {
      const key = [a.x, a.y, b.x, b.y].join();
      const s = seg.get(key) ?? { x1: a.x, y1: a.y, x2: b.x, y2: b.y, lit: false, walked: false };
      s.lit = s.lit || lit;
      s.walked = s.walked || walked;
      seg.set(key, s);
    };
    if (links) for (let f = 0; f < 3; f++) (links[f] ?? []).forEach((to, k) => to.forEach((j) => {
      const a = pos(f, k), b = pos(f + 1, f === 2 ? 0 : j);
      const lit = !!best && best[f] === k && (f === 2 || best[f + 1] === j) && f >= cur - 1;
      const walked = chosen[f] === k && (f === 2 || chosen[f + 1] === j);
      const ci = crossOf(f, k), c = ci >= 0 && X[ci].to.includes(j) ? X[ci] : null;
      if (!c) {
        addSeg(a, b, lit, walked);
        return;
      }
      addSeg(a, c.p, !!best && best[f] === k && c.to.includes(best[f + 1]) && f >= cur - 1, chosen[f] === k && c.to.includes(chosen[f + 1]));
      addSeg(c.p, b, !!best && c.ks.includes(best[f]) && best[f + 1] === j && f >= cur - 1, c.ks.includes(chosen[f]) && chosen[f + 1] === j);
    }));
    for (const c of X) for (const k of c.ks) {
      const a = pos(c.f, k);
      if (![...seg.values()].some((g) => g.x1 === a.x && g.y1 === a.y && g.x2 === c.p.x && g.y2 === c.p.y)) addSeg(a, c.p, false, false);
    }
    const segments = [...seg.values()].sort((u, v) => Number(u.lit || u.walked) - Number(v.lit || v.walked));
    const marks = [], placed = /* @__PURE__ */ new Set();
    const place = (kind, m, edge) => {
      const key = (kind ?? "-") + Math.round(m.x) + "," + Math.round(m.y);
      if (placed.has(key)) return;
      placed.add(key);
      marks.push({ x: m.x, y: m.y, kind, edge });
    };
    const mid = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });
    for (const e of inp.events ?? []) {
      const k = e.k ?? e.ks?.[0];
      if (k == null) continue;
      const a = pos(e.f, k), ci = e.cross != null ? e.cross : crossOf(e.f, k), c = X[ci];
      if (e.j == null) {
        if (!c) continue;
        place(e.kind, mid(a, c.p), { f: e.f, k, j: null });
        continue;
      }
      const b = pos(e.f + 1, e.f === 2 ? 0 : e.j), via = e.cross != null || c && c.to.includes(e.j) ? c : null;
      place(e.kind, via ? mid(via.p, b) : mid(a, b), { f: e.f, k, j: e.j });
    }
    if (o.slots && links) {
      for (let f = 0; f < 3; f++) (links[f] ?? []).forEach((to, k) => {
        const a = pos(f, k), ci = crossOf(f, k), c = ci >= 0 ? X[ci] : null;
        if (c && !marks.some((m) => m.edge.f === f && m.edge.k === k && m.edge.j === null)) place(null, mid(a, c.p), { f, k, j: null });
        to.forEach((j) => {
          const b = pos(f + 1, f === 2 ? 0 : j), via = c && c.to.includes(j) ? c : null;
          if (!marks.some((m) => m.edge.f === f && m.edge.k === k && m.edge.j === (f === 2 ? 0 : j))) place(null, via ? mid(via.p, b) : mid(a, b), { f, k, j: f === 2 ? 0 : j });
        });
      });
    }
    const nodes = [];
    for (let f = 0; f < 4; f++) for (let k = 0; k < sizes[f]; k++) {
      const p = pos(f, k), t = f === 3 ? null : inp.types?.[f]?.[k] ?? null;
      const taken2 = chosen[f] === k;
      nodes.push({ f, k, x: p.x, y: p.y, type: t || null, best: !!best && best[f] === k && f >= cur - 1, taken: taken2, gone: f < cur && chosen[f] != null && !taken2 });
    }
    return { W, H, ys, nodes, segments, crosses: X.map((c, i) => ({ x: c.p.x, y: c.p.y, f: c.f, ks: c.ks, to: c.to, id: inp.cross[i].id ?? i })), marks };
  }
  return __toCommonJS(entry_exports);
})();
