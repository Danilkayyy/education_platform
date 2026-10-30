// Клиентские защиты для просмотра PDF

document.addEventListener('contextmenu', function (e) {
    if (e.target.closest('.pdf-container') || e.target.closest('#pdf-canvas')) {
        e.preventDefault();
    }
});

document.addEventListener('keydown', function (e) {
    const inPdf = e.target.closest('.pdf-container') || e.target.closest('#pdf-canvas');
    if (!inPdf) {
        return;
    }
    if ((e.ctrlKey || e.metaKey) && ['s', 'p', 'u', 'c'].includes(e.key.toLowerCase())) {
        e.preventDefault();
    }
});

document.addEventListener('selectstart', function (e) {
    if (e.target.closest('.pdf-container') || e.target.closest('#pdf-canvas')) {
        e.preventDefault();
    }
});

document.addEventListener('copy', function (e) {
    if (e.target.closest('.pdf-container') || e.target.closest('#pdf-canvas')) {
        e.preventDefault();
    }
});

document.addEventListener('dragstart', function (e) {
    if (e.target.closest('#pdf-canvas')) {
        e.preventDefault();
    }
});
