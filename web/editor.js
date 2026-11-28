/* UI Interceptor v3.2 — Three-panel editor controller.
 * Manages catalog state, drafts (separate from original & submitted), screen tree,
 * bidirectional sync with PreviewController, individual/bulk submission, and undo.
 */
(function () {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  const tokenMeta = document.querySelector('meta[name="review-token"]');
  const TOKEN = tokenMeta ? tokenMeta.getAttribute('content') : '';

  const state = {
    catalog: [],
    screenTree: [],
    approved: {},        // queued manual changes by entry id
    originals: {},       // initial original text at session load by entry id
    drafts: {},          // unsubmitted user edits by entry id
    undoable: new Set(),
    tokens: null,
    previewReport: {},
    selectedScreenId: null,
    activeEntryId: null,
    collapsedGroups: new Set(),
    overflowWarnings: new Map(), // ref -> [reasons]
    busy: false,
    previewCollapsed: false,
  };

  function el(tag, text, cls) {
    const n = document.createElement(tag);
    if (text !== undefined && text !== null) n.textContent = String(text);
    if (cls) n.className = cls;
    return n;
  }

  function submittedValue(x) {
    return own(state.approved, x.id) ? state.approved[x.id].text : x.text;
  }

  function currentValue(x) {
    return own(state.drafts, x.id) ? state.drafts[x.id] : submittedValue(x);
  }

  function isDirty(x) {
    return currentValue(x) !== submittedValue(x);
  }

  function refForEntry(x) {
    return x.key || x.id;
  }

  function findEntryForRef(ref) {
    const activeLocale = $('locale').value;
    // Prefer matching entry in currently selected screen + locale
    const candidates = state.catalog.filter((x) => x.id === ref || x.key === ref);
    if (!candidates.length) return null;

    if (activeLocale) {
      const locMatch = candidates.find((x) => x.locale === activeLocale && x.screenId === state.selectedScreenId)
        || candidates.find((x) => x.locale === activeLocale);
      if (locMatch) return locMatch;
    }
    return candidates.find((x) => x.screenId === state.selectedScreenId) || candidates[0];
  }

  const preview = new window.PreviewController({
    resolveText(ref, fallback) {
      const entry = findEntryForRef(ref);
      if (entry) {
        return {
          value: currentValue(entry),
          original: state.originals[entry.id] !== undefined ? state.originals[entry.id] : entry.text,
          entry,
        };
      }
      return { value: fallback || ref, original: fallback || ref, entry: null };
    },
    onSelectRef(ref) {
      const entry = findEntryForRef(ref);
      if (!entry) return;
      // Do not unexpectedly switch screens if the current screen already shows this entry
      const existingCard = document.querySelector(`.entry[data-entry-id="${CSS.escape(entry.id)}"]`);
      if (!existingCard && entry.screenId && entry.screenId !== state.selectedScreenId) {
        selectScreen(entry.screenId, { focusEntryId: entry.id });
        return;
      }
      focusEntryCard(entry.id, { fromPreview: true });
    },
    onOverflowChange(warningsMap) {
      state.overflowWarnings = warningsMap;
      updateOverflowBadges();
    },
    onNavigateScreen(screenId) {
      if (screenId && screenId !== state.selectedScreenId) {
        selectScreen(screenId);
      }
    },
  });

  function updateOverflowBadges() {
    for (const card of document.querySelectorAll('.entry[data-text-ref]')) {
      const ref = card.dataset.textRef;
      const badge = card.querySelector('.badge-overflow');
      if (!badge) continue;
      const reasons = state.overflowWarnings.get(ref);
      if (reasons && reasons.length) {
        badge.hidden = false;
        badge.textContent = '⚠ Overflow';
        badge.title = `${reasons.join('; ')} (Advisory browser estimate)`;
      } else {
        badge.hidden = true;
      }
    }
  }

  function focusEntryCard(entryId, opts = {}) {
    state.activeEntryId = entryId;
    for (const c of document.querySelectorAll('.entry.active-entry')) {
      c.classList.remove('active-entry');
    }
    const card = document.querySelector(`.entry[data-entry-id="${CSS.escape(entryId)}"]`);
    if (!card) return;
    card.classList.add('active-entry');
    card.scrollIntoView({ behavior: 'smooth', block: 'center' });
    const ta = card.querySelector('textarea');
    if (ta) {
      if (opts.fromPreview) state._fromPreviewClick = true;
      ta.focus({ preventScroll: true });
      state._fromPreviewClick = false;
    }
    // On mobile narrow view, switch back to editor tab so user sees focused input
    const ws = $('workspace');
    if (window.innerWidth <= 960 && ws.dataset.mobileTab === 'preview') {
      setMobileTab('editor');
    }
  }

  function filteredCatalog() {
    const q = $('search').value.trim().toLowerCase();
    const loc = $('locale').value;
    const f = $('filter').value;
    return state.catalog.filter((x) => {
      if (loc && x.locale !== loc) return false;
      if (q) {
        const hay = [x.text, currentValue(x), x.screen, x.screenGroup || '', x.key || '', x.file, x.locale, x.kind].join(' ').toLowerCase();
        if (!hay.includes(q)) return false;
      }
      if (f === 'dirty' && !isDirty(x)) return false;
      if (f === 'approved' && !own(state.approved, x.id)) return false;
      if (f === 'overflow' && !state.overflowWarnings.has(refForEntry(x))) return false;
      if (f === 'shared' && !(Array.isArray(x.sharedScreens) && x.sharedScreens.length > 1)) return false;
      return true;
    });
  }

  function updateStats() {
    const dirtyCount = state.catalog.filter(isDirty).length;
    const approvedCount = Object.keys(state.approved).length;
    $('status').textContent = `${state.catalog.length} strings · ${dirtyCount} unsubmitted · ${approvedCount} queued`;
    $('bulk-submit').disabled = state.busy || dirtyCount === 0;
  }

  function renderNavigator(visibleEntries) {
    const nav = $('screen-list');
    nav.replaceChildren();

    const countByScreen = new Map();
    const dirtyByScreen = new Set();
    for (const x of visibleEntries) {
      const sid = x.screenId || 'unassigned';
      countByScreen.set(sid, (countByScreen.get(sid) || 0) + 1);
      if (isDirty(x)) dirtyByScreen.add(sid);
    }

    let totalVisibleScreens = 0;

    function buildScreenAnchor(sc) {
      const count = countByScreen.get(sc.id) || 0;
      const hasFilters = Boolean($('search').value.trim() || $('locale').value || $('filter').value !== 'all');
      if (hasFilters && count === 0) return null;

      totalVisibleScreens += 1;
      const a = document.createElement('a');
      a.className = 'nav-item';
      a.href = `#screen-${encodeURIComponent(sc.id)}`;
      a.dataset.screenId = sc.id;
      if (sc.id === state.selectedScreenId) {
        a.setAttribute('aria-current', 'true');
      }

      const left = el('span', undefined, 'nav-label');
      if (dirtyByScreen.has(sc.id)) {
        left.appendChild(el('span', undefined, 'nav-dirty-dot'));
      }
      left.appendChild(el('span', sc.name));

      const right = el('span', String(count), 'nav-meta');
      a.append(left, right);
      a.addEventListener('click', (ev) => {
        ev.preventDefault();
        selectScreen(sc.id);
        history.replaceState(null, '', a.href);
      });
      return a;
    }

    for (const node of state.screenTree) {
      if (node.isGroup) {
        const childLinks = (node.children || []).map(buildScreenAnchor).filter(Boolean);
        if (!childLinks.length) continue;
        const grp = el('div', undefined, 'nav-group');
        if (state.collapsedGroups.has(node.id)) grp.classList.add('collapsed');
        const btn = el('button', undefined, 'nav-group-header');
        btn.type = 'button';
        const chev = el('span', '▾', 'nav-chevron');
        const gName = el('span', node.name);
        const gCount = el('span', String(childLinks.reduce((acc, a) => acc + (countByScreen.get(a.dataset.screenId) || 0), 0)), 'nav-meta');
        gCount.style.marginLeft = 'auto';
        btn.append(chev, gName, gCount);
        btn.addEventListener('click', () => {
          if (state.collapsedGroups.has(node.id)) state.collapsedGroups.delete(node.id);
          else state.collapsedGroups.add(node.id);
          grp.classList.toggle('collapsed');
        });
        const childrenBox = el('div', undefined, 'nav-children');
        childLinks.forEach((l) => childrenBox.appendChild(l));
        grp.append(btn, childrenBox);
        nav.appendChild(grp);
      } else {
        const link = buildScreenAnchor(node);
        if (link) nav.appendChild(link);
      }
    }

    $('screen-count').textContent = String(totalVisibleScreens);
    if (!totalVisibleScreens) {
      nav.appendChild(el('div', 'No matching screens', 'status-text'));
    }
  }

  function renderEntries(visibleEntries) {
    const root = $('entries');
    const prevScroll = root.scrollTop;
    root.replaceChildren();

    const scope = $('scope-mode').value;
    const scopedEntries = scope === 'selected' && state.selectedScreenId
      ? visibleEntries.filter((x) => x.screenId === state.selectedScreenId)
      : visibleEntries;

    if (!scopedEntries.length) {
      const empty = el('div', 'No text entries match the current selection or filter.', 'preview-empty-msg');
      root.appendChild(empty);
      return;
    }

    const groups = new Map();
    const sorted = [...scopedEntries].sort((a, b) =>
      (a.screenId === 'unassigned') - (b.screenId === 'unassigned')
      || (a.screenGroup || '').localeCompare(b.screenGroup || '')
      || a.screen.localeCompare(b.screen)
    );

    for (const x of sorted) {
      const sid = x.screenId || 'unassigned';
      if (!groups.has(sid)) {
        const sec = el('section', undefined, 'chapter');
        sec.id = `screen-${encodeURIComponent(sid)}`;
        const hdr = el('div', undefined, 'chapter-header');
        hdr.appendChild(el('h2', x.screen || 'Unassigned'));
        if (x.screenGroup) {
          hdr.appendChild(el('span', x.screenGroup, 'chapter-group-tag'));
        }
        sec.appendChild(hdr);
        groups.set(sid, sec);
        root.appendChild(sec);
      }

      const ref = refForEntry(x);
      const card = el('article', undefined, 'entry');
      card.dataset.entryId = x.id;
      card.dataset.textRef = ref;
      if (x.id === state.activeEntryId) card.classList.add('active-entry');

      const head = el('div', undefined, 'entry-head');
      const title = el('div', x.screen || 'General', 'entry-title');
      const badges = el('div', undefined, 'entry-badges');
      badges.appendChild(el('span', x.kind || 'Text', 'badge badge-kind'));
      if (x.key) badges.appendChild(el('span', x.key, 'badge badge-key'));
      if (Array.isArray(x.sharedScreens) && x.sharedScreens.length > 1) {
        const sb = el('span', `Shared (${x.sharedScreens.length} screens)`, 'badge badge-shared');
        sb.title = `Editing this key affects screens: ${x.sharedScreens.join(', ')}`;
        badges.appendChild(sb);
      }
      const ovBadge = el('span', '⚠ Overflow', 'badge badge-overflow');
      ovBadge.hidden = !state.overflowWarnings.has(ref);
      badges.appendChild(ovBadge);
      head.append(title, badges);
      card.appendChild(head);

      const origVal = state.originals[x.id] !== undefined ? state.originals[x.id] : x.text;
      card.appendChild(el('div', `Original: ${origVal}`, 'original-line'));

      const editRow = el('div', undefined, 'edit-row');
      const ta = document.createElement('textarea');
      ta.value = currentValue(x);
      ta.setAttribute('aria-label', `${x.screen} ${x.key || x.kind}`);

      const actions = el('div', undefined, 'entry-actions');
      const saveBtn = el('button', 'Submit', 'primary-btn');
      saveBtn.type = 'button';
      const resetBtn = el('button', 'Reset', 'secondary-btn');
      resetBtn.type = 'button';
      actions.append(saveBtn, resetBtn);
      editRow.append(ta, actions);
      card.appendChild(editRow);

      const footer = el('div', undefined, 'entry-footer');
      const statusSpan = el('span', undefined, 'entry-status');
      footer.appendChild(statusSpan);

      if (state.undoable.has(x.id)) {
        const undoBtn = el('button', 'Undo last edit', 'secondary-btn');
        undoBtn.type = 'button';
        undoBtn.addEventListener('click', () => performUndo(x));
        footer.appendChild(undoBtn);
      }
      card.appendChild(footer);

      // Collapsible metadata
      const details = document.createElement('details');
      details.className = 'entry-meta-details';
      details.appendChild(el('summary', 'Details'));
      const metaBody = el('div', `${x.locale || 'source'} · ${x.file || ''} · ${x.locator || ''}${x.context ? ' · ' + x.context : ''}`, 'entry-meta-body');
      details.appendChild(metaBody);
      card.appendChild(details);

      function syncCard() {
        const dirty = isDirty(x);
        saveBtn.hidden = !dirty;
        resetBtn.hidden = !dirty;
        saveBtn.disabled = state.busy;
        ta.disabled = state.busy;
        card.classList.toggle('dirty', dirty);
        statusSpan.textContent = own(state.approved, x.id)
          ? 'Queued for agent review'
          : x.mode === 'manual'
            ? 'Requires agent review'
            : `Direct localization edit (${x.mode})`;
        updateStats();
      }

      ta.addEventListener('focus', () => {
        state.activeEntryId = x.id;
        for (const c of document.querySelectorAll('.entry.active-entry')) {
          c.classList.remove('active-entry');
        }
        card.classList.add('active-entry');
        const fromPreview = Boolean(state._fromPreviewClick);
        // Keep keyboard focus in textarea while revealing variant/sheet, highlighting & scrolling preview
        if (!fromPreview) {
          preview.ensureVariantForRef(ref);
        }
        if (preview.hasRef(ref)) {
          preview.highlightRef(ref, { scroll: !fromPreview });
        } else if (x.screenId && x.screenId !== state.selectedScreenId) {
          state.selectedScreenId = x.screenId;
          preview.loadScreen(x.screenId).then(() => {
            preview.ensureVariantForRef(ref);
            preview.highlightRef(ref, { scroll: true });
          });
          renderNavigator(filteredCatalog());
        }
      });

      ta.addEventListener('input', () => {
        state.drafts[x.id] = ta.value;
        syncCard();
        preview.scheduleTextPatch(ref);
        renderNavigator(filteredCatalog());
      });

      saveBtn.addEventListener('click', () => submitEntries([x]));
      resetBtn.addEventListener('click', () => {
        delete state.drafts[x.id];
        ta.value = currentValue(x);
        syncCard();
        preview.scheduleTextPatch(ref);
        renderNavigator(filteredCatalog());
      });

      syncCard();
      groups.get(sid).appendChild(card);
    }

    root.scrollTop = prevScroll;
    updateOverflowBadges();
  }

  function renderAll() {
    const visible = filteredCatalog();
    renderNavigator(visible);
    renderEntries(visible);
    updateStats();
  }

  function selectScreen(screenId, opts = {}) {
    state.selectedScreenId = screenId;
    renderAll();
    preview.loadScreen(screenId).then(() => {
      if (opts.focusEntryId) {
        focusEntryCard(opts.focusEntryId);
      }
    });
    if ($('scope-mode').value === 'all') {
      const target = document.getElementById(`screen-${encodeURIComponent(screenId)}`);
      if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  async function submitEntries(entries) {
    if (state.busy || !entries.length) return;
    state.busy = true;
    updateStats();
    try {
      const body = entries.map((x) => ({
        id: x.id,
        original: x.text,
        text: currentValue(x),
      }));
      const res = await fetch('/changes', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Review-Token': TOKEN,
        },
        body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error(await res.text());
      const json = await res.json();
      applyServerState(json);
      for (const id of json.success || []) {
        delete state.drafts[id];
      }
      if (json.errors && json.errors.length) {
        alert(json.errors.join('\n'));
      }
      renderAll();
      preview.refreshAllTexts();
    } catch (err) {
      alert(`Could not save: ${err.message}`);
    } finally {
      state.busy = false;
      renderAll();
    }
  }

  async function performUndo(x) {
    if (state.busy) return;
    state.busy = true;
    updateStats();
    try {
      const res = await fetch('/undo', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Review-Token': TOKEN,
        },
        body: JSON.stringify({ id: x.id }),
      });
      if (!res.ok) throw new Error(await res.text());
      const json = await res.json();
      applyServerState(json);
      delete state.drafts[x.id];
      renderAll();
      preview.refreshAllTexts();
    } catch (err) {
      alert(`Undo failed: ${err.message}`);
    } finally {
      state.busy = false;
      renderAll();
    }
  }

  function applyServerState(json) {
    state.catalog = json.catalog || [];
    for (const x of state.catalog) {
      if (!own(state.originals, x.id)) {
        state.originals[x.id] = x.text;
      }
    }
    state.approved = Object.fromEntries((json.changes || []).map((c) => [c.id, c]));
    state.undoable = new Set(json.undoable || []);
    state.screenTree = json.screenTree || [];
    if (json.tokens) {
      state.tokens = json.tokens;
      preview.setTokens(json.tokens);
    }
    state.previewReport = json.previewReport || {};
  }

  function firstScreenId(tree) {
    for (const node of tree) {
      if (node.isGroup && node.children && node.children.length) {
        return node.children[0].id;
      }
      if (!node.isGroup) return node.id;
    }
    return null;
  }

  function setMobileTab(tab) {
    const ws = $('workspace');
    ws.dataset.mobileTab = tab;
    $('tab-editor').classList.toggle('active', tab === 'editor');
    $('tab-editor').setAttribute('aria-selected', String(tab === 'editor'));
    $('tab-preview').classList.toggle('active', tab === 'preview');
    $('tab-preview').setAttribute('aria-selected', String(tab === 'preview'));
    if (tab === 'preview') {
      preview.applyViewportGeometry();
      preview.scheduleOverflowCheck();
    }
  }

  function setupResizerAndCollapse() {
    const ws = $('workspace');
    const toggleBtn = $('toggle-preview-btn');
    toggleBtn.addEventListener('click', () => {
      state.previewCollapsed = !state.previewCollapsed;
      ws.classList.toggle('preview-collapsed', state.previewCollapsed);
      toggleBtn.textContent = state.previewCollapsed ? 'Show Preview' : 'Hide Preview';
      toggleBtn.setAttribute('aria-expanded', String(!state.previewCollapsed));
      if (!state.previewCollapsed) {
        preview.applyViewportGeometry();
      }
    });

    $('tab-editor').addEventListener('click', () => setMobileTab('editor'));
    $('tab-preview').addEventListener('click', () => setMobileTab('preview'));
    ws.dataset.mobileTab = 'editor';

    const splitter = $('preview-splitter');
    let dragging = false;
    splitter.addEventListener('mousedown', (ev) => {
      ev.preventDefault();
      dragging = true;
      splitter.classList.add('dragging');
    });
    window.addEventListener('mousemove', (ev) => {
      if (!dragging) return;
      const newWidth = Math.max(280, Math.min(window.innerWidth - 460, window.innerWidth - ev.clientX));
      document.documentElement.style.setProperty('--preview-width', `${newWidth}px`);
      preview.applyViewportGeometry();
    });
    window.addEventListener('mouseup', () => {
      if (!dragging) return;
      dragging = false;
      splitter.classList.remove('dragging');
      preview.scheduleOverflowCheck();
    });
    splitter.addEventListener('keydown', (ev) => {
      const cur = parseInt(getComputedStyle(document.documentElement).getPropertyValue('--preview-width'), 10) || 440;
      if (ev.key === 'ArrowLeft') {
        document.documentElement.style.setProperty('--preview-width', `${Math.min(820, cur + 30)}px`);
        preview.applyViewportGeometry();
      } else if (ev.key === 'ArrowRight') {
        document.documentElement.style.setProperty('--preview-width', `${Math.max(280, cur - 30)}px`);
        preview.applyViewportGeometry();
      }
    });
  }

  function init() {
    setupResizerAndCollapse();

    $('search').addEventListener('input', renderAll);
    $('filter').addEventListener('change', renderAll);
    $('scope-mode').addEventListener('change', renderAll);
    $('locale').addEventListener('change', () => {
      renderAll();
      preview.refreshAllTexts();
    });
    $('bulk-submit').addEventListener('click', () => submitEntries(state.catalog.filter(isDirty)));

    fetch('/catalog')
      .then((r) => r.json())
      .then((json) => {
        applyServerState(json);
        const locSel = $('locale');
        const locales = [...new Set(state.catalog.map((x) => x.locale).filter(Boolean))].sort();
        for (const lang of locales) {
          const opt = el('option', lang);
          opt.value = lang;
          locSel.appendChild(opt);
        }
        // Check URL hash for initial screen anchor
        const hash = window.location.hash.replace(/^#screen-/, '');
        const initialScreen = hash ? decodeURIComponent(hash) : firstScreenId(state.screenTree);
        if (initialScreen) {
          selectScreen(initialScreen);
        } else {
          renderAll();
        }
      })
      .catch((err) => {
        $('status').textContent = `Unable to load catalogue: ${err.message}`;
      });
  }

  init();
})();
