return function makeWriter(tools, onScaffold = () => {}) {
  const fields = "documentId,title,revisionId,tabs(tabProperties,documentTab(body(content),documentStyle),childTabs)";
  const cellText = cell => (cell?.content ?? []).flatMap(element =>
    (element.paragraph?.elements ?? []).map(run => run.textRun?.content ?? "")).join("");
  const omitIndexes = value => value == null || typeof value !== "object" ? value
    : Array.isArray(value) ? value.map(omitIndexes) : Object.fromEntries(Object.keys(value).sort()
      .filter(key => !["startIndex", "endIndex"].includes(key)).map(key => [key, omitIndexes(value[key])]));
  const same = (left, right) => JSON.stringify(omitIndexes(left)) === JSON.stringify(omitIndexes(right));
  const otherBody = ({tab, element}) => tab.body.content.filter(item => item !== element);
  const norm = value => String(value ?? "").normalize("NFKC").toLowerCase()
    .replace(/^[\s\-•*]+/gm, "").replace(/\s+/g, "").replace(/[.。]+$/g, "");
  const has = (text, part) => !!norm(part) && norm(text).includes(norm(part));
  const isBlank = row => row?.tableCells?.every(cell => !cellText(cell).trim()
    && cell.content?.length === 1 && cell.content[0]?.paragraph?.elements?.every(el => el.textRun));
  const shownDate = row => cellText(row?.tableCells?.[0]).trim();
  const feeNotice = row => {
    const details = cellText(row.tableCells[1]);
    return /■\s*(?:수강기간|교육비|카드수납|계좌이체)/.test(details)
      && !/\[오늘 확인할 것\]|\*상담 참고사항\*|(?:^|\n)출결\s*[:：]/.test(details);
  };
  const subjectKey = value => {
    const s = norm(value);
    for (const [pattern, subject] of [[/공통수학2|공수2/, "공수2"], [/공통수학1|공수1/, "공수1"],
      [/미적분?2|미적(?:분)?ii\b/, "미적2"], [/미적분?1|미적(?:분)?i\b/, "미적1"],
      [/확률과통계|확통/, "확통"], [/기하/, "기하"], [/대수/, "대수"]]) {
      if (pattern.test(s)) return subject;
    }
    return "";
  };

  const dateKey = row => {
    const first = shownDate(row).split("\n")[0].trim();
    const separated = first.match(/^(?:(20\d{2}|\d{2})\s*(?:[-./]|년)\s*)?(\d{1,2})\s*(?:[-./]|월)\s*(\d{1,2})(?=$|[\s.)일])/);
    if (separated) {
      const [, year, month, day] = separated;
      return `${year ? (year.length === 2 ? "20" + year : year) : "????"}-${month.padStart(2, "0")}-${day.padStart(2, "0")}`;
    }
    const compact = first.match(/^(20\d{2}|\d{2})?(\d{2})(\d{2})(?=$|[\s.)])/);
    if (!compact) return "";
    const [, year, month, day] = compact;
    return `${year ? (year.length === 2 ? "20" + year : year) : "????"}-${month}-${day}`;
  };

  function subjectFromRow(row, record) {
    const dateLine = shownDate(row).split("\n").find(line => /^\s*과목\s*[:：]/.test(line));
    const body = cellText(row.tableCells[1]);
    const title = body.split("\n").find(line => line.startsWith(`[${record.date}]`) && line.includes("/"));
    if (dateLine) return subjectKey(dateLine);
    if (title) return subjectKey(title.split("/").at(-1));
    return record.notes.some(note => norm(note).length > 80 && has(body, note)) ? record.subject : "";
  }

  function inspect(document, record) {
    if (document.documentId !== record.docIds[0] || !document.title?.includes(record.name)
        || document.tabs?.length !== 1 || !document.revisionId) throw Error("document_identity");
    const tab = document.tabs[0];
    const tables = (tab.body?.content ?? []).filter(item => item.table && item.table.tableRows.some(row =>
      row.tableCells.some(cell => cellText(cell).includes("상담일자 / 상담자 / 세부내용"))));
    if (tables.length !== 1 || !tab.tabId) throw Error("counsel_table");
    const element = tables[0];
    const rows = element.table.tableRows;
    const header = rows.findIndex(row => row.tableCells.some(cell => cellText(cell).includes("상담일자 / 상담자 / 세부내용")));
    if (header <= 0 || !rows.slice(0, header).some(row => row.tableCells.some(cell => cellText(cell).trim() === record.name))) {
      throw Error("student_name_in_doc");
    }
    return {tab, element, rows, header, revision: document.revisionId};
  }

  async function read(record) {
    const result = await tools.mcp__codex_apps__google_drive_get_document({document_id: record.docIds[0], fields});
    if (result.isError) throw Error("docs_read");
    return inspect(result.structuredContent, record);
  }

  async function write(record, revision, requests) {
    const result = await tools.mcp__codex_apps__google_drive_batch_update_document({
      document_id: record.docIds[0], write_control: {requiredRevisionId: revision}, requests,
    });
    return !result.isError;
  }

  function makeText(base, record) {
    const parts = [], holds = [];
    if (!/^\s*출결\s*[:：]/m.test(base)) parts.push("출결: 출석");
    else if (!/^\s*출결\s*[:：]\s*출석/m.test(base)) holds.push("attendance");
    for (const note of record.notes) {
      if (has(base, note) || parts.some(part => has(part, note))) continue;
      if (note.split("\n").some(line => /^\s*[-•]\s+/.test(line) && has(base, line))) holds.push("overlapping_notes");
      else parts.push(note);
    }
    for (const [label, values, key] of [["테스트", record.tests, "tests"], ["진도", record.progress, "progress"]]) {
      const exact = text => text.normalize("NFC").trim().replace(/[ \t]+/g, " ");
      const lines = base.split(/\r?\n/).map(exact);
      const field = new RegExp("^" + label + "(?: (?:기록|결과))?\\s*[:：]\\s*(.*)$");
      const missing = [...new Set(values)].filter(value => {
        const wanted = value.split(/\r?\n/).map(exact);
        return !lines.some((line, i) => {
          const match = field.exec(line);
          return match && exact(match[1]) === wanted[0] &&
            wanted.slice(1).every((part, j) => lines[i + j + 1] === part);
        });
      });
      if (!missing.length) continue;
      if (new RegExp(`^\\s*${label}(?: 기록| 결과|\\([^)]*\\))?\\s*[:：]`, "m").test(base)) holds.push(key);
      else parts.push(missing.map(value => `${label}: ${value}`).join("\n"));
    }
    const homework = record.homework.filter(value => !has(base, value));
    if (homework.length) {
      if (/^\s*숙제\s*[:：]/m.test(base)) holds.push("homework");
      else parts.push(`숙제:\n${homework.join("\n")}`);
    }
    return {addition: parts.join("\n\n").trim(), holds};
  }

  function insert(tab, cell, text) {
    const index = cell.content?.[0]?.startIndex;
    if (!Number.isInteger(index)) throw Error("cell_index");
    return {insertText: {location: {index, tabId: tab.tabId}, text}};
  }

  return async function processRecord(record) {
    if (record.preflight !== "ready" || record.docIds.length !== 1) throw Error("source_preflight");
    const before = await read(record);
    const peers = before.rows.slice(before.header + 1).flatMap((row, i) => {
      const day = dateKey(row);
      return (day === record.date || day === "????" + record.date.slice(4)) && !feeNotice(row)
        ? [{row, index: i + before.header + 1, day, subject: subjectFromRow(row, record)}] : [];
    });
    if (peers.some(peer => peer.day !== record.date || !peer.subject)) throw Error("same_day_subject_or_year");
    const matches = peers.filter(peer => peer.subject === record.subject);
    if (matches.length > 1) throw Error("multiple_same_day_rows");
    const existing = matches[0];
    const base = existing ? cellText(existing.row.tableCells[1]) : "";
    const {addition, holds} = makeText(base, record);
    if (!addition) return {status: holds.length ? "partial" : "already", holds};
    let index, operations, current = before, newRow = false;
    const dateCell = `${record.date}\n과목: ${record.subject}`;

    if (existing) {
      index = existing.index;
      const last = existing.row.tableCells[1].content.at(-1);
      if (!last?.paragraph?.elements?.every(el => el.textRun) || !base.endsWith("\n") || !Number.isInteger(last.endIndex)) {
        throw Error("existing_cell_layout");
      }
      operations = [{insertText: {location: {index: last.endIndex - 1, tabId: before.tab.tabId}, text: `\n\n${addition}`}}];
    } else {
      index = Math.max(before.header, before.rows.findLastIndex((row, i) => i > before.header && !isBlank(row))) + 1;
      let row = before.rows[index];
      if (!row) {
        const spot = {tableStartLocation: {index: before.element.startIndex, tabId: before.tab.tabId}, rowIndex: index - 1, columnIndex: 0};
        if (!await write(record, before.revision, [{insertTableRow: {tableCellLocation: spot, insertBelow: true}}])) {
          throw Error("insert_row_not_confirmed");
        }
        onScaffold(record.group, true);
        newRow = true;
        current = await read(record);
        if (current.rows.length !== index + 1 || !before.rows.every((prior, i) => same(prior, current.rows[i]))
            || !same(otherBody(before), otherBody(current))) throw Error("unexpected_new_row_layout");
        row = current.rows[index];
      }
      if (!isBlank(row) || row.tableCells.length !== 13) throw Error("empty_row_layout");
      operations = [insert(current.tab, row.tableCells[1], addition), insert(current.tab, row.tableCells[0], dateCell)];
      if (row.tableCells[1].tableCellStyle?.columnSpan !== 12) {
        if (!newRow || !row.tableCells.every(cell => (cell.tableCellStyle?.columnSpan ?? 1) === 1
          && (cell.tableCellStyle?.rowSpan ?? 1) === 1)) throw Error("empty_row_spans");
        const spot = {tableStartLocation: {index: current.element.startIndex, tabId: current.tab.tabId}, rowIndex: index, columnIndex: 1};
        operations.push({mergeTableCells: {tableRange: {tableCellLocation: spot, rowSpan: 1, columnSpan: 12}}});
      }
    }

    const accepted = await write(record, current.revision, operations);
    const after = await read(record);
    const row = after.rows[index];
    const text = cellText(row?.tableCells?.[1]);
    if (!row || after.rows.length !== before.rows.length + (newRow ? 1 : 0)
        || !same(otherBody(before), otherBody(after))
        || !before.rows.every((prior, i) => i === index && !newRow || same(prior, after.rows[i]))
        || (existing ? text !== base.slice(0, -1) + `\n\n${addition}\n`
          : text.trim() !== addition || shownDate(row) !== dateCell || row.tableCells[1].tableCellStyle?.columnSpan !== 12)
        || norm(text).split(norm(addition)).length !== 2) throw Error(accepted ? "readback_not_confirmed" : "write_not_confirmed");
    if (existing && (!same(existing.row.tableCells.filter((_, i) => i !== 1), row.tableCells.filter((_, i) => i !== 1))
        || !same(existing.row.tableCells[1].content.slice(0, -1), row.tableCells[1].content.slice(0, existing.row.tableCells[1].content.length - 1)))) {
      throw Error("prior_content_structure");
    }
    onScaffold(record.group, false);
    return {status: holds.length ? "partial" : "saved", holds};
  };
};
