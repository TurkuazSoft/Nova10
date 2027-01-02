// Dosya Yolu: REPO_ROOT/webui/scripts/theme-policy.test.mjs
// Amac: Otomatik tema, eski tercih ve tarayici olaylari regresyonu
// Modul - Test JavaScript
// Version: 0.1.0
// Aciklama: DevStandards PR41 2afad1d1d34c; yerel davranis testleri, urun UI testi ayridir
// Bagimli Oldugu Katman: theme.ts | node:test

import {test} from "node:test";
import assert from "node:assert/strict";
import {
  DEFAULT_THEME_PREFERENCE as defaults, resolveTheme, readThemePreference, persistThemePreference,
  isThemePreference, readSystemTheme, watchThemeEnvironment, localMinute, applyTheme,
} from "../src/theme.ts";

const cases = [
  // Default clock, custom clock, overnight, exact boundaries.
  ["06:59", {}, null, "dark", false],
  ["07:00", {}, null, "light", false],
  ["18:59", {}, null, "light", false],
  ["19:00", {}, null, "dark", false],
  ["00:00", {}, null, "dark", false],
  ["08:15", {lightStart:"08:15",darkStart:"20:45"}, null, "light", false],
  ["20:45", {lightStart:"08:15",darkStart:"20:45"}, null, "dark", false],
  ["19:59", {lightStart:"20:00",darkStart:"06:00"}, null, "dark", false],
  ["20:00", {lightStart:"20:00",darkStart:"06:00"}, null, "light", false],
  ["00:00", {lightStart:"20:00",darkStart:"06:00"}, null, "light", false],
  ["06:00", {lightStart:"20:00",darkStart:"06:00"}, null, "dark", false],
  ["23:00", {selection:"light"}, "dark", "light", false],
  ["12:00", {selection:"dark",method:"system"}, "light", "dark", false],
  ["23:00", {selection:"turkuaz",method:"system"}, "dark", "turkuaz", false],
  ["23:00", {method:"system"}, "light", "light", false],
  ["12:00", {method:"system"}, "dark", "dark", false],
  ["12:00", {method:"system"}, null, "light", true],
  ["23:00", {method:"system"}, null, "dark", true],
];
for (const [now,options,system,theme,fallback] of cases) {
  test("automatic contract " + JSON.stringify([now,options,system]),()=>{
    assert.deepEqual(resolveTheme({...defaults,...options},now,system),{theme,fallback});
  });
}

const invalid = [
  [{darkStart:"07:00"},"12:00",null], [{lightStart:"24:00"},"12:00",null],
  [{darkStart:"19:60"},"12:00",null], [{},"7:00",null],
  [{selection:"default"},"12:00",null], [{method:"automatic"},"12:00",null],
  [{},"12:00","turkuaz"],
];
for (const [options,now,system] of invalid) {
  test("invalid selector/time " + JSON.stringify([options,now,system]),()=>{
    assert.throws(()=>resolveTheme({...defaults,...options},now,system),/NOVA10_THEME_PREFERENCE_INVALID/);
  });
}

test("legacy manual cookie migration and effective theme never overwrites preference",()=>{
  for (const selection of ["light","dark","turkuaz"]) {
    globalThis.document={cookie:"nova10_appearance="+selection,documentElement:{dataset:{},style:{}}};
    const legacy=readThemePreference();
    assert.deepEqual(legacy,{...defaults,selection});
    assert.equal(persistThemePreference(legacy),true);
    const before=document.cookie;
    applyTheme(selection==="dark"?"light":"dark");
    assert.equal(document.cookie,before);
    assert.deepEqual(readThemePreference(),legacy);
  }
});

test("automatic cookie round trip, corrupt/extra settings rejected, invalid schedule retains current",()=>{
  globalThis.document={cookie:"",documentElement:{dataset:{},style:{}}};
  const custom={...defaults,method:"system",lightStart:"20:00",darkStart:"06:00"};
  assert.equal(persistThemePreference(custom),true);
  assert.deepEqual(readThemePreference(),custom);
  const before=document.cookie;
  assert.equal(persistThemePreference({...custom,darkStart:"20:00"}),false);
  assert.equal(document.cookie,before);
  assert.equal(isThemePreference({...custom,token:"fixture"}),false);
  for(const cookie of ["nova10_appearance=%ZZ","nova10_appearance=unknown",
      "nova10_appearance=dark; nova10_appearance=light",
      "nova10_appearance="+encodeURIComponent(JSON.stringify({...custom,token:"fixture"}))]) {
    document.cookie=cookie;
    assert.deepEqual(readThemePreference(),defaults);
  }
  assert.equal(persistThemePreference(defaults),true);
  assert.deepEqual(readThemePreference(),defaults);
});

test("blocked cookie writes are visible to UI, read errors use safe default",()=>{
  globalThis.document={get cookie(){return "";},set cookie(_v){}};
  assert.equal(persistThemePreference(defaults),false);
  globalThis.document={get cookie(){throw Error("fixture");},set cookie(_v){throw Error("fixture");}};
  assert.deepEqual(readThemePreference(),defaults);
  assert.equal(persistThemePreference(defaults),false);
});

test("system media adapter detects unsupported or contradictory query states",()=>{
  globalThis.window={matchMedia:q=>({matches:q.includes("light")})};
  assert.equal(readSystemTheme(),"light");
  window.matchMedia=q=>({matches:q.includes("dark")});
  assert.equal(readSystemTheme(),"dark");
  window.matchMedia=()=>({matches:false});
  assert.equal(readSystemTheme(),null);
  window.matchMedia=()=>({matches:true});
  assert.equal(readSystemTheme(),null);
  window.matchMedia=()=>{throw Error("fixture")};
  assert.equal(readSystemTheme(),null);
});

test("local minute derives device wall time rather than UTC calendar",()=>{
  assert.equal(localMinute(new Date(2026,11,28,7,0,30)),"07:00");
  assert.equal(localMinute(new Date(2026,11,28,19,0)),"19:00");
});

test("clock polling and real event adapters register, re-evaluate and clean up",()=>{
  const callbacks=new Map(), docEvents=new Map(), mediaEvents=new Set(), timers=new Map();
  let timerId=0, calls=0;
  const media={
    matches:false,
    addEventListener:(name,fn)=>{assert.equal(name,"change");mediaEvents.add(fn);},
    removeEventListener:(name,fn)=>mediaEvents.delete(fn),
  };
  globalThis.window={
    matchMedia:()=>media,
    addEventListener:(k,fn)=>callbacks.set(k,fn),
    removeEventListener:(k,fn)=>{assert.equal(callbacks.get(k),fn);callbacks.delete(k);},
    setTimeout:(fn,delay)=>{assert.ok(delay<=15000 && delay>=50);const id=++timerId;timers.set(id,fn);return id;},
    clearTimeout:id=>timers.delete(id),
  };
  globalThis.document={
    addEventListener:(k,fn)=>docEvents.set(k,fn),
    removeEventListener:(k,fn)=>{assert.equal(docEvents.get(k),fn);docEvents.delete(k);},
  };
  const dispose=watchThemeEnvironment(()=>calls++);
  assert.equal(calls,1);
  callbacks.get("focus")();callbacks.get("pageshow")();docEvents.get("visibilitychange")();
  for(const fn of mediaEvents)fn();
  assert.equal(calls,5);
  assert.equal(timers.size,1);
  [...timers.values()][0]();
  assert.equal(calls,6);
  dispose();
  assert.equal(timers.size,0);
  assert.equal(callbacks.size,0);
  assert.equal(docEvents.size,0);
  assert.equal(mediaEvents.size,0);
});
