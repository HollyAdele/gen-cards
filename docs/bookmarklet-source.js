(async () => {
  const PAGE = "__GEN_CARDS_URL__";
  const PID = "gencards-panel";
  const old = document.getElementById(PID);
  if (old) { old.remove(); return; }
  if (!/(^|\.)familysearch\.org$/.test(location.hostname)) {
    alert("Gen Cards: open familysearch.org and sign in first, then click the bookmark again.");
    return;
  }

  /* ---------- tiny DOM helper (no innerHTML: safe with strict pages) ---------- */
  const el = (tag, css, text) => {
    const e = document.createElement(tag);
    if (css) e.style.cssText = css;
    if (text != null) e.textContent = text;
    return e;
  };
  const panel = el("div", "position:fixed;z-index:2147483647;top:16px;right:16px;width:340px;max-height:90vh;overflow:auto;background:#fff;color:#1d1d1d;font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;border-radius:14px;box-shadow:0 12px 40px rgba(0,0,0,.35);padding:18px 18px 14px");
  panel.id = PID;
  const close = el("button", "position:absolute;top:8px;right:10px;border:0;background:none;font-size:22px;cursor:pointer;color:#666", "×");
  close.onclick = () => panel.remove();
  panel.append(close, el("div", "font-weight:700;font-size:19px;margin-bottom:2px", "Gen Cards"),
    el("div", "color:#555;font-size:13px;margin-bottom:12px", "Make ancestor cards from your tree"));
  const label = t => el("div", "font-size:13px;font-weight:600;margin:10px 0 4px", t);
  const fieldCss = "width:100%;box-sizing:border-box;border:1px solid #bbb;border-radius:8px;padding:8px;font:15px system-ui,sans-serif";
  const ids = el("textarea", fieldCss + ";height:92px;resize:vertical");
  ids.placeholder = "One or more IDs, e.g.\nKWC3-7CM KWC3-7C9";
  const me = el("input", fieldCss);
  me.placeholder = "Your ID (finds the right child)";
  const go = el("button", "margin-top:14px;width:100%;padding:11px;border:0;border-radius:9px;background:#0d6e6e;color:#fff;font:600 16px system-ui,sans-serif;cursor:pointer", "Make cards");
  const log = el("div", "margin-top:12px;font-size:13px;color:#333;white-space:pre-wrap");
  panel.append(label("Ancestors' FamilySearch IDs"), ids,
    el("div", "font-size:12px;color:#666;margin-top:3px", "9 per printed page. Add ID:CHILD-ID to choose the child shown on the back."),
    label("Your own ID"), me, go, log);
  document.body.append(panel);
  const say = t => { log.textContent += t + "\n"; panel.scrollTop = panel.scrollHeight; };

  /* ---------- FamilySearch API, using your current sign-in ---------- */
  const tokM = document.cookie.match(/(?:^|;\s*)fssessionid=([^;]+)/);
  const H = { Accept: "application/x-fs-v1+json" };
  if (tokM) H.Authorization = "Bearer " + decodeURIComponent(tokM[1]);
  const bases = [location.origin, "https://api.familysearch.org"];
  const limit = () => (window.AbortSignal && AbortSignal.timeout) ? AbortSignal.timeout(30000) : undefined;
  let base = null, sawAuth = false;
  async function get(path) {
    for (const b of base ? [base] : bases) {
      try {
        const r = await fetch(b + path, { headers: H, credentials: b === location.origin ? "include" : "omit", signal: limit() });
        if (r.status === 401 || r.status === 403) { sawAuth = true; continue; }
        if (r.status === 204 || r.status === 404) { base = b; return null; }
        if (!r.ok) continue;
        const t = await r.text();
        const j = t ? JSON.parse(t) : null;
        base = b;
        return j;
      } catch (e) { /* try the next address */ }
    }
    throw new Error(sawAuth ? "FamilySearch says you're not signed in. Sign in, reload the page, and try again."
      : "FamilySearch didn't answer (" + path + ").");
  }

  // pre-fill: the person on this page, and you
  const here = location.pathname.match(/\b([A-Z0-9]{4}-[A-Z0-9]{3,4})\b/);
  if (here) ids.value = here[1];
  get("/platform/tree/current-person").then(j => {
    const p = j && j.persons && j.persons[0];
    if (p && !me.value) me.value = p.id;
  }).catch(() => {});

  const pidOf = r => {
    if (!r) return null;
    if (r.resourceId) return r.resourceId;
    const m = (r.resource || "").match(/persons\/([A-Z0-9]{4}-[A-Z0-9]{3,4})/);
    return m ? m[1] : null;
  };
  const byId = j => Object.fromEntries(((j && j.persons) || []).map(p => [p.id, p]));
  const parties = r => [pidOf(r.parent1 || r.father), pidOf(r.parent2 || r.mother), pidOf(r.child)];
  function nameParts(p) {
    let full = (p.display && p.display.name) || "", given = "", surname = "";
    const names = (p.names || []).slice().sort((a, b) => (b.preferred ? 1 : 0) - (a.preferred ? 1 : 0));
    outer: for (const n of names) for (const f of n.nameForms || []) {
      for (const pt of f.parts || []) {
        if (/Given$/.test(pt.type)) given = pt.value || "";
        else if (/Surname$/.test(pt.type)) surname = pt.value || "";
      }
      if (!full) full = f.fullText || "";
      if (given || surname) break outer;
    }
    if (!(given || surname) && full) { const w = full.split(" "); surname = w.pop(); given = w.join(" "); }
    return { pid: p.id, name: (full || given + " " + surname).trim(), given: given.trim(), surname: surname.trim() };
  }
  const genderOf = p => {
    const g = ((p.display && p.display.gender) || (p.gender && p.gender.type) || "").toLowerCase();
    return /female$/.test(g) ? "female" : /male$/.test(g) ? "male" : "unknown";
  };
  const slimFact = f => ({
    type: (f.type || "").split("/").pop(),
    date: f.date && f.date.original || null,
    formal: f.date && f.date.formal || null,
    place: f.place && (f.place.original || (f.place.normalized && f.place.normalized[0] && f.place.normalized[0].value)) || null,
    value: f.value || null,
  });

  async function photo(pid) {
    for (const b of bases) {
      try {
        const r = await fetch(b + "/platform/tree/persons/" + pid + "/portrait",
          { headers: { Authorization: H.Authorization || "", Accept: "image/*" }, credentials: b === location.origin ? "include" : "omit", signal: limit() });
        if (r.status === 204 || r.status === 404) return null;
        if (!r.ok || !/^image/.test(r.headers.get("content-type") || "")) continue;
        const url = URL.createObjectURL(await r.blob());
        const img = new Image();
        await new Promise((ok, bad) => { img.onload = ok; img.onerror = bad; img.src = url; });
        const k = Math.min(1, 1000 / Math.max(img.naturalWidth, img.naturalHeight));
        const c = document.createElement("canvas");
        c.width = Math.round(img.naturalWidth * k); c.height = Math.round(img.naturalHeight * k);
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        URL.revokeObjectURL(url);
        return c.toDataURL("image/jpeg", 0.9);
      } catch (e) { /* next */ }
    }
    return null;
  }

  async function card(pid, hint) {
    const j = await get("/platform/tree/persons/" + pid);
    const p = j && j.persons && j.persons[0];
    if (!p) { say("  ! couldn't find " + pid); return null; }
    const id = p.id, c = nameParts(p);
    c.gender = genderOf(p);
    c.display = p.display || {};
    c.facts = (p.facts || []).map(slimFact);
    c.father = c.mother = null; c.spouses = []; c.children = []; c.other_parent_of = {};
    const pj = await get("/platform/tree/persons/" + id + "/parents");
    if (pj) {
      const ps = byId(pj);
      let par = [];
      for (const r of pj.childAndParentsRelationships || []) { const [a, b, ch] = parties(r); if (ch === id) { par = [a, b].filter(Boolean); break; } }
      if (!par.length) par = Object.keys(ps).filter(k => k !== id);
      for (const k of par) {
        if (!ps[k]) continue;
        const e = nameParts(ps[k]);
        if (genderOf(ps[k]) === "female" && !c.mother) c.mother = e;
        else if (!c.father) c.father = e; else if (!c.mother) c.mother = e;
      }
    }
    const sj = await get("/platform/tree/persons/" + id + "/spouses");
    if (sj) {
      const ps = byId(sj);
      for (const r of sj.relationships || []) {
        const a = pidOf(r.person1), b = pidOf(r.person2), o = a === id ? b : a;
        if (o && ps[o]) c.spouses.push(nameParts(ps[o]));
        for (const f of r.facts || []) c.facts.push(slimFact(f));
      }
    }
    const cj = await get("/platform/tree/persons/" + id + "/children");
    if (cj) {
      const ps = byId(cj), sp = c.spouses.map(s => s.pid);
      for (const r of cj.childAndParentsRelationships || []) {
        const [a, b, ch] = parties(r);
        if (ch && (a === id || b === id)) c.other_parent_of[ch] = a === id ? b : a;
      }
      for (const k in ps) {
        if (k === id || sp.includes(k)) continue;
        if (Object.keys(c.other_parent_of).length && !(k in c.other_parent_of)) continue;
        c.children.push(nameParts(ps[k]));
      }
    }
    c.photo_data = await photo(id);
    c.hint = hint || null;
    return c;
  }

  go.onclick = async () => {
    go.disabled = true; go.style.opacity = ".6"; log.textContent = "";
    try {
      const list = ids.value.toUpperCase().split(/[\s,;]+/).filter(Boolean);
      if (!list.length) throw new Error("Type at least one ID.");
      let line = {};
      const mine = me.value.trim().toUpperCase();
      if (mine) {
        say("Reading your family line...");
        try {
          const a = await get("/platform/tree/ancestry?person=" + mine + "&generations=8");
          const n2p = {};
          for (const p of (a && a.persons) || []) { const n = p.display && p.display.ascendancyNumber; if (/^\d+$/.test(n || "")) n2p[+n] = p.id; }
          for (const n in n2p) if (n >= 2 && n2p[Math.floor(n / 2)]) line[n2p[n]] = n2p[Math.floor(n / 2)];
        } catch (e) { say("  (couldn't read your line: " + e.message + ")"); }
      }
      const cards = [];
      for (const raw of list) {
        const [pid, hint] = raw.split(":");
        say("Reading " + pid + "...");
        try { const c = await card(pid, hint); if (c) { cards.push(c); say("  " + c.name + (c.photo_data ? "  (photo)" : "")); } }
        catch (e) { say("  ! " + e.message); if (/signed in/.test(e.message)) throw e; }
      }
      if (!cards.length) throw new Error("No cards made.");
      // which child + spouse go on each back
      const inBatch = Object.fromEntries(cards.map(c => [c.pid, c]));
      const kidOf = {};
      for (const c of cards) for (const p of [c.father, c.mother]) if (p && inBatch[p.pid]) kidOf[p.pid] = c;
      for (const c of cards) {
        const want = c.hint || line[c.pid];
        let ch = want && (c.children.find(k => k.pid === want) || (inBatch[want] && inBatch[want]));
        if (!ch && kidOf[c.pid]) ch = kidOf[c.pid];
        if (!ch && c.children.length === 1) ch = c.children[0];
        c.child = ch ? { pid: ch.pid, name: ch.name } : null;
        const other = ch && c.other_parent_of[ch.pid];
        const sp = c.spouses.find(s => s.pid === other) || c.spouses[0];
        c.spouse = sp ? { pid: sp.pid, name: sp.name } : null;
        delete c.hint;
      }
      const d = new Date(), z = n => String(n).padStart(2, "0");
      const stamp = d.getFullYear() + "-" + z(d.getMonth() + 1) + "-" + z(d.getDate()) + "_" + z(d.getHours()) + z(d.getMinutes()) + z(d.getSeconds());
      const names = cards.map(c => (c.given || c.name).split(" ")[0].toLowerCase().replace(/[^a-z0-9]+/g, "")).join("-").slice(0, 60);
      const file = stamp + "-" + names + "-gen-cards.json";
      const blob = new Blob([JSON.stringify({ genCards: 1, created: d.toString(), cards }, null, 1)], { type: "application/json" });
      const a = el("a"); a.href = URL.createObjectURL(blob); a.download = file;
      document.body.append(a); a.click(); a.remove();
      say("\nDone! Saved " + file + " to your Downloads.");
      const open = el("a", "display:block;margin-top:10px;padding:11px;border-radius:9px;background:#e9f3f2;color:#0d5a5a;font-weight:600;text-align:center;text-decoration:none", "Open the Gen Cards page →");
      open.href = PAGE; open.target = "_blank"; open.rel = "noopener";
      panel.append(open, el("div", "font-size:12px;color:#666;margin-top:6px", "Then drop the file onto that page."));
    } catch (e) { say("Stopped: " + e.message); }
    go.disabled = false; go.style.opacity = "1";
  };
})();
