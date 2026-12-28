// Operator page. All text is inserted as DOM text nodes, so data can never become markup.

const $ = (id) => document.getElementById(id);

let texts = null;
let lang = "en";
let state = null;
let selected = null;
let filter = "all";
let detail = null;
let showSince = false;
let busy = false;
let tourActive = false;
let lastNotice = null;

// --- Internationalization ----------------------------------------------------------------

function pickInitialLang() {
  const saved = localStorage.getItem("lang");
  if (saved === "en" || saved === "es") return saved;
  return navigator.language?.toLowerCase().startsWith("es") ? "es" : "en";
}

function t(key, vars = {}) {
  const template = texts?.[lang]?.[key] ?? key;
  return template.replace(/\{(\w+)\}/g, (_, name) => String(vars[name] ?? ""));
}

/** Fill placeholders with text or DOM nodes without ever parsing markup. */
function tNodes(key, parts = {}) {
  const template = texts?.[lang]?.[key] ?? key;
  return template.split(/(\{\w+\})/).map((chunk) => {
    const match = chunk.match(/^\{(\w+)\}$/);
    return match ? (parts[match[1]] ?? "") : chunk;
  });
}

function tCount(base, count) {
  return t(`${base}_${count === 1 ? "one" : "other"}`, { count });
}

function applyStaticTexts() {
  document.documentElement.lang = lang;
  for (const node of document.querySelectorAll("[data-i18n]")) {
    node.textContent = t(node.dataset.i18n);
  }
  for (const node of document.querySelectorAll("[data-i18n-aria]")) {
    node.setAttribute("aria-label", t(node.dataset.i18nAria));
  }
  $("lang-es").setAttribute("aria-pressed", String(lang === "es"));
  $("lang-en").setAttribute("aria-pressed", String(lang === "en"));
}

function setLanguage(next) {
  if (next !== "en" && next !== "es") return;
  lang = next;
  localStorage.setItem("lang", lang);
  applyStaticTexts();
  if (state) render();
}

// --- Small DOM helpers -------------------------------------------------------------------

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

const pad = (value) => String(value).padStart(2, "0");
const clockTime = (ms) => {
  const time = new Date(ms);
  return `${pad(time.getUTCHours())}:${pad(time.getUTCMinutes())}`;
};
const day = (ms) => new Date(ms).toISOString().slice(0, 10);
const when = (ms) => `${day(ms)} ${clockTime(ms)}`;
const stamp = (ms) => el("time", { datetime: new Date(ms).toISOString() }, when(ms));
const alertTitle = (id) => t("alert_title", { n: id + 1 });
const alertTitleLower = (id) => t("alert_title_lower", { n: id + 1 });
const number = (value, digits = 2) => (value === null ? t("details_no_data") : value.toFixed(digits));
const signed = (value, digits = 1) =>
  value === null ? t("details_no_data") : (value > 0 ? "+" : "") + value.toFixed(digits);
const labelWord = (answer) =>
  ({ normal: t("label_normal"), anomaly: t("label_anomaly"), withdrawn: t("label_withdrawn") })[answer];

const caseLink = (id) =>
  el("button", { class: "link", type: "button", onclick: () => select(id) }, alertTitleLower(id));

function filtersForMode() {
  if (state.recommend) {
    return [
      ["all", t("filter_all"), () => true],
      ["review", t("filter_review"), (a) => !a.answer],
      ["would_hold", t("filter_would_hold"), (a) => a.would_hold],
    ];
  }
  return [
    ["all", t("filter_all"), () => true],
    ["review", t("filter_review"), (a) => a.review || (!a.held_back && !a.answer)],
    ["held", t("filter_held"), (a) => a.held_back],
  ];
}

/** One shape and one text status per alert state, never relying on color alone. */
function status(alert) {
  if (alert.answer === "anomaly") {
    if (alert.held_back) return ["anomaly", t("status_anomaly_held")];
    if (state.recommend && alert.would_hold) return ["anomaly", t("status_anomaly_would_hold")];
    return ["anomaly", t("status_anomaly")];
  }
  if (alert.answer === "normal") {
    if (alert.held_back) return ["normal", t("status_normal_held")];
    if (state.recommend && alert.would_hold) return ["normal", t("status_normal_would_hold")];
    return ["normal", t("status_normal")];
  }
  if (alert.review) return ["review", t("status_review")];
  if (alert.held_back) return ["held", t("status_held", { n: alert.case + 1 })];
  if (state.recommend && alert.would_hold) {
    return ["would", t("status_would_hold", { n: alert.case + 1 })];
  }
  return ["new", t("status_new")];
}

