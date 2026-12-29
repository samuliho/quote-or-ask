import { flat, solid } from "./draw.js";
import { TEXT } from "./text.js";

const $ = (id) => document.getElementById(id);
const data = await (await fetch("data.json")).json();
const finnish = Object.fromEntries([...document.querySelectorAll("[data-t]")].map((e) => [e.dataset.t, e.textContent]));

const asked = new URLSearchParams(location.search);
let language = asked.get("lang") ?? (navigator.language?.startsWith("fi") ? "fi" : "en");
if (!TEXT[language]) language = "en";

const state = {
  process: "sheet_metal",
  example: data.examples[0],
  off: new Set(),
  answers: {},
  file: null, // the visitor's own: { name, data, process, shape }
  values: {},
};
let turn = 0; // only the newest request may change the page
let shown = "";

const t = (key) => TEXT[language][key] ?? finnish[key];
const say = (text) => text?.[language] ?? "";
const locale = () => (language === "fi" ? "fi-FI" : "en-IE");
const euros = (v) => v.toLocaleString(locale(), { style: "currency", currency: "EUR" });
const number = (v, digits = 1) => v.toLocaleString(locale(), { maximumFractionDigits: digits });
const own = () => state.process === "own";

function make(name, options = {}, ...children) {
  const { on, data: marks, ...rest } = options;
  const element = Object.assign(document.createElement(name), rest);
  for (const [event, handler] of Object.entries(on ?? {})) element.addEventListener(event, handler);
  Object.assign(element.dataset, marks);
  element.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
  return element;
}

const press = (button, on) => button.setAttribute("aria-pressed", String(on));

/* The request */

function letter() {
  const { example } = state;
  let count = 0;
  const value = (words) => {
    const i = count++;
    const button = make("button", {
      type: "button", className: "said", textContent: words, data: { value: i },
      on: { click: () => toggle(i) },
    });
    press(button, !state.off.has(i));
    return button;
  };
  const words = make("p", { className: "words" });
  let end = 0;
  const text = say(example.email);
  for (const match of text.matchAll(/\[([^\]]+)\]\((\w+)=([^)]+)\)/g)) {
    words.append(text.slice(end, match.index), value(match[1]));
    end = match.index + match[0].length;
  }
  words.append(text.slice(end));
  const changed = state.off.size || Object.keys(state.answers).length;
  $("letter").replaceChildren(
    make("h2", { textContent: say(example.subject) }),
    words,
    ...(example.drawing.length ? [titleblock(example.drawing, value)] : []),
    make("p", { className: "hint" },
      changed
        ? make("button", { type: "button", textContent: t("restore"), on: { click: () => choose(example) } })
        : t("hint")),
  );
}

function titleblock(rows, value) {
  const names = Object.fromEntries(data.form.sheet_metal.map((f) => [f.name, f.label]));
  return make("table", { className: "titleblock" },
    make("caption", { textContent: t("drawing") }),
    make("tbody", {}, ...rows.map((row) =>
      make("tr", {}, make("th", { scope: "row", textContent: say(names[row.field]) }), make("td", {}, value(row.shown))))));
}

function toggle(i) {
  if (!state.off.delete(i)) state.off.add(i);
  state.answers = {};
  letter();
  $("letter").querySelector(`[data-value="${i}"]`)?.focus();
  update();
}

function choose(example) {
  Object.assign(state, { example, off: new Set(), answers: {} });
  senders();
  letter();
  draw(example.shape, example.answers[""]);
  update();
}

function senders() {
  const here = data.examples.filter((e) => e.process === state.process);
  $("senders").replaceChildren(...here.map((example) => {
    const button = make("button", { type: "button", textContent: example.sender, on: { click: () => {
      choose(example);
      [...$("senders").children].find((b) => b.textContent === example.sender)?.focus();
    } } });
    press(button, example === state.example);
    return button;
  }));
}

/* The part */

function draw(shape, answer) {
  $("view").querySelector("canvas")?.release?.();
  const note = (text) => make("p", { textContent: text });
  if (!shape) {
    $("view").replaceChildren(note(own() && !state.file ? t("ownEmpty") : t("noDrawing")));
    $("measure").textContent = "";
    return;
  }
  const size = shape.size.map((v) => number(v)).join(" × ");
  let drawn = null;
  if (shape.kind === "flat") {
    drawn = flat(shape, (v) => number(v));
    const lengths = shape.curves.map((c) => c.reduce((sum, p, i) => (i ? sum + Math.hypot(p[0] - c[i - 1][0], p[1] - c[i - 1][1]) : 0), 0));
    const cut = lengths.reduce((a, b) => a + b, 0);
    $("measure").textContent = shape.closed ? t("flat")(number(cut, 0), shape.curves.length, shape.bends.length) : `${size} mm`;
  } else {
    drawn = shape.points && solid(shape, `${size} mm`);
    $("measure").textContent = drawn ? t("solid")(size) + (shape.open.length ? ` ${t("openEdges")}` : "") : `${size} mm`;
  }
  $("view").replaceChildren(drawn ?? note(t("noDrawing")));
}

