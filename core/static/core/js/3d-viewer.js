// 3d-viewer.js - Управление 3D просмотрщиком

// ========== УПРАВЛЕНИЕ ПАНЕЛЯМИ ==========

// Эта переменная запоминает - видна верхняя панель или нет (сначала да)
let topVisible = true;

// Эта функция работает когда кто-то нажал на кнопку "свернуть/развернуть" верхнюю панель
window.toggleTopPanel = function() {
    // Находим на странице контейнер с верхней панелью
    const panel = document.getElementById('topContent');
    // Находим кнопку-стрелку
    const toggle = document.getElementById('topToggle');

    // Если панель видна
    if (topVisible) {
        panel.style.display = 'none';        // Прячем панель
        toggle.style.transform = 'rotate(180deg)';  // Поворачиваем стрелку вниз
        topVisible = false;                  // Запоминаем что панель скрыта
    } else {
        panel.style.display = 'block';       // Показываем панель
        toggle.style.transform = 'rotate(0deg)';   // Возвращаем стрелку как была
        topVisible = true;                   // Запоминаем что панель видна
    }
};

// То же самое для нижней панели
let bottomVisible = true;

window.toggleBottomPanel = function() {
    const panel = document.getElementById('bottomContent');
    const toggle = document.getElementById('bottomToggle');

    if (bottomVisible) {
        panel.style.display = 'none';
        toggle.style.transform = 'rotate(180deg)';
        bottomVisible = false;
    } else {
        panel.style.display = 'block';
        toggle.style.transform = 'rotate(0deg)';
        bottomVisible = true;
    }
};

// ========== 3D ЛОГИКА ==========

// Подключаем нужные библиотеки для работы с 3D
import * as THREE from 'three';                           // Главная 3D библиотека
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';  // Управление камерой (поворот/приближение)
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';          // Загрузчик 3D моделей

// Создаем переменные для хранения всех важных 3D объектов
let scene, camera, renderer, controls;  // Сцена, камера, рендерер (рисовалка), управление
let currentModel = null;                // Текущая загруженная 3D модель
let originalPositions = new Map();      // Здесь храним начальные позиции всех деталей (чтобы потом вернуть)
let originalScales = new Map();         // Здесь храним начальные размеры всех деталей
let rotationInterval = null;            // Переменная для анимации вращения (чтобы можно было остановить)
let explodeAnimation = null;            // Переменная для анимации разнесения деталей
let centerChild = null;                 // Самая центральная деталь модели
let centerPos = null;                   // Координаты центра модели
let isExploded = false;                 // Флаг - детали сейчас разнесены или нет

// Словарь для хранения направлений, в которые разлетаются детали
let explodeDirections = new Map();

// Для всплывающих подсказок (когда наводим мышку на деталь)
let raycaster = new THREE.Raycaster();   // Луч для определения на что мы навели мышку
let mouse = new THREE.Vector2();         // Координаты мыши в 2D
let hoveredObject = null;                // Деталь на которую сейчас навели мышку
let tooltipElement = null;               // Элемент подсказки на странице

// Плоскости для разрезания модели (сечения)
let clipPlanes = {
    x: new THREE.Plane(new THREE.Vector3(1, 0, 0), 10),  // Разрез по X
    y: new THREE.Plane(new THREE.Vector3(0, 1, 0), 10),  // Разрез по Y
    z: new THREE.Plane(new THREE.Vector3(0, 0, 1), 10)   // Разрез по Z
};

// ========== ФУНКЦИИ ДЛЯ ОТЛАДКИ (для программистов) ==========
// Эти функции помогают понять что происходит внутри программы

// Показывает текущую модель
window.debugGetModel = function() { return currentModel; };
// Показывает рисовалку
window.debugGetRenderer = function() { return renderer; };
// Показывает камеру
window.debugGetCamera = function() { return camera; };
// Показывает "луч" для определения нажатий
window.debugGetRaycaster = function() { return raycaster; };

