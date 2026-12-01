import { fieldsFor, feedbackTone, progressPct, levelId, dueLabel } from "./core.js";

/* ------------------------------------------------------------------ utils */
const $ = (sel) => document.querySelector(sel);

const state = {
  levels: [],
  scenarios: [],
  profile: null,
  kind: "all",
  level: localStorage.getItem("zh-coach-level") || "hsk2",
  prefs: {
    pinyin: localStorage.getItem("zh-coach-pinyin") !== "off",
    translation: localStorage.getItem("zh-coach-english") !== "off",
  },
  autoSpeak: localStorage.getItem("zh-coach-auto") !== "off",
  session: null,
  lastHint: null,
  busy: false,
  voices: [],
};

function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key.startsWith("on") && typeof value === "function") {
      el.addEventListener(key.slice(2), value);
    } else el.setAttribute(key, value === true ? "" : String(value));
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

async function api(path, body) {
  const res = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let data = {};
  try {
    data = await res.json();
  } catch {
    /* non-JSON error page */
  }
  if (!res.ok) {
    const err = data.error || {};
    throw new Error(`${err.kind || "error"}: ${err.message || res.statusText}`);
  }
  return data;
}

function setStatus(text, isError = false) {
  const el = $("#status");
  el.textContent = text || "";
  el.className = "status" + (isError ? " err" : "");
}

function policy() {
  const id = state.session?.levelRow?.id || state.level;
  return state.session?.levelRow || state.levels.find((l) => l.id === id) || {};
}

function fields() {
  return fieldsFor(policy(), state.prefs);
}

/* ------------------------------------------------------------------ speech */
function loadVoices() {
  if (!("speechSynthesis" in window)) return;
  state.voices = speechSynthesis.getVoices();
}
if ("speechSynthesis" in window) {
  loadVoices();
  speechSynthesis.onvoiceschanged = loadVoices;
}

function speak(zh, rateOverride) {
  if (!("speechSynthesis" in window) || !zh) return;
  const u = new SpeechSynthesisUtterance(zh);
  u.lang = "zh-CN";
  u.rate = rateOverride || policy().speech_rate || 0.9;
  const voice =
    state.voices.find((v) => /^zh[-_]CN/i.test(v.lang)) ||
    state.voices.find((v) => /^zh/i.test(v.lang));
  if (voice) u.voice = voice;
  speechSynthesis.cancel();
  speechSynthesis.speak(u);
}

function speakButton(zh) {
  return h(
    "button",
    {
      class: "speak",
      type: "button",
      title: "Play pronunciation",
      onclick: (event) => {
        event.stopPropagation();
        speak(zh);
      },
    },
    "🔊",
  );
}

/* ------------------------------------------------------------------ blocks */
function zhBlock(line, { showEn = true } = {}) {
  const f = fields();
  return h(
    "div",
    {},
    h("div", { class: "zh-line" }, line.zh, speakButton(line.zh)),
    f.pinyin && line.pinyin ? h("div", { class: "pinyin-line" }, line.pinyin) : null,
    showEn && f.translation && line.en ? h("div", { class: "en-line" }, line.en) : null,
  );
}

function feedbackCard(fb) {
  const tone = feedbackTone(fb.type);
  const label = { good: "Nice", fix: "Fix", language: "Say it in Chinese" }[tone];
  const parts = [h("span", { class: "lab", text: label })];
  if (fb.your && tone !== "good") parts.push(h("div", { text: `You said: ${fb.your}` }));
  if (fb.better_zh) {
    parts.push(
      h(
        "span",
        { class: "better" },
        fb.better_zh,
        fb.better_pinyin ? h("span", { class: "py" }, fb.better_pinyin) : null,
        speakButton(fb.better_zh),
      ),
    );
  }
  if (fb.why_en) parts.push(h("div", { text: fb.why_en }));
  return h("div", { class: `fb ${tone}` }, ...parts);
}

function addMessage(node) {
  $("#messages").append(node);
  node.scrollIntoView({ block: "end", behavior: "smooth" });
}

function counterpartMessage(line) {
  return h("div", { class: "msg them" }, h("div", { class: "bubble" }, zhBlock(line)));
}

