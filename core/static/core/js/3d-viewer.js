import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { modelFormat } from './model-format.js';

const modal = document.getElementById('viewerModal');
const stage = document.getElementById('viewerContainer');
const loading = document.getElementById('loadingIndicator');
const titleElement = document.getElementById('viewerTitle');
const tooltip = document.getElementById('modelTooltip');

let scene = null;
let camera = null;
let renderer = null;
let controls = null;
let currentModel = null;
let modelBounds = null;
let modelCenter = new THREE.Vector3();
let modelRadius = 2;
let baseModelRadius = 2;
let cameraDistance = 8;
let layoutMode = 'assembled';
let animationFrame = 0;
let explodeFrame = 0;
let pointerFrame = 0;
let latestPointerEvent = null;
let loadToken = 0;
let meshRecords = [];
let selectableMeshes = [];
let pointerHandler = null;
let stageObserver = null;
let resizeFrame = 0;
let needsRender = true;

const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();
const clipping = {
    x: { plane: new THREE.Plane(new THREE.Vector3(1, 0, 0), 0), center: 0 },
    y: { plane: new THREE.Plane(new THREE.Vector3(0, 1, 0), 0), center: 0 },
    z: { plane: new THREE.Plane(new THREE.Vector3(0, 0, 1), 0), center: 0 }
};

function setLoading(message, isError) {
    if (!loading) return;
    const messageElement = loading.querySelector('#loadingMessage');
    if (messageElement) messageElement.textContent = message;
    loading.hidden = false;
    loading.classList.toggle('is-error', Boolean(isError));
    const spinner = loading.querySelector('.model-viewer__spinner');
    if (spinner) spinner.hidden = Boolean(isError);
}

function hideLoading() {
    if (loading) loading.hidden = true;
}

function disposeObject(root) {
    const geometries = new Set();
    const materials = new Set();
    const textures = new Set();
    root.traverse(object => {
        if (object.geometry) geometries.add(object.geometry);
        if (object.material) {
            (Array.isArray(object.material) ? object.material : [object.material])
                .filter(Boolean).forEach(material => materials.add(material));
        }
    });
    materials.forEach(material => {
        Object.values(material).forEach(value => {
            if (value && value.isTexture) textures.add(value);
        });
    });
    textures.forEach(texture => texture.dispose());
    materials.forEach(material => material.dispose());
    geometries.forEach(geometry => geometry.dispose());
}

function disposeScene() {
    if (stageObserver) stageObserver.disconnect();
    stageObserver = null;
    if (resizeFrame) cancelAnimationFrame(resizeFrame);
    resizeFrame = 0;
    if (animationFrame) cancelAnimationFrame(animationFrame);
    if (explodeFrame) cancelAnimationFrame(explodeFrame);
    if (pointerFrame) cancelAnimationFrame(pointerFrame);
    animationFrame = 0;
    explodeFrame = 0;
    pointerFrame = 0;
    latestPointerEvent = null;

    if (renderer && pointerHandler) {
        renderer.domElement.removeEventListener('pointermove', pointerHandler);
        renderer.domElement.removeEventListener('pointerleave', hideTooltip);
    }
    if (controls) controls.dispose();
    if (scene) disposeObject(scene);

    if (renderer) {
        renderer.dispose();
        if (renderer.domElement.parentNode) renderer.domElement.parentNode.removeChild(renderer.domElement);
    }

    scene = null;
    camera = null;
    renderer = null;
    controls = null;
    currentModel = null;
    modelBounds = null;
    meshRecords = [];
    selectableMeshes = [];
    layoutMode = 'assembled';
    pointerHandler = null;
    if (tooltip) tooltip.style.display = 'none';
}

function addStudioLighting() {
    const ambient = new THREE.HemisphereLight(0xe9eef2, 0x343b42, 1.35);
    ambient.position.set(0, 10, 0);
    scene.add(ambient);

    const key = new THREE.DirectionalLight(0xfff7ec, 2.1);
    key.position.set(-5, 8, 6);
    key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024);
    key.shadow.camera.near = 0.5;
    key.shadow.camera.far = 30;
    scene.add(key);

    const fill = new THREE.DirectionalLight(0xcbd9e5, 0.9);
    fill.position.set(6, 4, -5);
    scene.add(fill);

    const rim = new THREE.DirectionalLight(0xffffff, 0.5);
    rim.position.set(1, 5, 8);
    scene.add(rim);
}