// Тестовая функция - проверяет, работает ли определение наведения на детали
window.debugTestRaycast = function() {
    console.log('🔍 ТЕСТ РЕЙКАСТА ИЗ МОДУЛЯ');

    // Если нет модели - сообщаем об ошибке
    if (!currentModel) {
        console.log('❌ Модель не загружена');
        return;
    }

    // Если нет рисовалки или камеры - ошибка
    if (!renderer || !camera) {
        console.log('❌ Рендерер или камера не готовы');
        return;
    }

    // Находим все детали (меши) в модели
    const meshes = [];
    currentModel.traverse((child) => {
        if (child.isMesh) meshes.push(child);
    });
    console.log('📊 Мешей в модели:', meshes.length);

    // Проверяем попадание в центр экрана
    const centerMouse = new THREE.Vector2(0, 0);
    raycaster.setFromCamera(centerMouse, camera);
    const intersects = raycaster.intersectObjects(meshes);
    console.log('🎯 Попаданий в центре:', intersects.length);

    if (intersects.length > 0) {
        console.log('✅ Попадание в:', intersects[0].object.name || 'безымянный');
    } else {
        console.log('❌ В центре ничего нет');
    }

    return intersects;
};

// Создаем элемент подсказки (который всплывает при наведении на деталь)
function createTooltip() {
    // Если подсказка уже есть - удаляем старую
    if (tooltipElement) {
        tooltipElement.remove();
        tooltipElement = null;
    }

    // Создаем новый div элемент
    tooltipElement = document.createElement('div');
    tooltipElement.id = 'model-tooltip';

    // Настраиваем внешний вид: цвет, отступы, тень и т.д.
    tooltipElement.style.position = 'fixed';                    // Чтобы плавал над страницей
    tooltipElement.style.backgroundColor = 'rgba(52, 73, 94, 0.95)';  // Темно-синий полупрозрачный
    tooltipElement.style.color = 'white';                       // Белый текст
    tooltipElement.style.padding = '8px 16px';                  // Отступы внутри
    tooltipElement.style.borderRadius = '20px';                 // Скругленные углы
    tooltipElement.style.fontSize = '14px';                     // Размер шрифта
    tooltipElement.style.fontWeight = '500';                    // Жирность
    tooltipElement.style.pointerEvents = 'none';                // Чтобы мышка не мешала
    tooltipElement.style.zIndex = '10002';                      // Поверх всего
    tooltipElement.style.display = 'none';                      // Сначала скрыта
    tooltipElement.style.boxShadow = '0 4px 15px rgba(0,0,0,0.3)';  // Тень
    tooltipElement.style.border = '1px solid #3498db';          // Синяя рамка
    tooltipElement.style.whiteSpace = 'nowrap';                 // Текст в одну строку
    tooltipElement.style.backdropFilter = 'blur(5px)';          // Размытие фона

    // Добавляем маленькую стрелочку внизу подсказки
    const arrow = document.createElement('div');
    arrow.style.position = 'absolute';
    arrow.style.bottom = '-6px';
    arrow.style.left = '50%';
    arrow.style.transform = 'translateX(-50%)';
    arrow.style.width = '0';
    arrow.style.height = '0';
    arrow.style.borderLeft = '6px solid transparent';
    arrow.style.borderRight = '6px solid transparent';
    arrow.style.borderTop = '6px solid rgba(52, 73, 94, 0.95)';
    tooltipElement.appendChild(arrow);

    // Добавляем подсказку на страницу
    document.body.appendChild(tooltipElement);
    console.log('✅ Подсказка создана и добавлена в DOM');
}

// Просто возвращает имя детали (ничего сложного)
function formatPartName(name) {
    if (!name || name === '') return 'Node';
    return name;
}

