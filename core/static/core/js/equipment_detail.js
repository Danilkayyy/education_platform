// ========== ГАЛЕРЕЯ ИЗОБРАЖЕНИЙ ==========
        const mainImageElement = document.getElementById('mainImage');
        const imageUrls = Array.from(
            document.querySelectorAll('.gallery-thumbnail img'),
            image => image.currentSrc || image.src
        );
        if (imageUrls.length === 0 && mainImageElement?.src) {
            imageUrls.push(mainImageElement.currentSrc || mainImageElement.src);
        }
        const modalImageUrls = [...imageUrls];
        let currentImageIndex = Math.max(0, imageUrls.indexOf(mainImageElement?.src));
        let modalCurrentIndex = 0;

        // Текущий URL изображения для модального окна
        let currentImageUrl = mainImageElement?.src || '';

        function changeImage(url) {
            const normalizedUrl = new URL(url, document.baseURI).href;
            if (!mainImageElement || !imageUrls.includes(normalizedUrl)) return;
            mainImageElement.src = normalizedUrl;
            currentImageUrl = normalizedUrl;
            currentImageIndex = imageUrls.indexOf(normalizedUrl);

            // Обновляем активный класс у миниатюр
            const thumbnails = document.querySelectorAll('.gallery-thumbnail');
            thumbnails.forEach((thumb, index) => {
                if (index === currentImageIndex) {
                    thumb.classList.add('active');
                } else {
                    thumb.classList.remove('active');
                }
            });
        }

        function nextImage() {
            if (imageUrls.length > 0) {
                currentImageIndex = (currentImageIndex + 1) % imageUrls.length;
                const newUrl = imageUrls[currentImageIndex];
                mainImageElement.src = newUrl;
                currentImageUrl = newUrl;

                // Обновляем активный класс у миниатюр
                const thumbnails = document.querySelectorAll('.gallery-thumbnail');
                thumbnails.forEach((thumb, index) => {
                    if (index === currentImageIndex) {
                        thumb.classList.add('active');
                        // Прокручиваем к активной миниатюре
                        thumb.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'center' });
                    } else {
                        thumb.classList.remove('active');
                    }
                });
            }
        }

        function prevImage() {
            if (imageUrls.length > 0) {
                currentImageIndex = (currentImageIndex - 1 + imageUrls.length) % imageUrls.length;
                const newUrl = imageUrls[currentImageIndex];
                mainImageElement.src = newUrl;
                currentImageUrl = newUrl;

                // Обновляем активный класс у миниатюр
                const thumbnails = document.querySelectorAll('.gallery-thumbnail');
                thumbnails.forEach((thumb, index) => {
                    if (index === currentImageIndex) {
                        thumb.classList.add('active');
                        // Прокручиваем к активной миниатюре
                        thumb.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'center' });
                    } else {
                        thumb.classList.remove('active');
                    }
                });
            }
        }

        // ========== МОДАЛЬНОЕ ОКНО С ПОДДЕРЖКОЙ КЛАВИАТУРЫ ==========

        // Обновляем функцию открытия модального окна
        function openImageModal(imageUrl) {
            if (!imageUrl || modalImageUrls.length === 0) return;

            // Находим индекс текущего изображения
            modalCurrentIndex = modalImageUrls.indexOf(imageUrl);
            if (modalCurrentIndex === -1) modalCurrentIndex = 0;

            // Обновляем изображение и счетчик
            updateModalImage();

            // Показываем модальное окно
            document.getElementById('imageModal').style.display = 'block';
            document.body.style.overflow = 'hidden';

            // Добавляем обработчики клавиш
            document.addEventListener('keydown', handleModalKeyPress);
        }

        // Закрытие модального окна
        function closeImageModal(event) {
            if (event) event.stopPropagation();
            document.getElementById('imageModal').style.display = 'none';
            document.body.style.overflow = 'auto';

            // Удаляем обработчики клавиш
            document.removeEventListener('keydown', handleModalKeyPress);
        }

        // Переключение на предыдущее изображение
        function prevImageModal(event) {
            if (event) event.stopPropagation();
            if (modalImageUrls.length === 0) return;

            modalCurrentIndex = (modalCurrentIndex - 1 + modalImageUrls.length) % modalImageUrls.length;
            updateModalImage();
        }

        // Переключение на следующее изображение
        function nextImageModal(event) {
            if (event) event.stopPropagation();
            if (modalImageUrls.length === 0) return;

            modalCurrentIndex = (modalCurrentIndex + 1) % modalImageUrls.length;
            updateModalImage();
        }

        // Обновление изображения и счетчика в модальном окне
        function updateModalImage() {
            if (modalImageUrls.length === 0) return;

            const expandedImage = document.getElementById('expandedImage');
            if (!expandedImage) return;
            expandedImage.src = modalImageUrls[modalCurrentIndex];

            // Обновляем счетчик
            const counter = document.getElementById('imageCounter');
            if (counter) {
                counter.textContent = `${modalCurrentIndex + 1} из ${modalImageUrls.length}`;
            }
        }

        // Обработчик нажатий клавиш
        function handleModalKeyPress(event) {
            switch(event.key) {
                case 'ArrowLeft': // Стрелка влево
                    event.preventDefault();
                    prevImageModal(event);
                    break;
                case 'ArrowRight': // Стрелка вправо
                    event.preventDefault();
                    nextImageModal(event);
                    break;
                case 'Escape': // ESC
                    event.preventDefault();
                    closeImageModal(event);
                    break;
            }
        }
