import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { check } from "@tauri-apps/plugin-updater";
import {
    formatDownloadProgressText,
    isRpmTarget,
    shouldAutoDownloadOnCheck,
} from "./updates-logic.js";

const isTauriRuntime = () => "__TAURI_INTERNALS__" in window;

export function setupUpdater() {
    const status = document.querySelector("#update-status");
    const button = document.querySelector("#check-updates");
    const triggerButton = document.querySelector("#open-updates");
    let update = null;
    let currentTarget = null;
    let isDownloaded = false;
    let busy = false;

    const setAction = (label, action) => {
        button.textContent = label;
        button.dataset.action = action;
    };

    const syncTriggerBadge = ({ available = false, ready = false, version = "" } = {}) => {
        if (!triggerButton) return;
        triggerButton.classList.toggle("has-update", Boolean(available));
        triggerButton.classList.toggle("is-ready", Boolean(ready));
        triggerButton.dataset.updateVersion = available && version ? version : "";
    };

    async function performDownload({ silentFallback = false } = {}) {
        if (!update) return;

        let downloaded = 0;
        let contentLength = 0;
        status.textContent = `Baixando a versão ${update.version}…`;
        setAction("Baixando…", "download");

        try {
            if (isRpmTarget(currentTarget)) {
                let unlisten = null;
                try {
                    unlisten = await listen("voxcraft-update-progress", (event) => {
                        const payload = event?.payload;
                        if (!payload || typeof payload !== "object") return;
                        if (payload.event === "Started") {
                            contentLength = payload.data?.contentLength ?? 0;
                        } else if (payload.event === "Progress") {
                            downloaded = payload.data?.downloaded ?? downloaded;
                            contentLength = payload.data?.contentLength ?? contentLength;
                            status.textContent = formatDownloadProgressText(downloaded, contentLength);
                        }
                    });
                } catch {
                    unlisten = null;
                }

                try {
                    const rpmInfo = await invoke("download_rpm_update", { target: currentTarget });
                    if (!rpmInfo) {
                        update = null;
                        isDownloaded = false;
                        syncTriggerBadge();
                        status.textContent = "O VoxCraft Studio já está atualizado.";
                        setAction("Verificar novamente", "check");
                        return;
                    }
                    isDownloaded = true;
                    const readyVersion = rpmInfo.version || update.version;
                    syncTriggerBadge({ available: true, ready: true, version: readyVersion });
                    status.textContent = `A versão ${readyVersion} foi baixada e verificada. Clique em Instalar e reiniciar para aplicar.`;
                    setAction("Instalar e reiniciar", "install");
                    return;
                } finally {
                    if (typeof unlisten === "function") {
                        unlisten();
                    }
                }
            }

            await update.download((event) => {
                if (event.event === "Started") {
                    contentLength = event.data.contentLength ?? 0;
                } else if (event.event === "Progress") {
                    downloaded += event.data.chunkLength;
                    status.textContent = formatDownloadProgressText(downloaded, contentLength);
                }
            });
            isDownloaded = true;
            syncTriggerBadge({ available: true, ready: true, version: update.version });
            status.textContent = `A versão ${update.version} foi baixada. Você pode instalar e reiniciar agora ou fechar para instalar depois.`;
            setAction("Instalar e reiniciar", "install");
        } catch (error) {
            if (silentFallback && update) {
                status.textContent = `A versão ${update.version} está disponível.`;
                setAction(`Baixar atualização ${update.version}`, "download");
                return;
            }
            status.textContent = `Não foi possível baixar a atualização: ${String(error)}`;
            setAction("Tentar baixar novamente", "download");
        }
    }

    async function checkForUpdates({ auto = false } = {}) {
        if (busy) return;

        if (!isTauriRuntime()) {
            syncTriggerBadge();
            status.textContent = "As atualizações ficam disponíveis na versão desktop.";
            setAction("Verificar agora", "check");
            return;
        }

        busy = true;
        button.disabled = true;
        status.textContent = "Verificando atualizações…";
        setAction("Verificando…", "check");

        try {
            if (!(await invoke("updater_is_configured"))) {
                update = null;
                currentTarget = null;
                syncTriggerBadge();
                status.textContent =
                    "O atualizador será habilitado nos builds assinados de produção.";
                setAction("Verificar novamente", "check");
                return;
            }

            const target = await invoke("updater_target");
            currentTarget = target;
            if (!target) {
                update = null;
                syncTriggerBadge();
                status.textContent =
                    "Atualizações automáticas estão disponíveis para instalações .deb e .rpm.";
                setAction("Verificar novamente", "check");
                return;
            }

            update = await check({ target });
            isDownloaded = false;

            if (!update) {
                syncTriggerBadge();
                status.textContent = "O VoxCraft Studio já está atualizado.";
                setAction("Verificar novamente", "check");
                return;
            }

            syncTriggerBadge({ available: true, ready: false, version: update.version });
            status.textContent = `A versão ${update.version} está disponível.`;
            setAction(`Baixar atualização ${update.version}`, "download");

            if (shouldAutoDownloadOnCheck({ auto, hasUpdate: true, isDownloaded })) {
                await performDownload({ silentFallback: true });
            }
        } catch (error) {
            status.textContent = `Não foi possível verificar atualizações: ${String(error)}`;
            setAction("Tentar novamente", "check");
        } finally {
            busy = false;
            button.disabled = false;
        }
    }

    async function downloadUpdate() {
        if (busy || !update) return;

        busy = true;
        button.disabled = true;
        try {
            await performDownload();
        } finally {
            busy = false;
            button.disabled = false;
        }
    }

    async function installUpdate() {
        if (busy || !update || !isDownloaded) return;

        busy = true;
        button.disabled = true;
        try {
            status.textContent = "Instalando a atualização…";
            setAction("Instalando…", "install");
            if (isRpmTarget(currentTarget)) {
                await invoke("install_rpm_update");
            } else {
                await update.install();
            }
            status.textContent = "Atualização instalada. Reiniciando…";
            await invoke("restart_app");
        } catch (error) {
            const message = String(error);
            status.textContent = `Não foi possível instalar a atualização: ${message}`;
            if (isRpmTarget(currentTarget) && /não foi encontrado|baixe a atualização novamente/i.test(message)) {
                isDownloaded = false;
                setAction("Baixar atualização novamente", "download");
            } else {
                setAction("Tentar instalar novamente", "install");
            }
        } finally {
            busy = false;
            button.disabled = false;
        }
    }

    button.addEventListener("click", () => {
        if (button.dataset.action === "install") {
            void installUpdate();
        } else if (button.dataset.action === "download") {
            void downloadUpdate();
        } else {
            void checkForUpdates();
        }
    });

    status.textContent = "As atualizações são verificadas automaticamente ao iniciar.";
    setAction("Verificar agora", "check");

    if (import.meta.env.PROD) {
        const idleWindow = window;
        if (typeof idleWindow.requestIdleCallback === "function") {
            idleWindow.requestIdleCallback(() => void checkForUpdates({ auto: true }), {
                timeout: 4000,
            });
        } else {
            window.setTimeout(() => void checkForUpdates({ auto: true }), 1200);
        }
    }
}