// ========== ГЛАВНЫЙ ОБРАБОТЧИК ДВИЖЕНИЯ МЫШИ ==========
// Эта функция вызывается каждый раз, когда мы двигаем мышкой
function onMouseMove(event) {
    // Если нет модели или рисовалки - выходим (ничего не делаем)
    if (!currentModel || !renderer || !camera) return;

    // Получаем координаты и размеры canvas (области где рисуется 3D)
    const rect = renderer.domElement.getBoundingClientRect();

    // Если мышка ушла за пределы canvas - прячем подсказку и выходим
    if (event.clientX < rect.left || event.clientX > rect.right ||
        event.clientY < rect.top || event.clientY > rect.bottom) {
        if (tooltipElement) tooltipElement.style.display = 'none';
        return;
    }

    // Переводим координаты мыши в "3D координаты" (от -1 до 1)
    mouse.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    mouse.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;

    // Настраиваем точность определения (чем меньше число - тем точнее)
    raycaster.params.Points.threshold = 0.001;
    raycaster.params.Line.threshold = 0.001;
    raycaster.params.Mesh.threshold = 0.001;
    raycaster.far = Infinity;  // Видеть на бесконечность

    // Пускаем луч из позиции мыши
    raycaster.setFromCamera(mouse, camera);

    // Собираем все детали (меши) из модели
    const meshes = [];
    currentModel.traverse((child) => {
        if (child.isMesh) {
            meshes.push(child);
        }
    });

    // Проверяем, во что попал луч (сначала с высокой точностью)
    let intersects = raycaster.intersectObjects(meshes);

    // Если ничего не попалось - пробуем с менее точной настройкой
    if (intersects.length === 0) {
        raycaster.params.Points.threshold = 0.01;
        raycaster.params.Line.threshold = 0.01;
        raycaster.params.Mesh.threshold = 0.01;
        intersects = raycaster.intersectObjects(meshes);
    }

    // Если всё равно ничего - пробуем с еще более грубой настройкой
    if (intersects.length === 0) {
        raycaster.params.Points.threshold = 0.1;
        raycaster.params.Line.threshold = 0.1;
        raycaster.params.Mesh.threshold = 0.1;
        intersects = raycaster.intersectObjects(meshes);
    }

    // Если всё равно ничего - пробуем пустить несколько лучей чуть в стороны
    if (intersects.length === 0) {
        const offsets = [
            {x: 0, y: 0},           // Центр
            {x: 0.005, y: 0},       // Чуть правее
            {x: -0.005, y: 0},      // Чуть левее
            {x: 0, y: 0.005},       // Чуть выше
            {x: 0, y: -0.005},      // Чуть ниже
            {x: 0.005, y: 0.005},   // Выше-правее
            {x: -0.005, y: -0.005}  // Ниже-левее
        ];

        // Пробуем каждый луч
        for (let offset of offsets) {
            const testMouse = new THREE.Vector2(
                mouse.x + offset.x,
                mouse.y + offset.y
            );
            raycaster.setFromCamera(testMouse, camera);
            const testIntersects = raycaster.intersectObjects(meshes);
            if (testIntersects.length > 0) {
                intersects = testIntersects;
                break;  // Нашли - выходим из цикла
            }
        }
    }

    // Если раньше была подсвечена какая-то деталь - убираем подсветку
    if (hoveredObject) {
        // Восстанавливаем оригинальный цвет детали
        if (hoveredObject.userData.originalColor) {
            if (Array.isArray(hoveredObject.material)) {
                hoveredObject.material.forEach((mat, index) => {
                    if (mat.color && hoveredObject.userData.originalColor[index]) {
                        mat.color.copy(hoveredObject.userData.originalColor[index]);
                    }
                });
            } else {
                if (hoveredObject.material.color && hoveredObject.userData.originalColor) {
                    hoveredObject.material.color.copy(hoveredObject.userData.originalColor);
                }
            }
        }
        hoveredObject = null;  // Сбрасываем запомненную деталь
    }

    // Если луч во что-то попал
    if (intersects.length > 0) {
        // Сортируем по расстоянию до камеры (ближайшее первым)
        intersects.sort((a, b) => a.distance - b.distance);
        hoveredObject = intersects[0].object;  // Запоминаем деталь

        // Если у детали еще нет сохраненного оригинального цвета - сохраняем
        if (!hoveredObject.userData.originalColor) {
            if (Array.isArray(hoveredObject.material)) {
                // Если у детали несколько материалов (бывает)
                hoveredObject.userData.originalColor = hoveredObject.material.map(mat =>
                    mat.color ? mat.color.clone() : new THREE.Color(0xffffff)
                );
            } else {
                // Обычный один материал
                hoveredObject.userData.originalColor = hoveredObject.material.color ?
                    hoveredObject.material.color.clone() : new THREE.Color(0xffffff);
            }
        }

        // Подсвечиваем деталь ярко-желтым цветом
        try {
            if (Array.isArray(hoveredObject.material)) {
                hoveredObject.material.forEach(mat => {
                    if (mat.color) {
                        mat.color.setHex(0xffaa00);  // Желтый
                    }
                });
            } else {
                if (hoveredObject.material.color) {
                    hoveredObject.material.color.setHex(0xffaa00);
                }
            }
        } catch (e) {}

        // Показываем подсказку с названием детали
        if (tooltipElement) {
            const name = hoveredObject.name || 'Node';
            tooltipElement.textContent = `🔧 ${name}`;
            tooltipElement.style.display = 'block';
            tooltipElement.style.left = (event.clientX + 20) + 'px';   // Рядом с мышкой
            tooltipElement.style.top = (event.clientY - 40) + 'px';    // Чуть выше мышки
        }
    } else {
        // Ничего не нашли - прячем подсказку
        if (tooltipElement) {
            tooltipElement.style.display = 'none';
        }
    }
}