function mark(kind, attributes) {
  const shape = {
    new: () => svg("circle", { cx: 9, cy: 9, r: 6 }),
    normal: () => svg("circle", { cx: 9, cy: 9, r: 5.5 }),
    held: () => svg("path", { d: "M4 9h10" }),
    would: () => svg("rect", { x: 3.5, y: 3.5, width: 11, height: 11, rx: 2 }),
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
    throw new Error(t("err_offline"));
  }
  const content = await reply.json().catch(() => null);
  if (!reply.ok) {
    const reasonKey = {
      400: "err_bad_host",
      403: "err_origin",
      404: "err_not_arrived",
      409: "err_broken_chain",
      413: "err_too_large",
      415: "err_json_required",
      422: "err_invalid_request",
    }[reply.status];
    const reason = t(reasonKey ?? "err_http", { status: reply.status });
    throw new Error(t("err_request", { reason }));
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

function say(key, vars = {}, extraKey = null, extraVars = {}) {
  lastNotice = key ? { key, vars, extraKey, extraVars } : null;
  renderNotice();
}

function renderNotice() {
  if (!lastNotice) {
    $("notice").textContent = "";
    return;
  }
  const main = t(lastNotice.key, lastNotice.vars);
  const extra = lastNotice.extraKey ? t(lastNotice.extraKey, lastNotice.extraVars) : "";
  $("notice").textContent = main + extra;
}

async function open(id) {
  detail = id === null ? null : await request(`/api/alerts/${id}`);
  selected = id;
  render();
}

const select = (id) => {
  if (id !== selected) say(null);
  return run(() => open(id));
};

const advance = () =>
  run(async () => {
    if (state.finished) return;
    const known = state.alerts.length;
    state = await request("/api/advance", {});
    const arrived = state.alerts[known];
    if (!arrived) {
      say("notice_end");
      return render();
    }
    if (arrived.held_back) {
      say("notice_arrived_held", { n: arrived.id + 1, case: arrived.case + 1 });
    } else if (state.recommend && arrived.would_hold) {
      say("notice_arrived_rec_hold", { n: arrived.id + 1, case: arrived.case + 1 });
    } else {
      say("notice_arrived", { n: arrived.id + 1 });
    }
    filter = "all";
    await open(arrived.id);
  });

const answer = (choice) =>
  run(async () => {
    const alert = detail?.alert;
    if (!alert || choice === (alert.answer ?? "withdrawn")) return;
    const flaggedBefore = state.alerts.filter((a) => a.review).length;
    state = await request(`/api/alerts/${selected}/answer`, { label: choice });
    const newlyFlagged = state.alerts.filter((a) => a.review).length - flaggedBefore;
    let key;
    if (!detail.evidence.comparable && choice !== "withdrawn") {
      key = "notice_answered_uncomparable";
    } else if (choice === "withdrawn") {
      key = "notice_answered_withdrawn";
    } else if (choice === "normal") {
      key = state.recommend ? "notice_answered_normal_rec" : "notice_answered_normal";
    } else {
      key = state.recommend ? "notice_answered_anomaly_rec" : "notice_answered_anomaly";
    }
    const extraKey =
      newlyFlagged === 1 ? "notice_flagged_one" : newlyFlagged > 1 ? "notice_flagged_other" : null;
    say(key, { n: alert.id + 1 }, extraKey, { count: newlyFlagged });
    await open(alert.id);
  });

async function startGuidedTour() {
  await run(async () => {
    if (state.alerts.length > 0) {
      state = await request("/api/restart", {});
    }
    tourActive = true;
    filter = "all";
    state = await request("/api/advance", {});
    const first = state.alerts[0];
    if (first) {
      say("notice_arrived", { n: first.id + 1 });
      await open(first.id);
    } else {
      await open(null);
    }
  });
}

// --- Page rendering ----------------------------------------------------------------------

function render() {
  const focused = document.activeElement?.dataset?.focus;
  const hasAlerts = state.alerts.length > 0;
  const synthetic = state.source.synthetic;

  document.title = t(synthetic ? "page_title_demo" : "page_title");
  $("mode-badge").hidden = !state.recommend;
  $("source").textContent = synthetic
    ? t("source_demo")
    : state.source.name.includes("Mission1")
      ? t("source_mission1")
      : state.source.name;
  $("source").className = synthetic ? "synthetic" : "";

  $("clock-wrap").hidden = !hasAlerts;
  $("clock").textContent = when(state.clock);
  $("clock").dateTime = new Date(state.clock).toISOString();

  $("tour-btn").hidden = !synthetic || !hasAlerts || tourActive;
  $("advance").hidden = !hasAlerts;
  $("advance").disabled = state.finished;
  $("advance-label").textContent = t(state.finished ? "btn_end_recording" : "btn_next_alert");

  $("help-p1").textContent = t(state.recommend ? "help_p1_recommend" : "help_p1");
  $("help-p2").textContent = t(state.recommend ? "help_p2_recommend" : "help_p2");

  $("attribution").textContent = synthetic
    ? t("attribution_demo")
    : state.source.attribution.includes("10.5281/zenodo.15237121")
      ? t("attribution_mission1")
      : state.source.attribution;
  $("memory").textContent = t("memory_summary", {
    normals: tCount("normal_case", state.cases.normal),
    faults: tCount("fault_case", state.cases.anomaly),
  });

  renderNotice();
  renderTour();

  $("welcome").hidden = hasAlerts;
  $("workspace").hidden = !hasAlerts;
  $("history-bar").hidden = !hasAlerts;

  if (!hasAlerts) {
    renderWelcome();
  } else {
    renderFilters();
    renderList();
    renderTimeline();
    renderDetail();
  }
  if (focused) document.querySelector(`[data-focus="${focused}"]`)?.focus();
}

function renderWelcome() {
  if (state.finished) {
    $("welcome").replaceChildren(
      el("h2", null, t("welcome_empty_title")),
      el("p", null, t("welcome_empty_body")),
    );
    return;
  }
  const synthetic = state.source.synthetic;
  const rec = state.recommend;
  const sentences = rec
    ? [t("welcome_rec_s1"), t("welcome_rec_s2"), t("welcome_rec_s3"), t("welcome_rec_s4")]
    : [t("welcome_s1"), t("welcome_s2"), t("welcome_s3")];

  const actions = synthetic
    ? [
        el(
          "button",
          {
            type: "button",
            class: "accent",
            "data-focus": "welcome-tour",
            onclick: () => startGuidedTour(),
          },
          t("welcome_start_tour"),
        ),
        el(
          "button",
          {
            type: "button",
            "data-focus": "welcome-free",
            onclick: () => {
              tourActive = false;
              advance();
            },
          },
          t("welcome_start_free"),
        ),
      ]
    : [
        el(
          "button",
          {
            type: "button",
            class: "accent",
            "data-focus": "welcome-real",
            onclick: () => advance(),
          },
          t("welcome_start_real"),
        ),
      ];

  $("welcome").replaceChildren(
    el(
      "div",
      { class: "brand-row" },
      el("span", { class: "pill" }, t(synthetic ? "welcome_badge_demo" : "welcome_badge_real")),
      rec && el("span", { class: "pill pill-experimental" }, t("mode_recommend")),
    ),
    el("h2", null, t(rec ? "welcome_title_recommend" : "welcome_title")),
    el(
      "div",
      { class: "welcome-sentences" },
      ...sentences.map((line) => el("p", null, line)),
    ),
    el("div", { class: "welcome-actions" }, ...actions),
  );
}

// --- 1-minute guided demo tour -----------------------------------------------------------

const TOUR_EXPECTED = { 0: "normal", 2: "anomaly", 4: "anomaly", 5: "anomaly" };

function renderTour() {
  const region = $("tour-region");
  if (!tourActive || !state.source.synthetic || state.alerts.length === 0) {
    region.hidden = true;
    region.replaceChildren();
    return;
  }
  region.hidden = false;
  const total = 7;
  const step = Math.min(state.alerts.length, total);
  const currentId = step - 1;
  const current = state.alerts[currentId];
  const expected = TOUR_EXPECTED[currentId] ?? null;
  const rec = state.recommend;
  const completed = step === total;

  let textKey;
  let readyForNext = false;
  let offTrack = false;

  if (step === 1) {
    readyForNext = current.answer === "normal";
    offTrack = current.answer === "anomaly";
    textKey = readyForNext ? "tour_1_done" : "tour_1_ask";
  } else if (step === 2) {
    readyForNext = true;
    textKey = rec ? "tour_2_recommend" : "tour_2_silence";
  } else if (step === 3) {
    readyForNext = current.answer === "anomaly";
    offTrack = current.answer === "normal";
    textKey = readyForNext ? "tour_3_done" : "tour_3_ask";
  } else if (step === 4) {
    readyForNext = true;
    textKey = rec ? "tour_4_recommend" : "tour_4_silence";
  } else if (step === 5) {
    readyForNext = current.answer === "anomaly";
    offTrack = current.answer === "normal";
    textKey = readyForNext
      ? "tour_5_done"
      : rec
        ? "tour_5_recommend_ask"
        : "tour_5_silence_ask";
  } else if (step === 6) {
    readyForNext = current.answer === "anomaly";
    offTrack = current.answer === "normal";
    textKey = readyForNext ? "tour_6_done" : "tour_6_ask";
  } else {
    textKey = rec ? "tour_7_recommend" : "tour_7_silence";
  }

  const fill = el("div", { class: "tour-bar-fill" });
  fill.style.width = `${Math.round((step / total) * 100)}%`;

  const actions = [];
  if (selected !== currentId) {
    actions.push(
      el(
        "button",
        { type: "button", class: "accent", onclick: () => select(currentId) },
        t("tour_back_to_step", { n: currentId + 1 }),
      ),
    );
  } else if (readyForNext && !completed && !state.finished) {
    actions.push(
      el(
        "button",
        { type: "button", class: "accent", "data-focus": "tour-next", onclick: () => advance() },
        t("btn_next_alert"),
        el("kbd", null, "→"),
      ),
    );
  }
  if (completed) {
    actions.push(
      el(
        "button",
        { type: "button", class: "accent", onclick: () => startGuidedTour() },
        t("tour_repeat"),
      ),
      el(
        "button",
        {
          type: "button",
          onclick: () => {
            tourActive = false;
            render();
          },
        },
        t("tour_finish"),
      ),
    );
  } else {
    actions.push(
      el(
        "button",
        {
          type: "button",
          class: "tour-skip-btn",
          onclick: () => {
            tourActive = false;
            render();
            $("tour-btn").focus();
          },
        },
        t("tour_skip"),
      ),
    );
  }

  region.replaceChildren(
    el(
      "div",
      { class: "tour-card" },
      el(
        "div",
        { class: "tour-top" },
        el("span", { class: "tour-step" }, t("tour_badge", { step, total })),
        el("div", { class: "tour-bar", "aria-hidden": "true" }, fill),
        el("div", { class: "tour-actions" }, ...actions),
      ),
      el("p", { class: "tour-text" }, t(textKey)),
      completed && el("p", { class: "quiet tour-text" }, t("tour_done_body")),
      offTrack &&
        expected &&
        el(
          "p",
          { class: "tour-warn" },
          t("tour_off_track", { n: currentId + 1, expected: labelWord(expected) }),
        ),
    ),
  );
}

// --- Alert list and timeline -------------------------------------------------------------

function visible() {
  const filters = filtersForMode();
  const entry = filters.find(([key]) => key === filter) ?? filters[0];
  return state.alerts.filter(entry[2]).reverse();
}

function renderFilters() {
  const filters = filtersForMode();
  if (!filters.some(([key]) => key === filter)) filter = "all";
  $("filters").replaceChildren(
    ...filters.map(([key, name, test]) =>
      el(
        "button",
        {
          type: "button",
          "aria-pressed": String(filter === key),
          "data-focus": `filter-${key}`,
          onclick: () => {
            filter = key;
            render();
          },
        },
        `${name} (${state.alerts.filter(test).length})`,
      ),
    ),
  );
}

function renderList() {
  const emptyKey = {
    all: "empty_all",
    review: "empty_review",
    held: "empty_held",
    would_hold: "empty_would_hold",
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
        el("b", null, alertTitle(alert.id)),
        stamp(alert.decided),
        el("span", { class: `status is-${kind}` }, text),
      ),
    );
  });
  $("alerts").replaceChildren(
    ...(items.length ? items : [el("li", { class: "empty" }, t(emptyKey))]),
  );
  $("alerts").querySelector('[aria-current="true"]')?.scrollIntoView({ block: "nearest" });
}