/* The answer */

async function ask(body) {
  const response = await fetch("/api/price", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const answer = await response.json().catch(() => null);
  if (answer?.error) return { failed: say(answer.error) };
  if (!response.ok || !answer) throw new Error(String(response.status));
  return answer;
}

async function update() {
  const mine = ++turn;
  const off = [...state.off].sort((a, b) => a - b);
  let answer;
  if (own()) {
    if (!state.file) return wait();
    answer = () => ask({ process: state.file.process, name: state.file.name, data: state.file.data, values: state.values, answers: state.answers, draw: true });
  } else if (Object.keys(state.answers).length) {
    answer = () => ask({ example: state.example.id, off, answers: state.answers });
  } else {
    return show(state.example.answers[off.join(",")]);
  }
  $("answer").setAttribute("aria-busy", "true");
  try {
    const result = await answer();
    if (mine !== turn) return;
    if (own() && !result.failed) draw(result.shape);
    result.failed ? fail(result.failed) : show(result);
  } catch {
    if (mine === turn) fail(t("offline"));
  } finally {
    if (mine === turn) $("answer").removeAttribute("aria-busy");
  }
}

function sheet(kind, ...children) {
  const copy = make("div", { className: `copy ${kind}` }, ...children);
  if (kind !== shown && shown) copy.classList.add("fresh");
  shown = kind;
  $("answer").replaceChildren(copy);
}

function peek(kind, left = "", right = "") {
  $("peek").hidden = !kind;
  $("peek").className = `peek ${kind}`;
  $("peek").replaceChildren(make("span", { textContent: left }), make("span", { textContent: right }));
}

function wait() {
  sheet("wait", make("h2", { textContent: t("ownWait") }), make("p", { className: "why", textContent: t("ownWaitWhy") }));
  peek("");
}

function fail(text) {
  sheet("wait", make("h2", { textContent: text }));
  peek("");
}

function show(answer) {
  const { decision, price, problems } = answer;
  if (decision === "quote") {
    sheet("quote", ...quote(price));
    peek("quote", t("quote"), `${euros(price.unit)} ${t("each")}`);
    return;
  }
  const first = problems.filter((p) => p.asks === (decision === "ask"));
  const rest = problems.filter((p) => !first.includes(p));
  sheet(decision,
    make("h2", { textContent: t(decision) }),
    ...first.map(problem),
    decision === "refer" && make("p", { className: "aside", textContent: t("referWhy") }),
    ...(rest.length ? [make("h2", { className: "aside", textContent: t("ask") }), ...rest.map(problem)] : []),
  );
  peek(decision, t(decision));
}

function quote(p) {
  const row = (label, eur, basis, className = "") => make("tr", { className },
    make("td", {}, label, basis ? make("small", { textContent: basis }) : null),
    make("td", { textContent: euros(eur) }));
  // Lines are rounded for display, so the last ones carry what is left to reach the total.
  const costs = p.lines.reduce((sum, l) => sum + l.eur, 0);
  const markup = Math.round(costs * p.markup * 100) / 100;
  const left = Math.round((p.total - costs - markup) * 100) / 100;
  return [
    make("h2", { textContent: t("quote") }),
    make("p", { className: "figure" }, euros(p.unit), " ", make("small", { textContent: t("each") })),
    make("p", { className: "total", textContent: t("total")(number(p.quantity), euros(p.total)) }),
    make("table", { className: "lines" }, make("tbody", {},
      ...p.lines.map((l) => row(say(l.label), l.eur, say(l.basis))),
      row(t("markup")(number(p.markup * 100)), markup),
      left ? row(p.minimum ? t("minimum") : t("rounding"), left) : null,
      row(t("sum"), p.total, "", "sum"))),
    p.minimum
      ? make("p", { className: "aside", textContent: t("minimumWhy")(euros(p.minimum)) })
      : make("p", { className: "aside", textContent: t("range")(euros(p.range[0]), euros(p.range[1])) }),
    ...p.assumed.map((a) => make("p", { className: "aside", textContent: t("assumed")(say(a.label), a.value) })),
  ];
}

function problem(p) {
  if (!p.asks) return make("div", { className: "problem" }, make("p", { className: "question", textContent: say(p.reason) }));
  return make("div", { className: "problem" },
    make("p", { className: "question", textContent: say(p.question) }),
    make("p", { className: "why", textContent: say(p.reason) }),
    reply(p));
}

function reply(p) {
  const process = own() ? state.file.process : state.process;
  const field = data.form[process].find((f) => f.name === p.field);
  if (!field && !p.options) return make("p", { className: "why", textContent: t("fileWhy") });
  const answer = (value) => {
    state.answers = { ...state.answers, [p.field]: value };
    if (!own()) letter();
    update().then(() => $("bench").focus({ preventScroll: true }));
  };
  const options = p.options ?? field.choices;
  const unit = p.field === "thickness" ? " mm" : "";
  return make("div", { className: "reply" },
    make("p", { textContent: t("answerAs") }),
    options
      ? make("div", { className: "choices" }, ...options.map((o) =>
          make("button", { type: "button", textContent: o + unit, on: { click: () => answer(o) } })))
      : make("form", { on: { submit: (e) => { e.preventDefault(); answer(e.target.elements.value.value); } } },
          Object.assign(make("input", { name: "value", type: "number", min: 1, max: 100000, step: 1, required: true }), { ariaLabel: say(field.label) }),
          make("button", { className: "action", textContent: t("send") })));
}

/* The visitor's own file */

function form() {
  const process = state.file?.process ?? "sheet_metal";
  const mesh = state.file && !/\.dxf$/i.test(state.file.name);
  const field = (name, label, choices) => {
    const input = choices
      ? make("select", { name }, make("option", { value: "", textContent: t("choose") }), ...choices.map((c) => make("option", { value: c, textContent: c })))
      : make("input", name === "other" ? { name, maxLength: 120 } : { name, type: "number", min: 0, step: 1, inputMode: "numeric" });
    input.value = state.values[name] ?? "";
    return make("label", {}, label, input);
  };
  const file = make("input", { type: "file", accept: ".dxf,.stl,.3mf", on: { change: () => file.files[0] && take(file.files[0]) } });
  const drop = make("label", { className: "drop", on: {
    dragover: (e) => { e.preventDefault(); drop.classList.add("over"); },
    dragleave: () => drop.classList.remove("over"),
    drop: (e) => { e.preventDefault(); drop.classList.remove("over"); if (e.dataTransfer.files[0]) take(e.dataTransfer.files[0]); },
  } }, state.file?.name ?? t("drop"), file, make("span", { textContent: t("dropHint") }));
  const choice = mesh && make("select", { name: "process", on: { change: () => { keep(); state.file.process = choice.value; form(); } } },
    ...["fdm", "powder_bed"].map((p) => make("option", { value: p, textContent: t(p) })));
  if (choice) choice.value = process;
  $("own").replaceChildren(
    make("h2", { textContent: t("ownTitle") }),
    drop,
    ...(choice ? [make("label", {}, t("process"), choice)] : []),
    ...data.form[process].map((f) => field(f.name, f.name === "infill" ? t("infillHint") : say(f.label) + (f.name === "thickness" ? ", mm" : ""), f.choices)),
    field("other", t("other")),
    make("button", { className: "action", textContent: t("calculate") }),
    make("p", { className: "hint", textContent: t("private") }),
  );
}

function keep() {
  const entries = [...new FormData($("own"))].filter(([k, v]) => typeof v === "string" && v && k !== "process");
  state.values = Object.fromEntries(entries);
}

async function take(file) {
  keep();
  if (file.size > 3_000_000) return fail(t("tooLarge"));
  const text = await new Promise((done, failed) => {
    const reader = new FileReader();
    reader.onload = () => done(reader.result);
    reader.onerror = failed;
    reader.readAsDataURL(file);
  });
  const before = state.file?.process;
  const process = /\.dxf$/i.test(file.name) ? "sheet_metal" : before && before !== "sheet_metal" ? before : "fdm";
  state.file = { name: file.name, data: text.slice(text.indexOf(",") + 1), process };
  state.answers = {};
  form();
  update();
}

$("own").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.file) return fail(t("needFile"));
  keep();
  state.answers = {};
  const button = $("own").querySelector(".action");
  Object.assign(button, { disabled: true, textContent: t("calculating") });
  await update();
  Object.assign(button, { disabled: false, textContent: t("calculate") });
});