// ========== ГЛАВНАЯ ФУНКЦИЯ ОТКРЫТИЯ 3D ПРОСМОТРЩИКА ==========
window.open3DViewer = function(modelUrl) {
    console.log('📦 Загрузка модели из:', modelUrl);

    // Находим нужные элементы на странице
    const modal = document.getElementById('viewerModal');        // Окно просмотрщика
    const container = document.getElementById('viewerContainer'); // Контейнер для 3D
    const loading = document.getElementById('loadingIndicator');  // Индикатор загрузки

    // Показываем окно и индикатор загрузки
    modal.style.display = 'block';
    loading.style.display = 'block';
    container.innerHTML = '';  // Очищаем контейнер

    // Создаем подсказку для наведения на детали
    createTooltip();

    try {
        // ===== СОЗДАЕМ 3D СЦЕНУ =====
        scene = new THREE.Scene();                    // Создаем сцену (мир где всё происходит)
        scene.background = new THREE.Color(0x111122); // Темно-синий фон
        addStars();                                   // Добавляем звездочки на фон

        // ===== НАСТРАИВАЕМ КАМЕРУ =====
        const aspect = container.clientWidth / container.clientHeight;
        camera = new THREE.PerspectiveCamera(45, aspect, 0.1, 1000);  // Угол обзора 45°

        // В зависимости от устройства (телефон или компьютер) ставим камеру по-разному
        if (window.innerWidth <= 768) {
            camera.position.set(4, 2.5, 6);   // Для телефона - поближе
        } else {
            camera.position.set(5, 3, 8);     // Для компьютера - подальше
        }

        // ===== СОЗДАЕМ РЕНДЕРЕР (РИСОВАЛКУ) =====
        renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });  // Сглаживание включено
        renderer.setSize(container.clientWidth, container.clientHeight);        // Размер во весь контейнер
        renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));           // Четкость изображения
        renderer.shadowMap.enabled = true;                                      // Включаем тени
        renderer.clippingPlanes = [clipPlanes.x, clipPlanes.y, clipPlanes.z];   // Включаем разрезы
        container.appendChild(renderer.domElement);                             // Добавляем на страницу

        // ===== ДОБАВЛЯЕМ ОБРАБОТЧИК ДВИЖЕНИЯ МЫШИ =====
        renderer.domElement.addEventListener('mousemove', onMouseMove);

        // Когда мышь уходит за пределы canvas - прячем подсказку
        renderer.domElement.addEventListener('mouseleave', () => {
            if (tooltipElement) {
                tooltipElement.style.display = 'none';
            }
        });

        // ===== НАСТРАИВАЕМ УПРАВЛЕНИЕ КАМЕРОЙ =====
        controls = new OrbitControls(camera, renderer.domElement);
        controls.enableDamping = true;          // Плавное движение
        controls.dampingFactor = 0.05;          // Степень плавности
        controls.autoRotate = false;            // Не вращать автоматически
        controls.enableZoom = true;              // Можно приближать

        // На телефонах чувствительность поменьше
        if (window.innerWidth <= 768) {
            controls.rotateSpeed = 0.8;
            controls.zoomSpeed = 0.8;
        }

        controls.target.set(0, 1, 0);  // Куда смотрит камера

        // ===== ДОБАВЛЯЕМ ОСВЕЩЕНИЕ =====
        const ambientLight = new THREE.AmbientLight(0x404060);  // Фоновый свет (рассеянный)
        scene.add(ambientLight);

        const dirLight = new THREE.DirectionalLight(0xffffff, 1); // Яркий направленный свет
        dirLight.position.set(2, 5, 3);   // Светит сверху-сбоку
        scene.add(dirLight);

        const fillLight = new THREE.PointLight(0x446688, 0.5);    // Дополнительный свет от точки
        fillLight.position.set(-3, 2, 4);
        scene.add(fillLight);

        // ===== ДОБАВЛЯЕМ СЕТКУ-ПОЛ (для ориентира) =====
        const gridHelper = new THREE.GridHelper(20, 20, 0x3498db, 0x2c3e50);
        scene.add(gridHelper);

        // ===== ЗАГРУЖАЕМ 3D МОДЕЛЬ =====
        const loader = new GLTFLoader();  // Создаем загрузчик
        loader.load(
            modelUrl,  // Адрес модели

            // Функция которая выполнится при УСПЕШНОЙ загрузке
            (gltf) => {
                console.log('✅ Модель загружена успешно');
                currentModel = gltf.scene;  // Сохраняем модель

                // Вычисляем размеры модели
                const box = new THREE.Box3().setFromObject(currentModel);
                const size = box.getSize(new THREE.Vector3());
                const maxDim = Math.max(size.x, size.y, size.z);
                const scale = 5 / maxDim;  // Подгоняем размер чтобы влезла в экран
                currentModel.scale.set(scale, scale, scale);
                currentModel.position.y = 1;  // Поднимаем чуть выше пола

                scene.add(currentModel);  // Добавляем модель на сцену

                // Сохраняем начальные позиции всех деталей и находим центр
                console.log('🔍 Поиск деталей...');
                let count = 0;
                const centerPoint = new THREE.Vector3(0, 1, 0);
                let minDist = Infinity;

                // Проходим по всем деталям модели
                currentModel.traverse((child) => {
                    if (child.isMesh) {  // Если это деталь (меш)
                        count++;
                        const localPos = child.position.clone();
                        // Сохраняем начальную позицию
                        originalPositions.set(child.uuid, localPos.clone());
                        // Сохраняем начальный размер
                        originalScales.set(child.uuid, child.scale.clone());

                        // Ищем самую центральную деталь
                        const dist = localPos.distanceTo(centerPoint);
                        if (dist < minDist) {
                            minDist = dist;
                            centerChild = child;
                            centerPos = localPos.clone();
                        }

                        // Настраиваем разрезы для этой детали
                        if (child.material) {
                            if (Array.isArray(child.material)) {
                                child.material.forEach(mat => {
                                    mat.clippingPlanes = [clipPlanes.x, clipPlanes.y, clipPlanes.z];
                                });
                            } else {
                                child.material.clippingPlanes = [clipPlanes.x, clipPlanes.y, clipPlanes.z];
                            }
                        }

                        console.log(`🔧 Деталь ${count}: ${child.name || 'безымянная'}`);
                    }
                });

                console.log(`📊 Всего деталей: ${count}`);
                console.log('🎯 Центральная деталь:', centerChild?.name || 'безымянная');

                // Настраиваем камеру на центр модели
                if (window.innerWidth <= 768) {
                    camera.position.set(4, 2.5, 6);
                } else {
                    camera.position.set(5, 3, 8);
                }
                controls.target.set(0, 1.5, 0);
                controls.update();

                // Прячем индикатор загрузки
                loading.style.display = 'none';

                // Запускаем анимацию
                animate();

                // Настраиваем кнопки вращения
                setupRotationHandlers();
                // Настраиваем ползунки разрезов
                setupSectionControls();
            },

            // Функция для отслеживания ПРОГРЕССА загрузки
            (xhr) => {
                const percent = Math.floor((xhr.loaded / xhr.total) * 100);
                document.querySelector('#loadingIndicator div:last-child').textContent = `Загрузка: ${percent}%`;
            },

            // Функция при ОШИБКЕ загрузки
            (error) => {
                console.error('❌ Ошибка загрузки:', error);
                loading.style.display = 'none';
                container.innerHTML = `
                    <div style="color: white; text-align: center; padding: 20px;">
                        <div style="font-size: 64px; margin-bottom: 20px;">😕</div>
                        <h3>Не удалось загрузить 3D модель</h3>
                        <a href="${modelUrl}" download style="display: inline-block; margin-top: 20px; padding: 10px 30px; background: #ff6b00; color: white; text-decoration: none; border-radius: 5px;">
                            ⬇️ Скачать файл
                        </a>
                    </div>
                `;
            }
        );

    } catch (error) {
        console.error('❌ Ошибка:', error);
        loading.style.display = 'none';
    }
};

