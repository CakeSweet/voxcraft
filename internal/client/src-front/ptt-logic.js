export function clampPttDelayMs(value) {
    const num = Number(value);
    if (!Number.isFinite(num)) return 0;
    const snapped = Math.round(num / 50) * 50;
    return Math.max(0, Math.min(5000, snapped));
}

export function createPttState(overrides = {}) {
    return {
        hotkeyDown: Boolean(overrides.hotkeyDown),
        holdBaseBypass:
            overrides.holdBaseBypass === undefined ? null : overrides.holdBaseBypass,
        lingerActive: Boolean(overrides.lingerActive),
    };
}

export function beginHotkeyPress(pttState, { bypass, holdMode }) {
    if (pttState.hotkeyDown) {
        return {
            nextPttState: { ...pttState },
            nextBypass: null,
            cancelLingerTimer: false,
            changed: false,
        };
    }

    const currentBypass = Boolean(bypass);
    if (holdMode) {
        if (pttState.lingerActive) {
            const base = pttState.holdBaseBypass;
            return {
                nextPttState: {
                    hotkeyDown: true,
                    holdBaseBypass: base,
                    lingerActive: false,
                },
                nextBypass: base !== null && currentBypass === base ? !base : null,
                cancelLingerTimer: true,
                changed: true,
            };
        }
        return {
            nextPttState: {
                hotkeyDown: true,
                holdBaseBypass: currentBypass,
                lingerActive: false,
            },
            nextBypass: !currentBypass,
            cancelLingerTimer: false,
            changed: true,
        };
    }

    return {
        nextPttState: {
            hotkeyDown: true,
            holdBaseBypass: null,
            lingerActive: false,
        },
        nextBypass: !currentBypass,
        cancelLingerTimer: pttState.lingerActive,
        changed: true,
    };
}

export function planHotkeyRelease(
    pttState,
    { immediate = false, holdMode = false, echoEnabled = false, echoLingerMs = 0 },
) {
    const wasDown = pttState.hotkeyDown;
    if (pttState.holdBaseBypass === null) {
        return {
            action: "noop",
            nextPttState: {
                hotkeyDown: false,
                holdBaseBypass: null,
                lingerActive: false,
            },
            restoreBypass: null,
            delayMs: 0,
            cancelLingerTimer: pttState.lingerActive,
        };
    }

    const delayMs = clampPttDelayMs(echoLingerMs);
    const shouldDelayEcho = !immediate
        && delayMs > 0
        && Boolean(holdMode)
        && pttState.holdBaseBypass === true
        && Boolean(echoEnabled);

    if (!shouldDelayEcho) {
        return {
            action: "restore_now",
            nextPttState: {
                hotkeyDown: false,
                holdBaseBypass: null,
                lingerActive: false,
            },
            restoreBypass: pttState.holdBaseBypass,
            delayMs: 0,
            cancelLingerTimer: pttState.lingerActive,
        };
    }

    if (!wasDown && pttState.lingerActive) {
        return {
            action: "keep_linger",
            nextPttState: {
                ...pttState,
                hotkeyDown: false,
            },
            restoreBypass: null,
            delayMs,
            cancelLingerTimer: false,
        };
    }

    return {
        action: "start_linger",
        nextPttState: {
            hotkeyDown: false,
            holdBaseBypass: pttState.holdBaseBypass,
            lingerActive: true,
        },
        restoreBypass: null,
        delayMs,
        cancelLingerTimer: pttState.lingerActive,
    };
}

export function completeHotkeyRelease(pttState) {
    const base = pttState.holdBaseBypass;
    return {
        nextPttState: {
            hotkeyDown: false,
            holdBaseBypass: null,
            lingerActive: false,
        },
        restoreBypass: base,
    };
}

export function mergePresetAppliedParams({ appliedParams, liveBypass, pttState }) {
    const preservedBypass = Boolean(liveBypass);
    const nextParams = {
        ...appliedParams,
        bypass: preservedBypass,
    };
    const needsBypassSync = Boolean(appliedParams?.bypass) !== preservedBypass;
    const shouldFinishLingerNow =
        !pttState.hotkeyDown
        && pttState.lingerActive
        && pttState.holdBaseBypass !== null
        && (!nextParams.echo_enabled || clampPttDelayMs(nextParams.echo_linger_ms) === 0);

    return {
        nextParams,
        nextPttState: { ...pttState },
        needsBypassSync,
        shouldFinishLingerNow,
    };
}
