// Operator page. All text goes through textContent, so data can never become markup.

const $ = (id) => document.getElementById(id);
const FILTERS = [
  ["all", "All", () => true],
  ["review", "To review", (a) => a.review || (!a.held_back && !a.answer)],
  ["held", "Held back", (a) => a.held_back],
];

let state = null;
let selected = null;
let filter = "all";
let detail = null;
let showSince = false;
let busy = false;

// --- Small helpers ----------------------------------------------------------------------

function build(namespace, tag, attributes, children) {
  const node = namespace ? document.createElementNS(namespace, tag) : document.createElement(tag);
  for (const [key, value] of Object.entries(attributes ?? {})) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value === true) node.setAttribute(key, "");
    else if (value !== null && value !== undefined && value !== false) node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((child) => ![null, undefined, false].includes(child)));
  return node;
}
const el = (tag, attributes, ...children) => build(null, tag, attributes, children);
const svg = (tag, attributes, ...children) =>
  build("http://www.w3.org/2000/svg", tag, attributes, children);

const pad = (number) => String(number).padStart(2, "0");
const clockTime = (ms) => {
  const time = new Date(ms);
  return `${pad(time.getUTCHours())}:${pad(time.getUTCMinutes())}`;
};
const day = (ms) => new Date(ms).toISOString().slice(0, 10);
const when = (ms) => `${day(ms)} ${clockTime(ms)}`;
const stamp = (ms) => el("time", { datetime: new Date(ms).toISOString() }, when(ms));
const title = (id) => `Alert ${id + 1}`;
const plural = (count, one) => `${count} ${one}${count === 1 ? "" : "s"}`;
const number = (value, digits = 2) => (value === null ? "no data" : value.toFixed(digits));
const signed = (value, digits = 1) => (value > 0 ? "+" : "") + number(value, digits);
const label = (answer) => ({ normal: "normal", anomaly: "a fault" })[answer];

const caseLink = (id) =>
  el("button", { class: "link", type: "button", onclick: () => select(id) }, title(id).toLowerCase());

/** One name and one shape per situation, used in the list, the timeline and the detail. */
function status(alert) {
  if (alert.answer === "anomaly") {
    return ["anomaly", alert.held_back ? "Fault, recovered from held back" : "Fault"];
  }
  if (alert.answer === "normal") {
    return ["normal", alert.held_back ? "Held back, confirmed normal" : "Normal"];
  }
  if (alert.review) return ["review", "Held back, worth another look"];
  if (alert.held_back) return ["held", `Held back, looks like alert ${alert.case + 1}`];
  return ["new", "Needs an answer"];
}

function mark(kind, attributes) {
  const shape = {
    new: () => svg("circle", { cx: 9, cy: 9, r: 6 }),
    normal: () => svg("circle", { cx: 9, cy: 9, r: 5.5 }),
    held: () => svg("path", { d: "M4 9h10" }),
    anomaly: () => svg("path", { d: "M9 2 16.5 15.5h-15z" }),
    review: () => svg("path", { d: "M9 1.5 16.5 9 9 16.5 1.5 9z" }),
  }[kind]();
  shape.setAttribute("class", `mark-${kind}`);
  return svg("svg", { class: "mark", viewBox: "0 0 18 18", "aria-hidden": "true", ...attributes }, shape);
}

// --- Talking to the server ---------------------------------------------------------------