function addGround() {
    const ground = new THREE.Mesh(
        new THREE.PlaneGeometry(200, 200),
        new THREE.MeshBasicMaterial({ color: 0x171d22 })
    );
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.032;
    ground.name = 'Viewer ground';
    scene.add(ground);

    const contactShadow = new THREE.Mesh(
        new THREE.PlaneGeometry(200, 200),
        new THREE.ShadowMaterial({ color: 0x090c0f, opacity: 0.24 })
    );
    contactShadow.rotation.x = -Math.PI / 2;
    contactShadow.position.y = -0.028;
    contactShadow.receiveShadow = true;
    contactShadow.name = 'Equipment contact shadow';
    scene.add(contactShadow);

    const grid = new THREE.GridHelper(18, 36, 0x53606a, 0x303a42);
    grid.position.y = -0.016;
    grid.material.transparent = true;
    grid.material.opacity = 0.2;
    grid.material.depthWrite = false;
    grid.name = 'Viewer grid';
    scene.add(grid);
}

function configureRenderer() {
    const width = Math.max(stage.clientWidth, 1);
    const height = Math.max(stage.clientHeight, 1);

    scene = new THREE.Scene();
    scene.background = new THREE.Color(0x1b2228);
    scene.fog = new THREE.Fog(0x1b2228, 22, 55);

    camera = new THREE.PerspectiveCamera(38, width / height, 0.01, 1000);
    camera.position.set(6, 4, 8);

    renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: 'high-performance' });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.8));
    renderer.setSize(width, height);
    renderer.outputEncoding = THREE.sRGBEncoding;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.localClippingEnabled = true;
    renderer.clippingPlanes = [];
    stage.appendChild(renderer.domElement);

    controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.075;
    controls.enablePan = true;
    controls.screenSpacePanning = true;
    controls.minDistance = 0.35;
    controls.maxDistance = 80;
    controls.zoomSpeed = 0.85;
    controls.rotateSpeed = 0.72;
    controls.addEventListener('change', () => { needsRender = true; });
    needsRender = true;

    addStudioLighting();
    addGround();
    pointerHandler = handlePointerMove;
    renderer.domElement.addEventListener('pointermove', pointerHandler);
    renderer.domElement.addEventListener('pointerleave', hideTooltip);
    if (typeof ResizeObserver !== 'undefined') {
        stageObserver = new ResizeObserver(scheduleViewerResize);
        stageObserver.observe(stage);
    }
}

