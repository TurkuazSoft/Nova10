import test from "node:test";
import assert from "node:assert/strict";
import { isLocalClock, LOCAL_CLOCK_QUERIES } from "../src/localClock.ts";
test("finite exact local questions, Unicode and mode boundary",()=>{
  for(const query of LOCAL_CLOCK_QUERIES){
    assert.equal(isLocalClock(query+"?","Ask"),true);
    assert.equal(isLocalClock(query,"Auto"),true);
    assert.equal(isLocalClock(query,"Reason"),false);
    assert.equal(isLocalClock(query,"Work"),false);
  }
  for(const query of ["  ŞİMDİ SAAT KAÇ?  ","Bugün ayın kaçı?","  WHAT TIME IS IT?!"])
    assert.equal(isLocalClock(query,"Ask"),true);
  assert.equal(isLocalClock("Python saat kaç uygulaması yaz","Ask"),false);
});