/** The strip ends at the current time: what comes next is not known. */
function renderTimeline() {
  const width = $("timeline").clientWidth || 600;
  const right = width - 12;
  const span = Math.max(state.clock - state.start, 1);
  const x = (time) => 12 + ((time - state.start) / span) * (right - 12);
  const chartNode = svg(
    "svg",
    { viewBox: `0 0 ${width} 44`, height: 44 },
    svg("line", { class: "track", x1: 12, x2: right, y1: 14, y2: 14 }),
    svg("line", { class: "decision", x1: right, x2: right, y1: 4, y2: 24 }),
    svg("text", { class: "axis", x: 12, y: 38 }, day(state.start)),
    svg("text", { class: "axis strong", x: right, y: 38, "text-anchor": "end" }, t("timeline_now")),
  );
  for (const alert of state.alerts) {
    const [kind, text] = status(alert);
    const icon = mark(kind, { x: x(alert.decided) - 9, y: 5, width: 18, height: 18 });
    icon.append(svg("title", null, `${alertTitle(alert.id)}: ${text}`));
    icon.addEventListener("click", () => select(alert.id));
    icon.style.cursor = "pointer";
    chartNode.append(icon);
  }
  $("timeline").replaceChildren(chartNode);
}

// --- Selected alert: important things first, technical details collapsed -----------------