function learnerMessage(text) {
  return h("div", { class: "msg you" }, h("div", { class: "bubble" }, h("div", { class: "zh-line", text })));
}

function updateGoal(progress) {
  if (!progress) return;
  $("#goal-bar").style.width = `${progressPct(progress.done, progress.total)}%`;
  $("#goal-text").textContent = `${progress.done}/${progress.total} steps done` +
    (progress.note_en ? ` · ${progress.note_en}` : "");
}

/* ------------------------------------------------------------------ views */
function show(view) {
  const name = String(view).replace(/-view$/, "");
  for (const id of ["home", "lesson", "debrief", "review"]) {
    $(`#${id}-view`).hidden = id !== name;
  }
  window.scrollTo({ top: 0 });
}

function renderProfile() {
  const p = state.profile;
  $("#profile-btn").textContent = p
    ? `${p.level_label.split("·")[0].trim()} · ${p.due_count} due`
    : "…";
}

function renderHome() {
  const select = $("#level-select");
  select.replaceChildren(
    ...state.levels.map((l) =>
      h("option", { value: l.id, selected: l.id === state.level }, l.label),
    ),
  );

  const list = $("#scenario-list");
  const rows = state.scenarios.filter((s) => state.kind === "all" || s.kind === state.kind);
  list.replaceChildren(
    ...rows.map((s) =>
      h(
        "button",
        { class: "scenario", type: "button", onclick: () => openScenario(s.id) },
        h(
          "div",
          { class: "row1" },
          h("h3", {}, s.title_en, h("span", { class: "zh", text: s.title_zh })),
          h("span", { class: "kind", text: s.kind === "life" ? "Life" : "Business" }),
        ),
        h("p", { class: "goal", text: s.goal_en }),
        h(
          "div",
          { class: "chips" },
          h("span", { class: "chip", text: `${s.level_min.toUpperCase().replace("HSK", "HSK ")} → ${s.level_max.toUpperCase().replace("HSK", "HSK ")}` }),
          h("span", { class: "chip", text: `${s.phrase_count} phrases` }),
          h("span", { class: "chip", text: `${s.criteria_count} goals` }),
        ),
      ),
    ),
  );

  const reviewBtn = $("#review-btn");
  const due = state.profile?.due_count || 0;
  reviewBtn.textContent = due ? `Review ${due}` : "Review";
  reviewBtn.disabled = due === 0;
  show("home");
}

function renderBriefing(out) {
  const lesson = out.lesson;
  const messages = $("#messages");
  messages.replaceChildren();

  const brief = h("div", { class: "brief" });
  brief.append(
    h("div", {}, h("h4", { text: "The situation" }), h("div", { text: lesson.briefing.setting_en })),
    h("div", {}, h("h4", { text: "Your job" }), h("div", { text: lesson.briefing.goal_en })),
    h(
      "div",
      {},
      h("h4", { text: "You are" }),
      h("div", { text: lesson.briefing.your_role_en || "Yourself" }),
      h("h4", { text: "They are", style: "margin-top:8px" }),
      h("div", { text: lesson.briefing.counterpart_role_en }),
    ),
  );

  const phraseList = h("ul", {});
  lesson.phrases.forEach((p) => {
    phraseList.append(
      h(
        "li",
        {},
        h("span", { text: p.zh }),
        " ",
        speakButton(p.zh),
        h("div", { class: "py", text: p.pinyin }),
        h("div", { text: p.en }),
        p.note_en ? h("div", { class: "py", text: p.note_en }) : null,
      ),
    );
  });
  brief.append(h("div", {}, h("h4", { text: "Phrases" }), phraseList));

  if (lesson.vocab.length) {
    brief.append(
      h(
        "div",
        {},
        h("h4", { text: "Vocab" }),
        h(
          "div",
          { class: "vocab" },
          ...lesson.vocab.map((v) =>
            h("span", {}, v.zh, h("span", { class: "py", text: ` ${v.pinyin} · ${v.en}` })),
          ),
        ),
      ),
    );
  }

  if (lesson.culture_notes.length) {
    const ul = h("ul", {});
    lesson.culture_notes.forEach((note) => ul.append(h("li", { text: note })));
    brief.append(h("details", {}, h("summary", { text: "Culture notes" }), ul));
  }

  const demo = h("div", {});
  demo.append(h("h4", { text: "How it starts" }));
  lesson.demo.forEach((line) => {
    demo.append(
      h(
        "div",
        { class: "demo-line" },
        h("span", { class: "who", text: line.speaker === "you" ? "YOU" : "THEM" }),
        h("div", {}, line.zh, speakButton(line.zh), h("div", { class: "py", text: line.pinyin }), h("div", { class: "py", text: line.en })),
      ),
    );
  });
  if (lesson.first_line_en) {
    demo.append(h("p", { class: "startline" }, h("b", { text: "Your move: " }), lesson.first_line_en));
  }
  brief.append(demo);

  messages.append(brief);
  updateGoal({ done: 0, total: out.scenario.success_criteria.length });

  if (state.autoSpeak) {
    const first = lesson.demo.find((l) => l.speaker === "counterpart") || lesson.phrases[0];
    if (first) setTimeout(() => speak(first.zh), 400);
  }
}

