// Dosya Yolu: REPO_ROOT/webui/scripts/theme-palette.test.mjs
// Amac: Pinli tema renkleri ve cookie davranisi regresyonu
// Modul - Test JavaScript
// Version: 0.3.0
// Aciklama: Uc tema, fallback, kontrast ve mevcut durum renklerini dogrular
// Bagimli Oldugu Katman: View | theme.ts | styles.css
import {test} from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import {readTheme, readThemePreference, persistThemePreference, DEFAULT_THEME_PREFERENCE, applyTheme} from "../src/theme.ts";

const css=fs.readFileSync(new URL("../src/styles.css",import.meta.url),"utf8");
const expected={
  light:["#F5F5F7","#FFFFFF","#ECECEF","#1D1D1F","#5B5B60","#005DB8","#FFFFFF","#0A84FF","#787880","#0055A5"],
  dark:["#202020","#2B2B2B","#383838","#F5F5F5","#C8C8C8","#8EC5FF","#101B2A","#60CDFF","#8C8C8C","#9BCBFF"],
  turkuaz:["#E9FBF9","#FFFFFF","#CCFBF1","#115E59","#475569","#0F766E","#FFFFFF","#0D9488","#0F766E","#115E59"],
};
const keys=["canvas","surface","raised","text","muted","accent","on-accent","decorative-accent","border","focus"];
function palette(name) {
  const selector=name==="dark"?":root":':root[data-theme="'+name+'"]';
  const start=css.indexOf(selector+"{");
  const block=css.slice(start,css.indexOf("}",start));
  return Object.fromEntries([...block.matchAll(/--nova-([\w-]+):(#[A-Fa-f0-9]{6})(?=;)/g)].map(([,k,v])=>[k,v.toUpperCase()]));
}
function luminance(hex) {
  const rgb=hex.slice(1).match(/../g).map(v=>parseInt(v,16)/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);
  return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];
}
function contrast(a,b) { const [lo,hi]=[luminance(a),luminance(b)].sort((a,b)=>a-b); return (hi+.05)/(lo+.05); }
for (const [name, values] of Object.entries(expected)) {
  test(name+" exact semantic roles and accessible foregrounds",()=>{
    const p=palette(name); assert.deepEqual(keys.map(k=>p[k]),values);
    for(const bg of ["canvas","surface","raised"]) for(const fg of ["text","muted","accent-text"]) assert.ok(contrast(p[bg],p[fg])>=4.5);
    assert.ok(contrast(p.accent,p["on-accent"])>=4.5);
    assert.ok(contrast(p.danger,p["on-danger"])>=4.5);
  });
  test(name+" saved preference and effective native color-scheme",()=>{
    globalThis.document={cookie:"",documentElement:{dataset:{},style:{}}};
    globalThis.window={matchMedia:()=>({matches:name!=="dark"})};
    const preference={...DEFAULT_THEME_PREFERENCE,selection:name};
    assert.equal(persistThemePreference(preference),true);
    applyTheme(name);
    assert.equal(document.documentElement.dataset.theme,name);
    assert.equal(document.documentElement.style.colorScheme,name==="dark"?"dark":"light");
    assert.match(document.cookie,/nova10_appearance=.*; Path=\/; SameSite=Strict; Max-Age=31536000/);
    assert.deepEqual(readThemePreference(),preference);
    assert.equal(readTheme(),name);
  });
}
test("invalid cookie safely uses automatic time preference without granting any authority",()=>{
  globalThis.document={cookie:"nova10_appearance=unknown",documentElement:{dataset:{},style:{}}};
  assert.deepEqual(readThemePreference(),DEFAULT_THEME_PREFERENCE);
  applyTheme("light");assert.equal(document.cookie,"nova10_appearance=unknown");
});
test("normal status colors not altered by palette-only update",()=>{
  assert.deepEqual(["success","warn","danger"].map(k=>palette("light")[k]),["#187A51","#955715","#A62547"]);
  assert.deepEqual(["success","warn","danger"].map(k=>palette("dark")[k]),["#99DFAE","#FFCF99","#FFBBC5"]);
});