async function request(path, body) {
  const options = body && {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  let reply;
  try {
    reply = await fetch(path, options);
  } catch {
    throw new Error(
      "The tool is not responding. Start it again from the terminal and reload this page. " +
        "Answers already saved are kept.",
    );
  }
  const content = await reply.json().catch(() => null);
  if (!reply.ok) {
    const reason = typeof content?.detail === "string" ? content.detail : `error ${reply.status}`;
    throw new Error(`That did not work: ${reason}`);
  }
  return content;
}

/** Run one action at a time and explain what went wrong, if anything did. */
async function run(action) {
  if (busy) return;
  busy = true;
  try {
    await action();
    $("error").hidden = true;
  } catch (error) {
    $("error").textContent = error.message;
    $("error").hidden = false;
  } finally {
    busy = false;
  }
}

async function open(id) {
  detail = id === null ? null : await request(`/api/alerts/${id}`);
  selected = id;
  render();
}

const select = (id) => {
  if (id !== selected) say("");  // The last message was about another alert.
  return run(() => open(id));
};

const advance = () =>
  run(async () => {
    if (state.finished) return;
    const known = state.alerts.length;
    state = await request("/api/advance", {});
    const arrived = state.alerts[known];
    if (!arrived) {
      say("The recording ends here. No more alerts.");
      return render();
    }
    say(
      arrived.held_back
        ? `${title(arrived.id)} was held back. It looks like alert ${arrived.case + 1}, which you marked normal.`
        : `${title(arrived.id)} has arrived and needs an answer.`,
    );
    filter = "all";
    await open(arrived.id);
  });

const answer = (choice) =>
  run(async () => {
    const alert = detail?.alert;
    if (!alert || choice === (alert.answer ?? "withdrawn")) return;
    const flagged = state.alerts.filter((a) => a.review).length;
    state = await request(`/api/alerts/${selected}/answer`, { label: choice });
    const effect = {
      normal: "Similar alerts will be held back from now on.",
      anomaly: "Alerts closer to it than to a normal case will be shown.",
      withdrawn: "It does not count for later alerts.",
    }[detail.evidence.comparable ? choice : "withdrawn"];
    const newlyFlagged = state.alerts.filter((a) => a.review).length - flagged;
    const warning =
      newlyFlagged > 0 ? ` ${plural(newlyFlagged, "silenced alert")} may need another look.` : "";
    const what = choice === "withdrawn" ? "answer withdrawn" : `marked as ${label(choice)}`;
    say(`${title(alert.id)} ${what}. ${effect}${warning}`);
    await open(alert.id);
  });

const say = (text) => ($("notice").textContent = text);

// --- Page --------------------------------------------------------------------------------

function render() {
  const focused = document.activeElement?.dataset?.focus;
  document.title = `${state.source.synthetic ? "Synthetic demo" : "Operator memory"} · ESA-ADB Audit`;
  $("source").textContent = state.source.synthetic
    ? `${state.source.name}: not from a real satellite`
    : state.source.name;
  $("source").className = state.source.synthetic ? "synthetic" : "";
  $("clock").textContent = when(state.clock);
  $("clock").dateTime = new Date(state.clock).toISOString();
  $("advance").disabled = state.finished;
  $("advance").firstChild.textContent = state.finished ? "End of recording " : "Next alert ";
  $("attribution").textContent = state.source.attribution;
  $("memory").textContent =
    `Memory: ${plural(state.cases.normal, "normal case")}, ${plural(state.cases.anomaly, "fault")}. ` +
    `Similarity limit: ${number(state.limit)}.`;
  renderFilters();
  renderList();
  renderTimeline();
  renderDetail();
  if (focused) document.querySelector(`[data-focus="${focused}"]`)?.focus();
}

const visible = () => state.alerts.filter(FILTERS.find(([key]) => key === filter)[2]).reverse();

function renderFilters() {
  $("filters").replaceChildren(
    ...FILTERS.map(([key, name, test]) =>
      el(
        "button",
        {
          type: "button",
          "aria-pressed": String(filter === key),
          "data-focus": `filter-${key}`,
          onclick: () => { filter = key; render(); },
        },
        `${name} ${state.alerts.filter(test).length}`,
      ),
    ),
  );
}

function renderList() {
  const empty = {
    all: "No alerts yet.",
    review: "Nothing is waiting for you.",
    held: "Nothing has been held back. Alerts appear here when they look like one you marked normal.",
  }[filter];
  const items = visible().map((alert) => {
    const [kind, text] = status(alert);
    return el(
      "li",
      null,
      el(
        "button",
        {
          type: "button",
          "aria-current": alert.id === selected ? "true" : null,
          "data-focus": `alert-${alert.id}`,
          onclick: () => select(alert.id),
        },
        mark(kind),
        el("b", null, title(alert.id)),
        stamp(alert.decided),
        el("span", { class: `status is-${kind}` }, text),
      ),
    );
  });
  $("alerts").replaceChildren(...(items.length ? items : [el("li", { class: "empty" }, empty)]));
  $("alerts").querySelector('[aria-current="true"]')?.scrollIntoView({ block: "nearest" });
}

/** The strip ends at the current time: what comes next is not known. */
function renderTimeline() {
  const width = $("timeline").clientWidth || 600;
  const right = width - 12;
  const span = Math.max(state.clock - state.start, 1);
  const x = (time) => 12 + ((time - state.start) / span) * (right - 12);
  const chart = svg(
    "svg",
    { viewBox: `0 0 ${width} 46`, height: 46 },
    svg("line", { class: "track", x1: 12, x2: right, y1: 14, y2: 14 }),
    svg("line", { class: "decision", x1: right, x2: right, y1: 4, y2: 24 }),
    svg("text", { class: "axis", x: 12, y: 40 }, day(state.start)),
    svg("text", { class: "axis strong", x: right, y: 40, "text-anchor": "end" }, "now"),
  );
  for (const alert of state.alerts) {
    const [kind, text] = status(alert);
    const icon = mark(kind, { x: x(alert.decided) - 9, y: 5, width: 18, height: 18 });
    icon.append(svg("title", null, `${title(alert.id)}: ${text}`));
    icon.addEventListener("click", () => select(alert.id));
    icon.style.cursor = "pointer";
    chart.append(icon);
  }
  $("timeline").replaceChildren(chart);
}

function renderDetail() {
  if (!detail) {
    $("detail").replaceChildren(
      el("h2", null, state.finished ? "No alerts in this recording" : "All quiet so far"),
      el(
        "p",
        null,
        state.finished
          ? "The detector found nothing unusual. Try a different period."
          : "Move time forward and the first alert will arrive. Then tell the tool whether it is normal.",
      ),
    );
    return;
  }
  const { alert } = detail;
  const [kind, text] = status(alert);
  $("detail").replaceChildren(
    ...[
      el(
        "div",
        { class: "title" },
        el("h2", null, title(alert.id)),
        el("p", { class: `is-${kind}` }, text),
        el("p", { class: "quiet" }, "Alarm began ", stamp(alert.began), ". Decided ", stamp(alert.decided), " UTC."),
      ),
      detail.guide && el("p", { class: "guide" }, el("b", null, "Demo guide. "), detail.guide),
      alert.review &&
        el(
          "p",
          { class: "flag" },
          el("b", null, "Worth another look. "),
          "With the answers you have given since, this alert would be shown. Check whether it was a fault.",
        ),
      answerButtons(alert),
      explanation(),
      detail.comparison ? comparisonCharts() : null,
      signalCharts(),
      channelTable(),
      answerLog(),
    ].filter(Boolean),
  );
}

function answerButtons(alert) {
  const button = (choice, text, key, className) =>
    el(
      "button",
      {
        type: "button",
        class: className,
        "aria-pressed": String(alert.answer === choice),
        "data-focus": `answer-${choice}`,
        onclick: () => answer(choice),
      },
      `${text} `,
      el("kbd", null, key),
    );
  return el(
    "div",
    { class: "answer", role: "group", "aria-label": "Your answer" },
    el("p", null, alert.held_back ? "Was it right to hold this back?" : "What is this?"),
    button("normal", alert.held_back ? "Yes, it is normal" : "Normal", "N"),
    button("anomaly", alert.held_back ? "No, it is a fault" : "Fault", "F", "fault"),
    alert.answer &&
      el("button", { type: "button", onclick: () => answer("withdrawn") }, "Withdraw ", el("kbd", null, "U")),
  );
}

// --- Why it was shown or held back -------------------------------------------------------

function explanation() {
  const { comparable, limit, normal, anomaly } = detail.evidence;
  const held = detail.alert.held_back;
  let reason;
  if (!comparable) {
    reason = ["Shown, because some telemetry is missing and it cannot be compared with past cases."];
  } else if (held) {
    reason = [
      "Held back, because it looks like ",
      caseLink(normal.id),
      ", which you had marked normal.",
      anomaly && " Every known fault is further away.",
    ];
  } else if (!normal) {
    reason = ["Shown, because you had not marked any alert as normal yet."];
  } else if (normal.distance > limit) {
    reason = ["Shown, because it does not look enough like anything you had marked normal."];
  } else {
    reason = ["Shown, because it is at least as close to ", caseLink(anomaly.id), ", a fault, as to a normal case."];
  }

  const rows = [["Closest normal case", normal], ["Closest fault", anomaly]].filter(([, found]) => found);
  const reach = Math.max(limit * 1.5, ...rows.map(([, found]) => found.distance)) * 1.05;
  const scale = (distance) => {
    const x = (value) => `${(value / reach) * 96 + 2}%`;
    return svg(
      "svg",
      { class: "scale", "aria-hidden": "true" },
      svg("line", { class: "track", x1: "2%", x2: "98%", y1: 12, y2: 12 }),
      svg("line", { class: "limit", x1: x(limit), x2: x(limit), y1: 1, y2: 23 }),
      svg("circle", { cx: x(distance), cy: 12, r: 5, fill: "var(--ink)" }),
    );
  };
  return el(
    "section",
    { class: "why" },
    el("h3", null, held ? "Why it was held back" : "Why it was shown"),
    el("p", null, ...reason),
    rows.length > 0 &&
      el(
        "table",
        null,
        el(
          "thead",
          null,
          el("tr", null, ...["Compared with", "Alert", "Distance", `Dashed line: limit ${number(limit)}`].map((h) => el("th", { scope: "col" }, h))),
        ),
        el(
          "tbody",
          null,
          ...rows.map(([name, found]) =>
            el(
              "tr",
              null,
              el("th", { scope: "row" }, name),
              el("td", null, caseLink(found.id)),
              el("td", null, number(found.distance)),
              el("td", null, scale(found.distance)),
            ),
          ),
        ),
      ),
  );
}

// --- Charts ------------------------------------------------------------------------------

const withUnit = (name, unit) => (unit ? `${name} (${unit})` : name);

function legend(...entries) {
  return el(
    "div",
    { class: "legend" },
    ...entries.map(([className, text]) =>
      el(
        "span",
        null,
        svg(
          "svg",
          { viewBox: "0 0 24 12", "aria-hidden": "true" },
          className === "alarm"
            ? svg("rect", { class: className, width: 24, height: 12 })
            : svg("line", { class: className, x1: 1, x2: 23, y1: 6, y2: 6 }),
        ),
        text,
      ),
    ),
  );
}

function comparisonCharts() {
  const { id, label: now, signals } = detail.comparison;
  const current = title(detail.alert.id);
  const differences = new Map(detail.channels.map((c) => [c.channel, c.distance]));
  const largest = Math.max(...detail.channels.map((c) => c.distance ?? 0));
  const charts = signals.map(({ channel, unit, current: here, past }) =>
    chart({
      name: withUnit(channel, unit),
      note: largest > 0 && differences.get(channel) === largest ? `Differs the most: ${number(largest)}` : "",
      series: [
        { name: title(id), className: "past", points: past },
        { name: current, className: "current", points: here },
      ],
      from: here[0]?.[0] ?? -6,
      to: 0.15,
      decision: 0,
      ticks: [-6, -5, -4, -3, -2, -1, 0].filter((h) => h >= (here[0]?.[0] ?? -6) - 0.1),
      formatX: (h) => (Math.abs(h) < 0.005 ? "decision" : `${Number(h.toFixed(1))} h`),
    }),
  );
  return el(
    "section",
    { class: "charts" },
    el(
      "header",
      null,
      el("h3", null, `Compared with ${title(id).toLowerCase()}`),
      legend(["line current", current], ["line past", `${title(id)} (${label(now) ?? "answer withdrawn"})`]),
    ),
    el("p", { class: "quiet" }, "Change from each alert's own baseline, in the hours before its decision."),
    ...charts,
  );
}

function signalCharts() {
  const { alert, signals } = detail;
  const received = signals.some((signal) => signal.since.length);
  const since = showSince && received;
  const charts = signals.map((signal) => {
    const last = signal.since.at(-1)?.[0];
    const from = signal.points[0]?.[0] ?? alert.began;
    const margin = (alert.decided - from) * 0.02;
    const hour = 3600000;
    const to = since && last ? last : alert.decided + margin;
    const step = to - from > 8 * hour ? 2 * hour : hour;
    const ticks = [];
    for (let t = Math.ceil(from / step) * step; t < to; t += step) ticks.push(t);
    return chart({
      name: withUnit(signal.channel, signal.unit),
      series: [
        { name: "Known at the decision", className: "current", points: signal.points },
        ...(since ? [{ name: "Received later", className: "since", points: signal.since }] : []),
      ],
      from,
      to,
      alarm: [alert.began, alert.decided],
      decision: alert.decided,
      later: since,
      ticks,
      formatX: clockTime,
    });
  });
  return el(
    "section",
    { class: "charts" },
    el(
      "header",
      null,
      el("h3", null, "Channels that changed the most"),
      legend(["alarm", "Alarm"], ["decision", "Decision"], ...(since ? [["line since", "Received later"]] : [])),
    ),
    received
      ? el(
          "label",
          null,
          el("input", {
            type: "checkbox",
            checked: showSince,
            "data-focus": "since",
            onchange: (event) => { showSince = event.target.checked; render(); },
          }),
          " Also show telemetry received after the decision",
        )
      : el("p", { class: "quiet" }, "Telemetry up to the decision. Nothing later has been received yet."),
    ...charts,
  );
}

function niceTicks(low, high) {
  const raw = (high - low) / 4;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].find((m) => m * power >= raw) * power;
  const ticks = [];
  for (let i = Math.ceil(low / step); i * step <= high; i++) ticks.push(i * step);
  return [ticks, Math.max(0, -Math.floor(Math.log10(step) + 1e-9))];
}

