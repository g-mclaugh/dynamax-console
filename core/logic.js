// Turns the bridge's /state plus the control page's settings into what the overlay draws. No DOM here.
// Coordinates are the Switch screen at 1920x1080 (what the bridge reports and what OBS shows).
const ROW_SIZES = DMX.ROW_SIZES;
const lc = (t) => (t || '').toLowerCase();
const HPS = (f) => (f == null ? 'full' : f <= 0.02 ? 'fainted' : f >= 0.97 ? 'full' : f > 0.5 ? 'green' : f > 0.2 ? 'yellow' : 'red');

let advisor = null, DMX_NAMES = {}, ADV_DATA = null;
function getAdvisor(data) {
  if (!advisor) {
    advisor = new DMX.Advisor(data);
    ADV_DATA = data;
    for (const m of data.rentals.concat(data.bosses)) {
      // "Galarian Stunfisk" names one form; plain "Stunfisk" (older library entries) any of them, narrowed by the spot's type
      for (const key of new Set([lc(m.name), lc(((m.form || '') + ' ' + m.name).trim())])) (DMX_NAMES[key] = DMX_NAMES[key] || []).push(m.id);
    }
  }
  return advisor;
}

// The lair the bridge has read: stages[f].options[k] = {type, links, ...}; null until all of 2-4-4 are known.
function buildStages(s, ctl) {
  const rows = s.map && s.map.rows ? s.map.rows : [];
  const L = s.lair;
  const stages = [];
  for (let f = 0; f < 4; f++) {
    const r = rows[f] || [];
    const options = [];
    for (let k = 0; k < ROW_SIZES[f]; k++) {
      const c = r.length === ROW_SIZES[f] ? r[k] : null;
      const over = ctl.types && ctl.types[f + ',' + k];
      const o = { type: over || (c ? lc(c.type) : null), x: c ? c.x : null, mon: null, event: null, links: [], linkEvents: {}, learn: f < 3 && (over || c) ? 1 : 0 };
      if (f < 3 && L && L.links && L.links.length === 3 && L.links[f] && L.links[f].length === ROW_SIZES[f]) {
        o.links = L.links[f][k].slice();
        o.cross = !!(L.cross || []).some((x) => x.sources.some(([ff, kk]) => ff === f && kk === k));
      }
      options.push(o);
    }
    stages.push({ options, chosen: null, pre: null });
  }
  // species the map reader recognised from the silhouette library (only a clear winner)
  if (L && L.spots) L.spots.forEach((row, f) => (row || []).forEach((g, k) => {
    const o = stages[f] && stages[f].options[k];
    if (!o || !g || !g.length) return;
    // drop the species that cannot stand at a spot of this type (the silhouette match alone ignores the label)
    g = g.filter((x) => { const ids = DMX_NAMES[lc(x.name)] || []; return !o.type || !ids.length || ids.some((id) => { const mm = advisor && advisor.mon(id); return !mm || mm.types.map(lc).includes(o.type); }); });
    if (!g.length) return;
    const top = g[0], second = g[1];
    // training mode: how much fighting here would teach the library (0 = already predicted for sure, 1 = nothing usable)
    const sure = !!(L.cover && L.cover[o.type] && top.score >= 0.92 && (!second || top.score - second.score >= 0.06));
    o.learn = sure ? 0 : 1 - 0.5 * Math.max(0, Math.min(1, (top.score - 0.6) / 0.32));
    if (top.score >= 0.6 && (!second || top.score - second.score >= 0.06)) o.suspect = { name: top.name, score: top.score, by: 'library' };   // the guess the battle log uses
    // only declare a species on the route when the library holds a silhouette of every rental of this type and the match is very likely right (>= 0.92 with a 0.06 lead: 97% right in leave-one-out on the library, 0.95 was 100% but named only 1 spot in 10)
    // (a wrong species steers the route); lower guesses still show in the silhouette list and battle log
    if (L.cover && L.cover[o.type] && top.score >= 0.92 && (!second || top.score - second.score >= 0.06)) {
      const m = (DMX_NAMES[lc(top.name)] || []).find((id) => { const mm = advisor && advisor.mon(id); return !o.type || !mm || mm.types.map(lc).includes(o.type); });
      if (m) { o.mon = m; o.monGuess = top.name; }
    }
  }));
  // training mode: Pokémon you named by hand for a spot (Training spots panel) count as known; how much a fight would still teach
  // the library about it follows how many silhouettes of that species it holds (3 is enough)
  const depth = (L && L.depth) || {};
  const libName = (m) => ((m.form || '') + ' ' + m.name).trim();
  const fixes = ctl.guessFix || {};
  for (let f = 0; f < 3; f++) stages[f].options.forEach((o, k) => {
    const id = fixes[f + ',' + k], m = id && advisor && advisor.mon(id);
    if (!m) return;
    const n = depth[lc(libName(m))] || depth[lc(m.name)] || 0;
    o.suspect = { name: libName(m), score: 1, by: 'you' };
    o.mon = id; o.monGuess = libName(m);
    o.learn = Math.max(0, 1 - n / 3);
  });
  // an encounter past a crossroads is read once (ks = the fights feeding it): it lies on every one of their routes to path j
  if (L && L.events) for (const e of L.events) for (const k of e.ks || [e.k]) {
    const o = stages[e.f] && stages[e.f].options[k];
    if (!o) continue;
    if (e.j === null) { o.post = e.kind; o.cross = true; } else o.linkEvents[e.j] = e.kind;
  }
  return stages;
}

// every fight on the map, typed; up to two fight labels may be unread (a blurry capture): those count as an average fight.
// The boss's own label is not needed (the boss is known, or its candidates are).
const complete = (stages) => stages.every((st, f) => st.options.length === ROW_SIZES[f]) &&
  stages.slice(0, 3).reduce((n, st) => n + st.options.filter((o) => !o.type).length, 0) <= 2;

// Which row is the player choosing a path for. Fights seen so far = the row index (before fight 1 it is row 0).
function currentRow(s, ctl) {
  if (ctl.row != null) return ctl.row;
  return Math.max(0, Math.min(3, s.fight_no || 0));
}

// Who in the run is a real person. Your name is first on the draft. A teammate is real when you marked them on the control page,
// else when their name was seen in the lobby while people were being invited; everyone else is a CPU. Before the draft names are
// known, the control page's head count is used.
function kindsOf(s, ctl) {
  const names = (s.pick && s.pick.players) || [];
  const lobby = (s.lobby && s.lobby.names) || [];
  const fix = ctl.real || {};
  const out = [];
  for (let i = 0; i < 4; i++) {
    const name = names[i] || null;
    let kind;
    if (i === 0) kind = 'me';
    else if (name && fix[name] != null) kind = fix[name] ? 'human' : 'cpu';
    else if (name && names.length >= 2) kind = lobby.some((w) => nrm(w) === nrm(name)) ? 'human' : 'cpu';
    else kind = i <= (ctl.humans || 1) - 1 ? 'human' : 'cpu';
    out.push({ name, kind, how: i === 0 ? 'you' : name && fix[name] != null ? 'set by hand' : name && names.length >= 2 ? (kind === 'human' ? 'seen in the lobby' : 'not in the lobby') : 'head count' });
  }
  return out;
}
const humansOf = (s, ctl) => kindsOf(s, ctl).filter((k) => k.kind !== 'cpu').length;

function buildTeam(s, ctl, adv) {
  const names = (s.pick && s.pick.players) || [];
  const picks = (s.pick && s.pick.picks) || {};
  const party = s.party || [];
  const team = [], kinds = kindsOf(s, ctl);
  for (let i = 0; i < 4; i++) {
    let mon = i === 0 ? ctl.me || picks[names[0]] : picks[names[i]];
    if (i === 0 && !mon) mon = ctl.me;
    if (i > 0 && ctl.allies && ctl.allies[i - 1]) mon = ctl.allies[i - 1];
    team.push({ id: 'm' + i, kind: kinds[i].kind, name: kinds[i].name, mon: mon && adv.mon(mon) ? mon : null,
      hp: HPS(party[i] && party[i].hp) });
  }
  return team;
}

// Matches what is on screen right now to lair nodes (f,k): same type, same x (the map only scrolls up and down).
function matchLive(labels, stages, prefRow) {
  const out = [];
  for (const l of labels || []) {
    const t = lc(l.type);
    let best = null;
    stages.forEach((st, f) => st.options.forEach((o, k) => {
      if (o.type !== t || o.x == null) return;
      const dx = Math.abs(o.x - l.x);
      if (dx > 90) return;
      const sc = dx + Math.abs(f - prefRow) * 1000;
      if (!best || sc < best.sc) best = { f, k, sc };
    }));
    out.push({ label: l, type: t, f: best ? best.f : null, k: best ? best.k : null });
  }
  return out;
}

