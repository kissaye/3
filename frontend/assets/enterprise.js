(() => {
  const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function injectHeroLayers() {
    document.querySelectorAll('.hero').forEach((hero) => {
      if (hero.dataset.layersInjected === '1') return;
      hero.dataset.layersInjected = '1';
      hero.insertAdjacentHTML(
        'afterbegin',
        `
        <div class="hero-layer a" data-parallax="0.08"></div>
        <div class="hero-layer b" data-parallax="0.05"></div>
        <div class="hero-layer c" data-parallax="0.11"></div>
      `
      );
    });
  }

  function initReveal() {
    const nodes = [...document.querySelectorAll('.hero, .card, .soft-block, .timeline li')];
    nodes.forEach((el, idx) => {
      el.classList.add('reveal-target');
      el.style.setProperty('--reveal-delay', `${Math.min(idx * 55, 520)}ms`);
    });

    if (prefersReduced || typeof IntersectionObserver === 'undefined') {
      nodes.forEach((el) => el.classList.add('in'));
      return;
    }

    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('in');
            io.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.12, rootMargin: '0px 0px -8% 0px' }
    );

    nodes.forEach((el) => io.observe(el));
  }

  function initParallax() {
    if (prefersReduced) return;
    const layers = [...document.querySelectorAll('.hero-layer[data-parallax]')];
    if (!layers.length) return;

    let ticking = false;
    const update = () => {
      const y = window.scrollY || 0;
      layers.forEach((layer) => {
        const depth = parseFloat(layer.dataset.parallax || '0');
        layer.style.transform = `translate3d(0, ${Math.round(y * depth)}px, 0)`;
      });
      ticking = false;
    };

    const onScroll = () => {
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(update);
    };

    window.addEventListener('scroll', onScroll, { passive: true });
    update();
  }

  function initMeters() {
    const bars = [...document.querySelectorAll('[data-meter]')];
    bars.forEach((bar) => {
      const val = Number(bar.getAttribute('data-meter') || 0);
      const safe = Number.isFinite(val) ? Math.max(0, Math.min(100, val)) : 0;
      bar.style.width = `${safe}%`;
    });
  }

  function initTilt() {
    if (prefersReduced) return;
    const cards = [...document.querySelectorAll('[data-tilt]')];
    cards.forEach((card) => {
      let frame = null;
      let targetX = 0;
      let targetY = 0;

      const tiltScaleFor = (rect) => {
        const area = rect.width * rect.height;
        if (area >= 650000) return { x: 0.55, y: 0.4 };
        if (area >= 420000) return { x: 0.75, y: 0.55 };
        if (area >= 260000) return { x: 1.05, y: 0.75 };
        if (area >= 150000) return { x: 1.35, y: 0.95 };
        return { x: 1.8, y: 1.3 };
      };

      const render = () => {
        frame = null;
        card.style.transform = `perspective(1400px) rotateX(${targetY.toFixed(2)}deg) rotateY(${targetX.toFixed(2)}deg)`;
      };

      const queue = () => {
        if (frame) return;
        frame = window.requestAnimationFrame(render);
      };

      const onMove = (ev) => {
        const rect = card.getBoundingClientRect();
        const px = (ev.clientX - rect.left) / rect.width;
        const py = (ev.clientY - rect.top) / rect.height;
        const scale = tiltScaleFor(rect);
        targetX = (px - 0.5) * scale.x;
        targetY = (0.5 - py) * scale.y;
        queue();
      };

      const onLeave = () => {
        targetX = 0;
        targetY = 0;
        queue();
      };

      card.style.transition = 'transform 0.24s cubic-bezier(0.2, 0.7, 0.1, 1)';
      card.addEventListener('mousemove', onMove);
      card.addEventListener('mouseleave', onLeave);
    });
  }

  function init() {
    injectHeroLayers();
    initReveal();
    initParallax();
    initMeters();
    initTilt();
    window.__enterpriseRefresh = initMeters;
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
