const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("deskUpdater", {
  getVersion: () => ipcRenderer.invoke("get-app-version"),
  checkForUpdates: () => ipcRenderer.invoke("check-for-updates"),
  restartToUpdate: () => ipcRenderer.send("restart-to-update"),
  openReleasesPage: () => ipcRenderer.send("open-releases-page"),
  onUpdateStatus: (callback) => {
    ipcRenderer.on("update-status", (_event, data) => callback(data));
  },
});