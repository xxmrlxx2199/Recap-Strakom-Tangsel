/**
 * Tempel kode ini di Google Spreadsheet Dummy -> Extensions -> Apps Script -> Deploy -> New deployment -> Web app
 * Execute as: Me | Who has access: Anyone
 * Opsional keamanan tambahan: tambahkan Script Property bernama SYNC_SECRET dan isi APPS_SCRIPT_SECRET di .env lokal.
 */
function doPost(e) {
  try {
    var payload = JSON.parse(e.postData.contents);
    var expectedSecret = PropertiesService.getScriptProperties().getProperty("SYNC_SECRET");
    if (expectedSecret && payload.secret !== expectedSecret) {
      return ContentService
        .createTextOutput(JSON.stringify({ ok: false, error: "Unauthorized" }))
        .setMimeType(ContentService.MimeType.JSON);
    }

    var sheets = payload.sheets || {};
    var ss = SpreadsheetApp.getActiveSpreadsheet();

    Object.keys(sheets).forEach(function (name) {
      var rows = sheets[name];
      var sh = ss.getSheetByName(name) || ss.insertSheet(name);
      sh.clearContents();
      if (rows && rows.length > 0) {
        sh.getRange(1, 1, rows.length, rows[0].length).setValues(rows);
        sh.setFrozenRows(1);
        sh.getRange(1, 1, 1, rows[0].length).setFontWeight("bold");
        if (name === "Gabungan_Konten" && rows.length > 1) {
          sh.setRowHeights(2, rows.length - 1, 68);
        }
      }
    });

    return ContentService
      .createTextOutput(JSON.stringify({ ok: true, url: ss.getUrl() }))
      .setMimeType(ContentService.MimeType.JSON);
  } catch (err) {
    return ContentService
      .createTextOutput(JSON.stringify({ ok: false, error: String(err) }))
      .setMimeType(ContentService.MimeType.JSON);
  }
}
