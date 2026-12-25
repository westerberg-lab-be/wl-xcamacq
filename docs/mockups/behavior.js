"use strict";
// The behavior page: the mock-up wl-xcon's own page is matched to. It reads the page program (docs/contracts/
// page-server.md and page-message.md) and, for what is wl-xcon's to know, two made-up answers of the mock-up's server.
//
// The rule everything here keeps: what was not measured is never drawn as "off" or "calm", and a past picture is never
// shown without "Not live". Text from outside goes in by textContent only.
//
// Time. The page counts in "axis" time: the rig's clock, a step's number times 50 ms, in microseconds. `basis` turns it
// into lab time (from the newest step that knows lab time), which rewards, clock times and past pictures are in. The
// present is the newest live step's place, carried on by the browser's steady clock, so rows go on moving when steps
// stop. Before any live step it is the newest step's place as of when it was read. The browser's time of day is not used.

const SERVER = "";  // the page program's address; here the page and it are one
const CONSOLE = "/mock/console.json", REWARDS = "/mock/rewards.json";  // the mock-up's, no contract

const STEP = 50e3, MINUTE = 60e6;
const LATE = 250e3;          // the newest step may be this old before its absence is drawn
const DB_SPAN = 60;          // a level's row spans this many dB, its threshold in the middle
const MOVE_S = 1, FAR_S = 30;  // Earlier and Later, and the larger step beside each
const ANSWER_MS = 4000;      // looking back gives up after this
const ROW = 19, GROUP = 5, MOST_ROWS = 16;
const COLOR = {calm: "#133427", drowsy: "#452d81", restless: "#e6a646", not_drinking: "#67b2ea", looking_away: "#6f809a"};
const NAME = {calm: "Calm", drowsy: "Drowsy", restless: "Restless", not_drinking: "Not drinking", looking_away: "Looking away",
  not_measured: "Not measured"};
const ORDER = ["drowsy", "restless", "not_drinking", "looking_away"];
const JUDGED = ["drowsy", "restless", "looking_away"];  // a step's three states, in its order
const PAPER = "#faf8f3", AMBER = "#e6a646", AMBER_SOFT = "#382a12", SLATE = "#6f809a", GROUND = "#0b111d", TEAL = "#12a5a1",
  SKY = "#67b2ea", QUIET = "#55606f";
const OFF = 0, ON = 1, UNKNOWN = 2, NO_DATA = 8, LEARNING = 9;
const NO_ANSWER = 90, NO_LAB_TIME = 91;  // the page's own whys, of what wl-xcon knows: numbers no message will use
const WHY = {1: "no picture from the camera", 2: "the lamp is not right", 3: "the model is missing", 4: "no sound input",
  5: "not calibrated", 6: "not set up", 7: "points unsure", 8: "no data", 9: "learning its usual",
  10: "hidden by the stereoscope", 11: "too rough", [NO_ANSWER]: "no answer from wl-xcon", [NO_LAB_TIME]: "lab time unknown"};
const LINKS = [["hand", "wrist"], ["wrist", "elbow"], ["elbow", "shoulder"], ["shoulder", "hip"], ["hip", "foot"]]
  .flatMap(([a, b]) => ["_l", "_r"].map((s) => [a + s, b + s])).concat([["shoulder_l", "shoulder_r"], ["hip_l", "hip_r"]]);

const $ = (id) => document.getElementById(id);
const make = (tag, className, text) => {
  const made = document.createElement(tag);
  if (className) made.className = className;
  if (text !== undefined) made.textContent = text;
  return made;
};
const say = (node, text) => { if (node.textContent !== text) node.textContent = text; };
const last = (list) => list[list.length - 1];

// ---- What is known ----------------------------------------------------------------------------------------------------

let page = null;         // /table's answer, once there is a table
let steps = new Map();   // number -> step, a little more than the last minute
let newest = null, newestAt = 0;  // the newest step, and when it came (performance.now)
let runs = [];           // the whole session as this page saw it: {from, to, on: [states], why: [3 whys]}, axis time
let basis = null;        // lab time less axis time
let ahead = null;        // axis time less this browser's steady clock, from the live steps
let told = null, toldAt = -1e9;        // wl-xcon's made-up answer, and when it came
let rewards = null, rewardsAt = -1e9;
let back = null;         // looking back: {at (axis), until (this browser's clock, ms)}

const gapUs = () => page.gap_s * 1e6;
const fresh = (at) => performance.now() - at < 3500;
const toLab = (at) => basis === null ? null : at + basis;
const labKnown = () => newest !== null && newest.lab_us !== 0;

/** The present, axis time; null while nothing says where it is. */
function present() {
  if (ahead !== null) return performance.now() * 1000 + ahead;
  // Until a live step comes nothing says that the minute it was given is now: the silence is taken as reached already.
  if (newest !== null && basis !== null) return (newest.step + 1) * STEP + gapUs() + (performance.now() - newestAt) * 1000;
  return null;  // only old steps, of an unknown time
}

function forget(everything) {
  steps = new Map();
  if (everything) {
    newest = null; runs = []; basis = null; ahead = null;
    if (back) goLive();
    for (const camera of cameras) camera.clear();
  }
}

function takeTable(answer) {
  if (!answer.table) return;
  const same = page && page.table.table_id === answer.table.table_id;
  const run = page && page.table.run === answer.table.run;
  page = answer;
  if (same) return;
  forget(!run);
  layRows();
  layCameras();
  fetchSteps();
  ask();
}

function keep(step) {
  steps.set(step.step, step);
  if (newest === null || step.step >= newest.step) {
    if (newest === null || step.step > newest.step) newestAt = performance.now();  // reading it again does not make it new
    newest = step;
    if (step.lab_us) basis = step.lab_us - step.step * STEP;
  }
}

/** One step after the others: into the record of the session, with what is missing before it. */
function record(step) {
  const from = step.step * STEP, before = last(runs);
  if (before && from < before.to) return;
  if (before && from > before.to) push({from: before.to, to: from, on: [], why: [NO_DATA, NO_DATA, NO_DATA]});
  push({from, to: from + STEP, on: JUDGED.filter((_, i) => step.states[i].state === ON),
    why: step.states.map((s) => s.state === UNKNOWN ? s.why : 0)});
}

