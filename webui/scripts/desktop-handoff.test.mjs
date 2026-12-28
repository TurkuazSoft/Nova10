import test from "node:test";
import assert from "node:assert/strict";
import {takeDesktopPairing} from "../src/DesktopHandoff.ts";
test("automatic handoff is exact loopback root and removes the one-use fragment", () => {
  const code="a".repeat(43);
  let count=0;
  assert.equal(takeDesktopPairing("http://127.0.0.1:8766/#nova10-pair="+code,()=>count++),code);
  assert.equal(count,1);
  assert.equal(takeDesktopPairing("http://127.0.0.1:8766/#nova10-pair=bad",()=>count++),null);
  assert.equal(count,2);
  for(const url of [
    "https://127.0.0.1:8766/#nova10-pair="+code,
    "http://localhost:8766/#nova10-pair="+code,
    "http://example.invalid:8766/#nova10-pair="+code,
    "http://127.0.0.1:8766/api#nova10-pair="+code,
    "http://127.0.0.1:8766/?x=1#nova10-pair="+code,
    "http://127.0.0.1:8766/#/password/reset",
    "http://127.0.0.1:8766/",
  ]) assert.equal(takeDesktopPairing(url,()=>count++),null);
  assert.equal(count,2);
});