/* ------------------------------------------------------------------ flows */
async function openScenario(id) {
  const scenario = state.scenarios.find((s) => s.id === id);
  if (!scenario) return;
  const chosen = levelId(scenario, state.levels, state.level);
  show("lesson");
  $("#lesson-title").textContent = scenario.title_en;
  $("#lesson-level").textContent = state.levels.find((l) => l.id === chosen)?.label || chosen;
  $("#lesson-goal").textContent = scenario.title_zh;
  $("#messages").replaceChildren();
  $("#goal-bar").style.width = "0";
  $("#goal-text").textContent = "";
  setStatus("Preparing your briefing…");
  state.busy = true;
  try {
    const out = await api("/api/session", { scenario_id: id, level: chosen });
    state.session = {
      id: out.session_id,
      scenarioId: id,
      title: scenario.title_en,
      levelRow: out.level,
      goalTotal: out.scenario.success_criteria.length,
    };
    state.lastHint = out.lesson.first_line_en ? null : null;
    $("#lesson-level").textContent = out.level.label;
    renderBriefing(out);
    setStatus("");
    $("#input").focus();
  } catch (err) {
    setStatus(String(err.message || err), true);
  } finally {
    state.busy = false;
  }
}

async function send() {
  if (state.busy || !state.session) return;
  const input = $("#input");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  input.style.height = "auto";

  addMessage(learnerMessage(text));
  state.busy = true;
  $("#send-btn").disabled = true;
  setStatus("林老师 is thinking…");
  try {
    const out = await api("/api/turn", { session_id: state.session.id, text });
    addMessage(counterpartMessage(out.counterpart));
    if (state.autoSpeak) speak(out.counterpart.zh);
    for (const fb of out.feedback) addMessage(feedbackCard(fb));
    if (out.hint) {
      state.lastHint = out.hint;
      $("#hint-btn").disabled = false;
    }
    if (out.coach_note_en) {
      addMessage(h("div", { class: "fb language" }, h("span", { class: "lab", text: "Coach" }), out.coach_note_en));
    }
    if (out.level_note_en) setStatus(out.level_note_en);
    else setStatus("");
    if (out.goal_progress) updateGoal(out.goal_progress);
    if (out.level) {
      state.session.levelRow = out.level;
      $("#lesson-level").textContent = out.level.label;
    }
  } catch (err) {
    setStatus(String(err.message || err), true);
  } finally {
    state.busy = false;
    $("#send-btn").disabled = false;
  }
}

async function endLesson() {
  if (!state.session || state.busy) return;
  state.busy = true;
  setStatus("Writing your debrief…");
  try {
    const out = await api("/api/debrief", { session_id: state.session.id });
    renderDebrief(out);
    state.session = null;
    await refreshCatalog();
    show("debrief");
    setStatus("");
  } catch (err) {
    setStatus(String(err.message || err), true);
  } finally {
    state.busy = false;
  }
}