function push(run) {
  const before = last(runs);
  if (before && before.to === run.from && String(before.on) === String(run.on) && String(before.why) === String(run.why)) before.to = run.to;
  else runs.push(run);
}

function takeLive(step) {
  if (!page || step.table_id !== page.table.table_id) return;
  keep(step);
  record(step);
  // The least delayed step tells the present best; 100 ppm of give, for two clocks that do not run alike.
  const seen = (step.step + 1) * STEP - performance.now() * 1000;
  ahead = ahead === null ? seen : Math.max(seen, ahead - STEP * 1e-4);
  const oldest = newest.step - (MINUTE + 5e6) / STEP;
  for (const number of steps.keys()) { if (number >= oldest) break; steps.delete(number); }
}

/** The last minute as the page program holds it; steps that came meanwhile stay. */
async function fetchSteps() {
  let held;
  try { held = await (await fetch(SERVER + "/steps")).json(); } catch { return; }
  held = held.filter((s) => page && s.table_id === page.table.table_id);
  if (!held.length) return;
  for (const step of held) if (!steps.has(step.step)) keep(step);
  steps = new Map([...steps].sort((a, b) => a[0] - b[0]));
  const from = held[0].step * STEP;
  runs = runs.filter((r) => r.from < from);
  if (runs.length) last(runs).to = Math.min(last(runs).to, from);
  for (const step of steps.values()) if (step.step >= held[0].step) record(step);
}

function listen() {
  const live = new EventSource(SERVER + "/live");
  live.onopen = fetchSteps;
  live.addEventListener("table", (e) => takeTable(JSON.parse(e.data)));
  live.addEventListener("step", (e) => takeLive(JSON.parse(e.data)));
  live.addEventListener("picture", (e) => { const n = JSON.parse(e.data); if (cameras[n.slot]) cameras[n.slot].hear(n); });
  live.onerror = () => { if (live.readyState === EventSource.CLOSED) { live.close(); setTimeout(listen, 1000); } };
}

/** What wl-xcon knows. Its own page has this already; the mock-up asks once a second. */
async function ask() {
  const get = async (path) => { const got = await fetch(path); if (!got.ok) throw new Error(path); return got.json(); };
  try { told = await get(CONSOLE); toldAt = performance.now(); } catch { /* it goes stale, and the page says so */ }
  try { rewards = (await get(REWARDS)).rewards; rewardsAt = performance.now(); } catch { /* the same */ }
}

// ---- The state, combined ----------------------------------------------------------------------------------------------

/** Until when, in axis time, wl-xcon's answer says anything: for ever while it is fresh, else until it came. */
const toldUntil = (now) => !told || basis === null ? -Infinity : fresh(toldAt) ? Infinity : now - (performance.now() - toldAt) * 1000;

/** Its spans, up to there. One without an end still goes on. */
const spans = (list, until) => basis === null || !list ? [] : list.map((s) => ({from: s.from_us - basis,
  to: Math.min(s.to_us === null ? Infinity : s.to_us - basis, until)})).filter((s) => s.from < s.to);
const eyesOf = (now) => {
  const eyes = told && told.eyes || {}, until = toldUntil(now);
  return {judging: spans(eyes.judging, until), drowsy: spans(eyes.drowsy, until)};
};
const within = (list, at) => list.some((s) => s.from <= at && at < s.to);
/** Why "not drinking" is not known at `at`, or 0. */
const dryWhy = (at, now) => basis === null ? NO_LAB_TIME : at < toldUntil(now) && told.not_drinking ? 0 : NO_ANSWER;
/** Looking away is not set up yet, and says so in words; any other reason leaves the state unknown. */
const awayWhy = (why) => why === 5 || why === 6 ? 0 : why;

/** The session until `now` as stretches {from, to, key, why}: `key` the states that hold joined by "+", "calm" or
 *  "not_measured"; `why` those of the four states, 0 where known. Nothing is calm while one of them is not known.
 *  wl-xcon's work, done here for the mock-up. */
function combined(now) {
  const raw = [];
  if (told && told.before && basis !== null) {
    let at = told.session_start_us - basis;
    const until = Math.min(told.before_to_us - basis, runs.length ? runs[0].from : now);
    for (const s of told.before) {
      const from = Math.max(s.from_us - basis, at), to = Math.min(s.to_us - basis, until);
      if (from >= until) break;
      if (from > at) raw.push({from: at, to: from, on: [], why: [NO_DATA, NO_DATA, NO_DATA]});  // left out of its record
      if (to > from) raw.push({from, to, on: s.states, why: [0, 0, 0], told: true});
      at = Math.max(at, to);
    }
    if (at < until) raw.push({from: at, to: until, on: [], why: [NO_DATA, NO_DATA, NO_DATA]});
    if (runs.length && until < runs[0].from) raw.push({from: until, to: runs[0].from, on: [], why: [NO_DATA, NO_DATA, NO_DATA]});
  }
  raw.push(...runs);
  const end = raw.length ? last(raw).to : now - MINUTE;
  if (now - end > LATE) raw.push({from: end, to: now, on: [], why: [NO_DATA, NO_DATA, NO_DATA]});

  const until = toldUntil(now), dry = spans(told && told.not_drinking && told.not_drinking.spans, until), eyes = eyesOf(now);
  const pieces = [];
  const add = (from, to, key, why) => {
    const before = last(pieces);
    if (before && before.key === key && String(before.why) === String(why)) before.to = to; else pieces.push({from, to, key, why});
  };
  for (const run of raw) {
    if (run.told) { add(run.from, run.to, name(run.on) || "calm", [0, 0, 0, 0]); continue; }
    const down = run.why.every((w) => w === NO_DATA);  // our program was: "not drinking" rests on its licks
    const cuts = [run.from, run.to];
    for (const at of [until, ...[...dry, ...eyes.drowsy, ...eyes.judging].flatMap((s) => [s.from, s.to])]) if (at > run.from && at < run.to) cuts.push(at);
    cuts.sort((a, b) => a - b);
    for (let i = 0; i + 1 < cuts.length; ++i) {
      const at = cuts[i], on = [...run.on];
      if (!down && within(dry, at)) on.push("not_drinking");
      if (within(eyes.drowsy, at) && !on.includes("drowsy")) on.push("drowsy");
      const unknown = [within(eyes.judging, at) ? 0 : run.why[0], run.why[1], awayWhy(run.why[2]), down ? NO_DATA : dryWhy(at, now)];
      add(at, cuts[i + 1], name(on) || (unknown.some(Boolean) ? "not_measured" : "calm"), unknown);
    }
  }
  return settled(pieces, (p) => p.key === "not_measured", (p, before) => ({...p, key: before.key, short: true}));
}

