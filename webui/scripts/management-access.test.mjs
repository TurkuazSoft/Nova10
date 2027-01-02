// Dosya Yolu: REPO_ROOT/webui/scripts/management-access.test.mjs
// Amac: Yetki bazli yonetim ve kullanici navigasyon regresyonu
// Modul - JavaScript Test | Version: 0.1.0
// Bagimli Oldugu Katman: View
import {test} from "node:test";
import assert from "node:assert/strict";
import {managementAllowed,managementTabs} from "../src/managementAccess.ts";
const ids=(admin,permissions)=>managementTabs(admin,permissions).map(item=>item.id);
test("ordinary account does not get management access or fabricated web-admin grants",()=>{
  assert.equal(managementAllowed(false,["settings.personal","models.select"]),false);
  assert.deepEqual(ids(false,["admin.panel.view"]),[]);
});
test("paired operator gets only existing model capabilities, not users/SMTP",()=>{
  assert.deepEqual(ids(false,["models.portable","models.acquire","models.providers"]),["overview","engine","catalog","providers"]);
  assert.deepEqual(ids(false,["models.providers"]),["overview","providers"]);
  assert.deepEqual(ids(false,["models.acquire"]),["overview","catalog"]);
});
test("web admin retains existing account administration without implied native model permissions",()=>{
  assert.deepEqual(ids(true,["settings.personal"]),["overview","users","models","smtp","dataset"]);
  assert.deepEqual(ids(true,["models.acquire","models.providers"]),["overview","users","models","smtp","dataset","providers"]);
});

test("knowledge tab only with the separate paired management capability",()=>{
  assert.deepEqual(ids(false,["knowledge.manage"]),["overview","knowledge"]);
  assert.equal(ids(true,["admin.panel.view"]).includes("knowledge"),false);
  assert.equal(ids(false,["knowledge.search"]).includes("knowledge"),false);
});

test("owner-bound local dataset preview does not imply web admin",()=>{
  assert.deepEqual(ids(false,["dataset.preview.local"]),["overview","dataset"]);
  assert.equal(ids(false,["models.portable","knowledge.manage"]).includes("dataset"),false);
});

test("Gözcü requires distinct native owner advertisement; ordinary admin and model permissions do not imply it",()=>{
  assert.equal(managementAllowed(false,[],true),true);
  assert.deepEqual(managementTabs(false,[],true).map(x=>x.id),["overview","maintenance"]);
  assert.equal(managementTabs(true,["models.portable"]).some(x=>x.id==="maintenance"),false);
  assert.equal(managementTabs(false,["owner_maintenance"]).some(x=>x.id==="maintenance"),false);
  assert.equal(managementTabs(false,[],"true").length,0);
});