function demoNoteText(id) {
  if (state.source.synthetic && texts?.[lang]?.[`demo_note_${id}`]) {
    return t(`demo_note_${id}`);
  }
  return detail.guide;
}

function renderDetail() {
  if (!detail) {
    $("detail").replaceChildren();
    return;
  }
  const { alert } = detail;
  const [kind, text] = status(alert);
  const note = !tourActive ? demoNoteText(alert.id) : null;

  $("detail").replaceChildren(
    ...[
      el(
        "header",
        { class: "alert-head" },
        el("div", { class: "alert-title-row" }, mark(kind), el("h2", null, alertTitle(alert.id))),
        el("span", { class: "quiet mono" }, t("alert_decided_utc", { time: when(alert.decided) })),
        el("div", { class: "alert-meta" }, el("p", { class: `is-${kind}` }, text)),
      ),
      alert.review &&
        el(
          "p",
          { class: "flag" },
          el("b", null, `${t("flag_review_title")} `),
          t("flag_review_body"),
        ),
      note && el("p", { class: "guide" }, el("b", null, `${t("demo_note_prefix")} `), note),
      similarCaseSection(),
      answerButtons(alert),
      detail.comparison ? comparisonCharts() : null,
      detail.comparison ? rawSignalsDisclosure() : signalCharts(),
      technicalDetails(),
    ].filter(Boolean),
  );
}