const name = (on) => ORDER.filter((s) => on.includes(s)).join("+");

/** A run of gaps shorter than the setting is given to `calmly`; a longer one stays as it is, from its start. */
function settled(pieces, isGap, calmly) {
  const out = [];
  for (let i = 0; i < pieces.length;) {
    let j = i;
    while (j < pieces.length && isGap(pieces[j])) ++j;
    if (j === i) { out.push(pieces[i++]); continue; }
    const short = last(pieces.slice(i, j)).to - pieces[i].from < gapUs(), before = last(out);
    for (; i < j; ++i) out.push(short && before ? calmly(pieces[i], before) : pieces[i]);
  }
  const merged = [];
  for (const p of out) {
    if (merged.length && last(merged).key === p.key) last(merged).to = p.to; else merged.push({...p});
  }
  return merged;
}

/** A signal's last minute as stretches {from, to, key: "on" | "off" | "short" | "gap", why}. */
function signalRow(i, from, now) {
  const pieces = [];
  const add = (a, b, key, why) => {
    const before = last(pieces);
    const piece = before && before.key === key ? before : {from: a, key, why, lasted: new Map()};
    if (piece !== before) pieces.push(piece);
    piece.to = b;
    piece.lasted.set(why, (piece.lasted.get(why) || 0) + b - a);
    if (piece.lasted.get(why) > piece.lasted.get(piece.why)) piece.why = why;  // the reason that held longest
  };
  const first = Math.floor(from / STEP) - Math.ceil(gapUs() / STEP);  // so that a gap leaving at the left keeps its length
  for (let number = first; number * STEP < now; ++number) {
    const step = steps.get(number), at = number * STEP;
    if (!step) { if (newest && number > newest.step && now - (newest.step + 1) * STEP <= LATE) break; add(at, Math.min(at + STEP, now), "gap", NO_DATA); continue; }
    const [state, why] = step.signals[i];
    add(at, at + STEP, state === ON ? "on" : state === UNKNOWN ? "gap" : "off", why);
  }
  for (const p of pieces) if (p.key === "gap" && p.to - p.from < gapUs()) p.key = "short";
  return pieces.filter((p) => p.to > from);
}

// ---- Drawing ----------------------------------------------------------------------------------------------------------

function sized(canvas, height) {
  const width = canvas.clientWidth, dense = window.devicePixelRatio || 1;
  if (height !== undefined && canvas.style.height !== `${height}px`) canvas.style.height = `${height}px`;
  const high = height === undefined ? canvas.clientHeight : height;
  const w = Math.round(width * dense), h = Math.round(high * dense);
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  const c = canvas.getContext("2d");
  c.setTransform(dense, 0, 0, dense, 0, 0);
  c.clearRect(0, 0, width, high);
  return [c, width, high];
}

/** Dashed amber: not measured. */
function amber(c, x, y, w, h) {
  c.fillStyle = AMBER_SOFT;
  c.fillRect(x, y, w, h);
  c.strokeStyle = AMBER;
  c.lineWidth = 1;
  c.setLineDash([3, 2]);
  if (w > 2) c.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1); else { c.fillStyle = AMBER; c.fillRect(x, y, w, h); }
  c.setLineDash([]);
}

/** One stretch of a state strip: one color, or 45 degree stripes 7 px wide in the colors that hold. */
function stretch(c, key, x, y, w, h) {
  if (key === "not_measured") return amber(c, x, y, w, h);
  const held = key.split("+");
  c.save();
  c.beginPath();
  c.rect(x, y, w, h);
  c.clip();
  if (held.length === 1) { c.fillStyle = COLOR[key]; c.fillRect(x, y, w, h); }
  else {
    c.translate(x, y);
    c.rotate(Math.PI / 4);
    const far = (w + h) / Math.SQRT2;
    for (let k = 0; k * 7 < far; ++k) { c.fillStyle = COLOR[held[k % held.length]]; c.fillRect(k * 7, -w - h, 7, 2 * (w + h)); }
  }
  c.restore();
  if (held.includes("drowsy")) {
    c.strokeStyle = PAPER;
    c.lineWidth = 1;
    if (w > 3) c.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
  }
}

function strip(canvas, pieces, from, to) {
  const [c, width, height] = sized(canvas), y = 1, h = height - 2;
  const at = (t) => (t - from) / (to - from) * width;
  const place = (p) => {
    let a = Math.max(0, at(p.from)), b = Math.min(width, at(p.to));
    if (b - a < 2) { a = Math.round(Math.max(0, Math.min(a, width - 2))); b = a + 2; }  // nothing that held vanishes
    stretch(c, p.key, a, y, b - a, h);
  };
  const shown = pieces.filter((p) => p.to > from && p.from < to);
  shown.filter((p) => p.key === "calm").forEach(place);
  shown.filter((p) => p.key !== "calm").sort((p, q) => q.to - q.from - (p.to - p.from)).forEach(place);
  return [c, at, height];
}

function upright(c, x, height, color, width, dash) {
  if (width === 1) x = Math.floor(x) + 0.5;  // on one column of pixels, or it is a gray blur
  c.strokeStyle = color;
  c.lineWidth = width;
  c.setLineDash(dash);
  c.beginPath();
  c.moveTo(x, 0);
  c.lineTo(x, height);
  c.stroke();
  c.setLineDash([]);
}

