"use strict";
{
  const $ = (id) => document.getElementById(id),
    esc = (s) =>
      String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const KIND = { "Claude Code": ["claude", "claude-opus-5-6"], Codex: ["codex", "gpt-6.3-astra"] };
  let lanes = [
    ["Claude Code", 6],
    ["Codex", 6],
  ].map(([kind, reset]) => ({ kind, reset }));
  $("wk").innerHTML = DAYS.map((d) => `<span>${d}</span>`).join("");
  function draw() {
    const lead = +$("lead").value,
      seen = {},
      named = lanes.map((l) => ({ ...l, no: (seen[l.kind] = (seen[l.kind] || 0) + 1) }));
    $("lanes").innerHTML = named
      .map((l, i) => {
        const runs = (d) => ((l.reset - d + 7) % 7 || 7) <= lead,
          who = `${l.kind} ${l.no}`;
        return `<div class="lane"><div class="who"><b>${who}</b><label>Resets <select data-i="${i}" aria-label="${who} resets on">${DAYS.map((d, k) => `<option value="${k}" ${k === l.reset ? "selected" : ""}>${d}</option>`).join("")}</select></label></div>
      <div class="wk" role="img" aria-label="${who} runs ${FULL.filter((_, d) => runs(d)).join(", ")} and resets on ${FULL[l.reset]}">${DAYS.map((d, k) => `<span class="cell ${runs(k) ? "run" : ""} ${k === l.reset ? "reset" : ""}" data-d="${d[0]}">${runs(k) ? "<span>Run</span>" : ""}</span>`).join("")}</div>
      <button class="rmv" type="button" data-rm="${i}" aria-label="Remove ${who}" ${lanes.length === 1 ? "hidden" : ""}>×</button></div>`;
      })
      .join("");
    document.querySelectorAll("[data-add]").forEach((b) => (b.disabled = lanes.length >= 6));
    $("try").textContent =
      named.map((l) => "etb login " + KIND[l.kind][0] + "-" + l.no).join("\n") +
      "\netb run --now --episodes 1\netb check\netb status";
    $("conf").textContent = named
      .map((l) => {
        const [k, m] = KIND[l.kind];
        return `[[account]]\nname = "${k}-${l.no}"\nkind = "${k}"\nmodel = "${m}"\nreset = "${DAYS[l.reset].toLowerCase()} 00:00"\nstart_before = "${lead}d"\nkeep = ${$("keep").value}`;
      })
      .join("\n\n");
  }
  $("keep").onchange = draw;
  $("lead").onchange = draw;
  $("lanes").addEventListener("change", (e) => {
    const i = e.target.dataset.i;
    lanes[i].reset = +e.target.value;
    draw();
    $("lanes").querySelector(`[data-i="${i}"]`).focus();
  });
  $("lanes").addEventListener("click", (e) => {
    const i = e.target.dataset.rm;
    if (i !== undefined) {
      lanes.splice(+i, 1);
      draw();
      $("lanes").querySelector("select").focus();
    }
  });
  document.querySelectorAll("[data-add]").forEach(
    (b) =>
      (b.onclick = () => {
        if (lanes.length < 6) lanes.push({ kind: b.dataset.add, reset: 6 });
        draw();
      }),
  );
  draw();
  document.querySelectorAll(".codebox").forEach((b) => {
    const c = document.createElement("button");
    c.type = "button";
    c.className = "ctl copy";
    c.textContent = "Copy";
    b.prepend(c);
    c.onclick = async () => {
      const text = b.querySelector("pre").textContent;
      try {
        await navigator.clipboard.writeText(text);
      } catch {
        const r = document.createRange();
        r.selectNodeContents(b.querySelector("pre"));
        const s = getSelection();
        s.removeAllRanges();
        s.addRange(r);
        document.execCommand("copy");
      }
      c.textContent = "Copied";
      setTimeout(() => (c.textContent = "Copy"), 1600);
    };
  });
  function openGuide(show) {
    $("guide").hidden = !show;
    $("setup").setAttribute("aria-expanded", show);
  }
  $("setup").onclick = () => openGuide($("guide").hidden);
  function legacyAnchor() {
    if (["#start", "#planner", "#credit"].includes(location.hash)) {
      openGuide(true);
      $(location.hash.slice(1)).scrollIntoView();
    }
  }
  legacyAnchor();
  addEventListener("hashchange", legacyAnchor);
}
