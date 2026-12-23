"use strict";
{
const $ = id => document.getElementById(id), calm = matchMedia("(prefers-reduced-motion: reduce)").matches, src = self.MEDIA_URL || (p => p);
const fmt = n => n.toLocaleString("en-US"), esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const E = EPISODE, T = E.turns, HZ = 20, LAST = E.frames - 1, at = f => (Math.min(f, LAST) + .5) / HZ, cap = s => s[0].toUpperCase() + s.slice(1);
const badTurns = new Set(E.mistakes.map(m => m.turn)), mist = i => E.mistakes.find(m => m.turn === i);
const EV = { grasp: o => `The ${o} is in the hand`, release: o => `The ${o} is released`, goal_met: o => `Goal met: ${o}`, goal_lost: o => `Goal lost: ${o}`, pushed: o => `The ${o} is pushed`, toppled: o => `The ${o} tips over`, settled: o => `The ${o} comes to rest`, carried: o => `The ${o} moves with the hand` };
const evs = t => t.events.map(([k, o]) => EV[k](o));

$("links").innerHTML = RELEASE.filter(r => r.top).map((r, i) => r.url ? `<a class="btn${i ? "" : " go"}" href="${r.url}">${r.name}</a>` : `<span class="btn">${r.name}, coming soon</span>`).join("");
$("res").innerHTML = RELEASE.map(r => `<li><b>${r.name}</b><span class="what">${r.what}</span>${r.url ? `<a href="${r.url}">Open</a>` : "<span>Coming soon</span>"}</li>`).join("");
$("n-target").textContent = fmt(TARGET); $("n-bench").textContent = `${TARGET_BENCHMARKS} of ${ALL_BENCHMARKS}`; $("n-rec").textContent = fmt(RECORDED.n);

/* ---------- what each decision said and did, in one line ---------- */
const said = t => t.tool === "robot" ? t.note.why : t.reason;
function did(t){
  if (t.tool !== "robot") return ["The robot does not move. The simulation stands still.", ""];
  const m = mist(t.i), e = evs(t);
  if (t.i === 26) return ["The can is hit and tips over by 43°.", "bad"];
  if (m && m.kinds.includes("empty_grasp")) return ["The hand closed on nothing.", "bad"];
  if (m && m.kinds.includes("off_target")) return [`The hand stopped ${t.miss} cm from its target.`, "bad"];
  if (m) return [e.slice(0, 2).join(". ") + ".", "bad"];
  if (e.length) return [e.slice(0, 2).join(". ") + ".", t.events.some(x => x[0] === "grasp" || x[0] === "goal_met") ? "good" : ""];
  return [t.miss == null ? "The gripper moved. Nothing else changed." : `The hand arrived, ${t.miss} cm off.` + (t.holding.length ? ` Still holding the ${t.holding[0]}.` : ""), ""];
}
const aim = (t, el) => { const a = AIMS[t.i]; el.hidden = !a; if (a){ el.style.left = a[0] + "%"; el.style.top = a[1] + "%"; } };

/* The film is stepped frame by frame, so it is loaded whole first: seeking a half-loaded file over the network stutters. */
(self.MEDIA_URL ? Promise.resolve(MEDIA_URL("episode/film.mp4")) : fetch("episode/film.mp4").then(r => r.ok ? r.blob() : Promise.reject()).then(b => URL.createObjectURL(b)).catch(() => "episode/film.mp4")).then(u => { $("h0").src = u; $("e0").src = u; });

/* ---------- first screen: plays the second half of the episode, slowly where something happens ---------- */
const BEATS = new Set([9, 24, 26, 28, 31, 37]), CH = [[9, "Picks up the cheese"], [24, "Closes on nothing"], [26, "Knocks the can over"], [28, "Changes its plan"], [31, "Grips it sideways"], [37, "Both in the basket"]];
$("chapters").innerHTML = CH.map(([i, w]) => `<li><button type="button" data-c="${i}"><img src="${src(`episode/k${i}.jpg`)}" alt="">${w}</button></li>`).join("");
{
  const v = $("h0"); let i = calm ? 26 : 23, f = T[i].f[calm ? 1 : 0], hold = 0, seen = true, last = 0, shown = "";
  const text = () => { const t = T[i], done = f >= t.f[1], k = i + "|" + done; if (k === shown) return; shown = k; const [d, c] = did(t);
    const on = CH.findLast(c => c[0] <= i) || CH[0]; document.querySelectorAll("#chapters button").forEach(b => b.setAttribute("aria-pressed", +b.dataset.c === on[0]));
    $("p-said").textContent = `“${said(t)}”`; $("p-sim").textContent = done ? d : ""; $("live").className = "live " + (done ? c : ""); aim(t, $("h-aim")); };
  const seek = () => { const s = at(f); if (Math.abs(v.currentTime - s) > .02 && !v.seeking) v.currentTime = s; };
  const step = now => { const dt = Math.min(.1, (now - last) / 1000); last = now;
    if (seen && v.readyState > 1){ const t = T[i], beat = BEATS.has(i); if (f < t.f[1]) f = Math.min(t.f[1], f + dt * HZ * (beat ? .8 : 1.7)); else if (hold < (beat ? 2.4 : .5)) hold += dt; else { hold = 0; i = i + 1 < T.length ? i + 1 : 8; f = T[i].f[0]; } seek(); text(); }
    requestAnimationFrame(step); };
  $("chapters").onclick = e => { const b = e.target.closest("button"); if (!b) return; i = +b.dataset.c; f = T[i].f[calm ? 1 : 0]; hold = 0; shown = ""; seek(); text(); };
  const io = new IntersectionObserver(es => seen = es[0].isIntersecting); io.observe($("hero-film"));
  text(); v.addEventListener("loadeddata", seek, { once: true }); if (!calm) requestAnimationFrame(n => { last = n; step(n); });
}

/* ---------- example ---------- */
const v = $("e0"), P = f => f / LAST * 100, box = (a, b, c, t = "", x = "") => `<span class="${c}${t ? "" : " short"}" ${x} style="left:${P(a)}%;width:${P(b) - P(a)}%">${P(b) - P(a) > 11 ? esc(t) : ""}</span>`, row = (n, h) => `<div class="tr">${n}<i>${h}</i></div>`;
$("tracks").innerHTML = row("Decisions", T.filter(t => t.f[1] > t.f[0]).map(t => box(t.f[0], t.f[1], "t" + (badTurns.has(t.i) ? " bad" : ""), "", `data-t="${t.i}"`)).join(""))
  + row("Subtask", E.subtasks.map(([id, g, s]) => s.map(([a, b]) => box(a, b, "s1", /cheese/i.test(g) ? "Cream cheese" : "Alphabet soup")).join("")).join(""))
  + row("In hand", E.grasps.map(([o, a, b]) => box(a, b, "h1", o === "soup can" ? "Soup" : "Cheese")).join(""))
  + row("Goal met", E.goals.flatMap(([g, iv]) => iv.map(([a, b]) => [a, Math.min(b, LAST), /cheese/.test(g)])).map(([a, b, c]) => c ? box(a, b, "g1", "Cream cheese in the basket") : box(a, b, "h1")).join("")) + `<span class="now" id="now"></span>`;
$("tally").innerHTML = [[T.length, "decisions"], [Object.keys(AIMS).length, "aim points"], [E.counts.facts, "measured facts"], [E.counts.events, "events"], [E.counts.deviations, "mistakes"]].map(([n, w]) => `<li><b>${n}</b><span>${w}</span></li>`).join("");
const fit = () => document.querySelectorAll("#tracks .s1,#tracks .h1,#tracks .g1").forEach(x => { if (!x.textContent) return; x.classList.remove("short"); if (x.scrollWidth > x.clientWidth + 1) x.classList.add("short"); });
const LW = { first_move: "First move", as_expected: "As expected", partly: "Partly as expected", no_effect: "No effect", went_wrong: "Went wrong" }, ST = { todo: "To do", doing: "Doing", done: "Done", failed: "Failed" };
const WHYNOT = { "it stopped far from its target and gained nothing": "it stopped far from its target and gained nothing", "it went wrong itself: empty_grasp": "this step closed on nothing", "it went wrong itself: toppled": "this step knocked something over" };
const dl = rows => `<dl>${rows.filter(r => r[1] != null && r[1] !== "").map(([k, x]) => `<dt>${k}</dt><dd>${x}</dd>`).join("")}</dl>`, ok = b => b == null ? null : b ? `<span class="yes">Right</span>` : `<span class="no">Wrong</span>`;
let cur = -1, fr = 0, playing = false, raf = 0, l2 = 0;
function panel(t){
  const n = t.note || {}, p = n.predict, c = t.check || {}, [d, cls] = did(t), m = mist(t.i), met = `${t.goal.filter(Boolean).length} of ${t.goal.length}`;
  $("panel").innerHTML = `<h3>Decision ${t.i}</h3><q>“${esc(said(t))}”</q>` + (n.expect ? `<p>Expects: ${esc(n.expect)}</p>` : "") + (p ? `<p>${p.confidence}% sure</p>` : "") + `<p class="out ${cls}">${esc(d)}</p>`
    + (m ? `<p>${m.noticed != null ? `Noticed at decision ${m.noticed}` : "Never mentioned"}${m.fixed != null ? `, put right at ${m.fixed}` : ""}</p>` : "");
  const a = t.tool === "robot" ? dl([["Command", `<code>${esc(t.cmd)}</code>`], ["Sees", esc(n.seen)], ["Last move", (LW[n.last_result] || esc(n.last_result)) + (n.difference && n.difference !== "none" ? `. ${esc(n.difference)}` : "")], ["Aims at", n.aim && `${esc(cap(n.aim.what))}, ${n.aim.camera === "wrist" ? "wrist" : "front"} image (${n.aim.pixel.join(", ")})`], ["Reason", esc(n.why)], ["Expects", esc(n.expect)], ["Predicts", p && `${p.arrives == null ? "No target to reach" : p.arrives ? "Arrives" : "Does not arrive"}, ${p.holding === "nothing" ? "nothing" : esc(p.holding)} in hand, ${p.confidence}% sure`], ["Own progress", t.progress == null ? null : t.progress + "%"]])
    : dl([[t.tool === "plan" ? "Reason" : t.tool === "look" ? "Looks for" : "Evidence", esc(t.reason)], ...(t.plan || []).map(([s, g]) => [ST[s] || esc(s), esc(g)])]);
  const b = t.tool === "robot" ? dl([["What changed", evs(t).map(esc).join("<br>") || "Only the arm moved"], ["Off target by", t.miss == null ? null : `${t.miss} cm, ${t.deg}°`], ["In hand", t.holding.length ? esc(cap(t.holding.join(", "))) : "Nothing"], ["Aim landed on", n.aim ? esc(t.aim_on ? cap(t.aim_on) : "No object") : null], ["Arrival guess", ok(c.arrives_ok)], ["Grip guess", ok(c.holding_ok)], ["Goals met", met], ["In training", t.loss ? "Imitate this step" : `Not imitated: ${esc(WHYNOT[t.why_not] || String(t.why_not).replace(/_/g, " "))}`]])
    : dl([["Motion", "None. The simulation stands still."], ["Goals met", met]]);
  $("detail").innerHTML = `<div><h4>The agent wrote${t.tool === "robot" ? ", before moving" : ""}</h4>${a}</div><div><h4>The simulator measured</h4>${b}</div>`;
}
const turnAt = f => (T.find(t => t.f[1] > t.f[0] && f >= t.f[0] && f < t.f[1]) || T[T.length - 1]).i;
function place(){ const s = at(fr); if (Math.abs(v.currentTime - s) > .02 && !v.seeking) v.currentTime = s; const L = $("tracks").querySelector("i"); $("now").style.left = L.offsetLeft + fr / LAST * L.clientWidth + "px"; }
function pick(i){ if (i === cur) return; cur = i; panel(T[i]); aim(T[i], $("e-aim")); document.querySelectorAll("#tracks .t").forEach(x => x.classList.toggle("on", +x.dataset.t === i)); $("e-prev").disabled = i === 0; $("e-next").disabled = i === T.length - 1; }
const stop = () => { playing = false; cancelAnimationFrame(raf); $("e-play").textContent = "Play"; };
/* a decision opens on its last frame, where its result is visible */
const go = i => { stop(); i = Math.max(0, Math.min(T.length - 1, i)); fr = Math.max(T[i].f[0], T[i].f[1] - 1); pick(i); place(); };
$("e-prev").onclick = () => go(cur - 1); $("e-next").onclick = () => go(cur + 1); $("e-bad").onclick = () => go((E.mistakes.find(m => m.turn > cur) || E.mistakes[0]).turn);
$("e-play").onclick = () => { if (playing) return stop(); playing = true; $("e-play").textContent = "Pause"; if (fr >= LAST) fr = 0; l2 = performance.now(); const s = now => { fr = Math.min(LAST, fr + (now - l2) / 1000 * HZ); l2 = now; pick(turnAt(fr)); place(); if (fr >= LAST) return stop(); raf = requestAnimationFrame(s); }; raf = requestAnimationFrame(s); };
const drag = e => { const b = $("tracks").querySelector("i").getBoundingClientRect(); stop(); fr = Math.max(0, Math.min(LAST, (e.clientX - b.left) / b.width * LAST)); pick(turnAt(fr)); place(); };
$("tracks").onpointerdown = e => { drag(e); $("tracks").setPointerCapture(e.pointerId); }; $("tracks").onpointermove = e => e.buttons && drag(e);
v.addEventListener("loadeddata", place); const roEx = new ResizeObserver(() => { place(); fit(); }); document.fonts?.ready.then(fit); go(26); roEx.observe($("tracks"));

/* ---------- two timelines ---------- */
function zoom(W){
  const A = 490, B = 575, ids = [26, 27, 28, 29, 30, 31], big = W > 560, fs = 16, R = Math.max(15, Math.min(22, W / 30)), x = f => (f - A) / (B - A) * W, cx = k => (k + .5) / 6 * W, y0 = big ? fs * 3 : 0, y1 = y0 + R + 4, y2 = y1 + R + (big ? 70 : 56), h = 26;
  const lab = { 26: ["Knocks the", "can over"], 27: ["Lifts", "clear"], 28: ["Changes", "its plan"], 29: ["Lines up", "sideways"], 30: ["Stops", "short"], 31: ["Grips", "the can"] }, st = `font-family="Archivo,Arial,sans-serif" font-size="${fs}" font-weight="500"`; let s = "";
  ids.forEach((i, k) => { const t = T[i], c = badTurns.has(i) ? "#D22F17" : "#7E93E6", still = t.f[0] === t.f[1], X = cx(k);
    s += still ? `<path d="M${X} ${y1}L${x(t.f[0])} ${y2 + h}" stroke="var(--yel)" stroke-width="3" stroke-dasharray="5 5"/>` : `<path d="M${X - R * .6} ${y1}L${x(t.f[0]) + 2} ${y2}H${x(t.f[1]) - 2}L${X + R * .6} ${y1}z" fill="${c}" opacity=".25"/><rect x="${x(t.f[0]) + 2}" y="${y2}" width="${x(t.f[1]) - x(t.f[0]) - 4}" height="${h}" fill="${c}"/>`;
    s += `<circle cx="${X}" cy="${y1}" r="${R}" fill="${still ? "var(--yel)" : c}"/><text x="${X}" y="${y1 + 5.5}" text-anchor="middle" fill="${still || !badTurns.has(i) ? "#15110F" : "#fff"}" ${st.replace('"500"', '"700"')}>${i}</text>`;
    if (big) s += `<text text-anchor="middle" fill="var(--ink)" ${st}><tspan x="${X}" y="${fs}">${lab[i][0]}</tspan><tspan x="${X}" y="${fs * 2.25}">${lab[i][1]}</tspan></text>`; });
  return `<svg viewBox="0 0 ${W} ${y2 + h + fs * 2.2}" role="img" aria-label="Decisions 26 to 31, each joined to the robot motion it caused. Decision 28 changes the plan and causes no motion.">${s}<text x="0" y="${y2 + h + fs * 1.8}" fill="var(--sub)" ${st}>${big ? "Robot motion, frames 490 to 575. Decision 28 uses none of it." : "Decision 28 moves nothing."}</text></svg>`;
}
let zw = 0; const drawZoom = () => { const w = Math.round($("zoom").clientWidth); if (w && w !== zw){ zw = w; $("zoom").innerHTML = zoom(w); } }; const roZoom = new ResizeObserver(drawZoom); drawZoom(); roZoom.observe($("zoom"));

$("trace").innerHTML = [["Aim", "“Soup can shoulders”, front image (87, 177). The point does land on the can."], ["Reason", `“${esc(T[26].note.why)}”`], ["Prediction", "Arrives, nothing in the hand, 83% sure."], ["Contact", "Robot and can touch from frame 496 to 511, 21 N at first contact."], ["Object", `<span class="no">The can moves 3.5 cm and tips by 43°.</span>`], ["Hand", "Stops 0.5 cm and 0.3° from the commanded pose."], ["Noticed", `Next decision: “${esc(mist(26).said)}”`], ["Put right", "Decision 37, when the can reaches the basket."]].map(([k, x]) => `<li><b>${k}</b><span>${x}</span></li>`).join("");

/* ---------- eight kinds of samples ---------- */
const kmax = Math.max(...SAMPLES.kinds.map(k => k[1]));
$("k-note").textContent = `The first ${SAMPLES.episodes} labelled RoboCasa365 trajectories give ${fmt(SAMPLES.kinds.reduce((s, k) => s + k[1], 0))} training samples of eight kinds. Corrections are still rare, so harder tasks come next.`;
$("kinds").innerHTML = SAMPLES.kinds.map(([n, c, few]) => `<li class="${few ? "few" : ""}"><span>${n}</span><span><i style="width:${Math.max(.5, c / kmax * 100)}%"></i></span><span>${fmt(c)}</span></li>`).join("");

/* ---------- benchmarks ---------- */
$("benches").innerHTML = BENCHMARKS.map(b => `<li>${b.clip ? `<video src="${src(b.clip + ".mp4")}" poster="${src(b.clip + ".jpg")}" muted loop playsinline preload="none" aria-hidden="true"></video>` : `<div class="blank"></div>`}<p><b>${b.name}</b><span>${b.note}</span></p></li>`).join("");
const clips = new IntersectionObserver(es => es.forEach(e => e.isIntersecting && !calm ? e.target.play().catch(() => {}) : e.target.pause()), { threshold: .2 });
document.querySelectorAll("#benches video").forEach(x => clips.observe(x));

/* ---------- two views: the project page and "Join us" ---------- */
const route = () => {
  const el = $(location.hash.slice(1)) || $("top"), join = $("join-view").contains(el), was = !$("join-view").hidden;
  $("join-view").hidden = !join; $("home").hidden = join; if (join) stop();
  if (el.id === "top" || el.id === "join-us") scrollTo({ top: 0, behavior: "instant" }); else el.scrollIntoView({ behavior: join !== was ? "instant" : "auto" });
};
addEventListener("hashchange", route); if (location.hash) route();
}