let rowTops = [];
const signalStretches = [];
function drawRows(from, now) {
  const [c, width, height] = sized($("rows"), rowTops.length ? last(rowTops) + ROW : 0);
  const at = (t) => (t - from) / MINUTE * width;
  page.table.signals.forEach((signal, i) => {
    const top = rowTops[i], bar = top + ROW - 6, level = signal.line === "level";
    c.fillStyle = GROUND;
    c.fillRect(0, top + 1, width, ROW - 2);
    const pieces = signalStretches[i] = signalRow(i, from, now);
    for (const p of pieces) {
      const a = Math.max(0, at(p.from)), b = Math.min(width, at(p.to));
      if (p.key === "on") { c.fillStyle = TEAL; c.fillRect(a, bar, Math.max(2, b - a), 5); }
      else if (p.key === "gap") amber(c, a, bar, b - a, 5);
      else if (p.key === "short") {  // a break in the ground itself
        c.clearRect(a, top + 1, Math.max(3, b - a), ROW - 2);
        c.fillStyle = SLATE;
        for (let x = a + 0.5; x < Math.max(b - 1, a + 1); x += 5) c.fillRect(x, bar + 1.5, 2, 2);
      }
    }
    if (signal.line === "none") return;
    const room = ROW - 8, y = (value, threshold) => {
      const share = level ? 0.5 + (value - threshold) / DB_SPAN : value;
      return top + 2 + room * (1 - Math.max(0, Math.min(1, share)));
    };
    const trace = new Path2D(), dashes = new Path2D();
    let drawing = false, dashing = null;
    for (let number = Math.floor(from / STEP); number <= (newest ? newest.step : 0); ++number) {
      const step = steps.get(number), row = step && step.signals[i], x = Math.max(0, at((number + 0.5) * STEP));
      const limit = row ? row[3] : null, height = limit === null ? null : y(limit, limit);
      if (height !== dashing && height !== null) dashes.moveTo(x, height);
      if (height !== null) dashes.lineTo(x, height);
      dashing = height;
      if (!row || row[2] === null || (level && limit === null)) { drawing = false; continue; }
      if (drawing) trace.lineTo(x, y(row[2], limit)); else trace.moveTo(x, y(row[2], limit));
      drawing = true;
    }
    c.lineWidth = 1;
    c.strokeStyle = QUIET;
    c.setLineDash([2, 3]);
    c.stroke(dashes);
    c.setLineDash([]);
    c.strokeStyle = level ? SKY : PAPER;
    c.stroke(trace);
  });
  return [c, at, height];
}

const clock = (lab, tenths) => {
  if (!lab) return "";
  const d = new Date(lab / 1000), two = (n) => String(n).padStart(2, "0");
  return `${two(d.getHours())}:${two(d.getMinutes())}` + (tenths === undefined ? "" : `:${two(d.getSeconds())}`)
    + (tenths ? `.${Math.floor(d.getMilliseconds() / 100)}` : "");
};
const ago = (us) => {
  const s = Math.max(0, Math.round(us / 1e6));
  return s < 60 ? `${s} s ago` : `${Math.floor(s / 60)} min ${s % 60} s ago`;
};
const since = (lab) => lab ? `, since ${clock(lab, false)}` : "";

/** Every reward since a minute ago, as a place in it; none while a side's lab time is unknown. */
function rewardMarks(from, now) {
  if (!labKnown() || !fresh(rewardsAt) || !rewards || rewards.some((r) => !r.lab_us)) return [];
  return rewards.map((r) => r.lab_us - basis).filter((t) => t > from && t <= now);
}

function drawMarks(marks, from, width) {
  const box = $("marks");
  let used = 0, right = -100;
  for (const t of marks) {
    const x = Math.max(18, Math.min(width - 18, (t - from) / MINUTE * width));
    if (x - right < 44) continue;  // its line is drawn; the word would run into the one before
    right = x;
    const label = box.children[used] || box.appendChild(make("span", "", "reward"));
    label.style.left = `${x}px`;
    label.hidden = false;
    ++used;
  }
  for (; used < box.children.length; ++used) box.children[used].hidden = true;
}

let stateStretches = [], sessionStretches = [], shownFrom = 0, sessionFrom = 0, shownNow = 0;

function draw() {
  const now = present();
  const at = now === null ? 0 : now;
  const from = at - MINUTE;
  shownFrom = from; shownNow = at;
  const pieces = now === null ? [{from: from, to: at, key: "not_measured", why: [NO_DATA]}] : combined(now);
  sessionStretches = pieces;
  stateStretches = pieces.filter((p) => p.to > from);
  if (stateStretches.length && stateStretches[0].from > from) stateStretches.unshift({from, to: stateStretches[0].from, key: "not_measured", why: [NO_DATA]});
  sessionFrom = pieces.length ? pieces[0].from : from;
  strip($("session"), pieces, sessionFrom, at);
  const axis = $("session-axis").children;
  say(axis[0], basis === null ? "lab time unknown" : clock(toLab(sessionFrom)));
  say(axis[1], basis === null ? "" : clock(toLab((sessionFrom + at) / 2)));

  const [top, x, high] = strip($("state"), stateStretches, from, at);
  const [rows, , deep] = drawRows(from, at);
  const width = $("rows").clientWidth, marks = rewardMarks(from, at);
  for (const t of marks) { upright(top, x(t), high, PAPER, 1, [1, 2]); upright(rows, x(t), deep, PAPER, 1, [1, 2]); }
  drawMarks(marks, from, width);
  const line = back && back.at >= from ? x(back.at) : null;
  if (line !== null) { upright(top, line, high, PAPER, 2.5, []); upright(rows, line, deep, PAPER, 2.5, []); }
  sayAxis(line, width, at);
  sayStates(last(pieces), pieces, at);
  sayGaps();
  sayCameras(at);
}

function sayAxis(line, width, now) {
  const [start, middle, end, mark] = $("axis").children;
  mark.hidden = line === null;
  let x = -1000;
  if (line !== null) {
    say(mark, ago(now - back.at));
    const half = 32;
    x = Math.max(half, Math.min(width - half, line));
    mark.style.left = `${x}px`;
  }
  start.style.visibility = x < 115 ? "hidden" : "";
  if (x === -1000) start.style.visibility = "";
  middle.style.visibility = Math.abs(x - width / 2) < 62 ? "hidden" : "";
  end.style.visibility = width - x < 75 ? "hidden" : "";
}

// ---- Words ------------------------------------------------------------------------------------------------------------

function chips(box, key) {
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  box.replaceChildren(...key.split("+").map((s) => make("span", `chip ${s}`, NAME[s])));
}

