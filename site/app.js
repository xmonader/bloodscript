const MAX_STEPS = 1_000_000;
const EXAMPLES = [
  ["rules", "Pricing rules"],
  ["json", "Text and JSON"],
  ["log", "Regex and dates"],
  ["closures", "Closures"],
  ["errors", "Catching errors"],
  ["copies", "Copies"],
  ["typo", "A typo"],
  ["loop", "Endless loop"],
];
const ATTACKS = [
  ["loop", "Loop forever", "Stops at the step limit"],
  ["memory", "Double a string until memory runs out", "Stops at the string size limit"],
  ["recursion", "Call itself without end", "Stops at the call depth limit"],
  ["catch", "Catch the limit and keep going", "Stops anyway: limits can't be caught"],
];
const $ = (s) => document.querySelector(s);
const source = $("#source"), paint = $("#paint"), output = $("#output"), stepsLabel = $("#steps"), runButton = $("#run");
const still = matchMedia("(prefers-reduced-motion: reduce)");

// Highlighting
const KEYWORDS = {
  bs: "let const fn if else while loop for in break continue return match try catch throw true false import as",
  blood: "let fn pub struct mut move needs fails if else return for in match provide true false",
};
const escape = (s) => s.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]);
function highlight(code, lang = "bs") {
  const words = new Set(KEYWORDS[lang].split(" "));
  const token = /(\/\/[^\n]*|\/\*(?:[^*/]|\*(?!\/)|\/(?!\*)|\/\*(?:[^*]|\*(?!\/))*\*\/)*(?:\*\/)?)|("(?:\\[\s\S]|[^"\\])*"?)|\b(\d[\w.]*?)(?=\.\.|[^\w.]|$)|([A-Za-z_]\w*)|([\s\S])/g;
  return code.replace(token, (all, comment, string, number, word) => {
    const kind = comment ? "c" : string ? "s" : number ? "n" : word && words.has(word) ? "k" : "";
    return kind ? `<span class="${kind}">${escape(all)}</span>` : escape(all);
  });
}
for (const el of document.querySelectorAll("code[data-lang]")) el.innerHTML = highlight(el.textContent, el.dataset.lang);

function repaint() {
  paint.innerHTML = highlight(source.value) + "\n";
  syncScroll();
}
function syncScroll() {
  paint.parentElement.scrollTop = source.scrollTop;
  paint.parentElement.scrollLeft = source.scrollLeft;
}

// The vessel: cells fill from the left with the steps a script used, on a log scale
const canvas = $("#cells"), ink = canvas.getContext("2d");
let cells = [], filled = 0, target = 0, frame = 0, width = 0, height = 0;
function random(seed) {
  return () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646;
}
const wall = (x) => Math.sin(x / 170) * height * 0.045 + Math.sin(x / 61) * height * 0.018;
function layout() {
  const box = canvas.getBoundingClientRect(), ratio = Math.min(devicePixelRatio || 1, 2);
  width = box.width; height = box.height;
  canvas.width = width * ratio; canvas.height = height * ratio;
  ink.setTransform(ratio, 0, 0, ratio, 0, 0);
  const next = random(41), size = height / 7.2, stepX = size * 1.55, stepY = size * 1.42;
  cells = [];
  for (let col = 0, x = -size; x < width + size; col++, x += stepX) {
    for (let y = height * 0.2 + (col % 2) * stepY * 0.45; y < height * 0.84; y += stepY) {
      const cx = x + (next() - 0.5) * size * 0.8;
      cells.push({
        x: cx, y: y + wall(cx) + (next() - 0.5) * size * 0.5,
        r: size * (0.8 + next() * 0.25), squash: 0.62 + next() * 0.36, turn: next() * Math.PI,
      });
    }
  }
  cells.sort((a, b) => a.x - b.x);
  draw();
}
function disc(c, amount) {
  ink.save();
  ink.translate(c.x, c.y);
  ink.rotate(c.turn);
  ink.scale(1, c.squash);
  const ring = (r, color) => { ink.beginPath(); ink.arc(0, 0, r, 0, 7); ink.fillStyle = color; ink.fill(); };
  if (amount <= 0) {
    ink.beginPath(); ink.arc(0, 0, c.r, 0, 7);
    ink.strokeStyle = "#e08ea9"; ink.lineWidth = 1.5; ink.stroke();
  } else {
    const grow = c.r * (0.6 + 0.4 * amount);
    ring(grow, "#930b30"); ring(grow * 0.92, "#c81c49"); ring(grow * 0.5, "#dc4a70"); ring(grow * 0.36, "#e9809b");
  }
  ink.restore();
}
function draw() {
  ink.clearRect(0, 0, width, height);
  const edge = (y0) => { for (let x = 0; x <= width + 12; x += 12) ink.lineTo(x, y0 + wall(x)); };
  ink.beginPath(); edge(height * 0.07);
  for (let x = width + 12; x >= -12; x -= 12) ink.lineTo(x, height * 0.93 + wall(x));
  ink.closePath(); ink.fillStyle = "#fbe1ea"; ink.fill();
  ink.save(); ink.clip();
  const reach = filled * (cells.length + 14);
  cells.forEach((c, i) => disc(c, Math.max(0, Math.min(1, (reach - i) / 14))));
  ink.restore();
  ink.strokeStyle = "#2c1550"; ink.lineWidth = 4;
  for (const y of [0.07, 0.93]) { ink.beginPath(); edge(height * y); ink.stroke(); }
}
function fillTo(share) {
  target = share;
  cancelAnimationFrame(frame);
  if (still.matches) { filled = target; draw(); return; }
  const from = filled, began = performance.now(), length = 900;
  const tick = (now) => {
    const t = Math.min(1, (now - began) / length);
    filled = from + (target - from) * (1 - (1 - t) ** 3);
    draw();
    if (t < 1) frame = requestAnimationFrame(tick);
  };
  frame = requestAnimationFrame(tick);
}
new ResizeObserver(layout).observe(canvas);

