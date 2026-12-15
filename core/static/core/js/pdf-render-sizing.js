/* Compute a bounded backing canvas while preserving CSS dimensions. */
(function (root, factory) {
    const sizing = factory();
    if (typeof module === 'object' && module.exports) module.exports = sizing;
    else root.PdfRenderSizing = sizing;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    function renderScale(width, height, pixelRatio) {
        if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) {
            throw new RangeError('Invalid PDF viewport dimensions');
        }
        const ratio = Number.isFinite(pixelRatio) && pixelRatio > 0 ? pixelRatio : 1;
        return Math.min(3, Math.max(1, ratio), 8192 / width, 8192 / height,
            Math.sqrt(16000000 / (width * height)));
    }
    return { renderScale };
});