/** `parts`, each [a name to stress or "", the words]. */
function phrases(box, parts) {
  const text = JSON.stringify(parts);
  if (box.dataset.said === text) return;
  box.dataset.said = text;
  box.replaceChildren(...parts.map(([strong, words]) => {
    const part = make("span");
    if (strong) part.append(make("b", "", strong), ` ${words}`); else part.append(words);
    return part;
  }));
  tighten();
}

/** Words of two lines take their room from the spaces around them, so that the cameras stay in the window. */
function tighten() {
  const panel = $("words").parentElement;
  panel.classList.remove("tight");
  panel.classList.toggle("tight", $("words").clientHeight > 20);
}
window.addEventListener("resize", tighten);

function restlessWords(sources) {
  const most = {};
  for (const {source, against, factor} of sources) {
    const kind = source === "shaking" ? "shaking" : "moving";
    most[kind] ??= {};
    if (factor !== null) most[kind][against] = Math.max(most[kind][against] || 0, factor);
  }
  const words = Object.entries(most).map(([kind, by]) => {
    const said = [];
    if (by.sessions) said.push(`${by.sessions.toFixed(1)} × its usual`);
    if (by.today) said.push(`${by.today.toFixed(1)} × the start of today`);
    return `${kind} ${said.join(", ") || "more than its usual"}`;
  });
  return words.join("; ") || "more than its usual";
}

/** The newest steps held, over the time a gap may last: what is said of them does not flicker with one step. */
function lately() {
  const held = [];
  for (let k = newest.step; k > newest.step - gapUs() / STEP; --k) if (steps.has(k)) held.push(steps.get(k));
  return held;
}

/** What one of the three is judged without, all of `lately`: "judged without body left (no picture from the camera)". */
function judgedWithout(i) {
  if (!newest || newest.states[i].state === UNKNOWN) return "";
  const by = new Map(), held = lately();
  for (const {source, why} of newest.states[i].out) {
    if (held.every((s) => s.states[i].out.some((o) => o.source === source))) by.set(why, [...(by.get(why) || []), source.replaceAll("_", " ")]);
  }
  const and = (names) => names.length < 2 ? names.join() : `${names.slice(0, -1).join(", ")} and ${last(names)}`;
  return by.size ? `judged without ${[...by].map(([why, names]) => `${and(names)} (${WHY[why]})`).join(", ")}` : "";
}

/** Restless as last judged, of `lately`. */
const lastJudged = () => lately().map((s) => s.states[1]).find((s) => s.usual.length);

/** From when its "today" counts, if that was after the session's first minute; else "". */
function todayFrom() {
  const from = (lastJudged() || {}).today_from_us, start = told && told.session_start_us;
  return from && start && from - start >= MINUTE ? `today counted from ${clock(from)}` : "";
}

/** Which usual restless is judged against. */
function usualWords() {
  const judged = lastJudged();
  if (!judged) return newest.states[1].why === LEARNING ? "learning" : "not in use";
  return !judged.usual.includes("past") ? "not enough history" : judged.usual.includes("today") ? "past days and today" : "past days";
}

/** Why one of the three has not been judged for longer than the setting: its why, or 0. */
function longUnknown(i, now) {
  if (!runs.length) return NO_DATA;
  let from = now, why = now - last(runs).to > LATE ? NO_DATA : 0;
  if (why) from = last(runs).to;
  for (let k = runs.length - 1; k >= 0 && runs[k].why[i]; --k) { from = runs[k].from; why = Math.min(why || 99, runs[k].why[i]); }
  return now - from >= gapUs() ? why : 0;
}

function sayStates(piece, pieces, now) {
  const key = piece ? piece.key : "not_measured", parts = [], held = key.split("+");
  chips($("chips"), key);
  chips($("side-chips"), key);
  const startOf = (state) => {  // when the page saw it begin
    let from = now;
    for (let k = pieces.length - 1; k >= 0 && pieces[k].key.split("+").includes(state); --k) from = pieces[k].from;
    return toLab(from);
  };
  const said = (i) => newest && newest.states[i].state === ON ? newest.states[i] : null;
  const without = (i) => { const words = judgedWithout(i); return words && `, ${words}`; };
  const silent = !newest || now - (newest.step + 1) * STEP >= gapUs();
  if (silent) parts.push(["", newest && basis !== null ? `Nothing received from the camera computer since ${clock(toLab((newest.step + 1) * STEP), false)}`
    : "Nothing received from the camera computer"]);
  if (held.includes("drowsy")) {
    const faces = said(0), eyes = within(eyesOf(now).drowsy, now);
    const by = [faces && "the face cameras", eyes && "the eye tracker"].filter(Boolean).join(" and ") || "the face cameras";
    parts.push(["Drowsy", `lids low, seen by ${by}${since(faces && faces.since_lab_us || startOf("drowsy"))}${without(0)}`]);
  }
  if (held.includes("restless")) {
    const state = said(1);
    parts.push(["Restless", `${state ? restlessWords(state.from) : "until a moment ago"}${since(state && state.since_lab_us || startOf("restless"))}${without(1)}`]);
  }
  if (held.includes("not_drinking")) parts.push(["Not drinking", `no licks after its rewards${since(startOf("not_drinking"))}`]);
  if (held.includes("looking_away")) parts.push(["Looking away", `head turned from the screen${since((said(2) || {}).since_lab_us || startOf("looking_away"))}${without(2)}`]);
  if (key === "calm") parts.push(["", "No state holds"]);
  if (!silent) {
    const eyesJudge = within(eyesOf(now).judging, now), from = told && told.not_drinking && told.not_drinking.judged_from_us;
    const dry = dryWhy(now, now), waiting = !dry && (!from || from > toLab(now)), off = [];
    const whys = JUDGED.map((_, i) => longUnknown(i, now));
    if (!whys[0] || eyesJudge) off.push("not drowsy");
    if (!whys[1]) off.push("not restless");
    if (!whys[2]) off.push("not looking away");
    // Something is not known, so "No state holds" cannot be said: what is known is.
    if (key === "not_measured" && off.length) parts.push(["", off.join(", ").replace(/^./, (c) => c.toUpperCase())]);
    JUDGED.forEach((state, i) => {
      const why = whys[i];
      if (!why && !held.includes(state) && judgedWithout(i)) parts.push([`${NAME[state]}:`, judgedWithout(i)]);
      if (why && !held.includes(state)) parts.push([`${NAME[state]}:`, i === 0 && eyesJudge ? `${WHY[why]}, judged by the eye tracker alone`
        : i === 2 && (why === 5 || why === 6) ? "not set up yet" : `not measured, ${WHY[why]}`]);
    });
    if (dry) parts.push(["Not drinking:", `not known, ${WHY[dry]}`]);
    if (waiting) parts.push(["Not drinking:", "no reward yet"]);
  }
  phrases($("words"), parts);

  // The numbers come from the camera program by wl-xcon: with either of them silent they are not known.
  const known = !silent && told && told.recording && fresh(toldAt) ? told.recording : null, warn = (node, text, bad) => { say(node, text); node.classList.toggle("warned", bad); };
  warn($("lost"), known ? `${known.pictures_lost_percent.toFixed(1)} %` : "not known", !known || known.pictures_lost_percent > 0);
  warn($("age"), silent ? newest && present() !== null ? ago(now - (newest.step + 1) * STEP).replace(" ago", " old") : "none" : known ? `${known.points_age_ms} ms old` : "not known", silent || !known);
  const all = page.table.cameras.length;
  warn($("recorded"), known ? known.cameras === all ? `all ${all} cameras` : `${known.cameras} of ${all} cameras` : "not known", !known || known.cameras !== all);
  $("recorded").classList.toggle("fine", Boolean(known) && known.cameras === all);
  const usual = silent ? "not known" : usualWords();
  warn($("usual"), usual, !usual.startsWith("past days"));
  const today = silent ? "" : todayFrom();
  say($("today-from"), today);
  $("today-from").hidden = !today;
  const own = told && fresh(toldAt) ? told.own_model : null;
  $("model").hidden = own === true;
  say($("model"), own === false ? "Not this animal’s own model" : "This animal’s own model: not known");
  warn($("hours"), known ? `${known.hours_left} h` : "not known", !known);
  warn($("files"), known ? String(known.files_waiting) : "not known", !known);
  page.signals.forEach((signal, i) => {
    const share = known && known.not_measured_percent ? known.not_measured_percent[signal.name] : undefined;
    const node = $("shares").children[i].lastChild;
    warn(node, share === undefined ? "not known" : `${share.toFixed(1)} %`, share === undefined || share >= 5);
  });
}

