const { app, BrowserWindow, ipcMain, shell } = require("electron");
const { autoUpdater } = require("electron-updater");
const { spawn } = require("child_process");
const path = require("path");
const http = require("http");

const RELEASES_URL = "https://github.com/jadenfrazier12/trading-desk/releases";

let pythonProcess = null;
let mainWindow = null;

function sendUpdateStatus(status, message, version = null) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send("update-status", { status, message, version });
  }
}

function setupAutoUpdater() {
  autoUpdater.autoDownload = true;
  autoUpdater.autoInstallOnAppQuit = true;
  autoUpdater.crossOriginHeaders = () => [];

  autoUpdater.on("checking-for-update", () => {
    sendUpdateStatus("checking", "Checking for updates...");
  });

  autoUpdater.on("update-available", (info) => {
    sendUpdateStatus("downloading", `Downloading v${info.version}...`, info.version);
  });

  autoUpdater.on("update-not-available", () => {
    sendUpdateStatus("idle", `v${app.getVersion()} is up to date`);
  });

  autoUpdater.on("download-progress", (p) => {
    sendUpdateStatus("downloading", `Downloading update: ${Math.round(p.percent)}%`);
  });

  autoUpdater.on("update-downloaded", (info) => {
    sendUpdateStatus(
      "ready",
      `version ${info.version} is ready: restart when your positions are flat`,
      info.version
    );
  });

  autoUpdater.on("error", (err) => {
    sendUpdateStatus("error", `Update check failed (${err.message.slice(0, 60)})`);
  });
}

function startPythonBackend() {
  const pythonExe = path.join(__dirname, ".venv", "Scripts", "python.exe");
  pythonProcess = spawn(
    pythonExe,
    ["-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000"],
    { cwd: __dirname, stdio: "inherit" }
  );

  pythonProcess.on("error", (err) => {
    console.error("Failed to start Python backend:", err);
  });
}

function waitForBackend(url, retries = 30) {
  return new Promise((resolve, reject) => {
    const check = (attemptsLeft) => {
      http
        .get(url, (res) => {
          if (res.statusCode === 200) resolve();
          else retry(attemptsLeft);
        })
        .on("error", () => retry(attemptsLeft));
    };

    const retry = (attemptsLeft) => {
      if (attemptsLeft <= 0) return reject(new Error("Backend did not start in time."));
      setTimeout(() => check(attemptsLeft - 1), 300);
    };

    check(retries);
  });
}

async function createWindow() {
  startPythonBackend();

  try {
    await waitForBackend("http://127.0.0.1:8000/api/status");
  } catch (err) {
    console.error(err.message);
  }

  mainWindow = new BrowserWindow({
    width: 1480,
    height: 920,
    backgroundColor: "#090a0d",
    webPreferences: {
      webviewTag: true,
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  mainWindow.loadURL("http://127.0.0.1:8000");
  mainWindow.show();
  mainWindow.focus();

  setupAutoUpdater();
  if (app.isPackaged) {
    autoUpdater.checkForUpdatesAndNotify();
  }
}

ipcMain.handle("get-app-version", () => app.getVersion());

ipcMain.handle("check-for-updates", async () => {
  if (!app.isPackaged) {
    sendUpdateStatus("dev", `Dev mode (v${app.getVersion()}) — build installer to test auto-update`);
    return { packaged: false };
  }
  await autoUpdater.checkForUpdates();
  return { packaged: true };
});

ipcMain.on("restart-to-update", () => {
  stopPythonBackend();
  autoUpdater.quitAndInstall();
});

ipcMain.on("open-releases-page", () => {
  shell.openExternal(RELEASES_URL);
});

function stopPythonBackend() {
  if (pythonProcess) {
    pythonProcess.kill();
    pythonProcess = null;
  }
}

app.whenReady().then(createWindow);
app.on("before-quit", stopPythonBackend);
app.on("window-all-closed", () => {
  stopPythonBackend();
  if (process.platform !== "darwin") app.quit();
});