// Training mode (Garrett, Dec 23): still beat the boss, but among the routes within TRAIN_SLACK of the best score, take the one that
// meets the most Pokémon the silhouette library cannot yet name for sure (a fight is the only way it learns one).
const TRAIN_SLACK = 0.10, TRAIN_SLACK_MAX = 0.30;   // ctl.training: true = balanced, 'max' = learn first
function applyTraining(adviseMap, stages, row, slack) {
  // a suspected Pokémon counts once per route (fighting it at one spot teaches the library the same silhouette as at another)
  const learnOf = (c) => {
    const seen = new Map(); let n = 0;
    c.pick.forEach((k, f) => {
      const o = f >= row && f < 3 && k >= 0 ? stages[f].options[k] : null;
      if (!o || !o.learn) return;
      if (!o.suspect) { n += o.learn; return; }
      const key = lc(o.suspect.name);
      seen.set(key, Math.max(seen.get(key) || 0, o.learn));
    });
    for (const v of seen.values()) n += v;
    return n;
  };
  const top = adviseMap.best, floor = top.score * (1 - slack);
  const pool = adviseMap.combos.filter((c) => c.score >= floor).map((c) => ({ c, l: learnOf(c) }));
  pool.sort((a, b) => (Math.abs(a.l - b.l) > 0.05 ? b.l - a.l : b.c.score - a.c.score));
  const pick = pool[0] || { c: top, l: learnOf(top) };
  // the route that teaches the most whatever it scores: when it lies outside the band, say so (the player can widen the band)
  let far = null;
  for (const c of adviseMap.combos) { const l = learnOf(c); if (!far || l > far.l + 0.05 || (Math.abs(l - far.l) <= 0.05 && c.score > far.c.score)) far = { c, l }; }
  const skipped = far && far.l - pick.l >= 0.5 && far.c.score < floor ? { score: Math.round(far.c.score), more: Math.round(far.l - pick.l) } : null;
  return { combo: pick.c, learn: pick.l, topScore: top.score, topLearn: learnOf(top), changed: pick.c !== top, skipped };
}

