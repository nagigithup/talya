(() => {
  const site = document.querySelector('.talya-site');
  const slider = site?.querySelector('.hero-slider');
  if (!slider || slider.dataset.initialized === 'true') return;
  const profiles = JSON.parse(document.querySelector('#talya-hero-slides').textContent);
  const labels = JSON.parse(document.querySelector('#talya-translations').textContent);
  const slides = [...slider.querySelectorAll('.hero-slide')];
  const dots = [...slider.querySelectorAll('.hero-slider-dot')];
  if (!slides.length || profiles.length !== slides.length || dots.length !== slides.length) return;
  slider.dataset.initialized = 'true';
  const previous = slider.querySelector('.hero-slider-prev');
  const next = slider.querySelector('.hero-slider-next');
  const dotsGroup = slider.querySelector('.hero-slider-dots');
  const toggle = slider.querySelector('.hero-slider-toggle');
  const status = slider.querySelector('.hero-slider-status');
  const preview = site.querySelector('.hero-announcement-preview');
  const previewImage = preview?.querySelector('.hero-announcement-preview-image');
  const previewClose = preview?.querySelector('.hero-announcement-close');
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const decoded = new Set();
  const failedAnnouncements = new Set();
  const firstDoctor = profiles.findIndex(profile => !profile.expires_at);
  let language = site.lang === 'ar' ? 'ar' : 'en';
  let current = 0;
  let timer;
  let expiryTimer;
  let userPaused = reducedMotion.matches;
  let hovered = false;
  let requestVersion = 0;
  let requested = 0;
  let touchStart = null;
  let previewTrigger;

  // Decode each image before transitioning to its slide.
  const ready = slides.map((slide, index) => {
    const image = slide.querySelector('img');
    const path = new URL(profiles[index].image, document.baseURI).pathname;
    const valid = () => image.complete && image.naturalWidth > 0
      && new URL(image.currentSrc || image.src, document.baseURI).pathname === path;
    return image.decode().then(valid).catch(() => false).then(loaded => {
      if (loaded) decoded.add(index);
      else if (profiles[index].expires_at) {
        failedAnnouncements.add(index);
        refreshAnnouncements();
      }
      return loaded;
    });
  });

  function updateToggle() {
    toggle.setAttribute('aria-label', labels[language][userPaused ? 'hero_play' : 'hero_pause']);
    toggle.firstElementChild.textContent = userPaused ? '▶' : 'Ⅱ';
    slider.dataset.autoplay = userPaused || preview?.open ? 'paused' : 'playing';
  }

  function schedule() {
    window.clearTimeout(timer);
    if (!userPaused && !hovered && !document.hidden && !preview?.open) {
      timer = window.setTimeout(() => show(current + 1), 6000);
    }
  }

  function pause() {
    userPaused = true;
    updateToggle();
    schedule();
  }

  function available(index, now = Date.now()) {
    const {expires_at: expiresAt} = profiles[index];
    return !expiresAt || (expiresAt > now && !failedAnnouncements.has(index));
  }

  function findSlide(start, step = 1, loadedOnly = false) {
    const total = slides.length;
    for (let offset = 0; offset < total; offset++) {
      const index = ((start + step * offset) % total + total) % total;
      if (available(index) && (!loadedOnly || decoded.has(index))) return index;
    }
    return -1;
  }

  function render(index) {
    current = index;
    requested = index;
    // Commit the whole slide synchronously so only one identity is painted.
    slides.forEach((slide, i) => {
      slide.classList.toggle('is-active', i === current);
      slide.setAttribute('aria-hidden', String(i !== current));
      slide.inert = i !== current;
      dots[i].setAttribute('aria-current', String(i === current));
    });
    slider.dataset.activeSlide = profiles[current].id;
    if (profiles[current].expires_at) delete slider.dataset.activeDoctor;
    else slider.dataset.activeDoctor = profiles[current].id;
  }

  function refreshAnnouncements() {
    window.clearTimeout(expiryTimer);
    const now = Date.now();
    const visible = [];
    let nextExpiry = Infinity;
    profiles.forEach((profile, index) => {
      dots[index].hidden = !available(index, now);
      if (dots[index].hidden) return;
      visible.push(index);
      if (profile.expires_at) nextExpiry = Math.min(nextExpiry, profile.expires_at);
    });
    visible.forEach((index, position) => {
      slides[index].setAttribute('aria-label', `${position + 1} / ${visible.length}`);
    });
    const ui = labels[language];
    slider.setAttribute('aria-label', Number.isFinite(nextExpiry) ? ui.hero_carousel_label : ui.our_doctors);
    if (!preview?.open && !available(current, now)) {
      ++requestVersion;
      const replacement = findSlide(current + 1, 1, true);
      render(replacement >= 0 ? replacement : firstDoctor);
      status.textContent = '';
      schedule();
    }
    if (Number.isFinite(nextExpiry)) {
      expiryTimer = window.setTimeout(refreshAnnouncements, Math.min(nextExpiry - now, 2147483647));
    }
  }

  async function show(index, manual = false, step = 1) {
    if (preview?.open) return;
    if (manual) pause();
    window.clearTimeout(timer);
    const version = ++requestVersion;
    const candidate = findSlide(index, step);
    requested = candidate;
    const loaded = await ready[candidate];
    if (version !== requestVersion) return;
    if (!loaded || !available(candidate) || (!manual && (userPaused || hovered || document.hidden))) {
      requested = current;
      schedule();
      return;
    }
    render(candidate);
    if (manual) status.textContent = profiles[current][language].slice(0, 2).join(' — ');
    schedule();
  }

  function translate() {
    const ui = labels[language];
    slider.setAttribute('aria-roledescription', ui.hero_carousel);
    previous.setAttribute('aria-label', ui.hero_previous);
    next.setAttribute('aria-label', ui.hero_next);
    dotsGroup.setAttribute('aria-label', ui.hero_select);
    slides.forEach((slide, i) => {
      const [name, specialty, tagline] = profiles[i][language];
      slide.querySelector('.doctor-badge b').textContent = name;
      if (!profiles[i].expires_at) {
        slide.querySelector('img').alt = name;
        slide.querySelector('.doctor-badge small').textContent = specialty;
        slide.querySelector('.hero-note p').textContent = tagline;
      } else {
        slide.querySelector('.hero-announcement-trigger').setAttribute(
          'aria-label', ui.hero_enlarge_announcement.replace('{0}', () => name)
        );
      }
      slide.setAttribute('aria-roledescription', ui.hero_slide);
      dots[i].setAttribute('aria-label', ui.hero_show.replace('{0}', () => name));
    });
    if (preview) {
      preview.setAttribute('aria-label', ui.hero_announcement_preview);
      previewClose.textContent = ui.hero_close_preview;
      if (preview.open) previewImage.alt = profiles[current][language][0];
    }
    status.textContent = '';
    updateToggle();
    refreshAnnouncements();
  }

  if (preview) {
    slider.addEventListener('click', event => {
      const trigger = event.target.closest('.hero-announcement-trigger');
      if (!trigger || preview.open || !slides[current].contains(trigger) || !available(current)) return;
      previewTrigger = trigger;
      previewImage.src = profiles[current].image;
      previewImage.alt = profiles[current][language][0];
      trigger.focus({preventScroll: true});
      preview.showModal();
      // Cancel transitions waiting on image decoding while the preview is open.
      ++requestVersion;
      requested = current;
      updateToggle();
      schedule();
    });
    previewClose.addEventListener('click', () => preview.close());
    preview.addEventListener('click', event => { if (event.target === preview) preview.close(); });
    preview.addEventListener('close', () => {
      previewImage.removeAttribute('src');
      refreshAnnouncements();
      const focusTarget = previewTrigger && slides[current].contains(previewTrigger) ? previewTrigger : toggle;
      focusTarget.focus({preventScroll: true});
      previewTrigger = null;
      updateToggle();
      schedule();
    });
  }

  previous.addEventListener('click', () => show(requested - 1, true, -1));
  next.addEventListener('click', () => show(requested + 1, true));
  dots.forEach((dot, i) => dot.addEventListener('click', () => show(i, true)));
  toggle.addEventListener('click', () => {
    userPaused = !userPaused;
    updateToggle();
    schedule();
  });
  slider.addEventListener('focusin', event => {
    if (event.target !== toggle && !event.target.matches('.hero-announcement-trigger')) pause();
  });
  slider.addEventListener('pointerenter', event => {
    if (event.pointerType !== 'mouse') return;
    hovered = true;
    schedule();
  });
  slider.addEventListener('pointerleave', () => { hovered = false; schedule(); });
  slider.addEventListener('keydown', event => {
    let target;
    let step = 1;
    if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
      step = (event.key === 'ArrowRight') === (language === 'en') ? 1 : -1;
      target = requested + step;
    }
    if (event.key === 'Home') target = 0;
    if (event.key === 'End') target = slides.length - 1;
    if (target !== undefined) { event.preventDefault(); show(target, true, step); }
  });
  slider.addEventListener('touchstart', event => {
    if (event.touches.length !== 1) { touchStart = null; return; }
    touchStart = {x: event.touches[0].clientX, y: event.touches[0].clientY};
    if (!event.target.closest('.hero-announcement-trigger')) pause();
  }, {passive: true});
  slider.addEventListener('touchend', event => {
    if (!touchStart || !event.changedTouches.length) return;
    const dx = event.changedTouches[0].clientX - touchStart.x;
    const dy = event.changedTouches[0].clientY - touchStart.y;
    touchStart = null;
    if (Math.abs(dx) < 45 || Math.abs(dx) <= Math.abs(dy)) return;
    const step = (dx < 0) === (language === 'en') ? 1 : -1;
    show(requested + step, true, step);
  }, {passive: true});
  slider.addEventListener('touchcancel', () => { touchStart = null; }, {passive: true});
  document.addEventListener('visibilitychange', () => {
    refreshAnnouncements();
    schedule();
  });
  reducedMotion.addEventListener('change', () => { if (reducedMotion.matches) pause(); });
  site.addEventListener('talya:languagechange', event => {
    language = event.detail.language === 'ar' ? 'ar' : 'en';
    translate();
  });
  // Preserve the visible slide and pause preference across a language change.
  const languageStateKey = 'talya-hero-language-state';
  site.querySelector('.language-switch')?.addEventListener('click', () => {
    try { sessionStorage.setItem(languageStateKey, JSON.stringify({slide: profiles[current].id, paused: userPaused})); }
    catch (_) { /* Navigation still works when browser storage is disabled. */ }
  });
  render(0);
  translate();
  schedule();
  try {
    const saved = JSON.parse(sessionStorage.getItem(languageStateKey) || 'null');
    sessionStorage.removeItem(languageStateKey);
    const index = saved ? profiles.findIndex(profile => profile.id === (saved.slide ?? saved.doctor)) : -1;
    if (index >= 0 && typeof saved?.paused === 'boolean') {
      show(index, true).then(() => {
        userPaused = saved.paused;
        updateToggle();
        schedule();
      });
    }
  } catch (_) { /* A normal visit starts with the existing first slide. */ }
})();
