import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const studioJsPath = path.join(__dirname, "studio.js");
const indexHtmlPath = path.join(__dirname, "..", "index.html");

function extractTextObject(source) {
    const match = source.match(/const TEXT = (\{[\s\S]*?\n\});/);
    assert.ok(match, "TEXT dictionary not found in studio.js");
    // Evaluate pure object literal safely in an isolated Function with no globals used
    return new Function(`return (${match[1]});`)();
}

test("studio.js i18n dictionaries (pt, en, es) have identical key sets and non-empty strings", () => {
    const source = fs.readFileSync(studioJsPath, "utf8");
    const TEXT = extractTextObject(source);

    const ptKeys = Object.keys(TEXT.pt).sort();
    const enKeys = Object.keys(TEXT.en).sort();
    const esKeys = Object.keys(TEXT.es).sort();

    assert.deepEqual(enKeys, ptKeys, "English keys diverge from Portuguese keys");
    assert.deepEqual(esKeys, ptKeys, "Spanish keys diverge from Portuguese keys");

    for (const lang of ["pt", "en", "es"]) {
        for (const [key, value] of Object.entries(TEXT[lang])) {
            assert.equal(typeof value, "string", `${lang}.${key} must be a string`);
            assert.ok(value.trim().length > 0, `${lang}.${key} must not be empty`);
        }
    }
});

test("index.html data-i18n and data-i18n-label attributes all resolve to studio.js TEXT keys", () => {
    const source = fs.readFileSync(studioJsPath, "utf8");
    const html = fs.readFileSync(indexHtmlPath, "utf8");
    const TEXT = extractTextObject(source);

    const attrMatches = [...html.matchAll(/data-i18n(?:-label)?="([^"]+)"/g)];
    assert.ok(attrMatches.length > 0, "Expected data-i18n attributes in index.html");

    const missing = attrMatches
        .map((m) => m[1])
        .filter((key) => !(key in TEXT.pt));
    assert.deepEqual(missing, [], `Missing i18n keys referenced in index.html: ${missing.join(", ")}`);
});
