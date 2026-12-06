export const HOTKEY_MODIFIER_ORDER = ["CTRL", "ALT", "SHIFT", "SUPER"];

export function mouseButtonTokenFromEvent(event) {
    if (!event || typeof event.button !== "number") return null;
    if (event.button === 1) return "Mouse3";
    if (event.button === 3) return "Mouse4";
    if (event.button === 4) return "Mouse5";
    return null;
}

export function isMouseHotkey(shortcut) {
    const { key } = hotkeyParts(shortcut);
    return /^Mouse[345]$/.test(key);
}

export function isBrowserNavigationMouseButton(button) {
    return button === 3 || button === 4;
}

export function normalizeHotkeyKey(key) {
    const value = String(key ?? "").trim();
    if (/^[a-z]$/i.test(value)) return `Key${value.toUpperCase()}`;
    if (/^\d$/.test(value)) return `Digit${value}`;

    const mouseAliases = {
        mouse3: "Mouse3",
        mousemiddle: "Mouse3",
        middleclick: "Mouse3",
        mbutton: "Mouse3",
        mouse4: "Mouse4",
        mouseback: "Mouse4",
        xbutton1: "Mouse4",
        browserback: "Mouse4",
        mouse5: "Mouse5",
        mouseforward: "Mouse5",
        xbutton2: "Mouse5",
        browserforward: "Mouse5",
    };
    const mouseMatch = mouseAliases[value.toLowerCase()];
    if (mouseMatch) return mouseMatch;

    const aliases = {
        " ": "Space",
        "`": "Backquote",
        "\\": "Backslash",
        "[": "BracketLeft",
        "]": "BracketRight",
        ",": "Comma",
        "=": "Equal",
        "-": "Minus",
        ".": "Period",
        "'": "Quote",
        ";": "Semicolon",
        "/": "Slash",
        Esc: "Escape",
        Return: "Enter",
        Left: "ArrowLeft",
        Right: "ArrowRight",
        Up: "ArrowUp",
        Down: "ArrowDown",
        Page_Up: "PageUp",
        Page_Down: "PageDown",
        Caps_Lock: "CapsLock",
        Num_Lock: "NumLock",
        Scroll_Lock: "ScrollLock",
        Bracketleft: "BracketLeft",
        Bracketright: "BracketRight",
        comma: "Comma",
        equal: "Equal",
        minus: "Minus",
        period: "Period",
        apostrophe: "Quote",
        semicolon: "Semicolon",
        slash: "Slash",
    };
    return aliases[value] || value;
}

export function normalizeOptionalHotkey(shortcut) {
    const raw = String(shortcut ?? "");
    const original = raw === " " ? "Space" : raw.trim();
    if (!original) return "";
    const tokens = original === "+"
        ? ["SHIFT", "Equal"]
        : original.split("+").map((token) => token.trim()).filter(Boolean);
    const modifiers = new Set();
    let key = null;
    const modifierAliases = {
        CTRL: "CTRL",
        CONTROL: "CTRL",
        ALT: "ALT",
        OPTION: "ALT",
        SHIFT: "SHIFT",
        SUPER: "SUPER",
        META: "SUPER",
        CMD: "SUPER",
        COMMAND: "SUPER",
    };

    for (const token of tokens) {
        const modifier = modifierAliases[token.toUpperCase()];
        if (modifier) {
            modifiers.add(modifier);
        } else if (key === null) {
            key = normalizeHotkeyKey(token);
        } else {
            return "";
        }
    }
    if (!key) return "";
    return [...HOTKEY_MODIFIER_ORDER.filter((modifier) => modifiers.has(modifier)), key].join("+");
}

export function normalizeHotkey(shortcut) {
    return normalizeOptionalHotkey(shortcut) || "F9";
}

export function hotkeyParts(shortcut) {
    const normalized = normalizeOptionalHotkey(shortcut);
    if (!normalized) return { key: "", modifiers: new Set() };
    const tokens = normalized.split("+");
    return {
        key: tokens.at(-1),
        modifiers: new Set(tokens.slice(0, -1)),
    };
}

export function formatHotkey(shortcut) {
    const { key, modifiers } = hotkeyParts(shortcut);
    const labels = { CTRL: "Ctrl", ALT: "Alt", SHIFT: "Shift", SUPER: "Super" };
    const keyLabels = {
        ArrowDown: "Down",
        ArrowLeft: "Left",
        ArrowRight: "Right",
        ArrowUp: "Up",
        Backspace: "Backspace",
        Backquote: "`",
        Backslash: "\\",
        BracketLeft: "[",
        BracketRight: "]",
        Comma: ",",
        Equal: "=",
        Minus: "-",
        Mouse3: "Mouse 3",
        Mouse4: "Mouse 4",
        Mouse5: "Mouse 5",
        PageDown: "Page Down",
        PageUp: "Page Up",
        Period: ".",
        Quote: "'",
        Semicolon: ";",
        Slash: "/",
        Space: "Space",
    };
    const displayKey = keyLabels[key]
        || key.replace(/^Key([A-Z])$/, "$1").replace(/^Digit([0-9])$/, "$1");
    return [
        ...HOTKEY_MODIFIER_ORDER.filter((modifier) => modifiers.has(modifier)).map((modifier) => labels[modifier]),
        displayKey,
    ].join("+");
}

export function hotkeyModifiersFromEvent(event) {
    return [
        event?.ctrlKey && "CTRL",
        event?.altKey && "ALT",
        event?.shiftKey && "SHIFT",
        event?.metaKey && "SUPER",
    ].filter(Boolean);
}

export function modifierKeyFromEvent(event) {
    if (!event) return null;
    if (["Control", "ControlLeft", "ControlRight"].includes(event.key)
        || /^Control(Left|Right)$/.test(event.code)) return "CTRL";
    if (["Alt", "AltLeft", "AltRight", "AltGraph"].includes(event.key)
        || /^Alt(Left|Right)$/.test(event.code)) return "ALT";
    if (["Shift", "ShiftLeft", "ShiftRight"].includes(event.key)
        || /^Shift(Left|Right)$/.test(event.code)) return "SHIFT";
    if (["Meta", "MetaLeft", "MetaRight", "OS"].includes(event.key)
        || /^(Meta|OS)(Left|Right)?$/.test(event.code)) return "SUPER";
    return null;
}

export function eventHotkeyKey(event) {
    const mouseToken = mouseButtonTokenFromEvent(event);
    if (mouseToken) return mouseToken;
    if (typeof event?.button === "number" && !event.code && !event.key) return "";
    return event?.code || normalizeHotkeyKey(event?.key || "");
}

export function matchesHotkeyEvent(event, shortcut) {
    const { key, modifiers } = hotkeyParts(shortcut);
    if (!key) return false;
    const eventKey = eventHotkeyKey(event);
    if (!eventKey) return false;
    const eventModifiers = hotkeyModifiersFromEvent(event);
    return eventKey === key
        && eventModifiers.length === modifiers.size
        && eventModifiers.every((modifier) => modifiers.has(modifier));
}
