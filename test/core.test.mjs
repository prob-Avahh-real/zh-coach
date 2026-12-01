import test from "node:test";
import assert from "node:assert/strict";

import {
  fieldsFor,
  feedbackTone,
  progressPct,
  dueLabel,
  levelId,
  summarizeFeedback,
} from "../web/core.js";

const HSK1 = { pinyin: "always", translation: "always" };
const HSK4 = { pinyin: "on_demand", translation: "on_demand" };
const NEVER = { pinyin: "never", translation: "never" };

test("policy always forces fields on even when the preference is off", () => {
  const f = fieldsFor(HSK1, { pinyin: false, translation: false });
  assert.equal(f.pinyin, true);
  assert.equal(f.translation, true);
});

test("policy never forces fields off", () => {
  const f = fieldsFor(NEVER, { pinyin: true, translation: true });
  assert.equal(f.pinyin, false);
  assert.equal(f.translation, false);
});

test("on_demand follows the learner toggle", () => {
  assert.deepEqual(fieldsFor(HSK4, { pinyin: true, translation: false }), {
    pinyin: true,
    translation: false,
  });
});

test("missing policy is treated as on_demand", () => {
  assert.deepEqual(fieldsFor(undefined, { pinyin: true }), { pinyin: true, translation: false });
});

test("feedback tone mapping", () => {
  assert.equal(feedbackTone("praise"), "good");
  assert.equal(feedbackTone("grammar"), "fix");
  assert.equal(feedbackTone("tone"), "fix");
  assert.equal(feedbackTone("language"), "language");
  assert.equal(feedbackTone("mystery"), "fix");
});

test("progress is clamped", () => {
  assert.equal(progressPct(0, 4), 0);
  assert.equal(progressPct(2, 4), 50);
  assert.equal(progressPct(9, 4), 100);
  assert.equal(progressPct(1, 0), 0);
  assert.equal(progressPct(undefined, undefined), 0);
});

test("due labels read naturally", () => {
  assert.equal(dueLabel(0), "today");
  assert.equal(dueLabel(0.2), "later today");
  assert.equal(dueLabel(1), "tomorrow");
  assert.equal(dueLabel(4.2), "in 4 days");
});

test("level is clamped into the scenario range", () => {
  const levels = ["hsk1", "hsk2", "hsk3", "hsk4", "hsk5"].map((id) => ({ id }));
  const scenario = { level_min: "hsk2", level_max: "hsk3" };
  assert.equal(levelId(scenario, levels, "hsk5"), "hsk3");
  assert.equal(levelId(scenario, levels, "hsk1"), "hsk2");
  assert.equal(levelId(scenario, levels, "hsk2"), "hsk2");
  assert.equal(levelId(scenario, levels, "nonsense"), "hsk2");
});

test("feedback summary counts fixes separately from praise", () => {
  const s = summarizeFeedback([
    { type: "praise" },
    { type: "grammar" },
    { type: "language" },
  ]);
  assert.equal(s.count, 3);
  assert.equal(s.fixes, 1);
  assert.equal(s.hasPraise, true);
  assert.equal(s.hasLanguage, true);
});
