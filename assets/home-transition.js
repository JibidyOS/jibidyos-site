(() => {
  'use strict';

  const trigger = document.getElementById('products-trigger');
  const dial = document.getElementById('jos-dial');
  const dialJ = dial?.querySelector('.dial-j-mask');
  const dialCore = document.getElementById('products-trigger');
  const world = document.getElementById('products-world');
  const closeButton = document.getElementById('products-close');
  const worldContent = document.getElementById('world-content');
  const wordmark = world?.querySelector('.world-wordmark');
  const wordmarkSvg = world?.querySelector('.wordmark-svg');
  const ringStage = world?.querySelector('.flight-stage');
  const jStage = world?.querySelector('.flight-j-stage');
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const wordmarkData = window.JOS_WORDMARK_DATA;
  const SVG_NS = 'http://www.w3.org/2000/svg';

  if (!trigger || !dial || !dialJ || !dialCore || !world || !closeButton ||
      !worldContent || !wordmark || !wordmarkSvg || !ringStage || !jStage || !wordmarkData) return;

  const formatNumber = value => String(Number(value.toFixed(4)));
  const pathFromNumbers = (numbers, contourCounts) => {
    let cursor = 0;
    const parts = [];
    for (const count of contourCounts) {
      parts.push(`M${formatNumber(numbers[cursor++])} ${formatNumber(numbers[cursor++])}`);
      for (let i = 0; i < count; i += 1) {
        const values = numbers.slice(cursor, cursor + 6);
        cursor += 6;
        parts.push(`C${values.map(formatNumber).join(' ')}`);
      }
      parts.push('Z');
    }
    return parts.join(' ');
  };

  const buildWordmark = () => {
    wordmarkSvg.setAttribute('viewBox', `0 0 ${wordmarkData.wordmark.width} ${wordmarkData.wordmark.height}`);
    wordmarkSvg.setAttribute('preserveAspectRatio', 'xMinYMin meet');
    wordmarkSvg.replaceChildren();

    for (const item of wordmarkData.wordmark.glyphs) {
      const glyphData = wordmarkData.glyphs[item.key];
      const group = document.createElementNS(SVG_NS, 'g');
      group.classList.add('wordmark-glyph');
      group.setAttribute('transform',
        `matrix(${item.width} 0 0 ${item.height} ${item.x} ${item.y})`);

      if (item.role === 'j') group.dataset.wordmarkJ = '';
      else if (item.role === 'o') group.dataset.wordmarkO = '';
      else if (item.role === 's') group.dataset.wordmarkS = '';
      else {
        group.dataset.letterOrder = String(item.order);
        group.style.setProperty('--letter-order', item.order);
      }

      const path = document.createElementNS(SVG_NS, 'path');
      path.setAttribute('d', pathFromNumbers(glyphData.target, glyphData.contours));
      path.setAttribute('fill', 'currentColor');
      path.setAttribute('fill-rule', 'evenodd');
      if (item.role === 'letter') {
        const motion = document.createElementNS(SVG_NS, 'g');
        motion.classList.add('wordmark-letter-motion');
        motion.append(path);
        group.append(motion);
      } else {
        group.append(path);
      }
      wordmarkSvg.append(group);
    }
    wordmark.classList.add('has-vector-wordmark');
  };
  buildWordmark();

  const wordJ = world.querySelector('[data-wordmark-j]');
  const wordO = world.querySelector('[data-wordmark-o]');
  const wordS = world.querySelector('[data-wordmark-s]');
  const letters = [...world.querySelectorAll('[data-letter-order]')];
  const wordmarkGlyphs = [...world.querySelectorAll('.wordmark-glyph')];
  if (!wordJ || !wordO || !wordS || letters.length !== 5) return;

  // The O/S pair starts at the next font pen after J, and advances as
  // each intervening glyph is inserted. Final coordinates stay exact.
  const layout = wordmarkData.wordmark.glyphs;
  const oItem = layout.find(item => item.role === 'o');
  const sItem = layout.find(item => item.role === 's');
  const letterItems = layout.filter(item => item.role === 'letter');
  const oBearing = wordmarkData.glyphs.O.bbox.xMin;
  const offsets = [...letterItems.map(item =>
    item.x - wordmarkData.glyphs[item.key].bbox.xMin -
      item.kerningBefore + oBearing - oItem.x), 0];
  const setOSOffset = offset => {
    for (const [group, item] of [[wordO, oItem], [wordS, sItem]]) {
      group.setAttribute('transform',
        `matrix(${item.width} 0 0 ${item.height} ${item.x + offset} ${item.y})`);
    }
  };

  let open = false;
  let closing = false;
  let returnFocus = null;
  let previousOverflow = '';
  let previousPaddingRight = '';
  let activeAnimations = [];
  let activeMorphs = [];

  const wait = ms => new Promise(resolve => window.setTimeout(resolve, ms));
  const nextFrame = () => new Promise(resolve => requestAnimationFrame(resolve));
  const track = animation => {
    activeAnimations.push(animation);
    return animation;
  };
  const cancelAnimations = () => {
    activeAnimations.forEach(animation => {
      try { animation.cancel(); } catch (_) { /* already finished */ }
    });
    activeMorphs.forEach(cancel => cancel());
    activeAnimations = [];
    activeMorphs = [];
  };
  const rotationOf = transform => {
    const match = transform.match(/^matrix\(([^)]+)\)$/);
    if (!match) return 0;
    const values = match[1].split(',').map(Number);
    return Math.atan2(values[1], values[0]) * 180 / Math.PI;
  };
  const rectAt = (left, top, width, height) => ({ left, top, width, height });
  const centeredMaskRect = (size, centerX, centerY) =>
    rectAt(centerX - size / 2, centerY - size / 2, size, size);
  const rectOf = element => {
    const rect = element.querySelector('path').getBoundingClientRect();
    return rectAt(rect.left, rect.top, rect.width, rect.height);
  };
  const makeMorphLayer = (stage, className, rect, glyph) => {
    if (glyph.source.length !== glyph.target.length) {
      throw new Error(`Incompatible morph geometry for ${className}`);
    }
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.classList.add('flight-layer', className);
    svg.setAttribute('viewBox', '0 0 1 1');
    svg.setAttribute('preserveAspectRatio', 'none');
    svg.setAttribute('aria-hidden', 'true');
    svg.style.left = `${rect.left}px`;
    svg.style.top = `${rect.top}px`;
    svg.style.width = `${rect.width}px`;
    svg.style.height = `${rect.height}px`;

    const path = document.createElementNS(SVG_NS, 'path');
    path.setAttribute('d', pathFromNumbers(glyph.source, glyph.contours));
    path.setAttribute('fill', 'currentColor');
    path.setAttribute('fill-rule', 'evenodd');
    svg.append(path);
    stage.append(svg);
    return { svg, path };
  };
  const mix = (start, end, progress) => start + (end - start) * progress;
  const easeOut = progress => 1 - Math.pow(1 - progress, 3);
  // Keep motion perceptible until shortly before landing; a cubic ease-out
  // used to spend the final hundreds of milliseconds almost stationary.
  const morphProgress = t => {
    const tail = .12;
    const normalizer = 1 - tail / 2;
    const u = t < 1 - tail ? t / normalizer :
      1 - (1 - t) ** 2 / (2 * tail * normalizer);
    return u + .35 * u * (1 - u);
  };
  const animateMorph = (layer, glyph, from, to, duration) => {
    let frame = 0;
    let cancelled = false;
    let resolvePromise;
    const promise = new Promise(resolve => { resolvePromise = resolve; });
    const started = performance.now();

    const render = now => {
      if (cancelled) return;
      const linear = Math.min(1, (now - started) / duration);
      const progress = morphProgress(Math.max(0, linear));
      const current = {
        left: mix(from.left, to.left, progress),
        top: mix(from.top, to.top, progress),
        width: mix(from.width, to.width, progress),
        height: mix(from.height, to.height, progress)
      };
      layer.svg.style.left = `${current.left}px`;
      layer.svg.style.top = `${current.top}px`;
      layer.svg.style.width = `${current.width}px`;
      layer.svg.style.height = `${current.height}px`;
      const values = glyph.source.map((value, index) => mix(value, glyph.target[index], progress));
      layer.path.setAttribute('d', pathFromNumbers(values, glyph.contours));

      if (linear < 1) {
        frame = requestAnimationFrame(render);
      } else {
        layer.svg.style.left = `${to.left}px`;
        layer.svg.style.top = `${to.top}px`;
        layer.svg.style.width = `${to.width}px`;
        layer.svg.style.height = `${to.height}px`;
        layer.path.setAttribute('d', pathFromNumbers(glyph.target, glyph.contours));
        resolvePromise();
      }
    };

    frame = requestAnimationFrame(render);
    return {
      promise,
      cancel: () => {
        if (cancelled) return;
        cancelled = true;
        cancelAnimationFrame(frame);
        resolvePromise();
      }
    };
  };
  // A single clock drives overlapping fades and the independent insertion
  // advances. No dwell between the completed morph and the first fade.
  const typeWordmark = () => {
    const stagger = 60;
    const fadeDuration = 300;
    const total = (letters.length - 1) * stagger + fadeDuration;
    const motions = letters.map(letter => letter.querySelector('.wordmark-letter-motion'));
    motions.forEach(motion => { motion.style.opacity = '0'; });
    letters.forEach(letter => letter.classList.add('is-visible'));
    let frame;
    let finish;
    const promise = new Promise(resolve => { finish = resolve; });
    const started = performance.now();
    const clamp = value => Math.min(1, Math.max(0, value));
    const render = now => {
      const elapsed = Math.max(0, now - started);
      let offset = offsets[0];
      for (let i = 0; i < motions.length; i += 1) {
        const age = elapsed - i * stagger;
        // Make room for each glyph as its fade begins, well before it
        // becomes opaque. All five opacity ramps can run simultaneously.
        const advance = easeOut(clamp(age / stagger));
        offset += (offsets[i + 1] - offsets[i]) * advance;
        const fade = clamp(age / fadeDuration);
        motions[i].style.opacity = String(fade);
      }
      setOSOffset(offset);
      if (elapsed < total) frame = requestAnimationFrame(render);
      else {
        setOSOffset(0);
        motions.forEach(motion => motion.style.removeProperty('opacity'));
        finish();
      }
    };
    render(started);
    activeMorphs.push(() => { cancelAnimationFrame(frame); finish(); });
    return promise;
  };
  const revealAllLetters = () => {
    setOSOffset(0);
    wordmarkGlyphs.forEach(glyph => glyph.classList.add('is-visible'));
  };
  const clearStages = () => {
    ringStage.replaceChildren();
    jStage.replaceChildren();
  };
  const settleDialog = () => {
    world.dataset.state = 'open';
    worldContent.inert = false;
  };

  const clearRipple = () => {
    world.classList.remove('is-rippling');
    for (const name of ['x', 'y', 'radius', 'feather']) {
      world.style.removeProperty(`--ripple-${name}`);
    }
  };
  const prepareRipple = (x, y) => {
    const width = document.documentElement.clientWidth;
    const height = window.innerHeight;
    const farthest = Math.hypot(Math.max(Math.abs(x), Math.abs(width - x)),
      Math.max(Math.abs(y), Math.abs(height - y)));
    const feather = Math.max(48, Math.min(120, farthest * .09));
    world.style.setProperty('--ripple-x', `${x}px`);
    world.style.setProperty('--ripple-y', `${y}px`);
    world.style.setProperty('--ripple-radius', '0px');
    world.style.setProperty('--ripple-feather', `${feather}px`);
    world.classList.add('is-rippling');
    return farthest + feather + 2;
  };
  const runRipple = endRadius => {
    const duration = 720;
    const start = performance.now();
    let frame = 0;
    let cancelled = false;
    const render = now => {
      if (cancelled) return;
      const t = Math.min(1, Math.max(0, (now - start) / duration));
      // Fast initial impulse with a gentle deceleration, without a hard edge.
      const progress = 1 - (1 - t) ** 1.45;
      world.style.setProperty('--ripple-radius', `${endRadius * progress}px`);
      if (t < 1) frame = requestAnimationFrame(render);
      else clearRipple();
    };
    render(start);
    activeMorphs.push(() => {
      cancelled = true;
      cancelAnimationFrame(frame);
    });
  };

  async function openProducts() {
    if (open || closing) return;
    open = true;
    returnFocus = document.activeElement;
    previousOverflow = document.body.style.overflow;
    previousPaddingRight = document.body.style.paddingRight;
    const scrollbarCompensation = window.innerWidth - document.documentElement.clientWidth;
    const existingBodyPadding = parseFloat(getComputedStyle(document.body).paddingRight) || 0;
    const animate = !reducedMotion.matches && typeof Element.prototype.animate === 'function';
    const rippleOrigin = dialCore.getBoundingClientRect();
    const rippleEnd = animate ? prepareRipple(rippleOrigin.left + rippleOrigin.width / 2,
      rippleOrigin.top + rippleOrigin.height / 2) : 0;
    world.hidden = false;
    world.inert = false;
    world.setAttribute('aria-hidden', 'false');
    worldContent.inert = true;
    world.dataset.state = 'preparing';
    setOSOffset(offsets[0]);
    world.classList.add('is-visible');
    document.body.classList.add('products-entering');
    document.body.style.overflow = 'hidden';
    if (scrollbarCompensation > 0) {
      document.body.style.paddingRight = `${existingBodyPadding + scrollbarCompensation}px`;
    }
    const startAngle = rotationOf(getComputedStyle(dialJ).transform);
    dial.classList.remove('is-pointer-hovered');
    closeButton.focus({ preventScroll: true });
    await nextFrame();

    if (!open || closing) return;
    if (!animate) {
      revealAllLetters();
      settleDialog();
      return;
    }

    const rect = dial.getBoundingClientRect();
    const centerX = rect.left + rect.width / 2;
    const centerY = rect.top + rect.height / 2;
    const jMaskSize = rect.width * 0.92;
    const oMaskSize = dialCore.offsetWidth;
    const sMaskSize = oMaskSize * 0.8215;
    const finalRotation = Math.ceil((startAngle + 1080) / 360) * 360;
    const spinMiddle = startAngle + (finalRotation - startAngle) * 0.58;

    const j = makeMorphLayer(jStage, 'flight-j', centeredMaskRect(jMaskSize, centerX, centerY), wordmarkData.glyphs.J);
    const o = makeMorphLayer(ringStage, 'flight-o', centeredMaskRect(oMaskSize, centerX, centerY), wordmarkData.glyphs.O);
    const s = makeMorphLayer(ringStage, 'flight-s', centeredMaskRect(sMaskSize, centerX, centerY), wordmarkData.glyphs.S);
    document.body.classList.add('products-logo-in-flight');
    world.dataset.state = 'assembling';
    runRipple(rippleEnd);

    const spin = track(j.svg.animate([
      { transform: `rotate(${startAngle}deg)`, offset: 0 },
      { transform: `rotate(${spinMiddle}deg)`, offset: 0.58, easing: 'cubic-bezier(.48,0,.82,.28)' },
      { transform: `rotate(${finalRotation}deg)`, offset: 1 }
    ], { duration: 860, fill: 'forwards', easing: 'cubic-bezier(.5,0,.8,.35)' }));
    await spin.finished.catch(() => {});
    if (!open || closing) return;
    spin.cancel();
    j.svg.style.transform = 'none';

    const jTarget = rectOf(wordJ);
    const oTarget = rectOf(wordO);
    const sTarget = rectOf(wordS);
    const jFlight = animateMorph(j, wordmarkData.glyphs.J, centeredMaskRect(jMaskSize, centerX, centerY), jTarget, 900);
    const oFlight = animateMorph(o, wordmarkData.glyphs.O, centeredMaskRect(oMaskSize, centerX, centerY), oTarget, 900);
    const sFlight = animateMorph(s, wordmarkData.glyphs.S, centeredMaskRect(sMaskSize, centerX, centerY), sTarget, 900);
    activeMorphs.push(jFlight.cancel, oFlight.cancel, sFlight.cancel);
    await Promise.all([jFlight.promise, oFlight.promise, sFlight.promise]);
    if (!open || closing) return;

    // All three morphs land before typing begins. Keep J fixed and
    // translate O and S by the same amount, preserving their spacing.
    wordJ.classList.add('is-visible');
    wordO.classList.add('is-visible');
    wordS.classList.add('is-visible');
    clearStages();
    world.dataset.state = 'typing';
    await typeWordmark();
    if (!open || closing) return;
    settleDialog();
    activeAnimations = [];
    activeMorphs = [];
  }

  async function closeProducts() {
    if (!open || closing) return;
    closing = true;
    open = false;
    cancelAnimations();
    clearStages();
    // Retain a partial mask during the closing fade if Escape interrupted
    // the wave; removing it immediately would flash the entire backdrop.
    document.body.classList.remove('products-logo-in-flight');
    worldContent.inert = true;
    world.classList.remove('is-visible');
    world.dataset.state = 'closing';
    await wait(reducedMotion.matches ? 0 : 690);
    world.hidden = true;
    clearRipple();
    world.inert = true;
    world.setAttribute('aria-hidden', 'true');
    world.dataset.state = 'closed';
    wordmarkGlyphs.forEach(glyph => glyph.classList.remove('is-visible'));
    letters.forEach(letter => letter.querySelector('.wordmark-letter-motion').style.removeProperty('opacity'));
    setOSOffset(0);
    document.body.classList.remove('products-entering');
    document.body.style.overflow = previousOverflow;
    document.body.style.paddingRight = previousPaddingRight;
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

  dial.addEventListener('pointerenter', event => {
    if (event.pointerType === 'mouse' || event.pointerType === 'pen') {
      dial.classList.add('is-pointer-hovered');
    }
  });
  const clearDialHover = () => dial.classList.remove('is-pointer-hovered');
  dial.addEventListener('pointerleave', clearDialHover);
  dial.addEventListener('pointercancel', clearDialHover);
  window.addEventListener('blur', clearDialHover);
  trigger.addEventListener('click', openProducts);
  closeButton.addEventListener('click', closeProducts);
})();