function frameModel(preserveOrientation, preferredDirection) {
    needsRender = true;
    if (!camera || !controls || !modelBounds) return;

    const viewDirection = preferredDirection
        ? preferredDirection.clone().normalize()
        : preserveOrientation
        ? camera.position.clone().sub(controls.target).normalize()
        : new THREE.Vector3(1.15, 0.72, 1.55).normalize();
    const viewUp = preserveOrientation && !preferredDirection ? camera.up.clone() : new THREE.Vector3(0, 1, 0);
    const bounds = currentModel ? new THREE.Box3().setFromObject(currentModel) : modelBounds;
    const sphere = bounds.getBoundingSphere(new THREE.Sphere());
    modelCenter.copy(sphere.center);
    modelRadius = Math.max(sphere.radius, 0.1);
    const aimOffset = Math.min(baseModelRadius * 0.95, modelRadius * 0.75);

    const verticalFov = THREE.MathUtils.degToRad(camera.fov);
    const horizontalFov = 2 * Math.atan(Math.tan(verticalFov / 2) * camera.aspect);
    const halfSize = bounds.getSize(new THREE.Vector3()).multiplyScalar(0.5);
    const viewRight = new THREE.Vector3().crossVectors(viewDirection, viewUp).normalize();
    const halfWidth = Math.abs(viewRight.x) * halfSize.x + Math.abs(viewRight.y) * halfSize.y + Math.abs(viewRight.z) * halfSize.z;
    const halfHeight = Math.abs(viewUp.x) * halfSize.x + Math.abs(viewUp.y) * halfSize.y + Math.abs(viewUp.z) * halfSize.z + aimOffset * Math.abs(viewUp.y) * 0.25;
    const halfDepth = Math.abs(viewDirection.x) * halfSize.x + Math.abs(viewDirection.y) * halfSize.y + Math.abs(viewDirection.z) * halfSize.z;
    const horizontalDistance = halfDepth + halfWidth / Math.tan(horizontalFov / 2);
    const verticalDistance = halfDepth + halfHeight / Math.tan(verticalFov / 2);
    cameraDistance = Math.max(horizontalDistance, verticalDistance, 0.5) * 1.1;

    const target = modelCenter.clone();
    target.y -= aimOffset;
    controls.target.copy(target);
    camera.up.copy(viewUp);
    camera.position.copy(target).add(viewDirection.multiplyScalar(cameraDistance));
    camera.near = Math.max(cameraDistance / 1500, 0.005);
    camera.far = cameraDistance + modelRadius * 12;
    if (scene && scene.fog) {
        scene.fog.near = Math.max(22, cameraDistance * 0.3);
        scene.fog.far = Math.max(55, cameraDistance + modelRadius * 4);
    }
    camera.updateProjectionMatrix();
    controls.update();
}

function setCameraView(view) {
    needsRender = true;
    if (!camera || !controls || !modelBounds) return;
    const directionByView = {
        front: new THREE.Vector3(0, 0.08, 1),
        side: new THREE.Vector3(1, 0.08, 0),
        top: new THREE.Vector3(0, 1, 0)
    };
    const direction = directionByView[view];
    if (!direction) return;

    camera.up.set(0, 1, 0);
    if (view === 'top') camera.up.set(0, 0, -1);
    const target = modelCenter.clone();
    target.y -= Math.min(baseModelRadius * 0.95, modelRadius * 0.75);
    camera.position.copy(target).add(direction.normalize().multiplyScalar(cameraDistance));
    controls.target.copy(target);
    controls.update();
}

function updateSectionPlane(axis) {
    needsRender = true;
    const slider = document.getElementById('section' + axis.toUpperCase());
    const output = document.getElementById('section' + axis.toUpperCase() + 'Value');
    if (!slider || !output || !renderer) return;

    const value = Number(slider.value);
    output.value = value.toFixed(2);
    output.textContent = value.toFixed(2);
    clipping[axis].plane.constant = -(clipping[axis].center - value);
}

function setSectionClipping(enabled) {
    needsRender = true;
    if (!currentModel) return;
    currentModel.traverse(function (object) {
        if (!object.isMesh) return;
        const materials = Array.isArray(object.material) ? object.material : [object.material];
        materials.forEach(function (material) {
            if (!material) return;
            material.clippingPlanes = enabled ? [clipping.x.plane, clipping.y.plane, clipping.z.plane] : [];
            material.needsUpdate = true;
        });
    });
}

function setupSectionControls() {
    if (!modelBounds) return;
    const size = modelBounds.getSize(new THREE.Vector3());
    const maxExtent = Math.max(size.x, size.y, size.z, 0.1);

    ['x', 'y', 'z'].forEach(function (axis) {
        const slider = document.getElementById('section' + axis.toUpperCase());
        const output = document.getElementById('section' + axis.toUpperCase() + 'Value');
        if (!slider || !output) return;

        const halfExtent = size[axis] / 2;
        const range = Math.max(halfExtent + maxExtent * 0.015, 0.05);
        clipping[axis].center = modelCenter[axis];
        slider.min = String(-range);
        slider.max = String(range);
        slider.step = String(Math.max(range / 160, 0.002));
        slider.value = String(range);
        updateSectionPlane(axis);
    });

    setSectionClipping(false);
}