function compute(s, ctl, data, foes) {
  foes = foes || {};
  const adv = getAdvisor(data);
  const res = { ok: false, why: '', screen: s.screen, fresh: s.age != null ? s.age < 6 : true, row: 0, nodes: [], best: null, ranks: [], path: [], source: 'none' };
  const row = currentRow(s, ctl);
  res.row = row;
  const bl = bossList(s, ctl, adv), boss = bl[0];
  if (!boss) { res.why = 'No boss chosen yet (control page).'; return res; }
  const team = buildTeam(s, ctl, adv);
  if (!team.some((m) => m.mon)) { res.why = 'Your Pokémon is not known yet (control page).'; return res; }
  const humans = humansOf(s, ctl);
  const plan = { boss, bossAlt: bl.length > 1 ? bl : undefined, allies: 3, humans: humans - 1, hearts: Math.max(1, s.route && s.route.hearts != null ? s.route.hearts : 4), fightsLeft: Math.max(0, 3 - row), legendNext: false };
  const stages = buildStages(s, ctl);
  const live = (s.route && s.route.labels) || [];
  const ls = s.lair_status || {};
  const linked0 = !!(s.lair && s.lair.links && s.lair.links.length === 3);
  // the read failed, or the opening scroll is long past without one (run2 restarted mid-run): fall back to what is on screen
  const failed = !ls.busy && (ls.ok === false || (!linked0 && (s.fight_no || 0) >= 1));
  const linked = !!(s.lair && s.lair.links && s.lair.links.length === 3);
  // a route needs the whole map: every type AND the lines between the fights (types alone made it flip in run 8)
  // ...and the bridge's second read from every saved frame (the live stitch can skip frames: run 9 lost 3C to a seam)
  const settled = ls.final !== false;
  if (complete(stages) && ((linked && settled) || failed)) {
    // rows already walked: the path taken (control page), else unknown = free
    // rows already walked: the path you set by hand, else the one whose type matches the foe you fought there (and that the previous path leads to)
    for (let f = 0; f < row; f++) {
      const set = (ctl.chosen || [])[f];
      if (set != null && stages[f].options[set]) { stages[f].chosen = set; continue; }
      // the path the group decided on, seen on the map (its cloud lights up), or the one the reader matched to the foe
      const seen = (s.taken || [])[f];
      if (seen != null && stages[f].options[seen]) { stages[f].chosen = seen; continue; }
      const foe = adv.mon(foes[String(f + 1)]);
      if (!foe) continue;
      const prev = f > 0 && stages[f - 1].chosen != null ? stages[f - 1].options[stages[f - 1].chosen] : null;
      let c = stages[f].options.map((o, k) => k).filter((k) => foe.types.map(lc).includes(stages[f].options[k].type));
      if (prev && prev.links.length) { const l = c.filter((k) => prev.links.includes(k)); if (l.length) c = l; }
      if (c.length === 1) stages[f].chosen = c[0];
      else if (c.length > 1) (res.unsure = res.unsure || []).push({ f, ks: c });   // two paths of the foe's type: ask
    }
    // paths you pinned ahead (tap a fight on the console's map): the route is planned through them
    res.pinned = [];
    for (let f = row; f < 3; f++) {
      const set = (ctl.chosen || [])[f];
      if (set != null && stages[f] && stages[f].options[set]) { stages[f].chosen = set; res.pinned[f] = set; }
    }
    res.chosen = stages.map((st, f) => (f < row ? st.chosen : null));
    // only the boss's type known ("Anything is fine", a friend's lobby): plan against each legendary it can be, and take the
    // path most of them agree on
    const cands = (s.bosses || []).map((b) => adv.mon(b)).filter(Boolean);
    let adviseMap = null;
    if (cands.length > 1) {
      // Each route is scored against every candidate and the best AVERAGE wins. (Counting only which route each candidate
      // ranks first splits the vote across near-identical routes, and a route nobody likes much can win on a tie.)
      const tot = new Map(), firsts = [];
      let used = 0, fork = -1, from = 0;
      for (const c of cands) {
        const a = adv.adviseMap({ stages, battle: Math.max(1, row), fightDone: row > 0, team, plan: { ...plan, boss: c }, hearts: plan.hearts });
        if (!a || !a.best) continue;
        used++; fork = a.fork; from = a.from; firsts.push(a.best.pick.join(','));
        for (const cb of a.combos) {
          const key = cb.pick.join(','), v = tot.get(key) || { sum: 0, pick: cb.pick, best: cb };
          v.sum += cb.score;
          if (cb.score > v.best.score) v.best = cb;
          tot.set(key, v);
        }
      }
      if (used) {
        const rows = [...tot.values()].map((v) => ({ ...v.best, score: v.sum / used })).sort((x, y) => y.score - x.score);
        const byOption = new Map();
        if (fork >= 0) for (const r of rows) byOption.set(r.pick[fork], Math.max(byOption.get(r.pick[fork]) ?? 0, r.score));
        adviseMap = { best: rows[0], combos: rows, fork, byOption, from };
        const favour = firsts.filter((k) => k === rows[0].pick.join(',')).length;
        res.bossNote = `Boss not known: planned against ${cands.length} ${lc(cands[0].types.find((t) => cands.every((c) => c.types.includes(t))) || '')}-type legendaries (best average across them; ${favour} rank this route first).`;
      }
    } else adviseMap = adv.adviseMap({ stages, battle: Math.max(1, row), fightDone: row > 0, team, plan, hearts: plan.hearts });
    if (ctl.training && adviseMap && adviseMap.best && adviseMap.combos && adviseMap.combos.length) {
      const t = applyTraining(adviseMap, stages, row, ctl.training === 'max' ? TRAIN_SLACK_MAX : TRAIN_SLACK);
      res.training = { learn: Math.round(t.learn * 10) / 10, topLearn: Math.round(t.topLearn * 10) / 10, topScore: Math.round(t.topScore), changed: t.changed, skipped: t.skipped, max: ctl.training === 'max' };
      if (t.changed) {
        adviseMap.best = t.combo;
        // the fork's per-path scores keep meaning "best route through it": the training pick is the one that may sit below them
      }
    }
    if (adviseMap && adviseMap.best) {
      res.ok = true; res.source = 'map';
      res.best = adviseMap.best;
      res.fork = adviseMap.fork;
      res.byOption = [...adviseMap.byOption.entries()];
      res.path = adviseMap.best.pick; // best path index per row
      // the site (a room) shows the route the console page showed, its 90 s lock included, not one worked out again a moment later
      const sh = ctl.site && s.shown_route;
      if (sh && sh.row === row && Array.isArray(sh.path) && sh.path.length === res.path.length && sh.path.every((k, f) => k == null || (stages[f] && stages[f].options[k]))) {
        res.consoleRoute = true;
        if (sh.path.join(',') !== res.path.join(',')) { res.path = sh.path.slice(); res.shownDiffers = true; }
      }
      LAST_ROUTE = { path: res.path, stages, chosen: res.chosen };
      res.nodes = matchLive(live, stages, row);
      res.stages = stages.map((st) => st.options.map((o) => ({ type: o.type, links: o.links, guess: o.monGuess || null, learn: o.learn || 0, suspect: o.suspect || null })));
      // how many of the 9 fight spots the library already names for sure (the goal: all of them, right after the map scroll)
      res.predicted = { sure: stages.slice(0, 3).reduce((n, st) => n + st.options.filter((o) => o.type && !o.learn).length, 0), total: stages.slice(0, 3).reduce((n, st) => n + st.options.filter((o) => o.type).length, 0) };
      res.score = Math.round(adviseMap.best.score);
      // why this route: the team's strength in each fight ahead, the encounters on it, and how the next-best path at the fork compares
      try {
        const steps = adviseMap.best.steps || [], from = adviseMap.from || 0;
        res.stepInfo = {};
        steps.forEach((st, i) => { res.stepInfo[from + i] = { strength: Math.round(st.strength), event: st.event || null, faints: st.faints || 0 }; });
        LAST_ROUTE.events = res.stepInfo;     // the encounter before each fight on the route (a scientist next changes the swap advice)
        const optName = (f, k) => { const o = stages[f] && stages[f].options[k]; return o ? (o.monGuess || (o.type ? o.type[0].toUpperCase() + o.type.slice(1) : 'unread')) : '?'; };
        let alt = null;
        if (adviseMap.fork >= 0) { const bk = res.path[adviseMap.fork]; for (const [k, sc] of res.byOption) if (k !== bk && (!alt || sc > alt.score)) alt = { k, score: sc }; }
        // short: it sits under the route cards and must fit the Right now card (Garrett, Dec 12: it ran off the card)
        const why = [];
        if (res.training && res.training.changed) why.push(`training pick: score ${res.score} (the top route scores ${res.training.topScore}) but it meets ${Math.max(1, Math.round(res.training.learn - res.training.topLearn))} more Pokémon the library can't name yet`);
        else if (res.training) why.push(res.training.learn > 0 ? `training: this is also the best route; it meets ${Math.round(res.training.learn)} Pokémon the library can't name yet` : 'training: nothing left to learn on the way');
        if (res.training && res.training.skipped) why.push(`training: a route that learns ${res.training.skipped.more} more scores ${res.training.skipped.score}, over ${res.training.max ? 30 : 10}% below the best${res.training.max ? '' : ' (Training: learn first allows it)'}`);
        if (res.training && res.training.changed) { /* the comparison below would contradict the training pick */ }
        else why.push(alt ? `score ${res.score} vs ${optName(adviseMap.fork, alt.k)} ${Math.round(alt.score)}` : `score ${res.score}, the only way on`);
        if (steps.length > 1) {
          const hard = steps.reduce((a, b2) => (b2.strength < a.strength ? b2 : a));
          why.push(`toughest: ${hard.title} vs ${hard.foe} (team ${Math.round(hard.strength)})`);
        }
        const evs = steps.filter((st) => st.event).map((st) => `${{ berries: 'berries', backpacker: 'item', scientist: 'trade' }[st.event] || st.event} before ${st.title}`);
        if (evs.length) why.push(evs.join(', '));
        const sw = steps.filter((st) => st.swap).map((st) => `catch ${st.swap} in ${st.title} for the boss`);
        if (sw.length) why.push(sw.join(', '));
        if (adviseMap.best.survive != null) why.push(`hearts last ${Math.round(adviseMap.best.survive * 100)}%`);
        res.routeWhy = res.shownDiffers ? ['the route the console chose and kept (it holds a route while you choose)'] : why;
        if (res.shownDiffers) { res.stepInfo = {}; LAST_ROUTE.events = {}; }
      } catch (e) { /* the route without its reasons */ }
      return res;
    }
  }
  // The whole lair is not read. Until the reader has given up, say nothing: a ranking of the types on screen can flip once the map
  // is read (run 8: Poison, then Normal a few seconds later, too late to change). Only a failed read falls back to the types on screen.
  const me = team[0].mon ? adv.mon(team[0].mon) : null;
  if (!failed) { res.why = ls.busy ? 'Reading the map… no advice until the whole map is read.' : linked && !settled ? 'Checking the map once more from every saved frame…' : (s.lair && s.lair.links ? 'Reading the type labels…' : 'Waiting for the map scroll.'); return res; }
  if (me && live.length) {
    const ranks = adv.rankPaths(me, 1, live.map((l) => lc(l.type)), { allies: 3, humans: humans - 1 });
    res.ok = true; res.source = 'types'; res.ranks = ranks;
    res.nodes = live.map((l) => ({ label: l, type: lc(l.type), f: null, k: null }));
    res.why = 'The map could not be read (' + (ls.why || 'no read this run') + '): ranking only the paths on screen against your Pokémon, so the rest of the route is not considered.';
  } else res.why = 'Waiting for the map.';
  return res;
}
// The draft: rank the Pokémon on the three cards against the final boss(es) and the rest of the run.
function computePick(s, ctl, data, memo) {
  const adv = getAdvisor(data);
  // the cards on screen now, plus the ones seen earlier in other slots (a card the text box hides is still on offer); picked ones are gone
  const taken = new Set(Object.values((s.pick && s.pick.picks) || {}));
  const seen = new Map();
  for (const [slot, id] of Object.entries((memo && memo.cards) || {})) seen.set(+slot, { id, slot: +slot });
  for (const o of (s.pick && s.pick.offer) || []) if (o.slot != null) seen.set(o.slot, { id: o.id, slot: o.slot });
  const offer = [...seen.values()].filter((o) => adv.mon(o.id) && !taken.has(o.id));
  const res = { ok: false, why: '', cards: [] };
  if (!offer.length) { res.why = 'Waiting for the cards.'; return res; }
  let bosses = ((s.bosses && s.bosses.length) ? s.bosses : ctl.boss ? [ctl.boss] : []).map((b) => adv.mon(b)).filter(Boolean);
  const humans = humansOf(s, ctl);
  const rows = offer.map((o, i) => ({ id: o.id, slot: o.slot != null ? o.slot : i, v: 0 }));
  if (bosses.length) {
    for (const boss of bosses) {
      const plan = { boss, allies: 3, humans: humans - 1, hearts: 4, fightsLeft: 3, legendNext: false };
      for (const r of adv.rankPicks(rows.map((x) => x.id), plan)) {
        const row = rows.find((x) => x.id === r.id);
        row.v += r.value / bosses.length;
        if (!row.reasons) row.reasons = r.reasons;
      }
    }
    // a plain-language standing: how this card ranks among all rentals for this run (value against the boss and the fights before)
    const all = rentalValues(adv, bosses, humans);
    for (const r of rows) r.pct = Math.round(100 * all.filter((v) => v < r.v).length / Math.max(1, all.length));
    res.boss = bosses.length === 1 ? bosses[0].name : null;   // a mystery boss: "this run", not the first candidate's name
  } else {
    const c = { allies: 3, humans: humans - 1 };
    for (const r of rows) r.v = adv.generic(adv.mon(r.id), c);
    res.why = 'No boss chosen: ranked on general strength (pick the boss on the control page).';
  }
  rows.sort((a, b) => b.v - a.v);
  const top = rows[0] ? rows[0].v : 0;
  res.cards = rows.map((r, i) => ({ id: r.id, slot: r.slot, score: Math.round(r.v), rank: i + 1, name: adv.mon(r.id).name, pct: r.pct, reasons: r.reasons || [],
    grade: gradeOf(r.pct), general: generalPct(adv, r.id, humans), behind: i === 0 || !top ? 0 : Math.round(100 * (top - r.v) / Math.abs(top)) }));
  res.hidden = [0, 1, 2].filter((k) => !seen.has(k) || taken.has(seen.get(k).id));
  res.ok = true;
  return res;
}
// every rental's value for this run, to say where a card stands ("better than 85% of rentals"); cached per boss and head count
const RV = {};
function rentalValues(adv, bosses, humans) {
  const key = bosses.map((b) => b.id).join(',') + '|' + humans;
  if (RV[key]) return RV[key];
  const ids = DMX_ALL_RENTALS(), sum = new Map(ids.map((id) => [id, 0]));
  for (const boss of bosses) {
    const plan = { boss, allies: 3, humans: humans - 1, hearts: 4, fightsLeft: 3, legendNext: false };
    for (const r of adv.rankPicks(ids, plan)) sum.set(r.id, sum.get(r.id) + r.value / bosses.length);
  }
  return (RV[key] = [...sum.values()]);
}
let RENTAL_IDS = null;
function DMX_ALL_RENTALS() { return RENTAL_IDS || (RENTAL_IDS = ADV_DATA.rentals.map((m) => m.id)); }
// where a Pokémon stands among all rentals: in general (vs the den's regular foes) and for this run (the boss and what is on the route)
const RG = {};
function generalPct(adv, id, humans) {
  const key = String(humans);
  if (!RG[key]) RG[key] = DMX_ALL_RENTALS().map((x) => adv.generic(adv.mon(x), { allies: 3, humans: humans - 1 }));
  const v = adv.generic(adv.mon(id), { allies: 3, humans: humans - 1 }), all = RG[key];
  return Math.round(100 * all.filter((x) => x < v).length / Math.max(1, all.length));
}
const RR = {};
function runPct(adv, id, plan) {
  const key = [plan.boss.id, plan.humans, plan.next ? plan.next.mon + '/' + plan.next.type : '', plan.legendNext].join('|');
  if (!RR[key]) RR[key] = DMX_ALL_RENTALS().map((x) => adv.value(adv.mon(x), 1, plan));
  const v = adv.value(adv.mon(id), 1, plan), all = RR[key];
  return Math.round(100 * all.filter((x) => x < v).length / Math.max(1, all.length));
}
function ranksOf(s, ctl, id) {
  const adv = getAdvisor(ADV_DATA), plan = teamPlan(s, ctl, adv), m = adv.mon(id);
  if (!m) return null;
  const g = generalPct(adv, id, humansOf(s, ctl));
  return { general: g, generalGrade: gradeOf(g), run: plan ? runPct(adv, id, plan) : null, runGrade: plan ? gradeOf(runPct(adv, id, plan)) : '' };
}
const gradeOf = (pct) => (pct == null ? '' : pct >= 90 ? 'Excellent' : pct >= 75 ? 'Great' : pct >= 55 ? 'Good' : pct >= 35 ? 'Fair' : 'Weak');
// what a swap's gain means, in words
// swap rows carry percentile points gained (pg) at full health, or the HP-based gain when badly hurt: one scale, same cutoffs as the verdict
const swapWord = (x) => (x.fresh ? 'only fresh HP' : x.score >= 5 ? 'clear upgrade' : x.score >= 3 ? 'slight upgrade' : x.score >= 0 ? 'up to you' : x.score > -5 ? 'slight downgrade' : 'clear downgrade');
const gainWord = (g) => (g >= 8 ? 'clear upgrade' : g >= 3 ? 'slight upgrade' : g > -3 ? 'about even' : 'worse');

