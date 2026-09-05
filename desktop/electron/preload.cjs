const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("guadan", {
  getEnginePort: () => ipcRenderer.invoke("engine:port"),
  getEngineSlot: () => ipcRenderer.invoke("engine:slot"),
  openDataDir: () => ipcRenderer.invoke("app:open-data-dir"),
});
