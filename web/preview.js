/* Visual context preview controller:
 * - Lazy layout loading via /layout?screen=<id>
 * - Single Interactive View (zero-JS variants, modal sheets, toggles, tabs)
 * - All Views Gallery Mode (shows alternative views & sheets side-by-side or stacked)
 * - In-place live text patching across all mounted views without rebuilding the DOM
 * - Bidirectional highlighting & scrolling
 * - Design token CSS custom properties + Light/Dark appearance modes
 * - Device viewport width, custom width, and fit-to-panel zoom
 * - Advisory overflow & readability measurement
 */
(function () {
  'use strict';

  const $ = (id) => document.getElementById(id);

  const DEVICE_PRESETS = {
    '198': { width: 198, height: 242, ratio: '9:11', platform: 'watchOS' },
    '320': { width: 320, height: 568, ratio: '9:16', platform: 'iOS Compact' },
    '390': { width: 390, height: 844, ratio: '9:19.5', platform: 'iPhone Portrait' },
    '844x390': { width: 844, height: 390, ratio: '19.5:9', platform: 'iPhone Landscape' },
    '430': { width: 430, height: 932, ratio: '9:19.5', platform: 'iPhone Large' },
    '768': { width: 768, height: 1024, ratio: '3:4', platform: 'iPad Portrait' },
    '1024': { width: 1024, height: 768, ratio: '4:3', platform: 'iPad Landscape' },
    '1440': { width: 1440, height: 900, ratio: '16:10', platform: 'Desktop' },
  };

  const REPLICA_BRIDGE_CSS = `
    * { box-sizing: border-box; }
    html, body { margin: 0; padding: 0; width: 100%; min-height: 100%; background: var(--ui-background, #f3f3f8); color: var(--ui-text, #1c2026); font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, system-ui, sans-serif; -webkit-font-smoothing: antialiased; }
    [data-text-ref] { cursor: pointer; transition: outline-color 0.12s ease, box-shadow 0.12s ease; }
    [data-text-ref]:hover { outline: 1.5px dashed rgba(37, 99, 235, 0.65); outline-offset: 2px; border-radius: 4px; }
    .preview-highlight { outline: 2.5px solid #2563eb !important; outline-offset: 2px; box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.28) !important; border-radius: 6px; }
    .preview-overflow-warn { outline: 2px dashed #ea580c !important; outline-offset: 1px; }
    [data-variant-hidden="true"] { display: none !important; }
    [data-goto-variant], [data-open-sheet], [data-close-sheet], [data-goto-screen], [data-toggle-class] { cursor: pointer; }
    [data-sheet] { display: none; position: fixed; inset: 0; z-index: 50; background: rgba(15, 23, 42, 0.42); align-items: flex-end; justify-content: center; }
    [data-sheet][data-sheet-open="true"] { display: flex; }
    [data-sheet] > .sheet-card { width: 100%; max-height: 88vh; overflow-y: auto; background: var(--ui-background, #f3f3f8); border-radius: 20px 20px 0 0; box-shadow: 0 -8px 28px rgba(0, 0, 0, 0.22); }
  `;

  class PreviewController {
    constructor(callbacks) {
      this.callbacks = callbacks; // { resolveText, onSelectRef, onOverflowChange, onNavigateScreen }
      this.layoutCache = new Map();
      this.replicaCache = new Map();
      this.currentScreenId = null;
      this.currentScreen = null;
      this.currentReplica = null;
      this.renderMode = 'replica'; // 'replica' (when available) or 'ir'
      this.viewLayout = 'all'; // 'all' (side-by-side / stacked when multi-view) or 'single'
      this.activeIframe = null;
      this.activeIframes = []; // [{ iframe, viewport, slot, variantId, sheetId }]
      this.activeViewports = []; // [{ viewport, box, slot }]
      this.currentVariantId = 'default';
      this.pendingSheetId = null;
      this.tokens = null;
      this.refElements = new Map(); // textRef -> [{ el, textTarget, node, slot, iframe }]
      this.highlightedRef = null;
      this.overflowWarnings = new Map(); // textRef -> [reasons]
      this.deviceMode = 'auto';
      this.deviceWidth = 390;
      this.deviceHeight = 844;
      this.deviceRatio = '9:19.5';
      this.devicePlatform = 'iOS';
      this.zoomMode = 'fit';
      this.appearance = 'default';
      this._renderEpoch = 0;
      this._rafOverflow = null;
      this._rafPatch = null;
      this._pendingPatchRefs = new Set();

      // Keep reference to the initial single-view device shell so DOM IDs remain intact
      this._singleViewport = $('preview-viewport');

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
      const modeBtn = $('replica-mode-btn');
      const allViewsBtn = $('all-views-btn');
      const rotateBtn = $('rotate-btn');

      if (rotateBtn) {
        rotateBtn.addEventListener('click', () => {
          const prevW = this.deviceWidth;
          this.deviceWidth = this.deviceHeight;
          this.deviceHeight = prevW;
          if (this.deviceRatio && this.deviceRatio.includes(':')) {
            const parts = this.deviceRatio.split(':');
            if (parts.length === 2) this.deviceRatio = `${parts[1]}:${parts[0]}`;
          }
          if (this.deviceWidth > this.deviceHeight) {
            this.devicePlatform = this.devicePlatform.replace(/\s*Portrait/i, '') + (/\bLandscape\b/i.test(this.devicePlatform) ? '' : ' Landscape');
          } else {
            this.devicePlatform = this.devicePlatform.replace(/\s*Landscape/i, '') + (/\bPortrait\b/i.test(this.devicePlatform) ? '' : ' Portrait');
          }
          const matchPreset = Object.entries(DEVICE_PRESETS).find(
            ([, p]) => p.width === this.deviceWidth && p.height === this.deviceHeight
          );
          if (matchPreset) {
            this.deviceMode = matchPreset[0];
            deviceSel.value = matchPreset[0];
            this.deviceRatio = matchPreset[1].ratio;
            this.devicePlatform = matchPreset[1].platform;
          } else {
            this.deviceMode = 'rotated';
          }
          this.applyViewportGeometry();
          this.scheduleOverflowCheck();
        });
      }

      if (modeBtn) {
        modeBtn.addEventListener('click', () => {
          this.renderMode = this.renderMode === 'replica' ? 'ir' : 'replica';
          this._syncModeButton();
          this._syncAllViewsButton();
          this.renderCurrentVariant();
        });
      }

      if (allViewsBtn) {
        allViewsBtn.addEventListener('click', () => {
          this.viewLayout = this.viewLayout === 'all' ? 'single' : 'all';
          this.pendingSheetId = null;
          this._syncAllViewsButton();
          this.renderCurrentVariant();
        });
      }

      variantSel.addEventListener('change', () => {
        this.currentVariantId = variantSel.value;
        this.pendingSheetId = null;
        if (this.viewLayout === 'all') {
          this.viewLayout = 'single';
          this._syncAllViewsButton();
        }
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

    _getAllViewsList() {
      if (!this.currentScreen) return [];
      const useReplica = Boolean(this.currentReplica && this.renderMode === 'replica');
      if (useReplica) {
        const variants = Array.isArray(this.currentReplica.variants) && this.currentReplica.variants.length
          ? this.currentReplica.variants
          : [{ id: 'default', name: 'Default' }];
        const sheets = Array.isArray(this.currentReplica.sheets) ? this.currentReplica.sheets : [];
        const baseVarId = variants[0].id;
        const list = variants.map((v) => ({
          kind: 'variant',
          id: v.id,
          name: v.name,
          variantId: v.id,
          sheetId: null,
        }));
        for (const sh of sheets) {
          list.push({
            kind: 'sheet',
            id: sh.id,
            name: sh.name,
            variantId: baseVarId,
            sheetId: sh.id,
          });
        }
        return list;
      }
      const variants = Array.isArray(this.currentScreen.variants) && this.currentScreen.variants.length
        ? this.currentScreen.variants
        : [{ id: 'default', name: 'Default', layout: this.currentScreen.layout }];
      return variants.map((v) => ({
        kind: 'variant',
        id: v.id,
        name: v.name,
        variantId: v.id,
        sheetId: null,
        layout: v.layout || this.currentScreen.layout,
      }));
    }

    _syncAllViewsButton() {
      const btn = $('all-views-btn');
      if (!btn) return;
      const views = this._getAllViewsList();
      if (views.length <= 1) {
        btn.hidden = true;
        return;
      }
      btn.hidden = false;
      if (this.viewLayout === 'all') {
        btn.textContent = `All Views (${views.length})`;
        btn.classList.add('is-active');
        btn.title = 'Showing all views side-by-side / stacked. Click to switch to Single View.';
      } else {
        btn.textContent = `All Views (${views.length})`;
        btn.classList.remove('is-active');
        btn.title = `Show all ${views.length} views & sheets side-by-side or stacked`;
      }
    }

    _createDeviceViewportElement() {
      const vp = document.createElement('div');
      vp.className = 'preview-viewport';
      vp.dataset.appearance = 'light';
      vp.dataset.deviceClass = 'mobile';

      const status = document.createElement('div');
      status.className = 'device-status-bar';
      status.setAttribute('aria-hidden', 'true');
      const sTime = document.createElement('span');
      sTime.textContent = '9:41';
      const sNotch = document.createElement('span');
      sNotch.className = 'device-notch';
      const sSig = document.createElement('span');
      sSig.textContent = '5G 100%';
      status.append(sTime, sNotch, sSig);

      const canvas = document.createElement('div');
      canvas.className = 'preview-canvas';

      const home = document.createElement('div');
      home.className = 'device-home-bar';
      home.setAttribute('aria-hidden', 'true');

      vp.append(status, canvas, home);
      return { vp, canvas };
    }

    setTokens(tokens) {
      this.tokens = tokens || null;
      this.applyTokens();
    }

    _computeTokenPayload() {
      let mode = this.appearance;
      if (mode === 'default') {
        const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
        mode = prefersDark ? 'dark' : 'light';
      }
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
      const named = mode === 'dark'
        ? (this.tokens && this.tokens.namedDarkColors) || {}
        : (this.tokens && this.tokens.namedColors) || {};
      const rad = (this.tokens && this.tokens.radius) || {};
      return { mode, merged, named, rad };
    }

    _applyTokensToViewport(vp, payload) {
      if (!vp) return;
      vp.dataset.appearance = payload.mode;
      for (const [k, v] of Object.entries(payload.merged)) {
        if (typeof v === 'string') vp.style.setProperty(`--ui-${k}`, v);
      }
      if (payload.rad.small) vp.style.setProperty('--ui-radius-sm', `${payload.rad.small}px`);
      if (payload.rad.medium) vp.style.setProperty('--ui-radius-md', `${payload.rad.medium}px`);
      if (payload.rad.large) vp.style.setProperty('--ui-radius-lg', `${payload.rad.large}px`);
    }

    _applyTokensToIframe(iframe, payload) {
      if (!iframe || !iframe.contentDocument || !iframe.contentDocument.documentElement) return;
      const iRoot = iframe.contentDocument.documentElement;
      iRoot.dataset.appearance = payload.mode;
      for (const [k, v] of Object.entries(payload.merged)) {
        if (typeof v === 'string') iRoot.style.setProperty(`--ui-${k}`, v);
      }
      for (const [nk, nv] of Object.entries(payload.named)) {
        if (typeof nv === 'string' && /^[a-zA-Z0-9_-]+$/.test(nk)) {
          iRoot.style.setProperty(`--color-${nk.toLowerCase()}`, nv);
        }
      }
    }

    applyTokens() {
      const payload = this._computeTokenPayload();
      if (this.activeViewports.length) {
        for (const item of this.activeViewports) {
          this._applyTokensToViewport(item.viewport, payload);
        }
      } else if (this._singleViewport) {
        this._applyTokensToViewport(this._singleViewport, payload);
      }
      for (const item of this.activeIframes) {
        this._applyTokensToIframe(item.iframe, payload);
      }
    }

    _computeDeviceMeta() {
      const minDim = Math.min(this.deviceWidth, this.deviceHeight);
      const maxDim = Math.max(this.deviceWidth, this.deviceHeight);
      const orientation = this.deviceWidth > this.deviceHeight ? 'landscape' : 'portrait';
      const deviceClass = maxDim >= 1200 && minDim >= 720
        ? 'desktop'
        : (minDim >= 700 ? 'tablet' : 'mobile');
      return { orientation, deviceClass };
    }

    _syncIframeEnvironment(iframe) {
      if (!iframe || !iframe.contentDocument || !iframe.contentDocument.documentElement) return;
      const iRoot = iframe.contentDocument.documentElement;
      const { orientation, deviceClass } = this._computeDeviceMeta();
      iRoot.dataset.orientation = orientation;
      iRoot.dataset.deviceClass = deviceClass;
    }

    applyViewportGeometry() {
      const stage = $('preview-stage');
      if (!stage) return;
      const { orientation, deviceClass } = this._computeDeviceMeta();
      const availW = Math.max(180, stage.clientWidth - 32);
      const availH = Math.max(260, stage.clientHeight - 32);

      let scale = 1;
      if (this.viewLayout === 'all' && this.activeViewports.length > 1) {
        if (this.zoomMode === 'fit') {
          if (this.deviceWidth <= 460 && availW >= 540) {
            scale = Math.min(0.76, Math.max(0.52, (availW - 24) / (2 * this.deviceWidth)));
          } else {
            scale = Math.min(0.92, availW / this.deviceWidth);
          }
        } else {
          scale = Number(this.zoomMode) || 1;
        }
        const scaledW = Math.round(this.deviceWidth * scale);
        const scaledH = Math.round(this.deviceHeight * scale);
        for (const item of this.activeViewports) {
          item.viewport.style.width = `${this.deviceWidth}px`;
          item.viewport.style.height = `${this.deviceHeight}px`;
          item.viewport.dataset.deviceClass = deviceClass;
          item.viewport.dataset.orientation = orientation;
          item.viewport.style.transform = scale === 1 ? '' : `scale(${scale.toFixed(3)})`;
          item.viewport.style.marginBottom = '0px';
          if (item.box) {
            item.box.style.width = `${scaledW}px`;
            item.box.style.height = `${scaledH}px`;
          }
        }
      } else {
        const vp = this._singleViewport;
        if (!vp) return;
        vp.style.width = `${this.deviceWidth}px`;
        vp.style.height = `${this.deviceHeight}px`;
        vp.dataset.deviceClass = deviceClass;
        vp.dataset.orientation = orientation;
        if (this.zoomMode === 'fit') {
          scale = Math.min(1, availW / this.deviceWidth, availH / this.deviceHeight);
        } else {
          scale = Number(this.zoomMode) || 1;
        }
        vp.style.transform = scale === 1 ? '' : `scale(${scale.toFixed(3)})`;
        const extraH = Math.round(this.deviceHeight * (1 - scale));
        vp.style.marginBottom = extraH > 0 ? `-${extraH}px` : '0px';
      }

      for (const item of this.activeIframes) {
        this._syncIframeEnvironment(item.iframe);
      }

      const readout = $('metrics-readout');
      if (readout) {
        const suffix = this.viewLayout === 'all' && this.activeViewports.length > 1
          ? ` · ${this.activeViewports.length} views`
          : '';
        readout.textContent = `${this.deviceWidth}×${this.deviceHeight}px (${this.deviceRatio}) · ${this.devicePlatform} · ${Math.round(scale * 100)}% scale${suffix}`;
      }
      this._updateElementMetrics();
    }

    _isElementVisibleInFrame(item) {
      if (!item || !item.el) return false;
      const hiddenVar = item.el.closest('[data-variant-hidden="true"]');
      if (hiddenVar) return false;
      const sheet = item.el.closest('[data-sheet]');
      if (sheet && sheet.dataset.sheetOpen !== 'true') return false;
      return true;
    }

    _updateElementMetrics() {
      const out = $('element-metrics');
      if (!out) return;
      if (!this.highlightedRef || !this.refElements.has(this.highlightedRef)) {
        out.textContent = 'Focus a textbox or click a preview control to inspect relative position, size, and font size.';
        return;
      }
      const list = this.refElements.get(this.highlightedRef);
      const primary = list.find((item) => this._isElementVisibleInFrame(item)) || list[0];
      if (!primary) return;
      const doc = primary.el.ownerDocument;
      const inIframe = doc !== document;
      const cRect = inIframe
        ? doc.documentElement.getBoundingClientRect()
        : (primary.el.closest('.preview-canvas') || $('preview-canvas')).getBoundingClientRect();
      const eRect = primary.el.getBoundingClientRect();
      const scaleX = inIframe ? 1 : (cRect.width > 0 ? this.deviceWidth / cRect.width : 1);
      const x = Math.round((eRect.left - cRect.left) * scaleX);
      const y = Math.round((eRect.top - cRect.top) * scaleX);
      const w = Math.round(eRect.width * scaleX);
      const h = Math.round(eRect.height * scaleX);
      const xPct = Math.round((x / Math.max(1, this.deviceWidth)) * 100);
      const yPct = Math.round((y / Math.max(1, this.deviceHeight)) * 100);
      const wPct = Math.round((w / Math.max(1, this.deviceWidth)) * 100);
      const win = primary.textTarget.ownerDocument.defaultView || window;
      const cs = win.getComputedStyle(primary.textTarget);
      const fSize = Math.round(parseFloat(cs.fontSize) || 14);
      const fWeight = cs.fontWeight || '400';
      const labelType = (primary.node && primary.node.type) || primary.el.tagName.toLowerCase();
      out.textContent = `${labelType} · pos (${x}, ${y}) [${xPct}%, ${yPct}%] · ${w}×${h}px (${wPct}% W) · font ${fSize}px/${fWeight}`;
    }

    async loadScreen(screenId) {
      if (!screenId) return;
      this.currentScreenId = screenId;
      this.pendingSheetId = null;
      $('preview-screen-title').textContent = 'Loading preview…';

      let screenObj = this.layoutCache.get(screenId);
      let replicaObj = this.replicaCache.has(screenId) ? this.replicaCache.get(screenId) : undefined;
      if (!screenObj || replicaObj === undefined) {
        try {
          const res = await fetch(`/layout?screen=${encodeURIComponent(screenId)}`);
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          const json = await res.json();
          if (!json.ok || !json.screen) {
            throw new Error(json.error || 'Preview unavailable');
          }
          screenObj = json.screen;
          replicaObj = json.replica || null;
          this.layoutCache.set(screenId, screenObj);
          this.replicaCache.set(screenId, replicaObj);
        } catch (err) {
          this.renderError(screenId, err.message);
          return;
        }
      }

      if (this.currentScreenId !== screenId) return; // stale async load
      this.currentScreen = screenObj;
      this.currentReplica = replicaObj;
      this.renderMode = replicaObj ? 'replica' : 'ir';
      this._syncModeButton();
      this._applyScreenDefaultMetrics(screenObj);
      this._populateScreenMeta(screenObj, replicaObj);
      this._syncAllViewsButton();
      this.renderCurrentVariant();
    }

    _syncModeButton() {
      const btn = $('replica-mode-btn');
      if (!btn) return;
      if (!this.currentReplica) {
        btn.hidden = true;
        return;
      }
      btn.hidden = false;
      btn.textContent = this.renderMode === 'replica' ? '1:1 HTML' : 'IR View';
    }

    _populateScreenMeta(screenObj, replicaObj) {
      $('preview-screen-title').textContent = screenObj.name || screenObj.id;

      // Confidence pill & inspector drawer
      const useReplica = Boolean(replicaObj && this.renderMode === 'replica');
      const conf = useReplica ? 'high' : (screenObj.confidence || 'medium').toLowerCase();
      const pill = $('confidence-badge');
      pill.textContent = useReplica
        ? `1:1 Replica · ${screenObj.framework || 'html'}`
        : `${conf.charAt(0).toUpperCase() + conf.slice(1)} · ${screenObj.framework || 'generic'}`;
      pill.className = `confidence-pill conf-${conf}`;

      const drawer = $('confidence-drawer');
      drawer.replaceChildren();
      drawer.hidden = true;
      const summary = document.createElement('div');
      const sheetCount = useReplica && Array.isArray(replicaObj.sheets) ? replicaObj.sheets.length : 0;
      summary.textContent = useReplica
        ? `1:1 Sandboxed HTML/CSS Replica · Bound refs: ${(replicaObj.refs || []).length}${sheetCount ? ` · Sheets: ${sheetCount}` : ''} · Source: ${screenObj.source || 'cached preview'}`
        : `Framework: ${screenObj.framework || 'generic'} · Source: ${screenObj.source || 'catalog fallback'}${screenObj.manual ? ' · Manual/Agent layout' : ''}`;
      drawer.appendChild(summary);

      const reasons = screenObj.confidenceReasons || [];
      const unsupported = screenObj.unsupported || [];
      if (!useReplica && (reasons.length || unsupported.length)) {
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

      // Populate variants dropdown (prefer replica variants when in replica mode)
      const varSel = $('variant-select');
      varSel.replaceChildren();
      const variants = (useReplica && Array.isArray(replicaObj.variants) && replicaObj.variants.length)
        ? replicaObj.variants.map((v) => ({ id: v.id, name: v.name, source: 'replica' }))
        : (Array.isArray(screenObj.variants) && screenObj.variants.length
            ? screenObj.variants
            : [{ id: 'default', name: 'Default', source: 'extracted', layout: screenObj.layout }]);

      const prevVar = this.currentVariantId;
      let hasPrev = false;
      for (const v of variants) {
        const opt = document.createElement('option');
        opt.value = v.id;
        const tag = v.source && v.source !== 'extracted' && v.source !== 'replica' ? ` (${v.source})` : '';
        opt.textContent = `${v.name}${tag}`;
        varSel.appendChild(opt);
        if (v.id === prevVar) hasPrev = true;
      }
      this.currentVariantId = hasPrev ? prevVar : variants[0].id;
      varSel.value = this.currentVariantId;
    }

    renderCurrentVariant() {
      this._renderEpoch += 1;
      const epoch = this._renderEpoch;
      const stage = $('preview-stage');
      this.refElements.clear();
      this.activeIframes = [];
      this.activeViewports = [];
      this.activeIframe = null;

      if (!this.currentScreen) {
        stage.classList.remove('gallery-mode');
        stage.replaceChildren(this._singleViewport);
        const canvas = $('preview-canvas');
        canvas.replaceChildren();
        const msg = document.createElement('div');
        msg.className = 'preview-empty-msg';
        msg.textContent = 'Select a screen to inspect its visual context.';
        canvas.appendChild(msg);
        return;
      }

      const allViews = this._getAllViewsList();
      if (this.viewLayout === 'all' && allViews.length > 1) {
        this._renderAllViewsGallery(stage, allViews, epoch);
        return;
      }

      // Single Interactive View mode
      stage.classList.remove('gallery-mode');
      if (this._singleViewport.parentNode !== stage || stage.children.length !== 1) {
        stage.replaceChildren(this._singleViewport);
      }
      const canvas = $('preview-canvas');
      canvas.replaceChildren();
      this.activeViewports = [{ viewport: this._singleViewport, box: null, slot: this._singleViewport }];

      if (this.currentReplica && this.renderMode === 'replica') {
        this._mountReplicaIframe(canvas, this.currentReplica, {
          variantId: this.currentVariantId,
          sheetId: this.pendingSheetId,
          interactive: true,
          slot: this._singleViewport,
          viewport: this._singleViewport,
          epoch,
        });
        this.applyViewportGeometry();
        return;
      }

      const variants = this.currentScreen.variants || [];
      const activeVar = variants.find((v) => v.id === this.currentVariantId) || variants[0];
      const rootLayout = (activeVar && activeVar.layout) || this.currentScreen.layout;

      if (!rootLayout) {
        this.renderError(this.currentScreen.id, 'No layout definition available for this screen.');
        return;
      }

      this._renderIRIntoCanvas(canvas, rootLayout, this._singleViewport);
      this.applyTokens();
      this.applyViewportGeometry();
      if (this.highlightedRef) {
        this.highlightRef(this.highlightedRef, { scroll: false });
      }
      this.scheduleOverflowCheck();
    }

    _renderAllViewsGallery(stage, views, epoch) {
      stage.classList.add('gallery-mode');
      stage.replaceChildren();
      const useReplica = Boolean(this.currentReplica && this.renderMode === 'replica');

      for (const view of views) {
        const slot = document.createElement('div');
        slot.className = 'preview-frame-slot';
        slot.dataset.viewKind = view.kind;
        slot.dataset.viewId = view.id;

        const labelBtn = document.createElement('button');
        labelBtn.type = 'button';
        labelBtn.className = 'preview-frame-label';
        labelBtn.title = 'Click to focus this view in Single Interactive mode';
        const tag = document.createElement('span');
        tag.className = 'frame-tag';
        tag.textContent = view.kind === 'sheet' ? 'Sheet' : 'View';
        const nameSpan = document.createElement('span');
        nameSpan.textContent = view.name;
        labelBtn.append(tag, nameSpan);
        labelBtn.addEventListener('click', () => {
          this.currentVariantId = view.variantId;
          this.pendingSheetId = view.sheetId || null;
          const varSel = $('variant-select');
          if (varSel) varSel.value = view.variantId;
          this.viewLayout = 'single';
          this._syncAllViewsButton();
          this.renderCurrentVariant();
        });

        const box = document.createElement('div');
        box.className = 'preview-frame-box';
        const { vp, canvas } = this._createDeviceViewportElement();
        box.appendChild(vp);
        slot.append(labelBtn, box);
        stage.appendChild(slot);

        this.activeViewports.push({ viewport: vp, box, slot });

        if (useReplica) {
          this._mountReplicaIframe(canvas, this.currentReplica, {
            variantId: view.variantId,
            sheetId: view.sheetId,
            interactive: false,
            slot,
            viewport: vp,
            epoch,
          });
        } else if (view.layout) {
          this._renderIRIntoCanvas(canvas, view.layout, slot);
        }
      }

      this.applyTokens();
      this.applyViewportGeometry();
      if (!useReplica && this.highlightedRef) {
        this.highlightRef(this.highlightedRef, { scroll: false });
      }
      this.scheduleOverflowCheck();
    }

    _renderIRIntoCanvas(canvas, rootLayout, slot) {
      const ctx = {
        resolveText: (ref, fallback) => this.callbacks.resolveText(ref, fallback),
        registerRefElement: (ref, el, textTarget, node) => {
          if (!this.refElements.has(ref)) this.refElements.set(ref, []);
          this.refElements.get(ref).push({ el, textTarget, node, slot, iframe: null });
        },
        onSelectTextRef: (ref, nodeId) => {
          this.highlightRef(ref, { scroll: false });
          this.callbacks.onSelectRef(ref, nodeId);
        },
      };
      const dom = window.UIComponents.renderNode(rootLayout, ctx);
      if (dom) canvas.appendChild(dom);
    }

    _mountReplicaIframe(canvas, replicaObj, opts) {
      const iframe = document.createElement('iframe');
      iframe.className = 'replica-frame';
      // Script execution is strictly disabled inside the sandboxed iframe
      iframe.setAttribute('sandbox', 'allow-same-origin');
      iframe.setAttribute('title', `1:1 visual replica of ${this.currentScreen.name || this.currentScreen.id}`);
      iframe.srcdoc = `<!doctype html><html lang="en"><head><meta charset="utf-8"><style>${REPLICA_BRIDGE_CSS}</style></head><body>${replicaObj.html}</body></html>`;

      const record = {
        iframe,
        viewport: opts.viewport,
        slot: opts.slot,
        variantId: opts.variantId,
        sheetId: opts.sheetId || null,
      };
      this.activeIframes.push(record);
      if (!this.activeIframe) this.activeIframe = iframe;

      iframe.addEventListener('load', () => {
        if (this._renderEpoch !== opts.epoch) return;
        const doc = iframe.contentDocument;
        if (!doc) return;

        // Show only the requested variant in this iframe
        const varSections = doc.querySelectorAll('[data-variant]');
        if (varSections.length) {
          for (const sec of varSections) {
            sec.dataset.variantHidden = sec.dataset.variant === opts.variantId ? 'false' : 'true';
          }
        }
        // Open requested modal sheet (if any)
        for (const sh of doc.querySelectorAll('[data-sheet]')) {
          sh.dataset.sheetOpen = opts.sheetId && sh.dataset.sheet === opts.sheetId ? 'true' : 'false';
        }

        // Bind declarative zero-JS UI simulation actions
        if (opts.interactive) {
          const switchVariant = (vid) => {
            if (!vid) return;
            this.currentVariantId = vid;
            this.pendingSheetId = null;
            const varSel = $('variant-select');
            if (varSel) varSel.value = vid;
            for (const sec of doc.querySelectorAll('[data-variant]')) {
              sec.dataset.variantHidden = sec.dataset.variant === vid ? 'false' : 'true';
            }
            for (const sh of doc.querySelectorAll('[data-sheet]')) {
              sh.dataset.sheetOpen = 'false';
            }
            this.scheduleOverflowCheck();
          };

          const openSheet = (sid) => {
            this.pendingSheetId = sid || null;
            for (const sh of doc.querySelectorAll('[data-sheet]')) {
              sh.dataset.sheetOpen = sh.dataset.sheet === sid ? 'true' : 'false';
            }
            this.scheduleOverflowCheck();
          };

          const closeSheets = () => {
            this.pendingSheetId = null;
            for (const sh of doc.querySelectorAll('[data-sheet]')) {
              sh.dataset.sheetOpen = 'false';
            }
            this.scheduleOverflowCheck();
          };

          for (const sh of doc.querySelectorAll('[data-sheet]')) {
            sh.addEventListener('click', (ev) => {
              if (ev.target === sh) closeSheets();
            });
          }

          for (const el of doc.querySelectorAll('[data-goto-variant]')) {
            if (el.hasAttribute('data-text-ref')) continue;
            el.addEventListener('click', (ev) => {
              ev.preventDefault();
              ev.stopPropagation();
              switchVariant(el.getAttribute('data-goto-variant'));
            });
          }

          for (const el of doc.querySelectorAll('[data-open-sheet]')) {
            if (el.hasAttribute('data-text-ref')) continue;
            el.addEventListener('click', (ev) => {
              ev.preventDefault();
              ev.stopPropagation();
              openSheet(el.getAttribute('data-open-sheet'));
            });
          }

          for (const el of doc.querySelectorAll('[data-close-sheet]')) {
            if (el.hasAttribute('data-text-ref')) continue;
            el.addEventListener('click', (ev) => {
              ev.preventDefault();
              ev.stopPropagation();
              closeSheets();
            });
          }

          for (const el of doc.querySelectorAll('[data-goto-screen]')) {
            if (el.hasAttribute('data-text-ref')) continue;
            el.addEventListener('click', (ev) => {
              ev.preventDefault();
              ev.stopPropagation();
              const targetScreen = el.getAttribute('data-goto-screen');
              if (targetScreen && this.callbacks.onNavigateScreen) {
                this.callbacks.onNavigateScreen(targetScreen);
              }
            });
          }
        }

        // Visual toggles (e.g. "Show limits" switch knob) work safely without navigating away
        for (const el of doc.querySelectorAll('[data-toggle-class]')) {
          if (el.hasAttribute('data-text-ref')) continue;
          el.addEventListener('click', (ev) => {
            ev.preventDefault();
            ev.stopPropagation();
            const cls = el.getAttribute('data-toggle-class');
            if (cls && /^[a-zA-Z0-9_-]+$/.test(cls)) {
              doc.body.classList.toggle(cls);
              this.scheduleOverflowCheck();
            }
          });
        }

        // Bind [data-text-ref] nodes inside the sandboxed replica
        const nodes = doc.querySelectorAll('[data-text-ref]');
        for (const el of nodes) {
          const ref = el.getAttribute('data-text-ref');
          if (!ref) continue;
          const fallbackText = el.textContent;
          const resolved = this.callbacks.resolveText(ref, fallbackText);
          if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') {
            el.setAttribute('placeholder', resolved.value);
          } else {
            el.textContent = resolved.value;
          }

          // In gallery mode, only register elements visible in THIS specific view/sheet
          if (!opts.interactive) {
            const inSheet = el.closest('[data-sheet]');
            if (opts.sheetId) {
              if (!inSheet || inSheet.dataset.sheet !== opts.sheetId) continue;
            } else {
              if (inSheet) continue;
              if (el.closest('[data-variant-hidden="true"]')) continue;
            }
          }

          el.setAttribute('tabindex', '0');
          if (!this.refElements.has(ref)) this.refElements.set(ref, []);
          this.refElements.get(ref).push({
            el,
            textTarget: el,
            slot: opts.slot,
            iframe,
            node: { id: el.id || ref, type: el.dataset.uiType || el.tagName.toLowerCase(), syntheticText: fallbackText, properties: {} },
          });

          const activate = (ev) => {
            ev.preventDefault();
            ev.stopPropagation();
            this.highlightRef(ref, { scroll: false });
            this.callbacks.onSelectRef(ref, el.id || ref);
          };
          el.addEventListener('click', activate);
          el.addEventListener('keydown', (ev) => {
            if (ev.key === 'Enter' || ev.key === ' ') activate(ev);
          });
        }

        this._applyTokensToIframe(iframe, this._computeTokenPayload());
        this._syncIframeEnvironment(iframe);
        if (this.highlightedRef) {
          if (opts.interactive) this.ensureVariantForRef(this.highlightedRef);
          this.highlightRef(this.highlightedRef, { scroll: false });
        }
        this.scheduleOverflowCheck();
      });

      canvas.appendChild(iframe);
    }

    renderError(screenId, message) {
      const stage = $('preview-stage');
      stage.classList.remove('gallery-mode');
      stage.replaceChildren(this._singleViewport);
      const canvas = $('preview-canvas');
      canvas.replaceChildren();
      this.refElements.clear();
      this.activeIframes = [];
      this.activeViewports = [{ viewport: this._singleViewport, box: null, slot: this._singleViewport }];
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
      if (!ref || !this.currentScreen) return false;
      // In All-Views gallery mode, every variant & sheet is already mounted side-by-side/stacked
      if (this.viewLayout === 'all' && this.activeViewports.length > 1) {
        return this.hasRef(ref);
      }
      // Single-view 1:1 HTML replica: reveal containing [data-variant] or [data-sheet]
      if (this.currentReplica && this.renderMode === 'replica' && this.activeIframe && this.activeIframe.contentDocument) {
        const doc = this.activeIframe.contentDocument;
        const matches = Array.from(doc.querySelectorAll(`[data-text-ref="${CSS.escape(ref)}"]`));
        if (!matches.length) return false;
        // Prefer an element already visible in the currently active variant (outside sheets)
        const visibleInCurrent = matches.find((m) => {
          const sh = m.closest('[data-sheet]');
          if (sh && sh.dataset.sheetOpen !== 'true') return false;
          const vs = m.closest('[data-variant]');
          return !vs || vs.dataset.variant === this.currentVariantId;
        });
        const target = visibleInCurrent || matches[0];
        const sheetEl = target.closest('[data-sheet]');
        if (sheetEl && sheetEl.dataset.sheet) {
          this.pendingSheetId = sheetEl.dataset.sheet;
          for (const sh of doc.querySelectorAll('[data-sheet]')) {
            sh.dataset.sheetOpen = sh === sheetEl ? 'true' : 'false';
          }
        } else {
          this.pendingSheetId = null;
          for (const sh of doc.querySelectorAll('[data-sheet]')) {
            sh.dataset.sheetOpen = 'false';
          }
        }
        const vSec = target.closest('[data-variant]');
        if (vSec && vSec.dataset.variant && vSec.dataset.variant !== this.currentVariantId) {
          this.currentVariantId = vSec.dataset.variant;
          const varSel = $('variant-select');
          if (varSel) varSel.value = this.currentVariantId;
          for (const sec of doc.querySelectorAll('[data-variant]')) {
            sec.dataset.variantHidden = sec.dataset.variant === this.currentVariantId ? 'false' : 'true';
          }
          this.scheduleOverflowCheck();
        }
        return this.hasRef(ref);
      }
      if (this.hasRef(ref)) return true;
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
      if (scroll) {
        const primary = matches.find((item) => this._isElementVisibleInFrame(item)) || matches[0];
        if (primary) {
          if (this.viewLayout === 'all' && primary.slot && typeof primary.slot.scrollIntoView === 'function') {
            primary.slot.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'nearest' });
          }
          if (typeof primary.el.scrollIntoView === 'function') {
            primary.el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
          }
        }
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
        if (item.textTarget.tagName === 'INPUT' || item.textTarget.tagName === 'TEXTAREA') {
          if (item.textTarget.getAttribute('placeholder') !== resolved.value) {
            item.textTarget.setAttribute('placeholder', resolved.value);
          }
        } else if (item.textTarget.textContent !== resolved.value) {
          item.textTarget.textContent = resolved.value;
        }
      }
      if (this.highlightedRef === ref) {
        this._updateElementMetrics();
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
        for (const item of list) {
          const { el, textTarget, node } = item;
          el.classList.remove('preview-overflow-warn');
          const oldDot = el.querySelector('.preview-overflow-dot');
          if (oldDot) oldDot.remove();

          if (!this._isElementVisibleInFrame(item)) continue;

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
