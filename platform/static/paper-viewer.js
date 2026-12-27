(() => {
  'use strict';

  const zoomLevels = [1, 1.25, 1.5, 2, 3, 4];
  const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
  let activeViewer;

  function normalizedBox(box) {
    if (!Array.isArray(box) || box.length !== 4 ||
        !box.every(value => Number.isFinite(value) && value >= 0 && value <= 1) ||
        box[0] >= box[2] || box[1] >= box[3]) return null;
    return box.slice();
  }

  function renderLabel(element, value) {
    element.textContent = value;
    window.renderMathInElement?.(element, {
      delimiters: [
        { left: '$$', right: '$$', display: false },
        { left: '$', right: '$', display: false },
        { left: '\\(', right: '\\)', display: false },
      ],
      throwOnError: false,
      trust: false,
    });
  }

  function open(options = {}) {
    const pages = (Array.isArray(options.pages) ? options.pages : []).filter(entry =>
      Number.isInteger(entry?.page) && entry.page > 0 && typeof entry.url === 'string' && entry.url.trim());
    const anchor = pages.findIndex(entry => entry.page === options.page);
    if (anchor === -1) return false;

    const owner = activeViewer?.owner || document.activeElement;
    activeViewer?.close(false);

    const en = document.documentElement.lang === 'en';
    const label = (english, chinese) => en ? english : chinese;
    const dialog = document.createElement('dialog');
    dialog.className = 'pgv-dialog';
    dialog.setAttribute('aria-labelledby', 'pgv-title');
    dialog.innerHTML = `
      <header class="pgv-header">
        <h2 class="pgv-title" id="pgv-title"></h2>
        <button class="pgv-btn pgv-close" type="button">${label('Close', '关闭')}</button>
      </header>
      <div class="pgv-toolbar" aria-label="${label('Viewer controls', '查看器操作')}">
        <div class="pgv-control-group">
          <button class="pgv-btn pgv-prev" type="button" aria-label="${label('Previous page', '上一页')}">←</button>
          <div class="pgv-position" aria-live="polite" aria-atomic="true">
            <span class="pgv-page-label"></span><span class="pgv-count"></span>
          </div>
          <button class="pgv-btn pgv-next" type="button" aria-label="${label('Next page', '下一页')}">→</button>
        </div>
        <div class="pgv-control-group">
          <button class="pgv-btn pgv-mode" type="button" hidden></button>
          <button class="pgv-btn pgv-zoom-out" type="button" aria-label="${label('Zoom out', '缩小')}">−</button>
          <button class="pgv-btn pgv-fit" type="button" aria-label="${label('Fit image', '适合窗口')}"></button>
          <button class="pgv-btn pgv-zoom-in" type="button" aria-label="${label('Zoom in', '放大')}">+</button>
        </div>
      </div>
      <div class="pgv-viewport" tabindex="0" aria-label="${label('Scanned page image', '扫描页图像')}">
        <div class="pgv-board">
          <p class="pgv-image-status" role="status"></p>
          <div class="pgv-sheet" hidden>
            <div class="pgv-selection" aria-hidden="true" hidden>
              <span class="pgv-handle pgv-handle-nw" data-corner="nw"></span>
              <span class="pgv-handle pgv-handle-ne" data-corner="ne"></span>
              <span class="pgv-handle pgv-handle-sw" data-corner="sw"></span>
              <span class="pgv-handle pgv-handle-se" data-corner="se"></span>
            </div>
          </div>
        </div>
      </div>
      <footer class="pgv-footer" hidden>
        <div class="pgv-control-group">
          <button class="pgv-btn pgv-select" type="button">${label('Select region', '框选区域')}</button>
          <button class="pgv-btn pgv-pan" type="button">${label('Pan', '平移')}</button>
        </div>
        <p class="pgv-hint"></p>
        <p class="pgv-save-error" role="alert" hidden></p>
        <button class="pgv-btn pgv-primary pgv-save" type="button">${label('Save region', '保存区域')}</button>
      </footer>`;

    const find = name => dialog.querySelector(`.pgv-${name}`);
    const viewport = find('viewport');
    const sheet = find('sheet');
    const selection = find('selection');
    const imageStatus = find('image-status');
    const saveError = find('save-error');
    const closeButton = find('close');
    if (!options.editable && options.questions?.length > 1 && typeof options.locate === 'function') {
      const jump = document.createElement('select');
      jump.className = 'pgv-btn pgv-question';
      jump.setAttribute('aria-label',label('Find a question on this copy','定位本卷其他题目'));
      for (const q of options.questions) jump.add(new Option((/^\d/.test(q.label)?label('Question ', '题目 '):'') + q.label, q.id));
      jump.value = options.qid;
      jump.onchange = async () => {
        jump.disabled = true;
        try {
          const openRegion = await options.locate(jump.value);
          if (!disposed) openRegion();
        } catch (error) {
          if (disposed) return;
          jump.value = options.qid;
          options.onError?.(error);
        } finally { jump.disabled = false; }
      };
      find('toolbar').firstElementChild.append(jump);
    }
    const previous = find('prev');
    const next = find('next');
    const modeButton = find('mode');
    const zoomOut = find('zoom-out');
    const zoomIn = find('zoom-in');
    const fit = find('fit');
    const footer = find('footer');
    const select = find('select');
    const pan = find('pan');
    const hint = find('hint');
    const save = find('save');

    const quickUrl = typeof options.quickUrl === 'string' ? options.quickUrl.trim() : '';
    const editable = options.editable === true;
    const boxes = new Map([[anchor, normalizedBox(options.box)]]);
    let index = anchor;
    let quick = Boolean(quickUrl);
    let tool = editable ? 'select' : 'pan';
    let zoom = 0;
    let image;
    let ready = false;
    let saving = false;
    let disposed = false;
    let drag;

    function updateControls() {
      const focused = document.activeElement;
      previous.disabled = saving || index === 0;
      next.disabled = saving || index === pages.length - 1;
      modeButton.hidden = !quickUrl || index !== anchor;
      modeButton.disabled = saving;
      modeButton.textContent = quick ? label('Full page', '查看整页') : label('Quick view', '查看局部');
      zoomOut.disabled = !ready || zoom === 0;
      zoomIn.disabled = !ready || zoom === zoomLevels.length - 1;
      fit.disabled = !ready || zoom === 0;
      fit.textContent = `${Math.round(zoomLevels[zoom] * 100)}%`;

      footer.hidden = !editable || quick;
      select.disabled = pan.disabled = saving || !ready;
      select.setAttribute('aria-pressed', String(tool === 'select'));
      pan.setAttribute('aria-pressed', String(tool === 'pan'));
      hint.textContent = tool === 'select'
        ? label('Drag to draw a region. Move the box or drag a corner to resize.', '拖动框选区域。拖动框内可移动，拖动角点可调整大小。')
        : label('Drag the image to pan.', '拖动图像可平移。');
      save.hidden = typeof options.onSave !== 'function';
      save.disabled = !ready || saving || !normalizedBox(boxes.get(index));
      save.textContent = saving ? label('Saving…', '正在保存…') : label('Save region', '保存区域');
      viewport.dataset.tool = !quick && tool === 'select' && ready && !saving ? 'select' : 'pan';
      if (dialog.contains(focused) && (focused.disabled || focused.closest('[hidden]'))) {
        viewport.focus({ preventScroll: true });
      }
    }

    function drawSelection() {
      const box = boxes.get(index);
      selection.hidden = !ready || quick || !box;
      if (selection.hidden) return;
      const [x0, y0, x1, y1] = box;
      selection.style.left = `${x0 * 100}%`;
      selection.style.top = `${y0 * 100}%`;
      selection.style.width = `${(x1 - x0) * 100}%`;
      selection.style.height = `${(y1 - y0) * 100}%`;
    }

    function imagePoint(x, y) {
      const rect = sheet.getBoundingClientRect();
      return [clamp((x - rect.left) / rect.width, 0, 1), clamp((y - rect.top) / rect.height, 0, 1)];
    }

    function midpoint() {
      const rect = viewport.getBoundingClientRect();
      return imagePoint(rect.left + viewport.clientWidth / 2, rect.top + viewport.clientHeight / 2);
    }

    function layout(center) {
      if (!ready) return;
      const aspect = image.naturalWidth / image.naturalHeight;
      const availableWidth = Math.max(24, viewport.clientWidth - 40);
      const availableHeight = Math.max(24, viewport.clientHeight - 40);
      const fitted = Math.min(availableWidth, availableHeight * aspect, image.naturalWidth);
      sheet.style.width = `${fitted * zoomLevels[zoom]}px`;
      const area = viewport.getBoundingClientRect();
      const rect = sheet.getBoundingClientRect();
      viewport.scrollLeft += rect.left - area.left + rect.width * center[0] - viewport.clientWidth / 2;
      viewport.scrollTop += rect.top - area.top + rect.height * center[1] - viewport.clientHeight / 2;
    }

    function setZoom(value) {
      if (!ready) return;
      const nextZoom = clamp(value, 0, zoomLevels.length - 1);
      if (zoom === nextZoom) return;
      const box = quick ? null : boxes.get(index);
      const center = zoom === 0 && box
        ? [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]
        : midpoint();
      zoom = nextZoom;
      layout(center);
      updateControls();
    }

    function releaseImage() {
      if (!image) return;
      image.removeAttribute('src');
      image.remove();
      image = null;
    }

    function showImage() {
      finishDrag(false);
      releaseImage();
      ready = false;
      zoom = 0;
      viewport.scrollTo(0, 0);
      sheet.hidden = true;
      saveError.hidden = true;
      imageStatus.hidden = false;
      imageStatus.textContent = label('Loading scan…', '正在载入扫描页…');
      const entry = pages[index];
      const pageLabel = entry.label || label(`Page ${entry.page}`, `第 ${entry.page} 页`);
      renderLabel(find('page-label'), pageLabel);
      find('count').textContent = `${index + 1} / ${pages.length}`;
      updateControls();

      const bitmap = new Image();
      bitmap.className = 'pgv-image';
      bitmap.alt = pageLabel;
      bitmap.draggable = false;
      bitmap.referrerPolicy = 'no-referrer';
      bitmap.addEventListener('load', () => {
        if (image !== bitmap || disposed) return;
        ready = true;
        imageStatus.hidden = true;
        sheet.hidden = false;
        layout([0.5, 0.5]);
        drawSelection();
        updateControls();
      }, { once: true });
      bitmap.addEventListener('error', () => {
        if (image !== bitmap || disposed) return;
        imageStatus.textContent = label('Unable to load this scan.', '无法载入该扫描页。');
      }, { once: true });
      image = bitmap;
      sheet.prepend(bitmap);
      bitmap.src = quick ? quickUrl : entry.url;
    }

    function changePage(offset) {
      if (saving) return;
      const nextIndex = index + offset;
      if (nextIndex < 0 || nextIndex >= pages.length) return;
      finishDrag(false);
      index = nextIndex;
      quick = false;
      showImage();
    }

    function startDrag(event) {
      if (!ready || drag || saving || !event.isPrimary || event.button !== 0) return;
      const selecting = viewport.dataset.tool === 'select';
      if (selecting && !sheet.contains(event.target)) return;
      if (!selecting && zoom === 0) return;
      const corner = event.target.dataset?.corner;
      const kind = !selecting ? 'pan' : (corner || (selection.contains(event.target) ? 'move' : 'draw'));
      drag = {
        pointerId: event.pointerId,
        kind,
        x: event.clientX,
        y: event.clientY,
        point: imagePoint(event.clientX, event.clientY),
        original: boxes.get(index),
        left: viewport.scrollLeft,
        top: viewport.scrollTop,
      };
      viewport.setPointerCapture(event.pointerId);
      viewport.dataset.dragging = kind;
      event.preventDefault();
    }

    function moveDrag(event) {
      if (!drag || event.pointerId !== drag.pointerId) return;
      if (drag.kind === 'pan') {
        viewport.scrollLeft = drag.left - event.clientX + drag.x;
        viewport.scrollTop = drag.top - event.clientY + drag.y;
        return;
      }
      const [x, y] = imagePoint(event.clientX, event.clientY);
      const [startX, startY] = drag.point;
      let box;
      if (drag.kind === 'draw') {
        box = [Math.min(x, startX), Math.min(y, startY), Math.max(x, startX), Math.max(y, startY)];
      } else {
        const [x0, y0, x1, y1] = drag.original;
        if (drag.kind === 'move') {
          const dx = clamp(x - startX, -x0, 1 - x1);
          const dy = clamp(y - startY, -y0, 1 - y1);
          box = [x0 + dx, y0 + dy, x1 + dx, y1 + dy];
        } else {
          const rect = sheet.getBoundingClientRect();
          const west = drag.kind.endsWith('w');
          const north = drag.kind.startsWith('n');
          const edgeX = (west ? x0 : x1) + x - startX;
          const edgeY = (north ? y0 : y1) + y - startY;
          const dx = Math.min(x1 - x0, 6 / rect.width);
          const dy = Math.min(y1 - y0, 6 / rect.height);
          box = [west ? clamp(edgeX, 0, x1 - dx) : x0,
            north ? clamp(edgeY, 0, y1 - dy) : y0,
            west ? x1 : clamp(edgeX, x0 + dx, 1),
            north ? y1 : clamp(edgeY, y0 + dy, 1)];
        }
      }
      boxes.set(index, box);
      drawSelection();
      saveError.hidden = true;
    }

    function finishDrag(keep) {
      if (!drag) return;
      const completed = drag;
      drag = null;
      delete viewport.dataset.dragging;
      if (viewport.hasPointerCapture(completed.pointerId)) viewport.releasePointerCapture(completed.pointerId);
      if (completed.kind !== 'pan') {
        const box = normalizedBox(boxes.get(index));
        const rect = sheet.getBoundingClientRect();
        const tooSmall = completed.kind === 'draw' && box &&
          ((box[2] - box[0]) * rect.width < 6 || (box[3] - box[1]) * rect.height < 6);
        if (!keep || !box || tooSmall) boxes.set(index, completed.original);
        drawSelection();
        updateControls();
      }
    }

    async function saveBox() {
      const box = normalizedBox(boxes.get(index));
      if (saving || quick || !box || typeof options.onSave !== 'function') return;
      saving = true;
      saveError.hidden = true;
      updateControls();
      try {
        await options.onSave(pages[index].page, box);
        close();
      } catch {
        if (disposed) return;
        saving = false;
        updateControls();
        saveError.textContent = label('Unable to save this region. Try again.', '无法保存该区域，请重试。');
        saveError.hidden = false;
        save.focus();
      }
    }

    const observer = new ResizeObserver(() => {
      if (ready) layout(midpoint());
    });

    function close(restoreFocus = true) {
      if (disposed) return;
      disposed = true;
      finishDrag(false);
      observer.disconnect();
      releaseImage();
      boxes.clear();
      activeViewer = undefined;
      if (dialog.open) dialog.close();
      dialog.remove();
      if (restoreFocus && owner?.isConnected) owner.focus({ preventScroll: true });
    }

    closeButton.addEventListener('click', () => close());
    previous.addEventListener('click', () => changePage(-1));
    next.addEventListener('click', () => changePage(1));
    modeButton.addEventListener('click', () => { quick = !quick; showImage(); });
    zoomOut.addEventListener('click', () => setZoom(zoom - 1));
    zoomIn.addEventListener('click', () => setZoom(zoom + 1));
    fit.addEventListener('click', () => setZoom(0));
    select.addEventListener('click', () => { tool = 'select'; updateControls(); });
    pan.addEventListener('click', () => { tool = 'pan'; updateControls(); });
    save.addEventListener('click', saveBox);
    viewport.addEventListener('pointerdown', startDrag);
    viewport.addEventListener('pointermove', moveDrag);
    viewport.addEventListener('pointerup', event => {
      if (drag && drag.pointerId === event.pointerId) {
        moveDrag(event);
        finishDrag(true);
      }
    });
    viewport.addEventListener('lostpointercapture', () => finishDrag(false));
    viewport.addEventListener('pointercancel', () => finishDrag(false));
    dialog.addEventListener('cancel', event => { event.preventDefault(); close(); });
    dialog.addEventListener('close', () => close());
    dialog.addEventListener('keydown', event => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.target.closest('select')) return;
      const direction = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
      if (!direction) return;
      event.preventDefault();
      changePage(direction);
    });

    renderLabel(find('title'), options.title || label('Original scan', '原卷'));
    document.body.append(dialog);
    activeViewer = { owner, close };
    dialog.showModal();
    closeButton.focus();
    observer.observe(viewport);
    showImage();
    return true;
  }

  window.paperViewer = { open };
})();
