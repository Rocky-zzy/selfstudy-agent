(() => {
  const toggle = document.querySelector('[data-teacher-language]');
  if (!toggle) return;
  const key = 'teacher-language:' + location.pathname + location.search;
  const fieldSelector = 'input:not([type=password],[type=file],[type=hidden],[type=submit],[type=button]), textarea, select';
  const blocked = /password|secret|token|(?:api|own)[-_]?key/i;

  function fields() {
    const counts = new Map();
    return [...document.querySelectorAll(fieldSelector)].filter(field => {
      const name = field.name || field.id || '';
      return !field.disabled && !blocked.test(name) && !field.closest('[data-library-rubric-dynamic],[data-library-prose]');
    }).map(field => {
      const name = field.id || field.name || JSON.stringify(Object.entries(field.dataset));
      const count = counts.get(name) || 0;
      counts.set(name, count + 1);
      return [name + ':' + count, field];
    });
  }

  function read(field) {
    if (field.type === 'checkbox' || field.type === 'radio') return field.checked;
    if (field.multiple) return [...field.selectedOptions].map(option => option.value);
    return field.value;
  }

  function restore(data) {
    if (data.library) document.dispatchEvent(new CustomEvent('teacher-language:restore-library', {detail: data.library}));
    const pending = new Map(data.fields);
    const apply = () => {
      for (const [name, field] of fields()) {
        if (!pending.has(name)) continue;
        const value = pending.get(name);
        if (field instanceof HTMLSelectElement && value && !Array.from(field.options).some(option => option.value === value)) continue;
        pending.delete(name);
        if (read(field) === value) continue;
        if (field.type === 'checkbox' || field.type === 'radio') field.checked = value;
        else if (field.multiple && Array.isArray(value)) {
          for (const option of field.options) option.selected = value.includes(option.value);
        } else field.value = value;
        field.dispatchEvent(new Event('input', {bubbles: true}));
        field.dispatchEvent(new Event('change', {bubbles: true}));
        if (field.closest('.preview-field')) {
          const button = field.closest('.preview-field').querySelector('[data-preview-edit]');
          if (button && field.hidden) {
            button.click();
            button.click();
          }
        }
      }
    };
    const watcher = new MutationObserver(() => {
      apply();
      if (!pending.size) watcher.disconnect();
    });
    watcher.observe(document.querySelector('main'), {childList: true, subtree: true});
    apply();
    setTimeout(() => watcher.disconnect(), 15000);
    if (data.scroll) requestAnimationFrame(() => window.scrollTo(0, data.scroll));
    toggle.focus({preventScroll: true});
  }

  document.addEventListener('DOMContentLoaded', () => {
    try {
      const data = sessionStorage.getItem(key);
      if (!data) return;
      sessionStorage.removeItem(key);
      restore(JSON.parse(data));
    } catch (_) { /* Storage may be disabled. */ }
  });

  toggle.addEventListener('click', async () => {
    toggle.disabled = true;
    const state = {fields: fields().map(([name, field]) => [name, read(field)]), scroll: window.scrollY};
    document.dispatchEvent(new CustomEvent('teacher-language:save-library', {detail: state}));
    try {
      const response = await fetch(toggle.dataset.languageUrl, {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({language: toggle.dataset.teacherLanguage})
      });
      if (!response.ok) throw new Error(response.status);
      try { sessionStorage.setItem(key, JSON.stringify(state)); } catch (_) {}
      location.reload();
    } catch (_) {
      toggle.disabled = false;
      toggle.focus();
    }
  });
})();
