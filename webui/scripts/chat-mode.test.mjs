import test from "node:test";
import assert from "node:assert/strict";
import { canSendMode, fitsChatMessage, CHAT_MAX_BYTES } from "../src/chatMode.ts";

test("only actually implemented send modes are available", () => {
  for (const mode of ["Auto","Ask"]) assert.equal(canSendMode(mode),true);
  for (const mode of ["Reason","Work"]) assert.equal(canSendMode(mode),false);
  assert.equal(canSendMode("Reason",true),true);
  assert.equal(canSendMode("Work",true),false);
  assert.equal(canSendMode("Work",false,true),true);
});
test("shared client limit is UTF-8 bytes, not UTF-16 code units", () => {
  assert.equal(CHAT_MAX_BYTES,4096);
  assert.ok(fitsChatMessage("a".repeat(4096)));
  assert.ok(!fitsChatMessage("a".repeat(4097)));
  assert.ok(fitsChatMessage("ç".repeat(2048)));
  assert.ok(!fitsChatMessage("ç".repeat(2049)));
  assert.ok(fitsChatMessage("😀".repeat(1024)));
  assert.ok(!fitsChatMessage("😀".repeat(1025)));
  assert.ok(!fitsChatMessage("  "));
});