// Running scripts
let worker, job = 0, timer;
function show(...rows) {
  output.replaceChildren(...rows.filter(Boolean).map(([kind, text]) => {
    const p = document.createElement("p");
    p.className = kind; p.textContent = text;
    return p;
  }));
}
function settle() { clearTimeout(timer); runButton.disabled = false; }
function startWorker() {
  worker = new Worker("worker.js", { type: "module" });
  worker.onmessage = ({ data }) => { if (data.id === job) { settle(); data.failure ? broken(data.failure) : report(data.result); } };
  worker.onerror = () => { settle(); broken("the interpreter could not start"); };
}
function broken(reason) {
  show(["fault", `The playground stopped: ${reason}.`], ["hint", "Reload the page to try again. Your browser needs WebAssembly."]);
}
function report(r) {
  const lines = r.out.slice(0, 200).map((t) => ["line", t]);
  if (r.out.length > 200) lines.push(["hint", `${(r.out.length - 200).toLocaleString("en")} more lines not shown.`]);
  if (r.error !== undefined) {
    show(...lines, ["fault", `Line ${r.line}, column ${r.col}: ${r.error}`],
      r.hint && ["hint", `${r.hint[0].toUpperCase()}${r.hint.slice(1)}`],
      r.limit && ["hint", "The host program carries on. It gets this as an ordinary error."]);
  } else {
    show(...lines, r.value !== "" && ["value", r.value],
      !lines.length && r.value === "" && ["hint", "The script finished without a result. End it with a value, or call print."]);
  }
  stepsLabel.textContent = `${r.steps.toLocaleString("en")} of 1,000,000 steps`;
  fillTo(r.steps > 0 ? Math.min(1, Math.log10(r.steps + 1) / Math.log10(MAX_STEPS)) : 0);
}
function run() {
  if (!worker) startWorker();
  runButton.disabled = true;
  worker.postMessage({ id: ++job, source: source.value });
  clearTimeout(timer);
  timer = setTimeout(() => {
    worker.terminate(); worker = undefined; settle();
    broken("it took longer than 20 seconds");
  }, 20_000);
}

const loaded = new Map();
async function open(name) {
  for (const b of picker.children) b.setAttribute("aria-pressed", String(b.dataset.name === name));
  if (!loaded.has(name)) {
    const r = await fetch(`samples/${name}.bs`);
    if (!r.ok) return broken("the example could not be downloaded");
    loaded.set(name, await r.text());
  }
  source.value = loaded.get(name);
  source.scrollTop = source.scrollLeft = 0;
  repaint();
  run();
}
const picker = $(".picker");
for (const [name, label] of EXAMPLES) {
  const b = document.createElement("button");
  b.type = "button"; b.textContent = label; b.dataset.name = name;
  b.onclick = () => open(name);
  picker.append(b);
}
for (const [name, what, end] of ATTACKS) {
  const li = document.createElement("li"), b = document.createElement("b"), s = document.createElement("span"), go = document.createElement("button");
  b.textContent = what; s.textContent = end; go.type = "button"; go.textContent = "Run it";
  go.setAttribute("aria-label", `Run it: ${what}`);
  go.onclick = () => { $("#try").scrollIntoView(); open(name); };
  li.append(b, s, go);
  $(".attacks").append(li);
}
source.addEventListener("input", repaint);
source.addEventListener("scroll", syncScroll);
source.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); }
});
runButton.onclick = run;
for (const b of document.querySelectorAll(".install button")) {
  const code = b.parentElement.querySelector("code");
  b.onclick = async () => {
    try { await navigator.clipboard.writeText(code.textContent); b.textContent = "Copied commands"; }
    catch { getSelection().selectAllChildren(code); b.textContent = "Press Ctrl+C to copy"; }
    setTimeout(() => (b.textContent = "Copy commands"), 2000);
  };
}
open("rules");
