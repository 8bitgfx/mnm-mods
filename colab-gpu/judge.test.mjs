// node --test colab-gpu/judge.test.mjs. Asks nobody and writes nothing. The mod itself never runs this file.
import assert from "node:assert/strict";
import { test } from "node:test";
import { judge } from "./judge.mjs";

const HOUR = 3600000, NOW = 10 * HOUR;
const usage = (balance, rate, count) => `Current balance: ${balance} compute units\nUsage rate: ${rate}/hr\nActive assignments: ${count}`;
const now = (over) => judge({ sessions: "s1 T4", usage: usage("100.00", "2.00", 1), runs: 1, now: NOW, ...over });

test("nothing on is fine", () => {
  const s = now({ sessions: "[colab] No active sessions found on server.", usage: usage("1,234.56", "0.00", 0), runs: 0, idleSince: 1 });
  assert.deepEqual([s.level, s.text, s.idleSince], ["ok", "No GPU is on. 1,234 units left.", null]);
});
test("a GPU at work is fine until less than 3 hours of units are left", () => {
  const s = now();
  assert.deepEqual([s.level, s.data.gpu, s.data.hoursLeft, s.idleSince], ["ok", "T4", 50, null]);
  assert.equal(now({ usage: usage("5.00", "2.00", 1) }).level, "warn");
});
test("a GPU without an MnM run is worth a warning after an hour, not before", () => {
  const first = now({ runs: 0 });
  assert.deepEqual([first.level, first.idleSince], ["ok", NOW]);
  assert.equal(now({ runs: 0, idleSince: NOW - HOUR / 2 }).level, "ok");
  assert.equal(now({ runs: 0, idleSince: NOW - 2 * HOUR }).level, "warn");
  assert.equal(now({ runs: 1, idleSince: NOW - 2 * HOUR }).idleSince, null);
});
test("an answer it doesn't know is bad, never fine", () => assert.equal(now({ usage: "?" }).level, "bad"));
