import test from "node:test";
import assert from "node:assert/strict";
import {
    computeClippedViewportRect,
    computeRailInset,
    computeScrollFromThumbOffset,
    computeThumbMetrics,
    computeTrackClickTarget,
} from "./scrollbar-logic.js";

test("computeRailInset respects container corner radius within clean bounds", () => {
    assert.equal(computeRailInset(0), 4);
    assert.equal(computeRailInset(4), 4);
    assert.equal(computeRailInset(14), 9);
    assert.equal(computeRailInset(40), 12);
    assert.equal(computeRailInset(Number.NaN), 4);
});

test("computeThumbMetrics hides scrollbar when content fits within clientSize", () => {
    const hidden = computeThumbMetrics({
        scrollSize: 400,
        clientSize: 400,
        scrollPos: 0,
        trackLength: 392,
    });
    assert.equal(hidden.visible, false);
    assert.equal(hidden.size, 0);

    const subpixel = computeThumbMetrics({
        scrollSize: 400.8,
        clientSize: 400,
        scrollPos: 0,
        trackLength: 392,
    });
    assert.equal(subpixel.visible, false);
});

test("computeThumbMetrics calculates proportional thumb size, minimum floor, and offset", () => {
    const mid = computeThumbMetrics({
        scrollSize: 1000,
        clientSize: 250,
        scrollPos: 375,
        trackLength: 240,
        minThumbSize: 28,
    });
    assert.equal(mid.visible, true);
    assert.equal(mid.size, 60);
    assert.equal(mid.maxScroll, 750);
    assert.equal(mid.maxOffset, 180);
    assert.equal(mid.offset, 90);

    const huge = computeThumbMetrics({
        scrollSize: 50000,
        clientSize: 200,
        scrollPos: 49800,
        trackLength: 180,
        minThumbSize: 28,
    });
    assert.equal(huge.visible, true);
    assert.equal(huge.size, 28);
    assert.equal(huge.offset, 152);
});

test("computeScrollFromThumbOffset inverts thumb dragging accurately and clamps bounds", () => {
    const scrollMid = computeScrollFromThumbOffset({
        thumbOffset: 90,
        trackLength: 240,
        thumbSize: 60,
        scrollSize: 1000,
        clientSize: 250,
    });
    assert.equal(scrollMid, 375);

    const scrollUnder = computeScrollFromThumbOffset({
        thumbOffset: -50,
        trackLength: 240,
        thumbSize: 60,
        scrollSize: 1000,
        clientSize: 250,
    });
    assert.equal(scrollUnder, 0);

    const scrollOver = computeScrollFromThumbOffset({
        thumbOffset: 999,
        trackLength: 240,
        thumbSize: 60,
        scrollSize: 1000,
        clientSize: 250,
    });
    assert.equal(scrollOver, 750);
});

test("computeTrackClickTarget centers thumb around click offset within scroll range", () => {
    const target = computeTrackClickTarget({
        clickOffset: 120,
        trackLength: 240,
        thumbSize: 60,
        scrollSize: 1000,
        clientSize: 250,
    });
    assert.equal(target, 375);

    const nearTop = computeTrackClickTarget({
        clickOffset: 5,
        trackLength: 240,
        thumbSize: 60,
        scrollSize: 1000,
        clientSize: 250,
    });
    assert.equal(nearTop, 0);
});

test("computeClippedViewportRect clips nested scrollable areas to ancestor bounds", () => {
    const clipped = computeClippedViewportRect(
        { left: 100, top: 200, right: 500, bottom: 800, width: 400, height: 600 },
        [{ left: 120, top: 180, right: 480, bottom: 600, width: 360, height: 420 }],
    );
    assert.deepEqual(clipped, {
        left: 120,
        top: 200,
        right: 480,
        bottom: 600,
        width: 360,
        height: 400,
    });

    const offscreen = computeClippedViewportRect(
        { left: 100, top: 700, right: 500, bottom: 900, width: 400, height: 200 },
        [{ left: 100, top: 100, right: 500, bottom: 600, width: 400, height: 500 }],
    );
    assert.equal(offscreen, null);
});
