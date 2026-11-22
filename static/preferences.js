'use strict';
(function(root) {
  const object = value => value && typeof value === 'object' && !Array.isArray(value);
  const read = (storage, key) => { try { return JSON.parse(storage.getItem(key)); } catch { return null; } };
  const key = source => 'xcpc-v2:' + source;
  const snapshotPrefix = 'xcpc-snapshot:';
  // Limit disposable snapshots to 2 MiB of UTF-16, leaving room for preferences.
  const snapshotLimit = 1024 * 1024;
  function snapshots(storage) {
    const cached = [];
    for (let i = 0; i < storage.length; i++) {
      const name = storage.key(i);
      if (!name?.startsWith(snapshotPrefix)) continue;
      const value = storage.getItem(name) || '';
      let savedAt = 0;
      try { savedAt = Number(JSON.parse(value)._cachedAt) || 0; } catch {}
      cached.push({key:name, size:name.length + value.length, savedAt});
    }
    return cached.sort((a,b) => a.savedAt - b.savedAt);
  }
  function quotaExceeded(error) {
    return ['QuotaExceededError','NS_ERROR_DOM_QUOTA_REACHED'].includes(error?.name) || [22,1014].includes(error?.code);
  }
  function write(storage, name, value) {
    const encoded = JSON.stringify(value);
    try { storage.setItem(name, encoded); }
    catch (error) {
      if (!quotaExceeded(error)) throw error;
      // Only reproducible board caches may be evicted, never personal data.
      for (const cached of snapshots(storage)) {
        storage.removeItem(cached.key);
        try { storage.setItem(name, encoded); return true; }
        catch (retryError) { if (!quotaExceeded(retryError)) throw retryError; }
      }
      throw error;
    }
    return true;
  }
  function cacheSnapshot(storage, sid, value) {
    try {
      const name = snapshotPrefix + sid;
      const encoded = JSON.stringify({...value, _cachedAt:Date.now()});
      const size = name.length + encoded.length;
      // A large board must not consume the space reserved for follows/notes.
      if (size > snapshotLimit) return false;
      const cached = snapshots(storage);
      let total = size + cached.filter(item => item.key !== name).reduce((sum,item) => sum + item.size, 0);
      for (const item of cached) {
        if (total <= snapshotLimit) break;
        if (item.key === name) continue;
        storage.removeItem(item.key); total -= item.size;
      }
      try { storage.setItem(name, encoded); }
      catch (error) {
        if (!quotaExceeded(error)) throw error;
        // Existing preferences can leave less space than the cache budget.
        for (const item of snapshots(storage)) storage.removeItem(item.key);
        storage.setItem(name, encoded);
      }
      return true;
    } catch { return false; } // Offline caching is optional; live loading still succeeded.
  }
  function normalize(value) {
    const data = object(value) ? value : {};
    return {...data,
      stars: Array.isArray(data.stars) ? data.stars.filter(t => typeof t === 'string') : [],
      groups: Array.isArray(data.groups) ? data.groups.filter(g => object(g) && typeof g.id === 'string' && typeof g.name === 'string' && Array.isArray(g.teams)).map(g => ({...g, teams:g.teams.filter(t => typeof t === 'string')})) : [],
      notes: object(data.notes) ? {...data.notes} : {},
      inherited_sources: Array.isArray(data.inherited_sources) ? [...data.inherited_sources] : []};
  }
  function load(storage, station) {
    if (station.preference_preview?.source) {
      // Edit the visible roster without writing its IDs to the formal key.
      return {...normalize(read(storage, key(station.preference_preview.source))), preview:true,
        previewSource:station.preference_preview.source};
    }
    const target = normalize(read(storage, key(station.source)));
    let changed = false;
    for (const link of station.preference_sources || []) {
      if (target.inherited_sources.includes(link.source)) continue;
      const saved = read(storage, key(link.source));
      if (!object(saved)) continue;
      const previous = normalize(saved), map = link.team_map || {};
      const mapped = teams => teams.filter(t => Object.hasOwn(map, t)).map(t => map[t]);
      target.stars = [...new Set([...target.stars, ...mapped(previous.stars)])];
      for (const [tid, note] of Object.entries(previous.notes)) {
        if (Object.hasOwn(map, tid) && !Object.hasOwn(target.notes, map[tid])) target.notes[map[tid]] = note;
      }
      const groupMap = {};
      for (const old of previous.groups) {
        const members = mapped(old.teams);
        if (old.teams.length && !members.length) continue;
        const names = target.groups.filter(g => g.name === old.name);
        let group = target.groups.find(g => g.id === old.id) || (names.length === 1 ? names[0] : null);
        if (!group) { group = {id:old.id, name:old.name, teams:[]}; target.groups.push(group); }
        group.teams = [...new Set([...group.teams, ...members])];
        groupMap[old.id] = group.id;
      }
      if (!target.view && previous.view) {
        if (['all','stars'].includes(previous.view)) target.view = previous.view;
        else if (previous.view.startsWith('local:') && groupMap[previous.view.slice(6)]) target.view = 'local:' + groupMap[previous.view.slice(6)];
        else if (previous.view.startsWith('pub:') && link.public_group_map?.[previous.view.slice(4)]) target.view = 'pub:' + link.public_group_map[previous.view.slice(4)];
      }
      for (const setting of ['rankGroup','queueOnly']) {
        if (!Object.hasOwn(target, setting) && Object.hasOwn(previous, setting)) target[setting] = previous[setting];
      }
      target.inherited_sources.push(link.source);
      changed = true;
    }
    // Keep the warmup key intact, and import once so later unfollows stay removed.
    if (changed) { try { write(storage, key(station.source), target); } catch {} }
    return target;
  }
  function save(storage, station, value) {
    const data = {...value};
    const source = value.previewSource || station.preference_preview?.source || station.source;
    delete data.preview;
    delete data.previewSource;
    // Changes made before formal data arrives stay with the visible roster.
    write(storage, key(source), data);
  }
  function matchStars(starred, sourceTeams, targetTeams, followed=[]) {
    const sourceById = new Map(sourceTeams.map(team => [team.id, team]));
    const byName = teams => {
      const result = new Map();
      for (const team of teams) {
        const name = String(team.name || '').trim();
        if (name) result.set(name, [...(result.get(name) || []), team]);
      }
      return result;
    };
    const sourceNames = byName(sourceTeams), targetNames = byName(targetTeams);
    const roster = team => [...new Set((team?.members || []).map(name => String(name).normalize('NFKC').replace(/\s/g, '').toLowerCase()).filter(Boolean))].sort();
    const rosterKey = team => { const people = roster(team); return people.length >= 2 ? JSON.stringify(people) : ''; };
    const byRoster = teams => {
      const result = new Map();
      for (const team of teams) {
        const people = rosterKey(team);
        if (people) result.set(people, [...(result.get(people) || []), team]);
      }
      return result;
    };
    const sourceRosters = byRoster(sourceTeams), targetRosters = byRoster(targetTeams);
    const existing = new Set(followed), matches = [];
    let unmatched = 0, ambiguous = 0, alreadyFollowed = 0;
    for (const id of new Set(starred)) {
      const source = sourceById.get(id);
      const name = String(source?.name || '').trim();
      const named = targetNames.get(name) || [], people = rosterKey(source);
      let target = name && sourceNames.get(name)?.length === 1 && named.length === 1 ? named[0] : null;
      if (target && people && rosterKey(target) && people !== rosterKey(target)) target = null;
      const rosterMatches = people && sourceRosters.get(people)?.length === 1 ? targetRosters.get(people) || [] : [];
      if (!target && rosterMatches.length === 1) target = rosterMatches[0];
      if (!target) {
        if (named.length > 1 || (named.length && sourceNames.get(name)?.length > 1) || rosterMatches.length > 1) ambiguous++;
        else unmatched++;
        continue;
      }
      if (existing.has(target.id)) { alreadyFollowed++; continue; }
      matches.push({source, target});
    }
    return {matches, unmatched, ambiguous, alreadyFollowed};
  }
  function importFollows(target, previous, matches) {
    const next = normalize(target), saved = normalize(previous);
    const map = new Map(matches.map(({source,target}) => [source.id,target.id]));
    next.stars = [...new Set([...next.stars, ...map.values()])];
    for (const [tid,note] of Object.entries(saved.notes)) {
      if (map.has(tid) && !Object.hasOwn(next.notes,map.get(tid))) next.notes[map.get(tid)] = note;
    }
    for (const old of saved.groups) {
      const members = [...new Set(old.teams.filter(t => map.has(t)).map(t => map.get(t)))];
      if (!members.length) continue;
      const same = next.groups.filter(g => g.name === old.name);
      let group = same.length === 1 ? same[0] : next.groups.find(g => g.id === old.id && g.name === old.name);
      if (!group) {
        let id = old.id;
        while (next.groups.some(g => g.id === id)) id = 'import-' + id;
        group = {id, name:old.name, teams:[]}; next.groups.push(group);
      }
      group.teams = [...new Set([...group.teams,...members])];
    }
    return next;
  }
  function cfLevel(rating) {
    if (!Number.isFinite(rating)) return 'unrated';
    if (rating < 1200) return 'newbie';
    if (rating < 1400) return 'pupil';
    if (rating < 1600) return 'specialist';
    if (rating < 1900) return 'expert';
    if (rating < 2100) return 'candidate-master';
    if (rating < 2400) return 'master';
    if (rating < 3000) return 'grandmaster';
    return 'legendary';
  }
  function displayNote(note, members, showNames=false) {
    if (showNames) return note;
    const names = [...new Set(members.filter(name => typeof name === 'string' && name.trim()).map(name => name.trim()))].sort((a,b)=>b.length-a.length);
    let visible = note;
    for (const name of names) visible = visible.split(name).join('');
    if (visible === note) return note;
    return visible.replace(/^[\s/、,，+＋·|]+|[\s/、,，+＋·|]+$/g,'').replace(/([/、,，+＋·|])(?:\s*[/、,，+＋·|])+/g,'$1').trim();
  }
  const api = {load, save, write, cacheSnapshot, matchStars, importFollows, cfLevel, displayNote};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.XCPCPreferences = api;
})(globalThis);
