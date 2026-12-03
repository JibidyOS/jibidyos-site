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
  const makeLayer = (stage, className, centerX, centerY, size, color) => {
    const layer = document.createElement('span');
    layer.className = `flight-layer ${className}`;
    layer.style.left = `${centerX - size / 2}px`;
    layer.style.top = `${centerY - size / 2}px`;
    layer.style.width = `${size}px`;
    layer.style.height = `${size}px`;
    layer.style.backgroundColor = color;
    stage.append(layer);
    return layer;
  };
  const makeSparks = (x, y) => {
    const field = document.createElement('div');
    field.className = 'spark-field';
    field.style.left = `${x}px`;
    field.style.top = `${y}px`;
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
      spark.style.setProperty('--angle', `${angle}deg`);
      spark.style.setProperty('--length', `${length}px`);
      spark.style.setProperty('--distance', `${distance}px`);
      spark.style.setProperty('--delay', `${delay}s`);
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

    const j = makeLayer(jStage, 'flight-j', centerX, centerY, sourceSize, sourceColor);
    const o = makeLayer(ringStage, 'flight-o', centerX, centerY, ringSize, sourceColor);
    const s = makeLayer(ringStage, 'flight-s', centerX, centerY, sSize, sourceColor);
    makeSparks(centerX, centerY);
    world.dataset.state = 'assembling';

    track(trigger.animate([
      { scale: '1' },
      { scale: '1.16', offset: 0.42 },
      { scale: '.98', offset: 0.72 },
      { scale: '1' }
    ], { duration: 470, easing: 'cubic-bezier(.18,.82,.24,1)' }));

    const spin = track(j.animate([
      { transform: `rotate(${startAngle}deg) scale(1)`, backgroundColor: sourceColor, offset: 0 },
      { transform: `rotate(${startAngle + 540}deg) scale(1.1)`, backgroundColor: '#fff', offset: .34, easing: 'cubic-bezier(.48,0,.82,.28)' },
      { transform: `rotate(${startAngle + 1440}deg) scale(1.18)`, backgroundColor: '#fff', offset: 1 }
    ], { duration: 900, fill: 'forwards', easing: 'cubic-bezier(.5,0,.8,.35)' }));

    await Promise.allSettled([spin.finished]);
    if (closing) return;

    const jTarget = wordJ.getBoundingClientRect();
    const jTargetX = jTarget.left + jTarget.width / 2;
    const jTargetY = jTarget.top + jTarget.height / 2;
    const jScale = Math.min(jTarget.width, jTarget.height) / (sourceSize * .86);
    const jStartLeft = centerX - sourceSize / 2;
    const jStartTop = centerY - sourceSize / 2;
    const jTargetLeft = jTargetX - sourceSize / 2;
    const jTargetTop = jTargetY - sourceSize / 2;

    const flight = track(j.animate([
      { left: `${jStartLeft}px`, top: `${jStartTop}px`, transform: `rotate(${startAngle + 1440}deg) scale(1.18)`, opacity: 1, offset: 0 },
      { left: `${jTargetLeft + 30}px`, top: `${jTargetTop - 22}px`, transform: `rotate(${startAngle + 1740}deg) scale(${jScale * 1.16})`, opacity: 1, offset: .76, easing: 'cubic-bezier(.12,.92,.2,1)' },
      { left: `${jTargetLeft}px`, top: `${jTargetTop}px`, transform: `rotate(${startAngle + 1800}deg) scale(${jScale})`, opacity: 0, offset: 1 }
    ], { duration: 720, fill: 'forwards', easing: 'cubic-bezier(.16,.88,.2,1)' }));

    await wait(180);
    if (closing) return;

    const oTarget = wordO.getBoundingClientRect();
    const sTarget = wordS.getBoundingClientRect();
    const oTargetX = oTarget.left + oTarget.width / 2;
    const oTargetY = oTarget.top + oTarget.height / 2;
    const sTargetX = sTarget.left + sTarget.width / 2;
    const sTargetY = sTarget.top + sTarget.height / 2;
    const oStartLeft = centerX - ringSize / 2;
    const oStartTop = centerY - ringSize / 2;
    const sStartLeft = centerX - sSize / 2;
    const sStartTop = centerY - sSize / 2;
    const oTargetLeft = oTargetX - ringSize / 2;
    const oTargetTop = oTargetY - ringSize / 2;
    const sTargetLeft = sTargetX - sSize / 2;
    const sTargetTop = sTargetY - sSize / 2;
    const oScale = oTarget.height / (ringSize * .95);
    const sScale = sTarget.height / (sSize * .95);

    const glyphFlightFrames = (startLeft, startTop, targetLeft, targetTop, targetScale) => {
      const mix = (start, target, progress) => start + (target - start) * progress;
      return [
        { left: `${startLeft}px`, top: `${startTop}px`, transform: 'scale(1)', opacity: 1, backgroundColor: sourceColor, offset: 0 },
        {
          left: `${mix(startLeft, targetLeft, .56)}px`,
          top: `${mix(startTop, targetTop, .56)}px`,
          transform: `scale(${mix(1, targetScale, .56)})`,
          opacity: 1,
          backgroundColor: '#fff',
          offset: .56
        },
        {
          left: `${mix(startLeft, targetLeft, .92)}px`,
          top: `${mix(startTop, targetTop, .92)}px`,
          transform: `scale(${targetScale * 1.035})`,
          opacity: .42,
          backgroundColor: '#fff',
          offset: .86
        },
        { left: `${targetLeft}px`, top: `${targetTop}px`, transform: `scale(${targetScale})`, opacity: 0, backgroundColor: '#fff', offset: 1 }
      ];
    };

    const flightOptions = { duration: 940, fill: 'forwards', easing: 'cubic-bezier(.2,.76,.2,1)' };
    const oAnimation = track(o.animate(
      glyphFlightFrames(oStartLeft, oStartTop, oTargetLeft, oTargetTop, oScale),
      flightOptions
    ));
    const sAnimation = track(s.animate(
      glyphFlightFrames(sStartLeft, sStartTop, sTargetLeft, sTargetTop, sScale),
      flightOptions
    ));

    await Promise.allSettled([flight.finished]);
    if (closing) return;

    j.remove();
    wordJ.classList.add('is-visible');
    wordO.classList.add('is-visible');
    wordS.classList.add('is-visible');

    await Promise.allSettled([
      waitForCssAnimation(wordJ, 'wordmark-arrive'),
      waitForCssAnimation(wordO, 'wordmark-arrive'),
      waitForCssAnimation(wordS, 'wordmark-arrive'),
      oAnimation.finished,
      sAnimation.finished
    ]);
    if (closing) return;

    o.remove();
    s.remove();
    world.classList.add('reveal-letters');

    await Promise.allSettled(letters.map(letter => waitForCssAnimation(letter, 'letter-arrive')));
    if (closing) return;

    settleDialog();
    activeAnimations = [];
  }  }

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
