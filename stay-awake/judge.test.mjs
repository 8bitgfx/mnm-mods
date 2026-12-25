// node --test stay-awake/judge.test.mjs. Holds nothing and writes nothing. The mod itself never runs this file.
import assert from "node:assert/strict";
import { test } from "node:test";
import { judge, macBattery, windowsAnswer } from "./judge.mjs";

const NOW = 1000;
const now = (over) => judge({ runs: 1, until: 0, now: NOW, clock: "14:30", ...over });

test("without a run or a time of the user's own, the computer may sleep", () => {
  for (const until of [0, NOW - 1, NOW]) {
    const s = now({ runs: 0, until });
    assert.deepEqual([s.level, s.text, s.data.awake], ["ok", "No run is on, so the computer may sleep", false]);
  }
});
test("a run or the user's time keeps it awake, and the text says which", () => {
  assert.equal(now().text, "Keeping the computer awake for 1 MnM run");
  assert.equal(now({ runs: 0, until: NOW + 1 }).text, "Keeping the computer awake until 14:30, as you asked");
  assert.equal(now({ runs: 2, until: NOW + 1 }).text, "Keeping the computer awake for 2 MnM runs and until 14:30, as you asked");
});
test("a failure is bad, with the reason", () => {
  const s = now({ error: "Windows refused the call" });
  assert.deepEqual([s.level, s.text, s.data.awake], ["bad", "Can't keep the computer awake: Windows refused the call", false]);
});
test("under 20% of battery it may sleep, from 20% not", () => {
  assert.deepEqual([now({ battery: 19 }).level, now({ battery: 19 }).data.awake, now({ battery: 20 }).data.awake], ["warn", false, true]);
});
test("Windows: 0 back is a failure, and so is anything unknown", () => {
  assert.deepEqual(windowsAnswer("held 2147483648\r\n"), { battery: null });
  assert.deepEqual(windowsAnswer("low 7"), { battery: 7 });
  assert.throws(() => windowsAnswer("held 0"), /refused/);
  assert.throws(() => windowsAnswer("Add-Type is blocked"), /Add-Type is blocked/);
});
test("macOS: the charge counts only on battery", () => {
  assert.equal(macBattery("Now drawing from 'Battery Power'\n -InternalBattery-0\t15%; discharging"), 15);
  assert.equal(macBattery("Now drawing from 'AC Power'\n -InternalBattery-0\t15%; charging"), null);
});
