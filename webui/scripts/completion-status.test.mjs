// Dosya Yolu: REPO_ROOT/webui/scripts/completion-status.test.mjs
// Amac: Provider cutoff metadata strict validation
// Modul - Node Test | BURAK DEV STANDARD
import test from "node:test";
import assert from "node:assert/strict";
import {parseCompletionStatus} from "../src/completionStatus.ts";
test("only explicit Ask and Auto assistant length is recognized",()=>{
  for(const mode of ["Ask","Auto"])assert.equal(parseCompletionStatus("length","assistant",mode),"length");
  for(const value of ["stop","",null,{},true,"length\n"])assert.throws(()=>parseCompletionStatus(value,"assistant","Ask"),/CHAT_COMPLETION_INVALID/);
  for(const mode of ["Work","Reason"])assert.throws(()=>parseCompletionStatus("length","assistant",mode),/CHAT_COMPLETION_INVALID/);
  assert.throws(()=>parseCompletionStatus("length","user","Ask"),/CHAT_COMPLETION_INVALID/);
});
