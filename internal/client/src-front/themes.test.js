import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
    DEFAULT_THEME_ID,
    THEMES,
    THEME_GROUPS,
    getThemeMeta,
    resolveThemeId,
} from "./themes.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const indexCssPath = path.join(__dirname, "..", "index.css");
const studioJsPath = path.join(__dirname, "studio.js");

test("theme catalog has unique IDs, valid groups, modes, and 3-color swatches", () => {
    const ids = new Set();
    const validGroups = new Set(THEME_GROUPS.map((g) => g.id));

    assert.ok(THEMES.length >= 10, "Expected rich variety of themes");
    assert.equal(resolveThemeId("oled"), "oled");
    assert.equal(resolveThemeId("light"), "light");
    assert.equal(resolveThemeId("non-existent-theme"), DEFAULT_THEME_ID);
    assert.equal(resolveThemeId(null), DEFAULT_THEME_ID);

    for (const theme of THEMES) {
        assert.ok(!ids.has(theme.id), `Duplicate theme id: ${theme.id}`);
        ids.add(theme.id);
        assert.ok(theme.mode === "dark" || theme.mode === "light", `Invalid mode for ${theme.id}`);
        assert.ok(validGroups.has(theme.group), `Invalid group for ${theme.id}`);
        assert.equal(theme.swatches.length, 3, `Expected 3 swatches for ${theme.id}`);
        for (const color of theme.swatches) {
            assert.match(color, /^#[0-9a-fA-F]{6}$/, `Invalid swatch color ${color} in ${theme.id}`);
        }
        assert.equal(getThemeMeta(theme.id).id, theme.id);
    }
});

test("every non-default theme has a matching CSS block in index.css", () => {
    const css = fs.readFileSync(indexCssPath, "utf8");
    for (const theme of THEMES) {
        if (theme.id === DEFAULT_THEME_ID) continue;
        const selector = `:root[data-theme="${theme.id}"]`;
        assert.ok(css.includes(selector), `Missing CSS theme block for ${selector}`);
    }
});

test("every theme and group labelKey exists in studio.js i18n dictionary", () => {
    const source = fs.readFileSync(studioJsPath, "utf8");
    const match = source.match(/const TEXT = (\{[\s\S]*?\n\});/);
    assert.ok(match, "TEXT dictionary not found in studio.js");
    const TEXT = new Function(`return (${match[1]});`)();

    for (const group of THEME_GROUPS) {
        for (const lang of ["pt", "en", "es"]) {
            assert.ok(group.labelKey in TEXT[lang], `Missing ${lang}.${group.labelKey}`);
        }
    }
    for (const theme of THEMES) {
        for (const lang of ["pt", "en", "es"]) {
            assert.ok(theme.labelKey in TEXT[lang], `Missing ${lang}.${theme.labelKey}`);
        }
    }
});

test("public/theme-init.js stays synchronized with all theme IDs and modes in themes.js", () => {
    const themeInitPath = path.join(__dirname, "..", "public", "theme-init.js");
    const source = fs.readFileSync(themeInitPath, "utf8");
    const match = source.match(/var THEME_MODES = (\{[\s\S]*?\});/);
    assert.ok(match, "THEME_MODES map not found in public/theme-init.js");
    const modes = new Function(`return (${match[1]});`)();

    const expected = Object.fromEntries(THEMES.map((entry) => [entry.id, entry.mode]));
    assert.deepEqual(modes, expected);
});
