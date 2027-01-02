// Dosya Yolu: REPO_ROOT/webui/scripts/calendar-notice.test.mjs
// Amac: Oturum bildirim sayacinda yetki ve guvenilir veri siniri
// Modul - Node Test | Version: 0.1.0
import test from "node:test";
import assert from "node:assert/strict";
import {calendarNoticeCount} from "../src/calendarNotice.ts";
test("only bounded verified count in exact calendar session",()=>{
  const permissions=["calendar.local","settings.personal"];
  const notice={clock_status:"verified",due_count:3};
  assert.equal(calendarNoticeCount(notice,permissions),3);
  assert.equal(calendarNoticeCount({...notice,due_count:100},permissions),100);
  assert.equal(calendarNoticeCount(notice,["settings.personal"]),0);
  for(const raw of [null,[],{}, {...notice,clock_status:"unverified"}, {...notice,due_count:-1},
    {...notice,due_count:101},{...notice,due_count:1.5},{...notice,due_count:"3"},
    {...notice,due_count:Infinity},{...notice,title:"private"},{...notice,ids:["secret"]}]){
    assert.equal(calendarNoticeCount(raw,permissions),0);
  }
});
