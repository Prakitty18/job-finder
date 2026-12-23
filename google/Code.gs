/**
 * RoleRadar's Google Sheet: keeps the list of jobs.
 *
 * Setup steps are in README.md. Script properties needed (Project Settings > Script properties):
 *   SECRET, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
 */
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
  sendTelegram('✅ RoleRadar is connected.');
}

function doGet() {
  return ContentService.createTextOutput('RoleRadar is running.');
}

// ---- helpers ----

function properties() {
  return PropertiesService.getScriptProperties();
}

function sendTelegram(text) {
  const token = properties().getProperty('TELEGRAM_BOT_TOKEN');
  UrlFetchApp.fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
    method: 'post', contentType: 'application/json',
    payload: JSON.stringify({ chat_id: properties().getProperty('TELEGRAM_CHAT_ID'), text }),
  });
}
