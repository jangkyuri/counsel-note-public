const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const writer = new Function(fs.readFileSync(path.join(__dirname, "../tools/append_verified_class_csv.js"), "utf8"))();
const cell = content => ({content: [{paragraph: {elements: [{textRun: {content: content + "\n"}}]}}]});
const row = (...cells) => ({tableCells: cells.map(cell)});
const date = "2026-11-29", name = "QA-SYNTHETIC", subject = "확통";
async function check(detail, test, progress, status, holds) {
  const rows = [row(name), row("", "상담일자 / 상담자 / 세부내용"),
    row(date + "\n과목: " + subject, "출결: 출석\n" + detail)];
  const doc = {documentId: "qa", title: name, revisionId: "qa-revision",
    tabs: [{tabId: "qa-tab", body: {content: [{table: {tableRows: rows}}]}}]};
  let reads = 0;
  const run = writer({mcp__codex_apps__google_drive_get_document: async () => {
    reads++; return {structuredContent: doc};
  }, mcp__codex_apps__google_drive_batch_update_document: () => { throw Error("unexpected write"); }});
  const result = await run({preflight:"ready", docIds:["qa"], date, name, subject, notes:[],
    tests: test ? [test] : [], progress: progress ? [progress] : [], homework:[]});
  assert.equal(reads, 1);
  assert.deepEqual(result, {status, holds});
}
(async () => {
  await check("테스트 결과： QA 10점\n진도 기록: QA 2단원", "QA 10점", "QA 2단원", "already", []);
  await check("테스트: QA 10점", "QA 1", "", "partial", ["tests"]);
  await check("진도: QA 20단원", "", "QA 2단원", "partial", ["progress"]);
  await check("테스트(심화): QA", "QA", "", "partial", ["tests"]);
  await check("테스트: QA\n진도: QA", "QA", "QA", "already", []);
  console.log("5 synthetic manual field checks passed; zero writes");
})().catch(error => { console.error(error); process.exitCode = 1; });
