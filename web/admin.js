const rowsEl = document.querySelector('#rows');
const searchInput = document.querySelector('#search');
const statusEl = document.querySelector('#status');
const loadOlderButton = document.querySelector('#load-older');
let oldestId = null;
let debounceTimer = null;

function formatBytes(size) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

function formatTime(value) {
  return new Date(value).toLocaleString();
}

function appendCell(row, value, className = '') {
  const cell = document.createElement('td');
  if (className) cell.className = className;
  cell.textContent = value;
  row.append(cell);
  return cell;
}

function renderMessage(message, prepend = false) {
  const row = document.createElement('tr');
  row.dataset.messageId = message.id;
  const checkCell = document.createElement('td');
  checkCell.className = 'check-col';
  const checkbox = document.createElement('input');
  checkbox.type = 'checkbox';
  checkbox.className = 'row-select';
  checkbox.setAttribute('aria-label', `选择消息 ${message.id}`);
  checkbox.addEventListener('change', updateSelectionState);
  checkCell.append(checkbox);
  row.append(checkCell);
  appendCell(row, formatTime(message.created_at), 'time-cell');
  appendCell(row, message.sender_name);
  const content = document.createElement('td');
  const text = message.text || (message.image_url ? '[图片]' : '');
  if (text) {
    const body = document.createElement('div');
    body.className = 'content-text';
    body.textContent = text;
    content.append(body);
  }
  if (message.file_name) {
    const attachment = document.createElement('div');
    attachment.className = 'content-attachment';
    attachment.textContent = `${message.file_name} · ${formatBytes(message.file_size || 0)}`;
    content.append(attachment);
  }
  if (message.reply_to_id) {
    const reply = document.createElement('div');
    reply.className = 'content-reply';
    reply.textContent = `回复 ${message.reply_to_name || '成员'}：${message.reply_to_text || ''}`;
    content.append(reply);
  }
  row.append(content);
  if (prepend) rowsEl.prepend(row);
  else rowsEl.append(row);
}

function updateSelectionState() {
  document.querySelector('#delete-selected').disabled = selectedIds().length === 0;
}

function selectedIds() {
  return Array.from(document.querySelectorAll('.row-select:checked')).map((input) =>
    Number(input.closest('tr').dataset.messageId),
  );
}

async function loadHistory(older = false) {
  const params = new URLSearchParams({ q: searchInput.value.trim(), limit: '200' });
  if (older && oldestId) params.set('before_id', String(oldestId));
  statusEl.textContent = '正在读取…';
  const response = await fetch(`/api/admin/messages?${params}`);
  if (!response.ok) {
    statusEl.textContent = '无法读取历史记录。请从运行服务的本机管理窗口打开此页。';
    return;
  }
  const messages = await response.json();
  if (!older) {
    rowsEl.replaceChildren();
    oldestId = null;
  }
  const rows = older ? [...messages].reverse() : messages;
  for (const message of rows) renderMessage(message, older);
  if (messages.length) oldestId = messages[0].id;
  loadOlderButton.hidden = messages.length < 200;
  statusEl.textContent = `当前列表 ${rowsEl.children.length} 条记录`;
  updateSelectionState();
}

document.querySelector('#select-visible').addEventListener('click', () => {
  for (const checkbox of document.querySelectorAll('.row-select')) checkbox.checked = true;
  updateSelectionState();
});

document.querySelector('#delete-selected').addEventListener('click', async () => {
  const ids = selectedIds();
  if (!ids.length || !confirm(`删除选中的 ${ids.length} 条消息及其附件？此操作无法撤销。`)) return;
  for (let offset = 0; offset < ids.length; offset += 400) {
    const response = await fetch('/api/admin/messages', {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids: ids.slice(offset, offset + 400) }),
    });
    const result = await response.json();
    if (!response.ok) {
      alert(result.detail || '删除失败');
      return;
    }
  }
  await loadHistory();
});

document.querySelector('#clear-history').addEventListener('click', async () => {
  if (!confirm('清空全部聊天消息并删除关联图片和文件？此操作无法撤销。请先导出备份（如需要）。')) return;
  const response = await fetch('/api/admin/messages', {
    method: 'DELETE',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ all: true }),
  });
  const result = await response.json();
  if (!response.ok) {
    alert(result.detail || '清空失败');
    return;
  }
  await loadHistory();
});

searchInput.addEventListener('input', () => {
  clearTimeout(debounceTimer);
  debounceTimer = setTimeout(() => loadHistory().catch(() => { statusEl.textContent = '读取失败'; }), 250);
});
loadOlderButton.addEventListener('click', () => loadHistory(true).catch(() => { statusEl.textContent = '读取失败'; }));
loadHistory().catch(() => { statusEl.textContent = '读取失败'; });
