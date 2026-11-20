const isMac = /Mac|iPhone|iPad|iPod/.test(navigator.platform);
const modKey = isMac ? '⌘' : 'Ctrl';

const registry = {
  conversation: () => [
    {
      label: '删除',
      danger: true,
      run: (ctx) => {
        if (typeof window.deleteConversation === 'function') {
          window.deleteConversation(ctx.target?.dataset?.id);
        }
      },
    },
  ],
  default: () => [
    { label: '刷新', run: () => location.reload() },
  ],
};

let menuEl = null;
let activeCtx = null;

// 右键会先折叠输入框选区，所以要在 select 事件里记住最后一次非空选区
let lastInputSelection = { el: null, text: '' };
document.addEventListener('select', (e) => {
  const el = e.target;
  if (el && el.classList && el.classList.contains('ipt')) {
    const text = el.value.substring(el.selectionStart || 0, el.selectionEnd || 0);
    if (text) lastInputSelection = { el, text };
  }
}, true);

function getMenu() {
  if (!menuEl) menuEl = document.getElementById('ctx-menu');
  return menuEl;
}

document.addEventListener('contextmenu', (e) => {
  if (e.target.closest('#ctx-menu')) return;

  const sel = window.getSelection();
  const selectedText = sel ? sel.toString() : '';
  const chat = document.getElementById('chat');

  // 聊天输入框（.ipt）：提供“粘贴”（框内选中文本时也可“复制”）
  const ipt = e.target.closest('.ipt');
  if (ipt) {
    e.preventDefault();
    // textarea 的选区不在 window.getSelection() 里，要直接读 selectionStart/End；
    // 右键点击会折叠选区，此时回退到之前记住的选区
    let iptSelected = ipt.value.substring(ipt.selectionStart || 0, ipt.selectionEnd || 0);
    if (!iptSelected && lastInputSelection.el === ipt) {
      iptSelected = lastInputSelection.text;
    }
    const items = [];
    if (iptSelected) {
      items.push({ label: '复制', hint: modKey + '+C', run: () => copyText(iptSelected) });
    }
    items.push({ label: '粘贴', hint: modKey + '+V', run: () => pasteInto(ipt) });
    activeCtx = { target: e.target, el: ipt, type: 'ipt', selectedText: iptSelected };
    openMenu(items, e.clientX, e.clientY);
    return;
  }

  // 其他输入类元素保留浏览器原生菜单（复制/粘贴/剪切等）
  if (e.target.closest('textarea, input, [contenteditable="true"]')) return;

  const target = e.target.closest('[data-type]') || e.target;
  const type = target.dataset?.type || 'default';

  const ctx = { target, el: target, name: target.textContent.trim(), type, selectedText };
  const items = (registry[type] || registry.default)(ctx);

  // 聊天区域选中文本：在菜单最前面加“复制”
  if (e.target.closest('#chat') && selectedText && selectionWithin(chat)) {
    items.unshift({ label: '复制', hint: modKey + '+C', run: () => copyText(selectedText) });
  }

  e.preventDefault();
  activeCtx = ctx;
  openMenu(items, e.clientX, e.clientY);
});

function openMenu(items, x, y) {
  const menu = getMenu();
  if (!menu) return;
  menu.innerHTML = '';

  const ctx = activeCtx;

  items.forEach(item => {
    const li = document.createElement('li');
    if (item.type === 'sep') {
      li.className = 'sep';
    } else {
      li.setAttribute('role', 'menuitem');
      li.tabIndex = -1;
      li.innerHTML = `<span>${item.label}</span><span class="hint">${item.hint || ''}</span>`;
      if (item.danger) li.style.color = '#ef4444';
      if (item.disabled) {
        li.classList.add('disabled');
      } else {
        li.addEventListener('click', () => { item.run(ctx); closeMenu(); });
      }
    }
    menu.appendChild(li);
  });

  menu.hidden = false;
  menu.style.left = x + 'px';
  menu.style.top = y + 'px';

  const { offsetWidth: w, offsetHeight: h } = menu;
  const maxX = window.innerWidth, maxY = window.innerHeight;
  if (x + w > maxX) x = Math.max(8, maxX - w - 8);
  if (y + h > maxY) y = Math.max(8, maxY - h - 8);

  menu.style.left = x + 'px';
  menu.style.top = y + 'px';

  menu.querySelector('li:not(.sep):not(.disabled)')?.focus();
}

