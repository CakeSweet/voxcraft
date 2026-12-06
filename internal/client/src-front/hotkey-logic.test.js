import test from "node:test";
import assert from "node:assert/strict";
import {
    eventHotkeyKey,
    formatHotkey,
    hotkeyParts,
    isBrowserNavigationMouseButton,
    isMouseHotkey,
    matchesHotkeyEvent,
    mouseButtonTokenFromEvent,
    normalizeHotkey,
    normalizeOptionalHotkey,
} from "./hotkey-logic.js";

test("maps side and middle mouse buttons while ignoring left and right clicks", () => {
    assert.equal(mouseButtonTokenFromEvent({ button: 0 }), null);
    assert.equal(mouseButtonTokenFromEvent({ button: 2 }), null);
    assert.equal(mouseButtonTokenFromEvent({ button: 1 }), "Mouse3");
    assert.equal(mouseButtonTokenFromEvent({ button: 3 }), "Mouse4");
    assert.equal(mouseButtonTokenFromEvent({ button: 4 }), "Mouse5");

    assert.equal(isBrowserNavigationMouseButton(3), true);
    assert.equal(isBrowserNavigationMouseButton(4), true);
    assert.equal(isBrowserNavigationMouseButton(1), false);
    assert.equal(isBrowserNavigationMouseButton(0), false);
});

test("normalizes, formats, and identifies mouse shortcuts with optional modifiers", () => {
    assert.equal(normalizeHotkey("xbutton1"), "Mouse4");
    assert.equal(normalizeOptionalHotkey("CTRL+MouseForward"), "CTRL+Mouse5");
    assert.equal(normalizeOptionalHotkey("shift+mousemiddle"), "SHIFT+Mouse3");

    assert.equal(formatHotkey("Mouse4"), "Mouse 4");
    assert.equal(formatHotkey("CTRL+Mouse5"), "Ctrl+Mouse 5");
    assert.equal(formatHotkey("Mouse3"), "Mouse 3");

    assert.equal(isMouseHotkey("Mouse4"), true);
    assert.equal(isMouseHotkey("CTRL+Mouse5"), true);
    assert.equal(isMouseHotkey("F9"), false);
    assert.equal(isMouseHotkey("CTRL+KeyA"), false);
});

test("matches mouse events against stored mouse shortcuts and ignores primary clicks", () => {
    assert.equal(matchesHotkeyEvent({ button: 3, ctrlKey: false, altKey: false, shiftKey: false, metaKey: false }, "Mouse4"), true);
    assert.equal(matchesHotkeyEvent({ button: 4, ctrlKey: false, altKey: false, shiftKey: false, metaKey: false }, "Mouse4"), false);
    assert.equal(matchesHotkeyEvent({ button: 0, ctrlKey: false, altKey: false, shiftKey: false, metaKey: false }, "Mouse4"), false);
    assert.equal(matchesHotkeyEvent({ button: 3, ctrlKey: true, altKey: false, shiftKey: false, metaKey: false }, "CTRL+Mouse4"), true);
    assert.equal(matchesHotkeyEvent({ button: 3, ctrlKey: false, altKey: false, shiftKey: false, metaKey: false }, "CTRL+Mouse4"), false);
    assert.equal(eventHotkeyKey({ button: 0 }), "");
    assert.deepEqual(hotkeyParts("ALT+Mouse5").modifiers, new Set(["ALT"]));
});