// ===== НАСТРОЙКА ПОЛЗУНКОВ РАЗРЕЗОВ (СЕЧЕНИЙ) =====
function setupSectionControls() {
    // Находим ползунки на странице
    const sliderX = document.getElementById('sectionX');
    const sliderY = document.getElementById('sectionY');
    const sliderZ = document.getElementById('sectionZ');

    if (!sliderX || !sliderY || !sliderZ) return;

    // Начальные значения плоскостей отсечения
    clipPlanes.x.constant = 10;
    clipPlanes.y.constant = 10;
    clipPlanes.z.constant = 10;
    renderer.clippingPlanes = [clipPlanes.x, clipPlanes.y, clipPlanes.z];

    // Когда двигают ползунок X
    sliderX.addEventListener('input', (e) => {
        const val = parseFloat(e.target.value);
        document.getElementById('sectionXValue').textContent = val.toFixed(1);  // Показываем значение
        clipPlanes.x.constant = val;        // Меняем плоскость отсечения
        renderer.clippingPlanes = [clipPlanes.x, clipPlanes.y, clipPlanes.z];  // Применяем
    });

    // Когда двигают ползунок Y
    sliderY.addEventListener('input', (e) => {
        const val = parseFloat(e.target.value);
        document.getElementById('sectionYValue').textContent = val.toFixed(1);
        clipPlanes.y.constant = val;
        renderer.clippingPlanes = [clipPlanes.x, clipPlanes.y, clipPlanes.z];
    });

    // Когда двигают ползунок Z
    sliderZ.addEventListener('input', (e) => {
        const val = parseFloat(e.target.value);
        document.getElementById('sectionZValue').textContent = val.toFixed(1);
        clipPlanes.z.constant = val;
        renderer.clippingPlanes = [clipPlanes.x, clipPlanes.y, clipPlanes.z];
    });
}

