// Dosya Yolu: REPO_ROOT/webui/scripts/chat-time.test.mjs
// Amac: Sohbet tarih gruplarini DST ve sinir tarihlerinde test eder
// Modul - Tool JavaScript Test
// Version: 0.1.0-preview
// Aciklama: Node 22 yerlesik test kosucusu ve type stripping kullanir
// Bagimli Oldugu Katman: View | Tool

import assert from "node:assert/strict";
import test from "node:test";
import { timeBucket } from "../src/chatTime.ts";

const now = new Date("2026-10-28T12:00:00");
test("calendar day boundaries", () => {
  assert.equal(timeBucket("2026-10-28T08:00:00", now), "Bugün");
  assert.equal(timeBucket("2026-10-27T23:59:00", now), "Dün");
  assert.equal(timeBucket("2026-10-22T08:00:00", now), "Son 7 gün");
  assert.equal(timeBucket("2026-10-21T08:00:00", now), "Son 30 gün");
  assert.equal(timeBucket("2026-09-27T08:00:00", now), "Daha eski");
  assert.equal(timeBucket("invalid-date", now), "Önceki konuşmalar");
});
test("DST switch remains yesterday, independent of elapsed hours", () => {
  assert.equal(timeBucket("2026-03-07T23:30:00", new Date("2026-03-08T12:00:00")), "Dün");
  assert.equal(timeBucket("2026-11-01T00:30:00", new Date("2026-11-02T12:00:00")), "Dün");
});