function resetSections() {
    ['x', 'y', 'z'].forEach(function (axis) {
        const slider = document.getElementById('section' + axis.toUpperCase());
        if (slider) slider.value = slider.max;
        updateSectionPlane(axis);
    });
    setSectionClipping(false);
}

function getMeshBounds(mesh) {
    if (!mesh.geometry) return new THREE.Box3().setFromObject(mesh);
    if (!mesh.geometry.boundingBox) mesh.geometry.computeBoundingBox();
    return mesh.geometry.boundingBox.clone().applyMatrix4(mesh.matrixWorld);
}

function registerModelParts() {
    meshRecords = [];
    selectableMeshes = [];
    if (!currentModel) return;

    currentModel.updateMatrixWorld(true);
    const fullBounds = new THREE.Box3().setFromObject(currentModel);
    const center = fullBounds.getCenter(new THREE.Vector3());
    let index = 0;

    currentModel.traverse(function (object) {
        if (!object.isMesh) return;
        if (object.geometry && !object.geometry.boundingBox) object.geometry.computeBoundingBox();

        const materials = Array.isArray(object.material) ? object.material : [object.material];
        materials.forEach(function (material) {
            if (!material) return;
            material.clippingPlanes = [];
            material.needsUpdate = true;
        });

        const partBounds = getMeshBounds(object);
        const partCenter = partBounds.getCenter(new THREE.Vector3());
        const direction = partCenter.sub(center);
        direction.y *= 0.28;
        if (direction.lengthSq() < 0.0025) {
            const angle = index * 2.399963229728653;
            direction.set(Math.cos(angle), 0, Math.sin(angle));
        }
        direction.normalize();

        meshRecords.push({
            mesh: object,
            position: object.position.clone(),
            worldPosition: object.getWorldPosition(new THREE.Vector3()),
            bounds: partBounds,
            direction: direction.normalize()
        });
        selectableMeshes.push(object);
        object.castShadow = true;
        object.receiveShadow = true;
        index += 1;
    });

    const explodeButton = document.getElementById('explodeBtn');
    const slider = document.getElementById('explodeSlider');
    const lineupButton = document.getElementById('lineupBtn');
    if (explodeButton) explodeButton.disabled = meshRecords.length < 2;
    if (slider) slider.disabled = meshRecords.length < 2;
    if (lineupButton) lineupButton.disabled = meshRecords.length < 2;
}

function localPositionForWorldOffset(record, offset) {
    if (!record.mesh.parent) return record.position.clone();
    record.mesh.parent.updateWorldMatrix(true, false);
    const destination = record.worldPosition.clone().add(offset);
    return record.mesh.parent.worldToLocal(destination);
}