// ===== СБРОС ВСЕХ РАЗРЕЗОВ =====
window.resetSection = function() {
    const sliderX = document.getElementById('sectionX');
    const sliderY = document.getElementById('sectionY');
    const sliderZ = document.getElementById('sectionZ');

    // Возвращаем все ползунки в начальное положение
    if (sliderX) {
        sliderX.value = 10;
        document.getElementById('sectionXValue').textContent = '10.0';
        clipPlanes.x.constant = 10;
    }
    if (sliderY) {
        sliderY.value = 10;
        document.getElementById('sectionYValue').textContent = '10.0';
        clipPlanes.y.constant = 10;
    }
    if (sliderZ) {
        sliderZ.value = 10;
        document.getElementById('sectionZValue').textContent = '10.0';
        clipPlanes.z.constant = 10;
    }
    renderer.clippingPlanes = [clipPlanes.x, clipPlanes.y, clipPlanes.z];
};

// ===== ВКЛЮЧЕНИЕ РАЗНЕСЕННОГО ВИДА (ДЕТАЛИ РАЗЛЕТАЮТСЯ) =====
window.toggleExplode = function() {
    console.log('💥 Разнесенный вид');

    // Проверяем что модель загружена и есть центральная деталь
    if (!currentModel || originalPositions.size === 0 || !centerChild || !centerPos) {
        console.log('⚠️ Нет модели или не найдена центральная деталь');
        return;
    }

    const btn = document.getElementById('explodeBtn');

    // Если уже идет анимация разнесения - останавливаем
    if (explodeAnimation) {
        clearInterval(explodeAnimation);
        explodeAnimation = null;
        btn.classList.remove('active');
        btn.textContent = '📐 Анимация';
        resetExplode();
        isExploded = false;
    }
    // Если детали уже разнесены - возвращаем обратно
    else if (isExploded) {
        btn.classList.remove('active');
        btn.textContent = '📐 Анимация';
        resetExplode();
        isExploded = false;
    }
    // Запускаем анимацию разнесения
    else {
        btn.classList.add('active');
        btn.textContent = '⏸️ Стоп';
        let explodeAmount = 0;

        explodeAnimation = setInterval(() => {
            explodeAmount += 0.02;  // Каждый шаг увеличиваем на 2%

            if (explodeAmount >= 1.0) {  // Достигли 100% - останавливаем
                clearInterval(explodeAnimation);
                explodeAnimation = null;
                isExploded = true;
                btn.classList.remove('active');
                btn.textContent = '📐 Анимация';
                applyExplode(1.0);
            } else {
                applyExplode(explodeAmount);  // Применяем разнесение на текущий процент
                // Обновляем ползунок
                const slider = document.getElementById('explodeSlider');
                if (slider) {
                    slider.value = explodeAmount;
                    document.getElementById('explodePercent').textContent = Math.round(explodeAmount * 100) + '%';
                }
            }
        }, 30);  // Каждые 30 миллисекунд
    }
};