// The fight: what to do this turn, with the move rows' screen positions so the overlay can mark them.
const nrm = (x) => (x || '').toLowerCase().replace(/[^a-z0-9]/g, '');
const myNameOf = (s) => (s.pick && s.pick.players && s.pick.players[0]) || null;
// the moves used this fight (run2 fight.used: who, move, turn), as the advisor wants them: whose they were relative to `name`
function usedBy(f, name) {
  return ((f && f.used) || []).map((u) => ({ move: u.move, turn: u.turn, mine: !!name && nrm(u.who) === nrm(name) }));
}
// The fight's state for the page, all from the battle log: each side's stat changes and status, what is up on the field (screens,
// Tailwind, Trick Room, weather, terrain), and the projected turn order by Speed (stages, paralysis, Tailwind, Trick Room).
// Speed abilities count (Swift Swim and the other weather ones, Surge Surfer, Quick Feet, Unburden, Slow Start) unless the foe's
// shockwave switched them off. Priority moves and Speed ties can change the order; a boss that acts twice moves a second time later in the turn (the log shows it
// both right after its first move and last), so that one is shown apart.
// Weather and terrain set by an ability as the fight opens (Politoed's Drizzle, a Tapu's Surge): that message plays before the
// console reads the battle text reliably, so when nothing was read, the first 5 turns take it from the abilities of the Pokemon in
// the fight. Several setters: the slowest goes off last, so its weather (or terrain) is the one that stays.
const ABILITY_WEATHER = { 'Drizzle': 'rain', 'Drought': 'sun', 'Sand Stream': 'sand', 'Snow Warning': 'hail' };
const ABILITY_TERRAIN = { 'Electric Surge': 'electric', 'Psychic Surge': 'psychic', 'Grassy Surge': 'grassy', 'Misty Surge': 'misty' };
function fieldNow(s, ctl, data) {
  const f = s.fight || {}, out = { weather: f.weather || null, terrain: f.terrain || null, from: {} };
  const turn = f.turn || 1;
  if ((out.weather && out.terrain) || turn > 5 || !(s.battle && s.battle.foe)) return out;
  const adv = getAdvisor(data), team = buildTeam(s, ctl, adv);
  const ids = [(s.battle && s.battle.me) || team[0].mon, ...team.slice(1).map((t) => t.mon), s.battle.foe].filter(Boolean);
  const mons = ids.map((id) => adv.mon(id)).filter(Boolean).sort((a, b) => DMX.statsAt(b)[5] - DMX.statsAt(a)[5]);
  for (const m of mons) {
    if (!out.weather || out.from.weather) { const w = ABILITY_WEATHER[m.ability]; if (w && !f.weather) { out.weather = w; out.from.weather = `${m.name}'s ${m.ability}`; } }
    if (!out.terrain || out.from.terrain) { const t = ABILITY_TERRAIN[m.ability]; if (t && !f.terrain) { out.terrain = t; out.from.terrain = `${m.name}'s ${m.ability}`; } }
  }
  return out;
}
// What each fight chip means, for the hover text (the console page and the site show the same). Gen 8 rules, as the calc uses them.
const GROUNDED = ' (only Pokémon on the ground: not Flying-type, no Levitate or Air Balloon)';
const CHIP_HELP = {
  burned: 'Burned: loses 1/16 of its HP each turn, and its physical moves do half damage (not with Guts).',
  paralyzed: 'Paralyzed: Speed halved, and a 1 in 4 chance each turn that it can’t move.',
  poisoned: 'Poisoned: loses 1/8 of its HP each turn.',
  asleep: 'Asleep: can’t move until it wakes up, 1 to 3 turns.',
  frozen: 'Frozen: can’t move; a 1 in 5 chance to thaw each turn, and a Fire move thaws it.',
  'badly poisoned': 'Badly poisoned: loses 1/16 of its HP, then 2/16, 3/16… more each turn.',
  confused: 'Confused: for 2 to 5 turns, a 1 in 3 chance each turn to hit itself instead of using its move. No mark on screen: read from the battle text.',
  'Helping Hand': 'Helping Hand: its move this turn does 1.5× damage.',
  Reflect: 'Reflect: physical moves do about two-thirds damage to that side (with several Pokémon on the field). A critical hit ignores it.',
  'Light Screen': 'Light Screen: special moves do about two-thirds damage to that side (with several Pokémon on the field). A critical hit ignores it.',
  'Aurora Veil': 'Aurora Veil: physical and special moves do about two-thirds damage to that side. A critical hit ignores it.',
  Tailwind: 'Tailwind: doubles your side’s Speed.',
  'Trick Room': 'Trick Room: the slowest Pokémon move first.',
  Safeguard: 'Safeguard: your side can’t be given status conditions.',
  Mist: 'Mist: your side’s stats can’t be lowered.',
  Rain: 'Rain: Water moves 1.5×, Fire moves half. Swift Swim doubles Speed; Thunder and Hurricane always hit.',
  Sun: 'Sun: Fire moves 1.5×, Water moves half. Chlorophyll doubles Speed; Solar Beam fires in one turn.',
  Sand: 'Sandstorm: Pokémon that aren’t Rock, Ground or Steel lose 1/16 of their HP each turn; Rock types get 1.5× Sp. Def. Sand Rush doubles Speed.',
  Hail: 'Hail: Pokémon that aren’t Ice lose 1/16 of their HP each turn. Blizzard always hits; Slush Rush doubles Speed; Aurora Veil can be used.',
  'Electric Terrain': 'Electric Terrain: Electric moves 1.3×, and no one can fall asleep' + GROUNDED + '. Surge Surfer doubles Speed; Rising Voltage 2×.',
  'Grassy Terrain': 'Grassy Terrain: Grass moves 1.3×, everyone heals 1/16 of their HP each turn, and Earthquake and Bulldoze do half' + GROUNDED + '. Grassy Glide gets priority.',
  'Psychic Terrain': 'Psychic Terrain: Psychic moves 1.3×, and priority moves can’t hit' + GROUNDED + '. Expanding Force 1.5×.',
  'Misty Terrain': 'Misty Terrain: Dragon moves do half, and no one can get a status condition' + GROUNDED + '.',
};
const STAT_HELP = { 'Atk': ['Attack', 'its physical moves do more damage', 'its physical moves do less damage'], 'Sp. Atk': ['Sp. Atk', 'its special moves do more damage', 'its special moves do less damage'],
  'Def': ['Defense', 'it takes less from physical moves', 'it takes more from physical moves'], 'Sp. Def': ['Sp. Def', 'it takes less from special moves', 'it takes more from special moves'],
  'Speed': ['Speed', 'it moves earlier in the turn', 'it moves later in the turn'] };
