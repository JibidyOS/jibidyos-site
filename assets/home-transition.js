(() => {
  'use strict';

  const trigger = document.getElementById('products-trigger');
  const dial = document.getElementById('jos-dial');
  const dialJ = dial?.querySelector('.dial-j-mask');
  const dialCore = document.getElementById('products-trigger');
  const sScale = .885; // Both S tips overlap the inner ring edge slightly.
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
  const clamp = value => Math.min(1, Math.max(0, value));
  const smooth = t => t * t * (3 - 2 * t);
  const interpolateRect = (from, to, t) => ({
    left: mix(from.left, to.left, t), top: mix(from.top, to.top, t),
    width: mix(from.width, to.width, t), height: mix(from.height, to.height, t)
  });
  const placeLayer = (layer, rect) => {
    layer.svg.style.left = `${rect.left}px`;
    layer.svg.style.top = `${rect.top}px`;
    layer.svg.style.width = `${rect.width}px`;
    layer.svg.style.height = `${rect.height}px`;
  };
  const animateMorph = (layer, glyph, from, to, progress) => {
    placeLayer(layer, interpolateRect(from, to, progress));
    const values = glyph.source.map((value, index) => mix(value, glyph.target[index], progress));
    if (progress === 1) {
      layer.path.setAttribute('d', pathFromNumbers(glyph.target, glyph.contours));
    } else {
      layer.path.setAttribute('d', pathFromNumbers(values, glyph.contours));
    }
  };
  // One cancelable animation clock, with no independent CSS waits.
  const timeline = (duration, render) => {
    let frame = 0, cancelled = false, finish;
    const promise = new Promise(resolve => { finish = resolve; });
    const started = performance.now();
    const tick = now => {
      if (cancelled) return;
      const elapsed = Math.min(duration, Math.max(0, now - started));
      render(elapsed);
      if (elapsed < duration) frame = requestAnimationFrame(tick);
      else finish();
    };
    activeMorphs.push(() => {
      cancelled = true;
      cancelAnimationFrame(frame);
      finish();
    });
    tick(started);
    return promise;
  };

  // The first phase is one continuous launch, not a spin followed by a
  // stationary pause and a separate flight. The intact central emblem
  // travels as one unit, with a smaller rebound after its first landing.
  const launchLogo = (j, o, s, origin, startAngle) => {
    const J = wordmarkData.glyphs.J;
    const jTarget = rectOf(wordJ);
    const oTarget = rectOf(wordO);
    const jFrom = centeredMaskRect(origin.jSize, origin.x, origin.y);
    const ringSize = oTarget.height / wordmarkData.glyphs.O.sourceBox.height;
    const ringX = oTarget.left + ringSize * (.5 - wordmarkData.glyphs.O.sourceBox.x);
    const ringY = oTarget.top + oTarget.height / 2;
    const jLand = 1000, launch = 380, ringLaunch = 550, contact = 1050, ringLand = 1200;
    const finalRotation = Math.ceil((startAngle + 920) / 360) * 360;
    const hopHeight = Math.min(125, Math.max(54, origin.y * .25));
    let jLanded = false;
    const ringRects = (x, y, size, squash = 0) => {
      const make = nominal => rectAt(x - nominal * (1 + squash) / 2,
        y - nominal * (1 - squash) / 2, nominal * (1 + squash), nominal * (1 - squash));
      return [make(size), make(size * sScale)];
    };
    const landed = ringRects(ringX, ringY, ringSize);
    return {
      landed,
      promise: timeline(ringLand, elapsed => {
        if (!jLanded) {
          const t = clamp((elapsed - launch) / (jLand - launch));
          // Quick release, with an upward arc and a short landing brake.
          const travel = morphProgress(t);
          const shape = morphProgress(clamp((t - .18) / .82));
          const r = interpolateRect(jFrom, jTarget, travel);
          r.top -= Math.sin(Math.PI * t) * Math.min(135, origin.y * .22);
          animateMorph(j, J, r, r, shape);
          // Accelerate in place, then carry the spin into the flight.
          // The derivative on both sides of launch is the same.
          const spinTime = launch / jLand;
          const u = clamp(elapsed / launch);
          const v = clamp((elapsed - launch) / (jLand - launch));
          const turn = elapsed < launch ? spinTime * u * u :
            spinTime + (1 - spinTime) * (2 * v - v * v);
          j.svg.style.transform = `rotate(${mix(startAngle, finalRotation, turn)}deg)`;
          if (elapsed >= jLand) {
            wordJ.classList.add('is-visible');
            j.svg.remove();
            jLanded = true;
          }
        }
        const first = clamp((elapsed - ringLaunch) / (contact - ringLaunch));
        const second = clamp((elapsed - contact) / (ringLand - contact));
        const travel = elapsed < contact ? .88 * first : .88 + .12 * smooth(second);
        const arc = elapsed < contact ? 4 * first * (1 - first) * hopHeight
          : 4 * second * (1 - second) * hopHeight * .26;
        const size = mix(origin.oSize, ringSize, smooth(travel));
        const squash = elapsed < contact ? .065 * Math.pow(first, 12)
          : .065 * (1 - second) ** 5;
        const rects = ringRects(mix(origin.x, ringX, travel),
          mix(origin.y, ringY, travel) - arc, size, squash);
        placeLayer(o, rects[0]);
        placeLayer(s, rects[1]);
        // Spin the S within the shared, squashing emblem, not the ring.
        // Return to its exact source orientation before the split.
        const spin = smooth(clamp((elapsed - ringLaunch) / (ringLand - ringLaunch)));
        if (elapsed >= ringLand) s.path.removeAttribute('transform');
        else s.path.setAttribute('transform', `rotate(${-360 * spin} .5 .5)`);

      })
    };
  };
  // As the intact emblem lands, the very first letter fade and the O/S
  // separation start on the SAME clock. Hidden font targets move with
  // the insertion advances, so the morph ends at exactly the moving
  // positions rather than jumping to static glyphs.
  const typeWordmark = (o, s, landed) => {
    const stagger = 60, fadeDuration = 300, splitDuration = 320;
    const total = (letters.length - 1) * stagger + fadeDuration;
    const motions = letters.map(letter => letter.querySelector('.wordmark-letter-motion'));
    motions.forEach(motion => { motion.style.opacity = '0'; });
    letters.forEach(letter => letter.classList.add('is-visible'));
    let splitDone = false;
    return timeline(total, elapsed => {
      let offset = offsets[0];
      for (let i = 0; i < motions.length; i += 1) {
        const age = elapsed - i * stagger;
        offset += (offsets[i + 1] - offsets[i]) * easeOut(clamp(age / stagger));
        motions[i].style.opacity = String(clamp(age / fadeDuration));
      }
      setOSOffset(offset);
      if (!splitDone) {
        const progress = morphProgress(clamp(elapsed / splitDuration));
        animateMorph(o, wordmarkData.glyphs.O, landed[0], rectOf(wordO), progress);
        animateMorph(s, wordmarkData.glyphs.S, landed[1], rectOf(wordS), progress);
        if (elapsed >= splitDuration) {
          wordO.classList.add('is-visible');
          wordS.classList.add('is-visible');
          ringStage.replaceChildren();
          splitDone = true;
        }
      }
      if (elapsed >= total) {
        setOSOffset(0);
        motions.forEach(motion => motion.style.removeProperty('opacity'));
      }
    });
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
    const sMaskSize = oMaskSize * sScale;

    const j = makeMorphLayer(jStage, 'flight-j', centeredMaskRect(jMaskSize, centerX, centerY), wordmarkData.glyphs.J);
    const o = makeMorphLayer(ringStage, 'flight-o', centeredMaskRect(oMaskSize, centerX, centerY), wordmarkData.glyphs.O);
    const s = makeMorphLayer(ringStage, 'flight-s', centeredMaskRect(sMaskSize, centerX, centerY), wordmarkData.glyphs.S);
    document.body.classList.add('products-logo-in-flight');
    world.dataset.state = 'assembling';
    runRipple(rippleEnd);

    const flight = launchLogo(j, o, s, {x: centerX, y: centerY, jSize: jMaskSize, oSize: oMaskSize}, startAngle);
    await flight.promise;
    if (!open || closing) return;
    world.dataset.state = 'typing';
    await typeWordmark(o, s, flight.landed);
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
    resetPreview();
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

  // Focused product view: animate the selected artwork itself, not a generic modal.
  const catalog = document.getElementById('product-catalog');
  const preview = document.getElementById('product-preview');
  const previewBack = document.getElementById('preview-back');
  const previewArt = document.getElementById('preview-art');
  const previewImage = document.getElementById('preview-image');
  const previewCopy = document.getElementById('preview-copy');
  const previewTitle = document.getElementById('preview-title');
  const previewSubtitle = document.getElementById('preview-subtitle');
  const previewSummary = document.getElementById('preview-summary');
  const previewLearn = document.getElementById('preview-learn');
  let selected = null, savedScroll = 0, previewEpoch = 0, ghost = null;
  let previewAnimations = [];
  const playPreview = (el, frames, options) => {
    if (reducedMotion.matches || !el.animate) return Promise.resolve();
    const anim = el.animate(frames, options);
    previewAnimations.push(anim);
    return anim.finished.catch(() => {});
  };
  const clearPreviewMotion = () => {
    previewAnimations.forEach(a => a.cancel());
    previewAnimations = [];
    ghost?.remove(); ghost = null;
    catalog.style.removeProperty('opacity');
    previewArt.style.removeProperty('visibility');
    previewCopy.style.removeProperty('opacity');
    catalog.querySelectorAll('.preview-selected').forEach(el => el.classList.remove('preview-selected'));
  };
  const resetPreview = (restore = false) => {
    const card = selected;
    ++previewEpoch;
    clearPreviewMotion();
    selected = null;
    preview.hidden = true;
    preview.inert = true;
    catalog.hidden = false;
    catalog.inert = false;
    world.classList.remove('is-product-focused');
    world.setAttribute('aria-labelledby','products-title');
    if (restore) {
      world.scrollTop = savedScroll;
      card?.focus({preventScroll:true});
    } else world.scrollTop = 0;
  };
  async function showPreview(card) {
    if (selected || world.dataset.state !== 'open') return;
    selected = card;
    const epoch = ++previewEpoch;
    savedScroll = world.scrollTop;
    const art = card.querySelector('.product-art');
    const img = art.querySelector('img');
    const start = art.getBoundingClientRect();
    previewImage.src = img.currentSrc || img.src;
    previewImage.alt = img.alt || card.querySelector('.product-name').textContent;
    previewImage.width = Number(img.getAttribute('width')) || img.naturalWidth;
    previewImage.height = Number(img.getAttribute('height')) || img.naturalHeight;
    previewTitle.textContent = card.querySelector('.product-name').textContent;
    previewSubtitle.textContent = card.querySelector('.product-type').textContent;
    previewSummary.textContent = card.dataset.summary;
    previewLearn.href = card.href;
    const subscription = document.getElementById('preview-subscribe');
    if (subscription) {
      const name = previewTitle.textContent.trim();
      const topic = name + ' release and product updates';
      const body = 'I would like to receive ' + topic + ' by email at the address I am sending from. Please confirm my subscription request. I understand I can unsubscribe at any time.';
      subscription.href = 'mailto:updates@jibidyos.com?subject=' + encodeURIComponent('JOS email updates | ' + topic) + '&body=' + encodeURIComponent(body);
      subscription.setAttribute('aria-label', 'Request email updates for ' + name);
    }
    catalog.inert = true;
    if (!reducedMotion.matches && art.animate) {
      ghost = art.cloneNode(true);
      ghost.classList.add('preview-ghost');
      ghost.setAttribute('aria-hidden','true');
      Object.assign(ghost.style,{left:start.left+'px',top:start.top+'px',width:start.width+'px',height:start.height+'px'});
      world.append(ghost);
      art.classList.add('preview-selected');
      await playPreview(catalog,[{opacity:1},{opacity:0}],{duration:170,easing:'ease-out',fill:'forwards'});
      if (epoch !== previewEpoch) return;
    }
    catalog.hidden = true;
    catalog.style.opacity = '';
    preview.hidden = false;
    preview.inert = false;
    world.classList.add('is-product-focused');
    world.setAttribute('aria-labelledby','preview-title');
    world.scrollTop = 0;
    previewTitle.focus({preventScroll:true});
    const end = previewArt.getBoundingClientRect();
    if (ghost) {
      previewArt.style.visibility = 'hidden';
      previewCopy.style.opacity = '0';
        // Animate the frame dimensions independently to retain undistorted artwork.
      await playPreview(ghost,[{left:start.left+'px',top:start.top+'px',width:start.width+'px',height:start.height+'px'},{left:end.left+'px',top:end.top+'px',width:end.width+'px',height:end.height+'px'}],{duration:420,easing:'cubic-bezier(.2,.8,.2,1)',fill:'forwards'});
      if (epoch !== previewEpoch) return;
      ghost.remove(); ghost=null;
      previewArt.style.removeProperty('visibility');
      await playPreview(previewCopy,[{opacity:0,transform:'translateY(9px)'},{opacity:1,transform:'translateY(0)'}],{duration:260,easing:'ease-out',fill:'forwards'});
      if (epoch !== previewEpoch) return;
      previewCopy.style.removeProperty('opacity');
      clearPreviewMotion();
    }
  }
  catalog.addEventListener('click',event=>{
    const card=event.target.closest('.product-tile');
    if (!card || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault(); showPreview(card);
  });
  previewBack.addEventListener('click',()=>resetPreview(true));
  const focusables = () => [closeButton, ...(!worldContent.inert ? [...(selected ? preview : catalog).querySelectorAll('a[href],button:not([disabled])')].filter(el=>!el.closest('[hidden],[inert]')) : [])];
  world.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      event.preventDefault();
      if (selected) resetPreview(true); else closeProducts();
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
