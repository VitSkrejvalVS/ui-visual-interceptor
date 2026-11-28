/* Visual context preview controller:
 * - Lazy layout loading via /layout?screen=<id>
 * - In-place live text patching without rebuilding the DOM
 * - Bidirectional highlighting & scrolling
 * - Design token CSS custom properties + Light/Dark appearance modes
 * - Device viewport width, custom width, and fit-to-panel zoom
 * - Screen variant switcher
 * - Advisory overflow & readability measurement
 */
(function () {
  'use strict';

  const $ = (id) => document.getElementById(id);

  const DEVICE_PRESETS = {
    '198': { width: 198, height: 242, ratio: '9:11', platform: 'watchOS' },
    '320': { width: 320, height: 568, ratio: '9:16', platform: 'iOS Compact' },
    '390': { width: 390, height: 844, ratio: '9:19.5', platform: 'iOS' },
    '430': { width: 430, height: 932, ratio: '9:19.5', platform: 'iOS Large' },
    '768': { width: 768, height: 1024, ratio: '3:4', platform: 'Tablet' },
    '1024': { width: 1024, height: 768, ratio: '4:3', platform: 'Tablet' },
    '1440': { width: 1440, height: 900, ratio: '16:10', platform: 'Desktop' },
  };

  class PreviewController {
    constructor(callbacks) {
      this.callbacks = callbacks; // { resolveText, onSelectRef, onOverflowChange }
      this.layoutCache = new Map();
      this.currentScreenId = null;
      this.currentScreen = null;
      this.currentVariantId = 'default';
      this.tokens = null;
      this.refElements = new Map(); // textRef -> [{ el, textTarget, node }]
      this.highlightedRef = null;
      this.overflowWarnings = new Map(); // textRef -> [reasons]
      this.deviceMode = 'auto';
      this.deviceWidth = 390;
      this.deviceHeight = 844;
      this.deviceRatio = '9:19.5';
      this.devicePlatform = 'iOS';
      this.zoomMode = 'fit';
      this.appearance = 'default';
      this._rafOverflow = null;
      this._rafPatch = null;
      this._pendingPatchRefs = new Set();

      this._bindControls();
      this._bindResize();
    }

    _applyScreenDefaultMetrics(screenObj) {
      if (this.deviceMode !== 'auto') return;
      const sm = screenObj && screenObj.screenMetrics;
      if (sm && sm.width && sm.height) {
        this.deviceWidth = sm.width;
        this.deviceHeight = sm.height;
        this.deviceRatio = sm.aspectRatio || `${sm.width}:${sm.height}`;
        this.devicePlatform = sm.platform || screenObj.framework || 'App';
      } else if (screenObj && (screenObj.framework === 'react' || screenObj.framework === 'html')) {
        this.deviceWidth = 1280;
        this.deviceHeight = 800;
        this.deviceRatio = '16:10';
        this.devicePlatform = 'Web';
      } else {
        this.deviceWidth = 390;
        this.deviceHeight = 844;
        this.deviceRatio = '9:19.5';
        this.devicePlatform = 'Mobile';
      }
    }

    _bindControls() {
      const variantSel = $('variant-select');
      const deviceSel = $('device-select');
      const customW = $('custom-width');
      const zoomSel = $('zoom-select');
      const appSel = $('appearance-select');
      const confBtn = $('confidence-badge');

      variantSel.addEventListener('change', () => {
        this.currentVariantId = variantSel.value;
        this.renderCurrentVariant();
      });

      deviceSel.addEventListener('change', () => {
        this.deviceMode = deviceSel.value;
        if (deviceSel.value === 'custom') {
          customW.hidden = false;
          this.deviceWidth = Math.max(240, Math.min(1920, Number(customW.value) || 390));
          this.deviceHeight = Math.round(this.deviceWidth * (this.deviceWidth >= 900 ? 0.625 : 2.16));
          this.deviceRatio = 'Custom';
          this.devicePlatform = 'Custom';
        } else if (deviceSel.value === 'auto') {
          customW.hidden = true;
          this._applyScreenDefaultMetrics(this.currentScreen);
        } else {
          customW.hidden = true;
          const preset = DEVICE_PRESETS[deviceSel.value] || DEVICE_PRESETS['390'];
          this.deviceWidth = preset.width;
          this.deviceHeight = preset.height;
          this.deviceRatio = preset.ratio;
          this.devicePlatform = preset.platform;
        }
        this.applyViewportGeometry();
        this.scheduleOverflowCheck();
      });

      customW.addEventListener('input', () => {
        const w = Number(customW.value);
        if (Number.isFinite(w) && w >= 240 && w <= 1920) {
          this.deviceWidth = w;
          this.deviceHeight = Math.round(w * (w >= 900 ? 0.625 : 2.16));
          this.applyViewportGeometry();
          this.scheduleOverflowCheck();
        }
      });

      zoomSel.addEventListener('change', () => {
        this.zoomMode = zoomSel.value;
        this.applyViewportGeometry();
      });

      appSel.addEventListener('change', () => {
        this.appearance = appSel.value;
        this.applyTokens();
        this.scheduleOverflowCheck();
      });

      confBtn.addEventListener('click', () => {
        const drawer = $('confidence-drawer');
        drawer.hidden = !drawer.hidden;
      });
    }

    _bindResize() {
      const stage = $('preview-stage');
      if (typeof ResizeObserver !== 'undefined' && stage) {
        const ro = new ResizeObserver(() => {
          this.applyViewportGeometry();
          this.scheduleOverflowCheck();
        });
        ro.observe(stage);
      }
      window.addEventListener('resize', () => this.applyViewportGeometry());
    }

    setTokens(tokens) {
      this.tokens = tokens || null;
      this.applyTokens();
    }

    applyTokens() {
      const vp = $('preview-viewport');
      if (!vp) return;
      let mode = this.appearance;
      if (mode === 'default') {
        const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
        mode = prefersDark ? 'dark' : 'light';
      }
      vp.dataset.appearance = mode;

      const palette = mode === 'dark'
        ? (this.tokens && this.tokens.darkColors) || {}
        : (this.tokens && this.tokens.colors) || {};

      const defaultsLight = {
        primary: '#243B58', secondary: '#526174', background: '#F6F7F9', surface: '#FFFFFF',
        text: '#1C2026', muted: '#667080', border: '#DCE1E8', accent: '#2563EB',
        accentForeground: '#FFFFFF', tint: 'rgba(37, 99, 235, 0.12)',
        destructive: '#DC2626', success: '#16A34A',
      };
      const defaultsDark = {
        primary: '#60A5FA', secondary: '#94A3B8', background: '#111418', surface: '#1C2128',
        text: '#F1F5F9', muted: '#94A3B8', border: '#2E3744', accent: '#60A5FA',
        accentForeground: '#111418', tint: 'rgba(96, 165, 250, 0.18)',
        destructive: '#F87171', success: '#4ADE80',
      };
      const merged = Object.assign({}, mode === 'dark' ? defaultsDark : defaultsLight, palette);
      for (const [k, v] of Object.entries(merged)) {
        if (typeof v === 'string') {
          vp.style.setProperty(`--ui-${k}`, v);
        }
      }
      const rad = (this.tokens && this.tokens.radius) || {};
      if (rad.small) vp.style.setProperty('--ui-radius-sm', `${rad.small}px`);
      if (rad.medium) vp.style.setProperty('--ui-radius-md', `${rad.medium}px`);
      if (rad.large) vp.style.setProperty('--ui-radius-lg', `${rad.large}px`);
    }

    applyViewportGeometry() {
      const vp = $('preview-viewport');
      const stage = $('preview-stage');
      if (!vp || !stage) return;
      vp.style.width = `${this.deviceWidth}px`;
      vp.style.height = `${this.deviceHeight}px`;
      vp.dataset.deviceClass = this.deviceWidth >= 1024 ? 'desktop' : (this.deviceWidth >= 700 ? 'tablet' : 'mobile');

      let scale = 1;
      if (this.zoomMode === 'fit') {
        const availW = Math.max(180, stage.clientWidth - 32);
        const availH = Math.max(260, stage.clientHeight - 32);
        scale = Math.min(1, availW / this.deviceWidth, availH / this.deviceHeight);
      } else {
        scale = Number(this.zoomMode) || 1;
      }
      vp.style.transform = scale === 1 ? '' : `scale(${scale.toFixed(3)})`;
      // Collapse unused vertical space when scaled down so scrollbars stay accurate
      const extraH = Math.round(this.deviceHeight * (1 - scale));
      vp.style.marginBottom = extraH > 0 ? `-${extraH}px` : '0px';

      const readout = $('metrics-readout');
      if (readout) {
        readout.textContent = `${this.deviceWidth}×${this.deviceHeight}px (${this.deviceRatio}) · ${this.devicePlatform} · ${Math.round(scale * 100)}% scale`;
      }
      this._updateElementMetrics();
    }

    _updateElementMetrics() {
      const out = $('element-metrics');
      if (!out) return;
      if (!this.highlightedRef || !this.refElements.has(this.highlightedRef)) {
        out.textContent = 'Focus a textbox or click a preview control to inspect relative position, size, and font size.';
        return;
      }
      const primary = this.refElements.get(this.highlightedRef)[0];
      const canvas = $('preview-canvas');
      if (!primary || !canvas) return;
      const cRect = canvas.getBoundingClientRect();
      const eRect = primary.el.getBoundingClientRect();
      const scaleX = cRect.width > 0 ? this.deviceWidth / cRect.width : 1;
      const x = Math.round((eRect.left - cRect.left) * scaleX);
      const y = Math.round((eRect.top - cRect.top) * scaleX);
      const w = Math.round(eRect.width * scaleX);
      const h = Math.round(eRect.height * scaleX);
      const xPct = Math.round((x / Math.max(1, this.deviceWidth)) * 100);
      const yPct = Math.round((y / Math.max(1, this.deviceHeight)) * 100);
      const wPct = Math.round((w / Math.max(1, this.deviceWidth)) * 100);
      const cs = getComputedStyle(primary.textTarget);
      const fSize = Math.round(parseFloat(cs.fontSize) || 14);
      const fWeight = cs.fontWeight || '400';
      out.textContent = `${primary.node.type} · pos (${x}, ${y}) [${xPct}%, ${yPct}%] · ${w}×${h}px (${wPct}% W) · font ${fSize}px/${fWeight}`;
    }

    async loadScreen(screenId) {
      if (!screenId) return;
      this.currentScreenId = screenId;
      $('preview-screen-title').textContent = 'Loading preview…';

      let screenObj = this.layoutCache.get(screenId);
      if (!screenObj) {
        try {
          const res = await fetch(`/layout?screen=${encodeURIComponent(screenId)}`);
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          const json = await res.json();
          if (!json.ok || !json.screen) {
            throw new Error(json.error || 'Preview unavailable');
          }
          screenObj = json.screen;
          this.layoutCache.set(screenId, screenObj);
        } catch (err) {
          this.renderError(screenId, err.message);
          return;
        }
      }

      if (this.currentScreenId !== screenId) return; // stale async load
      this.currentScreen = screenObj;
      this._applyScreenDefaultMetrics(screenObj);
      this._populateScreenMeta(screenObj);
      this.renderCurrentVariant();
    }

    _populateScreenMeta(screenObj) {
      $('preview-screen-title').textContent = screenObj.name || screenObj.id;

      // Confidence pill & inspector drawer
      const conf = (screenObj.confidence || 'medium').toLowerCase();
      const pill = $('confidence-badge');
      pill.textContent = `${conf.charAt(0).toUpperCase() + conf.slice(1)} · ${screenObj.framework || 'generic'}`;
      pill.className = `confidence-pill conf-${conf}`;

      const drawer = $('confidence-drawer');
      drawer.replaceChildren();
      drawer.hidden = true;
      const summary = document.createElement('div');
      summary.textContent = `Framework: ${screenObj.framework || 'generic'} · Source: ${screenObj.source || 'catalog fallback'}${screenObj.manual ? ' · Manual/Agent layout' : ''}`;
      drawer.appendChild(summary);

      const reasons = screenObj.confidenceReasons || [];
      const unsupported = screenObj.unsupported || [];
      if (reasons.length || unsupported.length) {
        const ul = document.createElement('ul');
        for (const r of reasons) {
          const li = document.createElement('li');
          li.textContent = r;
          ul.appendChild(li);
        }
        for (const u of unsupported) {
          const li = document.createElement('li');
          li.textContent = `${u.name}${u.line ? ` (line ${u.line})` : ''}: ${u.reason}`;
          ul.appendChild(li);
        }
        drawer.appendChild(ul);
      }

      // Populate variants dropdown
      const varSel = $('variant-select');
      varSel.replaceChildren();
      const variants = Array.isArray(screenObj.variants) && screenObj.variants.length
        ? screenObj.variants
        : [{ id: 'default', name: 'Default', source: 'extracted', layout: screenObj.layout }];

      const prevVar = this.currentVariantId;
      let hasPrev = false;
      for (const v of variants) {
        const opt = document.createElement('option');
        opt.value = v.id;
        const tag = v.source && v.source !== 'extracted' ? ` (${v.source})` : '';
        opt.textContent = `${v.name}${tag}`;
        varSel.appendChild(opt);
        if (v.id === prevVar) hasPrev = true;
      }
      this.currentVariantId = hasPrev ? prevVar : variants[0].id;
      varSel.value = this.currentVariantId;
    }

    renderCurrentVariant() {
      const canvas = $('preview-canvas');
      canvas.replaceChildren();
      this.refElements.clear();

      if (!this.currentScreen) {
        const msg = document.createElement('div');
        msg.className = 'preview-empty-msg';
        msg.textContent = 'Select a screen to inspect its visual context.';
        canvas.appendChild(msg);
        return;
      }

      const variants = this.currentScreen.variants || [];
      const activeVar = variants.find((v) => v.id === this.currentVariantId) || variants[0];
      const rootLayout = (activeVar && activeVar.layout) || this.currentScreen.layout;

      if (!rootLayout) {
        this.renderError(this.currentScreen.id, 'No layout definition available for this screen.');
        return;
      }

      const ctx = {
        resolveText: (ref, fallback) => this.callbacks.resolveText(ref, fallback),
        registerRefElement: (ref, el, textTarget, node) => {
          if (!this.refElements.has(ref)) this.refElements.set(ref, []);
          this.refElements.get(ref).push({ el, textTarget, node });
        },
        onSelectTextRef: (ref, nodeId) => {
          this.highlightRef(ref, { scroll: false });
          this.callbacks.onSelectRef(ref, nodeId);
        },
      };

      const dom = window.UIComponents.renderNode(rootLayout, ctx);
      if (dom) {
        canvas.appendChild(dom);
      }
      this.applyTokens();
      this.applyViewportGeometry();
      if (this.highlightedRef) {
        this.highlightRef(this.highlightedRef, { scroll: false });
      }
      this.scheduleOverflowCheck();
    }

    renderError(screenId, message) {
      const canvas = $('preview-canvas');
      canvas.replaceChildren();
      this.refElements.clear();
      $('preview-screen-title').textContent = screenId || 'Preview unavailable';
      const box = document.createElement('div');
      box.className = 'preview-empty-msg';
      box.textContent = `Visual preview unavailable (${message}). Text editing remains fully functional.`;
      canvas.appendChild(box);
    }

    hasRef(ref) {
      return Boolean(ref && this.refElements.has(ref));
    }

    _nodeContainsRef(node, ref) {
      if (!node || typeof node !== 'object') return false;
      if (node.textRef === ref || node.labelRef === ref || node.placeholderRef === ref) return true;
      if (Array.isArray(node.children)) {
        return node.children.some((c) => this._nodeContainsRef(c, ref));
      }
      return false;
    }

    ensureVariantForRef(ref) {
      if (!ref || this.hasRef(ref) || !this.currentScreen) return this.hasRef(ref);
      const variants = this.currentScreen.variants || [];
      const match = variants.find((v) => v.id !== this.currentVariantId && this._nodeContainsRef(v.layout, ref));
      if (!match) return false;
      this.currentVariantId = match.id;
      const varSel = $('variant-select');
      if (varSel) varSel.value = match.id;
      this.renderCurrentVariant();
      return this.hasRef(ref);
    }

    highlightRef(ref, opts = {}) {
      const scroll = opts.scroll !== false;
      this.highlightedRef = ref || null;

      for (const list of this.refElements.values()) {
        for (const item of list) {
          item.el.classList.remove('preview-highlight');
        }
      }
      if (!ref || !this.refElements.has(ref)) return false;

      const matches = this.refElements.get(ref);
      for (const item of matches) {
        item.el.classList.add('preview-highlight');
      }
      if (scroll && matches[0] && typeof matches[0].el.scrollIntoView === 'function') {
        matches[0].el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
      }
      this._updateElementMetrics();
      return true;
    }

    /* Fast debounced in-place DOM update when user types (never rebuilds DOM) */
    scheduleTextPatch(ref) {
      if (!ref) return;
      this._pendingPatchRefs.add(ref);
      if (this._rafPatch) return;
      this._rafPatch = requestAnimationFrame(() => {
        this._rafPatch = null;
        for (const r of this._pendingPatchRefs) {
          this.patchTextNow(r);
        }
        this._pendingPatchRefs.clear();
        this.scheduleOverflowCheck();
      });
    }

    patchTextNow(ref) {
      const list = this.refElements.get(ref);
      if (!list) return;
      for (const item of list) {
        const resolved = this.callbacks.resolveText(ref, item.node.syntheticText);
        if (item.textTarget.textContent !== resolved.value) {
          item.textTarget.textContent = resolved.value;
        }
      }
    }

    refreshAllTexts() {
      for (const ref of this.refElements.keys()) {
        this.patchTextNow(ref);
      }
      this.scheduleOverflowCheck();
    }

    scheduleOverflowCheck() {
      if (this._rafOverflow) cancelAnimationFrame(this._rafOverflow);
      this._rafOverflow = requestAnimationFrame(() => {
        this._rafOverflow = null;
        this.checkOverflows();
      });
    }

    checkOverflows() {
      this.overflowWarnings.clear();
      let warnCount = 0;

      for (const [ref, list] of this.refElements.entries()) {
        const reasons = [];
        for (const { el, textTarget, node } of list) {
          el.classList.remove('preview-overflow-warn');
          const oldDot = el.querySelector('.preview-overflow-dot');
          if (oldDot) oldDot.remove();

          const resolved = this.callbacks.resolveText(ref, node.syntheticText);
          const currentVal = resolved.value || '';
          const originalVal = resolved.original || '';

          const horizOverflow = el.scrollWidth > el.clientWidth + 2 || textTarget.scrollWidth > textTarget.clientWidth + 2;
          const vertOverflow = el.scrollHeight > el.clientHeight + 2;
          const hasKnownLineLimit = Boolean(node.properties && node.properties.lineLimit);

          if (horizOverflow) {
            reasons.push(hasKnownLineLimit ? 'Truncated / horizontal clip (known constraint)' : 'Horizontal overflow / clipping (estimated)');
          }
          if (vertOverflow && hasKnownLineLimit) {
            reasons.push(`Exceeds lineLimit(${node.properties.lineLimit}) (known constraint)`);
          }
          if (node.type === 'button' && currentVal.length > 26 && (horizOverflow || currentVal.length > originalVal.length * 1.6 + 6)) {
            reasons.push('Long button label may truncate on mobile (estimated)');
          }
          if (originalVal.length >= 6 && currentVal.length > originalVal.length * 2.2) {
            reasons.push(`Text expanded ${Math.round((currentVal.length / originalVal.length) * 100)}% vs original (estimated)`);
          }

          if (reasons.length) {
            el.classList.add('preview-overflow-warn');
            const dot = document.createElement('span');
            dot.className = 'preview-overflow-dot';
            dot.textContent = '!';
            el.appendChild(dot);
          }
        }
        if (reasons.length) {
          const unique = [...new Set(reasons)];
          this.overflowWarnings.set(ref, unique);
          warnCount += 1;
        }
      }

      const banner = $('overflow-banner');
      if (warnCount > 0) {
        banner.hidden = false;
        banner.textContent = `⚠ ${warnCount} advisory readability/overflow notice${warnCount === 1 ? '' : 's'} detected in current viewport (browser approximation; verify on target device).`;
      } else {
        banner.hidden = true;
      }
      if (this.callbacks.onOverflowChange) {
        this.callbacks.onOverflowChange(this.overflowWarnings);
      }
    }
  }

  window.PreviewController = PreviewController;
})();