/** Why rows of the last minute are amber, in words: the signals of each reason together. */
function sayGaps() {
  const by = new Map(), parts = [];
  signalStretches.forEach((pieces, i) => {
    const gap = pieces.filter((p) => p.key === "gap").pop();
    if (gap) by.set(gap.why, [...(by.get(gap.why) || []), page.signals[i].label]);
  });
  if (!labKnown()) parts.push(["", "Lab time unknown: no reward lines"]);
  else if (!fresh(rewardsAt)) parts.push(["", "Rewards not known: no reward lines"]);
  else if (rewards.some((r) => !r.lab_us)) parts.push(["", "The rewards’ lab time unknown: no reward lines"]);
  for (const [why, labels] of [...by].sort((a, b) => b[1].length - a[1].length)) {
    const all = labels.length === page.signals.length && labels.length > 1;
    parts.push([all ? "All signals" : labels.length > 3 ? `${labels.slice(0, 2).join(", ")} and ${labels.length - 2} more` : labels.join(", "), WHY[why]]);
  }
  phrases($("gaps"), parts);
}

// ---- The cameras ------------------------------------------------------------------------------------------------------

const SVG = "http://www.w3.org/2000/svg";
/** The pictures there is room for, by slot: the first four. The front face camera (slot 4) gets its place with the head's row. */
const SHOWN = 4;
const cameras = [];
const title = (role) => { const text = role.replaceAll("_", " "); return text[0].toUpperCase() + text.slice(1); };

/** One place a camera's picture is shown, with its points on it. */
class View {
  constructor(slot, button) {
    const {role, keypoints} = page.table.cameras[slot];
    this.slot = slot;
    this.token = 0;
    this.box = make("div", "view");
    this.frame = make(button ? "button" : "div", "cam");
    this.image = make("img");
    this.image.alt = "";
    this.marks = document.createElementNS(SVG, "svg");
    this.nothing = make("div", "nothing");
    this.frame.append(this.image, this.marks, this.nothing);
    if (button) this.frame.setAttribute("aria-label", `${title(role)}: enlarge`);
    this.under = make("div", "under");
    this.time = make("span", "num");
    this.under.append(make("span", "", title(role)), this.time);
    this.box.append(this.frame, this.under);
    this.links = LINKS.filter((l) => l.every((n) => keypoints.includes(n))).map((l) => l.map((n) => keypoints.indexOf(n)));
    this.lines = this.links.map(() => this.marks.appendChild(document.createElementNS(SVG, "line")));
    this.dots = keypoints.map(() => this.marks.appendChild(document.createElementNS(SVG, "circle")));
    this.shape(role.startsWith("body") ? 200 : 320, role.startsWith("body") ? 320 : 200);
    this.none("No picture yet");
  }

  shape(width, height) {  // side by side at one height: each as wide as its pictures ask
    if (this.width === width && this.height === height) return;
    this.width = width; this.height = height;
    this.box.style.flex = `${width / height} 1 0`;
    this.frame.style.aspectRatio = `${width} / ${height}`;
    this.marks.setAttribute("viewBox", `0 0 ${width} ${height}`);
  }

  none(...lines) {
    ++this.token;
    this.image.hidden = this.marks.toggleAttribute("hidden", true);
    this.image.removeAttribute("src");
    this.nothing.hidden = false;
    const text = lines.join("\n");
    if (this.nothing.dataset.said !== text) { this.nothing.dataset.said = text; this.nothing.replaceChildren(...lines.map((l) => make("span", "", l))); }
    say(this.time, "");
  }

  /** The picture and its own points together, once it is ready; `past` puts its time under it. */
  show(blob, notice, past) {
    const token = ++this.token, url = URL.createObjectURL(blob), ready = new Image();
    ready.onload = ready.onerror = (e) => {
      if (token !== this.token || e.type === "error") { URL.revokeObjectURL(url); return; }
      this.shape(ready.naturalWidth, ready.naturalHeight);
      ready.alt = "";
      this.image.replaceWith(ready);
      this.image = ready;
      URL.revokeObjectURL(url);
      this.points(notice);
      this.marks.removeAttribute("hidden");
      this.nothing.hidden = true;
      say(this.time, past ? clock(notice.lab_us, true) : "");
    };
    ready.src = url;
  }