/** Draw one channel. Every chart keeps its own scale and shows exact values on hover. */
function chart({ name, note, series, from, to, alarm, decision, later, ticks, formatX }) {
  const box = el("div", { class: "chart" });
  const caption = el("div", { class: "caption" }, el("span", null, name), note && el("b", null, note));
  const values = series.flatMap((s) => s.points.map((point) => point[1]));
  if (!values.length) {
    box.append(caption, el("p", { class: "quiet" }, "No telemetry in this period."));
    return box;
  }
  let low = Math.min(...values);
  let high = Math.max(...values);
  const room = (high - low) * 0.08 || Math.abs(high) * 0.01 || 1;
  low -= room;
  high += room;
  const [levels, digits] = niceTicks(low, high);

  const draw = (width) => {
    const height = 150;
    const [left, right, top, bottom] = [58, width - 10, 8, height - 24];
    const x = (value) => left + ((value - from) / (to - from)) * (right - left);
    const y = (value) => bottom - ((value - low) / (high - low)) * (bottom - top);
    const path = (points) =>
      points.map(([a, b], i) => `${i ? "L" : "M"}${x(a).toFixed(1)} ${y(b).toFixed(1)}`).join("");
    const every = Math.ceil((ticks.length * 62) / (right - left));
    const cross = svg("line", { class: "cross", y1: top, y2: bottom, visibility: "hidden" });
    const picture = svg(
      "svg",
      { viewBox: `0 0 ${width} ${height}`, height, role: "img", "aria-label": `${name}. Values are in the table below.` },
      later && svg("rect", { class: "later", x: x(decision), y: top, width: right - x(decision), height: bottom - top }),
      alarm && svg("rect", { class: "alarm", x: x(alarm[0]), y: top, width: x(alarm[1]) - x(alarm[0]), height: bottom - top }),
      ...levels.flatMap((level) => [
        svg("line", { class: "grid", x1: left, x2: right, y1: y(level), y2: y(level) }),
        svg("text", { class: "axis", x: left - 8, y: y(level) + 4, "text-anchor": "end" }, level.toFixed(digits)),
      ]),
      ...ticks
        .filter((_, i) => (ticks.length - 1 - i) % every === 0)
        .map((tick) =>
          svg(
            "text",
            { class: "axis", x: Math.min(x(tick), right - 14), y: height - 6, "text-anchor": "middle" },
            formatX(tick),
          ),
        ),
      ...series.map((s) => svg("path", { class: `line ${s.className}`, d: path(s.points) })),
      svg("line", { class: "decision", x1: x(decision), x2: x(decision), y1: top, y2: bottom }),
      cross,
    );
    const tip = el("div", { class: "tip", hidden: true });
    picture.addEventListener("pointermove", (event) => {
      const place = event.clientX - picture.getBoundingClientRect().left;
      const wanted = from + ((place - left) / (right - left)) * (to - from);
      const found = series
        .map((s) => [s, nearest(s.points, wanted)])
        .filter(([, point]) => point && Math.abs(x(point[0]) - place) < 12);
      tip.hidden = !found.length;
      cross.setAttribute("visibility", found.length ? "visible" : "hidden");
      if (!found.length) return;
      const at = x(found[0][1][0]);
      cross.setAttribute("x1", at);
      cross.setAttribute("x2", at);
      tip.replaceChildren(
        el("div", null, formatX(found[0][1][0])),
        ...found.map(([s, point]) =>
          el("div", null, el("b", null, point[1].toFixed(digits + 1)), series.length > 1 ? ` ${s.name}` : ""),
        ),
      );
      tip.style.left = `${Math.max(0, Math.min(at + 10, width - tip.offsetWidth))}px`;
    });
    picture.addEventListener("pointerleave", () => {
      tip.hidden = true;
      cross.setAttribute("visibility", "hidden");
    });
    box.replaceChildren(caption, picture, tip);
  };
  new ResizeObserver(([entry]) => draw(Math.max(entry.contentRect.width, 200))).observe(box);
  return box;
}