/* The page */

function open(process) {
  state.process = process;
  for (const button of document.querySelectorAll("[data-process]")) press(button, button.dataset.process === process);
  $("own").hidden = !own();
  $("letter").hidden = $("senders").hidden = own();
  if (own()) {
    state.answers = {};
    form();
    draw(null);
    update();
  } else {
    choose(data.examples.find((e) => e.process === process));
  }
}

function speak(next) {
  language = next;
  document.documentElement.lang = language;
  document.title = t("page");
  for (const element of document.querySelectorAll("[data-t]")) element.textContent = t(element.dataset.t);
  for (const element of document.querySelectorAll("[data-label]")) element.setAttribute("aria-label", t(element.dataset.label));
  for (const button of document.querySelectorAll("[data-language]")) press(button, button.dataset.language === language);
}

for (const button of document.querySelectorAll("[data-process]")) button.addEventListener("click", () => open(button.dataset.process));
for (const button of document.querySelectorAll("[data-language]")) {
  button.addEventListener("click", () => {
    if (own()) keep();
    speak(button.dataset.language);
    history.replaceState(null, "", `?lang=${language}`);
    if (own()) { form(); draw(null); update(); }
    else { senders(); letter(); draw(state.example.shape); update(); }
  });
}
speak(language);
open("sheet_metal");