function renderDebrief(out) {
  const d = out.debrief;
  const body = $("#debrief-body");
  body.replaceChildren();
  body.append(h("div", { class: "panel" }, h("h3", { text: "Summary" }), h("p", { text: d.summary_en })));

  if (d.strengths.length) {
    const panel = h("div", { class: "panel" }, h("h3", { text: "What worked" }));
    const ul = h("ul", {});
    d.strengths.forEach((s) => ul.append(h("li", { text: s })));
    panel.append(ul);
    body.append(panel);
  }

  if (d.mistakes.length) {
    const panel = h("div", { class: "panel" }, h("h3", { text: "Error pattern" }));
    d.mistakes.forEach((m) =>
      panel.append(
        h(
          "div",
          { class: "errrow" },
          h("span", { text: m.type }),
          h("span", { class: "muted", text: `×${m.count} ${m.example_en || ""}` }),
        ),
      ),
    );
    body.append(panel);
  }

  if (d.top_fixes.length) {
    const panel = h("div", { class: "panel" }, h("h3", { text: "Fix these" }));
    d.top_fixes.forEach((f) => {
      panel.append(
        h(
          "div",
          { class: "fixline" },
          h("div", { class: "zh" }, f.zh, speakButton(f.zh)),
          h("div", { class: "py", text: f.pinyin }),
          h("div", { class: "en", text: f.en }),
          h("div", { class: "en", text: f.why_en }),
        ),
      );
    });
    body.append(panel);
  }

  if (d.practice_lines.length) {
    const panel = h("div", { class: "panel" }, h("h3", { text: "Replay tomorrow" }));
    d.practice_lines.forEach((p) => {
      panel.append(
        h(
          "div",
          { class: "fixline" },
          h("div", { class: "zh" }, p.zh, speakButton(p.zh)),
          h("div", { class: "py", text: p.pinyin }),
          h("div", { class: "en", text: p.en }),
        ),
      );
    });
    body.append(panel);
  }

  const actions = h("div", { class: "panel" }, h("h3", { text: "Next" }));
  if (d.next_scenario_id) {
    actions.append(
      h(
        "button",
        { class: "cta", type: "button", onclick: () => openScenario(d.next_scenario_id) },
        "Play the suggested scenario →",
      ),
    );
  }
  actions.append(
    h(
      "button",
      {
        class: "cta",
        type: "button",
        style: "margin-left:8px;background:transparent;color:var(--ink);border:1px solid var(--line)",
        onclick: () => {
          renderHome();
        },
      },
      "Back to library",
    ),
  );
  body.append(actions);
}

async function openReview() {
  show("review");
  $("#review-body").replaceChildren(h("p", { class: "muted", text: "Loading…" }));
  try {
    const out = await api("/api/review/next", { level: state.level });
    renderReviewCard(out);
  } catch (err) {
    $("#review-body").replaceChildren(h("p", { class: "muted", text: String(err.message || err) }));
  }
}

function renderReviewCard(out) {
  const body = $("#review-body");
  body.replaceChildren();
  if (!out.card) {
    body.append(h("p", { class: "muted", text: out.message_en }));
    return;
  }
  const card = h("div", { class: "review-card" });
  card.append(
    h("p", { class: "prompt", text: out.card.prompt_en }),
    h("p", { class: "hintline", text: `${out.card.char_count} characters · starts with 「${out.card.first_char}」 · ${out.due_count} due today` }),
  );
  const input = h("input", { type: "text", placeholder: "你的中文…", enterkeyhint: "send" });
  const submit = async () => {
    const text = input.value.trim();
    if (!text) return;
    submit.disabled = true;
    try {
      const res = await api("/api/review/answer", { card_id: out.card.card_id, text });
      const panel = h("div", { class: "panel", style: "margin-top:14px" });
      panel.append(
        h(
          "div",
          { class: `result-badge ${res.pass ? "pass" : "fail"}` },
          res.pass ? "PASS" : "NOT YET",
          ` · next review ${dueLabel(res.due_in_days)}`,
        ),
        h("p", { text: res.feedback_en || "" }),
        h(
          "div",
          { class: "fixline" },
          h("div", { class: "zh" }, res.expected.zh, speakButton(res.expected.zh)),
          h("div", { class: "py", text: res.expected.pinyin }),
          h("div", { class: "en", text: res.expected.en }),
        ),
      );
      if (res.expected.zh && state.autoSpeak) speak(res.expected.zh);
      card.append(panel);
      card.append(
        h(
          "button",
          { class: "cta", type: "button", style: "margin-top:12px", onclick: () => openReview() },
          "Next card →",
        ),
      );
      refreshCatalog().catch(() => {});
    } catch (err) {
      card.append(h("p", { class: "muted", text: String(err.message || err) }));
    } finally {
      submit.disabled = false;
    }
  };
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") submit();
  });
  card.append(h("div", { class: "review-answer" }, input, h("button", { class: "send", type: "button", onclick: submit }, "Check")));
  body.append(card);
  input.focus();
}