function nearest(points, wanted) {
  let first = 0;
  let last = points.length - 1;
  while (first < last) {
    const middle = (first + last) >> 1;
    if (points[middle][0] < wanted) first = middle + 1;
    else last = middle;
  }
  const before = points[first - 1];
  return before && wanted - before[0] < points[first][0] - wanted ? before : points[first];
}

// --- Exact values and past answers -------------------------------------------------------

function channelTable() {
  const compared = detail.comparison !== null;
  const heads = ["Channel", "Mean change", "Peak change", "Spread"];
  if (compared) heads.push(`Distance from ${title(detail.comparison.id).toLowerCase()}`);
  return el(
    "details",
    null,
    el("summary", null, "What the memory compares, for every channel"),
    el(
      "p",
      { class: "quiet" },
      "The last hours before the decision against the day before. Changes are in standard deviations of the ",
      "training telemetry; spread is how many times more variable the signal became.",
    ),
    el(
      "div",
      { class: "scroll" },
      el(
        "table",
        null,
        el("thead", null, el("tr", null, ...heads.map((head) => el("th", { scope: "col" }, head)))),
        el(
          "tbody",
          null,
          ...detail.channels.map((row) =>
            el(
              "tr",
              null,
              el("th", { scope: "row" }, row.channel),
              el("td", null, signed(row.mean)),
              el("td", null, signed(row.peak)),
              el("td", null, row.spread === null ? "no data" : `×${number(row.spread, 1)}`),
              compared && el("td", null, number(row.distance)),
            ),
          ),
        ),
      ),
    ),
  );
}