// ===== ПРИМЕНЕНИЕ РАЗНЕСЕНИЯ ДЕТАЛЕЙ =====
function applyExplode(amount) {
    if (!currentModel || !centerChild || !centerPos) return;

    const maxOffset = 5000.0;  // Максимальное расстояние разлета

    // Если направления еще не посчитаны - считаем их
    if (explodeDirections.size === 0) {
        currentModel.traverse((child) => {
            if (child.isMesh) {
                const originalPos = originalPositions.get(child.uuid);
                if (originalPos && child !== centerChild) {
                    // Направление от центра детали
                    const direction = new THREE.Vector3().subVectors(originalPos, centerPos).normalize();

                    // Если деталь в самом центре - даем случайное направление по осям
                    if (direction.length() < 0.1 || isNaN(direction.x)) {
                        const axes = [
                            new THREE.Vector3(1, 0, 0),
                            new THREE.Vector3(-1, 0, 0),
                            new THREE.Vector3(0, 1, 0),
                            new THREE.Vector3(0, -1, 0),
                            new THREE.Vector3(0, 0, 1),
                            new THREE.Vector3(0, 0, -1)
                        ];
                        const index = Math.abs(child.uuid.split('').reduce((a, b) => a + b.charCodeAt(0), 0)) % axes.length;
                        direction.copy(axes[index]);
                    }

                    explodeDirections.set(child.uuid, direction.clone());
                }
            }
        });
        console.log('🎯 Направления разнесения сохранены');
    }

    // Перемещаем каждую деталь
    currentModel.traverse((child) => {
        if (child.isMesh) {
            const originalPos = originalPositions.get(child.uuid);
            if (originalPos) {
                if (child === centerChild) {
                    // Центральная деталь остается на месте
                    child.position.copy(centerPos);
                } else {
                    const direction = explodeDirections.get(child.uuid);
                    if (direction) {
                        const distance = originalPos.distanceTo(centerPos);
                        const distanceFactor = Math.min(distance / 3.0, 1.0);
                        const offset = maxOffset * amount * (0.8 + distanceFactor * 0.4);
                        const newPos = centerPos.clone().add(direction.clone().multiplyScalar(offset));
                        child.position.copy(newPos);
                    }
                }
            }
        }
    });
}

// ===== ОБНОВЛЕНИЕ РАЗНЕСЕНИЯ ИЗ ПОЛЗУНКА =====
window.updateExplodeFromSlider = function(value) {
    if (!currentModel || !centerChild || !centerPos) return;

    const val = parseFloat(value);
    document.getElementById('explodePercent').textContent = Math.round(val * 100) + '%';

    // Останавливаем анимацию если она запущена
    if (explodeAnimation) {
        clearInterval(explodeAnimation);
        explodeAnimation = null;
        document.getElementById('explodeBtn').classList.remove('active');
        document.getElementById('explodeBtn').textContent = '📐 Анимация';
        isExploded = false;
    }

    // Применяем разнесение
    applyExplode(val);
};

// ===== СБРОС РАЗНЕСЕНИЯ (ВСЕ ДЕТАЛИ НА МЕСТО) =====
function resetExplode() {
    if (!currentModel) return;

    // Возвращаем каждую деталь на её изначальную позицию
    currentModel.traverse((child) => {
        if (child.isMesh) {
            const originalPos = originalPositions.get(child.uuid);
            if (originalPos) {
                child.position.copy(originalPos);
            }
            const originalScale = originalScales.get(child.uuid);
            if (originalScale) {
                child.scale.copy(originalScale);
            }
        }
    });

    // Очищаем сохраненные направления
    explodeDirections.clear();

    // Сбрасываем ползунок
    const slider = document.getElementById('explodeSlider');
    if (slider) {
        slider.value = 0;
        document.getElementById('explodePercent').textContent = '0%';
    }
}

window.resetExplode = resetExplode;