async function refreshCatalog() {
  const data = await api("/api/scenarios");
  state.levels = data.levels;
  state.scenarios = data.scenarios;
  state.profile = data.profile;
  if (!state.levels.some((l) => l.id === state.level)) {
    state.level = state.profile?.level || state.levels[0].id;
  }
  renderProfile();
}

/* ------------------------------------------------------------------ wiring */
$("#level-select").addEventListener("change", (event) => {
  state.level = event.target.value;
  localStorage.setItem("zh-coach-level", state.level);
});

$("#kind-tabs").addEventListener("click", (event) => {
  const btn = event.target.closest(".tab");
  if (!btn) return;
  state.kind = btn.dataset.kind;
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t === btn));
  renderHome();
});

$("#profile-btn").addEventListener("click", () => {
  if (state.profile?.due_count) openReview();
});

$("#review-btn").addEventListener("click", openReview);
$("#review-back").addEventListener("click", () => { renderHome(); show("home"); });
$("#back-btn").addEventListener("click", () => { renderHome(); show("home"); });
$("#debrief-back").addEventListener("click", () => { renderHome(); show("home"); });
$("#debrief-btn").addEventListener("click", endLesson);
$("#send-btn").addEventListener("click", send);

$("#hint-btn").addEventListener("click", () => {
  if (!state.lastHint) {
    setStatus("No hint yet — say something first.", false);
    return;
  }
  const hint = state.lastHint;
  addMessage(
    h("div", { class: "fb language" }, h("span", { class: "lab", text: "Try saying" }), hint.zh + " ", speakButton(hint.zh), h("div", { class: "py", text: hint.pinyin }), h("div", { text: hint.en })),
  );
});

$("#toggle-pinyin").checked = state.prefs.pinyin;
$("#toggle-translation").checked = state.prefs.translation;
$("#toggle-pinyin").addEventListener("change", (event) => {
  state.prefs.pinyin = event.target.checked;
  localStorage.setItem("zh-coach-pinyin", state.prefs.pinyin ? "on" : "off");
});
$("#toggle-translation").addEventListener("change", (event) => {
  state.prefs.translation = event.target.checked;
  localStorage.setItem("zh-coach-english", state.prefs.translation ? "on" : "off");
});

const input = $("#input");
input.addEventListener("input", () => {
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 120)}px`;
});
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    send();
  }
});

const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
if (SR) {
  const rec = new SR();
  rec.lang = "zh-CN";
  rec.interimResults = false;
  rec.maxAlternatives = 1;
  rec.onresult = (event) => {
    input.value = event.results[0][0].transcript;
    input.style.height = "auto";
    send();
  };
  rec.onerror = (event) => setStatus(`mic: ${event.error}`, true);
  rec.onend = () => $("#mic-btn").classList.remove("listening");
  $("#mic-btn").addEventListener("click", () => {
    if (state.busy) return;
    try {
      rec.start();
      $("#mic-btn").classList.add("listening");
      setStatus("Listening… say it in Chinese");
    } catch {
      setStatus("mic is already listening", true);
    }
  });
} else {
  $("#mic-btn").hidden = true;
}

/* ------------------------------------------------------------------ boot */
(async function boot() {
  try {
    await refreshCatalog();
    renderHome();
  } catch (err) {
    show("home");
    $("#scenario-list").replaceChildren(
      h("p", { class: "muted", text: `Cannot reach the coach: ${err.message}` }),
    );
  }
})();
