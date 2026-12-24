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
  const value = (b) => (b == null ? "No prediction" : b ? "Correct" : "Incorrect");
  const fraction = (t) => t.goal.filter(Boolean).length + " of 2";
  const style = (t) =>
    mistake(t.i) ? "bad" : t.effect === "progress" || t.tool === "finish" ? "good" : t.tool;
  const mm = (t) => Math.round(t.miss * 10) + " mm";
  const result = (t) =>
    OUTCOMES[t.i] ||
    (t.tool !== "robot"
      ? "No motion. " + fraction(t) + " goals met."
      : (t.miss == null ? "" : "The hand stops " + mm(t) + " from its target.") +
        (t.holding.length ? " It holds the " + t.holding[0] + "." : ""));
  const row = (name, title, body, cls = "") =>
    '<div class="' +
    cls +
    '"><div class="rowTitle">' +
    icon(name) +
    esc(title) +
    "</div><p>" +
    esc(body) +
    "</p></div>";
  const button = (i, txt) =>
    '<button class="link" data-jump="' + i + '">' + esc(txt) + " " + icon("arrow-right") + "</button>";
  const label = (t) =>
    mistake(t.i)
      ? "Setback"
      : t.effect === "progress"
        ? "Progress"
        : { look: "Observation", plan: "Plan", finish: "Success", robot: "Action" }[t.tool];
  let index = -1,
    frame = 490,
    tab = 0,
    swapped = false,
    playing = false,
    tour = false,
    pauseUntil = 0,
    remaining = 0,
    beat = 0,
    rate = 1;
  const ticks = T.map((t) => {
    const b = document.createElement("button");
    b.className = "tick " + style(t);
    b.dataset.tip = "D" + t.i;
    b.setAttribute("aria-label", "Decision " + t.i + " · " + TITLES[t.i] + " · " + label(t));
    b.title = b.getAttribute("aria-label");
    b.onclick = () => jump(t.i);
    $("turns").append(b);
    return b;
  });
  const chapters = BEATS.map(([i, f, text]) => {
    const b = document.createElement("button");
    b.innerHTML = "<b>" + i + "</b> " + text;
    b.setAttribute("aria-label", i + " " + text);
    b.onclick = () => jump(i, f);
    $("chapters").append(b);
    return b;
  });
  function explain(t) {
    const i = t.i,
      n = t.note;
    if (n) {
      const why = i === 26 ? "Move 49 mm forward to line up the fingers with the soup can." : n.why;
      return (
        row("target", "Agent intent", why) +
        row(
          "eye",
          "Expected outcome",
          i === 26 ? "The lid should move closer to the fingertips in the wrist view." : n.expect,
        ) +
        row(mistake(i) ? "triangle-alert" : "activity", "Observed outcome", result(t), style(t))
      );
    }
    if (t.tool === "plan")
      return (
        row(
          "eye",
          "Agent observation",
          i === 28 ? "The blue label confirms the soup can. It has settled on its side." : t.reason,
        ) +
        row(
          "list-tree",
          "Plan",
          i === 28
            ? "Close across the cylinder instead of reaching for the lid."
            : t.plan.map(([state, goal]) => goal + " (" + state + ")").join(" · "),
        ) +
        row(
          "clock-3",
          "Physical timeline",
          "Frame " + t.f[0] + " stays fixed. " + fraction(t) + " goals met.",
        )
      );
    if (t.tool === "look")
      return (
        row("search", "Looking for", t.reason) +
        row("camera", "Observation", i === 0 ? "External and wrist cameras" : "External camera") +
        row("clock-3", "Physical timeline", "No motion while the agent inspects the scene.")
      );
    return (
      row("eye", "Final observation", t.reason) +
      row("circle-check", "Agent report", "Task complete.") +
      row("goal", "Benchmark result", "Both items are in the basket at frame 666.", "good")
    );
  }
  function revealNote() {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    [...$("explanation").children].forEach((el, j) => {
      el.animate(
        [
          { opacity: 0, transform: "translateY(6px)" },
          { opacity: 1, transform: "none" },
        ],
        { duration: 260, delay: j * 65, fill: "backwards", easing: "cubic-bezier(.17,.75,.22,1)" },
      );
    });
  }
  function select(i) {
    if (index === i) return;
    index = i;
    const t = T[i];
    $("ordinal").textContent = "Decision " + i;
    $("badge").textContent = label(t);
    $("badge").className = style(t);
    $("prev").disabled = !i;
    $("next").disabled = i === T.length - 1;
    $("explanation").innerHTML = "<h3>" + TITLES[i] + "</h3>" + explain(t);
    if (!playing && document.activeElement !== $("scrub")) revealNote();
    $("range").textContent = t.f[0] === t.f[1] ? "Frame " + t.f[0] : "Frames " + t.f.join("–");
    ticks.forEach((b, j) => {
      b.classList.toggle("active", i === j);
      b.setAttribute("aria-pressed", i === j);
      b.tabIndex = i === j ? 0 : -1;
    });
    chapters.forEach((b, k) => b.setAttribute("aria-pressed", BEATS[k][0] === i));
    if (!$("inspector").hidden) details();
  }
  function track(name, segments) {
    return (
      '<div class="track"><span>' +
      name +
      '</span><div class="trace">' +
      segments
        .map(
          ([a, b, tag]) =>
            '<span style="left:' +
            (a / E.frames) * 100 +
            "%;width:" +
            ((b - a) / E.frames) * 100 +
            '%" title="' +
            esc(name + " · Frames " + a + "–" + (b - 1)) +
            '">' +
            esc(tag) +
            "</span>",
        )
        .join("") +
      "</div></div>"
    );
  }
  $("tracks").innerHTML =
    track("Subtask", [
      [0, 333, "Cream cheese"],
      [333, 667, "Soup can"],
    ]) +
    track(
      "Grasp",
      E.grasps.map(([o, a, b]) => [a, b, o]),
    ) +
    E.goals
      .map(([goal, spans]) => track(goal.startsWith("soup") ? "Soup in basket" : "Cheese in basket", spans))
      .join("");
  document.querySelectorAll(".trace").forEach(
    (el) =>
      (el.onclick = (e) => {
        const rect = el.getBoundingClientRect();
        seekFrame(Math.min(last, Math.max(0, Math.floor(((e.clientX - rect.left) * E.frames) / rect.width))));
      }),
  );
  function details() {
    const t = T[index],
      n = t.note,
      m = mistake(index),
      l = t.raw.label;
    $("detailTitle").textContent = "Decision " + index + " · " + TITLES[index];
    document
      .querySelectorAll("[data-tab]")
      .forEach((b) => b.setAttribute("aria-pressed", Number(b.dataset.tab) === tab));
    const pairs = [],
      links = [];
    const add = (title, text) => {
      if (text !== null && text !== undefined && text !== "")
        pairs.push("<div><dt>" + esc(title) + "</dt><dd>" + esc(text) + "</dd></div>");
    };
    if (tab === 0) {
      add("Agent observation", n?.seen || t.reason);
      const a = n?.aim;
      if (a)
        add(
          "Aim · " + (a.camera === "wrist" ? "wrist" : "external") + " camera",
          a.what + " · pixel (" + a.pixel.join(", ") + ")" + (t.aim_on ? " · points at " + t.aim_on : ""),
        );
      if (n?.predict)
        add("Prediction", n.predict.confidence + "% confidence · expected to hold " + n.predict.holding);
      if (t.check)
        add(
          "Prediction check",
          "Arrival: " + value(t.check.arrives_ok) + " · Grasp: " + value(t.check.holding_ok),
        );
      if (t.miss != null) add("Final pose error", mm(t) + " · " + t.deg + "°");
      add(
        "Goals at the end of this decision",
        fraction(t) + " met" + (t.progress != null ? " · Agent estimate: " + t.progress + "%" : ""),
      );
      if (t.events.length)
        add("Simulator events", t.events.map(([k, o]) => k.replaceAll("_", " ") + " · " + o).join(" / "));
      if (index === 26)
        add(
          "Contact and tilt",
          "21.48 N at contact onset (frame 496). The event detector flags a 43° tilt at frame 497.",
        );
      if (m) {
        add(
          "Agent response",
          m.noticed == null ? "No acknowledgement recorded." : "Decision " + m.noticed + " · " + m.said,
        );
        add(
          "Recovery",
          m.fixed == null
            ? "No verified recovery linked to this deviation."
            : "Decision " +
                m.fixed +
                " · frame " +
                m.fixed_frame +
                (index === 26 || index === 27 ? " · Shared by decisions 26 and 27." : ""),
        );
        if (m.noticed !== null) links.push(button(m.noticed, "See response"));
        if (m.fixed !== null && m.fixed !== index) links.push(button(m.fixed, "See recovery"));
      }
      if (index === 28) links.push(button(31, "See the sideways grasp"));
      if (index === 37) links.push(button(41, "Verify final state"));
    } else if (tab === 1) {
      add("Tool", t.tool);
      add("Original command or note", t.cmd || t.reason);
      add(
        "Action meaning",
        index === 26
          ? "Move the open gripper to (0.061, −0.092, 0.477) m without changing its orientation."
          : n?.why || TITLES[index],
      );
      add("Execution", t.f[1] - t.f[0] + " control steps · frames " + t.f.join("–"));
      add("Outcome", result(t));
      add("Execution time", l.run_s + " s wall time");
    } else if (tab === 2) {
      add(
        "Imitation loss",
        t.loss
          ? "Enabled for this decision."
          : "Masked. Keep the turn in context so later corrections remain understandable.",
      );
      add(
        "Supervision",
        t.loss
          ? "Use the recorded " + t.tool + " call as a target."
          : "Use the outcome for error detection and compare it with the prediction.",
      );
      add("Episode labels", "6 deviations · 5 noticed · 4 linked to 3 distinct recoveries.");
      add("Recovery example", "After the can tips over, what should the gripper do next?");
      links.push(button(28, "Revised plan"), button(31, "New grasp"), button(37, "Goal check"));
    } else {
      $("record").innerHTML =
        '<pre tabindex="0">' +
        esc(
          JSON.stringify({ tool: t.tool, command: t.cmd, reason: t.reason, plan: t.plan, ...t.raw }, null, 2),
        ) +
        "</pre>";
      return;
    }
    $("record").innerHTML = "<dl>" + pairs.join("") + "</dl>" + links.join("");
  }
  function inspect(open, which = 0) {
    tab = which;
    $("inspector").hidden = !open;
    $("more").setAttribute("aria-expanded", open);
    $("more").innerHTML =
      (open ? "Hide annotation" : "View full annotation") + icon(open ? "arrow-up" : "arrow-down");
    if (open) details();
  }
  function showArea(el) {
    if (!$("player").classList.contains("big")) el.scrollIntoView({ block: "start" });
    else
      $("player").scrollTo({ top: el === $("explore") ? 0 : $("inspector").offsetTop, behavior: "instant" });
  }
  $("more").onclick = () => {
    stop();
    inspect($("inspector").hidden);
    showArea($("inspector").hidden ? $("explore") : $("inspector"));
  };
  $("collapse").onclick = () => {
    inspect(false);
    showArea($("explore"));
  };
  $("all").onclick = () => {
    stop();
    inspect(true);
    showArea($("explore"));
    ticks[index].focus({ preventScroll: true });
  };
  document.querySelectorAll("[data-tab]").forEach(
    (b) =>
      (b.onclick = () => {
        stop();
        tab = +b.dataset.tab;
        details();
      }),
  );
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-jump]");
    if (!b) return;
    jump(+b.dataset.jump, b.dataset.frame == null ? undefined : +b.dataset.frame);
    inspect(true, +b.dataset.panel || 0);
    showArea(b.dataset.panel ? $("inspector") : $("explore"));
  });

  // One encoded frame carries the 1600×900 scene and the simultaneous 256×256 wrist image.
  const picture = $("picture").getContext("2d"),
    inset = $("inset").getContext("2d");
  const poster = new Image();
  function draw(source = film) {
    if (
      source === film &&
      (film.readyState < 2 || film.seeking || Math.abs(film.currentTime * hz - frame) > 1.5)
    )
      return;
    const main = [0, 0, 1600, 900],
      wrist = [1600, 0, 256, 256];
    picture.fillStyle = "#171d26";
    picture.fillRect(0, 0, 1600, 900);
    if (swapped) {
      picture.drawImage(source, ...wrist, 350, 0, 900, 900);
      inset.drawImage(source, 350, 0, 900, 900, 0, 0, 256, 256);
    } else {
      picture.drawImage(source, ...main, 0, 0, 1600, 900);
      inset.drawImage(source, ...wrist, 0, 0, 256, 256);
    }
  }
  poster.onload = () => {
    if ((film.readyState < 2 || film.seeking) && frame === 490) draw(poster);
  };
  poster.src = "episode/opening.jpg";
  // The marks refer to the external view only, at the exact saved frames.
  // Coordinates are relative to the 1600 × 900 image, not to the page.
  const markers = new Map([
    [471, [24, 66.4, 50, "Empty grasp", "bad"]],
    [490, [26, ...AIMS[26], "Target · soup can", "aim"]],
    [497, [26, 67.7, 55.4, "43° tilt", "bad"]],
    [523, [28, 70.8, 66.3, "Replan · side grasp", "aim"]],
    [572, [31, 71.5, 65, "Grasp confirmed", "good"]],
    [648, [37, 89.2, 42.7, "Can in basket", "good"]],
    [666, [41, 89.2, 42.7, "Both goals met", "good"]],
  ]);
  const holdMs = 3400;
  function mark(f) {
    const point = markers.get(f);
    const cue = $("cue");
    const show = point && point[0] === index && !swapped && (!playing || pauseUntil);
    cue.hidden = !show;
    if (show) {
      const [, x, y, text, color] = point;
      cue.className = color;
      cue.style.left = x + "%";
      cue.style.top = y + "%";
      cue.querySelector(".cueText").textContent = text;
      $("aim").hidden = true;
    }
    const timer = $("beatClock");
    timer.hidden = !tour || !(pauseUntil || remaining);
    if (!timer.hidden) timer.textContent = beat + " / " + BEATS.length + " · " + BEATS[beat - 1][2];
  }
  function update(f) {
    frame = f;
    $("scrub").value = f;
    $("scrub").style.setProperty("--played", (100 * f) / last + "%");
    $("physical").textContent = "Frame " + f + " · " + (f / hz).toFixed(2) + " s";
    $("tracks").style.setProperty("--frame", (100 * f) / last + "%");
    $("time").textContent = "0:" + String(Math.floor(f / hz)).padStart(2, "0");
    $("scrub").setAttribute("aria-valuetext", "Frame " + f + " of " + last);
    const a = T[index].note?.aim;
    $("aim").hidden =
      playing || !a || !AIMS[index] || T[index].f[0] !== frame || (a.camera === "wrist") !== swapped;
    if (!$("aim").hidden) {
      const [x, y] = swapped
        ? [(350 + (a.pixel[0] * 900) / 256) / 16, (a.pixel[1] * 100) / 256]
        : AIMS[index];
      $("aim").style.left = x + "%";
      $("aim").style.top = y + "%";
    }
    mark(f);
  }
  $("pip").onclick = () => {
    swapped = !swapped;
    $("viewName").textContent = swapped ? "Wrist view" : "External view";
    $("pipLabel").textContent = swapped ? "External" : "Wrist";
    $("pip").setAttribute("aria-label", swapped ? "Switch to external view" : "Switch to wrist view");
    $("picture").setAttribute("aria-label", $("viewName").textContent + " of the robot task");
    update(frame);
    draw();
  };
  function at(f) {
    const t = T.find((t) => t.f[0] <= f && t.f[1] > f);
    return t ? t.i : T.length - 1;
  }
  function seek(i, f) {
    select(i);
    update(f);
    if (film.readyState >= 1) film.currentTime = (f + 0.25) / hz;
    else if (f !== 490) $("buffer").hidden = false;
  }
  function jump(i, f = T[i].f[0]) {
    stop();
    seek(i, f);
  }
  function seekFrame(f) {
    jump(at(f), f);
  }
  // Buffer once so a jump is accurate even on hosts without byte-range support.
  fetch("episode/views.mp4", { priority: "low" })
    .then((r) => {
      if (!r.ok) throw Error(r.status);
      return r.blob();
    })
    .then((blob) => {
      film.src = URL.createObjectURL(blob);
    })
    .catch(() => {
      film.src = "episode/views.mp4";
    });
  film.onloadedmetadata = () => {
    film.currentTime = (frame + 0.25) / hz;
    if (playing) resume();
  };
  film.onseeked = () => {
    draw();
    $("buffer").hidden = true;
  };
  film.onloadeddata = () => draw();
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
    $("play").innerHTML = icon(playing ? "pause" : "play");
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
    inspect(false);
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
        revealNote();
      } else if (f !== frame) {
        select(at(f));
        update(f);
        draw();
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
  $("scrub").oninput = (e) => seekFrame(+e.target.value);
  $("prev").onclick = () => jump(index - 1);
  $("next").onclick = () => jump(index + 1);
  $("mistake").onclick = () => {
    const m = E.mistakes.find((m) => m.turn > index) || E.mistakes[0];
    jump(m.turn);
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
      .querySelectorAll("body>header,body>footer,.hero,.episodeIntro,main>.section,.caption,.skip")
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
        if (e.target.closest(".tick")) ticks[next].focus({ preventScroll: true });
      }
    }
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && playing) toggle();
  });
  const requested = Number(new URLSearchParams(location.search).get("step") ?? 26);
  jump(Number.isInteger(requested) && T[requested] ? requested : 26);
  let ticking = false;
  function startTicks() {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(tick);
    }
  }

  const sample = $("sample");
  function showSample(i, play) {
    const [name, clip] = BENCHMARKS[i];
    if (!clip) return;
    if (play) stop();
    $("sampleName").textContent = name;
    sample.setAttribute("aria-label", name + " sample rollout");
    sample.poster = "videos/" + clip + ".jpg";
    sample.src = "videos/" + clip + ".mp4";
    document
      .querySelectorAll("button.bench")
      .forEach((b) => b.setAttribute("aria-pressed", +b.dataset.sample === i));
    if (play) sample.play().catch(() => {});
  }
  BENCHMARKS.forEach(([name, clip, skill], i) => {
    const el = document.createElement(clip ? "button" : "div");
    el.className = "bench";
    el.innerHTML =
      "<span>" + (clip ? icon("circle-play") : "") + name + "</span><small>" + skill + "</small>";
    if (clip) {
      el.dataset.sample = i;
      el.onclick = () => showSample(i, true);
    }
    $("benches").append(el);
  });
  showSample(0, false);
  new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) sample.pause();
  }).observe(sample);
}
