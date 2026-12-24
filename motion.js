"use strict";
{
  const $ = (name) => document.getElementById(name);
  const cover = $("cover"),
    wall = $("wall"),
    video = $("reel"),
    poster = new Image();
  const pause = $("pauseCover"),
    replay = $("replayCover");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  let visible = true,
    still = reduce.matches || !!navigator.connection?.saveData;
  let start = performance.now(),
    raf = 0,
    frameCallback = 0,
    lastTime = -1;
  let panels = [];
  const clamp = (n) => Math.max(0, Math.min(1, n));
  const family = [0, 1, 2, 3, 4, 5, 6, 5, 1, 5, 3, 2, 0, 1, 3, 4, 4, 6, 5, 5];
  const active = () => visible && !document.hidden && !still;

  // Facets tangent to a cylinder. One canvas per column, one decoder for the entire wall.
  function layout() {
    const W = wall.clientWidth,
      H = wall.clientHeight;
    if (!W || !H) return;
    const cols = W < 560 ? 5 : W < 940 ? 7 : W < 1300 ? 9 : 11;
    const angle = W < 650 ? 0.57 : 0.82;
    const distance = (W * 0.55) / Math.tan(angle);
    const delta = (angle * 2) / cols;
    const width = 2 * distance * Math.tan(delta / 2),
      height = width * 0.63;
    const half = Math.ceil(H / (2 * height) + 0.55);
    const sw = Math.min(320, Math.ceil(width * 1.65)),
      sh = Math.round(sw * 0.63);
    let seed = 175;
    const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    panels = [];
    wall.replaceChildren();
    for (let c = 0; c < cols; c++) {
      const offset = c - (cols - 1) / 2;
      const canvas = document.createElement("canvas");
      canvas.width = sw;
      canvas.height = (2 * half + 1) * sh;
      canvas.style.width = width + "px";
      canvas.style.height = height * (2 * half + 1) + "px";
      const transform =
        "translate(-50%,-50%) perspective(" +
        distance +
        "px) translateZ(" +
        distance +
        "px) rotateY(" +
        -offset * delta +
        "rad) translateZ(" +
        -distance +
        "px)";
      canvas.style.transform = transform;
      wall.append(canvas);
      const cells = [];
      for (let row = 0; row <= 2 * half; row++) {
        let id;
        const left = panels[c - 1]?.cells || [];
        const near = [cells[row - 1], left[row - 1], left[row], left[row + 1]];
        do {
          id = Math.floor(random() * family.length);
        } while (near.some((neighbor) => neighbor && family[neighbor.id] === family[id]));
        const radius = Math.hypot((2 * offset) / cols, (0.7 * (row - half)) / half);
        cells.push({
          id,
          delay: radius * 0.77 + random() * 0.55,
          y: row * sh,
          light: (family[id] === 2 ? 0.56 : 0.79) + 0.2 * random(),
        });
      }
      panels.push({ canvas, ctx: canvas.getContext("2d"), sw, sh, cells, transform, offset });
    }
    paint(true);
  }
  function paint(force = false) {
    const source = video.readyState >= 2 ? video : poster.naturalWidth ? poster : null;
    if (!source) return;
    const elapsed = reduce.matches ? 10 : (performance.now() - start) / 1000;
    const opening = active() && elapsed < 2.25;
    if (!opening && !force && lastTime === video.currentTime) return;
    lastTime = opening ? -1 : video.currentTime;
    for (const { ctx, sw, sh, cells } of panels) {
      const gap = Math.round(sw * 0.022);
      ctx.clearRect(0, 0, sw, ctx.canvas.height);
      for (const { id, y, delay, light } of cells) {
        const k = opening ? clamp((elapsed - delay) / 0.72) : 1;
        if (!k) continue;
        const scale = 1 - 0.36 * (1 - k) ** 3;
        const w = (sw - 2 * gap) * scale,
          h = (sh - 2 * gap) * scale;
        const x = (sw - w) / 2,
          top = y + (sh - h) / 2;
        ctx.globalAlpha = light * clamp(k * 2.2);
        ctx.save();
        ctx.beginPath();
        if (ctx.roundRect) ctx.roundRect(x, top, w, h, sw * 0.045);
        else ctx.rect(x, top, w, h);
        ctx.clip();
        ctx.drawImage(source, (id % 5) * 256 + 1, Math.floor(id / 5) * 160 + 1, 254, 158, x, top, w, h);
        ctx.restore();
      }
    }
  }
  function schedule() {
    if (!active()) return;
    if (performance.now() - start < 2250 || (!video.requestVideoFrameCallback && !video.paused)) {
      raf = requestAnimationFrame(next);
    } else if (!video.paused) {
      frameCallback = video.requestVideoFrameCallback(next);
    }
  }
  function next() {
    raf = frameCallback = 0;
    paint();
    schedule();
  }
  function sync() {
    cancelAnimationFrame(raf);
    if (frameCallback) video.cancelVideoFrameCallback(frameCallback);
    raf = frameCallback = 0;
    cover.classList.toggle("still", still);
    pause.title = still ? "Play background motion" : "Pause background motion";
    pause.setAttribute("aria-label", pause.title);
    if (!active()) {
      for (const { canvas } of panels) canvas.getAnimations().forEach((animation) => animation.finish());
      video.pause();
      wall.style.removeProperty("--x");
      wall.style.removeProperty("--y");
      paint(true);
      return;
    }
    if (!video.src) video.src = "videos/rollouts.mp4";
    video.play().catch((e) => {
      if (e.name === "NotAllowedError") {
        still = true;
        sync();
      }
    });
    schedule();
  }
  function intro() {
    for (const { canvas } of panels) canvas.getAnimations().forEach((animation) => animation.cancel());
    start = performance.now();
    cover.classList.remove("opening");
    void cover.offsetWidth;
    cover.classList.add("opening");
    if (video.readyState) video.currentTime = 0;
    if (!reduce.matches) {
      for (const { canvas, transform, offset } of panels) {
        canvas.animate(
          [
            { transform: transform + " translateZ(-100px) rotateY(" + -Math.sign(offset) * 58 + "deg)" },
            { transform },
          ],
          {
            duration: 1450,
            delay: Math.abs(offset) * 57,
            easing: "cubic-bezier(.16,.72,.18,1)",
            fill: "backwards",
          },
        );
      }
    }
    sync();
  }
  pause.onclick = () => {
    still = !still;
    start = -3000;
    sync();
  };
  replay.onclick = () => {
    still = false;
    intro();
  };
  cover.addEventListener("pointermove", (e) => {
    if (!active() || reduce.matches || e.pointerType !== "mouse") return;
    wall.style.setProperty("--x", (0.5 - e.clientX / innerWidth) * 36 + "px");
    wall.style.setProperty("--y", (0.5 - e.clientY / innerHeight) * 22 + "px");
  });
  cover.addEventListener("pointerleave", () => {
    wall.style.removeProperty("--x");
    wall.style.removeProperty("--y");
  });
  poster.onload = () => paint(true);
  poster.src = "videos/rollouts.jpg";
  video.onplaying = () => {
    if (!raf && !frameCallback && active()) next();
  };
  video.onloadeddata = () => paint(true);
  video.onerror = () => {
    still = true;
    sync();
  };
  document.addEventListener("visibilitychange", sync);
  reduce.addEventListener("change", () => {
    still = reduce.matches;
    start = -3000;
    sync();
  });
  new IntersectionObserver(
    ([entry]) => {
      visible = entry.intersectionRatio >= 0.04;
      sync();
    },
    { threshold: [0, 0.04] },
  ).observe(cover);
  let timer;
  let size;
  new ResizeObserver(() => {
    const nextSize = wall.clientWidth + "x" + wall.clientHeight;
    if (size && nextSize !== size) {
      clearTimeout(timer);
      timer = setTimeout(layout, 120);
    }
    size = nextSize;
  }).observe(wall);
  layout();
  if (still) sync();
  else intro();

  // Observe individual blocks so a long column doesn't start animating below the fold.
  function revealCopy() {
    if (reduce.matches || navigator.connection?.saveData) return;
    const observer = new IntersectionObserver(
      (entries) => {
        for (const { target, isIntersecting, boundingClientRect } of entries) {
          if (!isIntersecting) continue;
          observer.unobserve(target);
          // An anchor jump or restored scroll position may already put the text in reading position.
          const inPlace = boundingClientRect.top < innerHeight * 0.25;
          if (inPlace || reduce.matches) target.removeAttribute("data-rise");
          else target.dataset.rise = "enter";
        }
      },
      { rootMargin: "0px 0px -32px" },
    );

    const blocks = new Map();
    function watch(element, delay) {
      if (element.getBoundingClientRect().top < innerHeight - 32) return;
      blocks.set(element, delay);
    }

    for (const [selector, delay] of [
      [".episodeIntro h2, .section .eyebrow", 0],
      [".episodeIntro p, .section h2", 85],
      [".section .intro", 155],
      ["#harness .intro + .link, #join-us .actions, .pilot", 100],
    ]) {
      document.querySelectorAll(selector).forEach((el) => watch(el, delay));
    }
    for (const group of document.querySelectorAll(
      ".stills, .questions, .method, .steps, #data .columns, #benches",
    )) {
      const interval = group.id === "benches" ? 45 : 80;
      Array.from(group.children).forEach((item, i) => watch(item, Math.min(i * interval, 280)));
    }
    for (const [element, delay] of blocks) {
      element.style.setProperty("--rise-delay", delay + "ms");
      element.dataset.rise = "wait";
      observer.observe(element);
    }
    // A keyboard user can reach a link before it has scrolled into view.
    document.addEventListener("focusin", (event) => {
      const item = event.target.closest("[data-rise]");
      if (item) {
        observer.unobserve(item);
        item.removeAttribute("data-rise");
      }
    });
    reduce.addEventListener(
      "change",
      () => {
        observer.disconnect();
        document.querySelectorAll("[data-rise]").forEach((el) => el.removeAttribute("data-rise"));
      },
      { once: true },
    );
  }
  // home.js populates the benchmark buttons later in the deferred script sequence.
  document.addEventListener("DOMContentLoaded", revealCopy, { once: true });
}
