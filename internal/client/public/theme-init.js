(function applyInitialTheme() {
    var THEME_MODES = {
        oled: "dark",
        graphite: "dark",
        midnight: "dark",
        emerald: "dark",
        crimson: "dark",
        synthwave: "dark",
        terminal: "dark",
        nordic: "dark",
        light: "light",
        paper: "light",
        mint: "light",
        lavender: "light",
        "high-contrast-dark": "dark",
        "high-contrast-light": "light",
    };
    var theme = "oled";
    try {
        var stored = window.localStorage.getItem("voxcraft-theme");
        if (stored && Object.prototype.hasOwnProperty.call(THEME_MODES, stored)) {
            theme = stored;
        }
    } catch (_) {
        theme = "oled";
    }
    var root = document.documentElement;
    root.dataset.theme = theme;
    root.dataset.themeMode = THEME_MODES[theme];
})();