function chipHelp(c) {
  const st = c.t.match(/^([+-]\d) (.+)$/);
  let h;
  if (st) {
    const n = +st[1], k = n >= 0 ? (2 + n) / 2 : 2 / (2 - n), d = STAT_HELP[st[2]] || [st[2], '', ''];
    h = `${d[0]} ×${+k.toFixed(2)} (${n > 0 ? 'raised' : 'lowered'} ${Math.abs(n)} stage${Math.abs(n) === 1 ? '' : 's'}): ${n > 0 ? d[1] : d[2]}. The foe’s shockwave wipes your side’s stat changes, not its own.`;
  } else {
    const name = c.t.replace(/ \d+$/, ''), n = c.t.match(/ (\d+)$/);
    h = CHIP_HELP[name] || CHIP_HELP[name[0].toUpperCase() + name.slice(1)] || '';
    if (n) h += ` ${n[1]} turn${n[1] === '1' ? '' : 's'} left.`;
  }
  if (c.from) h += ` From ${c.from}.`;
  if (c.title) h += ` (${c.title})`;
  return h.trim();
}
const fieldOf = (s, ctl, data) => { const x = fieldNow(s, ctl, data); return { weather: x.weather, terrain: x.terrain }; };
const STAGE_NAME = { atk: 'Atk', def: 'Def', spa: 'Sp. Atk', spd: 'Sp. Def', spe: 'Speed' };
const FIELD_TURNS = { 'Reflect': 5, 'Light Screen': 5, 'Aurora Veil': 5, 'Tailwind': 4, 'Safeguard': 5, 'Mist': 5, 'Trick Room': 5 };
function fightState(s, ctl, data) {
  const adv = getAdvisor(data), f = s.fight || {}, m = f.mods || {}, turn = f.turn || 1;
  // run2 keys players by their lower-cased name ('foe' for the foe): match them the way names are matched everywhere else
  const nk = (k) => (k === 'foe' ? 'foe' : nrm(k));
  const st = Object.fromEntries(Object.entries(m.stages || {}).map(([k, v]) => [nk(k), v]));
  const burned = (m.burned || []).map(nk), para = (m.para || []).map(nk);
  const helped = (m.helped || []).map(nk);
  const status = Object.fromEntries(Object.entries(m.status || {}).map(([k, v]) => [nk(k), v])), confused = (m.confused || []).map(nk);
  const STATUS_WORD = { psn: 'poisoned', tox: 'badly poisoned', slp: 'asleep', frz: 'frozen' };
  const chips = (key) => {
    const out = Object.entries(st[key] || {}).filter(([, v]) => v).map(([k, v]) => ({ t: `${v > 0 ? '+' : ''}${v} ${STAGE_NAME[k] || k}`, good: v > 0 }));
    if (burned.includes(key)) out.push({ t: 'burned', good: false });
    if (para.includes(key)) out.push({ t: 'paralyzed', good: false });
    if (STATUS_WORD[status[key]]) out.push({ t: STATUS_WORD[status[key]], good: false });
    if (confused.includes(key)) out.push({ t: 'confused', good: key === 'foe' });
    if (helped.includes(key)) out.push({ t: 'Helping Hand', good: true });
    return out;
  };
  const team = buildTeam(s, ctl, adv), meKey = nrm(team[0].name || '');
  const foeChips = chips('foe');
  if (f.foe_status) foeChips.push({ t: { brn: 'burned', par: 'paralyzed', psn: 'poisoned', slp: 'asleep', frz: 'frozen' }[f.foe_status] || f.foe_status, good: true });
  for (const [k, n] of Object.entries(m.screens || {})) foeChips.push({ t: `${{ reflect: 'Reflect', light: 'Light Screen', veil: 'Aurora Veil' }[k] || k} ${n}`, good: false, title: 'the foe’s own screen, weakening your hits' });
  // our side's field effects: the last use of each, while it lasts
  const field = [];
  const fld = fieldNow(s, ctl, data), left = Math.max(1, 6 - turn);
  if (fld.weather) field.push({ t: fld.weather[0].toUpperCase() + fld.weather.slice(1), kind: 'weather', key: fld.weather, from: fld.from.weather ? `${fld.from.weather}, set as the fight opened (${left} turn${left === 1 ? '' : 's'} left)` : null });
  if (fld.terrain) field.push({ t: fld.terrain[0].toUpperCase() + fld.terrain.slice(1) + ' Terrain', kind: 'terrain', key: fld.terrain, from: fld.from.terrain ? `${fld.from.terrain}, set as the fight opened (${left} turn${left === 1 ? '' : 's'} left)` : null });
  const last = {};
  for (const u of f.used || []) if (FIELD_TURNS[u.move] && (!last[u.move] || u.turn >= last[u.move])) last[u.move] = u.turn;
  const up = {};
  const ours = [];
  for (const [mv, t] of Object.entries(last)) { const left = FIELD_TURNS[mv] - (turn - t); if (left > 0 && turn >= t) { up[mv] = left; (mv === 'Trick Room' ? field : ours).push({ t: `${mv} ${left}`, good: true }); } }
  // turn order
  // Speed abilities. The foe's shockwave ("nullified the stat changes and Abilities") switches ours off until that Pokemon faints.
  const back = (m.abil_back || []).map(nk), gone = (m.item_gone || []).map(nk);
  const WEATHER_SPEED = { 'Swift Swim': 'rain', 'Chlorophyll': 'sun', 'Sand Rush': 'sand', 'Slush Rush': 'hail' };
  const spe = (id, key, ours, why) => {
    const mon = id && adv.mon(id); if (!mon) return null;
    let v = DMX.statsAt(mon)[5];
    const n = (st[key] || {}).spe || 0;
    if (n) { v *= n >= 0 ? (2 + n) / 2 : 2 / (2 - n); why.push(`${n > 0 ? '+' : ''}${n} Speed`); }
    const ab = mon.ability, off = ours && m.nullified && !back.includes(key);
    const statused = key === 'foe' ? !!f.foe_status : burned.includes(key) || para.includes(key);
    if (ab && off && [...Object.keys(WEATHER_SPEED), 'Surge Surfer', 'Quick Feet', 'Unburden', 'Slow Start'].includes(ab)) why.push(`${ab} switched off by the shockwave`);
    else if (ab) {
      if (WEATHER_SPEED[ab] && fld.weather === WEATHER_SPEED[ab]) { v *= 2; why.push(`${ab} ×2`); }
      if (ab === 'Surge Surfer' && fld.terrain === 'electric') { v *= 2; why.push('Surge Surfer ×2'); }
      if (ab === 'Quick Feet' && statused) { v *= 1.5; why.push('Quick Feet ×1.5'); }
      if (ab === 'Unburden' && key !== 'foe' && gone.includes(key)) { v *= 2; why.push('Unburden ×2 (item used up)'); }
      if (ab === 'Slow Start' && turn <= 5) { v *= 0.5; why.push('Slow Start ½'); }
    }
    // paralysis halves Speed, except with Quick Feet working
    if ((key === 'foe' ? f.foe_status === 'par' : para.includes(key)) && !(ab === 'Quick Feet' && !off)) { v *= 0.5; why.push('paralyzed ½'); }
    if (ours && up['Tailwind']) { v *= 2; why.push('Tailwind ×2'); }
    return Math.floor(v);
  };
  const down = (f.down || []).map(nrm);
  const order = [];
  team.forEach((t, i) => {
    const id = i === 0 ? (s.battle && s.battle.me) || t.mon : t.mon, key = nrm(t.name || '');
    if (!id) return;
    const why = [];
    order.push({ name: t.name || (i === 0 ? 'You' : 'P' + (i + 1)), mon: id, spe: spe(id, key, true, why), why, me: i === 0, down: down.includes(key) });
  });
  const foe = s.battle && s.battle.foe;
  if (foe) { const why = []; order.push({ name: (adv.mon(foe) || {}).name || 'Foe', mon: foe, spe: spe(foe, 'foe', false, why), why, foe: true, twice: !!f.weak }); }
  const tr = !!up['Trick Room'];
  order.sort((a, b) => ((b.spe ?? -1) - (a.spe ?? -1)) * (tr ? -1 : 1));
  const help = (cs) => cs.map((c) => ({ ...c, title: chipHelp(c) }));
  return { me: help(chips(meKey).concat(ours)), foe: help(foeChips), field: help(field), order, trickRoom: tr };
}
// What the battle log says about one player this fight, for the move advice: their stat stages, the foe's, and a burn or paralysis
// (run2 fight.mods). Empty when nothing was logged, so the advice is as before.
function modsFor(f, name) {
  const m = (f && f.mods) || {}, key = nrm(name || '');
  const byKey = (o) => { for (const [k, v] of Object.entries(o || {})) if (k !== 'foe' && nrm(k) === key) return v; return null; };
  const has = (arr) => !!key && (arr || []).some((k) => nrm(k) === key);
  const st = byKey(m.stages), fs = (m.stages || {}).foe;
  return { stages: st && Object.keys(st).length ? st : undefined, foeStages: fs && Object.keys(fs).length ? fs : undefined,
    status: has(m.burned) ? 'brn' : has(m.para) ? 'par' : undefined };
}
// Whether a player (null = you) moves before the foe this turn, by the same turn order the page shows; null when it can't be told
function beforeFoe(s, ctl, data, name) {
  try {
    const o = fightState(s, ctl, data).order;
    const me = name == null ? o.findIndex((x) => x.me) : o.findIndex((x) => !x.foe && nrm(x.name) === nrm(name)), foe = o.findIndex((x) => x.foe);
    if (me < 0 || foe < 0 || o[me].spe == null || o[foe].spe == null || o[me].spe === o[foe].spe) return null;
    return me < foe;
  } catch (e) { return null; }
}
// Projected vs actual damage: each hit the console measured (run2 dmg_obs: the foe's HP bar before and after) against what the calc
// expects under the same conditions, all read off the battle log: stat stages on both sides, crits, burns, Helping Hand, the foe's
// screens, weather. Only what cannot be measured is left out: misses, finishing blows (the bar ran out), unreadable bars.
// `factors` (median measured/projected, normal hits and Max Moves) feed back into the fight advice.
const STN = { atk: 'Atk', spa: 'Sp. Atk', def: 'Def', spd: 'Sp. Def' };
function hitConds(o) {
  const c = [];
  const st = (x, foe) => Object.entries(x || {}).forEach(([k, v]) => v && c.push(`${foe ? 'foe ' : ''}${v > 0 ? '+' : ''}${v} ${STN[k] || k}`));
  if (o.crit) c.push('crit');
  st(o.atk_st, false); st(o.foe_st, true);
  if (o.burned) c.push('burned');
  if (o.helped) c.push('Helping Hand');
  for (const k of o.screens || []) c.push('foe ' + ({ reflect: 'Reflect', light: 'Light Screen', veil: 'Aurora Veil' }[k] || k));
  if (o.weather) c.push(o.weather);
  if (o.terrain) c.push(o.terrain + ' terrain');
  return c;
}
function damageCheck(obs, data) {
  const adv = getAdvisor(data), rows = [];
  for (const o of obs || []) {
    const pr = adv.predictHit(o.mon, o.move, o.foe, { weather: o.weather, terrain: o.terrain, atkStages: o.atk_st, foeStages: o.foe_st, crit: !!o.crit, burned: !!o.burned, helped: !!o.helped, screens: o.screens });
    if (!pr || pr.frac <= 0) continue;
    const actual = Math.max(0, (o.hp0 || 0) - (o.hp1 || 0));
    // older log lines (before Dec 16) only flagged stat changes and Helping Hand, without the stages: those can't be predicted
    const old = o.atk_st === undefined && (o.foe_def || o.atk_mod || o.helped);
    const skip = o.miss ? 'missed or blocked' : o.ko ? 'finished the foe' : actual <= 0.005 ? 'no damage read' : o.help_unsure ? 'Helping Hand on someone' : old ? 'stat changes (old log)' : '';
    rows.push({ t: o.t, who: o.who, me: !!o.me, mon: o.mon, foe: o.foe, move: o.move, asMax: pr.asMax, base: pr.move, predicted: pr.frac, actual, ratio: actual / pr.frac, skip, conds: hitConds(o) });
  }
  const med = (a) => { if (!a.length) return null; const b = a.slice().sort((x, y) => x - y), k = b.length >> 1; return b.length % 2 ? b[k] : (b[k - 1] + b[k]) / 2; };
  const good = rows.filter((r) => !r.skip && r.ratio > 0.2 && r.ratio < 5);
  const fac = (max) => { const g = good.filter((r) => r.asMax === max); const m = med(g.map((r) => r.ratio)); return { n: g.length, f: m == null || g.length < 5 ? 1 : Math.min(1.6, Math.max(0.6, m)) }; };
  const n = fac(false), m = fac(true);
  return { rows, used: good.length, factors: { normal: n.f, max: m.f }, counts: { normal: n.n, max: m.n } };
}
// how many more turns the foe should take at the pace seen this fight: its HP bar at the start of each turn (run2 turn_hp)
function paceOf(f, b) {
  const th = (f && f.turn_hp) || {}, turn = (f && f.turn) || 0, now = b.foe_hp;
  const first = th['1'] != null ? th['1'] : 1;
  if (now == null || turn < 3) return null;
  const pace = (first - now) / (turn - 1);
  return pace > 0.005 ? now / pace : 99;
}
function computeFight(s, ctl, data, memo) {
  const adv = getAdvisor(data);
  const b = s.battle, res = { ok: false, why: '' };
  if (!b || !b.foe) { res.why = 'No foe read yet.'; return res; }
  const fd = s.fight || {};
  if (fd.me_down) {
    // fainted: no moves until it is back (full HP, next turn); Cheer is the turn
    return { ok: true, cheer: true, headline: 'Cheer', menu: [], dyn: null, maxed: false, why: '',
      notes: ['Your Pokémon fainted: it comes back at full HP next turn. Cheer for your team this turn.' + (fd.dynamax && fd.dynamax.ready ? ' You hold the Dynamax Energy, so the cheer is powered up.' : '')] };
  }
  // the name on screen cannot tell Dugtrio from Alolan Dugtrio: prefer the form seen with its moves (move menu), then the one set by hand
  let me = adv.mon(b.me || ctl.me);
  const same = (id) => { const m = adv.mon(id); return m && me && m.dex === me.dex ? m : null; };
  me = same(ctl.me) || same(memo && memo.me) || me;
  const foe = adv.mon(b.foe);
  if (!foe) { res.why = 'Foe not recognised.'; return res; }
  if (!me) { res.why = 'Your Pokémon is not recognised (set it on the control page).'; return res; }
  const f = s.fight || { dynamax: {} };
  const maxed = !!f.dynamax.me_active || !!b.max_moves;
  // Dynamaxed, the menu lists Max Moves; each row's PP is that of the move it replaces (row.base), so the PP stays live
  const maxRows = maxed && b.moves && b.moves.some((m) => m.base && m.pp != null) ? b.moves.map((m) => ({ name: m.base, pp: m.pp })) : null;
  const src = maxRows || (b.moves && b.moves.some((m) => m.name) && !maxed ? b.moves : (memo && memo.moves) || []);
  const ppList = me.moves.map((n) => { const m = src.find((x) => x.name && nrm(x.name) === nrm(n)); return m ? m.pp : null; });
  const pp = ppList.every((v) => v != null) ? ppList : null;
  const boss = knownBoss(s, ctl, adv);   // null with a mystery boss: no "save PP for <first candidate>"
  const humans = humansOf(s, ctl);
  let r;
  try {
    r = adv.adviseBattle({ me, hp: HPS(b.hp && b.hpmax ? b.hp / b.hpmax : 1), foe, turn: Math.max(1, f.turn || 1),
      dyn: maxed ? 'active' : f.dynamax.ready === true ? 'available' : 'unavailable', allies: 3, humans: humans - 1,
      pp, hearts: Math.max(1, s.route && s.route.hearts != null ? s.route.hearts : 4), boss: foe.boss ? null : boss || null, fightsLeft: Math.max(0, 3 - (s.fight_no || 1)),
      foeStatus: f.foe_status || null, ...fieldOf(s, ctl, data), dynTurn: (f.dynamax && f.dynamax.turn) || undefined, twice: !!f.weak, foeHp: b.foe_hp != null ? b.foe_hp : null, paceTurns: paceOf(f, b),
      used: usedBy(f, myNameOf(s)), cal: (memo && memo.cal) || null, beforeFoe: beforeFoe(s, ctl, data, null), ...modsFor(f, myNameOf(s)) });
  } catch (e) { res.why = 'Advisor error: ' + e.message; return res; }
  res.ok = true; res.headline = r.headline; res.dyn = r.dyn; res.notes = r.notes; res.maxed = maxed;
  res.race = !!r.race; res.turnNote = r.notes.find((n) => /^Turn /.test(n)) || null;
  // with real teammates: is one of them the better Dynamaxer against this foe? (CPUs never Dynamax, so only people count)
  try {
    const team = buildTeam(s, ctl, adv), down = (f.down || []).map(nrm);
    const maxBest = (m) => { const t = adv.tf(m, foe); let best = null; for (const mv of adv.damaging(t)) { const v = adv.attackValue(t, mv, foe, true).v; if (!best || v > best.v) best = { v, move: mv.name }; } return best; };
    const mine = maxBest(me);
    const mates = team.filter((m, i) => i > 0 && m.kind === 'human' && m.mon && !(m.name && down.includes(nrm(m.name))))
      .map((m) => ({ name: m.name || 'Teammate', mon: adv.mon(m.mon), b: maxBest(adv.mon(m.mon)) })).filter((x) => x.b).sort((a, b2) => b2.b.v - a.b.v);
    const top = mates[0];
    if (!maxed && !f.dynamax.me_active && mine && top && top.b.v >= mine.v * 1.25 && top.b.v - mine.v >= 0.05) {
      // damage as a share of the foe's HP bar: the foe is a Dynamaxed raid Pokemon with about 4x the HP a plain calc gives
      const pc = (v) => { v /= DMX.FOE_HP || 4; return v >= 1 ? '100%+' : Math.round(v * 100) + '%'; };
      const MAXN = { normal: 'Strike', fire: 'Flare', water: 'Geyser', electric: 'Lightning', grass: 'Overgrowth', ice: 'Hailstorm', fighting: 'Knuckle', poison: 'Ooze', ground: 'Quake', flying: 'Airstream', psychic: 'Mindstorm', bug: 'Flutterby', rock: 'Rockfall', ghost: 'Phantasm', dragon: 'Wyrmwind', dark: 'Darkness', steel: 'Steelspike', fairy: 'Starfall' };
      const mt = adv.move(top.b.move), mxName = mt && MAXN[lc(mt.type)] ? 'Max ' + MAXN[lc(mt.type)] : 'its Max Move';
      res.dmaxBy = { name: top.name, mon: top.mon.name, move: top.b.move, theirs: top.b.v, mine: mine.v };
      const why = `${top.name}'s ${top.mon.name} hits harder Dynamaxed (${mxName} from ${top.b.move}: about ${pc(top.b.v)} of its HP a hit, yours about ${pc(mine.v)}).`;
      if (f.dynamax.ready === true && ['now', 'first', 'hold'].includes(res.dyn && res.dyn.call)) res.dyn = { call: 'pass', text: `Don’t Dynamax: leave it for ${top.name}. ${why} Unused, the energy moves on to the next player.` };
      else res.notes = [`Best Dynamaxer this fight: ${why}`].concat(res.notes || []);
    }
  } catch (e) { /* advice without it */ }
  res.moveMenu = !!b.move_menu; res.cmdMenu = !!b.cmd_menu; res.dmaxPos = b.dynamax_pos || null;
  // pair each menu row with the advisor's row: by name, or by position while Dynamaxed (the menu then lists Max Moves)
  if (ctl.derived && !(b.moves || []).some((m) => m.name)) {
    // a player with no console of their own (the site, in a room): no menu on screen, so list their moves as the advisor ranks them
    res.menu = r.rows.map((x) => ({ y: null, shown: x.move, score: x.score, dmg: x.dmg != null ? x.dmg : null, cat: x.cat, pick: !!x.pick, out: !!x.out, tag: x.tags[0] || '',
      label: maxed && x.cat !== 'status' ? x.maxName || x.move : maxed ? 'Max Guard' : x.label, from: maxed ? x.move : null }));
    return res;
  }
  res.menu = (b.moves || []).map((m, i) => {
    const key = m.name || (maxed && m.base) || null;
    let row = key ? r.rows.find((x) => nrm(x.move) === nrm(key)) : null;
    if (!row && maxed) row = r.rows[i];
    // while Dynamaxed the menu shows Max Moves: name the row as the game does ("Max Geyser"), not by the move it replaces
    const maxName = !maxed ? null : m.shown && /^(max|g-max)\s/i.test(m.shown.trim()) ? m.shown.trim() : row && row.maxName ? row.maxName : null;
    return { y: m.y == null ? null : m.y, shown: m.shown, score: row ? row.score : null, dmg: row && row.dmg != null ? row.dmg : null, cat: row ? row.cat : null, pick: !!(row && row.pick), out: !!(row && row.out), tag: row ? (row.tags[0] || '') : '',
      // Dynamaxed: "Max Quake" plus the move it replaces, which the page shows in parentheses ("(Stomping Tantrum)")
      label: maxName || (row ? row.label : (m.shown || '')), from: maxName ? (row ? row.move : m.base || null) : null };
  });
  return res;
}
// Who should Dynamax this fight, for everyone to see until it happens. One Dynamax per fight (the energy is shared), so this is
// "advised" (a name, until someone does it), "active" (they did: me_active or a teammate's Max Move), "over" (their three turns
// ended) or "none" (hold it for the boss / finish the foe). Names are the team names the turn order uses; `me` marks you.
function dynWho(s, ctl, ft) {
  const f = s.fight || {}, d = f.dynamax || {};
  if (d.me_active || (ft && ft.maxed)) return { state: 'active', me: true };
  if (d.mate) return { state: 'active', name: d.mate };
  if (d.mate_over) return { state: 'over', name: d.mate_over };
  if (d.used) return { state: 'over', me: true };
  if (!ft || !ft.ok || ft.cheer) return null;
  const call = ft.dyn && ft.dyn.call;
  if (call === 'pass' && ft.dmaxBy) return { state: 'advised', name: ft.dmaxBy.name, mon: ft.dmaxBy.mon };
  if ((call === 'now' || call === 'first') && d.ready === true) return { state: 'advised', me: true, soon: call === 'first' };
  if (call === 'hold' || call === 'skip') return { state: 'none', why: call === 'hold' ? 'Hold the Dynamax for the boss' : 'No Dynamax: finish it' };
  return null;
}
// the route the map advice last chose: swaps and trades are judged against the next fight on it, not just the boss
let LAST_ROUTE = null;
function nextOnRoute(n) {
  if (!LAST_ROUTE || n >= 3) return null;
  const st = LAST_ROUTE.stages[n], k = (LAST_ROUTE.chosen && LAST_ROUTE.chosen[n] != null) ? LAST_ROUTE.chosen[n] : LAST_ROUTE.path[n];
  const o = st && k != null && k >= 0 ? st.options[k] : null;
  return o && (o.mon || o.type) ? { mon: o.mon || null, type: o.type || null } : null;
}
// The boss candidates: one when it is known (picked, or on screen), several when only its type is (a mystery boss). Planning uses
// them all (plan.bossAlt: averaged); fight advice that saves PP "for the boss" only uses a boss that is actually known: with a mystery
// boss the first candidate is just the first legendary of that type (it said "save PP for Dialga" against a Steel mystery boss).
function bossList(s, ctl, adv) {
  const ids = s.bosses && s.bosses.length ? s.bosses : ctl.boss ? [ctl.boss] : [];
  return ids.map((id) => adv.mon(id)).filter(Boolean);
}
const knownBoss = (s, ctl, adv) => { const l = bossList(s, ctl, adv); return l.length === 1 ? l[0] : null; };
function teamPlan(s, ctl, adv) {
  const bl = bossList(s, ctl, adv), boss = bl[0];
  if (!boss) return null;
  const n = s.fight_no || 0;
  const next = n < 3 ? nextOnRoute(n) : null;
  const alt = (s.bosses || []).length > 1 ? s.bosses.map((b) => adv.mon(b)).filter(Boolean) : null;   // type known, species not: judge against every candidate
  return { boss, bossAlt: alt || undefined, allies: 3, humans: humansOf(s, ctl) - 1, hearts: Math.max(1, s.route && s.route.hearts != null ? s.route.hearts : 4), fightsLeft: Math.max(0, 3 - n), legendNext: n >= 3, next: next || undefined };
}

