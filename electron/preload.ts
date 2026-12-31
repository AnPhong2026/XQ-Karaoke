import { contextBridge, ipcRenderer } from "electron";

contextBridge.exposeInMainWorld("xqApi", {
  getBackendUrl: (): Promise<string> => ipcRenderer.invoke("get-backend-url"),
  openExternal: (url: string): Promise<void> => ipcRenderer.invoke("open-external", url),
});
