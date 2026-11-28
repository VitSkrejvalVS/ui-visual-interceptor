/* Reusable intermediate layout component renderer registry.
 * Uses safe DOM APIs only (document.createElement + textContent). Never uses innerHTML
 * with extracted application content and never executes project scripts.
 */
(function () {
  'use strict';

  const UNSAFE_CSS_RE = /(?:url\s*\(|@import|expression\s*\(|javascript:|vbscript:|data:|behavior\s*:|-moz-binding|<|>)/i;

  const ICON_GLYPHS = {
    users: '👥',
    'person.2': '👥',
    'person.3': '👥',
    person: '👤',
    'person.circle': '👤',
    gear: '⚙️',
    gearshape: '⚙️',
    bell: '🔔',
    'bell.badge': '🔔',
    plus: '＋',
    'plus.circle': '⊕',
    checkmark: '✓',
    'checkmark.circle': '✓',
    star: '★',
    heart: '♥',
    house: '🏠',
    home: '🏠',
    'chart.bar': '📊',
    'chart.line.uptrend.xyaxis': '📈',
    'creditcard': '💳',
    magnifyingglass: '🔍',
    search: '🔍',
    lock: '🔒',
    trash: '🗑',
    'chevron.right': '›',
    'arrow.right': '→',
    'exclamationmark.triangle': '⚠',
  };

  function safeDim(v) {
    if (typeof v === 'number' && Number.isFinite(v)) return `${v}px`;
    if (typeof v === 'string' && !UNSAFE_CSS_RE.test(v)) return v;
    return null;
  }

  function safeStr(v) {
    if (typeof v !== 'string') return null;
    if (UNSAFE_CSS_RE.test(v)) return null;
    return v;
  }

  function applySafeStyles(el, props) {
    if (!props || typeof props !== 'object') return;
    const st = el.style;

    if (props.spacing !== undefined) {
      const d = safeDim(props.spacing);
      if (d) st.gap = d;
    }
    if (props.padding !== undefined) {
      const d = safeDim(props.padding);
      if (d) st.padding = d;
    }
    if (props.paddingTop !== undefined) st.paddingTop = safeDim(props.paddingTop) || '';
    if (props.paddingRight !== undefined) st.paddingRight = safeDim(props.paddingRight) || '';
    if (props.paddingBottom !== undefined) st.paddingBottom = safeDim(props.paddingBottom) || '';
    if (props.paddingLeft !== undefined) st.paddingLeft = safeDim(props.paddingLeft) || '';

    if (props.margin !== undefined) st.margin = safeDim(props.margin) || '';
    if (props.marginTop !== undefined) st.marginTop = safeDim(props.marginTop) || '';
    if (props.marginBottom !== undefined) st.marginBottom = safeDim(props.marginBottom) || '';

    if (props.color) {
      const c = safeStr(props.color);
      if (c) st.color = c;
    }
    if (props.backgroundColor) {
      const c = safeStr(props.backgroundColor);
      if (c) st.backgroundColor = c;
    }
    if (props.borderColor) {
      const c = safeStr(props.borderColor);
      if (c) {
        st.borderColor = c;
        st.borderStyle = 'solid';
        if (!props.borderWidth) st.borderWidth = '1px';
      }
    }
    if (props.borderWidth !== undefined) {
      const d = safeDim(props.borderWidth);
      if (d) {
        st.borderWidth = d;
        st.borderStyle = 'solid';
      }
    }
    if (props.borderRadius !== undefined) {
      const d = safeDim(props.borderRadius);
      if (d) st.borderRadius = d;
    }
    if (props.fontSize !== undefined) {
      const d = safeDim(props.fontSize);
      if (d) st.fontSize = d;
    }
    if (props.fontWeight !== undefined) {
      st.fontWeight = String(props.fontWeight);
    }
    if (props.fontStyle === 'italic') {
      st.fontStyle = 'italic';
    }
    if (props.textAlign) {
      const map = { leading: 'left', trailing: 'right', center: 'center', left: 'left', right: 'right' };
      if (map[props.textAlign]) st.textAlign = map[props.textAlign];
    }
    if (props.alignment) {
      const alignMap = {
        leading: 'flex-start',
        start: 'flex-start',
        left: 'flex-start',
        trailing: 'flex-end',
        end: 'flex-end',
        right: 'flex-end',
        center: 'center',
        stretch: 'stretch',
        fill: 'stretch',
      };
      if (alignMap[props.alignment]) st.alignItems = alignMap[props.alignment];
    }
    if (props.justify) {
      const jMap = {
        start: 'flex-start',
        end: 'flex-end',
        center: 'center',
        'space-between': 'space-between',
        'space-around': 'space-around',
        'space-evenly': 'space-evenly',
      };
      if (jMap[props.justify]) st.justifyContent = jMap[props.justify];
    }
    if (props.width !== undefined) st.width = safeDim(props.width) || '';
    if (props.height !== undefined) st.height = safeDim(props.height) || '';
    if (props.minWidth !== undefined) st.minWidth = safeDim(props.minWidth) || '';
    if (props.maxWidth !== undefined) st.maxWidth = safeDim(props.maxWidth) || '';
    if (props.minHeight !== undefined) st.minHeight = safeDim(props.minHeight) || '';
    if (props.maxHeight !== undefined) st.maxHeight = safeDim(props.maxHeight) || '';
    if (props.flex !== undefined && (typeof props.flex === 'number' || typeof props.flex === 'string')) {
      st.flex = String(props.flex);
    }
    if (props.alignSelf) {
      const asMap = { leading: 'flex-start', start: 'flex-start', left: 'flex-start', trailing: 'flex-end', end: 'flex-end', right: 'flex-end', center: 'center', stretch: 'stretch' };
      if (asMap[props.alignSelf]) st.alignSelf = asMap[props.alignSelf];
    }
    if (props.controlSize) {
      el.dataset.controlSize = props.controlSize;
    }
    if (typeof props.opacity === 'number') {
      st.opacity = String(Math.max(0, Math.min(1, props.opacity)));
    }
    if (props.shadow === 'sm' || props.shadow === 'subtle') {
      st.boxShadow = '0 1px 3px rgba(0,0,0,0.08)';
    } else if (props.shadow === 'md' || props.shadow === 'card') {
      st.boxShadow = '0 4px 12px rgba(0,0,0,0.10)';
    } else if (props.shadow === 'lg' || props.shadow === 'elevated') {
      st.boxShadow = '0 10px 24px rgba(0,0,0,0.16)';
    }
    if (typeof props.lineLimit === 'number' && props.lineLimit >= 1) {
      el.classList.add('ui-line-clamp');
      st.webkitLineClamp = String(props.lineLimit);
      el.dataset.lineLimit = String(props.lineLimit);
    }
  }

  function bindTextNode(el, textTarget, node, ctx) {
    const ref = node.textRef || node.labelRef || node.placeholderRef;
    if (ref) {
      el.classList.add('ui-interactive');
      el.dataset.textRef = ref;
      el.setAttribute('role', 'button');
      el.setAttribute('tabindex', '0');
      const resolved = ctx.resolveText(ref, node.syntheticText);
      textTarget.textContent = resolved.value;
      ctx.registerRefElement(ref, el, textTarget, node);
      const activate = (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        ctx.onSelectTextRef(ref, node.id);
      };
      el.addEventListener('click', activate);
      el.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter' || ev.key === ' ') activate(ev);
      });
    } else if (node.syntheticText !== undefined && node.syntheticText !== null) {
      textTarget.textContent = String(node.syntheticText);
    }
  }

  function renderChildren(parent, node, ctx) {
    if (!Array.isArray(node.children)) return;
    for (const child of node.children) {
      const rendered = renderNode(child, ctx);
      if (rendered) parent.appendChild(rendered);
    }
  }

  const REGISTRY = {
    vstack(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-vstack';
      applySafeStyles(el, node.properties);
      renderChildren(el, node, ctx);
      return el;
    },
    hstack(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-hstack';
      applySafeStyles(el, node.properties);
      renderChildren(el, node, ctx);
      return el;
    },
    zstack(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-zstack';
      applySafeStyles(el, node.properties);
      renderChildren(el, node, ctx);
      return el;
    },
    grid(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-grid';
      const cols = (node.properties && node.properties.columns) || 2;
      el.style.gridTemplateColumns = `repeat(${Math.max(1, Math.min(6, Number(cols) || 2))}, minmax(0, 1fr))`;
      applySafeStyles(el, node.properties);
      renderChildren(el, node, ctx);
      return el;
    },
    scroll(node, ctx) {
      const el = document.createElement('div');
      const isHoriz = node.properties && node.properties.direction === 'horizontal';
      el.className = isHoriz ? 'ui-node ui-scroll ui-scroll-horizontal' : 'ui-node ui-scroll';
      applySafeStyles(el, node.properties);
      renderChildren(el, node, ctx);
      return el;
    },
    heading(node, ctx) {
      const lvl = Math.max(1, Math.min(4, Number((node.properties && node.properties.level) || 2)));
      const el = document.createElement(`h${lvl}`);
      el.className = 'ui-node ui-heading';
      applySafeStyles(el, node.properties);
      bindTextNode(el, el, node, ctx);
      return el;
    },
    text(node, ctx) {
      const el = document.createElement('p');
      el.className = 'ui-node ui-text';
      if (node.properties && node.properties.icon) {
        const ic = document.createElement('span');
        ic.textContent = (ICON_GLYPHS[node.properties.icon] || '•') + ' ';
        const span = document.createElement('span');
        el.append(ic, span);
        applySafeStyles(el, node.properties);
        bindTextNode(el, span, node, ctx);
        return el;
      }
      applySafeStyles(el, node.properties);
      bindTextNode(el, el, node, ctx);
      return el;
    },
    button(node, ctx) {
      // Preview buttons NEVER trigger app logic; clicking selects the copy entry
      const el = document.createElement('div');
      const style = (node.properties && node.properties.style) || 'primary';
      el.className = `ui-node ui-button ui-button-${style}`;
      if (node.properties && node.properties.accentColor && style === 'primary') {
        el.style.backgroundColor = safeStr(node.properties.accentColor) || '';
      }
      applySafeStyles(el, node.properties);
      if (Array.isArray(node.children) && node.children.length > 0) {
        renderChildren(el, node, ctx);
        if (node.textRef) bindTextNode(el, el, node, ctx);
      } else {
        const labelSpan = document.createElement('span');
        el.appendChild(labelSpan);
        bindTextNode(el, labelSpan, node, ctx);
      }
      return el;
    },
    toggle(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-toggle';
      const labelSpan = document.createElement('span');
      const track = document.createElement('span');
      track.className = 'ui-switch-track';
      const thumb = document.createElement('span');
      thumb.className = 'ui-switch-thumb';
      track.appendChild(thumb);
      el.append(labelSpan, track);
      applySafeStyles(el, node.properties);
      bindTextNode(el, labelSpan, node, ctx);
      return el;
    },
    input(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-input';
      const span = document.createElement('span');
      el.appendChild(span);
      applySafeStyles(el, node.properties);
      bindTextNode(el, span, node, ctx);
      return el;
    },
    textarea(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-textarea';
      const span = document.createElement('span');
      el.appendChild(span);
      applySafeStyles(el, node.properties);
      bindTextNode(el, span, node, ctx);
      return el;
    },
    picker(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-picker';
      const labelSpan = document.createElement('span');
      const chev = document.createElement('span');
      chev.textContent = '▾';
      el.append(labelSpan, chev);
      applySafeStyles(el, node.properties);
      bindTextNode(el, labelSpan, node, ctx);
      return el;
    },
    menu(node, ctx) {
      return REGISTRY.picker(node, ctx);
    },
    slider(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-vstack';
      const lbl = document.createElement('span');
      lbl.className = 'ui-text';
      const track = document.createElement('div');
      track.className = 'ui-slider-track';
      const fill = document.createElement('div');
      fill.className = 'ui-slider-fill';
      track.appendChild(fill);
      el.append(lbl, track);
      applySafeStyles(el, node.properties);
      bindTextNode(el, lbl, node, ctx);
      return el;
    },
    stepper(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-toggle';
      const lbl = document.createElement('span');
      const ctrl = document.createElement('span');
      ctrl.textContent = '−  1  +';
      ctrl.style.fontWeight = '600';
      el.append(lbl, ctrl);
      applySafeStyles(el, node.properties);
      bindTextNode(el, lbl, node, ctx);
      return el;
    },
    section(node, ctx) {
      const el = document.createElement('section');
      const isFooter = node.properties && node.properties.role === 'footer';
      el.className = isFooter ? 'ui-node ui-section ui-footer-bar' : 'ui-node ui-section';
      applySafeStyles(el, node.properties);
      renderChildren(el, node, ctx);
      return el;
    },
    form(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-form';
      applySafeStyles(el, node.properties);
      renderChildren(el, node, ctx);
      return el;
    },
    card(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-card';
      applySafeStyles(el, node.properties);
      renderChildren(el, node, ctx);
      return el;
    },
    list(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-list';
      applySafeStyles(el, node.properties);
      renderChildren(el, node, ctx);
      return el;
    },
    navigation(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-navigation';
      if (node.textRef || node.syntheticText || (node.properties && node.properties.title)) {
        const titleEl = document.createElement('div');
        titleEl.className = 'ui-nav-title';
        if (!node.textRef && !node.syntheticText && node.properties && node.properties.title) {
          titleEl.textContent = String(node.properties.title);
        }
        el.appendChild(titleEl);
        if (node.textRef || node.syntheticText) {
          bindTextNode(titleEl, titleEl, node, ctx);
        }
      }
      applySafeStyles(el, node.properties);
      renderChildren(el, node, ctx);
      return el;
    },
    toolbar(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-toolbar';
      applySafeStyles(el, node.properties);
      renderChildren(el, node, ctx);
      return el;
    },
    tabs(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-tabs';
      const content = document.createElement('div');
      content.className = 'ui-vstack';
      content.style.padding = '12px';
      renderChildren(content, node, ctx);
      const bar = document.createElement('div');
      bar.className = 'ui-tab-bar';
      const labels = (node.properties && Array.isArray(node.properties.tabItems) && node.properties.tabItems.length)
        ? node.properties.tabItems
        : (Array.isArray(node.children) && node.children.length
            ? node.children.map((c, idx) => (c.properties && c.properties.label) || `Tab ${idx + 1}`)
            : ['Home', 'Explore', 'Settings']);
      for (const lbl of labels.slice(0, 5)) {
        const item = document.createElement('div');
        item.className = 'ui-tab-item';
        item.textContent = String(lbl);
        bar.appendChild(item);
      }
      el.append(content, bar);
      applySafeStyles(el, node.properties);
      return el;
    },
    icon(node) {
      const el = document.createElement('span');
      el.className = 'ui-node ui-icon';
      const rawName = (node.properties && (node.properties.name || node.properties.icon)) || 'icon';
      const glyph = ICON_GLYPHS[rawName] || ICON_GLYPHS[rawName.toLowerCase()] || '◈';
      el.textContent = glyph;
      el.title = `Icon: ${rawName}`;
      applySafeStyles(el, node.properties);
      return el;
    },
    image(node) {
      const wrap = document.createElement('div');
      wrap.className = 'ui-node ui-image-wrap';
      applySafeStyles(wrap, node.properties);
      const assetPath = node.properties && node.properties.assetPath;
      if (assetPath) {
        const img = document.createElement('img');
        img.src = `/asset?path=${encodeURIComponent(assetPath)}`;
        img.alt = (node.properties && node.properties.alt) || 'Project asset';
        img.loading = 'lazy';
        img.onerror = () => {
          wrap.replaceChildren();
          const ph = document.createElement('div');
          ph.className = 'ui-image-placeholder';
          ph.textContent = `🖼 ${(node.properties && node.properties.alt) || 'Image placeholder'}`;
          wrap.appendChild(ph);
        };
        wrap.appendChild(img);
      } else {
        const ph = document.createElement('div');
        ph.className = 'ui-image-placeholder';
        ph.textContent = `🖼 ${(node.properties && node.properties.alt) || 'Image placeholder'}`;
        wrap.appendChild(ph);
      }
      return wrap;
    },
    chart(node) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-chart';
      const kind = (node.properties && node.properties.chartKind) || 'bar';
      if (kind === 'donut') {
        const wrap = document.createElement('div');
        wrap.className = 'ui-chart-donut-wrap';
        const ring = document.createElement('div');
        ring.className = 'ui-chart-donut';
        const hole = document.createElement('div');
        hole.className = 'ui-chart-donut-hole';
        hole.textContent = 'Chart';
        ring.appendChild(hole);
        wrap.appendChild(ring);
        el.appendChild(wrap);
      } else {
        const cap = document.createElement('div');
        cap.style.fontSize = '12px';
        cap.style.color = 'var(--ui-muted)';
        cap.textContent = `Chart (${kind})`;
        const bars = document.createElement('div');
        bars.className = 'ui-chart-bars';
        [38, 62, 48, 84, 70, 92, 56].forEach((h) => {
          const b = document.createElement('div');
          b.className = 'ui-chart-bar';
          b.style.height = `${h}%`;
          bars.appendChild(b);
        });
        el.append(cap, bars);
      }
      applySafeStyles(el, node.properties);
      return el;
    },
    progress(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-vstack';
      if (node.textRef || node.syntheticText) {
        const lbl = document.createElement('span');
        lbl.className = 'ui-text';
        lbl.style.fontSize = '12px';
        el.appendChild(lbl);
        bindTextNode(el, lbl, node, ctx);
      }
      const track = document.createElement('div');
      track.className = 'ui-progress-track';
      const fill = document.createElement('div');
      fill.className = 'ui-progress-fill';
      track.appendChild(fill);
      el.appendChild(track);
      applySafeStyles(el, node.properties);
      return el;
    },
    gauge(node, ctx) {
      return REGISTRY.progress(node, ctx);
    },
    spacer() {
      const el = document.createElement('div');
      el.className = 'ui-node ui-spacer';
      return el;
    },
    divider() {
      const el = document.createElement('div');
      el.className = 'ui-node ui-divider';
      return el;
    },
    sheet(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-sheet';
      const handle = document.createElement('div');
      handle.className = 'ui-sheet-handle';
      el.appendChild(handle);
      applySafeStyles(el, node.properties);
      renderChildren(el, node, ctx);
      return el;
    },
    alert(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-alert';
      const title = document.createElement('h3');
      title.className = 'ui-heading';
      title.style.fontSize = '16px';
      if (!node.textRef && !node.syntheticText && node.properties && node.properties.title) {
        title.textContent = String(node.properties.title);
      }
      el.appendChild(title);
      if (node.textRef || node.syntheticText) {
        bindTextNode(title, title, node, ctx);
      }
      applySafeStyles(el, node.properties);
      renderChildren(el, node, ctx);
      return el;
    },
    dialog(node, ctx) {
      return REGISTRY.alert(node, ctx);
    },
    badge(node, ctx) {
      const el = document.createElement('span');
      el.className = 'ui-node ui-icon';
      applySafeStyles(el, node.properties);
      bindTextNode(el, el, node, ctx);
      return el;
    },
    table(node, ctx) {
      const table = document.createElement('table');
      table.className = 'ui-node ui-table';
      const headers = (node.properties && node.properties.headers) || [];
      if (headers.length) {
        const thead = document.createElement('thead');
        const tr = document.createElement('tr');
        for (const h of headers) {
          const th = document.createElement('th');
          th.textContent = String(h);
          tr.appendChild(th);
        }
        thead.appendChild(tr);
        table.appendChild(thead);
      }
      const tbody = document.createElement('tbody');
      const rows = (node.properties && node.properties.rows) || [];
      for (const r of rows) {
        const tr = document.createElement('tr');
        for (const cell of r) {
          const td = document.createElement('td');
          td.textContent = String(cell);
          tr.appendChild(td);
        }
        tbody.appendChild(tr);
      }
      table.appendChild(tbody);
      if (Array.isArray(node.children) && node.children.length) {
        renderChildren(tbody, node, ctx);
      }
      return table;
    },
    component_ref(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-card';
      const label = document.createElement('div');
      label.style.fontSize = '12px';
      label.style.color = 'var(--ui-muted)';
      label.textContent = `Component: ${(node.properties && node.properties.name) || node.componentRef || 'Shared'}`;
      el.appendChild(label);
      if (node.textRef) bindTextNode(el, label, node, ctx);
      renderChildren(el, node, ctx);
      return el;
    },
    unsupported(node, ctx) {
      const el = document.createElement('div');
      el.className = 'ui-node ui-unsupported';
      const comp = (node.properties && node.properties.originalComponent) || 'Unsupported component';
      const reason = (node.properties && node.properties.reason) || 'Placeholder representation';
      el.textContent = `⬚ ${comp} — ${reason}`;
      if (node.textRef) bindTextNode(el, el, node, ctx);
      return el;
    },
  };

  function renderNode(node, ctx) {
    if (!node || typeof node !== 'object') return null;
    const fn = REGISTRY[node.type] || REGISTRY.unsupported;
    return fn(node, ctx);
  }

  window.UIComponents = {
    REGISTRY,
    renderNode,
  };
})();