// Backpacker: which of the offered items helps your Pokémon most.
function computeItems(s, ctl, data, memo) {
  const adv = getAdvisor(data), res = { ok: false, why: '' };
  const enc = s.encounter;
  const offered = ctl.allItems ? ['*'] : (enc && enc.offer) || [];
  if (!offered.length) { res.why = 'Waiting for the item list.'; return res; }
  const team = buildTeam(s, ctl, adv), me = adv.mon(ctl.me) || adv.mon(memo && memo.me) || team[0].mon && adv.mon(team[0].mon) || adv.mon(s.battle && s.battle.me);
  const plan = teamPlan(s, ctl, adv);
  if (!me || !plan) { res.why = !plan ? 'No boss chosen (control page).' : 'Your Pokémon is not known (control page).'; return res; }
  const src = (memo && memo.moves) || [];
  const pp = me.moves.map((n) => { const m = src.find((x) => x.name && nrm(x.name) === nrm(n)); return m ? m.pp : null; });
  const r = ctl.allItems ? adv.rankPool(me.id, DMX.HP_FRAC[team[0].hp] || 1, plan, null, pp.every((v) => v != null) ? pp : null)
    : adv.adviseItems(me.id, DMX.HP_FRAC[team[0].hp] || 1, offered, plan, null, pp.every((v) => v != null) ? pp : null);
  res.all = !!ctl.allItems;
  res.ok = true; res.rows = r.rows.map((x) => ({ item: x.item, gain: x.gain, text: x.text })); res.best = r.best && r.best.item;
  // the first Backpacker of the run: nothing is held yet (the advice used to say "nothing beats yours" to a player with no item, Dec 19,
  // after the route was changed to skip the first Backpacker), so the best offer is taken however small its gain, unless every offer hurts
  res.first = !ctl.allItems && !(enc && enc.visit > 1);
  if (res.first && !res.best && r.rows[0] && r.rows[0].gain > -1) res.best = r.rows[0].item;
  return res;
}

