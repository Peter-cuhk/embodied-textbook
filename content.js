"use strict";
/* =====================================================================
   EDIT THIS FILE. Everything that changes over time is here.
   ===================================================================== */
const CODE = "https://github.com/Peter-cuhk/embodied-textbook";

/* url: null means "Coming soon". top: also shown at the top of the page. */
const RELEASE = [
  { name: "Code",     what: "Recording harness, contribution tool, export and replay", url: CODE, top: true },
  { name: "Dataset",  what: "Episodes, notes and physical records", url: null, top: true },
  { name: "Paper",    what: "Method and analysis", url: null, top: true },
  { name: "Citation", what: "BibTeX entry", url: null }
];

/* First release: a target, not a count. RECORDED is what exists today. */
const TARGET = 4000, TARGET_BENCHMARKS = 4, ALL_BENCHMARKS = 8;
const RECORDED = { n: 837, what: "RoboCasa365", asOf: "24 December 2026" };

/* clip: path without extension; needs an .mp4 and a .jpg. null: no clip yet. note: one short, true status line. */
const BENCHMARKS = [
  { name: "RoboCasa365",         clip: "videos/rc-tea",      note: "837 recorded" },
  { name: "LIBERO-Plus",         clip: "videos/lb-drawer",   note: "Pilot recorded" },
  { name: "RoboTwin 2.0",        clip: "videos/rt-shoe",     note: "Simulator runs" },
  { name: "RoboDojo",            clip: "videos/rd-dolls",    note: "Simulator runs" },
  { name: "XSteer Bench",        clip: "videos/xs-semantic", note: "Pilot recorded" },
  { name: "BEHAVIOR-1K",         clip: null,          note: "Being set up" },
  { name: "RoboColiseum II",     clip: null,          note: "Being set up" },
  { name: "Embodied First Exam", clip: null,          note: "Being set up" }
];

/* Training samples generated from the first labelled RoboCasa365 episodes (five/status.json of rc1000-1223). */
const SAMPLES = { episodes: 690, kinds: [
  ["Locating objects", 48657], ["Next action", 47874], ["Predicting the result", 21767], ["Spotting an error", 11272],
  ["Planning", 2926], ["Verifying success", 1421], ["Estimating progress", 947], ["Correcting a mistake", 286, true]
] };

/* Paste the "contributors" list that `etb rank --json` writes. */
const CONTRIBUTORS = [];