function applyLayout(mode, amount) {
    needsRender = true;
    if (!currentModel || meshRecords.length < 2) return;

    layoutMode = mode;
    meshRecords.forEach(function (record) {
        record.mesh.position.copy(record.position);
    });
    currentModel.updateMatrixWorld(true);

    if (mode === 'lineup') {
        const sortedRecords = meshRecords.slice().sort(function (left, right) {
            const leftCenter = left.bounds.getCenter(new THREE.Vector3());
            const rightCenter = right.bounds.getCenter(new THREE.Vector3());
            return leftCenter.x - rightCenter.x || leftCenter.z - rightCenter.z || leftCenter.y - rightCenter.y;
        });
        const gap = Math.max(baseModelRadius * 0.022, 0.035);
        const totalWidth = sortedRecords.reduce(function (sum, record) {
            return sum + record.bounds.getSize(new THREE.Vector3()).x + gap;
        }, -gap);
        let cursor = -totalWidth / 2;
        const baseCenter = modelBounds.getCenter(new THREE.Vector3());
        const baseline = modelBounds.min.y + baseModelRadius * 0.8 + gap * 0.35;

        sortedRecords.forEach(function (record) {
            const size = record.bounds.getSize(new THREE.Vector3());
            const center = record.bounds.getCenter(new THREE.Vector3());
            const targetX = cursor + size.x / 2;
            const offset = new THREE.Vector3(targetX - center.x, baseline - record.bounds.min.y, baseCenter.z - center.z);
            record.mesh.position.copy(localPositionForWorldOffset(record, offset));
            cursor += size.x + gap;
        });
    } else {
        const spread = baseModelRadius * 0.28 * (mode === 'exploded' ? amount : 0);
        meshRecords.forEach(function (record) {
            if (spread <= 0 || !record.mesh.parent) return;
            const offset = record.direction.clone().multiplyScalar(spread);
            record.mesh.position.copy(localPositionForWorldOffset(record, offset));
        });
    }

    currentModel.updateMatrixWorld(true);
    frameModel(mode !== 'lineup', mode === 'lineup' ? new THREE.Vector3(0, 0.42, 1) : null);
    const slider = document.getElementById('explodeSlider');
    const output = document.getElementById('explodePercent');
    const button = document.getElementById('explodeBtn');
    if (slider) slider.value = String(amount);
    if (output) output.textContent = Math.round(amount * 100) + '%';
    if (button) {
        button.textContent = mode === 'exploded' ? 'Собрать' : 'Разнести';
        button.classList.toggle('is-active', mode === 'exploded');
        button.setAttribute('aria-pressed', String(mode === 'exploded'));
    }
    const lineupButton = document.getElementById('lineupBtn');
    if (lineupButton) {
        lineupButton.textContent = mode === 'lineup' ? 'Собрать' : 'В ряд';
        lineupButton.classList.toggle('is-active', mode === 'lineup');
        lineupButton.setAttribute('aria-pressed', String(mode === 'lineup'));
    }
}

function applyExplode(amount) {
    applyLayout(amount > 0.005 ? 'exploded' : 'assembled', amount);
}

function applyLineup() {
    applyLayout('lineup', 0);
}

function animateExplodeTo(target) {
    if (explodeFrame) cancelAnimationFrame(explodeFrame);
    const slider = document.getElementById('explodeSlider');
    const start = Number(slider ? slider.value : 0);
    const startTime = performance.now();
    const duration = 420;

    function tick(now) {
        const progress = Math.min((now - startTime) / duration, 1);
        const eased = progress * progress * (3 - 2 * progress);
        applyExplode(start + (target - start) * eased);
        if (progress < 1) explodeFrame = requestAnimationFrame(tick);
        else explodeFrame = 0;
    }
    explodeFrame = requestAnimationFrame(tick);
}

function handlePointerMove(event) {
    if (!renderer || !camera || !currentModel || !tooltip || event.pointerType === 'touch') return;
    latestPointerEvent = event;
    if (pointerFrame) return;
    pointerFrame = requestAnimationFrame(function () {
        pointerFrame = 0;
        updateHoveredPart(latestPointerEvent);
    });
}

function updateHoveredPart(event) {
    if (!renderer || !camera || !currentModel || !tooltip || !event) return;
    const rect = renderer.domElement.getBoundingClientRect();
    pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(pointer, camera);

    const hit = raycaster.intersectObjects(selectableMeshes, false)[0];
    if (!hit) {
        hideTooltip();
        return;
    }

    const name = hit.object.name && hit.object.name.trim() ? hit.object.name : 'Элемент конструкции';
    tooltip.textContent = name;
    tooltip.style.left = event.clientX + 'px';
    tooltip.style.top = event.clientY + 'px';
    tooltip.style.display = 'block';
}

function hideTooltip() {
    if (pointerFrame) cancelAnimationFrame(pointerFrame);
    pointerFrame = 0;
    latestPointerEvent = null;
    if (tooltip) tooltip.style.display = 'none';
}

function renderLoop() {
    if (!renderer || !scene || !camera) return;
    controls.update();
    if (needsRender) {
        needsRender = false;
        renderer.render(scene, camera);
    }
    animationFrame = requestAnimationFrame(renderLoop);
}

