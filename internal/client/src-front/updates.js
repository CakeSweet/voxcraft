import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { check } from "@tauri-apps/plugin-updater";
import {
    formatDownloadProgressText,
    isRpmTarget,
    resolveUpdateAction,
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
        const hasUpdate = Boolean(available);
        const isReady = hasUpdate && Boolean(ready);
        triggerButton.classList.toggle("has-update", hasUpdate);
        triggerButton.classList.toggle("is-ready", isReady);
        triggerButton.dataset.updateVersion = hasUpdate && version ? version : "";
        if (isReady && version) {
            triggerButton.title = `Atualização v${version} pronta para instalar`;
        } else if (hasUpdate && version) {
            triggerButton.title = `Nova versão v${version} disponível`;
        } else {
            triggerButton.removeAttribute("title");
        }
    };

    async function performDownload() {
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
                    setAction("Instalar e reiniciar", resolveUpdateAction({ hasUpdate: true, isDownloaded }));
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
            status.textContent = `A versão ${update.version} foi baixada e verificada. Clique em Instalar e reiniciar para aplicar.`;
            setAction("Instalar e reiniciar", resolveUpdateAction({ hasUpdate: true, isDownloaded }));
        } catch (error) {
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
                setAction("Verificar novamente", resolveUpdateAction({ hasUpdate: false, isDownloaded }));
                return;
            }

            syncTriggerBadge({ available: true, ready: false, version: update.version });
            status.textContent = `A versão ${update.version} está disponível. Clique abaixo para baixar a atualização.`;
            setAction(
                `Baixar atualização ${update.version}`,
                resolveUpdateAction({ hasUpdate: true, isDownloaded }),
            );

            if (shouldAutoDownloadOnCheck({ auto, hasUpdate: true, isDownloaded })) {
                await performDownload();
            }
        } catch (error) {
            syncTriggerBadge();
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

    let isInstalled = false;

    async function restartAfterInstall() {
        if (busy) return;

        busy = true;
        button.disabled = true;
        let restarting = false;
        try {
            status.textContent = "Atualização instalada. Reiniciando…";
            setAction("Reiniciando…", "restart");
            await invoke("restart_app");
            restarting = true;
        } catch (error) {
            const message = String(error);
            status.textContent = `Atualização instalada, mas não foi possível reiniciar automaticamente: ${message}. Feche e abra o VoxCraft Studio novamente.`;
            setAction("Tentar reiniciar novamente", "restart");
        } finally {
            if (!restarting) {
                busy = false;
                button.disabled = false;
            }
        }
    }

    async function installUpdate() {
        if (busy || !update || !isDownloaded) return;

        busy = true;
        button.disabled = true;
        let restarting = false;
        try {
            status.textContent = "Instalando a atualização…";
            setAction("Instalando…", "install");
            if (isRpmTarget(currentTarget)) {
                await invoke("install_rpm_update");
            } else {
                await update.install();
            }
            isInstalled = true;
            status.textContent = "Atualização instalada. Reiniciando…";
            setAction("Reiniciando…", "restart");
            await invoke("restart_app");
            restarting = true;
        } catch (error) {
            const message = String(error);
            if (isInstalled) {
                status.textContent = `Atualização instalada, mas não foi possível reiniciar automaticamente: ${message}. Feche e abra o VoxCraft Studio novamente.`;
                setAction("Tentar reiniciar novamente", "restart");
            } else {
                status.textContent = `Não foi possível instalar a atualização: ${message}`;
                if (isRpmTarget(currentTarget) && /não foi encontrado|baixe a atualização novamente/i.test(message)) {
                    isDownloaded = false;
                    setAction("Baixar atualização novamente", "download");
                } else {
                    setAction("Tentar instalar novamente", "install");
                }
            }
        } finally {
            if (!restarting) {
                busy = false;
                button.disabled = false;
            }
        }
    }

    button.addEventListener("click", () => {
        if (button.dataset.action === "restart") {
            void restartAfterInstall();
        } else if (button.dataset.action === "install") {
            void installUpdate();
        } else if (button.dataset.action === "download") {
            void downloadUpdate();
        } else {
            void checkForUpdates();
        }
    });

    status.textContent = "O app verifica novas versões ao iniciar e apenas avisa quando houver atualização disponível.";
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