  points({keypoints, scale}) {
    const floors = page.table.cameras[this.slot].floors, at = [];
    keypoints.forEach(([x, y, likely], i) => {
      const dot = this.dots[i], floor = floors[i] ?? page.display_floor;
      if (!dot) return;
      const shown = x !== null && y !== null, sure = likely !== null && likely >= floor;
      dot.toggleAttribute("hidden", !shown);
      if (!shown) return;
      at[i] = sure ? [x * scale, y * scale] : null;
      dot.setAttribute("cx", x * scale);
      dot.setAttribute("cy", y * scale);
      dot.setAttribute("r", sure ? 4.4 : 5);
      dot.setAttribute("class", sure ? "" : "unsure");
    });
    this.links.forEach(([a, b], k) => {
      const line = this.lines[k], both = at[a] && at[b];
      line.toggleAttribute("hidden", !both);
      if (both) [["x1", at[a][0]], ["y1", at[a][1]], ["x2", at[b][0]], ["y2", at[b][1]]].forEach(([n, v]) => line.setAttribute(n, v));
    });
  }
}

/** One camera: its newest picture, and the views of it. While looking back only the side column's stays live. */
class Camera {
  constructor(slot) {
    this.slot = slot;
    this.main = new View(slot, true);
    this.main.frame.addEventListener("click", () => enlarge(slot));
    this.side = page.table.cameras[slot].role.startsWith("face") ? new View(slot, false) : null;
    this.big = null;
    this.clear();
  }

  clear() {
    this.next = this.latest = this.past = null;
    this.busy = false;
    this.heard = null;
    this.run = {};  // what is still on its way for the run before is not for this one
    for (const view of this.views(true)) view.none("No picture yet");
  }

  views(all) { return [...(back && !all ? [] : [this.main, this.big]), this.side].filter(Boolean); }

  hear(notice) { this.next = notice; if (!this.busy) this.fetch(); }

  async fetch() {  // one at a time: when the page falls behind, pictures get fewer
    const run = this.run;
    this.busy = true;
    while (this.next && run === this.run) {
      const notice = this.next;
      this.next = null;
      const blob = await picture(notice);
      if (run !== this.run) return;
      if (!blob) continue;
      this.latest = {blob, notice};
      this.heard = performance.now();
      this.lost = false;
      for (const view of this.views()) view.show(blob, notice, false);
    }
    if (run === this.run) this.busy = false;
  }

  /** A camera that stopped does not leave its last picture standing as live. */
  check() {
    if (this.heard === null || this.lost || performance.now() - this.heard < page.gap_s * 1000) return;
    this.lost = true;
    this.lostWords = ["No picture", ...(this.latest.notice.lab_us ? [`since ${clock(this.latest.notice.lab_us, false)}`] : [])];
    for (const view of this.views()) view.none(...this.lostWords);
  }

  /** {blob, notice}; null: none kept; undefined: no answer. With nothing given, it is still being looked for. */
  showPast(...found) {
    this.past = found.length ? {found: found[0]} : null;
    for (const view of [this.main, this.big].filter(Boolean)) this.pastIn(view);
  }

  pastIn(view) {
    if (!this.past) view.none("Looking");
    else if (this.past.found) view.show(this.past.found.blob, this.past.found.notice, true);
    else view.none(this.past.found === null ? "No pictures kept" : "No answer");
  }

  liveIn(view) {
    if (this.lost) view.none(...this.lostWords);
    else if (this.latest) view.show(this.latest.blob, this.latest.notice, false);
    else view.none("No picture yet");
  }
}

async function picture({slot, set}) {
  try { const got = await fetch(`${SERVER}/picture/${slot}/${set}.jpg`); return got.ok ? await got.blob() : null; } catch { return null; }
}

function layCameras() {
  if ($("big").open) $("big").close();
  cameras.splice(0, cameras.length, ...page.table.cameras.slice(0, SHOWN).map((_, slot) => new Camera(slot)));
  $("four").replaceChildren(...cameras.map((c) => c.main.box));
  $("faces").replaceChildren(...cameras.filter((c) => c.side).map((c) => c.side.box));
}

/** The pictures nearest to a lab time, one a camera, as Camera.showPast takes them. */
async function pastPictures(lab) {
  const signal = AbortSignal.timeout(ANSWER_MS);
  let found;
  try {
    const got = await fetch(`${SERVER}/past?lab_us=${Math.max(0, Math.round(lab))}`, {signal});
    if (!got.ok) return cameras.map(() => undefined);
    found = await got.json();
  } catch { return cameras.map(() => undefined); }
  return Promise.all(cameras.map(async (_, slot) => {
    const notice = found[slot];
    if (!notice) return null;
    try {
      const got = await fetch(`${SERVER}/picture/${slot}/${notice.set}.jpg`, {signal});
      return got.ok ? {blob: await got.blob(), notice} : got.status === 404 ? null : undefined;  // 404: it has just gone
    } catch { return undefined; }
  }));
}

let looking = 0;
async function lookBack(at) {
  if (!page) return;
  const now = present(), token = ++looking;
  // From live, the live pictures go at once: none may stand under "Not live".
  if (!back) for (const camera of cameras) camera.showPast();
  back = {at: Math.min(at, now === null ? at : now), until: performance.now() + page.live_after_s * 1000};
  $("cameras").classList.add("past");
  $("live-hint").hidden = true;
  $("back-row").hidden = false;
  sayCameras(now ?? back.at);
  const lab = toLab(back.at);
  const got = lab === null ? cameras.map(() => null) : await pastPictures(lab);  // of an unknown lab time none is kept
  if (token === looking && back) got.forEach((g, slot) => cameras[slot] && cameras[slot].showPast(g));
}

/** Earlier stops at what is kept. A click on the chart may ask for more, and is told that nothing is kept. */
const keptFrom = () => (present() ?? 0) - page.keep_s * 1e6;
const move = (seconds) => {
  const at = back.at + seconds * 1e6;
  lookBack(seconds < 0 ? Math.max(at, Math.min(back.at, keptFrom())) : at);
};

