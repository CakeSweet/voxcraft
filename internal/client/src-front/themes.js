export const DEFAULT_THEME_ID = "oled";

export const THEME_GROUPS = [
    { id: "dark", labelKey: "theme_group_dark" },
    { id: "light", labelKey: "theme_group_light" },
    { id: "contrast", labelKey: "theme_group_contrast" },
];

export const THEMES = [
    {
        id: "oled",
        mode: "dark",
        group: "dark",
        labelKey: "theme_oled",
        swatches: ["#030508", "#0f141f", "#38bdf8"],
    },
    {
        id: "graphite",
        mode: "dark",
        group: "dark",
        labelKey: "theme_graphite",
        swatches: ["#101113", "#1d2026", "#f59e0b"],
    },
    {
        id: "midnight",
        mode: "dark",
        group: "dark",
        labelKey: "theme_midnight",
        swatches: ["#080b16", "#161d35", "#a78bfa"],
    },
    {
        id: "emerald",
        mode: "dark",
        group: "dark",
        labelKey: "theme_emerald",
        swatches: ["#050c09", "#102019", "#34d399"],
    },
    {
        id: "crimson",
        mode: "dark",
        group: "dark",
        labelKey: "theme_crimson",
        swatches: ["#0e080a", "#201318", "#fb7185"],
    },
    {
        id: "synthwave",
        mode: "dark",
        group: "dark",
        labelKey: "theme_synthwave",
        swatches: ["#0b0614", "#1c1130", "#e879f9"],
    },
    {
        id: "terminal",
        mode: "dark",
        group: "dark",
        labelKey: "theme_terminal",
        swatches: ["#030905", "#0c1c10", "#22c55e"],
    },
    {
        id: "nordic",
        mode: "dark",
        group: "dark",
        labelKey: "theme_nordic",
        swatches: ["#0c1118", "#1a2330", "#67e8f9"],
    },
    {
        id: "light",
        mode: "light",
        group: "light",
        labelKey: "theme_light",
        swatches: ["#eef2f6", "#ffffff", "#0284c7"],
    },
    {
        id: "paper",
        mode: "light",
        group: "light",
        labelKey: "theme_paper",
        swatches: ["#f2eee6", "#fbf9f5", "#c2410c"],
    },
    {
        id: "mint",
        mode: "light",
        group: "light",
        labelKey: "theme_mint",
        swatches: ["#eaf3ef", "#f9fcfb", "#0f766e"],
    },
    {
        id: "lavender",
        mode: "light",
        group: "light",
        labelKey: "theme_lavender",
        swatches: ["#f1eff8", "#fbfaff", "#6d28d9"],
    },
    {
        id: "high-contrast-dark",
        mode: "dark",
        group: "contrast",
        labelKey: "theme_high_contrast_dark",
        swatches: ["#000000", "#141414", "#fde047"],
    },
    {
        id: "high-contrast-light",
        mode: "light",
        group: "contrast",
        labelKey: "theme_high_contrast_light",
        swatches: ["#ffffff", "#e5eaf0", "#0047ab"],
    },
];

const THEME_BY_ID = new Map(THEMES.map((entry) => [entry.id, entry]));

export function resolveThemeId(candidate) {
    return typeof candidate === "string" && THEME_BY_ID.has(candidate)
        ? candidate
        : DEFAULT_THEME_ID;
}

export function getThemeMeta(candidate) {
    return THEME_BY_ID.get(resolveThemeId(candidate));
}
