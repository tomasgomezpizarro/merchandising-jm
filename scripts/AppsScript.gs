// Apps Script para "Datos Merchandising"
// Setup:
//   1) Pegar este código en Extensions > Apps Script (reemplaza Code.gs).
//   2) Project Settings > Script properties > agregar:
//        GH_TOKEN = <fine-grained PAT con permiso Actions:Read+Write sobre el repo>
//   3) Recargar el sheet. Aparece el menú "🚀 Catálogo".

const REPO = "tomasgomezpizarro/merchandising-jm";
const WORKFLOW_FILE = "build-and-deploy.yml";
const SITE_URL = "https://tomasgomezpizarro.github.io/merchandising-jm/";

function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu("🚀 Catálogo")
    .addItem("Publicar cambios al sitio", "publishSite")
    .addItem("Ver último build", "showLastRun")
    .addSeparator()
    .addItem("Abrir sitio", "openSite")
    .addToUi();
}

function publishSite() {
  const token = PropertiesService.getScriptProperties().getProperty("GH_TOKEN");
  if (!token) {
    SpreadsheetApp.getUi().alert("Falta el Script Property GH_TOKEN.");
    return;
  }
  const url = `https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW_FILE}/dispatches`;
  const res = UrlFetchApp.fetch(url, {
    method: "post",
    contentType: "application/json",
    headers: { Authorization: "Bearer " + token, Accept: "application/vnd.github+json" },
    payload: JSON.stringify({ ref: "main" }),
    muteHttpExceptions: true,
  });
  const code = res.getResponseCode();
  if (code === 204) {
    SpreadsheetApp.getActiveSpreadsheet().toast(
      "Build disparado. El sitio se actualiza en ~30-50 segundos.",
      "✅ Publicado",
      6
    );
  } else {
    SpreadsheetApp.getUi().alert("Error " + code + ": " + res.getContentText());
  }
}

function showLastRun() {
  const token = PropertiesService.getScriptProperties().getProperty("GH_TOKEN");
  if (!token) {
    SpreadsheetApp.getUi().alert("Falta GH_TOKEN.");
    return;
  }
  const url = `https://api.github.com/repos/${REPO}/actions/runs?per_page=1`;
  const res = UrlFetchApp.fetch(url, {
    headers: { Authorization: "Bearer " + token, Accept: "application/vnd.github+json" },
    muteHttpExceptions: true,
  });
  const run = JSON.parse(res.getContentText()).workflow_runs[0];
  if (!run) {
    SpreadsheetApp.getUi().alert("Sin runs aún.");
    return;
  }
  const status = run.status === "completed" ? run.conclusion : run.status;
  const when = new Date(run.created_at).toLocaleString("es-AR");
  SpreadsheetApp.getUi().alert(`Último build: ${status}\n${when}\n\n${run.html_url}`);
}

function openSite() {
  const html = HtmlService.createHtmlOutput(
    `<script>window.open("${SITE_URL}", "_blank"); google.script.host.close();</script>`
  ).setWidth(80).setHeight(40);
  SpreadsheetApp.getUi().showModalDialog(html, "Abriendo sitio...");
}