function goLive() {
  ++looking;
  for (const camera of cameras) for (const view of [camera.main, camera.big].filter(Boolean)) view.none("Going live");  // the past picture goes first
  back = null;
  for (const camera of cameras) { camera.past = null; for (const view of [camera.main, camera.big].filter(Boolean)) camera.liveIn(view); }
  $("cameras").classList.remove("past");
  $("live-hint").hidden = false;
  $("back-row").hidden = true;
  sayCameras(present() ?? 0);
}

function sayCameras(now) {
  const words = back ? ago(now - back.at) : "live";
  say($("cameras-title"), `Cameras, ${words}`);
  for (const id of ["earlier", "far-earlier"]) $(id).disabled = Boolean(back) && back.at <= keptFrom();
  const open = cameras.find((c) => c.big);
  if (open) say($("big-title"), `${title(page.table.cameras[open.slot].role)}, ${words}${back ? ", not live" : ""}`);
}

function enlarge(slot) {
  const camera = cameras[slot], view = camera.big = new View(slot, false);
  $("big-view").replaceChildren(view.box);
  view.box.style.width = `min(100%, calc(80vh * ${camera.main.width / camera.main.height}))`;
  if (back) camera.pastIn(view); else camera.liveIn(view);
  sayCameras(present() ?? 0);
  $("big").showModal();
}

// ---- The page ---------------------------------------------------------------------------------------------------------

function layRows() {
  rowTops = [];
  signalStretches.length = 0;
  let top = 0, group = page.signals.length ? page.signals[0].group : null;
  const labels = page.signals.map((signal) => {
    const label = make("div", "lab", signal.label);
    if (signal.group !== group) { top += GROUP; label.classList.add("apart"); group = signal.group; }
    rowTops.push(top);
    top += ROW;
    return label;
  });
  $("labels").replaceChildren(...labels);
  const many = page.signals.length > MOST_ROWS;
  $("scroll").classList.toggle("many", many);
  $("scroll").style.maxHeight = many ? `${rowTops[MOST_ROWS - 1] + ROW}px` : "";
  // A scroll bar with a width of its own narrows the rows: what stands over and under them keeps to the same width.
  $("minute").style.setProperty("--bar", `${$("scroll").offsetWidth - $("scroll").clientWidth}px`);
  $("shares").replaceChildren(...page.signals.map((signal) => {
    const row = make("div", "kv");
    row.append(make("span", "", signal.label), make("span", "num", "not known"));
    return row;
  }));
}

let mouse = null;  // where it points at a chart: what is under it moves on
function tip(event, words) {
  const box = $("tip");
  box.hidden = !words;
  if (!words) return;
  say(box, words);
  const {width, height} = box.getBoundingClientRect();
  box.style.left = `${Math.max(4, Math.min(event.clientX + 12, document.documentElement.clientWidth - width - 8))}px`;
  box.style.top = `${event.clientY + 16 + height > window.innerHeight ? event.clientY - height - 10 : event.clientY + 16}px`;
}

const times = (p) => basis === null ? "" : `, ${clock(toLab(p.from), false)} to ${p.to >= shownNow - LATE ? "now" : clock(toLab(p.to), false)}`;

function pointed(event) {
  const {canvas} = event, box = canvas.getBoundingClientRect(), share = (event.clientX - box.left) / box.width;
  const from = canvas.id === "session" ? sessionFrom : shownFrom, at = from + share * (shownNow - from);
  if (canvas.id !== "rows") {
    const slack = (shownNow - from) / box.width * 2;  // a stretch drawn wider than it lasted
    const list = canvas.id === "session" ? sessionStretches : stateStretches;
    const p = list.find((q) => q.key !== "calm" && q.from <= at && at < Math.max(q.to, q.from + slack)) || list.find((q) => q.from <= at && at < q.to);
    return p && p.key.split("+").map((s) => NAME[s]).join(" and ") + (p.key === "not_measured" ? `: ${WHY[Math.min(...p.why.filter(Boolean))]}` : "") + times(p);
  }
  const y = event.clientY - box.top, i = rowTops.findIndex((top) => y >= top && y < top + ROW);
  const p = i >= 0 && signalStretches[i] && signalStretches[i].find((q) => q.from <= at && at < q.to);
  return p && `${page.signals[i].label}: ${{on: "on", off: "off", short: `a short gap, ${WHY[p.why]}`, gap: `not measured, ${WHY[p.why]}`}[p.key]}${times(p)}`;
}

$("key").replaceChildren(...["calm", ...ORDER, "not_measured"].map((s) => {
  const entry = make("span");
  entry.append(make("i", `sw ${s}`), NAME[s]);
  return entry;
}));
for (const id of ["session", "state", "rows"]) {
  $(id).addEventListener("mousemove", (e) => {
    mouse = {canvas: e.currentTarget, clientX: e.clientX, clientY: e.clientY};
    tip(mouse, page && pointed(mouse));
  });
  $(id).addEventListener("mouseleave", () => { mouse = null; $("tip").hidden = true; });
}
for (const id of ["state", "rows"]) $(id).addEventListener("click", (e) => {
  const box = e.currentTarget.getBoundingClientRect();
  lookBack(shownFrom + (e.clientX - box.left) / box.width * MINUTE);
});
for (const [id, seconds] of [["far-earlier", -FAR_S], ["earlier", -MOVE_S], ["later", MOVE_S], ["far-later", FAR_S]]) {
  $(id).addEventListener("click", () => move(seconds));
}
$("to-live").addEventListener("click", goLive);
$("big-close").addEventListener("click", () => $("big").close());
$("big").addEventListener("close", () => { for (const camera of cameras) camera.big = null; $("big-view").replaceChildren(); });

chips($("chips"), "not_measured");
chips($("side-chips"), "not_measured");
say($("words"), "Nothing received from the camera computer");

let drawnAt = 0;
function tick(time) {
  requestAnimationFrame(tick);
  if (!page || time - drawnAt < 45) return;
  drawnAt = time;
  if (back && performance.now() >= back.until) goLive();
  for (const camera of cameras) camera.check();
  draw();
  if (mouse) tip(mouse, pointed(mouse));
}
requestAnimationFrame(tick);
listen();
ask();
setInterval(ask, 1000);
