/* Pure view-logic, shared by the browser and node:test.
   No DOM access here on purpose: this is the part worth unit-testing. */

export const FEEDBACK_TONE = {
  praise: "good",
  grammar: "fix",
  tone: "fix",
  word_choice: "fix",
  register: "fix",
  naturalness: "fix",
  language: "language",
};

export function feedbackTone(type) {
  return FEEDBACK_TONE[type] || "fix";
}

/**
 * Decide what to show for pinyin/translation.
 * Policy wins over preference: "always" is forced on, "never" forced off,
 * "on_demand" follows the learner's toggle.
 */
export function fieldsFor(policy, prefs = {}) {
  const resolve = (value, pref) => {
    if (value === "always") return true;
    if (value === "never") return false;
    return Boolean(pref);
  };
  return {
    pinyin: resolve(policy?.pinyin, prefs.pinyin),
    translation: resolve(policy?.translation, prefs.translation),
  };
}

export function progressPct(done, total) {
  const d = Number(done) || 0;
  const t = Number(total) || 0;
  if (t <= 0) return 0;
  return Math.max(0, Math.min(100, Math.round((d / t) * 100)));
}

export function dueLabel(days) {
  const d = Number(days);
  if (!isFinite(d) || d <= 0) return "today";
  if (d < 1) return "later today";
  if (d < 2) return "tomorrow";
  return `in ${Math.round(d)} days`;
}

export function levelId(scenario, levels, preferred) {
  const order = levels.map((l) => l.id);
  const idx = (id) => (order.includes(id) ? order.indexOf(id) : -1);
  const lo = idx(scenario.level_min);
  const hi = idx(scenario.level_max);
  const want = idx(preferred) >= 0 ? idx(preferred) : Math.max(lo, 0);
  return order[Math.min(Math.max(want, lo), hi)];
}

export function summarizeFeedback(list = []) {
  const fixes = list.filter((f) => feedbackTone(f.type) !== "good" && feedbackTone(f.type) !== "language");
  return {
    count: list.length,
    fixes: fixes.length,
    hasPraise: list.some((f) => f.type === "praise"),
    hasLanguage: list.some((f) => f.type === "language"),
  };
}
