// Dosya Yolu: REPO_ROOT/webui/scripts/calendar-series.test.mjs
// Amac: Kalici seri projection uyelik ve durum negatif testleri.
import test from "node:test";
import assert from "node:assert/strict";
import {checkSeries,validSeries} from "../src/calendarSeries.ts";
const id=(n)=>n.repeat(32);
const group={id:id("a"),title:"Series",local_at:"2027-01-04T10:00",zone:"Europe/Istanbul",frequency:"daily",count:2,state:"active",revision:1,member_ids:[id("b"),id("c")]};
const reminder=(n,series_id)=>({id:id(n),title:"Series",local_at:"2027-01-04T10:00",zone:"Europe/Istanbul",zone_rules:"2026.6",due_utc:1799046000,state:"scheduled",revision:1,due:false,series_id});
const rows=[reminder("b",group.id),reminder("c",group.id),reminder("d",null)];
test("legacy requires no series metadata and active series has exact membership",()=>{
  assert.deepEqual(checkSeries([],undefined,undefined),[]);
  assert.deepEqual(checkSeries(rows,[group],true),[group]);
  assert.throws(()=>checkSeries(rows,undefined,undefined));
  assert.throws(()=>checkSeries(rows,[group],false));
  assert.throws(()=>checkSeries(rows,[group,group],true));
  assert.throws(()=>checkSeries(rows.slice(1),[group],true));
  assert.throws(()=>checkSeries(rows,[{...group,member_ids:[id("b"),id("b")]}],true));
  assert.throws(()=>checkSeries([{...rows[0],title:"Other"},...rows.slice(1)],[group],true));
  assert.throws(()=>checkSeries([...rows,{...rows[2]}],[group],true));
});
test("paused and cancelled series cannot project a due/active occurrence",()=>{
  const paused={...group,state:"paused",revision:2};
  assert.deepEqual(checkSeries(rows,[paused],true),[paused]);
  assert.throws(()=>checkSeries([{...rows[0],due:true},...rows.slice(1)],[paused],true));
  assert.throws(()=>checkSeries(rows,[{...group,state:"cancelled",revision:2}],true));
  const cancelledRows=rows.map(r=>r.series_id===group.id?{...r,state:"cancelled",revision:2}:r);
  assert.equal(checkSeries(cancelledRows,[{...group,state:"cancelled",revision:2}],true).length,1);
});
test("strict descriptor and revision bounds without membership leaks",()=>{
  const {member_ids,...descriptor}=group;
  assert.equal(validSeries(descriptor,false),true);
  assert.equal(validSeries(group,false),false);
  for(const value of [null,{...group,revision:0},{...group,revision:2},{...group,count:31},{...group,owner_id:"secret"},{...group,member_ids:[]}]){
    assert.equal(validSeries(value,true),false);
  }
});