function closeMenu() {
  const menu = getMenu();
  if (!menu) return;
  menu.hidden = true;
  menu.innerHTML = '';
  activeCtx = null;
}

async function copyText(text) {
  if (!text) return;
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return;
    }
  } catch (err) {
    console.error('复制失败:', err);
  }
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.style.position = 'fixed';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.select();
  try {
    document.execCommand('copy');
  } catch (err) {
    console.error('复制失败:', err);
  }
  ta.remove();
}

// 当前选区是否落在某个元素内（el 可以是 textarea / 容器等）
function selectionWithin(el) {
  if (!el) return false;
  const sel = window.getSelection();
  if (!sel || !sel.toString()) return false;
  return el.contains(sel.anchorNode);
}

function readClipboardText() {
  // 桌面端（pywebview）通过 JS 桥读取剪贴板；浏览器端用 Clipboard API
  const bridge = window.pywebview && window.pywebview.api && window.pywebview.api.read_clipboard;
  if (typeof bridge === 'function') {
    return bridge();
  }
  if (navigator.clipboard && window.isSecureContext && navigator.clipboard.readText) {
    return navigator.clipboard.readText();
  }
  return Promise.reject(new Error('当前环境不支持读取剪贴板'));
}

// 把文本插入到输入类元素的当前光标处，并触发 input 事件让高度自适应
function insertTextAtCursor(el, text) {
  el.focus();
  if (typeof el.selectionStart === 'number' && typeof el.selectionEnd === 'number') {
    const start = el.selectionStart;
    const end = el.selectionEnd;
    let value = el.value.slice(0, start) + text + el.value.slice(end);
    // 与原生粘贴一致：超出 maxlength 时截断
    if (el.maxLength > 0 && value.length > el.maxLength) {
      value = value.slice(0, el.maxLength);
    }
    el.value = value;
    const pos = Math.min(start + text.length, value.length);
    el.selectionStart = el.selectionEnd = pos;
    el.dispatchEvent(new Event('input', { bubbles: true }));
  } else {
    const sel = window.getSelection();
    if (sel && sel.rangeCount) {
      const range = sel.getRangeAt(0);
      range.deleteContents();
      range.insertNode(document.createTextNode(text));
      range.collapse(false);
      sel.removeAllRanges();
      sel.addRange(range);
      el.dispatchEvent(new Event('input', { bubbles: true }));
    }
  }
}

async function pasteInto(el) {
  let text = '';
  try {
    text = await readClipboardText();
  } catch (err) {
    el.focus();
    alert('无法读取剪贴板，请按 ' + modKey + '+V 粘贴');
    return;
  }
  if (text) insertTextAtCursor(el, text);
}

function selectElement(el) {
  if (!el) return;
  const range = document.createRange();
  range.selectNodeContents(el);
  const sel = window.getSelection();
  sel.removeAllRanges();
  sel.addRange(range);
}

document.addEventListener('pointerdown', (e) => {
  const menu = getMenu();
  if (menu && !menu.hidden && !menu.contains(e.target)) closeMenu();
});

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') closeMenu();
});

const menu = getMenu();
if (menu) {
  menu.addEventListener('mousedown', (e) => e.preventDefault());
  menu.addEventListener('keydown', (e) => {
    const items = [...menu.querySelectorAll('li:not(.sep):not(.disabled)')];
    if (!items.length) return;
    const idx = items.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      items[(idx + 1) % items.length].focus();
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      items[(idx - 1 + items.length) % items.length].focus();
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      document.activeElement?.click();
    }
  });
}

window.addEventListener('scroll', closeMenu, true);
window.addEventListener('resize', closeMenu);