// ===== НАСТРОЙКА КНОПОК ВРАЩЕНИЯ МОДЕЛИ =====
function setupRotationHandlers() {
    // Находим кнопки
    const btnX = document.getElementById('rotateXBtn');
    const btnY = document.getElementById('rotateYBtn');
    const btnZ = document.getElementById('rotateZBtn');

    if (!btnX || !btnY || !btnZ) return;

    // Функция начала вращения
    function startRotation(axis) {
        if (rotationInterval) clearInterval(rotationInterval);
        rotationInterval = setInterval(() => {
            if (currentModel) {
                if (axis === 'x') currentModel.rotation.x += 0.02;  // Вращаем по X
                if (axis === 'y') currentModel.rotation.y += 0.02;  // Вращаем по Y
                if (axis === 'z') currentModel.rotation.z += 0.02;  // Вращаем по Z
            }
        }, 50);  // Каждые 50 миллисекунд
    }

    // Функция остановки вращения
    function stopRotation() {
        if (rotationInterval) {
            clearInterval(rotationInterval);
            rotationInterval = null;
        }
    }

    // Назначаем обработчики для мыши
    btnX.addEventListener('mousedown', () => startRotation('x'));
    btnX.addEventListener('mouseup', stopRotation);
    btnX.addEventListener('mouseleave', stopRotation);

    btnY.addEventListener('mousedown', () => startRotation('y'));
    btnY.addEventListener('mouseup', stopRotation);
    btnY.addEventListener('mouseleave', stopRotation);

    btnZ.addEventListener('mousedown', () => startRotation('z'));
    btnZ.addEventListener('mouseup', stopRotation);
    btnZ.addEventListener('mouseleave', stopRotation);

    // Для сенсорных экранов (телефоны/планшеты)
    btnX.addEventListener('touchstart', (e) => {
        e.preventDefault();
        startRotation('x');
    });
    btnX.addEventListener('touchend', stopRotation);

    btnY.addEventListener('touchstart', (e) => {
        e.preventDefault();
        startRotation('y');
    });
    btnY.addEventListener('touchend', stopRotation);

    btnZ.addEventListener('touchstart', (e) => {
        e.preventDefault();
        startRotation('z');
    });
    btnZ.addEventListener('touchend', stopRotation);
}

// ===== ДОБАВЛЕНИЕ ЗВЕЗД НА ФОН =====
function addStars() {
    // На телефонах звезд поменьше (500), на компьютере побольше (1000)
    const starsCount = window.innerWidth <= 768 ? 500 : 1000;
    const starsGeometry = new THREE.BufferGeometry();      // Геометрия для звезд
    const starsPositions = new Float32Array(starsCount * 3);  // Массив для координат

    // Генерируем случайные координаты для каждой звезды
    for (let i = 0; i < starsCount * 3; i += 3) {
        starsPositions[i] = (Math.random() - 0.5) * 200;     // X
        starsPositions[i + 1] = (Math.random() - 0.5) * 200; // Y
        starsPositions[i + 2] = (Math.random() - 0.5) * 200; // Z
    }

    starsGeometry.setAttribute('position', new THREE.BufferAttribute(starsPositions, 3));
    const starsMaterial = new THREE.PointsMaterial({ color: 0xffffff, size: 0.1 });  // Белые точки
    const stars = new THREE.Points(starsGeometry, starsMaterial);
    scene.add(stars);
}

// ===== ГЛАВНЫЙ АНИМАЦИОННЫЙ ЦИКЛ =====
// Эта функция вызывается 60 раз в секунду и перерисовывает 3D сцену
function animate() {
    requestAnimationFrame(animate);  // Запускаем снова в следующем кадре
    if (controls) controls.update();  // Обновляем управление камерой
    if (renderer && scene && camera) renderer.render(scene, camera);  // Рисуем сцену
}

// ===== СБРОС ВРАЩЕНИЯ МОДЕЛИ =====
window.resetRotation = function() {
    if (currentModel) currentModel.rotation.set(0, 0, 0);  // Обнуляем углы поворота
};

// ===== ЗАКРЫТИЕ ПРОСМОТРЩИКА =====
window.closeViewer = function() {
    // Убираем подсказку
    if (tooltipElement) {
        tooltipElement.remove();
        tooltipElement = null;
    }

    // Убираем обработчик мыши
    if (renderer) {
        renderer.domElement.removeEventListener('mousemove', onMouseMove);
    }

    // Прячем окно и очищаем контейнер
    document.getElementById('viewerModal').style.display = 'none';
    document.getElementById('viewerContainer').innerHTML = '';

    // Очищаем ресурсы
    if (renderer) renderer.dispose();
    if (rotationInterval) clearInterval(rotationInterval);
    if (explodeAnimation) clearInterval(explodeAnimation);
    originalPositions.clear();
    originalScales.clear();
    explodeDirections.clear();

    document.body.style.overflow = 'auto';  // Возвращаем прокрутку страницы
};

// ===== ПРИ ИЗМЕНЕНИИ РАЗМЕРА ОКНА =====
window.addEventListener('resize', () => {
    if (camera && renderer) {
        const container = document.getElementById('viewerContainer');
        camera.aspect = container.clientWidth / container.clientHeight;
        camera.updateProjectionMatrix();        // Обновляем пропорции камеры
        renderer.setSize(container.clientWidth, container.clientHeight);  // Меняем размер рисовалки
    }
});

// ===== НАЖАТИЕ КЛАВИШИ ESC =====
document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') window.closeViewer();  // Нажали ESC - закрываем просмотрщик
});