function answerLog() {
  if (!detail.history.length) return null;
  const text = { normal: "Marked as normal", anomaly: "Marked as a fault", withdrawn: "Answer withdrawn" };
  return el(
    "section",
    null,
    el("h3", null, "Your answers"),
    el(
      "ol",
      { class: "log" },
      ...detail.history.map((entry) => el("li", null, `${text[entry.label]} at `, stamp(entry.clock), " mission time")),
    ),
  );
}

// --- Keyboard, help and start ------------------------------------------------------------

function move(step) {
  const ids = visible().map((alert) => alert.id);
  const next = ids[ids.indexOf(selected) + step];
  if (next !== undefined) select(next);
}

const KEYS = {
  ArrowRight: advance,
  ArrowUp: () => move(-1),
  ArrowDown: () => move(1),
  n: () => answer("normal"),
  f: () => answer("anomaly"),
  u: () => answer("withdrawn"),
  "?": () => $("help").showModal(),
};

document.addEventListener("keydown", (event) => {
  const typing = event.target.closest("input, select, textarea, dialog");
  if (typing || event.ctrlKey || event.metaKey || event.altKey || event.repeat) return;
  if (!$("keys-on").checked) return;
  const action = KEYS[event.key.length === 1 ? event.key.toLowerCase() : event.key];
  if (!action) return;
  event.preventDefault();
  action();
});

$("advance").addEventListener("click", advance);
$("help-open").addEventListener("click", () => $("help").showModal());
$("help-close").addEventListener("click", () => $("help").close());
$("restart").addEventListener("click", () =>
  run(async () => {
    const question = "Start over with an empty memory? You will have to answer the alerts again.";
    if (!state.source.synthetic && !confirm(question)) return;
    $("help").close();
    state = await request("/api/restart", {});
    say("Started over with an empty memory.");
    filter = "all";
    await open(null);
  }),
);

$("keys-on").checked = localStorage.getItem("keys") !== "off";
$("keys-on").addEventListener("change", (e) => localStorage.setItem("keys", e.target.checked ? "on" : "off"));
$("theme").value = localStorage.getItem("theme") ?? "light dark";
document.documentElement.style.colorScheme = $("theme").value;
$("theme").addEventListener("change", (event) => {
  localStorage.setItem("theme", event.target.value);
  document.documentElement.style.colorScheme = event.target.value;
});
new ResizeObserver(() => state && renderTimeline()).observe($("timeline"));

run(async () => {
  state = await request("/api/state");
  await open(state.alerts.at(-1)?.id ?? null);
});