// After a win: swap your Pokémon for the one you just beat?
function computeSwap(s, ctl, data, foes) {
  const adv = getAdvisor(data), res = { ok: false, why: '' };
  // after the legendary the run is over: nothing to swap to
  if ((s.fight_no || 0) >= 4) { res.why = 'The legendary is the last fight: nothing to swap.'; res.boss = true; return res; }
  const cand = adv.mon((foes || {})[String(s.fight_no || 0)]);
  // HP counts (a hurt Pokemon makes an even swap worth it, more so on few hearts), but only in coarse steps (full/green/yellow/red),
  // and your own HP comes from the same party bar as everyone else's, so two players' consoles see the same team (Dec 13: each
  // console told the other player to take it)
  const plan = teamPlan(s, ctl, adv), team = buildTeam(s, ctl, adv);
  if (!cand) { res.why = 'Foe of this fight not known.'; return res; }
  // your Pokémon already is the one on offer (you just took it, and the page has not heard yet): the choice is made, never compare it with itself
  const meNow = (team.find((m) => m.kind === 'me') || {}).mon;
  const takenBy = (s.swap && s.swap.taken_by) || (meNow && meNow === cand.id && !(s.swap && s.swap.mine === cand.id) ? ((s.pick && s.pick.players && s.pick.players[0]) || 'You') : null);
  if (takenBy) {
    // already decided ("Gamey decided to take the newly caught Claydol"): the team has changed, so don't advise again
    const myName0 = (s.pick && s.pick.players && s.pick.players[0]) || '';
    res.ok = true; res.name = cand.name; res.candId = cand.id; res.taken = { name: takenBy, me: !!myName0 && nrm(takenBy) === nrm(myName0) };
    res.who = null; res.people = []; res.whyList = []; res.verdict = 'taken';
    return res;
  }
  if (!plan) { res.why = 'No boss chosen (control page).'; return res; }
  if (!team.some((m) => m.mon)) { res.why = 'Your Pokémon is not known (control page).'; return res; }
  { const n0 = s.fight_no || 0, e0 = LAST_ROUTE && LAST_ROUTE.events && LAST_ROUTE.events[n0]; if (e0 && e0.event === 'berries') plan.healNext = true; }
  const r = adv.adviseSwap(cand.id, team, plan, 'claim');
  const mine = r.rows.find((x) => x.member.kind === 'me');
  res.ok = true; res.name = cand.name; res.verdict = r.verdict; res.gain = mine ? Math.round(mine.gain) : null; res.mineVerdict = mine && !mine.fresh && mine.score >= 5 ? 'take' : mine && !mine.fresh && mine.score >= 3 ? 'maybe' : 'pass';
  res.why = mine && mine.why && mine.why[0] || '';
  // only people choose (a CPU takes it at random): the one who gains most should take it, if anyone
  const myName = (s.pick && s.pick.players && s.pick.players[0]) || 'You';
  res.people = r.eligible.map((x) => ({ name: x.member.kind === 'me' ? myName : x.member.name || 'Teammate', me: x.member.kind === 'me', mon: adv.mon(x.member.mon).name, id: x.member.mon, gain: Math.round(x.gain),
    word: swapWord(x), why: (x.why || []).slice(0, 2), betterVs: x.betterVs || [], worseVs: x.worseVs || [], lineNote: x.lineNote || '' }));
  res.whyList = mine && mine.why ? mine.why.slice(0, 3) : [];
  const top = r.eligible[0];
  res.candId = cand.id;
  res.ruling = top ? { word: swapWord(top), close: !top.fresh && r.verdict === 'close', name: top.member.kind === 'me' ? myName : top.member.name || 'Teammate', me: top.member.kind === 'me' } : null;
  res.who = top && !top.fresh && (r.verdict === 'take' || (r.verdict === 'maybe' && top.score > 0)) ? { name: top.member.kind === 'me' ? myName : top.member.name || 'Teammate', me: top.member.kind === 'me', gain: Math.round(top.gain), word: swapWord(top), close: r.verdict !== 'take' } : null;
  // a scientist next on the route: whoever takes it would trade it straight away if most rentals beat it, so taking it is pointless
  const n = s.fight_no || 0, ev = LAST_ROUTE && LAST_ROUTE.events && LAST_ROUTE.events[n];
  if (res.who && top && ev && ev.event === 'scientist') {
    const after = team.map((m) => (m === top.member ? Object.assign({}, m, { mon: cand.id }) : m));
    const sc = adv.adviseScientist(after, plan), row = sc.rows.find((x) => x.member.id === top.member.id);
    if (row && row.better >= 0.6) {
      res.skip = `A scientist comes next on the route, and ${Math.round(row.better * 100)}% of rentals beat ${cand.name}: ${res.who.me ? 'you' : res.who.name} would trade it there anyway.`;
      res.who = null;
    }
  }
  return res;
}

