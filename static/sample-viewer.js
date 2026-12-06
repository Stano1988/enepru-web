(() => {
  const viewer = document.querySelector('#sample-viewer');
  let pages = [];
  const image = viewer.querySelector('#sample-full');
  const scroll = image.parentElement;
  const zoom = viewer.querySelector('#sample-zoom');
  const prev = viewer.querySelector('#sample-prev');
  const next = viewer.querySelector('#sample-next');
  let active = 0;
  let touchStart;
  function show(index) {
    active = Math.max(0, Math.min(index, pages.length - 1));
    const page = pages[active].querySelector('img');
    image.src = pages[active].dataset.fullSrc || page.src;
    image.alt = page.alt;
    viewer.querySelector('#sample-title').textContent = page.alt;
    viewer.querySelector('#sample-position').textContent = (active + 1) + ' / ' + pages.length;
    prev.disabled = active === 0;
    next.disabled = active === pages.length - 1;
    zoom.setAttribute('aria-pressed', 'false');
    scroll.classList.remove('enlarged');
    scroll.scrollTo(0, 0);
  }
  document.querySelectorAll('[data-reader-group]').forEach(group => {
    const buttons = Array.from(group.querySelectorAll('button'));
    buttons.forEach((button, index) => button.addEventListener('click', () => {
      pages = buttons;
      viewer.classList.toggle('drawing-reader', Boolean(button.dataset.fullSrc));
      viewer.showModal();
      show(index);
    }));
  });
  prev.onclick = () => show(active - 1);
  next.onclick = () => show(active + 1);
  zoom.onclick = () => zoom.setAttribute('aria-pressed', String(scroll.classList.toggle('enlarged')));
  viewer.querySelector('#sample-close').onclick = () => viewer.close();
  viewer.addEventListener('keydown', event => {
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault();
      show(active + (event.key === 'ArrowLeft' ? -1 : 1));
    }
  });
  scroll.addEventListener('touchstart', event => {
    touchStart = event.touches.length === 1 ? event.touches[0] : null;
  }, {passive:true});
  scroll.addEventListener('touchend', event => {
    if (!touchStart || scroll.classList.contains('enlarged')) return;
    const end = event.changedTouches[0];
    const dx = end.clientX - touchStart.clientX;
    if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(end.clientY - touchStart.clientY)) show(active + (dx < 0 ? 1 : -1));
    touchStart = null;
  }, {passive:true});
  document.addEventListener('site:routechange', () => { if (viewer.open) viewer.close(); });
})();
