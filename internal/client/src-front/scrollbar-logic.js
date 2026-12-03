export const DEFAULT_MIN_THUMB_SIZE = 28;
export const OVERFLOW_EPSILON = 1;

export function clamp(value, min, max) {
    if (!Number.isFinite(value)) return min;
    if (max < min) return min;
    return Math.min(max, Math.max(min, value));
}

export function computeRailInset(borderRadiusPx, baseInset = 4, maxInset = 12) {
    if (!Number.isFinite(borderRadiusPx) || borderRadiusPx <= 0) {
        return baseInset;
    }
    return clamp(Math.round(borderRadiusPx * 0.65), baseInset, maxInset);
}

export function computeThumbMetrics({
    scrollSize,
    clientSize,
    scrollPos,
    trackLength,
    minThumbSize = DEFAULT_MIN_THUMB_SIZE,
}) {
    if (
        !Number.isFinite(scrollSize)
        || !Number.isFinite(clientSize)
        || !Number.isFinite(trackLength)
        || clientSize <= 0
        || trackLength <= 0
        || scrollSize <= clientSize + OVERFLOW_EPSILON
    ) {
        return {
            visible: false,
            size: 0,
            offset: 0,
            maxScroll: 0,
            maxOffset: 0,
            progress: 0,
        };
    }

    const maxScroll = Math.max(0, scrollSize - clientSize);
    const effectiveMinThumb = Math.min(trackLength, Math.max(12, minThumbSize));
    const proportionalSize = (clientSize / scrollSize) * trackLength;
    const size = Math.min(trackLength, Math.max(effectiveMinThumb, Math.round(proportionalSize)));
    const maxOffset = Math.max(0, trackLength - size);
    const progress = maxScroll > 0 ? clamp(scrollPos / maxScroll, 0, 1) : 0;
    const offset = progress * maxOffset;

    return {
        visible: true,
        size,
        offset,
        maxScroll,
        maxOffset,
        progress,
    };
}

export function computeScrollFromThumbOffset({
    thumbOffset,
    trackLength,
    thumbSize,
    scrollSize,
    clientSize,
}) {
    const maxScroll = Math.max(0, scrollSize - clientSize);
    const maxOffset = Math.max(0, trackLength - thumbSize);
    if (maxScroll <= 0 || maxOffset <= 0) return 0;
    const clampedOffset = clamp(thumbOffset, 0, maxOffset);
    return (clampedOffset / maxOffset) * maxScroll;
}

export function computeTrackClickTarget({
    clickOffset,
    trackLength,
    thumbSize,
    scrollSize,
    clientSize,
}) {
    const desiredThumbOffset = clickOffset - thumbSize / 2;
    return computeScrollFromThumbOffset({
        thumbOffset: desiredThumbOffset,
        trackLength,
        thumbSize,
        scrollSize,
        clientSize,
    });
}

export function intersectRects(baseRect, clipRect) {
    if (!baseRect) return null;
    if (!clipRect) return { ...baseRect };

    const left = Math.max(baseRect.left, clipRect.left);
    const top = Math.max(baseRect.top, clipRect.top);
    const right = Math.min(baseRect.right, clipRect.right);
    const bottom = Math.min(baseRect.bottom, clipRect.bottom);
    const width = Math.max(0, right - left);
    const height = Math.max(0, bottom - top);

    return { left, top, right, bottom, width, height };
}

export function computeClippedViewportRect(elementRect, ancestorRects = []) {
    if (!elementRect || elementRect.width <= 0 || elementRect.height <= 0) {
        return null;
    }
    let current = {
        left: elementRect.left,
        top: elementRect.top,
        right: elementRect.right,
        bottom: elementRect.bottom,
        width: elementRect.width,
        height: elementRect.height,
    };
    for (const clipRect of ancestorRects) {
        current = intersectRects(current, clipRect);
        if (!current || current.width <= 0 || current.height <= 0) {
            return null;
        }
    }
    return current;
}
