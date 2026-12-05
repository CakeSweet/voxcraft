import test from "node:test";
import assert from "node:assert/strict";
import {
    beginHotkeyPress,
    clampPttDelayMs,
    completeHotkeyRelease,
    createPttState,
    mergePresetAppliedParams,
    planHotkeyRelease,
} from "./ptt-logic.js";

test("switching voice preset while holding push-to-talk preserves holdBaseBypass and restores Original Voice on release", () => {
    let pttState = createPttState();
    let liveBypass = true; // Voz Original active at rest

    // 1. User holds PTT -> effects activate (bypass = false)
    const press = beginHotkeyPress(pttState, { bypass: liveBypass, holdMode: true });
    pttState = press.nextPttState;
    liveBypass = press.nextBypass;
    assert.equal(pttState.hotkeyDown, true);
    assert.equal(pttState.holdBaseBypass, true);
    assert.equal(liveBypass, false);

    // 2. While still holding PTT, user switches to another voice preset
    const appliedFromCore = {
        bypass: false,
        pitch_enabled: true,
        pitch_semitones: -6,
        echo_enabled: false,
        echo_linger_ms: 0,
    };
    const merged = mergePresetAppliedParams({
        appliedParams: appliedFromCore,
        liveBypass,
        pttState,
    });
    pttState = merged.nextPttState;
    liveBypass = merged.nextParams.bypass;

    assert.equal(pttState.hotkeyDown, true);
    assert.equal(pttState.holdBaseBypass, true);
    assert.equal(liveBypass, false);
    assert.equal(merged.shouldFinishLingerNow, false);

    // 3. User releases PTT -> Original Voice (bypass = true) MUST be restored
    const release = planHotkeyRelease(pttState, {
        holdMode: true,
        echoEnabled: merged.nextParams.echo_enabled,
        echoLingerMs: merged.nextParams.echo_linger_ms,
    });
    assert.equal(release.action, "restore_now");
    assert.equal(release.restoreBypass, true);
    assert.equal(release.nextPttState.hotkeyDown, false);
    assert.equal(release.nextPttState.holdBaseBypass, null);
});

test("releasing PTT before slow apply_preset resolves keeps latest liveBypass and resyncs backend", () => {
    let pttState = createPttState({ hotkeyDown: true, holdBaseBypass: true });
    // Release happens concurrently while apply_preset is in-flight
    const release = planHotkeyRelease(pttState, {
        holdMode: true,
        echoEnabled: false,
        echoLingerMs: 0,
    });
    pttState = release.nextPttState;
    const liveBypass = release.restoreBypass; // now true

    // Core responds later with stale bypass: false from before release
    const merged = mergePresetAppliedParams({
        appliedParams: { bypass: false, echo_enabled: false, echo_linger_ms: 0 },
        liveBypass,
        pttState,
    });
    assert.equal(merged.nextParams.bypass, true);
    assert.equal(merged.needsBypassSync, true);
});

test("switching to a preset without echo while linger countdown is running finishes linger restore immediately", () => {
    let pttState = createPttState({ hotkeyDown: true, holdBaseBypass: true });
    let liveBypass = false;

    const release = planHotkeyRelease(pttState, {
        holdMode: true,
        echoEnabled: true,
        echoLingerMs: 1200,
    });
    assert.equal(release.action, "start_linger");
    pttState = release.nextPttState;

    const merged = mergePresetAppliedParams({
        appliedParams: { bypass: false, echo_enabled: false, echo_linger_ms: 0 },
        liveBypass,
        pttState,
    });
    assert.equal(merged.shouldFinishLingerNow, true);

    const completed = completeHotkeyRelease(pttState);
    assert.equal(completed.restoreBypass, true);
    assert.equal(completed.nextPttState.holdBaseBypass, null);
});

test("linger completes cleanly when echo preset stays active after preset switch", () => {
    let pttState = createPttState({ hotkeyDown: true, holdBaseBypass: true });
    const release = planHotkeyRelease(pttState, {
        holdMode: true,
        echoEnabled: true,
        echoLingerMs: 800,
    });
    pttState = release.nextPttState;

    const merged = mergePresetAppliedParams({
        appliedParams: { bypass: false, echo_enabled: true, echo_linger_ms: 800 },
        liveBypass: false,
        pttState,
    });
    assert.equal(merged.shouldFinishLingerNow, false);

    const completed = completeHotkeyRelease(merged.nextPttState);
    assert.equal(completed.restoreBypass, true);
    assert.equal(completed.nextPttState.lingerActive, false);
});

test("clampPttDelayMs snaps to 50 ms increments and clamps invalid/out-of-range inputs", () => {
    assert.equal(clampPttDelayMs(0), 0);
    assert.equal(clampPttDelayMs(74), 50);
    assert.equal(clampPttDelayMs(76), 100);
    assert.equal(clampPttDelayMs(-200), 0);
    assert.equal(clampPttDelayMs(99999), 5000);
    assert.equal(clampPttDelayMs(Number.NaN), 0);
    assert.equal(clampPttDelayMs(Number.POSITIVE_INFINITY), 0);
    assert.equal(clampPttDelayMs("1230"), 1250);
});

test("re-pressing PTT while linger is active cancels linger and keeps holdBaseBypass", () => {
    const lingering = createPttState({ hotkeyDown: false, holdBaseBypass: true, lingerActive: true });
    const repress = beginHotkeyPress(lingering, { bypass: false, holdMode: true });
    assert.equal(repress.changed, true);
    assert.equal(repress.cancelLingerTimer, true);
    assert.equal(repress.nextPttState.hotkeyDown, true);
    assert.equal(repress.nextPttState.holdBaseBypass, true);
    assert.equal(repress.nextPttState.lingerActive, false);
    assert.equal(repress.nextBypass, null);

    // Duplicate keydown while already held is ignored
    const dup = beginHotkeyPress(repress.nextPttState, { bypass: false, holdMode: true });
    assert.equal(dup.changed, false);
});

test("toggle mode flips bypass on press and treats release as noop", () => {
    const idle = createPttState();
    const pressed = beginHotkeyPress(idle, { bypass: false, holdMode: false });
    assert.equal(pressed.changed, true);
    assert.equal(pressed.nextBypass, true);
    assert.equal(pressed.nextPttState.holdBaseBypass, null);

    const released = planHotkeyRelease(pressed.nextPttState, {
        holdMode: false,
        echoEnabled: true,
        echoLingerMs: 1000,
    });
    assert.equal(released.action, "noop");
    assert.equal(released.restoreBypass, null);
    assert.equal(released.nextPttState.hotkeyDown, false);
});

test("immediate release bypasses linger timer and restores immediately", () => {
    const held = createPttState({ hotkeyDown: true, holdBaseBypass: true });
    const forced = planHotkeyRelease(held, {
        immediate: true,
        holdMode: true,
        echoEnabled: true,
        echoLingerMs: 2500,
    });
    assert.equal(forced.action, "restore_now");
    assert.equal(forced.restoreBypass, true);
    assert.equal(forced.delayMs, 0);
});

