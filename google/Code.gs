/**
 * RoleRadar's Google Sheet: keeps the list of jobs and warns you when the search stops running.
 * It lives outside GitHub on purpose: something that watches GitHub must not depend on GitHub.
 *
 * Setup steps are in README.md. Script properties needed (Project Settings > Script properties):
 *   SECRET, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
 */
const LATE_AFTER_HOURS = 5; // the search runs every 3 hours
const REMIND_EVERY_HOURS = 24;
const HOUR = 60 * 60 * 1000;

// Sheet heading -> name used by the Python side. Columns can be moved, but not renamed.
const COLUMNS = {
  'First seen': 'first_seen', 'Score': 'score', 'Fits': 'fits', 'Title': 'title', 'Company': 'company',
  'Location': 'location', 'Posted': 'posted', 'Link': 'link', 'Status': 'status', 'Notes': 'notes', 'Why': 'why',
  'You have': 'have', 'Gaps': 'gaps', 'Alerted at': 'alerted_at', 'ID': 'id',
};
const STATUSES = ['New', 'Applied', 'Interview', 'Offer', 'Rejected', 'Not interested'];

/** Run this once by hand. It is safe to run again. */
function setup() {
  const book = SpreadsheetApp.getActive();
  if (!book.getSheetByName('Listings')) {
    const sheet = book.insertSheet('Listings', 0);
    const headings = Object.keys(COLUMNS);
    sheet.getRange(1, 1, 1, headings.length).setValues([headings]).setFontWeight('bold');
    sheet.setFrozenRows(1);
    const statusRule = SpreadsheetApp.newDataValidation().requireValueInList(STATUSES, true).build();
    sheet.getRange(2, headings.indexOf('Status') + 1, sheet.getMaxRows() - 1, 1).setDataValidation(statusRule);
  }
  if (!book.getSheetByName('Runs')) {
    const runs = book.insertSheet('Runs');
    runs.appendRow(['Finished', 'Jobs checked', 'New jobs', 'Companies not reached']);
    runs.setFrozenRows(1);
  }
  ScriptApp.getProjectTriggers()
    .filter((trigger) => trigger.getHandlerFunction() === 'checkLate')
    .forEach((trigger) => ScriptApp.deleteTrigger(trigger));
  ScriptApp.newTrigger('checkLate').timeBased().everyHours(1).create();
  properties().setProperty('LAST_RUN', String(Date.now()));
  sendTelegram('✅ RoleRadar is connected. You will hear from me here if the job search runs late.');
}

function doGet() {
  return ContentService.createTextOutput('RoleRadar is running.');
}

function doPost(event) {
  let answer;
  const lock = LockService.getScriptLock();
  try {
    const request = JSON.parse(event.postData.contents);
    const secret = properties().getProperty('SECRET');
    if (!secret || request.secret !== secret) throw new Error('wrong secret');
    lock.waitLock(30000);
    const actions = { known, add, pending, mark_alerted: markAlerted, check_in: checkIn };
    if (!Object.keys(actions).includes(request.action)) throw new Error('unknown action');
    answer = Object.assign({ ok: true }, actions[request.action](request));
  } catch (error) {
    answer = { ok: false, error: String(error.message || error) };
  } finally {
    lock.releaseLock();
  }
  return ContentService.createTextOutput(JSON.stringify(answer)).setMimeType(ContentService.MimeType.JSON);
}

function known() {
  const { rows } = readListings();
  return {
    link: SpreadsheetApp.getActive().getUrl(),
    rows: rows.filter((row) => row.id).map((row) => [row.id, toIso(row.first_seen)]),
  };
}

function add(request) {
  const { sheet, names, rows } = readListings();
  const existing = new Set(rows.map((row) => row.id));
  const fresh = request.rows.filter((row) => !existing.has(row.id)); // a retry must not add twice
  if (fresh.length) {
    const values = fresh.map((row) => names.map((name) => plainText(name === 'status' ? 'New' : row[name])));
    const start = sheet.getLastRow() + 1;
    const missing = start + values.length - 1 - sheet.getMaxRows();
    if (missing > 0) sheet.insertRowsAfter(sheet.getMaxRows(), missing);
    sheet.getRange(start, 1, values.length, names.length).setValues(values);
  }
  return { added: fresh.length };
}

function pending() {
  return { rows: readListings().rows.filter((row) => row.id && !row.alerted_at) };
}

function markAlerted(request) {
  const { sheet, names, rows } = readListings();
  const ids = new Set(request.ids);
  if (!rows.length) return {};
  const column = rows.map((row) => [ids.has(row.id) ? request.at : row.alerted_at]);
  sheet.getRange(2, names.indexOf('alerted_at') + 1, column.length, 1).setValues(column);
  return {};
}

function checkIn(request) {
  const runs = SpreadsheetApp.getActive().getSheetByName('Runs');
  runs.appendRow([new Date(), request.checked, request.new, request.unreachable]);
  if (runs.getLastRow() > 1000) runs.deleteRows(2, 500);
  const wasLate = properties().getProperty('WARNED_AT');
  properties().setProperty('LAST_RUN', String(Date.now()));
  properties().deleteProperty('WARNED_AT');
  if (wasLate) sendTelegram('✅ The job search is running again.');
  return {};
}

/** Runs every hour by itself. */
function checkLate() {
  const now = Date.now();
  const lastRun = Number(properties().getProperty('LAST_RUN'));
  const warnedAt = Number(properties().getProperty('WARNED_AT') || 0);
  if (now - lastRun < LATE_AFTER_HOURS * HOUR || now - warnedAt < REMIND_EVERY_HOURS * HOUR) return;
  const hours = Math.floor((now - lastRun) / HOUR);
  sendTelegram(`⚠️ The job search has not finished a run for ${hours} hours. GitHub may be delayed, or the run is failing. ` +
    'Open the Actions tab of your repository to check, or press "Run workflow" there.');
  properties().setProperty('WARNED_AT', String(now));
}

// ---- helpers ----

function properties() {
  return PropertiesService.getScriptProperties();
}

function readListings() {
  const sheet = SpreadsheetApp.getActive().getSheetByName('Listings');
  if (!sheet) throw new Error('run setup() first');
  const values = sheet.getRange(1, 1, Math.max(sheet.getLastRow(), 1), sheet.getLastColumn()).getValues();
  const names = values[0].map((heading) => COLUMNS[heading] || '');
  Object.keys(COLUMNS).forEach((heading) => {
    if (!values[0].includes(heading)) throw new Error(`the "${heading}" column is missing from Listings`);
  });
  const rows = values.slice(1).map((line) => {
    const row = {};
    names.forEach((name, index) => { if (name) row[name] = line[index]; });
    return row;
  });
  return { sheet, names, rows };
}

function toIso(value) {
  return value instanceof Date ? value.toISOString() : String(value || new Date(0).toISOString());
}

/** Job ads are written by strangers, so text that looks like a formula must stay text. */
function plainText(value) {
  if (value === undefined || value === null) return '';
  return typeof value === 'string' && /^[=+\-@]/.test(value) ? `'${value}` : value;
}

function sendTelegram(text) {
  const token = properties().getProperty('TELEGRAM_BOT_TOKEN');
  UrlFetchApp.fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
    method: 'post', contentType: 'application/json',
    payload: JSON.stringify({ chat_id: properties().getProperty('TELEGRAM_CHAT_ID'), text }),
  });
}