// Advice for the other real players (who may not run this app): their draft pick, their move each turn, and who takes a caught Pokémon.
function computeTeam(s, ctl, data, foes, memo) {
  const adv = getAdvisor(data), kinds = kindsOf(s, ctl), team = buildTeam(s, ctl, adv);
  const res = { kinds, mates: [], pick: null, swap: null };
  const real = team.filter((m, i) => i > 0 && m.kind === 'human');
  // the draft: when a real teammate is choosing, the best card still on offer is theirs to take
  const dec = s.pick && s.pick.decider;
  if (s.screen === 'pick' || (s.pick && s.pick.offer && s.pick.offer.length && !(s.fight_no > 0))) {
    const pk = computePick(s, ctl, data, memo);
    const k = kinds.find((x) => x.name && dec && nrm(x.name) === nrm(dec));
    if (pk.ok && pk.cards.length) res.pick = { decider: dec || null, kind: k ? k.kind : null, best: pk.cards[0].name, score: pk.cards[0].score, cards: pk.cards };
  }
  // the fight: each real teammate's best move against this foe (their PP and Dynamax are not visible, so full PP, no Dynamax)
  const b = s.battle, foe = b && b.foe && adv.mon(b.foe), boss = knownBoss(s, ctl, adv);
  for (const m of real) {
    const row = { name: m.name || 'Teammate', mon: m.mon ? adv.mon(m.mon).name : null, move: null, why: '' };
    const down = ((s.fight && s.fight.down) || []).some((n) => m.name && nrm(n) === nrm(m.name));
    if (!m.mon) row.why = 'Pokémon not known (draft not read)';
    else if (down && foe && s.fight_no > 0) { row.move = 'Cheer'; row.label = 'Cheer'; row.tag = 'fainted: back next turn'; row.alts = []; }
    else if (foe && s.fight_no > 0) {
      try {
        const f = s.fight || {};
        const mx = !!(f.dynamax && f.dynamax.mate && m.name && nrm(f.dynamax.mate) === nrm(m.name));   // they Dynamaxed (seen in the battle log)
        const r = adv.adviseBattle({ me: adv.mon(m.mon), hp: m.hp, foe, turn: Math.max(1, f.turn || 1), dyn: mx ? 'active' : 'unavailable', allies: 3, humans: humansOf(s, ctl) - 1,
          pp: null, hearts: Math.max(1, s.route && s.route.hearts != null ? s.route.hearts : 4), boss: foe.boss ? null : boss || null, fightsLeft: Math.max(0, 3 - (s.fight_no || 1)),
          foeStatus: f.foe_status || null, twice: !!f.weak, ...fieldOf(s, ctl, data), used: usedBy(f, m.name), cal: (memo && memo.cal) || null, beforeFoe: beforeFoe(s, ctl, data, m.name), ...modsFor(f, m.name) });
        const p = r.rows.find((x) => x.pick) || r.rows[0];
        row.move = p ? p.move : null; row.label = p ? (mx && p.cat !== 'status' ? p.maxName || p.move : mx ? 'Max Guard' : p.label) : null;
        row.tag = p && p.tags ? p.tags[0] || '' : '';
        // why not the super-effective move (the advisor's note), shortened: "beats Max Darkness (~21% vs ~19% of its HP)"
        const se = (r.notes || []).map((t) => t.match(/ over super-effective (.+?): it still hits harder \(~(\d+)% of its HP vs ~(\d+)%/)).find(Boolean);
        if (se) row.tag = `hits harder than super-effective ${se[1]} (${se[2]}% vs ${se[3]}%)`;
        if (mx && p) row.tag = `from ${p.move}` + (row.tag ? ' · ' + row.tag : '');
        row.alts = r.rows.filter((x) => x !== p && !x.out).sort((a, b2) => b2.score - a.score).slice(0, 1).map((x) => x.move);
      } catch (e) { row.why = 'advisor error: ' + e.message; }
    }
    res.mates.push(row);
  }
  // after a win: who (if anyone) should take the caught Pokémon
  if (['swap', 'catch'].includes(s.screen) || (s.swap && s.swap.new)) {
    const f2 = Object.assign({}, foes || {});
    if (s.swap && s.swap.new) f2[String(s.fight_no || 0)] = s.swap.new;
    const sw = computeSwap(s, ctl, data, f2);
    if (sw.ok) res.swap = { name: sw.name, who: sw.who, people: sw.people, verdict: sw.verdict };
  }
  return res;
}

// Scientist: trade for a random rental?
function computeScientist(s, ctl, data) {
  const adv = getAdvisor(data), res = { ok: false, why: '' };
  const plan = teamPlan(s, ctl, adv), team = buildTeam(s, ctl, adv);
  if (!plan || !team.some((m) => m.mon)) { res.why = 'Need the boss and your Pokémon (control page).'; return res; }
  const r = adv.adviseScientist(team, plan), mine = r.rows.find((x) => x.member.kind === 'me');
  res.ok = true; res.verdict = r.verdict; res.better = mine ? Math.round(mine.better * 100) : null;
  res.mineVerdict = !mine ? 'none' : mine.better >= 0.6 ? 'take' : mine.better >= 0.45 ? 'maybe' : 'pass';
  // each person decides for themselves (CPUs at random): how likely a random rental beats what they have
  res.people = r.rows.filter((x) => x.member.kind !== 'cpu').map((x) => ({ name: x.member.kind === 'me' ? 'You' : x.member.name || 'Teammate', mon: adv.mon(x.member.mon).name,
    better: Math.round(x.better * 100), verdict: x.better >= 0.6 ? 'take' : x.better >= 0.45 ? 'maybe' : 'pass' }));
  return res;
}
if (typeof module !== 'undefined') module.exports = { dynWho, fightState, chipHelp, compute, computePick, computeFight, computeItems, computeSwap, computeScientist, computeTeam, kindsOf, ranksOf, gradeOf, damageCheck };
