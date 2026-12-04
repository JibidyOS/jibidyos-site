(() => {
  'use strict';

  const trigger = document.getElementById('products-trigger');
  const dial = document.getElementById('jos-dial');
  const dialJ = dial?.querySelector('.dial-j-mask');
  const world = document.getElementById('products-world');
  const closeButton = document.getElementById('products-close');
  const worldContent = document.getElementById('world-content');
  const wordJ = world?.querySelector('[data-wordmark-j]');
  const wordO = world?.querySelector('[data-wordmark-o]');
  const wordS = world?.querySelector('[data-wordmark-s]');
  const letters = [...(world?.querySelectorAll('.wordmark-ibidy span') ?? [])];
  const ringStage = world?.querySelector('.flight-stage');
  const jStage = world?.querySelector('.flight-j-stage');
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

  if (!trigger || !dial || !dialJ || !world || !closeButton || !worldContent || !ringStage || !jStage) return;

  let open = false;
  let closing = false;
  let returnFocus = null;
  let previousOverflow = '';
  let activeAnimations = [];

  const wait = ms => new Promise(resolve => window.setTimeout(resolve, ms));
  const nextFrame = () => new Promise(resolve => requestAnimationFrame(resolve));
  const track = animation => {
    activeAnimations.push(animation);
    return animation;
  };
  const waitForCssAnimation = (element, animationName) => {
    const animation = element.getAnimations().find(candidate => candidate.animationName === animationName);
    if (!animation) return Promise.resolve();
    track(animation);
    return animation.finished.catch(() => {});
  };
  const cancelAnimations = () => {
    activeAnimations.forEach(animation => {
      try { animation.cancel(); } catch (_) { /* already finished */ }
    });
    activeAnimations = [];
  };
  const rotationOf = transform => {
    const match = transform.match(/^matrix\(([^)]+)\)$/);
    if (!match) return 0;
    const values = match[1].split(',').map(Number);
    return Math.atan2(values[1], values[0]) * 180 / Math.PI;
  };
  const makeLayer = (stage, className, centerX, centerY, width, height, color) => {
    const layer = document.createElement('span');
    layer.className = 'flight-layer ' + className;
    layer.style.left = (centerX - width / 2) + 'px';
    layer.style.top = (centerY - height / 2) + 'px';
    layer.style.width = width + 'px';
    layer.style.height = height + 'px';
    layer.style.backgroundColor = color;
    stage.append(layer);
    return layer;
  };
  const makeSparks = (x, y) => {
    const field = document.createElement('div');
    field.className = 'spark-field';
    field.style.left = x + 'px';
    field.style.top = y + 'px';
    const specs = [
      [-168, 30, 112, 0.00, false], [-143, 38, 146, 0.04, false], [-116, 24, 96, 0.09, true],
      [-82, 32, 132, 0.02, false], [-48, 26, 108, 0.11, false], [-18, 40, 158, 0.06, true],
      [16, 28, 116, 0.13, false], [47, 36, 144, 0.03, false], [78, 25, 98, 0.10, false],
      [112, 34, 136, 0.07, true], [145, 28, 112, 0.15, false], [176, 38, 152, 0.05, false],
      [211, 24, 92, 0.12, false], [244, 31, 128, 0.08, false]
    ];
    specs.forEach(([angle, length, distance, delay, warm]) => {
      const spark = document.createElement('span');
      spark.className = warm ? 'spark spark--warm' : 'spark';
      spark.style.setProperty('--angle', angle + 'deg');
      spark.style.setProperty('--length', length + 'px');
      spark.style.setProperty('--distance', distance + 'px');
      spark.style.setProperty('--delay', delay + 's');
      field.append(spark);
    });
    jStage.append(field);
  };
  const revealAllLetters = () => {
    world.classList.add('reveal-letters');
    [wordJ, wordO, wordS].forEach(letter => letter?.classList.add('is-visible'));
  };
  const clearStages = () => {
    ringStage.replaceChildren();
    jStage.replaceChildren();
  };
  const settleDialog = () => {
    world.dataset.state = 'open';
    worldContent.inert = false;
  };
  const mix = (start, end, progress) => start + (end - start) * progress;

  async function openProducts() {
    if (open || closing) return;
    open = true;
    returnFocus = document.activeElement;
    previousOverflow = document.body.style.overflow;
    world.hidden = false;
    world.inert = false;
    world.setAttribute('aria-hidden', 'false');
    worldContent.inert = true;
    world.dataset.state = 'preparing';
    world.classList.add('is-visible');
    document.body.classList.add('products-entering');
    document.body.style.overflow = 'hidden';
    closeButton.focus({ preventScroll: true });
    await nextFrame();

    if (reducedMotion.matches || typeof Element.prototype.animate !== 'function') {
      revealAllLetters();
      settleDialog();
      return;
    }

    const rect = dial.getBoundingClientRect();
    const centerX = rect.left + rect.width / 2;
    const centerY = rect.top + rect.height / 2;
    const sourceSize = rect.width * 0.92;
    const ringSize = sourceSize * (560 / 1254);
    const sSize = sourceSize * (460 / 1254);
    const sourceColor = getComputedStyle(dialJ).backgroundColor || '#fff';
    const startAngle = rotationOf(getComputedStyle(dialJ).transform);
    const finalRotation = Math.ceil((startAngle + 1080) / 360) * 360;
    const spinMiddle = startAngle + (finalRotation - startAngle) * 0.58;

    const j = makeLayer(jStage, 'flight-j', centerX, centerY, sourceSize, sourceSize, sourceColor);
    const o = makeLayer(ringStage, 'flight-o', centerX, centerY, ringSize, ringSize, sourceColor);
    const s = makeLayer(ringStage, 'flight-s', centerX, centerY, sSize, sSize, sourceColor);
    makeSparks(centerX, centerY);
    world.dataset.state = 'assembling';

    const spin = track(j.animate([
      { transform: 'rotate(' + startAngle + 'deg)', backgroundColor: sourceColor, offset: 0 },
      { transform: 'rotate(' + spinMiddle + 'deg)', backgroundColor: '#fff', offset: 0.58, easing: 'cubic-bezier(.48,0,.82,.28)' },
      { transform: 'rotate(' + finalRotation + 'deg)', backgroundColor: '#fff', offset: 1 }
    ], { duration: 860, fill: 'forwards', easing: 'cubic-bezier(.5,0,.8,.35)' }));

    await spin.finished.catch(() => {});
    if (closing) return;

    const jTarget = wordJ.getBoundingClientRect();
    const oTarget = wordO.getBoundingClientRect();
    const sTarget = wordS.getBoundingClientRect();
    const jStartLeft = centerX - sourceSize / 2;
    const jStartTop = centerY - sourceSize / 2;
    const oStartLeft = centerX - ringSize / 2;
    const oStartTop = centerY - ringSize / 2;
    const sStartLeft = centerX - sSize / 2;
    const sStartTop = centerY - sSize / 2;

    const jFlight = track(j.animate([
      { left: jStartLeft + 'px', top: jStartTop + 'px', width: sourceSize + 'px', height: sourceSize + 'px', transform: 'rotate(' + finalRotation + 'deg)', backgroundColor: '#fff', opacity: 1, offset: 0 },
      { left: mix(jStartLeft, jTarget.left, 0.78) + 'px', top: mix(jStartTop, jTarget.top, 0.78) + 'px', width: mix(sourceSize, jTarget.width, 0.78) + 'px', height: mix(sourceSize, jTarget.height, 0.78) + 'px', transform: 'rotate(' + finalRotation + 'deg)', backgroundColor: '#fff', opacity: 1, offset: 0.78 },
      { left: jTarget.left + 'px', top: jTarget.top + 'px', width: jTarget.width + 'px', height: jTarget.height + 'px', transform: 'rotate(' + finalRotation + 'deg)', backgroundColor: '#fff', opacity: 1, offset: 1 }
    ], { duration: 900, fill: 'forwards', easing: 'cubic-bezier(.16,.88,.2,1)' }));

    const glyphFrames = (startLeft, startTop, startSize, target) => [
      { left: startLeft + 'px', top: startTop + 'px', width: startSize + 'px', height: startSize + 'px', transform: 'scale(1)', opacity: 1, backgroundColor: sourceColor, offset: 0 },
      { left: mix(startLeft, target.left, 0.54) + 'px', top: mix(startTop, target.top, 0.54) + 'px', width: mix(startSize, target.width, 0.54) + 'px', height: mix(startSize, target.height, 0.54) + 'px', transform: 'scale(1)', opacity: 1, backgroundColor: '#fff', offset: 0.54 },
      { left: target.left + 'px', top: target.top + 'px', width: target.width + 'px', height: target.height + 'px', transform: 'scale(1)', opacity: 1, backgroundColor: '#fff', offset: 1 }
    ];
    const glyphOptions = { duration: 980, fill: 'forwards', easing: 'cubic-bezier(.2,.76,.2,1)' };
    const oAnimation = track(o.animate(glyphFrames(oStartLeft, oStartTop, ringSize, oTarget), glyphOptions));
    const sAnimation = track(s.animate(glyphFrames(sStartLeft, sStartTop, sSize, sTarget), glyphOptions));

    await jFlight.finished.catch(() => {});
    if (closing) return;

    // The travelling mask and its destination use the same vector asset and dimensions.
    wordJ.classList.add('is-visible');
    j.remove();
    world.classList.add('reveal-letters');
    await nextFrame();
    const letterAnimations = letters.map(letter => waitForCssAnimation(letter, 'letter-arrive'));

    await Promise.allSettled([
      oAnimation.finished.catch(() => {}),
      sAnimation.finished.catch(() => {}),
      ...letterAnimations
    ]);
    if (closing) return;

    wordO.classList.add('is-visible');
    wordS.classList.add('is-visible');
    o.remove();
    s.remove();
    settleDialog();
    activeAnimations = [];
  }

  async function closeProducts() {
    if (!open || closing) return;
    closing = true;
    open = false;
    cancelAnimations();
    clearStages();
    worldContent.inert = true;
    world.classList.remove('is-visible', 'reveal-letters');
    world.dataset.state = 'closing';
    await wait(reducedMotion.matches ? 0 : 690);
    world.hidden = true;
    world.inert = true;
    world.setAttribute('aria-hidden', 'true');
    world.dataset.state = 'closed';
    [wordJ, wordO, wordS].forEach(letter => letter?.classList.remove('is-visible'));
    document.body.classList.remove('products-entering');
    document.body.style.overflow = previousOverflow;
    closing = false;
    if (returnFocus && returnFocus.isConnected) returnFocus.focus({ preventScroll: true });
  }

  const focusables = () => [closeButton, ...(!worldContent.inert ? [...worldContent.querySelectorAll('a[href],button:not([disabled])')] : [])];
  world.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      event.preventDefault();
      closeProducts();
      return;
    }
    if (event.key !== 'Tab') return;
    const items = focusables();
    const first = items[0];
    const last = items[items.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  });

  trigger.addEventListener('click', openProducts);
  closeButton.addEventListener('click', closeProducts);
})();