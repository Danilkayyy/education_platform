const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const moduleUrl = pathToFileURL(path.join(__dirname, '../../core/static/core/js/model-format.js'));

test('viewer selects the loader by extension, ignoring URL parameters', async () => {
    const { modelFormat } = await import(moduleUrl);
    assert.equal(modelFormat('/media/model.GLB?version=1'), 'gltf');
    assert.equal(modelFormat('/media/model.gltf#scene'), 'gltf');
    assert.equal(modelFormat('/media/model.obj'), 'obj');
    assert.equal(modelFormat('https://example.org/model.FBX'), 'fbx');
    assert.equal(modelFormat('/media/model.easm'), null);
});
