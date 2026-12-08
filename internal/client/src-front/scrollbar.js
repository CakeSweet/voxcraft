import {
    computeClippedViewportRect,
    computeRailInset,
    computeScrollFromThumbOffset,
    computeThumbMetrics,
    computeTrackClickTarget,
} from "./scrollbar-logic.js";

const SCROLLBAR_SELECTOR = ".custom-scrollbar";
const RAIL_THICKNESS = 12;
const RAIL_INSET = 4;
const CORNER_GAP = 10;
const SCROLL_IDLE_MS = 950;

function isReducedMotionPreferred() {
    return typeof window !== "undefined"
        && typeof window.matchMedia === "function"
        && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function isAxisScrollableStyle(overflowValue) {
    return overflowValue === "auto" || overflowValue === "scroll" || overflowValue === "overlay";
}

function getInnerRect(element) {
    const rect = element.getBoundingClientRect();
    const left = rect.left + element.clientLeft;
    const top = rect.top + element.clientTop;
    const width = Math.max(0, element.clientWidth);
    const height = Math.max(0, element.clientHeight);
    return {
        left,
        top,
        right: left + width,
        bottom: top + height,
        width,
        height,
    };
}

function collectClippingAncestorRects(element, boundaryRoot) {
    const rects = [];
    let current = element.parentElement;
    while (current && current !== document.body && current !== document.documentElement) {
        const style = window.getComputedStyle(current);
        const clips = ["hidden", "clip", "auto", "scroll", "overlay"].includes(style.overflowX)
            || ["hidden", "clip", "auto", "scroll", "overlay"].includes(style.overflowY);
        if (clips) {
            rects.push(getInnerRect(current));
        }
        if (current === boundaryRoot) break;
        current = current.parentElement;
    }
    return rects;
}

function isElementRenderable(element) {
    if (!element.isConnected) return false;
    if (element.hidden || element.closest("[hidden], [inert]")) return false;
    const ownerDialog = element.tagName === "DIALOG" ? element : element.closest("dialog");
    if (ownerDialog && !ownerDialog.hasAttribute("open")) return false;
    const style = window.getComputedStyle(element);
    if (style.display === "none" || style.visibility === "hidden") return false;
    if (element.clientWidth <= 0 || element.clientHeight <= 0) return false;
    return true;
}

function createRailDom(axis) {
    const rail = document.createElement("div");
    rail.className = `vc-scrollbar vc-scrollbar-${axis}`;
    rail.dataset.axis = axis;
    rail.dataset.visible = "false";

    const track = document.createElement("div");
    track.className = "vc-scrollbar-track";

    const thumb = document.createElement("div");
    thumb.className = "vc-scrollbar-thumb";

    const bar = document.createElement("span");
    bar.className = "vc-scrollbar-thumb-bar";

    thumb.append(bar);
    rail.append(track, thumb);
    return { rail, track, thumb };
}

export function setupCustomScrollbars() {
    const appShell = document.querySelector(".app-shell");
    if (!appShell) return () => {};

    const modalLayer = document.querySelector("#modal-layer");

    const workspaceOverlay = document.createElement("div");
    workspaceOverlay.className = "vc-scrollbar-layer";
    workspaceOverlay.setAttribute("aria-hidden", "true");
    appShell.append(workspaceOverlay);

    let modalOverlay = null;
    if (modalLayer) {
        modalOverlay = document.createElement("div");
        modalOverlay.className = "vc-scrollbar-layer vc-scrollbar-layer-modal";
        modalOverlay.setAttribute("aria-hidden", "true");
        modalLayer.append(modalOverlay);
    }

    const entries = new Map();
    let syncRafId = null;

    const scheduleSync = () => {
        if (syncRafId !== null) return;
        syncRafId = window.requestAnimationFrame(() => {
            syncRafId = null;
            for (const entry of entries.values()) {
                entry.update();
            }
        });
    };

    const attachElement = (element) => {
        if (!(element instanceof HTMLElement) || entries.has(element)) return;

        const inModal = Boolean(modalLayer && modalLayer.contains(element));
        const hostLayer = inModal && modalOverlay ? modalOverlay : workspaceOverlay;
        const boundaryRoot = inModal && modalLayer ? modalLayer : appShell;

        const yAxis = createRailDom("y");
        const xAxis = createRailDom("x");
        hostLayer.append(yAxis.rail, xAxis.rail);

        let idleTimer = null;
        let containerHovered = false;
        let railHoveredY = false;
        let railHoveredX = false;
        let dragState = null;

        const metrics = {
            y: { visible: false, size: 0, offset: 0, trackLength: 0 },
            x: { visible: false, size: 0, offset: 0, trackLength: 0 },
        };

        const syncActivityAttributes = () => {
            const scrolling = idleTimer !== null;
            const draggingY = dragState?.axis === "y";
            const draggingX = dragState?.axis === "x";

            yAxis.rail.dataset.active = String(containerHovered || railHoveredY || scrolling || draggingY);
            yAxis.rail.dataset.hover = String(railHoveredY);
            yAxis.rail.dataset.dragging = String(draggingY);

            xAxis.rail.dataset.active = String(containerHovered || railHoveredX || scrolling || draggingX);
            xAxis.rail.dataset.hover = String(railHoveredX);
            xAxis.rail.dataset.dragging = String(draggingX);
        };

        const bumpScrollActivity = () => {
            if (idleTimer !== null) {
                window.clearTimeout(idleTimer);
            }
            idleTimer = window.setTimeout(() => {
                idleTimer = null;
                syncActivityAttributes();
            }, SCROLL_IDLE_MS);
            syncActivityAttributes();
        };

        const hideBoth = () => {
            yAxis.rail.dataset.visible = "false";
            xAxis.rail.dataset.visible = "false";
            metrics.y.visible = false;
            metrics.x.visible = false;
        };

        const update = () => {
            if (!isElementRenderable(element)) {
                hideBoth();
                return;
            }

            const style = window.getComputedStyle(element);
            const allowY = isAxisScrollableStyle(style.overflowY);
            const allowX = isAxisScrollableStyle(style.overflowX);
            if (!allowY && !allowX) {
                hideBoth();
                return;
            }

            const innerRect = getInnerRect(element);
            const ancestorRects = collectClippingAncestorRects(element, boundaryRoot);
            const visibleRect = computeClippedViewportRect(innerRect, ancestorRects);
            if (!visibleRect || visibleRect.width < 24 || visibleRect.height < 24) {
                hideBoth();
                return;
            }

            const hasOverflowY = allowY && element.scrollHeight > element.clientHeight + 1;
            const hasOverflowX = allowX && element.scrollWidth > element.clientWidth + 1;
            if (!hasOverflowY && !hasOverflowX) {
                hideBoth();
                return;
            }

            const reserveCornerY = hasOverflowX ? CORNER_GAP : 0;
            const reserveCornerX = hasOverflowY ? CORNER_GAP : 0;
            const topInsetY = computeRailInset(Number.parseFloat(style.borderTopRightRadius) || 0, RAIL_INSET);
            const bottomInsetY = computeRailInset(Number.parseFloat(style.borderBottomRightRadius) || 0, RAIL_INSET);
            const leftInsetX = computeRailInset(Number.parseFloat(style.borderBottomLeftRadius) || 0, RAIL_INSET);
            const rightInsetX = computeRailInset(Number.parseFloat(style.borderBottomRightRadius) || 0, RAIL_INSET);
            const edgePad = inModal ? 2 : 1;

            if (hasOverflowY) {
                const trackTop = visibleRect.top + topInsetY;
                const trackLength = Math.max(0, visibleRect.height - topInsetY - bottomInsetY - reserveCornerY);
                const computed = computeThumbMetrics({
                    scrollSize: element.scrollHeight,
                    clientSize: element.clientHeight,
                    scrollPos: element.scrollTop,
                    trackLength,
                });
                metrics.y = { ...computed, trackLength };

                if (computed.visible && trackLength >= 20) {
                    const useOutsideGutter = element.dataset.scrollbarGutter === "outside"
                        && visibleRect.right + RAIL_THICKNESS + 1 <= window.innerWidth;
                    const railLeft = useOutsideGutter
                        ? visibleRect.right + 1
                        : visibleRect.right - RAIL_THICKNESS - edgePad;
                    yAxis.rail.dataset.visible = "true";
                    yAxis.rail.style.width = `${RAIL_THICKNESS}px`;
                    yAxis.rail.style.height = `${trackLength}px`;
                    yAxis.rail.style.transform = `translate3d(${Math.round(railLeft)}px, ${Math.round(trackTop)}px, 0)`;
                    yAxis.thumb.style.height = `${computed.size}px`;
                    yAxis.thumb.style.transform = `translate3d(0, ${computed.offset}px, 0)`;
                } else {
                    yAxis.rail.dataset.visible = "false";
                }
            } else {
                yAxis.rail.dataset.visible = "false";
                metrics.y.visible = false;
            }

            if (hasOverflowX) {
                const trackLeft = visibleRect.left + leftInsetX;
                const trackLength = Math.max(0, visibleRect.width - leftInsetX - rightInsetX - reserveCornerX);
                const computed = computeThumbMetrics({
                    scrollSize: element.scrollWidth,
                    clientSize: element.clientWidth,
                    scrollPos: element.scrollLeft,
                    trackLength,
                });
                metrics.x = { ...computed, trackLength };

                if (computed.visible && trackLength >= 20) {
                    const railTop = visibleRect.bottom - RAIL_THICKNESS - edgePad;
                    xAxis.rail.dataset.visible = "true";
                    xAxis.rail.style.width = `${trackLength}px`;
                    xAxis.rail.style.height = `${RAIL_THICKNESS}px`;
                    xAxis.rail.style.transform = `translate3d(${Math.round(trackLeft)}px, ${Math.round(railTop)}px, 0)`;
                    xAxis.thumb.style.width = `${computed.size}px`;
                    xAxis.thumb.style.transform = `translate3d(${computed.offset}px, 0, 0)`;
                } else {
                    xAxis.rail.dataset.visible = "false";
                }
            } else {
                xAxis.rail.dataset.visible = "false";
                metrics.x.visible = false;
            }

            syncActivityAttributes();
        };

        const bindAxisInteractions = (axis, dom) => {
            const onRailEnter = () => {
                if (axis === "y") railHoveredY = true;
                else railHoveredX = true;
                syncActivityAttributes();
            };

            const onRailLeave = () => {
                if (axis === "y") railHoveredY = false;
                else railHoveredX = false;
                syncActivityAttributes();
            };

            const onWheel = (event) => {
                if (dom.rail.dataset.visible !== "true") return;
                event.preventDefault();
                if (axis === "y") {
                    element.scrollBy({ top: event.deltaY, left: event.deltaX, behavior: "auto" });
                } else {
                    const horizontalDelta = event.deltaX !== 0 ? event.deltaX : event.deltaY;
                    element.scrollBy({ left: horizontalDelta, behavior: "auto" });
                }
                bumpScrollActivity();
                scheduleSync();
            };

            const onThumbPointerDown = (event) => {
                if (event.button !== 0) return;
                event.preventDefault();
                event.stopPropagation();

                const axisMetrics = metrics[axis];
                if (!axisMetrics.visible) return;

                dragState = {
                    axis,
                    pointerId: event.pointerId,
                    startPointer: axis === "y" ? event.clientY : event.clientX,
                    startThumbOffset: axisMetrics.offset,
                    trackLength: axisMetrics.trackLength,
                    thumbSize: axisMetrics.size,
                };
                dom.thumb.setPointerCapture(event.pointerId);
                document.documentElement.classList.add("vc-scrollbar-dragging");
                syncActivityAttributes();
            };

            const onThumbPointerMove = (event) => {
                if (!dragState || dragState.axis !== axis || dragState.pointerId !== event.pointerId) return;
                event.preventDefault();
                const currentPointer = axis === "y" ? event.clientY : event.clientX;
                const delta = currentPointer - dragState.startPointer;
                const nextThumbOffset = dragState.startThumbOffset + delta;

                if (axis === "y") {
                    element.scrollTop = computeScrollFromThumbOffset({
                        thumbOffset: nextThumbOffset,
                        trackLength: dragState.trackLength,
                        thumbSize: dragState.thumbSize,
                        scrollSize: element.scrollHeight,
                        clientSize: element.clientHeight,
                    });
                } else {
                    element.scrollLeft = computeScrollFromThumbOffset({
                        thumbOffset: nextThumbOffset,
                        trackLength: dragState.trackLength,
                        thumbSize: dragState.thumbSize,
                        scrollSize: element.scrollWidth,
                        clientSize: element.clientWidth,
                    });
                }
                bumpScrollActivity();
                update();
            };

            const finishDrag = (event) => {
                if (!dragState || dragState.axis !== axis || dragState.pointerId !== event.pointerId) return;
                if (dom.thumb.hasPointerCapture(event.pointerId)) {
                    dom.thumb.releasePointerCapture(event.pointerId);
                }
                dragState = null;
                document.documentElement.classList.remove("vc-scrollbar-dragging");
                syncActivityAttributes();
            };

            const onRailPointerDown = (event) => {
                if (event.button !== 0 || event.target === dom.thumb || dom.thumb.contains(event.target)) {
                    return;
                }
                event.preventDefault();
                const axisMetrics = metrics[axis];
                if (!axisMetrics.visible) return;

                const railRect = dom.rail.getBoundingClientRect();
                const clickOffset = axis === "y"
                    ? event.clientY - railRect.top
                    : event.clientX - railRect.left;
                const behavior = isReducedMotionPreferred() ? "auto" : "smooth";

                if (axis === "y") {
                    const targetTop = computeTrackClickTarget({
                        clickOffset,
                        trackLength: axisMetrics.trackLength,
                        thumbSize: axisMetrics.size,
                        scrollSize: element.scrollHeight,
                        clientSize: element.clientHeight,
                    });
                    element.scrollTo({ top: targetTop, behavior });
                } else {
                    const targetLeft = computeTrackClickTarget({
                        clickOffset,
                        trackLength: axisMetrics.trackLength,
                        thumbSize: axisMetrics.size,
                        scrollSize: element.scrollWidth,
                        clientSize: element.clientWidth,
                    });
                    element.scrollTo({ left: targetLeft, behavior });
                }
                bumpScrollActivity();
                scheduleSync();
            };

            dom.rail.addEventListener("pointerenter", onRailEnter);
            dom.rail.addEventListener("pointerleave", onRailLeave);
            dom.rail.addEventListener("wheel", onWheel, { passive: false });
            dom.rail.addEventListener("pointerdown", onRailPointerDown);
            dom.thumb.addEventListener("pointerdown", onThumbPointerDown);
            dom.thumb.addEventListener("pointermove", onThumbPointerMove);
            dom.thumb.addEventListener("pointerup", finishDrag);
            dom.thumb.addEventListener("pointercancel", finishDrag);

            return () => {
                dom.rail.removeEventListener("pointerenter", onRailEnter);
                dom.rail.removeEventListener("pointerleave", onRailLeave);
                dom.rail.removeEventListener("wheel", onWheel);
                dom.rail.removeEventListener("pointerdown", onRailPointerDown);
                dom.thumb.removeEventListener("pointerdown", onThumbPointerDown);
                dom.thumb.removeEventListener("pointermove", onThumbPointerMove);
                dom.thumb.removeEventListener("pointerup", finishDrag);
                dom.thumb.removeEventListener("pointercancel", finishDrag);
            };
        };

        const unbindY = bindAxisInteractions("y", yAxis);
        const unbindX = bindAxisInteractions("x", xAxis);

        const onScroll = () => {
            bumpScrollActivity();
            scheduleSync();
        };
        const onPointerEnter = () => {
            containerHovered = true;
            syncActivityAttributes();
            scheduleSync();
        };
        const onPointerLeave = () => {
            containerHovered = false;
            syncActivityAttributes();
        };

        element.addEventListener("scroll", onScroll, { passive: true });
        element.addEventListener("pointerenter", onPointerEnter);
        element.addEventListener("pointerleave", onPointerLeave);

        const resizeObserver = new ResizeObserver(scheduleSync);
        resizeObserver.observe(element);
        for (const child of element.children) {
            resizeObserver.observe(child);
        }

        const childObserver = new MutationObserver((records) => {
            for (const record of records) {
                for (const node of record.addedNodes) {
                    if (node instanceof Element) resizeObserver.observe(node);
                }
                for (const node of record.removedNodes) {
                    if (node instanceof Element) resizeObserver.unobserve(node);
                }
            }
            scheduleSync();
        });
        childObserver.observe(element, { childList: true });

        const destroy = () => {
            if (idleTimer !== null) {
                window.clearTimeout(idleTimer);
                idleTimer = null;
            }
            if (dragState) {
                dragState = null;
                document.documentElement.classList.remove("vc-scrollbar-dragging");
            }
            unbindY();
            unbindX();
            element.removeEventListener("scroll", onScroll);
            element.removeEventListener("pointerenter", onPointerEnter);
            element.removeEventListener("pointerleave", onPointerLeave);
            resizeObserver.disconnect();
            childObserver.disconnect();
            yAxis.rail.remove();
            xAxis.rail.remove();
            entries.delete(element);
        };

        entries.set(element, { update, destroy });
        scheduleSync();
    };

    const scanTargets = () => {
        const found = new Set(appShell.querySelectorAll(SCROLLBAR_SELECTOR));
        for (const element of found) {
            attachElement(element);
        }
        for (const [element, entry] of [...entries.entries()]) {
            if (!element.isConnected || !element.matches(SCROLLBAR_SELECTOR)) {
                entry.destroy();
            }
        }
        scheduleSync();
    };

    const isScrollLayoutStyleTarget = (target) => (
        !target.classList.contains("meter-fill")
        && !target.classList.contains("meter-track")
        && target.tagName !== "CANVAS"
    );

    const domObserver = new MutationObserver((records) => {
        let shouldRescan = false;
        let shouldSync = false;
        for (const record of records) {
            if (record.type === "childList") {
                const relevantNodes = [...record.addedNodes, ...record.removedNodes];
                for (const node of relevantNodes) {
                    if (!(node instanceof Element)) continue;
                    if (node.classList.contains("vc-scrollbar-layer") || node.closest(".vc-scrollbar-layer")) {
                        continue;
                    }
                    shouldRescan = true;
                    break;
                }
            } else if (record.type === "attributes") {
                const target = record.target;
                if (target instanceof Element && !target.closest(".vc-scrollbar-layer")) {
                    if (record.attributeName === "style") {
                        if (isScrollLayoutStyleTarget(target)) {
                            shouldSync = true;
                        }
                    } else if (record.attributeName === "class") {
                        if (target.matches(SCROLLBAR_SELECTOR) || entries.has(target)) {
                            shouldRescan = true;
                        } else if (
                            target.classList.contains("tab-panel")
                            || target.classList.contains("dialog")
                            || target.classList.contains("modal-layer")
                        ) {
                            shouldSync = true;
                        }
                    } else {
                        shouldSync = true;
                    }
                }
            }
            if (shouldRescan) break;
        }
        if (shouldRescan) {
            scanTargets();
        } else if (shouldSync) {
            scheduleSync();
        }
    });

    domObserver.observe(appShell, {
        subtree: true,
        childList: true,
        attributes: true,
        attributeFilter: ["class", "hidden", "open", "inert", "style"],
    });

    const onCaptureScroll = () => scheduleSync();
    appShell.addEventListener("scroll", onCaptureScroll, { capture: true, passive: true });
    window.addEventListener("resize", scheduleSync);
    document.addEventListener("visibilitychange", scheduleSync);

    scanTargets();

    return () => {
        if (syncRafId !== null) {
            window.cancelAnimationFrame(syncRafId);
            syncRafId = null;
        }
        domObserver.disconnect();
        appShell.removeEventListener("scroll", onCaptureScroll, { capture: true });
        window.removeEventListener("resize", scheduleSync);
        document.removeEventListener("visibilitychange", scheduleSync);
        for (const entry of [...entries.values()]) {
            entry.destroy();
        }
        workspaceOverlay.remove();
        if (modalOverlay) modalOverlay.remove();
    };
}