async function loadModel(url, onProgress) {
    const format = modelFormat(url);
    let loader;
    if (format === 'gltf') loader = new GLTFLoader();
    else if (format === 'obj') {
        const { OBJLoader } = await import('three/addons/loaders/OBJLoader.js');
        loader = new OBJLoader();
    } else if (format === 'fbx') {
        const { FBXLoader } = await import('three/addons/loaders/FBXLoader.js');
        loader = new FBXLoader();
    } else {
        throw new Error('Unsupported model format');
    }
    return new Promise((resolve, reject) => {
        loader.load(url, asset => resolve(format === 'gltf' ? asset.scene : asset), onProgress, reject);
    });
}

function showLoadError(modelUrl) {
    setLoading('Не удалось открыть эту 3D-модель. Попробуйте обновить страницу.', true);
    const download = document.createElement('a');
    download.href = modelUrl;
    download.className = 'model-viewer__download';
    download.textContent = 'Скачать исходный файл';
    download.setAttribute('download', '');
    loading.appendChild(download);
    console.error('Не удалось загрузить 3D-модель.');
}

window.open3DViewer = function (modelUrl, modelTitle) {
    if (!modal || !stage || !modelUrl) return;
    disposeScene();

    modal.classList.add('is-open');
    modal.setAttribute('aria-hidden', 'false');
    document.body.classList.add('model-viewer-open');
    loading.classList.remove('is-error');
    if (titleElement) titleElement.textContent = modelTitle || '3D-модель';
    const sectionPanel = document.getElementById('sectionPanel');
    if (sectionPanel) sectionPanel.hidden = true;
    const sectionButton = document.getElementById('toggleSectionPanel');
    if (sectionButton) sectionButton.setAttribute('aria-expanded', 'false');

    loading.innerHTML = '<span class="model-viewer__spinner"></span><span id="loadingMessage">Подготовка модели…</span>';
    const freshMessage = document.getElementById('loadingMessage');
    if (freshMessage) freshMessage.textContent = 'Подготовка модели…';
    loading.hidden = false;
    configureRenderer();

    const activeLoad = ++loadToken;
    loadModel(modelUrl, function (event) {
            if (activeLoad !== loadToken || !modal.classList.contains('is-open')) return;
            if (event.lengthComputable && event.total > 0) {
                setLoading('Загрузка модели: ' + Math.round(event.loaded / event.total * 100) + '%', false);
            } else {
                setLoading('Загрузка 3D-модели…', false);
            }
        }).then(
        function (model) {
            if (activeLoad !== loadToken || !modal.classList.contains('is-open')) { disposeObject(model); return; }
            currentModel = new THREE.Group();
            currentModel.name = 'Equipment model';
            currentModel.add(model);
            const sourceBounds = new THREE.Box3().setFromObject(currentModel);
            const sourceSize = sourceBounds.getSize(new THREE.Vector3());
            const sourceCenter = sourceBounds.getCenter(new THREE.Vector3());
            const largestDimension = Math.max(sourceSize.x, sourceSize.y, sourceSize.z, 0.001);
            const scale = 4.8 / largestDimension;

            currentModel.scale.setScalar(scale);
            currentModel.position.set(
                -sourceCenter.x * scale,
                -sourceBounds.min.y * scale,
                -sourceCenter.z * scale
            );
            scene.add(currentModel);
            currentModel.updateMatrixWorld(true);
            const modelMeshes = [];
            model.traverse(function (object) {
                if (object.isMesh) modelMeshes.push(object);
            });
            modelMeshes.forEach(function (mesh) {
                currentModel.attach(mesh);
            });
            currentModel.remove(model);
            currentModel.updateMatrixWorld(true);
            modelBounds = new THREE.Box3().setFromObject(currentModel);
            modelBounds.getCenter(modelCenter);
            baseModelRadius = Math.max(modelBounds.getBoundingSphere(new THREE.Sphere()).radius, 0.1);
            modelRadius = baseModelRadius;
            // Leave a clear gap above the coordinate grid so even low components
            // remain visually separated from the axis.
            currentModel.position.y += baseModelRadius * 0.62;
            currentModel.updateMatrixWorld(true);
            modelBounds.setFromObject(currentModel);
            layoutMode = 'assembled';

            registerModelParts();
            setupSectionControls();
            frameModel();
            hideLoading();
            renderLoop();
        },
        function () {
            if (activeLoad !== loadToken || !modal.classList.contains('is-open')) return;
            showLoadError(modelUrl);
        }
    );
};

