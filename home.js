"use strict";
{
  const $ = (id) => document.getElementById(id);
  const icon = (name) => '<svg aria-hidden="true"><use href="icons.svg#' + name + '"/></svg>';
  const esc = (s) =>
    String(s ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;");
  document.querySelectorAll("[data-icon]").forEach((el) => (el.outerHTML = icon(el.dataset.icon)));
  function menu(open) {
    $("menu").setAttribute("aria-expanded", open);
    $("nav").classList.toggle("open", open);
    $("menu").innerHTML = icon(open ? "x" : "menu");
  }
  $("menu").onclick = () => menu(!$("nav").classList.contains("open"));
  document.addEventListener("click", (e) => {
    if (!e.target.closest("#menu") && $("nav").classList.contains("open")) menu(false);
  });

  const E = EPISODE,
    T = E.turns,
    last = E.frames - 1,
    hz = 20,
    film = $("film");
  const mistake = (i) => E.mistakes.find((m) => m.turn === i);
  const tools = { robot: "Move robot", look: "Observe", plan: "Update plan", finish: "Finish" };
  const effects = {
    free_motion: "Free motion",
    carrying: "Carrying",
    off_target: "Off target",
    progress: "Progress",
    released: "Released",
    setback: "Setback",
  };
  const names = {
    off_target: "Missed target",
    empty_grasp: "Empty grasp",
    toppled: "Object tipped over",
    goal_lost: "Goal lost",
  };
  const words = (s) =>
    String(s)
      .replaceAll("_", " ")
      .replace(/^./, (x) => x.toUpperCase());
  const state = (t) =>
    !t.loss ? "bad" : t.change === "advanced" ? "good" : t.tool === "robot" ? "action" : "neutral";
  const camera = (s) => (s === "wrist" ? "Wrist" : "External");
  const held = (s) => (s === "nothing" ? "empty gripper" : s);
  const effect = (t) => effects[t.effect] || "—";
  const mistakeName = (m) => m.kinds.map((k) => names[k] || words(k)).join(", ");
  const responseLink = (i, txt) =>
    '<button class="link" data-jump="' + i + '">' + esc(txt) + " " + icon("arrow-right") + "</button>";
  let index = -1,
    frame = 64,
    playing = false,
    tour = false,
    pauseUntil = 0,
    remaining = 0,
    beat = 0,
    rate = 1;
  const holdMs = 3400;
  const rows = T.map((t) => {
    const el = document.createElement("tr");
    const m = mistake(t.i);
    el.innerHTML =
      '<td><button data-jump="' +
      t.i +
      '" aria-label="Go to decision ' +
      t.i +
      '">' +
      t.i +
      "</button></td><td>" +
      tools[t.tool] +
      "</td><td>" +
      esc(t.note?.why || t.reason) +
      "</td><td><code>" +
      esc(t.cmd) +
      '</code></td><td><span class="dot ' +
      state(t) +
      '"></span>' +
      esc(effect(t)) +
      (m && !m.kinds.includes(t.effect) ? " · " + esc(mistakeName(m)) : "") +
      "</td>";
    el.onclick = (e) => {
      if (!e.target.closest("button") && !window.getSelection().toString())
        el.querySelector("button").click();
    };
    $("decisionRows").append(el);
    return el;
  });

  function annotation(t) {
    const n = t.note,
      l = t.raw.label,
      p = n?.predict,
      a = n?.aim,
      m = mistake(t.i);
    const check = (b) => (b == null ? "Not applicable" : b ? "✓ Correct" : "✕ Incorrect");
    const grade = (b) => (b == null ? "" : b ? "positive" : "negative");
    const field = (key, v, css = "") =>
      v == null ? "" : "<dt>" + esc(key) + '</dt><dd class="' + css + '">' + esc(v) + "</dd>";
    const group = (title, values, css = "") =>
      '<section class="' + css + '"><h4>' + esc(title) + "</h4><dl>" + values + "</dl></section>";
    const task =
      { no_change: "Unchanged", advanced: "Advanced", both: "Lost and regained", set_back: "Set back" }[
        t.change
      ] || words(t.change);
    let html = t.cmd ? '<code class="command">' + esc(t.cmd) + "</code>" : "";
    if (n) {
      html += group(
        "Before the action",
        field("Observation", n.seen) +
          field("Previous result", words(n.last_result)) +
          field("Difference", n.difference === "none" ? "None" : n.difference) +
          field("Subtask", words(n.subtask) + " · " + t.progress + "% estimated progress") +
          field("Rationale", n.why) +
          (a ? field("Aim", camera(a.camera) + " camera (" + a.pixel.join(", ") + ") · " + a.what) : "") +
          field("Expectation", n.expect) +
          (p
            ? field(
                "Prediction",
                (p.arrives ? "Reach target" : "Miss target") +
                  " · " +
                  held(p.holding) +
                  " · " +
                  p.confidence +
                  "% confidence",
              )
            : ""),
      );
      html += group(
        "Simulator checks",
        field("Actual effect", effect(t), "strong") +
          field("Events", t.events.map(([k, o]) => words(k) + " · " + o).join(" / ") || "None") +
          (t.i === 26 ? field("Contact", "21.48 N at frame 496 · 43° tilt at frame 497") : "") +
          field("Holding", t.holding.join(", ") || "Nothing") +
          (t.miss != null ? field("Target error", t.miss + " cm · " + t.deg + "°") : "") +
          (a ? field("Aim landed on", t.aim_on || "No object") : "") +
          (t.check
            ? field("Arrival prediction", check(t.check.arrives_ok), grade(t.check.arrives_ok)) +
              field("Grasp prediction", check(t.check.holding_ok), grade(t.check.holding_ok))
            : "") +
          field("Task status", task + " · " + t.goal.filter(Boolean).length + "/2 goals met"),
      );
    } else if (t.tool === "plan") {
      html += group(
        "Agent’s plan",
        field("Rationale", t.reason) + field("Progress", t.progress + "% estimated"),
      );
      html += group("Subtasks", t.plan.map(([status, goal]) => field(words(status), goal)).join(""));
      const claim = E.claims.find((c) => c.turn === t.i);
      if (claim)
        html += group(
          "Simulator checks",
          field("Claim", claim.wording) + field("Verdict", words(claim.verdict), "positive"),
        );
    } else if (t.tool === "look") {
      html += group(
        "Observation",
        field("Looking for", t.reason) + field("Cameras", t.views.map(camera).join(", ")),
      );
    } else {
      const v = E.verified;
      html +=
        group("Agent’s report", field("Result", "Success") + field("Evidence", t.reason)) +
        group(
          "Simulator checks",
          field("Final goals", v.goal_true_at_end ? "Both met" : "Incomplete") +
            field("Benchmark", v.benchmark_success ? "✓ Success" : "Failure", "positive") +
            field("First success", "Step " + v.first_success_turn + " · frame " + v.first_success_frame),
        );
    }
    if (!n)
      html += group(
        "Physical timeline",
        field("Motion", "No movement during this decision") +
          field("Goals", t.goal.filter(Boolean).length + " of 2 met"),
      );
    if (m)
      html +=
        group(
          "Mistake · " + mistakeName(m),
          field(
            "Noticed",
            m.noticed == null ? "No acknowledgement recorded" : "Step " + m.noticed + " · " + m.said,
          ) +
            field("Adjustment", m.adjustment) +
            field(
              "Recovery",
              m.fixed == null
                ? "No verified recovery"
                : "Step " + m.fixed + " · frame " + m.fixed_frame + " · " + m.basis,
            ),
          "mistakeBox",
        ) +
        (m.fixed != null && m.fixed !== t.i ? responseLink(m.fixed, "See recovery at step " + m.fixed) : "");
    const fixes = E.mistakes.filter((m) => m.fixed === t.i && m.turn !== t.i);
    if (fixes.length)
      html +=
        '<p class="positive recovered">Recovered from ' +
        (fixes.length > 1 ? "steps " : "step ") +
        fixes.map((m) => m.turn).join(" and ") +
        ".</p>";
    html +=
      '<section id="training"><h4>Training use</h4><strong class="' +
      (t.loss ? "positive" : "negative") +
      '">' +
      (t.loss ? "✓ Imitate this step" : "✕ Exclude this step from imitation") +
      "</strong>" +
      (t.loss ? "" : "<p>Keep the action in context so the model can learn from the recovery.</p>") +
      "<p>" +
      [
        l.think_s == null ? null : l.think_s + " s thinking",
        l.run_s == null ? null : l.run_s + " s execution",
        l.output_tokens == null ? null : l.output_tokens + " output tokens",
      ]
        .filter(Boolean)
        .join(" · ") +
      "</p></section>";
    return html;
  }
  function select(i) {
    if (index === i) return;
    if (index >= 0) rows[index].removeAttribute("aria-current");
    index = i;
    const t = T[i];
    rows[i].setAttribute("aria-current", "step");
    $("ordinal").textContent = "Step " + i + " · " + tools[t.tool];
    $("range").textContent = t.f[0] === t.f[1] ? "Frame " + t.f[0] : "Frames " + t.f.join("–");
    $("prev").disabled = i === 0;
    $("next").disabled = i === T.length - 1;
    $("explanation").innerHTML = annotation(t);
    $("rawTitle").textContent = "Raw annotation and " + t.raw.facts.length + " simulator facts";
    $("record").textContent = JSON.stringify(
      { tool: t.tool, command: t.cmd, reason: t.reason, plan: t.plan, ...t.raw },
      null,
      2,
    );
    $("record").scrollTop = 0;
  }
  function showArea(el) {
    if (!$("player").classList.contains("big")) el.scrollIntoView({ block: "start" });
    else $("player").scrollTop = 0;
  }
  $("all").onclick = () => {
    stop();
    showArea($("explore"));
  };
  $("rawStep").ontoggle = () => {
    if ($("rawStep").open) stop();
  };
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-jump]");
    if (!b) return;
    jump(+b.dataset.jump, b.dataset.frame == null ? undefined : +b.dataset.frame);
    showArea(b.dataset.panel === "2" ? $("training") : $("explore"));
  });
  const tracks = $("tracks");
  const pct = (f) => (100 * Math.min(f, last)) / last + "%";
  function band(a, b, title, style, text = "") {
    return (
      '<span class="' +
      style +
      '" style="left:' +
      pct(a) +
      ";width:" +
      pct(b - a) +
      '" title="' +
      esc(title).replaceAll('"', "&quot;") +
      '">' +
      esc(text) +
      "</span>"
    );
  }
  function lane(content) {
    return '<div class="laneTrack">' + content + "</div>";
  }
  function progress(points, cls) {
    let d = "M0 100";
    for (const [f, q] of points) d += "H" + Math.min(f, last) + "V" + (100 - q);
    return (
      '<path d="' + d + "H" + last + '" class="' + cls + '" fill="none" vector-effect="non-scaling-stroke"/>'
    );
  }
  const changes = [];
  for (const [, segments] of E.goals) for (const [a, b] of segments) changes.push([a, 50], [b, -50]);
  let percent = 0;
  const truth = changes
    .sort((a, b) => a[0] - b[0])
    .filter(([f]) => f <= last)
    .map(([f, q]) => [f, (percent += q)]);
  const estimate = T.filter((t) => t.progress != null).map((t) => [t.f[0], t.progress]);
  const errors = E.mistakes
    .map(
      (m) =>
        (m.fixed_frame != null
          ? band(m.frame, m.fixed_frame, "Recovery at frame " + m.fixed_frame, "connector") +
            band(m.fixed_frame, m.fixed_frame, "Recovered", "recovery")
          : "") +
        '<button class="errorDot" style="left:' +
        pct(m.frame) +
        '" data-turn="' +
        m.turn +
        '" title="Step ' +
        m.turn +
        " · " +
        mistakeName(m) +
        '" aria-label="Mistake at step ' +
        m.turn +
        '"></button>',
    )
    .join("");
  tracks.innerHTML =
    lane(
      T.filter((t) => t.f[1] > t.f[0])
        .map((t) => band(...t.f, "Step " + t.i + " · " + TITLES[t.i], "motion " + state(t)))
        .join(""),
    ) +
    lane(
      E.subtasks
        .map(([id, title, list]) => list.map(([a, b]) => band(a, b, title, "subtask", words(id))).join(""))
        .join(""),
    ) +
    lane(E.grasps.map(([o, a, b]) => band(a, b, "Holding " + o, "held")).join("")) +
    E.goals.map(([name, list]) => lane(list.map(([a, b]) => band(a, b, name, "met")).join(""))).join("") +
    lane(errors) +
    '<div class="curves"><svg viewBox="0 0 ' +
    last +
    ' 100" preserveAspectRatio="none" aria-hidden="true">' +
    progress(truth, "actual") +
    progress(estimate, "estimated") +
    '</svg></div><div id="playhead"></div>';
  function seekPointer(e) {
    const rect = tracks.getBoundingClientRect();
    const f = Math.max(0, Math.min(last, Math.round(((e.clientX - rect.left) * last) / rect.width)));
    if (f !== frame) seekFrame(f);
  }
  tracks.onpointerdown = (e) => {
    if (e.button !== 0 || e.target.closest(".errorDot")) return;
    tracks.setPointerCapture(e.pointerId);
    seekPointer(e);
  };
  tracks.onpointermove = (e) => {
    if (tracks.hasPointerCapture(e.pointerId)) seekPointer(e);
  };
  tracks.querySelectorAll(".errorDot").forEach(
    (b) =>
      (b.onclick = () => {
        const i = +b.dataset.turn;
        jump(i, mistake(i).frame);
      }),
  );
  tracks.onkeydown = (e) => {
    if (e.target !== tracks) return;
    const next = { ArrowLeft: frame - 1, ArrowRight: frame + 1, Home: 0, End: last }[e.key];
    if (next != null) {
      e.preventDefault();
      e.stopPropagation();
      seekFrame(Math.max(0, Math.min(last, next)));
    }
  };
  function update(f) {
    frame = f;
    $("physical").textContent = "Frame " + f + " / " + last + " · " + (f / hz).toFixed(2) + " s";
    $("playhead").style.left = pct(f);
    tracks.setAttribute("aria-valuenow", f);
    tracks.setAttribute("aria-valuetext", "Frame " + f + ", decision " + index);
    const a = T[index].note?.aim,
      aim = $("aim");
    aim.hidden = !a || (playing && !pauseUntil);
    $("aimcap").style.visibility = aim.hidden ? "hidden" : "visible";
    if (!aim.hidden) {
      aim.style.left = (((a.camera === "wrist" ? 256 : 0) + a.pixel[0]) * 100) / 512 + "%";
      aim.style.top = (a.pixel[1] * 100) / 256 + "%";
    }
    const timer = $("beatClock");
    timer.hidden = !tour || !(pauseUntil || remaining);
    if (!timer.hidden)
      timer.textContent =
        beat + " / " + BEATS.length + " · " + (index === 26 ? "43° tilt" : BEATS[beat - 1][2]);
  }
  function at(f) {
    const t = T.find((t) => t.f[0] <= f && t.f[1] > f);
    return t ? t.i : T.length - 1;
  }
  function seek(i, f) {
    select(i);
    update(f);
    if (film.readyState >= 1) film.currentTime = (f + 0.25) / hz;
    else if (f !== 64) $("buffer").hidden = false;
  }
  function jump(i, f = T[i].f[0]) {
    stop();
    seek(i, f);
  }
  function seekFrame(f) {
    jump(at(f), f);
  }
  // Buffer once so a jump is accurate even on hosts without byte-range support.
  fetch("episode/pair.mp4", { priority: "low" })
    .then((r) => {
      if (!r.ok) throw Error(r.status);
      return r.blob();
    })
    .then((blob) => {
      film.src = URL.createObjectURL(blob);
    })
    .catch(() => {
      film.src = "episode/pair.mp4";
    });
  film.onloadedmetadata = () => {
    film.currentTime = (frame + 0.25) / hz;
    if (playing) resume();
  };
  film.onseeked = () => {
    $("buffer").hidden = true;
  };

  film.onerror = () => {
    $("buffer").hidden = false;
    $("buffer").textContent = "Video unavailable. Reload to retry.";
  };
  film.onwaiting = () => {
    if (playing && !pauseUntil) $("buffer").hidden = false;
  };
  film.onplaying = () => ($("buffer").hidden = true);
  function controls() {
    const control = icon(tour && playing ? "pause" : "play");
    $("tour").innerHTML =
      control + (tour ? (playing ? "Pause walkthrough" : "Resume walkthrough") : "Play walkthrough");
    $("guidePlay").innerHTML = control + (tour ? (playing ? "Pause tour" : "Resume tour") : "Play tour");
    $("play").textContent = playing ? "Pause" : "Play";
    for (const b of [$("play"), $("surface")])
      b.setAttribute("aria-label", (playing ? "Pause" : "Play") + (b === $("surface") ? " video" : ""));
    $("speed").textContent = (tour ? 0.5 : rate) + "×";
  }
  function stop() {
    if (!film.error) $("buffer").hidden = true;
    film.pause();
    tour = false;
    remaining = 0;
    playing = false;
    pauseUntil = 0;
    controls();
    if (index >= 0) update(frame);
  }
  function resume() {
    startTicks();
    if (film.error) {
      stop();
      return;
    }
    if (film.readyState < 1) {
      $("buffer").hidden = false;
      return;
    }
    film.playbackRate = tour ? 0.5 : rate;
    film.play().catch((e) => {
      if (e.name !== "AbortError") {
        stop();
        $("buffer").hidden = false;
        $("buffer").textContent = "Press play to resume.";
      }
    });
  }
  function toggle() {
    if (tour) {
      if (playing) {
        remaining = pauseUntil ? Math.max(1, pauseUntil - performance.now()) : 0;
        pauseUntil = 0;
        film.pause();
        playing = false;
      } else {
        playing = true;
        if (remaining) {
          pauseUntil = performance.now() + remaining;
          remaining = 0;
          startTicks();
        } else resume();
      }
      controls();
      update(frame);
      return;
    }
    if (playing) {
      stop();
      return;
    }
    if (frame >= last) seek(0, 0);
    playing = true;
    controls();
    update(frame);
    resume();
  }
  $("play").onclick = $("surface").onclick = toggle;
  $("guidePlay").onclick = $("tour").onclick = () => {
    if (tour) {
      toggle();
      showArea($("explore"));
      return;
    }
    stop();
    $("rawStep").open = false;
    tour = playing = true;
    beat = 0;
    controls();
    seek(23, 447);
    showArea($("explore"));
    resume();
  };
  function tick(now) {
    if (playing && pauseUntil) {
      $("beatClock").style.setProperty("--elapsed", Math.min(1, 1 - (pauseUntil - now) / holdMs));
      if (now >= pauseUntil) {
        pauseUntil = 0;
        if (beat >= BEATS.length) stop();
        else {
          update(frame);
          resume();
        }
      }
    } else if (playing && !film.seeking && film.readyState >= 2) {
      const f = Math.min(last, Math.floor(film.currentTime * hz + 0.0001));
      if (tour && f >= BEATS[beat][1]) {
        const [i, k] = BEATS[beat++];
        film.pause();
        pauseUntil = now + holdMs;
        $("beatClock").style.setProperty("--elapsed", 0);
        seek(i, k);
      } else if (f !== frame) {
        select(at(f));
        update(f);
      }
    }
    if (playing) requestAnimationFrame(tick);
    else ticking = false;
  }
  film.onended = () => {
    if (!tour) {
      stop();
      seek(41, last);
    } else if (beat < BEATS.length) {
      beat = BEATS.length;
      pauseUntil = performance.now() + holdMs;
      seek(41, last);
    }
  };

  $("prev").onclick = () => jump(index - 1);
  $("next").onclick = () => jump(index + 1);
  $("mistake").onclick = () => {
    const m = E.mistakes.find((m) => m.turn > index) || E.mistakes[0];
    jump(m.turn, m.frame);
  };
  $("speed").onclick = () => {
    if (tour) {
      stop();
      rate = 0.5;
    }
    rate = { 1: 1.5, 1.5: 2, 2: 0.25, 0.25: 0.5, 0.5: 1 }[rate];
    film.playbackRate = rate;
    controls();
  };
  function enlarge() {
    const big = $("player").classList.toggle("big");
    $("large").innerHTML = icon(big ? "minimize-2" : "maximize-2");
    $("large").setAttribute("aria-label", big ? "Restore player" : "Enlarge player");
    $("large").title = big ? "Restore" : "Expand";
    document
      .querySelectorAll("body>header,body>footer,.hero,.episodeIntro,main>.section,#decisions,.skip")
      .forEach((el) => {
        el.inert = big;
      });
    if (!big) showArea($("explore"));
  }
  $("large").onclick = enlarge;
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      menu(false);
      if ($("player").classList.contains("big")) enlarge();
      return;
    }
    if (e.target.closest("input,select,summary,pre,.hero,header") || e.altKey || e.ctrlKey || e.metaKey)
      return;
    const box = $("player").getBoundingClientRect();
    if (box.top >= innerHeight || box.bottom <= 0) return;
    if (e.key === " " && e.target === document.body) {
      e.preventDefault();
      toggle();
    }
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      const next = index + (e.key === "ArrowRight" ? 1 : -1);
      if (T[next]) {
        e.preventDefault();
        jump(next);
      }
    }
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && playing) toggle();
  });
  const requested = Number(new URLSearchParams(location.search).get("step") ?? -1);
  if (Number.isInteger(requested) && T[requested]) jump(requested);
  else jump(4, 64);
  let ticking = false;
  function startTicks() {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(tick);
    }
  }

  const sample = $("sample");
  const buttons = BENCHMARKS.map(({ name, skill }, i) => {
    const el = document.createElement("button");
    el.className = "bench";
    el.setAttribute("aria-controls", "sample");
    el.dataset.sample = i;
    el.innerHTML = "<span>" + icon("circle-play") + esc(name) + "</span><small>" + esc(skill) + "</small>";
    el.onclick = () => showSample(i, true);
    $("benches").append(el);
    return el;
  });
  const status = $("sampleStatus");
  function showSample(i, play) {
    const { name, clip, task, detail, credit, source } = BENCHMARKS[i];
    if (play) stop();
    buttons.forEach((b, j) => b.setAttribute("aria-pressed", j === i));
    $("sampleName").textContent = task;
    $("sampleKind").textContent = detail;
    const link = $("sampleSource");
    link.href = source;
    link.innerHTML = source.startsWith("#")
      ? esc(credit) + icon("arrow-up")
      : "Video by " + esc(credit) + icon("arrow-up-right");
    sample.setAttribute("aria-label", name + " · " + task);
    status.hidden = true;
    sample.poster = clip + ".jpg";
    sample.src = clip + ".mp4";
    if (play) {
      const rect = sample.getBoundingClientRect();
      if (rect.top < 0 || rect.bottom > innerHeight)
        sample.scrollIntoView({ block: "start", behavior: "instant" });
      sample.play().catch((err) => {
        if (err.name === "NotAllowedError") {
          status.textContent = "Press play to start the video.";
          status.hidden = false;
        }
      });
    }
  }
  sample.onplaying = () => (status.hidden = true);
  sample.onerror = () => {
    status.textContent = "Video unavailable. Select the task again to retry.";
    status.hidden = false;
  };
  showSample(0, false);
  new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting && !document.fullscreenElement) sample.pause();
  }).observe(sample);
}
