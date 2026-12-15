const test = require('node:test');
const assert = require('node:assert/strict');
const { renderScale } = require('../../core/static/core/js/pdf-render-sizing.js');

test('uses the screen pixel ratio for ordinary pages', () => {
    assert.equal(renderScale(1000, 1400, 2), 2);
    assert.equal(renderScale(1000, 1400, undefined), 1);
    assert.equal(renderScale(1000, 1400, 4), 3);
});

test('bounds large canvases even below one pixel per CSS pixel', () => {
    const scale = renderScale(10000, 12000, 3);
    assert.ok(scale < 1);
    assert.ok(10000 * 12000 * scale * scale <= 16000000.01);
    assert.ok(12000 * scale <= 8192);
});

test('rejects invalid page dimensions', () => {
    for (const width of [0, -1, NaN, Infinity]) {
        assert.throws(() => renderScale(width, 10, 1), RangeError);
    }
});