window.closeViewer = function () {
    if (!modal) return;
    loadToken += 1;
    modal.classList.remove('is-open');
    modal.setAttribute('aria-hidden', 'true');
    document.body.classList.remove('model-viewer-open');
    disposeScene();
};

function bindViewerControls() {
    document.querySelectorAll('.js-open-3d-viewer').forEach(function (button) {
        button.addEventListener('click', function () {
            window.open3DViewer(button.dataset.modelUrl, button.dataset.modelTitle);
        });
    });

    document.querySelectorAll('[data-view]').forEach(function (button) {
        button.addEventListener('click', function () {
            setCameraView(button.dataset.view);
        });
    });

    const fitButton = document.getElementById('fitModel');
    if (fitButton) fitButton.addEventListener('click', frameModel);

    const explodeButton = document.getElementById('explodeBtn');
    if (explodeButton) {
        explodeButton.addEventListener('click', function () {
            const slider = document.getElementById('explodeSlider');
            const current = Number(slider ? slider.value : 0);
            animateExplodeTo(current > 0.005 ? 0 : 1);
        });
    }

    const explodeSlider = document.getElementById('explodeSlider');
    if (explodeSlider) {
        explodeSlider.addEventListener('input', function () {
            if (explodeFrame) cancelAnimationFrame(explodeFrame);
            explodeFrame = 0;
            applyExplode(Number(explodeSlider.value));
        });
    }

    const lineupButton = document.getElementById('lineupBtn');
    if (lineupButton) {
        lineupButton.addEventListener('click', function () {
            if (explodeFrame) cancelAnimationFrame(explodeFrame);
            explodeFrame = 0;
            if (layoutMode === 'lineup') applyExplode(0);
            else applyLineup();
        });
    }

    ['x', 'y', 'z'].forEach(function (axis) {
        const slider = document.getElementById('section' + axis.toUpperCase());
        if (slider) slider.addEventListener('input', function () {
            updateSectionPlane(axis);
            setSectionClipping(true);
        });
    });

    const toggleSections = document.getElementById('toggleSectionPanel');
    const sectionPanel = document.getElementById('sectionPanel');
    if (toggleSections && sectionPanel) {
        toggleSections.addEventListener('click', function () {
            sectionPanel.hidden = !sectionPanel.hidden;
            toggleSections.setAttribute('aria-expanded', String(!sectionPanel.hidden));
        });
    }

    const closeSections = document.getElementById('closeSectionPanel');
    if (closeSections && toggleSections && sectionPanel) {
        closeSections.addEventListener('click', function () {
            sectionPanel.hidden = true;
            toggleSections.setAttribute('aria-expanded', 'false');
        });
    }

    const resetButton = document.getElementById('resetSection');
    if (resetButton) resetButton.addEventListener('click', resetSections);

    if (modal) {
        modal.addEventListener('click', function (event) {
            if (event.target === modal) window.closeViewer();
        });
    }
}

function scheduleViewerResize() {
    if (resizeFrame || !renderer || !camera || !stage) return;
    resizeFrame = requestAnimationFrame(function () {
        resizeFrame = 0;
        if (!renderer || !camera) return;
        const width = Math.max(stage.clientWidth, 1);
        const height = Math.max(stage.clientHeight, 1);
        const aspect = width / height;
        if (Math.abs(camera.aspect - aspect) < 0.0001 &&
            renderer.domElement.clientWidth === width && renderer.domElement.clientHeight === height) return;
        camera.aspect = aspect;
        camera.updateProjectionMatrix();
        renderer.setSize(width, height);
        needsRender = true;
        if (currentModel) frameModel(true);
    });
}

window.addEventListener('resize', scheduleViewerResize);

document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && modal && modal.classList.contains('is-open')) {
        window.closeViewer();
    }
});

bindViewerControls();