/** Plain-language summary and side-by-side past case card, without technical numbers. */
function similarCaseSection() {
  const { alert, evidence, comparison } = detail;
  const { comparable, normal, anomaly } = evidence;
  let summaryNodes;

  if (!comparable) {
    summaryNodes = [t("plain_missing")];
  } else if (state.recommend) {
    if (alert.would_hold && comparison) {
      summaryNodes = tNodes("plain_rec_would_hold", { case: caseLink(comparison.id) });
    } else if (comparison && comparison.label_then === "anomaly") {
      summaryNodes = tNodes("plain_rec_fault", { case: caseLink(comparison.id) });
    } else if (comparison) {
      summaryNodes = tNodes("plain_rec_far", { case: caseLink(comparison.id) });
    } else {
      summaryNodes = [t("plain_rec_first")];
    }
  } else if (alert.held_back) {
    summaryNodes = tNodes(anomaly ? "plain_held_contrast" : "plain_held", {
      case: caseLink(normal.id),
    });
  } else if (!normal) {
    summaryNodes = [t("plain_first")];
  } else if (normal.distance > evidence.limit) {
    summaryNodes = [t("plain_shown_far")];
  } else {
    summaryNodes = tNodes("plain_shown_fault", { case: caseLink(anomaly.id) });
  }

  let sideBySide = null;
  if (comparison) {
    const [, currentStatus] = status(alert);
    const thenKey =
      comparison.label_then === "anomaly"
        ? "past_answered_then_anomaly"
        : "past_answered_then_normal";
    let changedNote = null;
    if (comparison.label === null) {
      changedNote = t("past_withdrawn_later");
    } else if (comparison.label !== comparison.label_then) {
      changedNote = t("past_changed_later", { label: labelWord(comparison.label) });
    }

    sideBySide = el(
      "div",
      { class: "side-by-side" },
      el(
        "div",
        { class: "case-tile" },
        el("span", { class: "case-tile-kicker" }, t("similar_card_current")),
        el("div", { class: "case-tile-main" }, el("span", null, alertTitle(alert.id)), stamp(alert.decided)),
        el("span", { class: "quiet" }, currentStatus),
      ),
      el(
        "div",
        { class: "case-tile" },
        el("span", { class: "case-tile-kicker" }, t("similar_card_past")),
        el(
          "div",
          { class: "case-tile-main" },
          el(
            "button",
            { class: "link", type: "button", onclick: () => select(comparison.id) },
            alertTitle(comparison.id),
          ),
          stamp(comparison.decided),
        ),
        el(
          "span",
          { class: comparison.label_then === "anomaly" ? "is-anomaly" : "is-normal" },
          t(thenKey),
        ),
        changedNote && el("span", { class: "quiet" }, changedNote),
      ),
    );
  }

  const badge = state.recommend
    ? el(
        "span",
        { class: alert.would_hold ? "pill pill-hold" : "pill pill-show" },
        t(alert.would_hold ? "badge_would_hold" : "badge_would_show"),
      )
    : null;

  return el(
    "section",
    { class: "match-box" },
    el("div", { class: "match-head" }, el("h3", null, t("similar_heading")), badge),
    el("p", { class: "match-summary" }, ...summaryNodes),
    sideBySide,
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
      text,
      el("kbd", null, key),
    );
  return el(
    "div",
    { class: "answer", role: "group", "aria-label": t("answer_group_label") },
    el("p", null, t(alert.held_back ? "ask_held" : "ask_default")),
    button("normal", t(alert.held_back ? "btn_normal_held" : "btn_normal"), "N", "normal-btn"),
    button("anomaly", t(alert.held_back ? "btn_fault_held" : "btn_fault"), "F", "fault-btn"),
    alert.answer &&
      el(
        "button",
        {
          type: "button",
          class: "withdraw-btn",
          "data-focus": "answer-withdrawn",
          onclick: () => answer("withdrawn"),
        },
        t("btn_withdraw"),
        el("kbd", null, "U"),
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
  const { id, label_then: thenLabel, signals } = detail.comparison;
  const current = alertTitle(detail.alert.id);
  const differences = new Map(detail.channels.map((c) => [c.channel, c.distance]));
  const largest = Math.max(...detail.channels.map((c) => c.distance ?? 0));
  const charts = signals.map(({ channel, unit, current: here, past }) =>
    chart({
      name: withUnit(channel, unit),
      note: largest > 0 && differences.get(channel) === largest ? t("chart_biggest_diff") : "",
      series: [
        { name: alertTitle(id), className: "past", points: past },
        { name: current, className: "current", points: here },
      ],
      from: here[0]?.[0] ?? -6,
      to: 0.15,
      decision: 0,
      ticks: [-6, -5, -4, -3, -2, -1, 0].filter((h) => h >= (here[0]?.[0] ?? -6) - 0.1),
      formatX: (h) =>
        Math.abs(h) < 0.005
          ? t("chart_decision_tick")
          : t("chart_hours_tick", { h: Number(h.toFixed(1)) }),
    }),
  );
  return el(
    "section",
    { class: "charts" },
    el(
      "header",
      null,
      el("h3", null, ...tNodes("chart_compare_title", { case: alertTitleLower(id) })),
      legend(
        ["line current", current],
        ["line past", t("chart_legend_past", { alert: alertTitle(id), answer: labelWord(thenLabel) })],
      ),
    ),
    el("p", { class: "quiet" }, t("chart_compare_sub")),
    ...charts,
  );
}

function signalCharts(embedded = false) {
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
    for (let tick = Math.ceil(from / step) * step; tick < to; tick += step) ticks.push(tick);
    return chart({
      name: withUnit(signal.channel, signal.unit),
      series: [
        { name: t("chart_legend_known"), className: "current", points: signal.points },
        ...(since ? [{ name: t("chart_legend_since"), className: "since", points: signal.since }] : []),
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
      !embedded && el("h3", null, t("chart_signals_title")),
      legend(
        ["alarm", t("chart_legend_alarm")],
        ["decision", t("chart_legend_decision")],
        ...(since ? [["line since", t("chart_legend_since")]] : []),
      ),
    ),
    received
      ? el(
          "label",
          { class: "since-toggle" },
          el("input", {
            type: "checkbox",
            checked: showSince,
            "data-focus": "since",
            onchange: (event) => {
              showSince = event.target.checked;
              render();
            },
          }),
          t("chart_show_since"),
        )
      : el("p", { class: "quiet" }, t("chart_up_to_decision")),
    ...charts,
  );
}

function rawSignalsDisclosure() {
  return el(
    "details",
    { class: "details-box" },
    el("summary", null, t("chart_raw_summary")),
    el("div", { class: "details-body" }, signalCharts(true)),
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
    box.append(caption, el("p", { class: "quiet" }, t("chart_no_data")));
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
    const [left, right, top, bottom] = [56, width - 10, 8, height - 24];
    const x = (value) => left + ((value - from) / (to - from)) * (right - left);
    const y = (value) => bottom - ((value - low) / (high - low)) * (bottom - top);
    const path = (points) =>
      points.map(([a, b], i) => `${i ? "L" : "M"}${x(a).toFixed(1)} ${y(b).toFixed(1)}`).join("");
    const every = Math.ceil((ticks.length * 64) / Math.max(right - left, 120));
    const cross = svg("line", { class: "cross", y1: top, y2: bottom, visibility: "hidden" });
    const picture = svg(
      "svg",
      {
        viewBox: `0 0 ${width} ${height}`,
        height,
        role: "img",
        "aria-label": t("chart_aria", { name }),
      },
      later &&
        svg("rect", {
          class: "later",
          x: x(decision),
          y: top,
          width: right - x(decision),
          height: bottom - top,
        }),
      alarm &&
        svg("rect", {
          class: "alarm",
          x: x(alarm[0]),
          y: top,
          width: x(alarm[1]) - x(alarm[0]),
          height: bottom - top,
        }),
      ...levels.flatMap((level) => [
        svg("line", { class: "grid", x1: left, x2: right, y1: y(level), y2: y(level) }),
        svg("text", { class: "axis", x: left - 8, y: y(level) + 4, "text-anchor": "end" }, level.toFixed(digits)),
      ]),
      ...ticks
        .filter((_, i) => (ticks.length - 1 - i) % every === 0)
        .map((tick) =>
          svg(
            "text",
            {
              class: "axis",
              x: Math.min(x(tick), right - 18),
              y: height - 6,
              "text-anchor": "middle",
            },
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

// --- Technical details: distance, limit, per-channel descriptor, history -----------------

function technicalDetails() {
  const { alert, evidence } = detail;
  const { limit, normal, anomaly } = evidence;
  const rows = [
    [t("details_closest_normal"), normal],
    [t("details_closest_fault"), anomaly],
  ].filter(([, found]) => found);

  const reach = Math.max(limit * 1.5, ...rows.map(([, found]) => found.distance)) * 1.05;
  const scale = (dist) => {
    const x = (value) => `${(value / reach) * 96 + 2}%`;
    return svg(
      "svg",
      { class: "scale", "aria-hidden": "true" },
      svg("line", { class: "track", x1: "2%", x2: "98%", y1: 12, y2: 12 }),
      svg("line", { class: "limit", x1: x(limit), x2: x(limit), y1: 1, y2: 23 }),
      svg("circle", { cx: x(dist), cy: 12, r: 5, fill: "var(--ink)" }),
    );
  };

  const distanceBlock =
    rows.length > 0
      ? el(
          "section",
          null,
          el("h4", null, t("details_distances_heading")),
          el(
            "div",
            { class: "scroll" },
            el(
              "table",
              null,
              el(
                "thead",
                null,
                el(
                  "tr",
                  null,
                  el("th", { scope: "col" }, t("details_col_compared")),
                  el("th", { scope: "col" }, t("details_col_alert")),
                  el("th", { scope: "col" }, t("details_col_distance")),
                  el("th", { scope: "col", class: "scale-col" }, t("details_col_scale", { limit: number(limit) })),
                ),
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
          ),
        )
      : null;

  const compared = detail.comparison !== null;
  const heads = [
    t("details_col_channel"),
    t("details_col_mean"),
    t("details_col_peak"),
    t("details_col_spread"),
  ];
  if (compared) {
    heads.push(t("details_col_chan_dist", { case: alertTitleLower(detail.comparison.id) }));
  }

  const channelsBlock = el(
    "section",
    null,
    el("h4", null, t("details_channels_heading")),
    el("p", { class: "quiet" }, t("details_channels_note")),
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
              el("th", { scope: "row", class: "mono" }, row.channel),
              el("td", null, signed(row.mean)),
              el("td", null, signed(row.peak)),
              el("td", null, row.spread === null ? t("details_no_data") : `×${number(row.spread, 1)}`),
              compared && el("td", null, number(row.distance)),
            ),
          ),
        ),
      ),
    ),
  );

  const historyBlock = detail.history.length
    ? el(
        "section",
        null,
        el("h4", null, t("details_history_heading")),
        el(
          "ol",
          { class: "log" },
          ...detail.history.map((entry) =>
            el("li", null, ...tNodes(`log_${entry.label}`, { time: stamp(entry.clock) })),
          ),
        ),
      )
    : null;

  return el(
    "details",
    { class: "details-box" },
    el("summary", null, t("details_summary")),
    el(
      "div",
      { class: "details-body" },
      el("p", { class: "quiet" }, ...tNodes("details_timing", { began: stamp(alert.began), decided: stamp(alert.decided) })),
      distanceBlock,
      channelsBlock,
      historyBlock,
    ),
  );
}

// --- Keyboard, controls and startup ------------------------------------------------------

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

$("lang-es").addEventListener("click", () => setLanguage("es"));
$("lang-en").addEventListener("click", () => setLanguage("en"));
$("tour-btn").addEventListener("click", () => startGuidedTour());
$("advance").addEventListener("click", advance);
$("help-open").addEventListener("click", () => $("help").showModal());
$("help-close").addEventListener("click", () => $("help").close());
$("restart").addEventListener("click", () =>
  run(async () => {
    if (!state.source.synthetic && !confirm(t("restart_confirm"))) return;
    $("help").close();
    tourActive = false;
    state = await request("/api/restart", {});
    say("notice_restarted");
    filter = "all";
    await open(null);
  }),
);

$("keys-on").checked = localStorage.getItem("keys") !== "off";
$("keys-on").addEventListener("change", (e) =>
  localStorage.setItem("keys", e.target.checked ? "on" : "off"),
);
$("theme").value = localStorage.getItem("theme") ?? "light dark";
document.documentElement.style.colorScheme = $("theme").value;
$("theme").addEventListener("change", (event) => {
  localStorage.setItem("theme", event.target.value);
  document.documentElement.style.colorScheme = event.target.value;
});
new ResizeObserver(() => state && state.alerts.length && renderTimeline()).observe($("timeline"));

run(async () => {
  texts = await request("/static/texts.json");
  lang = pickInitialLang();
  applyStaticTexts();
  state = await request("/api/state");
  await open(state.alerts.at(-1)?.id ?? null);
});
